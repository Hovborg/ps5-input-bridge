"""Settings from ~/.config/ps5-input-bridge/config.toml, and where the services meet. Everything has a default, so the file is optional."""
from __future__ import annotations

from dataclasses import dataclass, fields
import os
from pathlib import Path
import tomllib

DEFAULT_PATH = "~/.config/ps5-input-bridge/config.toml"

# In $XDG_RUNTIME_DIR: only your own user can reach them, and they are gone after a restart.
PAD_SOCKET = "ps5-input-bridge-pad.sock"        # programs that use the virtual controller
REMOTE_SOCKET = "ps5-input-bridge-remote.sock"  # a person on another screen
DIRECT_SOCKET = "ps5-input-bridge-direct.sock"  # one program straight to the bridge
READY_FLAG = "ps5-input-bridge-ready"           # exists only while the bridge reaches the Pico
LOCK_FILE = "ps5-input-bridge.lock"             # held by the program on the direct channel
TRACE_FILE = "ps5-input-bridge-trace.txt"       # who pressed what, written on request


def runtime_path(name: str) -> str:
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}", name)


class ConfigError(ValueError):
    """The settings file has a mistake. The text says which."""


@dataclass(frozen=True)
class Config:
    port: str = ""                 # empty: the only Debug Probe on the Pi
    max_controllers: int = 2
    idle_off_minutes: float = 5    # 0: never switch a controller off
    wake_host: str = ""            # empty: never wake the console
    wake_name: str = "PS5"
    wake_key_file: str = "~/.config/Chiaki/Chiaki.conf"


def load(path: str | None = None) -> Config:
    file = Path(path or os.environ.get("PS5_INPUT_BRIDGE_CONFIG") or DEFAULT_PATH).expanduser()
    try:
        values = tomllib.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Config()
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"{file}: {exc}") from None
    known = {f.name: f for f in fields(Config)}
    for name, value in values.items():
        if name not in known:
            raise ConfigError(f"{file}: unknown setting {name!r}. Known: {', '.join(known)}")
        default = known[name].default
        number = isinstance(value, (int, float)) and not isinstance(value, bool)
        if isinstance(default, str) != isinstance(value, str) or not isinstance(default, str) and (not number or value < 0):
            raise ConfigError(f"{file}: {name} must be {'text' if isinstance(default, str) else 'a number, 0 or more'}")
    if "max_controllers" in values and values["max_controllers"] != int(values["max_controllers"]):
        raise ConfigError(f"{file}: max_controllers must be a whole number")
    return Config(**values)
