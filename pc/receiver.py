#!/usr/bin/env python3
"""
Xbox Wired Mac Bridge - receiver (runs on the Windows PC)

Receives the controller state sent by bridge.py (Mac) and creates a virtual
Xbox 360 controller using ViGEmBus (the same driver Sunshine uses).
Also forwards game rumble back to the controller on the Mac.

Requirements: Python 3 + `pip install vgamepad`

Usage:
    python receiver.py
    python receiver.py --port 49500
"""

import argparse
import ipaddress
import socket
import struct
import sys
import time

try:
    import vgamepad as vg
except RuntimeError as e:
    if "BUS_NOT_FOUND" in str(e):
        print("The ViGEmBus driver is not installed on this PC.")
        sys.exit(3)  # start.bat uses this exit code to install the driver
    raise

DEFAULT_PORT = 49500
MAGIC = b"XB"
VERSION = 1
STATE_FMT = "<2sBIHBBhhhh"
RUMBLE_FMT = "<2sBBB"
STATE_SIZE = struct.calcsize(STATE_FMT)
NEUTRAL_TIMEOUT = 0.5  # no packets for 0.5 s -> release every button

TAILSCALE = ipaddress.ip_network("100.64.0.0/10")


def is_allowed_source(ip):
    """Accept only the local network and Tailscale, never the open internet."""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return a.is_private or a.is_loopback or a in TAILSCALE


def main():
    ap = argparse.ArgumentParser(description="Xbox Wired Mac Bridge - receiver (PC)")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = ap.parse_args()

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("0.0.0.0", args.port))
    sock.settimeout(0.1)

    pad = None
    sender = None
    last_seq = None
    last_packet = 0.0
    neutral = True
    pending_rumble = None

    def on_rumble(client, target, large_motor, small_motor, led_number, user_data):
        nonlocal pending_rumble
        pending_rumble = (large_motor, small_motor)

    print(f"Waiting for the Mac on UDP port {args.port}. Press Ctrl+C to quit.")
    try:
        while True:
            try:
                data, (ip, port) = sock.recvfrom(64)
            except socket.timeout:
                data = None
            except ConnectionResetError:
                data = None  # Windows reports when a rumble packet can't be delivered; ignore

            now = time.monotonic()

            if data and len(data) == STATE_SIZE and is_allowed_source(ip):
                mag, ver, seq, buttons, lt, rt, lx, ly, rx, ry = struct.unpack(STATE_FMT, data)
                if mag != MAGIC or ver != VERSION:
                    continue
                if sender != (ip, port):
                    print(f"Mac connected: {ip}")
                    sender = (ip, port)
                    last_seq = None
                # drop late (out-of-order) packets, tolerating a sender restart
                if last_seq is not None and 0 < (last_seq - seq) & 0xFFFFFFFF < 0x80000000:
                    continue
                last_seq = seq

                if pad is None:
                    pad = vg.VX360Gamepad()
                    pad.register_notification(callback_function=on_rumble)
                    print("Virtual Xbox 360 controller created.")

                pad.report.wButtons = buttons
                pad.report.bLeftTrigger = lt
                pad.report.bRightTrigger = rt
                pad.report.sThumbLX = lx
                pad.report.sThumbLY = ly
                pad.report.sThumbRX = rx
                pad.report.sThumbRY = ry
                pad.update()
                last_packet = now
                neutral = False

            elif pad is not None and not neutral and now - last_packet > NEUTRAL_TIMEOUT:
                pad.reset()
                pad.update()
                neutral = True
                print("No signal from the Mac; all buttons released.")

            if pending_rumble is not None and sender is not None:
                strong, weak = pending_rumble
                pending_rumble = None
                try:
                    sock.sendto(struct.pack(RUMBLE_FMT, b"XR", VERSION, strong, weak), sender)
                except OSError:
                    pass
    except KeyboardInterrupt:
        print("\nBye.")
    finally:
        if pad is not None:
            pad.reset()
            pad.update()


if __name__ == "__main__":
    main()
