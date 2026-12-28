"""The virtual controller: a service that turns text commands into a game controller on the Pi.

Programs connect to one socket, a person on another screen to a second one. Both drive the same virtual controller at the same
time (see Mixer). The bridge reads that controller, adds the DualSenses and sends the result to the console.

One line in, one line back: `ok`, or `error: ...` when the command is wrong or the bridge cannot reach the Pico. The language is in
commands.py. One more command exists here only: `solo <ms>` keeps the programs' input out of the game for that long."""
from __future__ import annotations

import functools
import os
import select
import signal
import socket
import sys
import threading
import time
from typing import Callable, Iterable

from .commands import (ABS_HAT0X, ABS_HAT0Y, ABS_RX, ABS_RY, ABS_RZ, ABS_X, ABS_Y, ABS_Z, BUTTON_CODES, CommandError, EV_ABS, EV_KEY, Event,
                       PadState, STICK_MAX, STICKS, TRIGGERS, milliseconds, only_lets_go, parse)
from .config import READY_FLAG, runtime_path

DEVICE_NAME = "PS5 Input Bridge virtual controller"
READY_DELAY_S = 1.0  # give the bridge time to find the controller

# Sticks and triggers are taken as a whole: when the person brakes, the program's gas must go.
GROUPS = (STICKS["l"], STICKS["r"], (ABS_Z, ABS_RZ))
FULL = {code: STICK_MAX for pair in STICKS.values() for code in pair} | {code: 255 for code in TRIGGERS.values()}
TAKE, KEEP = 0.15, 0.08  # this far to take something, and this far to keep it. At rest a real controller is up to 0.06 off centre
LET_GO_S = 0.25          # longer than a move from side to side through the centre
USES_S = 2.0             # a stick has to be centred this long before the program is no longer considered to be using it
MERGED_KEYS = [(EV_KEY, code) for code in BUTTON_CODES.values()] + [(EV_ABS, ABS_HAT0X), (EV_ABS, ABS_HAT0Y)]
MENU_KEYS = {(EV_KEY, BUTTON_CODES["options"]), (EV_KEY, BUTTON_CODES["ps"])}
MENU_S = 3.0             # the programs' input is kept out this long when the person opens a menu


def _merged(person: dict, program: dict, follows: set) -> dict[tuple[int, int], int]:
    """Buttons and arrows are combined. The sticks and triggers in `follows` belong to the program, the rest to the person."""
    out = {key: person.get(key, 0) or program.get(key, 0) for key in MERGED_KEYS}
    for group in GROUPS:
        source = program if group in follows else person
        out |= {(EV_ABS, code): source.get((EV_ABS, code), 0) for code in group}
    return out


class Layer:
    """What one side puts out, and the sticks and triggers it has taken."""

    def __init__(self) -> None:
        self.values: dict[tuple[int, int], int] = {}
        self.taken: set[tuple[int, int]] = set()
        self.touched_at = 0.0
        self.used_at: dict[tuple[int, int], float] = {}

    def beyond(self, limit: float) -> set[tuple[int, int]]:
        return {group for group in GROUPS if any(abs(self.values.get((EV_ABS, code), 0)) > limit * FULL[code] for code in group)}

    def takes(self, now: float) -> set[tuple[int, int]]:
        """What has been touched is taken until all of it has been let go for a moment. So the program does not add gas when the
        person lifts in a corner, and does not get the wheel while they hold the car almost straight."""
        self.taken |= self.beyond(TAKE)
        if self.taken & self.beyond(KEEP):
            self.touched_at = now
        elif now - self.touched_at > LET_GO_S:
            self.taken.clear()
        return self.taken

    def uses(self, now: float) -> set[tuple[int, int]]:
        """Includes a stick that is centred right now. Otherwise the person's resting thumb would slip through every time the
        program drove perfectly straight."""
        self.used_at |= dict.fromkeys(self.beyond(0), now)
        return {group for group, at in self.used_at.items() if now - at < USES_S}


class Mixer:
    """A person on another screen and the programs drive the same virtual controller at the same time.

    The person decides over what they touch; the program does the rest and notices nothing. The DualSenses on the Pi's own Bluetooth
    are not here: the bridge adds them afterwards."""

    def __init__(self, emit: Callable[[list[Event]], None], clock: Callable[[], float] = time.monotonic):
        self.emit, self.clock, self.lock = emit, clock, threading.Lock()
        self.program, self.remote = Layer(), Layer()
        self.out: dict[tuple[int, int], int] = {}
        self.solo_until = 0.0

    def feed(self, layer: Layer, events: Iterable[Event]) -> None:
        with self.lock:
            batch: list[Event] = []
            for etype, code, value in events:
                layer.values[etype, code] = value
                if value and layer is not self.program and (etype, code) in MENU_KEYS:
                    self.solo_until = max(self.solo_until, self.clock() + MENU_S)
                batch += self._changes()
            if batch:
                self.emit(batch)

    def solo(self, seconds: float) -> None:
        """Someone is stopping a program. That can take a few seconds, and meanwhile it does not reach the game."""
        with self.lock:
            self.solo_until = max(self.solo_until, self.clock() + seconds)
        self.refresh()

    def refresh(self) -> None:
        """What happens by itself: the program gets back what the person has let go of."""
        with self.lock:
            if batch := self._changes():
                self.emit(batch)

    def close(self) -> None:
        with self.lock:
            self.emit([(*key, 0) for key in self.out])
            self.emit = lambda events: None

    def _changes(self) -> list[Event]:
        now = self.clock()
        program, follows = self.program.values, self.program.uses(now) - self.remote.takes(now)
        if now < self.solo_until:
            program, follows = {}, set()
        before, self.out = self.out, _merged(self.remote.values, program, follows)
        return [(*key, value) for key, value in self.out.items() if value != before.get(key, 0)]


