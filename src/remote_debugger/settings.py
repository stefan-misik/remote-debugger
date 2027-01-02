"""Menu settings that survive a reboot. Wi-Fi and AP secrets stay in NetworkManager."""

import json
import logging
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from .probes import PROBE_TYPES, TARGET_PROFILES

log = logging.getLogger(__name__)

MAX_SPEED_KHZ = 24_000
MAX_ADDRESS = 0xFFFF_FFFF
NETWORK_MODES = ("wifi", "ap")


@dataclass(frozen=True)
class Settings:
    probe: str | None = None
    profile: str | None = None
    speed_khz: int | None = None  # None: the Target Profile's default.
    connect_under_reset: bool = False
    flash_address: int = 0x0800_0000
    network_mode: str = "wifi"
    web_enabled: bool = False


def _whole(value: object, low: int, high: int) -> bool:
    return type(value) is int and low <= value <= high


_VALID = {
    "probe": lambda v: v is None or v in PROBE_TYPES,
    "profile": lambda v: v is None or v in TARGET_PROFILES,
    "speed_khz": lambda v: v is None or _whole(v, 1, MAX_SPEED_KHZ),
    "connect_under_reset": lambda v: type(v) is bool,
    "flash_address": lambda v: _whole(v, 0, MAX_ADDRESS),
    "network_mode": lambda v: v in NETWORK_MODES,
    "web_enabled": lambda v: type(v) is bool,
}


def is_valid(name: str, value: object) -> bool:
    try:
        return _VALID[name](value)
    except TypeError:  # An unhashable value from a damaged file.
        return False


class SettingsStore:
    def __init__(self, path: Path):
        self._path = path

    def load(self) -> Settings:
        """Keep every usable value. A damaged file must not stop the Appliance."""
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("expected an object")
        except FileNotFoundError:
            return Settings()
        except (OSError, ValueError) as error:
            log.warning("Using default settings, cannot read %s: %s", self._path, error)
            return Settings()
        values = {}
        for field in fields(Settings):
            if field.name in data:
                if is_valid(field.name, data[field.name]):
                    values[field.name] = data[field.name]
                else:
                    log.warning("Ignoring invalid setting: %s", field.name)
        return Settings(**values)

    def save(self, settings: Settings) -> None:
        """Replace the file atomically: the Pi can lose power at any time."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        draft = self._path.with_suffix(".tmp")
        with draft.open("w", encoding="utf-8") as file:
            json.dump(asdict(settings), file, indent=2)
            file.flush()
            os.fsync(file.fileno())
        os.replace(draft, self._path)
        folder = os.open(self._path.parent, os.O_RDONLY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)
