"""Every button, analog triggers and both sticks, one step at a time. The sender and the reader go through the same list."""
from __future__ import annotations

from ps5_input_bridge.link import BUTTONS, state


def all_steps() -> list[tuple[str, bytes]]:
    steps = [(name, state([name])) for name in BUTTONS]
    steps += [(f"l2 {v}", state(l2=v)) for v in (1, 64, 128, 255)] + [(f"r2 {v}", state(r2=v)) for v in (1, 64, 128, 255)]
    for axis in ("lx", "ly", "rx", "ry"):
        steps += [(f"{axis} {v}", state(**{axis: v})) for v in (-32768, -8000, 8000, 32767)]
    steps.append(("25 % brake and 75 % gas", state(l2=64, r2=191)))
    steps.append(("everything at once", state(BUTTONS, 255, 255, 32767, -32768, -32768, 32767)))
    return steps
