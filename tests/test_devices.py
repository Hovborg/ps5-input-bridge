"""The whole way with a real virtual controller from the Linux kernel, and a pseudo terminal in place of the Pico.

Runs only where /dev/uinput can be used, normally the Raspberry Pi. The controller gets a name of its own here, so a bridge that is
really running does not pick it up, and nothing reaches a console."""
import contextlib
import importlib.util
import io
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest import mock

from ps5_input_bridge import bridge, pad
from ps5_input_bridge.config import READY_FLAG, runtime_path
from ps5_input_bridge.link import PicoLink, RELEASED, state

USABLE = os.access("/dev/uinput", os.W_OK) and all(importlib.util.find_spec(name) for name in ("evdev", "serial"))


@unittest.skipUnless(USABLE, "needs /dev/uinput, python3-evdev and python3-serial")
class DevicesTest(unittest.TestCase):
    def test_from_a_command_to_the_wire(self):
        name, stop, seen = f"PS5 Input Bridge test {os.getpid()}", threading.Event(), []
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)

        def flag(up):
            path = Path(runtime_path(READY_FLAG))
            path.touch() if up else path.unlink(missing_ok=True)

        def pico():
            data = b""
            while not stop.is_set():
                data = (data + os.read(master, 4096))[-8192:]
                while (i := data.find(b"\xa5")) >= 0 and len(data) - i >= 16:
                    seen.append(data[i + 2:i + 14])
                    data = data[i + 16:]

        def wait(expected):
            end = time.monotonic() + 3
            while not seen or seen[-1] != expected:
                self.assertLess(time.monotonic(), end, f"expected {expected.hex()}, last {seen and seen[-1].hex()}")
                time.sleep(.002)

        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, XDG_RUNTIME_DIR=folder), \
                mock.patch.object(pad, "DEVICE_NAME", name), mock.patch.object(bridge, "DEVICE_NAME", name), \
                mock.patch.object(bridge, "log", lambda text: None), bridge.channel() as server:
            paths = runtime_path("program.sock"), runtime_path("remote.sock")
            server.bind(bridge.direct_address())
            server.listen(1)
            server.setblocking(False)
            pads = bridge.Controllers(most=0)  # never the real DualSenses
            stats = dict(program=0, both=0, sent=0, slips=0, unread=0, gaps=0)
            link = PicoLink(os.ttyname(slave))
            threads = [threading.Thread(target=t, args=a, daemon=True) for t, a in (
                (pico, ()), (pad.serve, (*paths, pad.make_device, stop)),
                (bridge.relay, (pads, server, bridge.Output(link), lambda: not stop.is_set(), stats, flag)))]
            for t in threads:
                t.start()
            try:
                end = time.monotonic() + 8
                while not os.path.exists(runtime_path(READY_FLAG)):
                    self.assertLess(time.monotonic(), end, "the bridge did not find the virtual controller")
                    time.sleep(.02)
                program, person = pad.connect(paths[0], 3), pad.connect(paths[1], 3)
                with program, person:
                    def say(sock, line):
                        sock.sendall(line.encode() + b"\n")
                        self.assertEqual(sock.recv(100), b"ok\n")
                    say(program, "press square; stick l 1 -1; trigger r2 1")
                    wait(state(["square"], r2=255, lx=32767, ly=32767))
                    say(person, "trigger l2 0.5; press up")  # brakes: the program's gas goes
                    wait(state(["square", "up"], l2=128, lx=32767, ly=32767))
                    say(person, "neutral")
                    wait(state(["square"], r2=255, lx=32767, ly=32767))
                wait(RELEASED)  # both connections are gone
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    self.assertEqual(bridge.send_direct(["tap triangle 60", "hold touchpad 60"]), 0)
                self.assertEqual(out.getvalue().split(), ["ok", "ok"])
                self.assertIn(state(["triangle"]), seen)
                self.assertIn(state(["share"]), seen)
                wait(RELEASED)
                self.assertEqual(stats["gaps"], 0)
            finally:
                stop.set()
                for t in threads[1:]:
                    t.join(3)
                pads.close()
                link.ser.close()
                os.write(slave, b"\0")  # lets the reader end
                threads[0].join(3)


if __name__ == "__main__":
    unittest.main()
