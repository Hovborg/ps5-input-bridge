"""The command language, and the controller state it drives. Knows nothing about evdev or sockets.

Several commands on one line are separated by ';':
  tap <button>[+<button>...] [ms]   press and release, 80 ms by default
  hold <button>[+<button>...] <ms>  hold and release
  press <button>[+...]              press; released when the connection closes, at the latest
  release <button>[+...] | all      release
  stick <l|r> <x> <y> [ms]          x and y from -1 to 1, y=-1 is up; with ms it returns to the centre
  trigger <l2|r2> <0-1> [ms]        analog trigger; with ms it is released afterwards
  wait <ms>
  neutral                           release everything and centre the sticks
  ping                              does nothing, but tells whether the way through is open
Buttons: cross circle square triangle l1 r1 l2 r2 l3 r3 options share (or create) touchpad ps up down left right
"""
from __future__ import annotations

import time
from typing import Callable, Iterable

MAX_MS = 60_000
DEFAULT_TAP_MS = 80

EV_KEY, EV_ABS = 1, 3
ABS_X, ABS_Y, ABS_Z, ABS_RX, ABS_RY, ABS_RZ = 0, 1, 2, 3, 4, 5
ABS_HAT0X, ABS_HAT0Y = 16, 17
STICK_MAX = 32767

# Same layout as Linux' xpad driver for an Xbox 360 controller: south=cross, east=circle, west=square, north=triangle.
BUTTON_CODES = {
    "cross": 304,     # BTN_A
    "circle": 305,    # BTN_B
    "square": 307,    # BTN_X
    "triangle": 308,  # BTN_Y
    "l1": 310,        # BTN_TL
    "r1": 311,        # BTN_TR
    "share": 314,     # BTN_SELECT
    "options": 315,   # BTN_START
    "ps": 316,        # BTN_MODE
    "l3": 317,        # BTN_THUMBL
    "r3": 318,        # BTN_THUMBR
    "touchpad": 704,  # BTN_TRIGGER_HAPPY1. No Xbox button; the bridge turns it into a touchpad click
}
TRIGGERS = {"l2": ABS_Z, "r2": ABS_RZ}
DPAD = {"up": (ABS_HAT0Y, -1), "down": (ABS_HAT0Y, 1), "left": (ABS_HAT0X, -1), "right": (ABS_HAT0X, 1)}
STICKS = {"l": (ABS_X, ABS_Y), "r": (ABS_RX, ABS_RY)}
ALIASES = {"create": "share"}
TARGETS = set(BUTTON_CODES) | set(TRIGGERS) | set(DPAD)

Step = tuple
Event = tuple[int, int, int]


class CommandError(ValueError):
    """Invalid command. The text is sent back to the client."""


