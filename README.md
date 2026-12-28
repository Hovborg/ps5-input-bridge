# PS5 Input Bridge

**Control a PS5 from a Raspberry Pi. People and programs share one PlayStation 5 controller, at the same time.**

Two DualSense controllers over Bluetooth and one program, for example a Python script, can drive the same player together. Nobody has to hand
over the controls, and none of them can stop the others. Everything is merged on a Raspberry Pi 5 and reaches the console as one ordinary wired
USB gamepad. No Remote Play, no modified console.

The parts are a Raspberry Pi 5, a Raspberry Pi Pico 2 W and a Brook Wingman P5 adapter.

```mermaid
flowchart LR
    A[DualSense 1] -- Bluetooth --> P
    B[DualSense 2] -- Bluetooth --> P
    C[Your program] -- text commands --> P
    D[Person on another screen] -- text commands --> P
    P[Raspberry Pi 5<br/>merges 200 times a second] -- USB --> U[Debug Probe]
    U -- "serial wire, 2 Mbit/s" --> M[Pico 2 W<br/>looks like a wired<br/>Xbox 360 controller]
    M -- USB --> W[Brook Wingman P5] -- USB --> S[PlayStation 5]
```

What it can be used for:

- **Accessibility:** a second person or a program helps somebody who cannot reach every button, like a co-pilot
- **Two controllers, one player:** two people share a character
- **Game automation:** scripts or an AI agent take over dull parts of a single-player game
- **Testing:** the same controller input again and again, from Python or any other language

[Kort dansk vejledning](README.da.md)

## Contents

