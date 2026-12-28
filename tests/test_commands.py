import unittest

from ps5_input_bridge import commands as c
from ps5_input_bridge.commands import ABS_HAT0X, ABS_HAT0Y, ABS_RZ, ABS_X, ABS_Y, ABS_Z, BUTTON_CODES, EV_ABS, EV_KEY


def run(line):
    batches, sleeps = [], []
    state = c.PadState(batches.append, sleeps.append)
    state.run(c.parse(line))
    return batches, sleeps, state


class ParseTest(unittest.TestCase):
    def test_tap_default_and_combo(self):
        batches, sleeps, _ = run("tap cross")
        self.assertEqual((batches, sleeps), ([[(EV_KEY, 304, 1)], [(EV_KEY, 304, 0)]], [0.08]))
        batches, sleeps, _ = run("TAP Square+L1 120")
        self.assertEqual(batches, [[(EV_KEY, 307, 1), (EV_KEY, 310, 1)], [(EV_KEY, 307, 0), (EV_KEY, 310, 0)]])
        self.assertEqual(sleeps, [0.12])

    def test_face_buttons_follow_position(self):
        codes = {name: BUTTON_CODES[name] for name in ("cross", "circle", "square", "triangle")}
        self.assertEqual(codes, {"cross": 304, "circle": 305, "square": 307, "triangle": 308})
        self.assertEqual(sorted(BUTTON_CODES.values()), [304, 305, 307, 308, 310, 311, 314, 315, 316, 317, 318, 704])

    def test_create_alias_and_ps(self):
        batches, _, _ = run("tap create; tap ps")
        self.assertEqual([e for b in batches for e in b], [(EV_KEY, 314, 1), (EV_KEY, 314, 0), (EV_KEY, 316, 1), (EV_KEY, 316, 0)])

    def test_triggers_are_analog(self):
        batches, _, state = run("trigger r2 0.5")
        self.assertEqual(batches, [[(EV_ABS, ABS_RZ, 128)]])
        self.assertIn("r2", state.pressed)
        batches, sleeps, _ = run("hold l2 300")
        self.assertEqual((batches, sleeps), ([[(EV_ABS, ABS_Z, 255)], [(EV_ABS, ABS_Z, 0)]], [0.3]))

    def test_stick_returns_to_centre(self):
        batches, sleeps, _ = run("stick l 1 -1 250")
        self.assertEqual(batches, [[(EV_ABS, ABS_X, 32767), (EV_ABS, ABS_Y, -32767)], [(EV_ABS, ABS_X, 0), (EV_ABS, ABS_Y, 0)]])
        self.assertEqual(sleeps, [0.25])
        batches, sleeps, _ = run("stick right 0.5 0")
        self.assertEqual((batches, sleeps), ([[(EV_ABS, 3, 16384), (EV_ABS, 4, 0)]], []))

    def test_dpad_keeps_opposite_direction(self):
        batches, _, state = run("press up; press down; release down")
        self.assertEqual(batches, [[(EV_ABS, ABS_HAT0Y, -1), (EV_ABS, ABS_HAT0Y, 1), (EV_ABS, ABS_HAT0Y, -1)]])
        self.assertEqual(state.hat[ABS_HAT0Y], -1)
        self.assertEqual(run("tap left 30")[0], [[(EV_ABS, ABS_HAT0X, -1)], [(EV_ABS, ABS_HAT0X, 0)]])

    def test_neutral_releases_everything(self):
        batches, _, state = run("press cross+r1+up; trigger l2 1; stick l 1 0; neutral")
        for event in ((EV_KEY, 304, 0), (EV_KEY, 311, 0), (EV_ABS, ABS_HAT0Y, 0), (EV_ABS, ABS_Z, 0), (EV_ABS, ABS_X, 0)):
            self.assertIn(event, batches[-1])
        self.assertEqual(state.pressed, set())

    def test_release_all_keeps_sticks(self):
        batches, _, _ = run("press cross; stick l 1 0; release all")
        self.assertNotIn((EV_ABS, ABS_X, 0), batches[-1])
        self.assertIn((EV_KEY, 304, 0), batches[-1])

    def test_wait_ping_and_blank_parts(self):
        self.assertEqual(run("ping; ; wait 1500")[:2], ([], [1.5]))

    def test_errors(self):
        for line in ("tap", "tap jump", "hold cross", "stick l 2 0", "stick l nan 0", "stick x 0 0", "trigger r1 1", "wait 60001", "wait -1", "wait soon",
                     "release", "neutral now", "fire", "tap cross; tap jump"):
            with self.subTest(line=line), self.assertRaises(c.CommandError):
                c.parse(line)

    def test_letting_go(self):
        for line, only in (("neutral", True), ("release all; release cross", True), ("tap cross", False), ("wait 5", False), ("stick l 0 0", False)):
            self.assertEqual(c.only_lets_go(c.parse(line)), only, line)


if __name__ == "__main__":
    unittest.main()
