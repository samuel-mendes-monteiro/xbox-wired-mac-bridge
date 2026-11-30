#!/usr/bin/env python3
"""
Xbox Wired Mac Bridge (Mac -> PC)

macOS has no driver for wired Xbox One / Series controllers (Microsoft's GIP
protocol). This program talks to the controller directly over USB (libusb),
decodes buttons/axes and sends the state over the network (UDP) to
receiver.py running on the PC, which creates a virtual Xbox 360 controller
(ViGEmBus). Games on the PC see a regular Xbox controller while you watch the
stream on the Mac (Moonlight, Parsec, Steam Link...).

Rumble is forwarded from the PC back to the controller.

Usage:
    ./run.sh                       # first run asks for the PC's IP and saves it
    ./run.sh --pc 192.168.0.10     # use (and save) a different IP
    ./run.sh --debug               # print raw controller packets
"""

import argparse
import ipaddress
import os
import socket
import struct
import sys
import time

import usb.backend.libusb1
import usb.core
import usb.util

DEFAULT_PORT = 49500
CONFIG_FILE = os.path.expanduser("~/.config/xbox-wired-mac-bridge/pc_ip")

LIBUSB_PATHS = [
    "/opt/homebrew/lib/libusb-1.0.dylib",  # Homebrew (Apple Silicon)
    "/usr/local/lib/libusb-1.0.dylib",     # Homebrew (Intel)
]

# GIP interface (Xbox One / Series): class 255, subclass 71, protocol 208
GIP_CLASS, GIP_SUBCLASS, GIP_PROTOCOL = 0xFF, 0x47, 0xD0

# Packet sent to the PC
MAGIC = b"XB"
VERSION = 1
STATE_FMT = "<2sBIHBBhhhh"   # magic, version, seq, buttons, lt, rt, lx, ly, rx, ry
RUMBLE_FMT = "<2sBBB"        # b"XR", version, strong motor, weak motor (0-255)

# XInput masks (the receiver passes them straight to ViGEm)
DPAD_UP, DPAD_DOWN, DPAD_LEFT, DPAD_RIGHT = 0x0001, 0x0002, 0x0004, 0x0008
START, BACK, LS, RS = 0x0010, 0x0020, 0x0040, 0x0080
LB, RB, GUIDE = 0x0100, 0x0200, 0x0400
BTN_A, BTN_B, BTN_X, BTN_Y = 0x1000, 0x2000, 0x4000, 0x8000

# Bits of GIP input packet 0x20 -> XInput mask
BYTE4_MAP = {2: START, 3: BACK, 4: BTN_A, 5: BTN_B, 6: BTN_X, 7: BTN_Y}
BYTE5_MAP = {0: DPAD_UP, 1: DPAD_DOWN, 2: DPAD_LEFT, 3: DPAD_RIGHT,
             4: LB, 5: RB, 6: LS, 7: RS}

RESEND_INTERVAL = 0.05  # resend state every 50 ms even if nothing changed


def load_backend():
    for path in LIBUSB_PATHS:
        be = usb.backend.libusb1.get_backend(find_library=lambda _x, p=path: p)
        if be is not None:
            return be
    be = usb.backend.libusb1.get_backend()
    if be is None:
        sys.exit("libusb not found. Install it with: brew install libusb")
    return be


def is_gip_controller(dev):
    try:
        for cfg in dev:
            for intf in cfg:
                if (intf.bInterfaceClass, intf.bInterfaceSubClass,
                        intf.bInterfaceProtocol) == (GIP_CLASS, GIP_SUBCLASS, GIP_PROTOCOL):
                    return True
    except (usb.core.USBError, ValueError):
        pass
    return False


