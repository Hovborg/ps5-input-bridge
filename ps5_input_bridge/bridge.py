"""The bridge: DualSenses over Bluetooth, the virtual controller and one program go to the same Pico, all at once.

Three kinds of sources are added together every 5 ms, and none of them can stop the others:
  Controller   up to two DualSenses on the Pi's Bluetooth
  VirtualPad   the virtual controller from pad.py
  the client   one program on the direct channel (`ps5-input-bridge send --direct`)
The bridge keeps running without controllers, and while the Debug Probe is unplugged. The client is answered `ok`, `menu` (a person
pressed Options or PS, so its input is kept out for a moment) or `offline` (nothing reaches the Pico right now)."""
from __future__ import annotations

from collections import deque
import math
import os
from pathlib import Path
import re
import select
import signal
import socket
import struct
import subprocess
import sys
import threading
import time

from . import commands
from .config import Config, DIRECT_SOCKET, LOCK_FILE, READY_FLAG, TRACE_FILE, runtime_path
from .link import BUTTONS, EvdevState, PULSE_S, PicoLink, RELEASED, ReturnWire, find_port, state
from .pad import DEVICE_NAME

REPORT = struct.Struct("<HBBhhhh")
DUALSENSE = "DualSense Wireless Controller"
TOUCHPAD, MOTION = " Touchpad", " Motion Sensors"
BTN_LEFT = 272   # a physical click on the touchpad. BTN_TOUCH is only a finger resting on it
DEAD = 8         # at rest the sticks are up to 5 from the centre (measured on two controllers)
MENU_S = 3.0     # the program's input is kept out this long when a person opens a menu. The connection stays
SLIP_S = 0.15    # nothing new from the client: release its buttons, but keep the connection
RETRY_S = 0.25   # how often the probe is tried again
RADIO_S = 0.2    # a DualSense sends about 650 times a second, even untouched. Silent this long: release its buttons
LONG_S = 0.05    # a gap in the stream to the Pico worth a line in the log. The Pico itself lets go after 0.1 s
SCAN_S = 0.8     # how often new controllers are looked for


def log(text: str) -> None:
    print(text, flush=True)


def describe(report_: bytes) -> str:
    bits, l2, r2, *_ = REPORT.unpack(report_)
    return " ".join([k for k, n in BUTTONS.items() if bits >> n & 1] + [f"{k}={v}" for k, v in (("l2", l2), ("r2", r2)) if v]) or "-"


class Trace:
    """The latest presses of buttons and triggers, people and programs apart. In memory only, until SIGUSR1 asks for it."""

    def __init__(self):
        self.lines, self.last = deque(maxlen=30000), None

    def add(self, people: bytes, program: bytes, t: float | None = None) -> None:
        if (new := (people[:4], program[:4])) != self.last:
            self.last = new
            self.lines.append((time.time() if t is None else t, people, program))

    def save(self, path: str) -> threading.Thread:
        lines = list(self.lines)

        def write():
            with open(path, "w", encoding="utf-8") as f:
                for t, a, b in lines:
                    f.write(f"{time.strftime('%H:%M:%S', time.localtime(t))}.{int(t % 1 * 1000):03d} people: {describe(a)} | program: {describe(b)}\n")
        thread = threading.Thread(target=write, daemon=True)  # must not hold the bridge up
        thread.start()
        return thread


def stick(x: int, y: int) -> tuple[int, int]:
    """Two axes from 0..255 to -32767..32767. Silent close to the centre; from 16 and out it is the controller's own value,
    so this dead zone is not added on top of the game's."""
    x, y = x - 128, y - 128
    k = min(1.0, max(0.0, (math.hypot(x, y) - DEAD) / DEAD)) * 32767 / 127
    return tuple(max(-32767, min(32767, round(v * k))) for v in (x, y))


