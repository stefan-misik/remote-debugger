"""Read-only administrator configuration. Menu settings live in settings.py."""

from dataclasses import dataclass
from pathlib import Path

from .hardware import HATS

DEFAULT_PATH = Path("/etc/remote-debugger/config.yaml")
BOOT_FIRMWARE = Path("/boot/firmware/remote-debugger")


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    hat: str | None = None
    ui_scale: int | None = None
    gdb_port: int = 3333
    web_port: int = 8080
    boot_firmware: Path = BOOT_FIRMWARE
    uploaded_firmware: Path | None = None  # None: inside the state directory.


def _section(value: object, name: str, allowed: set[str]) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ConfigError(f"{name} must be a mapping")
    unknown = sorted(str(key) for key in value.keys() - allowed)
    if unknown:
        raise ConfigError(f"unknown setting in {name}: {', '.join(unknown)}")
    return value


def _port(ports: dict, name: str, default: int) -> int:
    port = ports.get(name, default)
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ConfigError(f"ports.{name} must be a whole number from 1024 to 65535")
    return port


def _folder(folders: dict, name: str, default: Path | None) -> Path | None:
    value = folders.get(name)
    if value is None:
        return default
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise ConfigError(f"firmware.{name} must be an absolute path")
    return Path(value)


def parse_config(data: object) -> Config:
    data = _section(data, "the configuration", {"hat", "ui_scale", "ports", "firmware"})
    # YAML reads an unquoted 1.44 as a number.
    hat = str(data["hat"]) if data.get("hat") is not None else None
    if hat is not None and hat not in HATS:
        raise ConfigError(f"hat must be one of {', '.join(HATS)}")
    scale = data.get("ui_scale")
    if scale is not None and (type(scale) is not int or scale not in (1, 2)):
        raise ConfigError("ui_scale must be 1 or 2")
    ports = _section(data.get("ports"), "ports", {"gdb", "web"})
    folders = _section(data.get("firmware"), "firmware", {"boot", "uploads"})
    config = Config(
        hat, scale, _port(ports, "gdb", Config.gdb_port), _port(ports, "web", Config.web_port),
        _folder(folders, "boot", BOOT_FIRMWARE), _folder(folders, "uploads", None),
    )
    if config.gdb_port == config.web_port:
        raise ConfigError("ports.gdb and ports.web must differ")
    return config


def load_config(path: Path | None = None) -> Config:
    """An explicitly named file must exist. The default one is optional."""
    source = path or DEFAULT_PATH
    try:
        content = source.read_text(encoding="utf-8")
    except FileNotFoundError:
        if path is None:
            return Config()
        raise ConfigError(f"{source}: file not found") from None
    except (OSError, UnicodeDecodeError) as error:
        raise ConfigError(f"{source}: {error}") from None

    import yaml

    try:
        return parse_config(yaml.safe_load(content))
    except (yaml.YAMLError, ConfigError) as error:
        raise ConfigError(f"{source}: {error}") from None
