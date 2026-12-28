"""The mix of a person and a program, and the service with real sockets. Needs neither evdev nor a console."""
import faulthandler
import os
import signal
import socket
import tempfile
import threading
import time
import types
import unittest

from ps5_input_bridge import pad
from ps5_input_bridge.commands import ABS_HAT0Y, ABS_RX, ABS_RZ, ABS_X, ABS_Y, ABS_Z, BUTTON_CODES, EV_ABS, EV_KEY, PadState, parse
from ps5_input_bridge.config import READY_FLAG, runtime_path


class Both:
    """A program and a person on the same mixer. The clock only moves when the test says so."""

    def __init__(self):
        self.now, self.out, self.batches = 100.0, {}, []
        self.mixer = pad.Mixer(self._emit, lambda: self.now)
        self.program, self.person = (PadState(lambda events, layer=layer: self.mixer.feed(layer, events), self._sleep)
                                     for layer in (self.mixer.program, self.mixer.remote))

    def _emit(self, events):
        self.batches.append(events)
        self.out.update({(etype, code): value for etype, code, value in events})

    def _sleep(self, seconds):
        self.now += seconds

    def wait(self, seconds):
        """As in serve(): a look 20 times a second."""
        for _ in range(round(seconds / 0.05)):
            self.now += 0.05
            self.mixer.refresh()

    def axes(self, *codes):
        return tuple(round(self.out.get((EV_ABS, code), 0) / (255 if code in (ABS_Z, ABS_RZ) else 32767), 2) for code in codes)

    def left(self):
        return self.axes(ABS_X, ABS_Y)

    def triggers(self):
        return self.axes(ABS_Z, ABS_RZ)

    def buttons(self):
        return {name for name, code in BUTTON_CODES.items() if self.out.get((EV_KEY, code))}