def report(s: EvdevState, *, bluetooth: bool, click: bool = False, virtual: bool = False) -> bytes:
    a = s.axes
    # hid-playstation reports by position (307 NORTH, 308 WEST). EvdevState uses xpad's names for the same codes.
    swap = {"square": "triangle", "triangle": "square"}
    keys = {swap.get(k, k) for k in s.down} if bluetooth else set(s.down)
    # Brook Wingman P5, manual p. 6 and 15, X360 Mode 1: touchpad click is Back, Create is Back + Start. Bit 5 is "share" in link.py.
    if (bluetooth or virtual) and "share" in keys:
        keys.add("options")
    if click or "touchpad" in keys:
        keys.discard("touchpad")
        keys.add("share")
    if a[16]:
        keys.add("left" if a[16] < 0 else "right")
    if a[17]:
        keys.add("up" if a[17] < 0 else "down")
    (x, y), (rx, ry) = (stick(a[0], a[1]), stick(a[3], a[4])) if bluetooth else ((a[0], a[1]), (a[3], a[4]))
    return state(keys, a[2], a[5], x, -y, rx, -ry)


def together(one: bytes, other: bytes) -> bytes:
    a, b = REPORT.unpack(one), REPORT.unpack(other)
    bits = a[0] | b[0]
    if bits & 0x400:
        bits &= ~0x30  # PS + Back + Start would reset the adapter to factory settings
    for pair in (3, 12):  # opposite arrows cancel out
        if bits & pair == pair:
            bits &= ~pair
    axes = [max(-32767, min(32767, x + y)) for x, y in zip(a[3:], b[3:])]
    return REPORT.pack(bits, min(255, a[1] + b[1]), min(255, a[2] + b[2]), *axes)


def snapshot(dev, *, dualsense: bool = True) -> EvdevState:
    s = EvdevState()
    for code, _ in dev.capabilities()[3]:
        info = dev.absinfo(code)  # capabilities() remembers the values from when it was opened
        if dualsense and code in range(6) and (info.min, info.max) != (0, 255):
            raise RuntimeError("Unknown axis scale")
        s.feed(3, code, info.value)
    for code in dev.active_keys():
        s.feed(1, code, 1)
    return s


def alive(dev) -> bool:
    """Has anything arrived since last time? Read raw: it is 5000 events a second, and the content is not used."""
    try:
        return bool(os.read(dev.fd, 65536))
    except BlockingIOError:
        return False


def find_inputs() -> tuple[dict[str, tuple[str, str, str]], str | None]:
    """Match buttons, touchpad and motion sensor by Bluetooth identity, never by event number. Gives (controllers, the virtual one)."""
    groups, virtual = {}, None
    for p in Path("/sys/class/input").glob("event*/device/name"):
        try:
            name = p.read_text().strip()
            path = "/dev/input/" + p.parent.parent.name
            if name == DEVICE_NAME:
                virtual = path
            elif name in (DUALSENSE, DUALSENSE + TOUCHPAD, DUALSENSE + MOTION):
                uid = (p.parent / "uniq").read_text().strip()
                if uid:
                    groups.setdefault(uid, {})[name] = path
        except OSError:
            continue
    whole = {uid: (paths[DUALSENSE], paths[DUALSENSE + TOUCHPAD], paths[DUALSENSE + MOTION]) for uid, paths in groups.items() if len(paths) == 3}
    return whole, virtual


def close_aside(dev) -> None:
    """Close a device in a thread. The kernel takes 8-24 ms, and the bridge must not stand still that long."""
    threading.Thread(target=dev.close, daemon=True).start()


