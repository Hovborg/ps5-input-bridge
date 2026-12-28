import binascii
import struct
import unittest

from lab.steps import all_steps
from ps5_input_bridge.link import BUTTONS, EvdevState, PicoLink, RELEASED, ReturnWire, pack, state

KNOWN = "a5470110c8640080ff7f0102030409dc"


class FakeSerial:
    def __init__(self):
        self.out, self.is_open = [], True

    def write(self, b):
        self.out.append(bytes(b))

    def flush(self):
        pass

    def close(self):
        self.is_open = False


class LinkTest(unittest.TestCase):
    def test_known_message(self):
        """The same bytes are in firmware/test_protocol.c, so both sides agree."""
        b = pack(1, 7, state(["cross", "up"], 200, 100, -32768, 32767, 513, 1027))
        self.assertEqual((b.hex(), len(b)), (KNOWN, 16))

    def test_limits(self):
        self.assertEqual(struct.unpack("<HBBhhhh", state(l2=999, r2=-5, lx=99999, ly=-99999)), (0, 255, 0, 32767, -32768, 0, 0))
        with self.assertRaises(ValueError):
            pack(1, 0, b"short")

    def test_number_wraps_around(self):
        f = FakeSerial()
        link = PicoLink(ser=f)
        for _ in range(65):
            link.pulse()
        self.assertEqual([x[1] & 63 for x in f.out][-2:], [63, 0])

    def test_close_releases_everything(self):
        f = FakeSerial()
        link = PicoLink(ser=f)
        link.send(state(["cross"]))
        link.close()
        self.assertEqual(f.out[-1][2:14], RELEASED)
        self.assertFalse(f.is_open)

    def test_reconnect(self):
        link = PicoLink(ser=FakeSerial())
        link.send(state(["r1"]))
        answers = [OSError("gone"), FakeSerial()]

        def open_():
            x = answers.pop(0)
            if isinstance(x, Exception):
                raise x
            return x
        link._open = open_
        self.assertFalse(link.reconnect())
        self.assertTrue(link.reconnect())
        link.pulse()
        self.assertEqual((link.ser.out[-1][2:14], link.dropouts), (state(["r1"]), 1))

    def test_evdev(self):
        e = EvdevState()
        for event in ((1, 304, 1), (1, 311, 1), (3, 5, 191), (3, 0, -32768), (1, 999, 1), (3, 40, 7)):
            e.feed(*event)
        self.assertEqual((e.down, e.axes[5], e.axes[0]), ({"cross", "r1"}, 191, -32768))
        e.feed(1, 304, 0)
        self.assertEqual(e.down, {"r1"})

    def test_the_lab_pattern_covers_everything(self):
        steps = [x for _, x in all_steps()]
        self.assertEqual(len(set(steps)), len(steps))
        self.assertNotIn(RELEASED, steps)
        self.assertEqual({struct.unpack_from("<H", x)[0] for x in steps[:len(BUTTONS)]}, {1 << b for b in BUTTONS.values()})

    def test_return_wire(self):
        def status(usb=3, crc=0):
            middle = bytes([3 << 6 | 5]) + struct.pack("<BB5H", 3, usb, 1, 2, 3, 4, 5)
            return b"\xa5" + middle + struct.pack("<H", binascii.crc_hqx(middle, 0xFFFF) ^ crc)
        r = ReturnWire()
        self.assertEqual((r.feed(b"", 0), r.ok(0)), ("", True))  # not connected
        self.assertEqual((r.feed(b"\xa5\x00" * 40 + status(crc=1), 1), r.ok(1)), ("", True))
        self.assertEqual((r.feed(status()[:7], 2), r.feed(status()[7:], 2)), ("", "The Pico answers"))
        self.assertEqual(r.counts, dict(safe_stops=1, bad=2, gaps=3, uart_errors=4, sent=5, version=3))
        self.assertEqual((r.feed(status(), 2.1), r.ok(2.5)), ("", True))
        self.assertEqual((r.feed(status(usb=1), 2.6), r.ok(2.6)), ("The Pico answers, but nothing collects its reports", False))
        self.assertEqual((r.feed(b"", 3.2), r.ok(3.2)), ("The Pico does not answer", False))


if __name__ == "__main__":
    unittest.main()
