"""Runs without Bluetooth, a serial port and a console. The loop itself is tested on Linux: Windows has no such sockets."""
import contextlib
import io
import os
from pathlib import Path
import socket
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest import mock

from ps5_input_bridge import bridge
from ps5_input_bridge.bridge import DEAD, MENU_S, Controller, Controllers, Output, VirtualPad, direct_steps, report, stick, together
from ps5_input_bridge.commands import PadState, parse
from ps5_input_bridge.link import EvdevState, RELEASED, state

IDLE_S = 300


class Device:
    __hash__ = None

    def __init__(self):
        self.pending = []
        self.disconnected = False

    def capabilities(self):
        return {3: [(i, SimpleNamespace(min=0, max=255, value=v)) for i, v in enumerate([128, 128, 0, 128, 128, 0])]}

    def absinfo(self, code):
        return dict(self.capabilities()[3])[code]

    def active_keys(self):
        return []

    def read(self):
        if self.disconnected:
            raise OSError("Bluetooth disconnected")
        events, self.pending = self.pending, []
        return [SimpleNamespace(type=t, code=k, value=v) for t, k, v in events]

    def close(self):
        pass


class Xpad(Device):
    def capabilities(self):
        return {3: [(i, SimpleNamespace(min=-32768, max=32767, value=0)) for i in (0, 1, 2, 3, 4, 5, 16, 17)]}


def gas_at(value):
    """What the kernel says the axes are right now."""
    return mock.patch.object(Device, "absinfo", lambda d, k: SimpleNamespace(min=0, max=255, value=value if k == 5 else 0 if k == 2 else 128))