def make_device():
    from evdev import AbsInfo, UInput, ecodes

    stick = AbsInfo(value=0, min=-32768, max=32767, fuzz=16, flat=128, resolution=0)
    trigger = AbsInfo(value=0, min=0, max=255, fuzz=0, flat=0, resolution=0)
    hat = AbsInfo(value=0, min=-1, max=1, fuzz=0, flat=0, resolution=0)
    events = {
        ecodes.EV_KEY: sorted(BUTTON_CODES.values()),
        ecodes.EV_ABS: [
            (ABS_X, stick), (ABS_Y, stick), (ABS_Z, trigger),
            (ABS_RX, stick), (ABS_RY, stick), (ABS_RZ, trigger),
            (ABS_HAT0X, hat), (ABS_HAT0Y, hat),
        ],
    }
    return UInput(events, name=DEVICE_NAME, vendor=0x045E, product=0x028E, version=0x0110, bustype=ecodes.BUS_USB)


def _write(ui, events: list[Event]) -> None:
    for etype, code, value in events:
        ui.write(etype, code, value)
    ui.syn()


def _watch(mixer: Mixer, stop: threading.Event) -> None:
    """Look 20 times a second whether the person has let go of something."""
    while not stop.wait(0.05):
        try:
            mixer.refresh()
        except Exception:  # this thread must never stop: then the program would never get anything back
            pass


def _listen(path: str) -> socket.socket:
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass
    old_umask = os.umask(0o077)
    try:
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(path)
    finally:
        os.umask(old_umask)
    server.listen(4)
    return server


def _serve_client(conn: socket.socket, state: PadState, lock: threading.Lock, solo: Callable[[float], None]) -> None:
    pressed, ready = False, runtime_path(READY_FLAG)
    try:
        with conn, conn.makefile("r", encoding="utf-8", newline="\n") as rf, \
                conn.makefile("w", encoding="utf-8", newline="\n") as wf:
            for raw in rf:
                line = raw.strip()
                if not line:
                    continue
                try:
                    if line.startswith("solo "):  # without the lock: a program may be in the middle of a long command
                        solo(milliseconds(line[5:]) / 1000)
                    else:
                        steps, bridge = parse(line), os.path.exists(ready)
                        if steps and (bridge or only_lets_go(steps)):
                            pressed = True
                            with lock:  # without the bridge things are still released, but no press may lie waiting for it
                                state.run(steps)
                        if not (bridge and os.path.exists(ready)):
                            raise CommandError("the bridge does not reach the Pico (ps5-input-bridge.service)")
                    reply = "ok"
                except CommandError as exc:
                    reply = f"error: {exc}"
                except Exception as exc:  # a failure in uinput has to reach the client
                    reply = f"error: {type(exc).__name__}: {exc}"
                wf.write(reply + "\n")
                wf.flush()
    except OSError:
        pass
    finally:
        if pressed:  # a connection that pressed nothing must not release what another one holds
            with lock:
                state.run([("neutral",)])


def serve(program_path: str, remote_path: str, make: Callable = make_device, stop: threading.Event | None = None) -> int:
    ui = make()
    if stop is None:
        stop = threading.Event()

        def halt(*_):
            for number in (signal.SIGTERM, signal.SIGINT):
                signal.signal(number, signal.SIG_IGN)  # one more signal in the middle of set() would lock the service up
            stop.set()

        for number in (signal.SIGTERM, signal.SIGINT):
            signal.signal(number, halt)
    mixer = Mixer(lambda events: _write(ui, events))
    time.sleep(READY_DELAY_S)
    servers = {}
    try:
        for name, layer in ((program_path, mixer.program), (remote_path, mixer.remote)):
            # one lock each: a long command from one side must not hold the other one up
            servers[_listen(name)] = PadState(functools.partial(mixer.feed, layer)), threading.Lock()
        threading.Thread(target=_watch, args=(mixer, stop), daemon=True).start()
        print(f"The virtual controller is ready: {ui.device.path} {program_path}", file=sys.stderr, flush=True)
        while not stop.is_set():
            for server in select.select(list(servers), [], [], 0.5)[0]:
                conn, _ = server.accept()
                threading.Thread(target=_serve_client, args=(conn, *servers[server], mixer.solo), daemon=True).start()
    finally:
        for server in servers:
            name = server.getsockname()
            server.close()
            try:
                os.unlink(name)
            except FileNotFoundError:
                pass
        mixer.close()
        ui.close()
    return 0


def connect(path: str, wait_s: float) -> socket.socket | None:
    deadline = time.monotonic() + wait_s
    while True:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            sock.connect(path)
            return sock
        except (FileNotFoundError, ConnectionRefusedError):
            sock.close()
            if time.monotonic() >= deadline:
                return None
            time.sleep(0.1)


def send(path: str, lines: Iterable[str], wait_s: float = 8.0) -> int:
    """Send lines and print the answers. 0 = all ok, 1 = at least one error, 2 = no connection."""
    sock = connect(path, wait_s)
    if sock is None:
        print("error: the virtual controller is not running (systemctl --user start ps5-input-bridge-pad)", flush=True)
        return 2
    status = 0
    with sock, sock.makefile("r", encoding="utf-8", newline="\n") as rf, \
            sock.makefile("w", encoding="utf-8", newline="\n") as wf:
        for raw in lines:
            text = raw.strip()
            if not text:
                continue
            wf.write(text + "\n")
            wf.flush()
            reply = rf.readline()
            if not reply:
                print("error: the connection to the virtual controller was closed", flush=True)
                return 2
            reply = reply.rstrip("\n")
            print(reply, flush=True)
            if reply != "ok":
                status = 1
    return status
