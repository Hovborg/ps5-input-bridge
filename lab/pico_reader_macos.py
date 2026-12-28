#!/usr/bin/env python3
"""Runs on the Mac the Pico is plugged into. Reads through macOS' own Xbox driver (hid_reader_macos) and the Pico's counters over USB.

  status        the Pico's own counters
  pattern       waits for `pico_sender.py pattern` and checks every step
  stream        counts errors while `pico_sender.py stream` runs
  stop          checks that everything is released when the messages stop
  udp HOST:PORT measures the delay through `pico_sender.py udp`

Needs pyusb and libusb (brew install libusb; pip install pyusb) and the compiled hid_reader_macos.c next to this file."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import queue
import socket
import statistics
import struct
import subprocess
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lab.steps import all_steps  # noqa: E402
from ps5_input_bridge.link import RELEASED, state  # noqa: E402

STATUS = struct.Struct("<BBHIIIIII")
FIELDS = ("version", "active", "safe_stops", "good", "bad", "gaps", "uart_errors", "sent", "uptime_ms")


class Pico:
    def __init__(self) -> None:
        import usb.backend.libusb1
        import usb.core
        backend = usb.backend.libusb1.get_backend(find_library=lambda _: "/opt/homebrew/lib/libusb-1.0.dylib")
        self.d = usb.core.find(idVendor=0x045E, idProduct=0x028E, backend=backend)
        if self.d is None:
            raise SystemExit("The Pico was not found as a controller on this computer.")
        self.q: queue.SimpleQueue = queue.SimpleQueue()
        self.p = subprocess.Popen([str(Path(__file__).with_name("hid_reader_macos"))], stdout=subprocess.PIPE, text=True)
        if self.p.stdout.readline().strip() != "ready":
            raise SystemExit("Cannot read the controller.")
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        for line in self.p.stdout:
            t, h = line.split()
            self.q.put((int(t), bytes.fromhex(h)))

    def close(self) -> None:
        self.p.kill()

    def status(self) -> dict:
        return dict(zip(FIELDS, STATUS.unpack(bytes(self.d.ctrl_transfer(0xC0, 0x42, 0, 0, STATUS.size, 500)))))

    def read(self, ms: int = 200) -> tuple[int, bytes] | None:
        try:
            t, r = self.q.get(timeout=ms / 1000)
        except queue.Empty:
            return None
        if len(r) != 20 or r[:2] != b"\x00\x14" or any(r[14:]):
            raise SystemExit(f"Wrong report: {r.hex()}")
        return t, r[2:14]


def pattern(p: Pico, seconds: float) -> int:
    expected = []
    for name, s in all_steps():
        expected += [(name, s), ("release " + name, RELEASED)]
    seen, last, end = [], RELEASED, time.monotonic() + seconds
    while len(seen) < len(expected) and time.monotonic() < end:
        r = p.read()
        if r and r[1] != last:
            last = r[1]
            seen.append(last)
    wrong = [f"{n}: expected {s.hex()}, got {g.hex()}" for (n, s), g in zip(expected, seen) if s != g]
    print(json.dumps({"steps": len(expected), "received": len(seen), "wrong": len(wrong), "first_errors": wrong[:3]}))
    return int(bool(wrong) or len(seen) != len(expected))


def stream(p: Pico, seconds: float) -> int:
    # The Debug Probe changes speed when the port is opened, and that gives one glitch on the wire. Count from after it.
    if p.read(8000) is None:
        print(json.dumps({"reports_read": 0}))
        return 1
    time.sleep(0.2)
    before, end, times = p.status(), time.monotonic() + seconds, []
    while time.monotonic() < end:
        if r := p.read(50):
            times.append(r[0])
    after = p.status()
    out = {k: after[k] - before[k] for k in FIELDS[2:8]}
    between = [(b - a) / 1e6 for a, b in zip(times, times[1:]) if b - a < 50e6]
    if between:
        out |= {"reports_read": len(times), "ms_between_median": round(statistics.median(between), 2)}
    print(json.dumps(out))
    return int(bool(out["bad"] or out["gaps"] or out["uart_errors"]) or not out["good"])


def stop(p: Pico, seconds: float) -> int:
    """The sender is killed in the middle of a stream. Measure from the last report to the one where everything is released."""
    end, last = time.monotonic() + seconds, None
    while time.monotonic() < end:
        r = p.read(50)
        if r is None:
            continue
        if last and last[1] != RELEASED and r[1] == RELEASED:
            ms = (r[0] - last[0]) / 1e6
            active = p.status()["active"]
            print(json.dumps({"all_released_after_ms": round(ms, 1), "active": active}))
            return int(not 90 < ms < 130 or bool(active))
        last = r
    print(json.dumps({"all_released": False}))
    return 1


def udp(p: Pico, address: str, key: bytes, count: int) -> int:
    host, port = address.rsplit(":", 1)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(0.3)
    usb_time: dict[bytes, int] = {}
    running = True

    def reader():
        while running:
            if r := p.read(100):
                usb_time.setdefault(r[1], r[0])
    thread = threading.Thread(target=reader, daemon=True)
    thread.start()
    samples, lost = [], 0
    for i in range(count):
        sample = state(lx=i * 60 - 30000, r2=i & 255 | 1)
        number = struct.pack("<I", i)
        t0 = time.monotonic_ns()
        s.sendto(key + number + sample, (host, int(port)))
        try:
            while True:
                answer = s.recv(64)
                if answer[:4] == number:
                    break
        except TimeoutError:
            lost += 1
            continue
        t3 = time.monotonic_ns()
        arrived, left = struct.unpack("<qq", answer[4:20])
        samples.append((sample, t0, arrived, left, t3))
        time.sleep(0.017 + (i * 7 % 10) / 1000)
    time.sleep(0.2)
    running = False
    thread.join()
    if not samples:
        print(json.dumps({"samples": 0, "lost_on_network": lost}))
        return 1
    # The Pi's clock is found from the fastest answers. The uncertainty is at most half of the shortest round trip.
    fastest = sorted(samples, key=lambda m: (m[4] - m[1]) - (m[3] - m[2]))[:max(5, len(samples) // 20)]
    skew = statistics.median(((m[2] - m[1]) + (m[3] - m[4])) / 2 for m in fastest)
    uncertainty = min((m[4] - m[1]) - (m[3] - m[2]) for m in samples) / 2e6
    wire = sorted((usb_time[m[0]] - (m[2] - skew)) / 1e6 for m in samples if m[0] in usb_time)
    whole = sorted((usb_time[m[0]] - m[1]) / 1e6 for m in samples if m[0] in usb_time)
    net = sorted(((m[4] - m[1]) - (m[3] - m[2])) / 1e6 for m in samples)

    def quantile(values, q):
        return round(values[min(len(values) - 1, int(len(values) * q))], 2)

    def summary(values):
        return {"median": quantile(values, .5), "95 %": quantile(values, .95), "worst": quantile(values, 1)} if values else None
    print(json.dumps({"samples": len(samples), "lost_on_network": lost, "not_seen_on_usb": len(samples) - len(wire), "pi_to_usb_ms": summary(wire),
                      "uncertainty_ms": round(uncertainty, 2), "whole_way_ms": summary(whole), "network_round_trip_ms": summary(net)}))
    return int(not wire or len(samples) != len(wire))


def main() -> int:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("what", choices=("status", "pattern", "stream", "stop", "udp"))
    a.add_argument("address", nargs="?")
    a.add_argument("--key", default="", help="16 hex digits, the same on both sides")
    a.add_argument("--seconds", type=float, default=15)
    a.add_argument("--count", type=int, default=600)
    v = a.parse_args()
    if v.what == "udp" and not (v.address and len(v.key) == 16):
        a.error("udp needs HOST:PORT and --key with 16 hex digits")
    p = Pico()
    print("ready", flush=True)
    try:
        if v.what == "status":
            print(json.dumps(p.status()))
            return 0
        if v.what == "udp":
            return udp(p, v.address, bytes.fromhex(v.key), v.count)
        return {"pattern": pattern, "stream": stream, "stop": stop}[v.what](p, v.seconds)
    finally:
        p.close()


if __name__ == "__main__":
    sys.exit(main())
