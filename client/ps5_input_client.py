#!/usr/bin/env python3
"""Drive the controller from another computer over SSH. One file, Python's standard library only.

  python ps5_input_client.py --host pi@raspberrypi.local "tap cross; wait 500; stick l 0 -1 800"
  python ps5_input_client.py --host pi@raspberrypi.local --stdin     one command line per line, one answer per line

Python:
  from ps5_input_client import Pad
  with Pad("pi@raspberrypi.local") as pad:
      pad.tap("cross")
      pad.stick("l", 0, -1, ms=800)
      pad.send("wait 200; trigger r2 1 300")

SSH must work without a password prompt (ssh-copy-id). PS5_INPUT_BRIDGE_HOST sets the default host."""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

REMOTE = "exec ~/.local/bin/ps5-input-bridge send --stdin"


class PadError(RuntimeError):
    """The controller answered with an error, or the connection to the Pi was lost."""


class Pad:
    """A lasting connection. Every command waits until it has been carried out."""

    def __init__(self, host: str | None = None, direct: bool = False, command: list[str] | None = None):
        host = host or os.environ.get("PS5_INPUT_BRIDGE_HOST")
        if not command:
            if not host or host.startswith("-"):
                raise PadError("give the Pi's address, e.g. pi@raspberrypi.local")
            command = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "-o", "ServerAliveInterval=15", host,
                       REMOTE + (" --direct" if direct else "")]
        self._proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                      encoding="utf-8", bufsize=1, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def send(self, line: str) -> str:
        """`ok`. On the direct channel also `menu`: a person has opened a menu, and the input is kept out for 3 seconds."""
        line = " ".join(line.split())
        if not line:
            raise PadError("empty command")
        try:
            self._proc.stdin.write(line + "\n")
            self._proc.stdin.flush()
            reply = self._proc.stdout.readline().strip()
        except (OSError, ValueError):  # ValueError: already closed
            reply = ""
        if not reply:
            raise PadError(f"no answer from the Pi: {self.close()}")
        if reply not in ("ok", "menu"):
            raise PadError(reply)
        return reply

    def tap(self, *buttons: str, ms: int = 80) -> str:
        return self.send(f"tap {'+'.join(buttons)} {int(ms)}")

    def hold(self, *buttons: str, ms: int) -> str:
        return self.send(f"hold {'+'.join(buttons)} {int(ms)}")

    def press(self, *buttons: str) -> str:
        return self.send(f"press {'+'.join(buttons)}")

    def release(self, *buttons: str) -> str:
        return self.send(f"release {'+'.join(buttons) if buttons else 'all'}")

    def stick(self, side: str, x: float, y: float, ms: int | None = None) -> str:
        return self.send(f"stick {side} {x:g} {y:g}" + (f" {int(ms)}" if ms is not None else ""))

    def trigger(self, side: str, value: float, ms: int | None = None) -> str:
        return self.send(f"trigger {side} {value:g}" + (f" {int(ms)}" if ms is not None else ""))

    def wait(self, ms: int) -> str:
        return self.send(f"wait {int(ms)}")

    def neutral(self) -> str:
        return self.send("neutral")

    def close(self) -> str:
        """Ends the connection, and the Pi then releases everything. Returns what ssh complained about."""
        p = self._proc
        if p.stderr.closed:
            return "the connection is closed"
        try:
            p.stdin.close()
        except OSError:
            pass
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
        with p.stdout, p.stderr:
            return p.stderr.read().strip()

    def __enter__(self) -> "Pad":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Drive a PS5 Input Bridge controller from another computer.")
    parser.add_argument("--host", help="the Pi, e.g. pi@raspberrypi.local (default: PS5_INPUT_BRIDGE_HOST)")
    parser.add_argument("--direct", action="store_true", help="straight to the bridge, one program at a time")
    parser.add_argument("--stdin", action="store_true", help="one command line per line on stdin")
    parser.add_argument("line", nargs="*")
    args = parser.parse_args()
    if args.stdin == bool(args.line):
        parser.error("use either a command line or --stdin")
    failed = 0
    try:
        with Pad(args.host, args.direct) as pad:
            for line in sys.stdin if args.stdin else [" ".join(args.line)]:
                if not line.strip():
                    continue
                try:
                    print(pad.send(line), flush=True)
                except PadError as exc:
                    print(exc, flush=True)
                    failed = 1
                    if pad._proc.poll() is not None:
                        return 2
    except (OSError, PadError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return failed


if __name__ == "__main__":
    sys.exit(main())
