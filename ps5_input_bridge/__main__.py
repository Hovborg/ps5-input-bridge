"""Command line: ps5-input-bridge <what>. See the README."""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

from . import __version__, commands
from .config import Config, ConfigError, DIRECT_SOCKET, PAD_SOCKET, READY_FLAG, REMOTE_SOCKET, load, runtime_path


def run(config: Config) -> int:
    from . import bridge as b
    b.main(config)
    return 0


def pad() -> int:
    from . import pad as p
    return p.serve(runtime_path(PAD_SOCKET), runtime_path(REMOTE_SOCKET))


def send(args) -> int:
    lines = sys.stdin if args.stdin else [" ".join(args.line)]
    if not args.direct:
        from . import pad as p
        return p.send(runtime_path(REMOTE_SOCKET if args.remote else PAD_SOCKET), lines)
    from . import bridge as b
    try:
        return b.send_direct(lines)
    except b.Busy as exc:
        print(f"error: {exc}", flush=True)
        return 3
    except OSError as exc:  # no socket, or the bridge went away
        print(f"error: the bridge is not running or closed the connection ({exc.__class__.__name__})", flush=True)
        return 2


def wake(config: Config, check: bool) -> int:
    from . import wake as w
    if not config.wake_host:
        print("Waking is off: wake_host is not set in the config file")
        return 2
    address = (config.wake_host, w.PORT)
    key = lambda: w.read_key(config.wake_key_file, config.wake_name)
    if check:
        print("PS5:", w.console_state(address) or "no answer", "· key:", "found" if key() is not None else "missing")
        return 0
    os.nice(10)
    return w.wake(address, key, lambda text: print(text, flush=True))


def bootloader(config: Config) -> int:
    from .link import PicoLink, find_port
    port = find_port(config.port)
    if not port:
        print("error: no Debug Probe found")
        return 2
    try:
        link = PicoLink(port)
    except OSError as exc:  # serial.SerialException is one
        print(f"error: the port is in use. Stop ps5-input-bridge first ({exc.__class__.__name__})")
        return 3
    link.enter_bootloader()
    link.ser.close()
    print("Asked the Pico to restart as a USB drive for new firmware")
    return 0


def status(config: Config) -> int:
    from .link import find_port
    for unit in ("ps5-input-bridge", "ps5-input-bridge-pad"):
        word = subprocess.run(["systemctl", "--user", "is-active", unit], capture_output=True, text=True).stdout.strip()
        print(f"{unit}: {word}")
    print("Debug Probe:", find_port(config.port) or "not found")
    for name in (PAD_SOCKET, REMOTE_SOCKET, DIRECT_SOCKET):
        print(f"{runtime_path(name)}: {'there' if os.path.exists(runtime_path(name)) else 'missing'}")
    through = os.path.exists(runtime_path(READY_FLAG))
    print("Ready:", "yes" if through else "no")
    return 0 if through else 1


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="ps5-input-bridge", description="People and programs share one PlayStation 5 controller.")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--config", help="settings file (default: ~/.config/ps5-input-bridge/config.toml)")
    sub = parser.add_subparsers(dest="what", required=True)
    sub.add_parser("run", help="service: merge all sources and send them to the Pico")
    sub.add_parser("pad", help="service: the virtual controller")
    p = sub.add_parser("send", help="send commands to the game", epilog=commands.__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    way = p.add_mutually_exclusive_group()
    way.add_argument("--direct", action="store_true", help="straight to the bridge, one program at a time; answers ok, menu or offline")
    way.add_argument("--remote", action="store_true", help="as a person on another screen, who goes before the programs")
    p.add_argument("--stdin", action="store_true", help="one command line per line on stdin, one answer per line")
    p.add_argument("line", nargs="*")
    sub.add_parser("status", help="is everything running, and does it get through?")
    p = sub.add_parser("wake", help="wake the PS5 from rest mode")
    p.add_argument("--check", action="store_true", help="only show how it is doing")
    sub.add_parser("bootloader", help="get the Pico ready for new firmware without touching its button")
    args = parser.parse_args(argv)
    if args.what == "send" and args.stdin == bool(args.line):
        parser.error("use either a command line or --stdin")
    if args.config:
        os.environ["PS5_INPUT_BRIDGE_CONFIG"] = os.path.abspath(args.config)  # also for the process that wakes the console
    try:
        if args.what == "send":
            return send(args)
        if args.what == "pad":
            return pad()
        config = load()
        if args.what == "wake":
            return wake(config, args.check)
        return {"run": run, "bootloader": bootloader, "status": status}[args.what](config)
    except (ConfigError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
