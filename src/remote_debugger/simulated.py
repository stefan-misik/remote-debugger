"""Stand-ins for the emulator: a desktop's own Wi-Fi and power must stay untouched."""

import logging
from time import sleep

from .errors import AppError
from .network import (NetworkStatus, WifiNetwork, check_ap_name, check_ap_password,
                      check_wifi_password, generate_password)

log = logging.getLogger(__name__)


class SimulatedNetwork:
    """Any valid password works, except "wrong-password"."""

    def __init__(self, *, delay: float = 1.0):
        self._delay = delay
        self._known = {"Workshop"}
        self._ssid: str | None = "Workshop"
        self._ap_active = False
        self._ap_name = "remote-debugger"
        self._ap_password = generate_password()

    def prepare(self) -> None:
        pass

    def status(self) -> NetworkStatus:
        if self._ap_active:
            return NetworkStatus("ap", self._ap_name)
        return NetworkStatus("wifi", self._ssid) if self._ssid else NetworkStatus()

    def known(self) -> list[str]:
        return sorted(self._known)

    def scan(self) -> list[WifiNetwork]:
        if self._ap_active:
            raise AppError("Stop the access point to scan")
        sleep(self._delay)
        return [WifiNetwork(ssid, signal, secured, ssid in self._known, enterprise)
                for ssid, signal, secured, enterprise in (
                    ("Workshop", 82, True, False), ("Laboratory 2.4 GHz north wing", 64, True, False),
                    ("Guest", 41, False, False), ("Company", 30, True, True))]

    def connect(self, ssid: str, password: str | None) -> None:
        if password is not None:
            check_wifi_password(password)
        sleep(self._delay)
        if password == "wrong-password":
            raise AppError("Wrong password")
        self._known.add(ssid)
        self._ssid, self._ap_active = ssid, False

    def forget(self, ssid: str) -> None:
        self._known.discard(ssid)
        if self._ssid == ssid:
            self._ssid = None

    def ap_name(self) -> str:
        return self._ap_name

    def ap_password(self) -> str:
        return self._ap_password

    def _require_ap_stopped(self) -> None:
        if self._ap_active:
            raise AppError("Stop the access point first")

    def set_ap_name(self, name: str) -> None:
        check_ap_name(name)
        self._require_ap_stopped()
        self._ap_name = name

    def set_ap_password(self, password: str) -> None:
        check_ap_password(password)
        self._require_ap_stopped()
        self._ap_password = password

    def start_ap(self) -> None:
        sleep(self._delay)
        self._ap_active = True

    def stop_ap(self) -> None:
        sleep(self._delay)
        self._ap_active = False


class SimulatedSystem:
    def hostname(self) -> str:
        return "emulator"

    def restart(self) -> None:
        log.warning("Simulated restart")

    def shut_down(self) -> None:
        log.warning("Simulated shutdown")

    def health(self) -> list[tuple[str, str]]:
        return [("CPU", "42 °C"), ("Free memory", "256 MB"), ("Pi power", "OK")]