class TogetherTest(unittest.TestCase):
    def setUp(self):
        self.t = Both()

    def program(self, line):
        self.t.program.run(parse(line))

    def person(self, line):
        self.t.person.run(parse(line))

    def test_a_program_alone_passes_unchanged(self):
        """Same values in the same order when nobody else touches anything."""
        lines = ("stick l 0.1 0; trigger r2 1", "tap square+l1 40", "stick l -0.02 0.3; trigger l2 0.5; press cross+up", "press left; release up",
                 "stick r 0.35 0 60; wait 40; stick r -0.35 0 60; neutral", "hold r2 300", "press cross+r1; stick l 1 -1", "press l1+r1+l3+r3",
                 "release all", "neutral")
        direct, seen = [], {}
        plain = PadState(direct.append, lambda _: None)
        for line in lines:
            plain.run(parse(line))
            self.program(line)
        changed = []
        for batch in direct:  # the kernel only passes on changes
            if kept := {event for event in batch if seen.get(event[:2], 0) != event[2]}:
                changed.append(kept)
            seen.update({event[:2]: event[2] for event in batch})
        self.assertEqual([set(batch) for batch in self.t.batches], changed)

    def test_a_person_alone_passes_unchanged(self):
        """Including small movements that are not enough to take anything from the program."""
        self.person("stick l 0.05 -0.03; trigger r2 0.03; press circle")
        self.assertEqual((self.t.left(), self.t.triggers(), self.t.buttons()), ((.05, -.03), (0, .03), {"circle"}))
        self.person("neutral")
        self.assertEqual((self.t.left(), self.t.triggers(), self.t.buttons()), ((0, 0), (0, 0), set()))

    def test_the_person_steers_and_the_program_keeps_the_gas(self):
        self.program("stick l -0.6 0; trigger r2 1")
        self.person("stick l 0.4 0")  # smaller than the program's, but the person's counts
        self.assertEqual((self.t.left(), self.t.triggers()), ((.4, 0), (0, 1)))
        self.program("stick l -0.9 0")
        self.assertEqual(self.t.left(), (.4, 0))
        self.person("stick l 0 0")
        self.t.wait(.1)
        self.assertEqual(self.t.left(), (0, 0))  # a move through the centre must not give a jerk from the program
        self.t.wait(.3)
        self.assertEqual(self.t.left(), (-.9, 0))  # the program carries on, even though it has sent nothing new

    def test_a_light_hold_still_belongs_to_the_person(self):
        self.program("stick l -0.6 0; trigger r2 1")
        self.person("stick l 0.5 0")
        self.person("stick l 0.12 0")
        self.t.wait(5)
        self.assertEqual((self.t.left(), self.t.triggers()), ((.12, 0), (0, 1)))
        self.person("stick l 0.06 0")  # a real controller can rest this far from the centre
        self.t.wait(.4)
        self.assertEqual(self.t.left(), (-.6, 0))
        self.person("stick l 0.12 0")  # and then this is not a new grip
        self.t.wait(.4)
        self.assertEqual(self.t.left(), (-.6, 0))

    def test_only_what_was_taken_decides_when_it_is_let_go(self):
        """A stick resting a little off centre must not keep the triggers."""
        self.program("stick l -0.6 0; trigger r2 1")
        self.person("stick r 0.1 0; trigger l2 1")
        self.assertEqual(self.t.triggers(), (1, 0))
        self.person("trigger l2 0")
        self.t.wait(.4)
        self.assertEqual(self.t.triggers(), (0, 1))

    def test_a_resting_thumb_does_not_slip_through_when_the_program_drives_straight(self):
        self.program("stick l -0.02 0; trigger r2 1")
        self.person("stick l 0.12 0")
        for value in ("0", "0.01", "0"):
            self.program(f"stick l {value} 0")
            self.assertEqual(self.t.left()[0], float(value))
        self.t.wait(2.1)  # now the program is no longer using the stick
        self.assertEqual(self.t.left(), (.12, 0))

    def test_the_person_brakes_and_the_gas_goes(self):
        self.program("stick l 0.2 0; trigger r2 1")
        self.person("trigger l2 1")
        self.assertEqual((self.t.left(), self.t.triggers()), ((.2, 0), (1, 0)))
        self.person("trigger l2 0")
        self.t.wait(.4)
        self.assertEqual(self.t.triggers(), (0, 1))

    def test_what_was_taken_stays_until_all_of_it_is_let_go(self):
        """When the person lifts in a corner, the program must not add gas."""
        self.program("stick l -0.5 0; trigger r2 1")
        self.person("stick l 0.5 0; trigger r2 1")
        self.person("trigger r2 0")
        self.t.wait(3)
        self.assertEqual((self.t.left(), self.t.triggers()), ((.5, 0), (0, 0)))
        self.person("stick l 0 0; trigger r2 0.8")  # and on a straight the program does not steer
        self.t.wait(3)
        self.assertEqual((self.t.left(), self.t.triggers()), ((0, 0), (0, .8)))
        self.person("trigger r2 0")
        self.t.wait(.4)
        self.assertEqual((self.t.left(), self.t.triggers()), ((-.5, 0), (0, 1)))

    def test_buttons_are_added(self):
        self.program("press square; press up")
        self.person("press cross; press down")
        self.assertEqual(self.t.buttons(), {"square", "cross"})
        self.assertEqual(self.t.out[EV_ABS, ABS_HAT0Y], 1)  # opposite directions: the person's
        self.person("neutral")
        self.assertEqual((self.t.buttons(), self.t.out[EV_ABS, ABS_HAT0Y]), ({"square"}, -1))

    def test_a_program_can_join_while_the_person_plays(self):
        self.person("stick l 0 -1")
        self.program("stick r 0.5 0; press r1; stick l 1 0")
        self.assertEqual((self.t.left(), self.t.axes(ABS_RX), self.t.buttons()), ((0, -1), (.5,), {"r1"}))
        self.program("neutral")
        self.assertEqual((self.t.left(), self.t.axes(ABS_RX), self.t.buttons()), ((0, -1), (0,), set()))

    def test_options_keeps_the_program_out_of_the_menu(self):
        """The program only notices the pause a little later. It must not press anything in the menu meanwhile."""
        for button in ("options", "ps"):
            self.program("neutral; trigger r2 1")
            self.person("tap " + button)
            self.program("stick l 1 0; press cross")
            self.assertEqual((self.t.left(), self.t.triggers(), self.t.buttons()), ((0, 0), (0, 0), set()))
            self.person("press down")  # the person can use the menu
            self.assertEqual(self.t.out[EV_ABS, ABS_HAT0Y], 1)
            self.person("release down")
            self.t.wait(3.1)
            self.assertEqual((self.t.left(), self.t.buttons()), ((1, 0), {"cross"}))

    def test_solo_keeps_the_program_out_while_it_is_being_stopped(self):
        self.program("stick l 0.5 0; trigger r2 1; press cross")
        self.person("stick l -0.8 0")
        self.t.mixer.solo(1)
        self.assertEqual((self.t.left(), self.t.triggers(), self.t.buttons()), ((-.8, 0), (0, 0), set()))
        self.t.mixer.solo(.2)  # a short one must not cut the long one short
        self.person("neutral")
        self.t.wait(.9)
        self.program("press circle")
        self.assertEqual((self.t.left(), self.t.buttons()), ((0, 0), set()))
        self.t.wait(.2)
        self.assertEqual((self.t.left(), self.t.triggers(), self.t.buttons()), ((.5, 0), (0, 1), {"cross", "circle"}))

    def test_close_releases_everything_and_stays_closed(self):
        self.program("stick l 1 0; press cross")
        self.person("trigger l2 1")
        self.t.mixer.close()
        self.assertFalse(any(self.t.out.values()))
        count = len(self.t.batches)
        self.program("press circle")
        self.assertEqual(len(self.t.batches), count)