class Controller:
    def __init__(self, dev):
        self.dev = dev
        self.seq_out = 0
        try:
            cfg = dev.get_active_configuration()
        except usb.core.USBError:
            # Device is in the "unconfigured" state (common right after it is
            # plugged in, or after another program released it). Configure it.
            dev.set_configuration()
            cfg = dev.get_active_configuration()
        intf = None
        for i in cfg:
            if (i.bInterfaceClass, i.bInterfaceSubClass) == (GIP_CLASS, GIP_SUBCLASS) \
                    and i.bAlternateSetting == 0 and len(i.endpoints()) >= 2:
                intf = i
                break
        if intf is None:
            raise RuntimeError("GIP interface not found on the controller")
        self.intf_num = intf.bInterfaceNumber
        self.ep_in = usb.util.find_descriptor(
            intf, custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_IN)
        self.ep_out = usb.util.find_descriptor(
            intf, custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_OUT)
        try:
            usb.util.claim_interface(dev, self.intf_num)
        except usb.core.USBError as e:
            if e.errno == 13:
                raise PermissionError(
                    "Another program is using the controller (usually Steam on the Mac). "
                    "Quit Steam (Cmd+Q) and try again.") from e
            raise

    def _send(self, cmd, flags, payload):
        pkt = bytes([cmd, flags, self.seq_out & 0xFF, len(payload)]) + bytes(payload)
        self.seq_out += 1
        try:
            self.dev.write(self.ep_out.bEndpointAddress, pkt, 200)
        except usb.core.USBError:
            pass

    def init(self):
        # Init sequence (same as the Linux xpad driver)
        self._send(0x05, 0x20, [0x00])                    # power on
        self._send(0x05, 0x20, [0x0F, 0x06])              # extra init (Xbox One S / Series)
        self._send(0x0A, 0x20, [0x00, 0x01, 0x14])        # Xbox button LED
        if self.dev.idVendor == 0x0E6F:                   # PDP needs a dummy "auth"
            self._send(0x06, 0x20, [0x01, 0x00])

    def ack(self, pkt):
        # Packets with flag 0x10 need an ACK, otherwise the controller resends them
        self._send(0x01, 0x20, [0x00, pkt[0], 0x20, pkt[3], 0x00, 0x00, 0x00, 0x00, 0x00])

    def rumble(self, strong, weak):
        # strong/weak 0-255 (XInput) -> 0-100 (GIP)
        s = min(100, strong * 100 // 255)
        w = min(100, weak * 100 // 255)
        self._send(0x09, 0x00, [0x00, 0x0F, 0x00, 0x00, s, w, 0xFF, 0x00, 0xFF])

    def read(self, timeout_ms):
        try:
            return bytes(self.dev.read(self.ep_in.bEndpointAddress, 64, timeout_ms))
        except usb.core.USBTimeoutError:
            return None

    def close(self):
        try:
            self.rumble(0, 0)
            usb.util.release_interface(self.dev, self.intf_num)
            usb.util.dispose_resources(self.dev)
        except usb.core.USBError:
            pass


class State:
    def __init__(self):
        self.buttons = 0
        self.guide = False
        self.lt = self.rt = 0
        self.lx = self.ly = self.rx = self.ry = 0

    def as_tuple(self):
        b = self.buttons | (GUIDE if self.guide else 0)
        return (b, self.lt, self.rt, self.lx, self.ly, self.rx, self.ry)

    def apply_input(self, p):
        if len(p) < 18:
            return
        b = 0
        for bit, m in BYTE4_MAP.items():
            if p[4] & (1 << bit):
                b |= m
        for bit, m in BYTE5_MAP.items():
            if p[5] & (1 << bit):
                b |= m
        self.buttons = b
        lt, rt, lx, ly, rx, ry = struct.unpack_from("<HHhhhh", p, 6)
        self.lt = min(255, lt >> 2)   # 0-1023 -> 0-255
        self.rt = min(255, rt >> 2)
        self.lx, self.ly, self.rx, self.ry = lx, ly, rx, ry


def find_controller(backend):
    for dev in usb.core.find(find_all=True, backend=backend):
        if is_gip_controller(dev):
            return dev
    return None


def device_name(dev):
    try:
        return usb.util.get_string(dev, dev.iProduct) or f"{dev.idVendor:04x}:{dev.idProduct:04x}"
    except Exception:
        return f"{dev.idVendor:04x}:{dev.idProduct:04x}"


def run(args):
    backend = load_backend()
    target = (args.pc, args.port)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setblocking(False)
    seq = 0
    print(f"Sending to {args.pc}:{args.port}. Press Ctrl+C to quit.")

    while True:
        dev = find_controller(backend)
        if dev is None:
            print("Waiting for the controller to be plugged in...", end="\r")
            time.sleep(1)
            continue

        try:
            ctl = Controller(dev)
        except PermissionError as e:
            print(f"\n{e}")
            time.sleep(3)
            continue
        except (usb.core.USBError, RuntimeError) as e:
            print(f"\nError opening the controller: {e}")
            time.sleep(2)
            continue

        print(f"\nController connected: {device_name(dev)}")
        ctl.init()
        state = State()
        last = None
        last_sent = 0.0

        try:
            while True:
                pkt = ctl.read(8)
                if pkt:
                    if args.debug:
                        print(pkt.hex())
                    cmd, flags = pkt[0], pkt[1]
                    if flags & 0x10:
                        ctl.ack(pkt)
                    if cmd == 0x20:
                        state.apply_input(pkt)
                    elif cmd == 0x07 and len(pkt) >= 5:
                        state.guide = bool(pkt[4] & 0x01)

                current = state.as_tuple()
                now = time.monotonic()
                if current != last or now - last_sent >= RESEND_INTERVAL:
                    seq = (seq + 1) & 0xFFFFFFFF
                    try:
                        sock.sendto(struct.pack(STATE_FMT, MAGIC, VERSION, seq, *current), target)
                    except OSError:
                        pass  # network is down; retry on the next loop
                    last, last_sent = current, now

                # Rumble coming back from the PC
                try:
                    while True:
                        data, _ = sock.recvfrom(64)
                        if len(data) == struct.calcsize(RUMBLE_FMT):
                            mag, ver, strong, weak = struct.unpack(RUMBLE_FMT, data)
                            if mag == b"XR" and ver == VERSION:
                                ctl.rumble(strong, weak)
                except (BlockingIOError, OSError):
                    pass
        except usb.core.USBError as e:
            if e.errno in (19, 5, None) or "No such device" in str(e):
                print("\nController disconnected.")
            else:
                print(f"\nUSB error: {e}")
            ctl.close()
            # send a neutral state so no button stays "stuck" on the PC
            neutral = State().as_tuple()
            try:
                sock.sendto(struct.pack(STATE_FMT, MAGIC, VERSION, seq + 1, *neutral), target)
            except OSError:
                pass
            time.sleep(1)
        except KeyboardInterrupt:
            ctl.close()
            raise


def is_valid_ip(text):
    try:
        ipaddress.ip_address(text)
        return True
    except ValueError:
        return False


def save_pc_ip(ip):
    os.makedirs(os.path.dirname(CONFIG_FILE), exist_ok=True)
    with open(CONFIG_FILE, "w") as f:
        f.write(ip + "\n")


def resolve_pc_ip(ip_arg):
    """PC IP: --pc > saved file > ask the user (and save)."""
    if ip_arg:
        if not is_valid_ip(ip_arg):
            sys.exit(f"Invalid IP: {ip_arg}")
        save_pc_ip(ip_arg)
        return ip_arg
    try:
        with open(CONFIG_FILE) as f:
            ip = f.read().strip()
        if is_valid_ip(ip):
            return ip
    except FileNotFoundError:
        pass
    print("What is the PC's IP? (its Tailscale IP, like 100.x.x.x, or its local network IP)")
    while True:
        ip = input("PC IP: ").strip()
        if is_valid_ip(ip):
            save_pc_ip(ip)
            print(f"Saved to {CONFIG_FILE}. To change it later: ./run.sh --pc NEW_IP")
            return ip
        print("Invalid IP, try again.")


def main():
    ap = argparse.ArgumentParser(description="Xbox Wired Mac Bridge (Mac -> PC)")
    ap.add_argument("--pc", help="PC IP address (saved for next time)")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"UDP port (default: {DEFAULT_PORT})")
    ap.add_argument("--debug", action="store_true", help="print raw controller packets")
    args = ap.parse_args()
    try:
        args.pc = resolve_pc_ip(args.pc)
        run(args)
    except KeyboardInterrupt:
        print("\nBye.")


if __name__ == "__main__":
    main()
