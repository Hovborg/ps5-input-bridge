# Lab tools

They check and time the wire and the Pico with a Mac in the console's place. The console is never involved.

**Before:** unplug the Pico from the adapter and plug it into the Mac. Leave the three wires on. On the Pi: `systemctl --user stop ps5-input-bridge`.

**On the Mac, once:**

```bash
brew install libusb
python3 -m venv ~/ps5-input-bridge-lab && ~/ps5-input-bridge-lab/bin/pip install pyusb
cc -O2 -o lab/hid_reader_macos lab/hid_reader_macos.c -framework IOKit -framework CoreFoundation
```

The first run asks for permission to read input devices (System Settings → Privacy & Security → Input Monitoring).

| What | On the Mac, first | On the Pi, then |
|---|---|---|
| The Pico's own counters | `~/ps5-input-bridge-lab/bin/python lab/pico_reader_macos.py status` | |
| Every button and axis | `… pico_reader_macos.py pattern` | `python3 lab/pico_sender.py pattern` |
| Errors on the wire | `… pico_reader_macos.py stream --seconds 9` | `python3 lab/pico_sender.py stream --seconds 12` |
| Everything released when the Pi stops | `… pico_reader_macos.py stop` | `timeout -s KILL 3 python3 lab/pico_sender.py stream` |
| Delay | `… pico_reader_macos.py udp PI-ADDRESS:5005 --key 0123456789abcdef` | `python3 lab/pico_sender.py udp PI-ADDRESS:5005 --key 0123456789abcdef` (start this one first) |

Pick a key of your own for the delay test: anybody on the network who knows it can press buttons while the test runs.

**After:** put the Pico back in the adapter, and `systemctl --user start ps5-input-bridge` on the Pi.