def switch_off(uid: str):
    """Disconnect Bluetooth. A DualSense then switches itself off, and connects again when PS is pressed."""
    if not re.fullmatch(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}", uid):
        return None
    return subprocess.Popen(["bluetoothctl", "disconnect", uid.upper()], stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def wake_console():
    """Wakes the PS5 if it is in rest mode, and does nothing if it is on. In a process of its own, because it can take a minute and a half."""
    return subprocess.Popen([sys.executable, "-IB", str(Path(__file__).resolve().parent.parent / "bin" / "ps5-input-bridge"), "wake"], stdin=subprocess.DEVNULL)


class Controller:
    """Keeps the input of each physical controller apart until the final merge."""

    def __init__(self, dev, touch, now=0.0, motion=None, name=""):
        self.dev, self.touch, self.motion, self.name = dev, touch, motion, name
        self.heard, self.silent, self.silences, self.longest = now, False, 0, 0.0
        self.state = snapshot(dev)
        self.click = BTN_LEFT in touch.active_keys()
        self.until = 0.0
        self.dropped = set()
        self.armed = False  # counts from the first moment it is at rest
        self.last = RELEASED
        self.used, self.ref = now, self.position()
        self.changes = self.clicks = self.releases = 0

    @classmethod
    def connect(cls, uid, paths, now):
        import evdev
        from contextlib import ExitStack
        with ExitStack() as stack:
            devices = []
            for path in paths:
                devices.append(evdev.InputDevice(path))
                stack.callback(close_aside, devices[-1])
            for device, name in zip(devices, (DUALSENSE, DUALSENSE + TOUCHPAD, DUALSENSE + MOTION)):
                if device.name != name or device.uniq != uid or (device.info.bustype, device.info.vendor, device.info.product) != (5, 0x054C, 0x0CE6):
                    raise RuntimeError("Not the expected Bluetooth controller")
            dev, touch, motion = devices
            if BTN_LEFT not in touch.capabilities().get(1, []):
                raise RuntimeError("The touchpad has no click")
            controller = cls(dev, touch, now, motion, uid[-5:])
            stack.pop_all()
            return controller

    def close(self):
        for dev in (self.dev, self.touch, self.motion):
            if dev:
                close_aside(dev)

    def position(self):
        return self.state.down | ({"click"} if self.click else set()), dict(self.state.axes)

    def touched(self, now):
        """Only changes count as use: a controller stuck in the sofa should be switched off too. Stick jitter at rest does not count."""
        (keys, axes), (keys0, axes0) = new, _ = self.position(), self.ref
        if keys != keys0 or any(abs(v - axes0[k]) > (DEAD if k < 6 else 0) for k, v in axes.items()):
            self.ref, self.used = new, now

    def menu(self) -> bool:
        """Options or PS. Create also sends Start to the adapter, but is not a menu."""
        return self.armed and not self.silent and bool(self.state.down & {"options", "ps"})

    def listen(self, now):
        """When the radio drops out no events arrive, and whatever was held last would hang. The motion sensor sends all the time,
        so its silence reveals the dropout."""
        if self.motion is None:
            return
        if alive(self.motion):
            gap, self.heard = now - self.heard, now
            self.longest = max(self.longest, gap)
            if self.silent:
                self.silent = False
                self.state = snapshot(self.dev)
                self.click = BTN_LEFT in self.touch.active_keys()
                log(f"DualSense {self.name}: the radio is back after {gap:.1f} s")
        elif not self.silent and now - self.heard > RADIO_S:
            self.silent = True
            self.silences += 1
            log(f"DualSense {self.name}: the radio is silent. Released: {describe(self.last)}")

    def counts(self):
        return dict(armed=self.armed, changes=self.changes, clicks=self.clicks, releases=self.releases, radio_dropouts=self.silences,
                    longest_gap_ms=round(self.longest * 1000))

    def update(self, ready, now) -> bytes:
        self.listen(now)
        for device in (self.dev, self.touch):
            if device not in ready:
                continue
            for e in device.read():
                if e.type == 0 and e.code == 3:  # SYN_DROPPED: events were lost, so read everything again at the next SYN_REPORT
                    self.dropped.add(id(device))
                elif id(device) in self.dropped:
                    if e.type == 0 and e.code == 0:
                        if device is self.dev:
                            self.state = snapshot(device)
                        else:
                            self.click = BTN_LEFT in device.active_keys()
                        self.dropped.remove(id(device))
                elif device is self.touch:
                    if e.type == 1 and e.code == BTN_LEFT:
                        self.click = bool(e.value)
                        if self.click:
                            self.clicks += 1
                            self.until = now + 0.024  # a very short click still has to reach the game
                        else:
                            self.releases += 1
                else:
                    self.state.feed(e.type, e.code, e.value)
        current = report(self.state, bluetooth=True, click=self.click or now < self.until)
        self.touched(now)
        if current == RELEASED and not self.dropped:
            self.armed = True
        if not self.armed or self.dropped or self.silent:
            current = RELEASED
        self.changes += int(self.last != current)
        self.last = current
        return current


class VirtualPad:
    """The virtual controller from pad.py. It decides itself who may use it, and releases everything when a program leaves."""

    def __init__(self, dev):
        self.dev = dev
        self.state = snapshot(dev, dualsense=False)

    @classmethod
    def connect(cls, path):
        import evdev
        dev = evdev.InputDevice(path)
        try:
            if dev.name != DEVICE_NAME:
                raise RuntimeError("Not the virtual controller")
            return cls(dev)
        except BaseException:
            close_aside(dev)
            raise

    def update(self, ready) -> bytes:
        if self.dev in ready:
            lost = False
            for e in self.dev.read():
                lost |= e.type == 0 and e.code == 3
                self.state.feed(e.type, e.code, e.value)
            if lost:
                self.state = snapshot(self.dev, dualsense=False)
        return report(self.state, bluetooth=False, virtual=True)


class Controllers:
    def __init__(self, switch_off=switch_off, wake=lambda: None, idle_off_s: float = 300.0, most: int = 2):
        self.pads: dict[str, Controller] = {}
        self.switch_off, self.wake, self.idle_off_s, self.most = switch_off, wake, idle_off_s, most
        self.waking = None
        self.scanned = self.ps = False
        self.virtual: VirtualPad | None = None
        self.scan_at = 0.0
        self.running = []

    def scan(self, now):
        if now < self.scan_at:
            return
        self.scan_at = now + SCAN_S
        self.running = [p for p in self.running if p.poll() is None]
        found, virtual = find_inputs()
        new = False
        for uid, paths in found.items():
            if uid not in self.pads and len(self.pads) < self.most:
                try:
                    self.pads[uid] = Controller.connect(uid, paths, now)
                    new = True
                    log(f"DualSense {uid[-5:]} is on ({len(self.pads)} in all)")
                except (OSError, RuntimeError):
                    continue
        if new and self.scanned:  # if it was on before the bridge started, nobody is switching it on now
            self.start_waking()
        self.scanned = True
        if virtual and not self.virtual:
            try:
                self.virtual = VirtualPad.connect(virtual)
                log("The virtual controller is in")
            except (OSError, RuntimeError):
                pass
        self.rest(now)

    def start_waking(self):
        if self.waking is None or self.waking.poll() is not None:
            try:
                self.waking = self.wake()
            except OSError as e:
                log(f"The PS5 could not be woken ({e.__class__.__name__})")

    def rest(self, now):
        """Switch off the one that has been lying untouched. Everything else carries on."""
        if not self.idle_off_s:
            return
        for uid, c in self.pads.items():
            if now - c.used >= self.idle_off_s:
                c.used = now  # if it fails, the next try is a full period later
                log(f"DualSense {uid[-5:]} has been untouched for {self.idle_off_s / 60:g} min and is switched off")
                try:
                    if p := self.switch_off(uid):
                        self.running.append(p)
                except OSError as e:
                    log(f"It could not be switched off ({e.__class__.__name__})")

    def devices(self):
        return [d for c in self.pads.values() for d in (c.dev, c.touch)] + ([self.virtual.dev] if self.virtual else [])

    def menu(self) -> tuple[bool, bool]:
        """(on one of the DualSenses, on the virtual one). The virtual one keeps its own programs out by itself."""
        return any(c.menu() for c in self.pads.values()), bool(self.virtual and self.virtual.state.down & {"options", "ps"})

    def read(self, ready, now) -> tuple[bytes, bytes]:
        """(the DualSenses, the virtual one)."""
        people = virtual = RELEASED
        for uid, c in list(self.pads.items()):
            try:
                people = together(people, c.update(ready, now))
            except OSError:
                self.pads.pop(uid).close()
                log(f"DualSense {uid[-5:]} is gone ({len(self.pads)} left). The rest carries on")
        ps = any("ps" in c.state.down for c in self.pads.values())
        if ps and not self.ps:
            self.start_waking()
        self.ps = ps
        if self.virtual:
            try:
                virtual = self.virtual.update(ready)
            except OSError:
                close_aside(self.virtual.dev)
                self.virtual = None
                log("The virtual controller is gone")
        return people, virtual

    def counts(self):
        return [c.counts() for c in self.pads.values()]

    def close(self):
        for c in self.pads.values():
            c.close()
        if self.virtual:
            close_aside(self.virtual.dev)


class Output:
    """The way to the Pico. If the probe drops out it is tried again while everything else carries on."""

    def __init__(self, link):
        self.link, self.down, self.retry_at, self.wire = link, None, 0.0, ReturnWire()

    def send(self, message: bytes, now: float) -> bool:
        if self.down is not None:
            if now < self.retry_at:
                return False
            self.retry_at = now + RETRY_S
            if not self.link.reconnect():
                return False
        try:
            self.link.send(message)
        except OSError as e:  # including serial.SerialTimeoutException
            if self.down is None:
                log(f"The Debug Probe dropped out ({e.__class__.__name__}). Trying again")
                self.down, self.retry_at = now, now + RETRY_S
            return False
        if self.down is not None:
            log(f"The Debug Probe is back after {now - self.down:.1f} s")
            self.down = None
        return True

    def listen(self, now: float) -> None:
        """The Pico's own counts, if the return wire is connected. Without it nothing happens."""
        if self.down is None:
            try:
                if line := self.wire.feed(self.link.read(), now):
                    log(line)
            except OSError:
                pass  # send will notice

    def gets_through(self, now: float) -> bool:
        return self.down is None and self.wire.ok(now)


def direct_address() -> str:
    return runtime_path(DIRECT_SOCKET)


def channel() -> socket.socket:
    return socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)