class MergeTest(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(bridge, "log", lambda text: None)
        patch.start()
        self.addCleanup(patch.stop)

    def test_two_controllers_and_a_click(self):
        pads = Controllers()
        a, b = Controller(Device(), Device()), Controller(Device(), Device())
        pads.pads = {"a": a, "b": b}
        self.assertEqual(pads.read([], 1), (RELEASED, RELEASED))
        a.dev.pending = [(1, 307, 1)]
        b.dev.pending = [(1, 308, 1)]
        b.touch.pending = [(1, 330, 1)]  # a finger resting on the touchpad is no button
        self.assertEqual(pads.read(pads.devices(), 2)[0], state(["triangle", "square"]))
        b.touch.pending = [(1, 272, 1), (0, 0, 0), (1, 272, 0), (0, 0, 0)]
        self.assertEqual(pads.read(pads.devices(), 3)[0], state(["triangle", "square", "share"]))
        self.assertEqual(pads.read([], 3.03)[0], state(["triangle", "square"]))
        b.dev.disconnected = True
        self.assertEqual(pads.read(pads.devices(), 4)[0], state(["triangle"]))
        a.dev.pending = [(1, 307, 0)]
        self.assertEqual(pads.read(pads.devices(), 5)[0], RELEASED)

    def test_every_value_on_the_triggers(self):
        h = EvdevState()
        for value in range(256):
            h.feed(3, 2, value)
            h.feed(3, 5, 255 - value)
            self.assertEqual(report(h, bluetooth=True)[2:4], bytes([value, 255 - value]))

    def test_physical_buttons_and_a_program_agree(self):
        codes = {304: 12, 305: 13, 307: 15, 308: 14, 310: 8, 311: 9, 314: 5, 315: 4, 316: 10, 317: 6, 318: 7}
        for code, bit in codes.items():
            with self.subTest(code=code):
                h = EvdevState()
                for axis in (0, 1, 3, 4):
                    h.feed(3, axis, 128)
                h.feed(1, code, 1)
                expected = 48 if code == 314 else 1 << bit
                self.assertEqual(report(h, bluetooth=True), expected.to_bytes(2, "little") + bytes(10))
                h.feed(1, code, 0)
                self.assertEqual(report(h, bluetooth=True), RELEASED)
        for name, bit in (("triangle", 15), ("square", 14)):
            program = EvdevState()
            PadState(lambda events: [program.feed(*event) for event in events]).run(direct_steps("press " + name))
            self.assertEqual(report(program, bluetooth=False), (1 << bit).to_bytes(2, "little") + bytes(10))

    def test_touchpad_and_create(self):
        h = EvdevState()
        for code in (0, 1, 3, 4):
            h.feed(3, code, 128)
        self.assertEqual(report(h, bluetooth=True), RELEASED)
        self.assertEqual(report(h, bluetooth=True, click=True), bytes([32]) + bytes(11))
        h.feed(1, 314, 1)
        self.assertEqual(report(h, bluetooth=True), bytes([48]) + bytes(11))
        self.assertEqual(together(report(h, bluetooth=True), state(["ps"])), state(["ps"]))  # never PS + Back + Start
        self.assertEqual(direct_steps("tap touchpad 50"), parse("tap share 50"))
        self.assertEqual(direct_steps("tap create"), parse("tap share+options"))

    def test_centre_and_ends(self):
        for x in range(128 - 5, 128 + 6):  # they rest this far from the centre
            for y in range(128 - 5, 128 + 6):
                self.assertEqual(stick(x, y), (0, 0))
        self.assertEqual((stick(0, 128), stick(128, 255)), ((-32767, 0), (0, 32767)))
        out = [stick(v, 128)[0] for v in range(256)]
        self.assertEqual(out, sorted(out))
        self.assertLess(max(b - a for a, b in zip(out, out[1:])), 900)  # no jump on the way out
        for v in range(128 + 2 * DEAD, 256):  # from here it is the controller's own value
            self.assertEqual(stick(v, 128)[0], round((v - 128) * 32767 / 127))
        self.assertGreater(stick(128 + 6, 0)[0], 1400)  # all the way forward and slightly to the side: the small part survives

    def test_same_and_different_buttons(self):
        left, right = state(["cross", "l1"]), state(["cross", "r1"])
        self.assertEqual(together(left, right), state(["cross", "l1", "r1"]))
        self.assertEqual((together(RELEASED, right), together(left, RELEASED), together(RELEASED, RELEASED)), (right, left, RELEASED))

    def test_gas_brake_and_steering_at_the_same_time(self):
        a = state(["up", "left"], 35, 155, 11000, 0, -18000, 22000)
        b = state(["down", "right"], 0, 120, -11000, 400, -20000, -12000)
        expected = state([], 35, 255, 0, 400, -32767, 10000)
        self.assertEqual((together(a, b), together(b, a)), (expected, expected))

    def test_a_dualsense_and_a_program(self):
        human, program = EvdevState(), EvdevState()
        for code, value in enumerate([0, 123, 70, 130, 255, 0]):
            human.feed(3, code, value)
        human.feed(1, 304, 1)
        human.feed(3, 16, -1)
        player = PadState(lambda events: [program.feed(*event) for event in events])
        player.run(parse("press square; stick l 1 -0.5; trigger r2 1"))
        a = report(human, bluetooth=True)
        self.assertEqual(together(a, report(program, bluetooth=False)), state(["square", "left", "cross"], 70, 255, 0, 16384 + 1290, 516, -32767))
        player.run(parse("neutral"))
        self.assertEqual(together(a, report(program, bluetooth=False)), a)


class ControllerTest(unittest.TestCase):
    def setUp(self):
        self.lines = []
        patch = mock.patch.object(bridge, "log", self.lines.append)
        patch.start()
        self.addCleanup(patch.stop)

    def test_switched_off_after_five_minutes_without_touching_the_rest(self):
        off = []
        pads = Controllers(switch_off=off.append, idle_off_s=IDLE_S)
        a, b = Controller(Device(), Device(), 0.0), Controller(Device(), Device(), 0.0)
        pads.pads = {"a": a, "b": b}
        for t in range(1, 300):  # a jitters at rest, b is in use
            a.dev.pending = [(3, 0, 128 + (5 if t % 2 else -3))]
            b.dev.pending = [(1, 304, t % 2)]
            pads.read(pads.devices(), t)
            pads.rest(t)
        self.assertEqual(off, [])
        pads.rest(IDLE_S)
        self.assertEqual(off, ["a"])
        pads.rest(IDLE_S + 10)
        self.assertEqual(off, ["a"])  # not over and over
        b.touch.pending = [(1, 272, 1)]  # a click on the touchpad is also use
        pads.read(pads.devices(), 590)
        pads.rest(IDLE_S * 2 - 1)
        self.assertEqual(off, ["a"])
        a.dev.disconnected = True
        pads.read(pads.devices(), 599.5)
        self.assertEqual(list(pads.pads), ["b"])

    def test_a_button_held_down_by_the_sofa_does_not_keep_it_on(self):
        for idle, expected in ((IDLE_S, ["a"]), (0, [])):  # 0: never
            off = []
            pads = Controllers(switch_off=off.append, idle_off_s=idle)
            pads.pads = {"a": Controller(Device(), Device(), 0.0)}
            pads.pads["a"].dev.pending = [(1, 310, 1)]
            pads.read(pads.devices(), 1)
            for t in range(2, 302):
                pads.read([], t)
                pads.rest(t)
            self.assertEqual(off, expected)

    def test_switching_off_only_takes_a_real_address(self):
        self.assertIsNone(bridge.switch_off("a; reboot"))
        self.assertIsNone(bridge.switch_off(""))

    def test_only_a_persons_controller_wakes_the_console(self):
        class Child:
            code = None

            def poll(self):
                return self.code
        children = []
        pads = Controllers(switch_off=lambda uid: None, wake=lambda: children.append(Child()) or children[-1])
        found = {"a": None}
        new = lambda uid, paths, now: Controller(Device(), Device(), now)
        with mock.patch.object(bridge, "find_inputs", lambda: (found, "virtual")), mock.patch.object(Controller, "connect", new), \
                mock.patch.object(VirtualPad, "connect", lambda path: VirtualPad(Xpad())):
            pads.scan(0)
            self.assertEqual((list(pads.pads), children), (["a"], []))  # was on before the bridge started
            found["b"] = None
            pads.scan(1)
            self.assertEqual(len(children), 1)  # someone switches the other one on
            a = pads.pads["a"].dev
            a.pending = [(1, 316, 1)]
            pads.read([a], 1)
            self.assertEqual(len(children), 1)  # already under way
            a.pending = [(1, 316, 0)]
            pads.read([a], 1)
            children[0].code = 0
            for code, count in ((315, 1), (304, 1), (316, 2)):  # only PS
                a.pending = [(1, code, 1)]
                pads.read([a], 2)
                pads.read([a], 2)
                self.assertEqual(len(children), count, code)
            children[1].code = 9
            v = pads.virtual.dev
            v.pending = [(1, 316, 1)]  # PS from a program
            pads.read([v], 3)
            found["c"] = None  # a third controller has to wait
            pads.scan(4)
            self.assertEqual((len(children), list(pads.pads)), (2, ["a", "b"]))
        pads.wake = mock.Mock(side_effect=OSError)  # the bridge lives on when it cannot be started
        pads.start_waking()

    def test_the_radio_drops_out_with_the_gas_all_the_way_down(self):
        """The gas used to hang. No events must not be taken to mean that nothing has changed."""
        c, heard = Controller(Device(), Device(), 0.0, motion=object()), [True]
        with mock.patch.object(bridge, "alive", lambda dev: heard[0]):
            c.update([], 0)
            c.dev.pending = [(3, 5, 255), (1, 315, 1)]
            gas = state(["options"], r2=255)
            self.assertEqual(c.update([c.dev], 1), gas)
            heard[0] = False
            self.assertEqual((c.update([], 1.1), c.menu()), (gas, True))  # a short gap is not noticed
            self.assertEqual((c.update([], 1.3), c.menu(), len(self.lines)), (RELEASED, False, 1))
            self.assertEqual((c.update([], 9), len(self.lines)), (RELEASED, 1))
            heard[0] = True  # back with what is held now
            with gas_at(90), mock.patch.object(Device, "active_keys", lambda d: [307]):
                self.assertEqual(c.update([], 9.01), state(["triangle"], r2=90))
            counts = c.counts()
            self.assertEqual((len(self.lines), counts["radio_dropouts"], counts["longest_gap_ms"]), (2, 1, 8010))
        without = Controller(Device(), Device(), 0.0)  # no motion sensor, no way to tell
        without.update([], 0)
        without.dev.pending = [(3, 5, 255)]
        without.update([without.dev], 1)
        self.assertEqual(without.update([], 99), state(r2=255))

    def test_after_lost_events_the_present_counts(self):
        """evdev remembers the axes from when it was opened. After SYN_DROPPED the values right now have to be used."""
        c = Controller(Device(), Device())
        c.update([], 0)
        c.dev.pending = [(3, 5, 200), (0, 3, 0), (0, 0, 0)]
        with gas_at(130):
            self.assertEqual(c.update([c.dev], 1), state(r2=130))

    def test_create_is_not_a_menu(self):
        c = Controller(Device(), Device())
        c.update([], 0)
        for code, menu in ((314, False), (315, True), (316, True), (304, False)):
            c.dev.pending = [(1, code, 1)]
            c.update([c.dev], 1)
            self.assertEqual(c.menu(), menu, code)
            c.dev.pending = [(1, code, 0)]
            c.update([c.dev], 1)
        c = Controller(Device(), Device())  # PS held down to switch it on is not a menu
        c.dev.pending = [(1, 316, 1)]
        c.update([c.dev], 1)
        self.assertFalse(c.menu())

    def test_the_virtual_controller(self):
        v = VirtualPad(Xpad())
        player = PadState(lambda events: v.dev.pending.extend(events))
        for line, out in (("press cross; stick l 1 -1; trigger r2 1", state(["cross"], 0, 255, 32767, 32767)),
                          ("neutral; press share", state(["share", "options"])), ("neutral; press touchpad", state(["share"])),
                          ("neutral; press options+up", state(["options", "up"])), ("neutral", RELEASED)):
            player.run(parse(line))
            self.assertEqual(v.update([v.dev]), out, line)

    def test_the_trace_shows_who_pressed(self):
        trace = bridge.Trace()
        gas, cross = state(r2=255), state(["cross"])
        for t, a, b in ((1, RELEASED, RELEASED), (2, gas, RELEASED), (3, gas, RELEASED), (4, gas, cross), (5, RELEASED, RELEASED)):
            trace.add(a, b, t)
        with tempfile.TemporaryDirectory() as folder:
            file = os.path.join(folder, "trace.txt")
            trace.save(file).join()
            lines = Path(file).read_text(encoding="utf-8").splitlines()
        self.assertEqual([line.split(" ", 1)[1] for line in lines],
                         ["people: - | program: -", "people: r2=255 | program: -", "people: r2=255 | program: cross", "people: - | program: -"])


class Pipe(Device):
    """A controller that can stand in select()."""
    __hash__ = object.__hash__

    def __init__(self):
        super().__init__()
        self.r, self.w = os.pipe()
        os.set_blocking(self.r, False)

    def fileno(self):
        return self.r

    def press(self, *events):
        self.pending = [*self.pending, *events]
        os.write(self.w, b"x")

    def read(self):
        try:
            os.read(self.r, 100)
        except BlockingIOError:
            pass
        return super().read()

    def __del__(self):
        os.close(self.r)
        os.close(self.w)


class PipeXpad(Pipe):
    capabilities = Xpad.capabilities


class Link:
    """A Pico that remembers everything with its time. `gone` is a probe dropout."""

    def __init__(self):
        self.log, self.gone, self.tries = [], False, 0

    def send(self, b):
        if self.gone:
            raise OSError(5, "Input/output error")
        self.log.append((time.monotonic(), b))

    def reconnect(self):
        self.tries += 1
        return not self.gone

    def read(self):
        return b""

    def now(self):
        return self.log[-1][1]


@unittest.skipUnless(hasattr(socket, "AF_UNIX") and hasattr(socket, "SOCK_SEQPACKET") and os.name == "posix", "Linux only")
class LoopTest(unittest.TestCase):
    """The whole loop with imitated controllers and an imitated Pico."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = mock.patch.dict(os.environ, XDG_RUNTIME_DIR=folder.name)  # never the sockets of a bridge that is really running
        env.start()
        self.addCleanup(env.stop)
        self.path = bridge.direct_address()
        self.server = bridge.channel()
        self.addCleanup(self.server.close)
        self.server.bind(self.path)
        self.server.listen(1)
        self.server.setblocking(False)
        patch = mock.patch.object(bridge, "log", lambda text: None)
        patch.start()
        self.addCleanup(patch.stop)
        self.pads = Controllers(switch_off=lambda uid: None)
        self.pads.scan = lambda now: None  # never look for the real controllers
        self.pads.pads = {"a": Controller(Pipe(), Pipe(), time.monotonic())}
        self.pads.virtual = VirtualPad(PipeXpad())
        self.link, self.ready, self.running = Link(), [], True
        self.stats = dict(program=0, both=0, sent=0, slips=0, unread=0, gaps=0)
        self.t = threading.Thread(target=bridge.relay, daemon=True,
                                  args=(self.pads, self.server, Output(self.link), lambda: self.running, self.stats, self.ready.append))
        self.t.start()
        self.addCleanup(self.finish)
        self.wait(lambda: self.link.log)

    def finish(self):
        self.running = False
        self.t.join(3)
        self.assertFalse(self.t.is_alive())

    def wait(self, true, s=1.0):
        end = time.monotonic() + s
        while not true():
            self.assertTrue(self.t.is_alive(), "the bridge stopped")
            self.assertLess(time.monotonic(), end, "it did not happen")
            time.sleep(.002)

    def client(self):
        c = bridge.channel()
        self.addCleanup(c.close)
        c.settimeout(1)
        c.connect(self.path)
        self.assertEqual(c.recv(8), b"ok")
        return c

    def give(self, c, message, answer=b"ok"):
        c.sendall(message)
        self.assertEqual(c.recv(8), answer)

    def hold(self, c, message, s, answer=b"ok"):
        end = time.monotonic() + s
        while time.monotonic() < end:
            self.give(c, message, answer)
            time.sleep(.02)

    def test_the_program_carries_on_when_the_controller_goes_and_comes_back(self):
        c, gas = self.client(), state(r2=255)
        self.give(c, gas)
        a = self.pads.pads["a"]
        a.dev.press((1, 304, 1))
        self.wait(lambda: self.link.now() == state(["cross"], r2=255))
        a.dev.disconnected = True
        a.dev.press()
        self.hold(c, gas, .3)
        self.assertEqual((self.pads.pads, self.link.now()), ({}, gas))
        self.pads.pads = {"a": Controller(Pipe(), Pipe(), time.monotonic())}
        self.hold(c, gas, .05)
        self.pads.pads["a"].dev.press((3, 0, 0))
        self.wait(lambda: self.link.now() == state(r2=255, lx=-32767))
        self.hold(c, gas, .1)

    def test_the_radio_drops_out_while_the_program_runs(self):
        r, w = os.pipe()  # the motion sensor, read as in real life
        os.set_blocking(r, False)
        self.addCleanup(os.close, r)
        self.addCleanup(os.close, w)
        sending = True

        def sensor():
            while self.running:
                if sending:
                    os.write(w, b"x" * 24)
                time.sleep(.002)
        a = Controller(Pipe(), Pipe(), time.monotonic(), SimpleNamespace(fd=r, close=lambda: None), "a")
        self.pads.pads = {"a": a}
        thread = threading.Thread(target=sensor, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 1)
        self.addCleanup(setattr, self, "running", False)
        c, program, gas = self.client(), state(["square"]), state(["square"], r2=255)
        self.give(c, program)
        a.dev.press((3, 5, 255))
        self.wait(lambda: self.link.now() == gas)
        self.hold(c, program, .4)
        self.assertEqual((self.link.now(), a.silences), (gas, 0))  # gas held still is not a dropout
        sending, t = False, time.monotonic()
        while self.link.now() == gas:
            self.give(c, program)
            self.assertLess(time.monotonic() - t, .3)
        self.assertGreater(time.monotonic() - t, .15)
        self.hold(c, program, .1)
        self.assertEqual((self.link.now(), a.silences), (program, 1))  # the program does not notice
        with gas_at(255):
            sending = True  # it is still being held
            self.hold(c, program, .1)
        self.assertEqual((self.link.now(), a.silent, self.stats["gaps"]), (gas, False, 0))

    def test_two_controllers_go_at_once_without_the_bridge_standing_still(self):
        c, gas = self.client(), state(r2=255)
        self.pads.pads["b"] = Controller(Pipe(), Pipe(), time.monotonic())
        self.give(c, gas)
        closed = []
        for controller in list(self.pads.pads.values()):
            for d in (controller.dev, controller.touch):
                d.close = lambda d=d: (time.sleep(.08), closed.append(d))  # the kernel takes 8-24 ms, here more
            controller.dev.disconnected = True
            controller.dev.press()
        self.hold(c, gas, .3)
        self.wait(lambda: len(closed) == 4)
        self.assertEqual((self.pads.pads, self.stats["gaps"], self.link.now()), ({}, 0, gas))

    def test_a_gap_only_releases_the_programs_buttons(self):
        c = self.client()
        self.give(c, state(["square"]))
        self.pads.pads["a"].dev.press((1, 304, 1))
        self.wait(lambda: self.link.now() == state(["square", "cross"]))
        self.wait(lambda: self.link.now() == state(["cross"]))
        time.sleep(.4)
        self.give(c, state(["square"]))  # same connection
        self.assertEqual((self.link.now(), self.stats["slips"]), (state(["square", "cross"]), 1))

    def test_create_and_touchpad_do_not_disturb_the_program(self):
        c = self.client()
        a = self.pads.pads["a"]
        a.dev.press((1, 314, 1))
        a.touch.press((1, 272, 1))
        self.wait(lambda: self.link.now() == state(["share", "options"]))
        self.hold(c, state(["cross"]), .2)
        self.assertEqual(self.link.now(), state(["share", "options", "cross"]))

    def test_options_keeps_the_program_out_but_connected(self):
        c = self.client()
        self.give(c, state(["cross"]))
        self.pads.virtual.dev.press((1, 305, 1))
        a = self.pads.pads["a"]
        a.dev.press((1, 315, 1))
        self.wait(lambda: self.link.now() == state(["options"]))
        self.give(c, state(["cross"]), b"menu")
        a.dev.press((1, 315, 0))
        self.hold(c, state(["cross"]), .3, b"menu")
        self.assertEqual(self.link.now(), RELEASED)
        time.sleep(MENU_S - .2)
        self.give(c, state(["cross"]))
        self.assertEqual(self.link.now(), state(["cross", "circle"]))

    def test_the_probe_drops_out(self):
        c = self.client()
        self.give(c, state(["cross"]))
        self.assertEqual(self.ready, [True])
        self.link.gone = True
        time.sleep(.05)
        self.hold(c, state(["cross"]), .6, b"offline")  # never ok
        self.assertEqual(self.ready, [True, False])
        self.assertLessEqual(self.link.tries, 4)
        self.link.gone = False
        self.wait(lambda: self.ready == [True, False, True], .5)
        self.give(c, state(["cross"]))
        self.assertEqual(self.link.now(), state(["cross"]))

    def test_a_program_that_never_reads_the_answers_holds_nobody_up(self):
        c = self.client()
        c.setblocking(False)
        since, end = time.monotonic(), time.monotonic() + 1.5
        while time.monotonic() < end:
            try:
                c.send(state(["cross"]))
            except BlockingIOError:
                pass
            time.sleep(.0005)
        self.pads.pads["a"].dev.press((1, 305, 1))
        self.wait(lambda: self.link.now() in (state(["cross", "circle"]), state(["circle"])), .2)
        times = [t for t, _ in self.link.log if t >= since]
        self.assertGreater(self.stats["unread"], 0)
        self.assertLess(max(b - a for a, b in zip(times, times[1:])), .08)

    def test_two_programs_and_one_that_leaves(self):
        c = self.client()
        d = bridge.channel()
        self.addCleanup(d.close)
        d.settimeout(1)
        d.connect(self.path)
        self.assertEqual(d.recv(8), b"")  # taken
        self.give(c, state(["cross"]))
        c.close()
        self.wait(lambda: self.link.now() == RELEASED, .1)
        self.give(self.client(), state(["circle"]))

    def test_the_command_line_says_ok_menu_and_offline(self):
        out = io.StringIO()

        def lines():
            yield "press cross; stick l 1 0"
            yield "jump"
            yield "ping"
            self.pads.pads["a"].dev.press((1, 315, 1), (1, 315, 0), (1, 315, 1))
            self.wait(lambda: self.link.now() != state(["cross"], lx=32767))
            yield "stick l 0.5 0 150"
            self.link.gone = True
            time.sleep(.05)
            yield "ping"
        with contextlib.redirect_stdout(out):
            self.assertEqual(bridge.send_direct(lines()), 1)
        self.assertEqual([line.split(":")[0] for line in out.getvalue().splitlines()], ["ok", "error", "ok", "menu", "offline"])
        self.link.gone = False
        self.wait(lambda: self.ready[-1])
        self.assertEqual(self.link.now(), state(["options"]))

    def test_the_command_line_waits_for_nobody(self):
        import fcntl
        owner = os.open(bridge.runtime_path(bridge.LOCK_FILE), os.O_RDWR | os.O_CREAT, 0o600)
        self.addCleanup(os.close, owner)
        fcntl.flock(owner, fcntl.LOCK_EX)
        with self.assertRaises(bridge.Busy):
            bridge.send_direct(["ping"])

    def test_the_virtual_controller_and_a_person_at_the_same_time(self):
        self.pads.virtual.dev.press((3, 5, 255), (3, 0, 16000))
        self.pads.pads["a"].dev.press((3, 0, 255), (1, 304, 1))
        self.wait(lambda: self.link.now() == state(["cross"], r2=255, lx=32767))
        self.pads.virtual.dev.disconnected = True
        self.pads.virtual.dev.press()
        self.wait(lambda: self.ready == [True, False])
        self.assertEqual(self.link.now(), state(["cross"], lx=32767))

    def test_the_slot(self):
        self.assertFalse(bridge.slot_free(Path(self.path)))  # someone is listening
        leftover = Path(self.path).with_name("old.sock")
        with bridge.channel() as s:
            s.bind(str(leftover))
        self.assertTrue(bridge.slot_free(leftover))
        self.assertFalse(leftover.exists())
        leftover.write_text("not a socket")
        with self.assertRaises(RuntimeError):
            bridge.slot_free(leftover)


if __name__ == "__main__":
    unittest.main()
