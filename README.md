# Xbox Wired Mac Bridge

Use a **wired Xbox controller plugged into your Mac** to play games running on a **Windows PC**, while you stream the PC to the Mac with Moonlight, Parsec, Steam Link, etc.

---

## The problem

Here's the setup: you play your PC games on your Mac by streaming them (for example, **Sunshine + Moonlight**), and you want to use a **wired** Xbox controller plugged into the Mac.

But **macOS has no driver for Xbox controllers connected by cable**. These controllers use Microsoft's own protocol, **GIP**, and macOS only supports Xbox controllers over **Bluetooth**. Over USB, the Mac can see the device, but no app can read its buttons. As a result:

- Moonlight (or any other streaming app) can't see the controller.
- If the controller is wired-only, like most PDP and PowerA models, Bluetooth isn't an option.
- The old driver that used to solve this (360Controller) doesn't work on current macOS or on Apple Silicon Macs.

## The solution

This project installs no system driver. It works as a **bridge**:

```
┌──────────── Mac ─────────────┐                 ┌─────────── PC (Windows) ─────────────┐
│ Xbox controller (USB)        │                 │                                      │
│   └─► bridge.py (libusb)     │ ── UDP 49500 ──►│ receiver.py ─► virtual Xbox 360      │
│        reads the GIP protocol│ ◄── rumble ──── │                controller (ViGEmBus) │
└──────────────────────────────┘                 │                  └─► game            │
                                                 └──────────────────────────────────────┘
          Moonlight / Parsec / Steam Link still handle video and audio
```