[What you need](#what-you-need) · [Wiring](#wiring) · [Set it up](#set-it-up) · [Use it from a program](#use-it-from-a-program) ·
[Commands](#commands) · [Buttons](#buttons) · [How input is merged](#how-input-is-merged) · [Settings](#settings) ·
[Troubleshooting](#troubleshooting) · [Delay](#delay) · [Status and limits](#status-and-limits) · [How it is built](#how-it-is-built) ·
[License and credits](#license-and-credits)

## What you need

### Hardware

| Part | What it does here |
|---|---|
| **Raspberry Pi 5** with power supply | Receives the controllers over its built-in Bluetooth, runs the services and merges all input. |
| **Raspberry Pi Debug Probe** | A USB-to-serial adapter. Its **U** port carries the input to the Pico. The three-wire cable comes with it. |
| **Raspberry Pi Pico 2 W**, easiest with headers | Shows up over USB as a wired Xbox 360 controller. Its Wi-Fi is not used. |
| **Brook Wingman P5** | A controller adapter you buy. It takes the Xbox 360 controller and lets the PS5 accept it. |
| **USB-A to micro-USB data cable** | Pico to the adapter. It also powers the Pico. |
| **One or two DualSense controllers** | The ordinary PS5 controller, paired with the Pi instead of the console. Not needed if only programs play. |
| **PlayStation 5** | Nothing is changed on it except one setting. |

Optional:

| Part | What it does here |
|---|---|
| **HDMI capture device** | Only if your program has to see the picture. This was built with a RØDE Streamer X. PS5 Input Bridge itself never looks at the picture. |
| **A Mac** | Only for the measuring tools in [`lab/`](lab/README.md). |

### Software

| Software | Used for | Tested version |
|---|---|---|
| Raspberry Pi OS (Debian 13 "trixie", 64-bit) | the Pi | kernel 6.18 |
| Python | everything on the Pi | 3.13.5, needs 3.11 or newer |
| [python-evdev](https://github.com/gvalkov/python-evdev) (`python3-evdev`) | reading the DualSenses, creating the virtual controller | 1.9.1 |
| [pySerial](https://github.com/pyserial/pyserial) (`python3-serial`) | the serial port | 3.5 |
| BlueZ (`bluez`) | Bluetooth, and switching an idle controller off | 5.82 |
| The kernel's `hid-playstation` and `uinput` | DualSense driver and virtual controller; both come with the system | |
| systemd | runs the two services and restarts them | |
| [Pico SDK](https://github.com/raspberrypi/pico-sdk) with TinyUSB | only to build the firmware yourself | 2.3.1 |
| Arm GNU Toolchain and CMake | the same | 15.2.Rel1 and 4.5.2 |

## Wiring

Plug the Debug Probe's three-wire cable into the port marked **U** (not **D**), and the other end on the Pico. Do it without power.

| Wire | Debug Probe | Pico 2 W | Needed |
|---|---|---|---|
| orange | TX | **pin 7** (GP5) | yes |
| black | GND | **pin 8** (GND) | yes |
| yellow | RX | **pin 6** (GP4) | no. It lets the Pi see that the Pico and the adapter answer |

The three pins sit next to each other. A Pico 2 W without headers has to have pins soldered on.

Then: Debug Probe → USB port on the Pi. Pico → micro-USB cable → the USB port at the end of the Wingman P5. Wingman P5 → USB port on the PS5.

## Set it up

### 1. Put the firmware on the Pico

Take `ps5-input-bridge.uf2` from the [releases](../../releases), or [build it](#build-the-firmware).

1. Hold the **BOOTSEL** button on the Pico while you plug it into a computer. A USB drive appears.
2. Copy `ps5-input-bridge.uf2` to that drive. The drive disappears, and the Pico is ready.
3. Plug the Pico into the Wingman P5.

### 2. Set the PS5 to USB

On the PS5: **Settings → Accessories → Controller → Communication Method → Use USB Cable**. The adapter needs this. Its blue light stays on
once it has found both the console and the Pico.

Leave the adapter's touchpad setting on **Mode 1**, where Back is a click on the touchpad (Brook's software calls it "Turn on/off touch pad").

### 3. Install on the Raspberry Pi

```bash
sudo apt install git
git clone https://github.com/Hovborg/ps5-input-bridge.git
cd ps5-input-bridge
./install.sh
```

The script asks for your password and does this, nothing more:

- installs `python3-evdev`, `python3-serial` and `bluez` if they are missing
- lets the group `input` create virtual controllers ([the udev rule](udev/60-ps5-input-bridge-uinput.rules)) and loads `uinput` at boot
- adds you to the groups `input` (controllers) and `dialout` (serial port) if you are not in them; restart the Pi afterwards
- starts two services under your own user, also when nobody is logged in: `ps5-input-bridge-pad` and `ps5-input-bridge`
- links the command `ps5-input-bridge` into `~/.local/bin`

Update with `git pull && ./install.sh`. Remove with `./install.sh --remove`.

### 4. Pair the DualSense controllers

A DualSense remembers one partner, so it leaves the console when it is paired with the Pi. To give it back later, connect it to the PS5 with
a USB cable and press PS.

1. Run `bluetoothctl`, then `power on`, `agent on`, `default-agent` and `scan on`.
2. With the controller off, hold **Create** and **PS** until the light flashes quickly.
3. `DualSense Wireless Controller` shows up with an address. Run `pair ADDRESS`, `trust ADDRESS` and `connect ADDRESS`.
4. `scan off` and `quit`. Repeat for the second controller.

From now on a press on **PS** connects it. It counts from the first moment it has been at rest.

### 5. Check

```bash
ps5-input-bridge status
```

It has to end with `Ready: yes`. With the PS5 on, `ps5-input-bridge send "tap down"` moves one step in the menu.

## Use it from a program

There are four ways in. All of them speak the same [command language](#commands), and every line is answered when it has been carried out.

**From the shell on the Pi**

```bash
ps5-input-bridge send "tap cross; wait 500; stick l 0 -1 800"
```

**From any language on the Pi.** Connect to the socket `$XDG_RUNTIME_DIR/ps5-input-bridge-pad.sock`, write a line, read a line:

```python
import os, socket

with socket.socket(socket.AF_UNIX) as pad:
    pad.connect(os.environ["XDG_RUNTIME_DIR"] + "/ps5-input-bridge-pad.sock")
    pad.sendall(b"press r2; stick l 0.3 0\n")
    print(pad.recv(200).decode())   # ok
    pad.sendall(b"wait 1000\n")
    print(pad.recv(200).decode())
# leaving the block closes the connection, and everything it held is released
```

**From another computer**, with [`client/ps5_input_client.py`](client/ps5_input_client.py) over SSH. One file, nothing to install:

```python
from ps5_input_client import Pad

with Pad("pi@raspberrypi.local") as pad:
    pad.tap("cross")
    pad.stick("l", 0, -1, ms=800)
    pad.trigger("r2", 0.6, ms=1500)
    pad.send("press l1; tap triangle; release l1")
```

**Straight to the bridge** with `ps5-input-bridge send --direct`, for one program at a time. It answers `menu` when a person has opened a menu, and
`offline` when nothing reaches the Pico. Use this if your program needs to know.

A person who plays from another screen, for example through a web page you make, uses `ps5-input-bridge send --remote` or
`ps5-input-bridge-remote.sock`. That person goes before the programs: see [how input is merged](#how-input-is-merged).

| Answer | Meaning |
|---|---|
| `ok` | carried out and sent to the Pico |
| `error: …` | the line was wrong, and nothing on it was carried out, or the bridge does not reach the Pico |
| `menu` | direct channel only: a person opened a menu, and your input is kept out for 3 seconds |
| `offline` | direct channel only: the Debug Probe or the Pico does not answer |

`ok` means the state was handed to the Pico. Whether the game reacted can only be seen in the picture.

## Commands

Several commands on one line are separated by `;`. If one of them is wrong, none are carried out. The longest time is 60 000 ms.

| Command | Does |
|---|---|
| `tap cross` · `tap cross+l1 120` | press and release, 80 ms unless you say otherwise |
| `hold r2 400` | hold for that many milliseconds |
| `press l1` · `release l1` · `release all` | hold until released, or until the connection closes |
| `stick l 0 -1` · `stick r 0.5 0 300` | left or right stick, x and y from -1 to 1, up is y = -1. With a time it returns to the centre |
| `trigger r2 0.6` · `trigger l2 1 250` | analog trigger from 0 to 1. With a time it is released afterwards |
| `wait 500` | wait |
| `neutral` | release everything and centre the sticks |
| `ping` | do nothing, but tell whether the way through is open |
| `solo 1500` | keep the programs' input out of the game for that long. Meant for a stop button. Not on the direct channel |

## Buttons

`cross` `circle` `square` `triangle` `l1` `r1` `l2` `r2` `l3` `r3` `options` `create` (or `share`) `touchpad` `ps` `up` `down` `left` `right`

The Pico talks to the adapter as an Xbox 360 controller, and the adapter turns that into PS5 buttons
([Brook's manual](https://www.brookaccessory.com/library/dl_file.php?catname=Wingman_Series&dir=download&id=345&type=1), p. 6 and 15):

| PS5 | Sent to the adapter |
|---|---|
| cross, circle, square, triangle | A, B, X, Y |
| L1, R1, L3, R3, arrows | LB, RB, LSB, RSB, D-pad |
| L2, R2 | LT, RT, 256 steps |
| both sticks | both sticks, 16 bits per axis |
| Options | Start |
| **Create** | **Back + Start** together |
| **click on the touchpad** | **Back** |
| PS | the Xbox button |

The adapter also has shortcuts of its own. PS5 Input Bridge never sends **Create + Options + PS**, which resets the adapter to factory settings.
**PS + an arrow** switches the adapter between PS5, PS4 and PC, so do not press that. PS + down brings back the automatic choice.

## How input is merged

The bridge reads all sources and sends one state to the Pico every 5 ms.

**The DualSenses, the virtual controller and the direct channel are added together.** A button is down as long as anybody holds it. Sticks add
up to full tilt, and opposite movements cancel out. The triggers add up as well. Opposite arrows give nothing.

**On the virtual controller, a person on another screen goes before the programs.** Touch a stick or the triggers, and they are yours until you
have let go of everything for a quarter of a second. The program keeps the rest and notices nothing. Buttons are added.

What happens when something goes wrong:

| Event | What the bridge does |
|---|---|
| A person presses **Options** or **PS** | The programs' input is kept out for 3 seconds, so they press nothing in the menu |
| A DualSense drops out or runs flat | Its buttons are released after 0.2 s. Everybody else carries on |
| A DualSense has not been touched for 5 minutes | It is switched off to save its battery. PS brings it back |
| A program crashes or closes | Everything it held is released |
| A program on the direct channel is silent for 0.15 s | Its buttons are released, the connection stays |
| The Debug Probe is unplugged | It is tried again four times a second. Programs are told |
| The Pi stops | The Pico releases everything after 0.1 s by itself |
| The Pico hangs | It restarts itself after 1 second |

## Settings

Everything has a default. To change something, copy [`config.example.toml`](config.example.toml) to `~/.config/ps5-input-bridge/config.toml` and run
`systemctl --user restart ps5-input-bridge`.

| Setting | Default | |
|---|---|---|
| `port` | the only Debug Probe | needed with more than one probe |
| `max_controllers` | 2 | DualSenses at the same time |
| `idle_off_minutes` | 5 | 0 means never |
| `wake_host` | off | the PS5's IP address |
| `wake_name` | `PS5` | the console's name in the key file |
| `wake_key_file` | `~/.config/Chiaki/Chiaki.conf` | where the key is read |

### Waking the console

We have found nothing that says the adapter can wake a PS5 from rest mode. PS5 Input Bridge can send the console's own network wake-up signal
instead when a person switches a DualSense on or presses PS. Programs cannot trigger it. It needs a registration key, which the console hands
out when a Remote Play client is linked to it. If you have linked [chiaki-ng](https://github.com/streetpea/chiaki-ng) on the Pi once, the key
is in its settings file. On the PS5, **Stay Connected to the Internet** and **Enable Turning On PS5 from Network** must be on under the
features available in rest mode. Set `wake_host`, and test with `ps5-input-bridge wake --check`, which does not wake anything. Remote Play is not used for
picture or controls, and chiaki-ng does not have to stay installed.

## Troubleshooting

```bash
ps5-input-bridge status
journalctl --user -u ps5-input-bridge -n 50
```

| Problem | Try |
|---|---|
| `Waiting for the Debug Probe` | Is it plugged into the Pi? `ls /dev/serial/by-id`. Are you in the group `dialout`? |
| `Ready: no`, but the probe is there | `systemctl --user status ps5-input-bridge-pad`. Are you in the group `input`? Restart the Pi after installing |
| `ok`, but nothing happens in the game | Is the cable in **U**, orange on pin 7 and black on pin 8? Is the adapter's light solid blue? Is the PS5 set to USB? |
| The buttons are strange | The adapter may be in PS4 or PC mode, or have remapping. Press PS + down for automatic mode, or reset it: Create + Options + PS on a controller connected directly to the adapter |
| `The Pico answers, but nothing collects its reports` | The Pi and the Pico are fine. Look at the Pico's USB cable and the adapter |
| A DualSense does not count | Let go of everything for a moment. Only the ordinary DualSense over Bluetooth is supported |
| Who pressed that? | `systemctl --user kill -s USR1 ps5-input-bridge` writes counters to the log and the latest presses, people and programs apart, to `$XDG_RUNTIME_DIR/ps5-input-bridge-trace.txt` |

## Delay

| Measured | Median | Range |
|---|---|---|
| Command on a PC → the camera moves in the captured picture | 226 ms | 176-281 ms, 12 tries |
| Command on a PC → the menu changes in the captured picture | 353 ms | 310-377 ms, 14 tries |
| Command on the Pi → written to the Pico | 1.6 ms | 1.1-7.4 ms, 50 tries |
| Pi → Pico → USB on a Mac | 1.2 ms | 95 % within 1.9 ms, clocks compared within 1.7 ms |

The first two include the network, the adapter, the game, the capture device and the way back, so most of it is not PS5 Input Bridge. The way from a
finger on a DualSense to the TV has not been measured. See [how it was measured](docs/latency.md).

## Status and limits

**Tested:** The original, private version of this code has been in use with a PS5, a Wingman P5, two DualSenses and programs since 28 December
2026. This repository is the same code, translated to English, renamed and given a settings file. It gave the same output as the original in
more than 300,000 comparisons, and the firmware is bit for bit the same program apart from names. All tests pass on a Raspberry Pi 5, also with real kernel devices.

**Not tested yet:** this English edition and firmware version 3 have not been run against a console. Version 3 adds the yellow return wire; the
console has only seen version 2, which does not have it.

**Limits**

- No rumble, adaptive triggers, motion, speaker or light: the way is one-directional, and an Xbox 360 controller has none of them.
- The touchpad is one click. According to Brook's manual, touchpad + right stick gives a swipe; that has not been tried.
- Only the ordinary DualSense over Bluetooth. The DualSense Edge and other controllers are not recognised.
- The console sees one player.
- Only the Raspberry Pi 5 has been tried.
- Other adapters may work with the same firmware, but only the Wingman P5 has been tried. A console update can change what an adapter may do.
- The sockets are open to your own user on the Pi, and nothing listens on the network. Remote access goes through SSH.

**Play fair.** This is for games you play alone or with friends who know about it. Automated input is against the rules of most online games
and can cost you your account.

## How it is built

| Folder | Content |
|---|---|
| [`ps5_input_bridge/`](ps5_input_bridge) | `bridge.py` merges and sends · `pad.py` is the virtual controller · `commands.py` the language · `link.py` the messages to the Pico · `wake.py` · `config.py` |
| [`firmware/`](firmware) | the Pico program in C |
| [`client/`](client) | the Python client for other computers |
| [`systemd/`](systemd), [`udev/`](udev), [`install.sh`](install.sh) | installation |
| [`lab/`](lab/README.md) | tools that check and time the wire and the Pico without a console |
| [`tests/`](tests) | run without hardware |
| [`docs/`](docs) | [the serial protocol and the direct channel](docs/protocol.md), [the measurements](docs/latency.md) |

### Run the tests

```bash
python3 -m unittest discover -s tests -t .
cc -Wall -Wextra -o /tmp/t firmware/test_protocol.c firmware/protocol.c && /tmp/t
```

On the Pi the first line also makes a real virtual controller under another name and follows a command all the way to a stand-in for the
Pico. Nothing reaches the console.

### Build the firmware

On Debian, Ubuntu or the Pi itself:

```bash
sudo apt install cmake build-essential gcc-arm-none-eabi libnewlib-arm-none-eabi libstdc++-arm-none-eabi-newlib
git clone --depth 1 --branch 2.3.1 https://github.com/raspberrypi/pico-sdk.git ~/pico-sdk
git -C ~/pico-sdk submodule update --init --depth 1 lib/tinyusb
cmake -S firmware -B firmware/build -DPICO_SDK_PATH=$HOME/pico-sdk -DCMAKE_BUILD_TYPE=Release
cmake --build firmware/build -j4
```

The result is `firmware/build/ps5-input-bridge.uf2`. Later you do not need the BOOTSEL button: plug the Pico into a computer instead of the adapter,
leave the wires on, and run `systemctl --user stop ps5-input-bridge; ps5-input-bridge bootloader` on the Pi.

## License and credits

[MIT](LICENSE), Copyright (c) 2026 Hovborg. Use it, change it and share it, also commercially, as long as the license text goes along.

- The USB descriptors follow [Stadia_Pico_PS5](https://github.com/BjornBrorsson/Stadia_Pico_PS5) by Björn Brorsson (MIT), which showed that a
  Pico can talk to the Wingman P5.
- [GP2040-CE](https://github.com/OpenStickCommunity/GP2040-CE) was the reference for how an Xbox 360 controller behaves.
- The firmware is built with the Raspberry Pi Pico SDK and TinyUSB.

The full texts are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Pass that file on together with the firmware.

PS5 Input Bridge is not connected with Sony, Microsoft, Raspberry Pi or Brook. Their names are only used to say what it works with.