def direct_steps(line: str) -> list:
    # Only button names are translated; the shared parser checks the rest. See report() for what the adapter expects.
    aliases = {"touchpad": "share", "share": "share+options", "create": "share+options"}
    return commands.parse(re.sub(r"\b(touchpad|share|create)\b", lambda m: aliases[m[0]], line.lower()))


class Busy(RuntimeError):
    """Another program is in control."""


def send_direct(lines) -> int:
    """One program straight to the bridge. Also sends while waiting, so a lost client never leaves a button held.
    0 = every line understood, 1 = at least one was not."""
    import fcntl
    from contextlib import ExitStack
    with ExitStack() as stack, channel() as client:
        owner = os.open(runtime_path(LOCK_FILE), os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
        stack.callback(os.close, owner)
        try:
            fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Busy("another program is in control") from None
        client.settimeout(1)
        client.connect(direct_address())
        if client.recv(8) != b"ok":
            raise Busy("another program is in control")
        held = EvdevState()
        answer, status = "ok", 0

        def emit(events):
            nonlocal answer
            for event in events:
                held.feed(*event)
            client.sendall(report(held, bluetooth=False))
            if not (r := client.recv(8)):
                raise ConnectionResetError("the bridge closed the connection")
            if r != b"ok":
                answer = r.decode()

        def wait(seconds):
            end = time.monotonic() + seconds
            while (left := end - time.monotonic()) > 0:
                time.sleep(min(left, 0.02))
                if left > 0.02:
                    emit([])

        player = commands.PadState(emit, wait)
        for line in lines:
            if not line.strip():
                continue
            answer = "ok"
            try:
                steps = direct_steps(line)
            except commands.CommandError as exc:
                answer, status = f"error: {exc}", 1
            else:
                player.run(steps)
                if not steps:
                    emit([])  # ping: ask the bridge
            print(answer, flush=True)
        return status


def relay(pads, server, out, running, stats, ready_flag=lambda up: None, asked=lambda: False):
    client, trace = None, Trace()
    program = RELEASED
    last_program = menu_until = client_out_until = listen_at = 0.0
    slipped = up = False
    last = None

    def goodbye(why):
        nonlocal client, program
        client.close()
        client, program = None, RELEASED
        log(f"The program is disconnected: {why}")

    try:
        while running():
            pads.scan(time.monotonic())
            ready = select.select([server] + pads.devices() + ([client] if client else []), [], [], PULSE_S)[0]
            now = time.monotonic()
            people, virtual = pads.read(ready, now)
            here, remote = pads.menu()
            if here or remote:
                if now >= client_out_until and (client or here and virtual != RELEASED):
                    log("Options or PS: the program's input is kept out for a moment")
                client_out_until = now + MENU_S
                if here:
                    menu_until = client_out_until
            kept_out = now < client_out_until
            if server in ready:
                try:
                    other, _ = server.accept()
                except OSError:
                    other = None
                if other and client:
                    other.close()
                elif other:
                    other.setblocking(False)
                    client, last_program, slipped = other, now, False
                    log("A program is connected")
                    try:
                        client.send(b"ok")
                    except OSError:
                        goodbye("it did not answer")
            ack = False
            if client in ready:
                try:
                    packet = client.recv(REPORT.size + 1)
                except BlockingIOError:
                    packet = None
                except OSError:
                    packet = b""
                if packet is not None and len(packet) == REPORT.size:
                    program, last_program, ack, slipped = packet, now, True, False
                elif packet is not None:
                    goodbye("it closed the connection" if not packet else "wrong message")
            if client and program != RELEASED and now - last_program > SLIP_S:
                program = RELEASED
                stats["slips"] += 1
                if not slipped:
                    log(f"Nothing new from the program for {SLIP_S * 1000:.0f} ms: its buttons are released, the connection stays")
                slipped = True
            automatic = together(RELEASED if now < menu_until else virtual, RELEASED if kept_out else program)
            trace.add(people, automatic)
            if automatic != RELEASED:
                stats["program"] += 1
                stats["both"] += int(people != RELEASED)
            sent = out.send(together(people, automatic), now)
            stats["sent"] += int(sent)
            if last is not None and now - last > LONG_S:
                stats["gaps"] += 1
                log(f"The bridge stood still for {(now - last) * 1000:.0f} ms")
            last = now
            if now >= listen_at:
                listen_at = now + 0.1
                out.listen(now)
            through = sent and out.gets_through(now)
            if (through and pads.virtual is not None) != up:
                up = not up
                ready_flag(up)
            if ack and client:
                try:
                    client.send(b"offline" if not through else b"menu" if kept_out else b"ok")
                except BlockingIOError:
                    stats["unread"] += 1  # the program does not read the answers. That must never hold a person's controller up
                except OSError:
                    goodbye("it did not answer")
            if asked():
                trace.save(runtime_path(TRACE_FILE))
                log(f"{stats} {pads.counts()} virtual={pads.virtual is not None} program={client is not None} {out.wire}")
    finally:
        ready_flag(False)
        if client:
            client.close()


def slot_free(path: Path) -> bool:
    if not path.exists():
        return True
    if not path.is_socket() or path.is_symlink() or path.stat().st_uid != os.getuid():
        raise RuntimeError(f"Something unknown is in the way: {path}")
    if any(line.endswith(" " + str(path)) for line in Path("/proc/net/unix").read_text().splitlines()):
        return False
    path.unlink(missing_ok=True)  # a leftover from a process that was killed
    return True


def main(config: Config) -> None:
    from contextlib import closing
    import evdev  # noqa: F401  takes 60 ms and must not be loaded in the middle of the loop
    stats = dict(program=0, both=0, sent=0, slips=0, unread=0, gaps=0)
    active, wanted = True, False
    flag = Path(runtime_path(READY_FLAG))

    def finish(*_):
        nonlocal active
        active = False

    def ask(*_):  # the printing itself happens in the loop: a signal in the middle of a print causes an error
        nonlocal wanted
        wanted = True

    def asked():
        nonlocal wanted
        answer, wanted = wanted, False
        return answer

    def ready_flag(up):
        """pad.py only answers ok while this file exists. Otherwise its presses do not reach the console."""
        flag.touch() if up else flag.unlink(missing_ok=True)

    signal.signal(signal.SIGTERM, finish)
    signal.signal(signal.SIGINT, finish)
    signal.signal(signal.SIGUSR1, ask)
    os.umask(0o077)
    ready_flag(False)  # left over from a process that was killed
    address, port, told = Path(direct_address()), None, ""
    while active:
        waiting = "" if slot_free(address) else "Waiting for another bridge to stop"
        if not waiting and not (port := find_port(config.port)):
            waiting = "Waiting for the Debug Probe"
        if not waiting:
            break
        if waiting != told:
            log(waiting)
            told = waiting
        time.sleep(0.5)
    if not active:
        return
    pads = Controllers(wake=wake_console if config.wake_host else lambda: None, idle_off_s=config.idle_off_minutes * 60, most=int(config.max_controllers))
    with closing(pads), channel() as server:
        server.bind(str(address))
        try:
            server.listen(1)
            server.setblocking(False)
            link = PicoLink(port)
            try:
                log("Controllers and programs → Pico")
                relay(pads, server, Output(link), lambda: active, stats, ready_flag, asked)
            finally:
                try:
                    link.close()
                except Exception as e:  # the probe is gone, and then the Pico lets go of everything itself
                    log(f"Closed without the probe ({e.__class__.__name__})")
        finally:
            address.unlink(missing_ok=True)
