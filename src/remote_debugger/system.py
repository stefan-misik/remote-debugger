"""Power control and health of the Raspberry Pi."""

import socket
import subprocess
from importlib import metadata
from pathlib import Path
from typing import Protocol

from .errors import AppError


class System(Protocol):
    def hostname(self) -> str: ...
    def restart(self) -> None: ...
    def shut_down(self) -> None: ...
    def health(self) -> list[tuple[str, str]]: ...


def app_version() -> str:
    try:
        return metadata.version("remote-debugger")
    except metadata.PackageNotFoundError:
        return "unknown"


def _read(path: Path) -> str | None:
    try:
        return path.read_text().strip()
    except OSError:
        return None


class LinuxSystem:
    def __init__(self, root: Path = Path("/")):
        self._root = root

    def hostname(self) -> str:
        return socket.gethostname()

    def _power(self, verb: str) -> None:
        try:
            subprocess.run(("systemctl", verb), check=True, capture_output=True, timeout=15)
        except (OSError, subprocess.SubprocessError) as error:
            raise AppError(f"Cannot {verb}") from error

    def restart(self) -> None:
        self._power("reboot")

    def shut_down(self) -> None:
        self._power("poweroff")

    def _temperature(self) -> str:
        value = _read(self._root / "sys/class/thermal/thermal_zone0/temp")
        return f"{int(value) / 1000:.0f} °C" if value and value.isdigit() else "unknown"

    def _memory(self) -> str:
        for line in (_read(self._root / "proc/meminfo") or "").splitlines():
            if line.startswith("MemAvailable:"):
                return f"{int(line.split()[1]) // 1024} MB"
        return "unknown"

    def _power_supply(self) -> str:
        """The Pi's firmware driver raises an alarm when its supply voltage sags."""
        for sensor in (self._root / "sys/class/hwmon").glob("hwmon*"):
            if _read(sensor / "name") == "rpi_volt":
                alarm = _read(sensor / "in0_lcrit_alarm")
                return {"0": "OK", "1": "LOW VOLTAGE"}.get(alarm, "unknown")
        return "unknown"

    def health(self) -> list[tuple[str, str]]:
        return [("CPU", self._temperature()), ("Free memory", self._memory()),
                ("Pi power", self._power_supply())]
