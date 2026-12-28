"""Messages between the Raspberry Pi and the Pico 2 W through the Debug Probe. Same format as in firmware/protocol.h."""
from __future__ import annotations

import binascii
import glob
import struct

PROBE = "/dev/serial/by-id/usb-Raspberry_Pi_Debug_Probe*-if01"
BAUD = 2_000_000
PULSE_S = 0.005  # the state is repeated this often, so the Pico knows the connection is alive
STATE, COMMAND, STATUS = 1, 2, 3
BOOTLOADER = b"ENTERBOOTSEL"

# Bits in the Xbox 360 controller's button field. The adapter translates by position: A = cross, B = circle.
BUTTONS = {
    "up": 0, "down": 1, "left": 2, "right": 3, "options": 4, "share": 5, "l3": 6, "r3": 7,
    "l1": 8, "r1": 9, "ps": 10, "cross": 12, "circle": 13, "square": 14, "triangle": 15,
}


def find_port(configured: str = "") -> str | None:
    """The serial port to use, or None while the probe is not plugged in."""
    found = sorted(glob.glob(configured or PROBE))
    if len(found) > 1:
        raise RuntimeError(f"{len(found)} Debug Probes found. Set `port` in the config file")
    return found[0] if found else None


def _i16(v: float) -> int:
    return max(-32768, min(32767, int(v)))


def _u8(v: float) -> int:
    return max(0, min(255, int(v)))


def state(buttons=(), l2: int = 0, r2: int = 0, lx: int = 0, ly: int = 0, rx: int = 0, ry: int = 0) -> bytes:
    """12 bytes. The sticks are -32768..32767 with up as positive, L2 and R2 are 0..255."""
    bits = 0
    for name in buttons:
        bits |= 1 << BUTTONS[name]
    return struct.pack("<HBBhhhh", bits, _u8(l2), _u8(r2), _i16(lx), _i16(ly), _i16(rx), _i16(ry))


RELEASED = state()


def pack(kind: int, number: int, payload: bytes) -> bytes:
    if len(payload) != 12:
        raise ValueError("the payload must be 12 bytes")
    middle = bytes([kind << 6 | number & 63]) + payload
    return b"\xa5" + middle + struct.pack("<H", binascii.crc_hqx(middle, 0xFFFF))


class PicoLink:
    """Open connection to the Pico. `send` is immediate; keep calling `pulse`, or the Pico lets go of everything after 0.1 s."""

    def __init__(self, port: str = "", ser=None):
        self.port = port
        self.ser, self.number, self.current = ser or self._open(), 0, RELEASED
        self.sent = self.dropouts = 0

    def _open(self):
        import serial
        return serial.Serial(self.port, BAUD, timeout=0, write_timeout=0.05, exclusive=True)

    def reconnect(self) -> bool:
        """After a USB dropout. False while the probe is gone. The Pico has released everything by itself meanwhile."""
        for close in ("reset_output_buffer", "close"):  # otherwise close may wait for old messages
            try:
                getattr(self.ser, close)()
            except Exception:  # termios.error is not an OSError
                pass
        try:
            self.ser = self._open()
        except Exception:  # serial.SerialException, OSError or termios.error in the middle of plugging in
            return False
        self.dropouts += 1
        return True

    def send(self, new: bytes) -> None:
        self.current = new
        self.pulse()

    def pulse(self) -> None:
        self.ser.write(pack(STATE, self.number, self.current))
        self.number = (self.number + 1) & 63
        self.sent += 1

    def read(self) -> bytes:
        """What the Pico has sent back. Empty without the return wire."""
        return self.ser.read(256)

    def enter_bootloader(self) -> None:
        self.ser.write(pack(COMMAND, self.number, BOOTLOADER))
        self.ser.flush()

    def close(self) -> None:
        try:
            self.send(RELEASED)
            self.ser.flush()
        finally:
            self.ser.close()


class ReturnWire:
    """The Pico's status through the return wire (GP4, pin 6, to the probe's RX). Arrives ten times a second."""
    SILENT_S = 0.5

    def __init__(self) -> None:
        self.buf, self.seen_at, self.usb, self.counts, self.reported = b"", None, False, {}, None

    def feed(self, data: bytes, now: float) -> str:
        """Take what was read. Returns a line for the log when something has changed."""
        self.buf = (self.buf + data)[-256:]
        while (i := self.buf.find(b"\xa5")) >= 0 and len(self.buf) - i >= 16:
            b, self.buf = self.buf[i:i + 16], self.buf[i + 1:]
            if struct.unpack("<H", b[14:])[0] == binascii.crc_hqx(b[1:14], 0xFFFF) and b[1] >> 6 == STATUS:
                self.buf = self.buf[15:]
                version, flags, *rest = struct.unpack("<BB5H", b[2:14])
                self.seen_at, self.usb = now, bool(flags & 2)
                self.counts = dict(zip(("safe_stops", "bad", "gaps", "uart_errors", "sent"), rest), version=version)
        if self.seen_at is None:
            return ""
        if now - self.seen_at > self.SILENT_S:
            line = "The Pico does not answer"
        else:
            line = "The Pico answers" if self.usb else "The Pico answers, but nothing collects its reports"
        changed, self.reported = line != self.reported, line
        return line if changed else ""

    def ok(self, now: float) -> bool:
        """Without the return wire nobody knows, and then the way through is taken to be good."""
        return self.seen_at is None or self.usb and now - self.seen_at <= self.SILENT_S

    def __str__(self) -> str:
        return f"pico={self.counts}" if self.counts else "pico=no return wire"


# --- from a controller on the Pi (evdev, same layout as Linux' xpad driver) ---
_KEYS = {304: "cross", 305: "circle", 307: "square", 308: "triangle", 310: "l1", 311: "r1",
         314: "share", 315: "options", 316: "ps", 317: "l3", 318: "r3", 704: "touchpad"}


class EvdevState:
    """Collects evdev events into what is held right now."""

    def __init__(self) -> None:
        self.down: set[str] = set()
        self.axes = {0: 0, 1: 0, 2: 0, 3: 0, 4: 0, 5: 0, 16: 0, 17: 0}

    def feed(self, etype: int, code: int, value: int) -> None:
        if etype == 1 and code in _KEYS:
            (self.down.add if value else self.down.discard)(_KEYS[code])
        elif etype == 3 and code in self.axes:
            self.axes[code] = value
