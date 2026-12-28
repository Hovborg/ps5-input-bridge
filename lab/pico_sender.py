#!/usr/bin/env python3
"""Runs on the Raspberry Pi and sends test input to the Pico, while the Pico is plugged into a Mac and NOT into the console.

  pattern               every button, trigger and stick, one at a time
  stream --seconds 10   1000 messages a second, to find errors on the wire
  udp HOST:PORT --key   take states from the network, to measure the delay

Stop the bridge first: systemctl --user stop ps5-input-bridge"""
from __future__ import annotations

import argparse
import hmac
import json
from pathlib import Path
import select
import signal
import socket
import struct
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lab.steps import all_steps  # noqa: E402
from ps5_input_bridge.link import PULSE_S, PicoLink, RELEASED, find_port, state  # noqa: E402


def hold(link: PicoLink, seconds: float) -> None:
    end = time.monotonic() + seconds
    while (left := end - time.monotonic()) > 0:
        time.sleep(min(left, PULSE_S))
        link.pulse()


def pattern(link: PicoLink, step_s: float) -> None:
    link.send(RELEASED)
    hold(link, 0.3)
    for _, s in all_steps():
        link.send(s)
        hold(link, step_s)
        link.send(RELEASED)
        hold(link, step_s)


def stream(link: PicoLink, seconds: float) -> None:
    start = following = time.monotonic()
    i = 0
    while time.monotonic() - start < seconds:
        i += 1
        link.send(state(r2=i & 255, lx=(i * 7919) % 65536 - 32768, ry=(i * 104729) % 65536 - 32768))
        following += 0.001
        time.sleep(max(0.0, following - time.monotonic()))


def udp(link: PicoLink, address: str, key: bytes, seconds: float) -> None:
    host, port = address.rsplit(":", 1)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind((host, int(port)))
    print("ready", flush=True)
    end, last = time.monotonic() + seconds, 0.0
    while time.monotonic() < end:
        if select.select([s], [], [], PULSE_S)[0]:
            data, sender = s.recvfrom(64)
            arrived = time.monotonic_ns()
            if len(data) != 24 or not hmac.compare_digest(data[:8], key):
                continue
            link.send(data[12:])
            s.sendto(data[8:12] + struct.pack("<qq", arrived, time.monotonic_ns()), sender)
            last = time.monotonic()
        else:
            if link.current != RELEASED and time.monotonic() - last > 0.1:
                link.current = RELEASED  # the network is gone: let go of everything
            link.pulse()


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", default="", help="the Debug Probe's serial port, if there is more than one")
    u = p.add_subparsers(dest="what", required=True)
    m = u.add_parser("pattern")
    m.add_argument("--step-ms", type=float, default=40)
    s = u.add_parser("stream")
    s.add_argument("--seconds", type=float, default=10)
    n = u.add_parser("udp")
    n.add_argument("address")
    n.add_argument("--key", required=True, help="16 hex digits, the same on both sides")
    n.add_argument("--seconds", type=float, default=60)
    a = p.parse_args()

    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGHUP, stop)
    if not (port := find_port(a.port)):
        print("No Debug Probe found", file=sys.stderr)
        return 2
    link = PicoLink(port)
    try:
        if a.what == "pattern":
            pattern(link, a.step_ms / 1000)
        elif a.what == "stream":
            stream(link, a.seconds)
        else:
            udp(link, a.address, bytes.fromhex(a.key), a.seconds)
        print(json.dumps({"sent": link.sent}), flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            link.close()
        except OSError:
            pass  # the probe is gone; the Pico lets go of everything itself
    return 0


if __name__ == "__main__":
    sys.exit(main())
