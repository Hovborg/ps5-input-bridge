"""Wake a PlayStation 5 from rest mode with a signal over the network. Optional, and off until `wake_host` is set.

The bridge starts this when a person switches a DualSense on or presses PS. A program cannot do it. The signal needs the registration
key the console handed out when a Remote Play client such as chiaki-ng was linked to it. The key is read from that client's settings
file and never shown. Remote Play itself is not used: no picture and no controls go this way."""
from __future__ import annotations

from pathlib import Path
import re
import socket
import time

PORT = 9302
ASK = b"SRCH * HTTP/1.1\ndevice-discovery-protocol-version:00030010\n"
AWAKE, NO_KEY, NO_ANSWER, STILL_ASLEEP = 0, 4, 9, 12  # exit codes


def console_state(address, timeout=1.0, attempts=3) -> str | None:
    """'on', 'rest' or None without an answer. Asking does not wake it."""
    for _ in range(attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(timeout)
            try:
                s.sendto(ASK, address)
                m = re.match(rb"HTTP/1\.[01] (\d{3})", s.recv(2048))
            except OSError:
                continue
            if m and m[1] in (b"200", b"620"):
                return "on" if m[1] == b"200" else "rest"
    return None


def find_key(text: str, name: str = "PS5") -> int | None:
    """The console's key as a number, or None. If the file only knows one console, it is that one."""
    keys = dict(re.findall(r'^(\d+)\\rp_regist_key="?@ByteArray\(([0-9A-Fa-f]{1,8})(?:\\0|\\x0|\))', text, re.M))
    names = dict(re.findall(r"^(\d+)\\server_nickname=(.*?)\s*$", text, re.M))
    chosen = [k for n, k in keys.items() if names.get(n) == name] or (list(keys.values()) if len(keys) == 1 else [])
    return int(chosen[0], 16) if chosen else None


def read_key(path: str, name: str) -> int | None:
    try:
        return find_key(Path(path).expanduser().read_text(encoding="utf-8", errors="replace"), name)
    except OSError:
        return None


def wake_signal(key: int) -> bytes:
    return ("WAKEUP * HTTP/1.1\nclient-type:vr\nauth-type:R\nmodel:w\napp-type:r\n"
            f"user-credential:{key}\ndevice-discovery-protocol-version:00030010\n").encode("ascii")


def wake(address, get_key, say=lambda text: None, give_up=90.0, repeat=15.0, look=1.5, answer=1.0) -> int:
    now = console_state(address, answer)
    if now != "rest":
        return AWAKE if now else NO_ANSWER
    if (key := get_key()) is None:
        say("The PS5 is in rest mode, but the key to wake it is missing")
        return NO_KEY
    say("The PS5 is in rest mode and is being woken")
    start = again = time.monotonic()
    while (t := time.monotonic()) < start + give_up:
        if t >= again:
            again = t + repeat
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                    s.sendto(wake_signal(key), address)
            except OSError:
                pass
        time.sleep(look)
        if console_state(address, answer, 1) == "on":
            say(f"The PS5 is awake after {time.monotonic() - start:.0f} s")
            return AWAKE
    say("The PS5 did not wake up")
    return STILL_ASLEEP