1. **On the Mac**, `bridge.py` reads the controller directly over USB, using libusb in user space, with no system driver. It also powers the controller on and decodes the buttons, triggers and sticks.
2. The controller state goes over the network (UDP) to the PC, about 100 times per second.
3. **On the PC**, `receiver.py` creates a **virtual Xbox 360 controller** with [ViGEmBus](https://github.com/nefarius/ViGEmBus), and games see a regular Xbox controller.
4. **Rumble** from the game is sent back to the controller on the Mac.

It works at home and **away from home** through [Tailscale](https://tailscale.com).

## Who is this for

✅ **This is for you if:**
- you play games running on a **Windows PC** from your Mac, by streaming them;
- your controller is a **wired Xbox One / Series** controller: an official one on a cable, PDP, PowerA, Hori, Razer, 8BitDo in Xbox mode, etc.

❌ **You don't need this if:**
- your controller is a **DualSense / DualShock 4 / Switch Pro**, or another Bluetooth controller that works with Mac. Those already work in Moonlight;
- your controller is a **generic USB gamepad**. Moonlight can usually read those directly.

⚠️ **It doesn't work:**
- with **wired Xbox 360** controllers, which use a different protocol;
- for **games running on the Mac itself**. That would require creating a virtual controller in macOS, and Apple only allows that with a special entitlement.

> Tested with a **PDP Wired Controller for Xbox Series X**. Other GIP controllers should work. If yours doesn't respond, see [Troubleshooting](#troubleshooting).

---

## Installation

### Requirements
- **Mac** with macOS and [Homebrew](https://brew.sh)
- **PC** with Windows 10/11
- Mac and PC on the same network, or both on [Tailscale](https://tailscale.com) to play from anywhere
- A streaming app (recommended: [Sunshine](https://github.com/LizardByte/Sunshine) on the PC + [Moonlight](https://moonlight-stream.org) on the Mac)

### 1. On the PC (Windows)

1. Download this repository: green **Code → Download ZIP** button, then extract it.
2. Open the **`pc`** folder and double-click **`start.bat`**. On first run, it takes care of everything:
   - installs **Python** if it's missing (via `winget`);
   - installs the **vgamepad** library;
   - installs the **ViGEmBus** driver if it's missing. Accept the Windows prompt.

   If it asks you to close it and open it again, do that. If it still fails after installing the driver, restart the PC.
3. When Windows asks about the firewall, click **Allow** (private networks).
4. You should see: `Waiting for the Mac on UDP port 49500`.

> To install the driver manually, download the `ViGEmBus_*.exe` installer from [nefarius/ViGEmBus/releases](https://github.com/nefarius/ViGEmBus/releases).

### 2. On the Mac

```bash
git clone https://github.com/samuel-mendes-monteiro/xbox-wired-mac-bridge.git
cd xbox-wired-mac-bridge/mac
./run.sh
```

- On first run, `run.sh` creates the Python environment and installs `libusb` if it's missing.
- It also **asks for the PC's IP** and saves it to `~/.config/xbox-wired-mac-bridge/pc_ip`. Use the Tailscale IP (`100.x.x.x`) to make it work anywhere, or the local network IP (`192.168.x.x`).
  - On the PC, the Tailscale IP is shown in the Tailscale app. The local IP is shown by `ipconfig`.

**Optional, one-click app:**
```bash
./install-app.sh
```
This creates an **Xbox Bridge** app in Applications. It quits Steam if it's running and opens the bridge in Terminal. If the bridge is already running, it won't open a second one.

---

## Usage

1. **PC:** open `start.bat` and leave the window open.
2. **Mac:** plug in the controller, **quit Steam** (`Cmd + Q`), and open the **Xbox Bridge** app, or run `./run.sh`.
3. Open **Moonlight** (or another streaming app) and play.

When it's working, the PC shows:
```
Mac connected: 100.x.x.x
Virtual Xbox 360 controller created.
```

To check the buttons on the PC: `Win + R` → `joy.cpl` → **Properties**.

**To stop:** press `Ctrl + C` in the Mac's Terminal, or close the `start.bat` window.

**To change the PC's IP:**
```bash
./run.sh --pc NEW_IP
```

> The bridge is independent of the streaming app. It sends the controller to the PC even when Moonlight is closed.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| **"Another program is using the controller"** | **Steam on the Mac** grabs the controller. Quit Steam (`Cmd + Q`). |
| `'python' is not recognized` on the PC | Open `start.bat` again: it installs Python. Or install it from [python.org](https://www.python.org/downloads/), checking **"Add python.exe to PATH"**. |
| `VIGEM_ERROR_BUS_NOT_FOUND` | The ViGEmBus driver is missing. Run `winget install -e --id ViGEm.ViGEmBus` or use the installer linked above, then restart the PC. |
| The PC is stuck on "Waiting for the Mac..." | Windows firewall: allow **UDP port 49500** on private networks. Also check that the IP is correct and that Tailscale is on for both machines. |
| **Two controllers** show up in the game | The streaming app also created a controller. Disable its virtual controller, or ignore it. |
| The controller connects but the buttons don't respond | Run `./run.sh --debug` and check that lines appear when you press buttons. Some brands need an extra init command. If that's your case, open an *issue* with that output. |
| A button is "stuck" | The PC releases everything on its own after 0.5 s without a signal from the Mac. |

---

## Security

- The receiver only accepts packets from the **local network** and **Tailscale** (`100.64.0.0/10`). Packets from the open internet are ignored.
- **Don't open port 49500 on your router.** To play away from home, use Tailscale.
- The bridge doesn't encrypt its packets. Over Tailscale, traffic is already encrypted.

## Project layout

```
mac/
  bridge.py                 # reads the controller (libusb/GIP) and sends it to the PC
  run.sh                    # sets up the environment and runs the bridge
  install-app.sh            # creates the "Xbox Bridge" app in /Applications
  Xbox Bridge.applescript   # source of the app
pc/
  receiver.py               # creates the virtual controller (ViGEmBus) and receives the state
  start.bat                 # installs whatever is missing and runs the receiver
```

## Credits

- GIP protocol and init sequence based on the Linux [`xpad`](https://github.com/torvalds/linux/blob/master/drivers/input/joystick/xpad.c) driver.
- Virtual controller: [ViGEmBus](https://github.com/nefarius/ViGEmBus) + [vgamepad](https://github.com/yannbouteiller/vgamepad).
- USB on the Mac: [libusb](https://libusb.info) + [pyusb](https://github.com/pyusb/pyusb).

## License

[MIT](LICENSE)