def milliseconds(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise CommandError(f"invalid duration {text!r}") from None
    if not 0 <= value <= MAX_MS:
        raise CommandError(f"the duration must be 0-{MAX_MS} ms, not {value}")
    return value


def _number(text: str, low: float, high: float, what: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise CommandError(f"invalid {what} {text!r}") from None
    if not low <= value <= high:
        raise CommandError(f"{what} must be {low:g} to {high:g}, not {text}")
    return value


def _targets(text: str) -> list[str]:
    names = []
    for raw in text.lower().split("+"):
        name = ALIASES.get(raw, raw)
        if name not in TARGETS:
            raise CommandError(f"unknown button {raw!r}")
        names.append(name)
    return names


def _side(text: str, allowed: Iterable[str]) -> str:
    side = {"left": "l", "right": "r"}.get(text.lower(), text.lower())
    if side not in allowed:
        raise CommandError(f"unknown side {text!r}")
    return side


def parse(line: str) -> list[Step]:
    """Turn a command line into steps for PadState.run. An error anywhere means nothing on the line is carried out."""
    steps: list[Step] = []
    for part in line.split(";"):
        words = part.split()
        if not words:
            continue
        cmd, args = words[0].lower(), words[1:]
        if cmd in ("tap", "hold"):
            if (cmd == "hold" and len(args) != 2) or not 1 <= len(args) <= 2:
                raise CommandError(f"usage: {cmd} <button>[+<button>...] {'<ms>' if cmd == 'hold' else '[ms]'}")
            names = _targets(args[0])
            ms = milliseconds(args[1]) if len(args) == 2 else DEFAULT_TAP_MS
            steps += [("btn", name, True) for name in names]
            steps.append(("sleep", ms / 1000))
            steps += [("btn", name, False) for name in names]
        elif cmd in ("press", "release"):
            if len(args) != 1:
                raise CommandError(f"usage: {cmd} <button>[+<button>...]")
            if cmd == "release" and args[0].lower() == "all":
                steps.append(("release_all",))
            else:
                steps += [("btn", name, cmd == "press") for name in _targets(args[0])]
        elif cmd == "stick":
            if len(args) not in (3, 4):
                raise CommandError("usage: stick <l|r> <x> <y> [ms]")
            side = _side(args[0], STICKS)
            x = _number(args[1], -1, 1, "x")
            y = _number(args[2], -1, 1, "y")
            steps.append(("stick", side, x, y))
            if len(args) == 4:
                steps.append(("sleep", milliseconds(args[3]) / 1000))
                steps.append(("stick", side, 0.0, 0.0))
        elif cmd == "trigger":
            if len(args) not in (2, 3):
                raise CommandError("usage: trigger <l2|r2> <0-1> [ms]")
            side = _side(args[0], TRIGGERS)
            value = _number(args[1], 0, 1, "strength")
            steps.append(("trigger", side, value))
            if len(args) == 3:
                steps.append(("sleep", milliseconds(args[2]) / 1000))
                steps.append(("trigger", side, 0.0))
        elif cmd == "wait":
            if len(args) != 1:
                raise CommandError("usage: wait <ms>")
            steps.append(("sleep", milliseconds(args[0]) / 1000))
        elif cmd in ("neutral", "ping"):
            if args:
                raise CommandError(f"{cmd} takes no arguments")
            if cmd == "neutral":
                steps.append(("neutral",))
        else:
            raise CommandError(f"unknown command {cmd!r}")
    return steps


def only_lets_go(steps: Iterable[Step]) -> bool:
    return all(step[0] in ("neutral", "release_all") or step[0] == "btn" and not step[2] for step in steps)


class PadState:
    """The state of one controller. Produces evdev events without knowing evdev."""

    def __init__(self, emit: Callable[[list[Event]], None], sleep: Callable[[float], None] = time.sleep):
        self.emit = emit
        self.sleep = sleep
        self.pressed: set[str] = set()
        self.hat = {ABS_HAT0X: 0, ABS_HAT0Y: 0}

    def run(self, steps: Iterable[Step]) -> None:
        batch: list[Event] = []
        for step in steps:
            if step[0] == "sleep":
                if batch:
                    self.emit(batch)
                    batch = []
                self.sleep(step[1])
            else:
                batch += self._events(step)
        if batch:
            self.emit(batch)

    def _events(self, step: Step) -> list[Event]:
        kind = step[0]
        if kind == "btn":
            _, name, down = step
            if down:
                self.pressed.add(name)
            else:
                self.pressed.discard(name)
            if name in BUTTON_CODES:
                return [(EV_KEY, BUTTON_CODES[name], int(down))]
            if name in TRIGGERS:
                return [(EV_ABS, TRIGGERS[name], 255 if down else 0)]
            axis = DPAD[name][0]
            self.hat[axis] = self._hat_value(axis, name if down else None)
            return [(EV_ABS, axis, self.hat[axis])]
        if kind == "stick":
            _, side, x, y = step
            ax, ay = STICKS[side]
            return [(EV_ABS, ax, round(x * STICK_MAX)), (EV_ABS, ay, round(y * STICK_MAX))]
        if kind == "trigger":
            _, side, value = step
            if value > 0:
                self.pressed.add(side)
            else:
                self.pressed.discard(side)
            return [(EV_ABS, TRIGGERS[side], round(value * 255))]
        if kind in ("neutral", "release_all"):
            events = [(EV_KEY, BUTTON_CODES[n], 0) for n in sorted(self.pressed) if n in BUTTON_CODES]
            self.pressed.clear()
            self.hat = {ABS_HAT0X: 0, ABS_HAT0Y: 0}
            events += [(EV_ABS, ABS_HAT0X, 0), (EV_ABS, ABS_HAT0Y, 0)]
            events += [(EV_ABS, code, 0) for code in TRIGGERS.values()]
            if kind == "neutral":
                events += [(EV_ABS, code, 0) for pair in STICKS.values() for code in pair]
            return events
        raise ValueError(f"unknown step {step!r}")

    def _hat_value(self, axis: int, pressed_now: str | None) -> int:
        if pressed_now is not None:
            return DPAD[pressed_now][1]
        held = [name for name, (a, _) in DPAD.items() if a == axis and name in self.pressed]
        return DPAD[held[-1]][1] if held else 0
