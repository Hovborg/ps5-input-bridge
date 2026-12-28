"""The SSH client against a stand-in for `ps5-input-bridge send --stdin`."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "client"))
from ps5_input_client import Pad, PadError  # noqa: E402
from ps5_input_bridge.commands import parse  # noqa: E402

STAND_IN = """
import sys
for line in sys.stdin:
    line = line.strip()
    if line == 'neutral': sys.exit('gone')
    print({'press up': 'menu', 'press down': 'offline', 'press left': 'error: no'}.get(line, 'ok'), flush=True)
"""


class ClientTest(unittest.TestCase):
    def test_builds_lines_the_parser_understands(self):
        sent = []
        pad = Pad.__new__(Pad)
        pad.send = sent.append
        pad.tap("cross", "l1", ms=50)
        pad.hold("r2", ms=400)
        pad.stick("l", 0, -1, ms=800)
        pad.stick("r", 0.25, 0)
        pad.trigger("l2", 0.5)
        pad.release()
        pad.release("up")
        self.assertEqual(sent, ["tap cross+l1 50", "hold r2 400", "stick l 0 -1 800", "stick r 0.25 0", "trigger l2 0.5", "release all", "release up"])
        for line in sent:
            parse(line)

    def test_answers(self):
        with Pad(command=[sys.executable, "-c", STAND_IN]) as pad:
            self.assertEqual((pad.tap("cross"), pad.press("up")), ("ok", "menu"))
            for button in ("down", "left"):
                with self.assertRaises(PadError):
                    pad.press(button)
            with self.assertRaisesRegex(PadError, "gone"):
                pad.neutral()
            with self.assertRaisesRegex(PadError, "closed"):
                pad.neutral()

    def test_needs_a_host(self):
        for host in (None, "", "-oProxyCommand=x"):
            with self.assertRaises(PadError):
                Pad(host)


if __name__ == "__main__":
    unittest.main()
