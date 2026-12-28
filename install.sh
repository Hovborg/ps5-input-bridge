#!/bin/bash
# Sets TandemPad up on the Raspberry Pi, from the folder it was cloned to. Safe to run again after `git pull`.
#   ./install.sh             install and start
#   ./install.sh --remove    stop and take the services away again
set -euo pipefail
DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
UNITS="$HOME/.config/systemd/user"
SERVICES=(tandempad-pad.service tandempad-bridge.service)

if [ "$(id -u)" = 0 ]; then echo "Run this as your normal user. It asks for sudo itself."; exit 1; fi
case "$DIR" in *[[:space:]%@]*) echo "Move the folder to a path without spaces, % and @."; exit 1;; esac

if [ "${1:-}" = --remove ]; then
  systemctl --user disable --now "${SERVICES[@]}" 2>/dev/null || true
  rm -f "${SERVICES[@]/#/$UNITS/}" "$HOME/.local/bin/tandempad"
  systemctl --user daemon-reload
  sudo rm -f /etc/udev/rules.d/60-tandempad-uinput.rules /etc/modules-load.d/tandempad.conf
  echo "Removed. Your settings in ~/.config/tandempad and this folder are still here."
  exit 0
fi

python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "Python 3.11 or newer is needed."; exit 1; }
python3 -c 'import evdev, serial' 2>/dev/null || sudo apt-get install -y python3-evdev python3-serial
command -v bluetoothctl >/dev/null || sudo apt-get install -y bluez

sudo install -m 644 "$DIR/udev/60-tandempad-uinput.rules" /etc/udev/rules.d/
echo uinput | sudo tee /etc/modules-load.d/tandempad.conf >/dev/null
sudo modprobe uinput
sudo udevadm control --reload
sudo udevadm trigger --name-match=uinput

missing=()
for group in input dialout; do id -nG | tr ' ' '\n' | grep -qx "$group" || missing+=("$group"); done
if [ ${#missing[@]} -gt 0 ]; then
  sudo usermod -aG "$(IFS=,; echo "${missing[*]}")" "$USER"
fi

mkdir -p "$UNITS" "$HOME/.local/bin"
for unit in "${SERVICES[@]}"; do sed "s|@DIR@|$DIR|g" "$DIR/systemd/$unit" > "$UNITS/$unit"; done
ln -sfn "$DIR/bin/tandempad" "$HOME/.local/bin/tandempad"
sudo loginctl enable-linger "$USER"  # run without anybody being logged in
systemctl --user daemon-reload
systemctl --user enable "${SERVICES[@]}"

if [ ${#missing[@]} -gt 0 ]; then
  echo "You were added to: ${missing[*]}. Restart the Pi, and the services start by themselves."
  exit 0
fi
systemctl --user restart "${SERVICES[@]}"
sleep 3
"$DIR/bin/tandempad" status || echo "Not ready yet. Look at: journalctl --user -u tandempad-bridge -n 20"