@unittest.skipUnless(hasattr(socket, "AF_UNIX") and os.name == "posix", "Linux only")
class ServeTest(unittest.TestCase):
    """serve() with real sockets and a controller that only writes things down."""
    device = types.SimpleNamespace(path="test")

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        runtime = os.environ.get("XDG_RUNTIME_DIR")
        os.environ["XDG_RUNTIME_DIR"] = folder.name  # never the flag of a bridge that is really running
        self.addCleanup(lambda: os.environ.pop("XDG_RUNTIME_DIR") if runtime is None else os.environ.update(XDG_RUNTIME_DIR=runtime))
        self.paths, self.log, self.closed = [os.path.join(folder.name, name) for name in ("program.sock", "remote.sock")], [], threading.Event()
        self.stop, self.flag = threading.Event(), runtime_path(READY_FLAG)
        open(self.flag, "w").close()  # as when the bridge is running
        thread = threading.Thread(target=pad.serve, args=(*self.paths, lambda: self, self.stop), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(self.stop.set)
        self.program, self.person = map(self.client, self.paths)

    def write(self, *event):
        self.log.append(event)

    def syn(self):
        pass

    def close(self):
        self.closed.set()

    def client(self, path):
        sock = pad.connect(path, 5)
        self.addCleanup(sock.close)
        sock.settimeout(3)
        return sock

    def say(self, sock, line):
        begun = time.monotonic()
        sock.sendall(line.encode() + b"\n")
        self.assertEqual(sock.recv(100), b"ok\n")
        return time.monotonic() - begun

    def values(self):
        return {event[:2]: event[2] for event in self.log}

    def test_one_client_never_waits_for_or_releases_the_other(self):
        self.say(self.program, "trigger r2 1; stick l -1 0")
        self.program.sendall(b"wait 1500\n")  # in the middle of a long command
        time.sleep(.05)
        self.assertLess(self.say(self.person, "stick l 1 0; press cross"), .05)
        self.assertEqual((self.values()[EV_ABS, ABS_X], self.values()[EV_KEY, 304]), (32767, 1))
        self.person.close()
        time.sleep(.5)
        self.assertEqual((self.values()[EV_ABS, ABS_X], self.values()[EV_ABS, ABS_RZ], self.values()[EV_KEY, 304]), (-32767, 255, 0))
        self.assertEqual(self.program.recv(100), b"ok\n")

    def test_solo_does_not_wait_for_the_program_and_does_not_let_go_for_it(self):
        self.say(self.program, "trigger r2 1; press cross")
        self.program.sendall(b"wait 900\n")
        time.sleep(.05)
        third = self.client(self.paths[0])  # the one that stops it
        self.assertLess(self.say(third, "solo 300"), .05)
        self.assertEqual((self.values()[EV_ABS, ABS_RZ], self.values()[EV_KEY, 304]), (0, 0))
        third.sendall(b"solo now\n")
        self.assertTrue(third.recv(100).startswith(b"error"))
        third.close()  # it pressed nothing, so what the program holds stays
        self.assertEqual(self.program.recv(100), b"ok\n")
        time.sleep(.1)
        self.assertEqual((self.values()[EV_ABS, ABS_RZ], self.values()[EV_KEY, 304]), (255, 1))

    def test_without_the_bridge_it_never_says_ok(self):
        self.say(self.program, "press cross+circle")
        os.unlink(self.flag)
        for line in (b"ping\n", b"tap square\n", b"stick l 1 0\n", b"release cross\n"):
            self.program.sendall(line)
            self.assertTrue(self.program.recv(200).startswith(b"error"), line)
        self.assertEqual({key for key, value in self.values().items() if value}, {(EV_KEY, 305)})
        self.program.sendall(b"neutral\n")
        self.assertTrue(self.program.recv(200).startswith(b"error"))
        self.assertFalse(any(self.values().values()))
        open(self.flag, "w").close()
        self.say(self.program, "tap touchpad 20")
        self.assertIn((EV_KEY, 704, 1), self.log)

    def test_everything_is_released_when_it_stops_in_the_middle(self):
        self.say(self.person, "press circle")
        self.program.sendall(b"hold r2 5000\n")
        time.sleep(.1)
        begun = time.monotonic()
        self.stop.set()
        self.assertTrue(self.closed.wait(2))
        self.assertLess(time.monotonic() - begun, 1.5)  # not only when the 5 seconds are over
        self.assertFalse(any(self.values().values()))
        self.assertFalse(any(map(os.path.exists, self.paths)))

    def test_the_command_line(self):
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            codes = [pad.send(self.paths[0], ["tap cross 10", "", "ping"]), pad.send(self.paths[0], ["jump", "ping"]), pad.send(self.paths[0] + "x", ["ping"], 0)]
        self.assertEqual(codes, [0, 1, 2])
        self.assertEqual([line.split(":")[0] for line in out.getvalue().splitlines()], ["ok", "ok", "error", "ok", "error"])


@unittest.skipUnless(hasattr(socket, "AF_UNIX") and os.name == "posix", "Linux only")
class StopTest(unittest.TestCase):
    device = types.SimpleNamespace(path="test")

    def write(self, *event):
        pass

    syn = close = write

    def test_a_second_signal_in_the_middle_does_not_hang_it(self):
        """systemd sends one, but pkill and timeout can send two. Number two then waited for the lock number one was holding."""
        class Event(threading.Event):
            def set(self):
                with self._cond:
                    os.kill(os.getpid(), signal.SIGTERM)
                    time.sleep(0.01)
                    self._flag = True

        pad.threading = types.SimpleNamespace(**vars(threading) | {"Event": Event})
        self.addCleanup(setattr, pad, "threading", threading)
        for number in (signal.SIGTERM, signal.SIGINT):
            self.addCleanup(signal.signal, number, signal.getsignal(number))
        faulthandler.dump_traceback_later(6, exit=True)  # otherwise the test would hang as well
        self.addCleanup(faulthandler.cancel_dump_traceback_later)
        with tempfile.TemporaryDirectory() as folder:
            threading.Timer(1.4, os.kill, (os.getpid(), signal.SIGTERM)).start()
            self.assertEqual(pad.serve(os.path.join(folder, "a.sock"), os.path.join(folder, "b.sock"), lambda: self), 0)


if __name__ == "__main__":
    unittest.main()
