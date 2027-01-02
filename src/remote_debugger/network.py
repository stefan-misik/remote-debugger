"""Wi-Fi and the access point through NetworkManager, which also keeps the secrets."""

import secrets
import string
import subprocess
from dataclasses import dataclass
from time import sleep
from typing import Protocol

from .errors import AppError

AP_CONNECTION = "remote-debugger-ap"
PSK = "802-11-wireless-security.psk"
AP_PASSWORD_LENGTH = 12
SCAN_ATTEMPTS = 3
SCAN_RETRY_DELAY = 2
# Leave out characters that look alike on the LCD.
_AP_ALPHABET = "".join(c for c in string.ascii_lowercase + string.digits if c not in "il1o0")


@dataclass(frozen=True)
class NetworkStatus:
    mode: str | None = None  # "wifi", "ap" or None when offline.
    ssid: str | None = None


@dataclass(frozen=True)
class WifiNetwork:
    ssid: str
    signal: int
    secured: bool
    known: bool
    enterprise: bool = False


class Network(Protocol):
    def prepare(self) -> None: ...
    def status(self) -> NetworkStatus: ...
    def scan(self) -> list[WifiNetwork]: ...
    def known(self) -> list[str]: ...
    def connect(self, ssid: str, password: str | None) -> None: ...
    def forget(self, ssid: str) -> None: ...
    def ap_name(self) -> str: ...
    def ap_password(self) -> str: ...
    def set_ap_name(self, name: str) -> None: ...
    def set_ap_password(self, password: str) -> None: ...
    def start_ap(self) -> None: ...
    def stop_ap(self) -> None: ...


def generate_password() -> str:
    return "".join(secrets.choice(_AP_ALPHABET) for _ in range(AP_PASSWORD_LENGTH))


def check_ap_name(name: str) -> str:
    if not name or name != name.strip() or len(name.encode()) > 32 or not name.isprintable():
        raise AppError("Use 1 to 32 characters, without spaces at the ends")
    return name


def check_ap_password(password: str) -> str:
    if not (8 <= len(password) <= 63 and password.isascii() and password.isprintable()
            and " " not in password):
        raise AppError("Use 8 to 63 letters, digits or symbols, no spaces")
    return password


def check_wifi_password(password: str) -> str:
    if not (8 <= len(password) <= 64 and password.isascii() and password.isprintable()):
        raise AppError("A Wi-Fi password has 8 to 63 characters")
    if password != password.strip():  # NetworkManager's editor would trim them.
        raise AppError("Spaces at the ends are not supported")
    return password


def split_terse(line: str) -> list[str]:
    """Split one `nmcli --terse` line. Colons inside values are escaped."""
    fields, value, escaped = [], "", False
    for char in line:
        if escaped:
            value += char
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == ":":
            fields.append(value)
            value = ""
        else:
            value += char
    return [*fields, value]


def _explain(output: str) -> str:
    text = output.lower()
    if "secrets were required" in text or "no secrets" in text or "802-11-wireless-security.psk" in text:
        return "Wrong password"
    if "not authorized" in text or "insufficient privileges" in text:
        return "No permission to change the network"
    if "no network with ssid" in text or "ssid not found" in text or "could not be found" in text:
        return "Network not found"
    if "ip configuration could not be reserved" in text:
        return "No address from the network"
    if "not running" in text:
        return "NetworkManager is not running"
    if "no suitable device" in text or "not found" in text and "device" in text:
        return "No Wi-Fi adapter"
    return "The network change failed"


class NetworkManager:
    def __init__(self, interface: str = "wlan0", *, default_ap_name: str = "remote-debugger"):
        self._interface = interface
        self._default_ap_name = default_ap_name

    def _nmcli(self, *args: str, timeout: float = 15, stdin: str | None = None) -> str:
        """Secrets go through stdin: other users can read command lines."""
        try:
            result = subprocess.run(
                ("nmcli", *args), capture_output=True, text=True, timeout=timeout,
                input=stdin or "",
                env={"LC_ALL": "C.UTF-8", "PATH": "/usr/bin:/bin", "TERM": "dumb"})
        except subprocess.TimeoutExpired:
            raise AppError("The network did not respond") from None
        except OSError as error:
            raise AppError("NetworkManager is not installed") from error
        if result.returncode != 0:
            raise AppError(_explain(result.stderr + result.stdout))
        return result.stdout

    def _profiles(self, *options: str) -> list[tuple[str, str]]:
        """Return (UUID, name) for each saved or active Wi-Fi connection."""
        output = self._nmcli("--terse", "--fields", "UUID,TYPE,NAME", "connection", "show", *options)
        rows = [split_terse(line) for line in output.splitlines()]
        return [(row[0], row[2]) for row in rows if len(row) == 3 and row[1] == "802-11-wireless"]

    def _get(self, uuid: str, field: str, *, secret: bool = False) -> str:
        options = ("--show-secrets",) if secret else ()
        return self._nmcli(*options, "--escape", "no", "--get-values", field,
                           "connection", "show", uuid).removesuffix("\n")

    def _ap(self) -> str:
        uuid = next((uuid for uuid, name in self._profiles() if name == AP_CONNECTION), None)
        if uuid is None:
            raise AppError("The access point is not set up")
        return uuid

    def prepare(self) -> None:
        """Create the access point profile once, with a random password."""
        if all(name != AP_CONNECTION for _, name in self._profiles()):
            self._nmcli(
                "connection", "add", "type", "wifi", "ifname", self._interface,
                "con-name", AP_CONNECTION, "autoconnect", "no", "ssid", self._default_ap_name,
                "802-11-wireless.mode", "ap", "802-11-wireless.band", "bg",
                "ipv4.method", "shared", "ipv6.method", "disabled",
                "802-11-wireless-security.key-mgmt", "wpa-psk",
                "802-11-wireless-security.proto", "rsn",
                "802-11-wireless-security.pairwise", "ccmp",
                "802-11-wireless-security.group", "ccmp",
                # The Pi Zero W's Wi-Fi driver rejects protected management frames.
                "802-11-wireless-security.pmf", "disable")
        if not self._get(self._ap(), PSK, secret=True):
            self.set_ap_password(generate_password())

    def status(self) -> NetworkStatus:
        active = self._profiles("--active")
        if not active:
            return NetworkStatus()
        uuid, name = active[0]
        mode = "ap" if name == AP_CONNECTION else "wifi"
        return NetworkStatus(mode, self._get(uuid, "802-11-wireless.ssid"))

    def known(self) -> list[str]:
        names = {self._get(uuid, "802-11-wireless.ssid")
                 for uuid, name in self._profiles() if name != AP_CONNECTION}
        return sorted(names, key=str.lower)

    def _visible(self, rescan: str) -> list[list[str]]:
        """Return (SSID, security, signal) rows. Hidden networks have no name to choose."""
        output = self._nmcli("--terse", "--fields", "SSID,SECURITY,SIGNAL", "device", "wifi",
                             "list", "ifname", self._interface, "--rescan", rescan, timeout=40)
        rows = [split_terse(line) for line in output.splitlines()]
        return [row for row in rows if len(row) == 3 and row[0]]

    def scan(self) -> list[WifiNetwork]:
        if self.status().mode == "ap":
            raise AppError("Stop the access point to scan")
        known = set(self.known())
        # Just after boot, an earlier scan can end this one with an empty list.
        for attempt in range(SCAN_ATTEMPTS):
            if attempt:
                sleep(SCAN_RETRY_DELAY)
            rows = self._visible("yes")
            if rows:
                break
        best: dict[str, WifiNetwork] = {}
        for ssid, security, signal in rows:
            network = WifiNetwork(ssid, int(signal or 0), security not in ("", "--"), ssid in known,
                                  "802.1X" in security)
            if ssid not in best or network.signal > best[ssid].signal:
                best[ssid] = network
        return sorted(best.values(), key=lambda network: -network.signal)

    def _find(self, ssid: str) -> list[str]:
        return [uuid for uuid, name in self._profiles()
                if name != AP_CONNECTION and self._get(uuid, "802-11-wireless.ssid") == ssid]

    def connect(self, ssid: str, password: str | None) -> None:
        known = self._find(ssid)
        if password is None:
            if known:
                self._activate(known[0])
            else:
                self._nmcli("device", "wifi", "connect", ssid, "ifname", self._interface, timeout=90)
            return

        check_wifi_password(password)
        if known:
            uuid = known[0]
            previous = self._get(uuid, PSK, secret=True)
        else:
            uuid = self._add_wifi(ssid)
            previous = None
        try:
            self._set_psk(uuid, password)
            self._activate(uuid)
        except AppError:
            # Forget a network that never worked. Keep an older password that may have.
            if previous is None:
                self._nmcli("connection", "delete", uuid)
            elif previous:
                self._set_psk(uuid, previous)
            raise

    def _activate(self, uuid: str) -> None:
        self._nmcli("connection", "up", uuid, timeout=90)

    def _add_wifi(self, ssid: str) -> str:
        security = next((row[1] for row in self._visible("auto") if row[0] == ssid), None)
        if security is None:
            raise AppError("Network not found")
        if "WEP" in security:
            raise AppError("WEP security is not supported")
        management = "sae" if "WPA3" in security and "WPA2" not in security else "wpa-psk"
        before = set(self._find(ssid))
        self._nmcli("connection", "add", "type", "wifi", "ifname", self._interface,
                    "con-name", ssid, "ssid", ssid,
                    "802-11-wireless-security.key-mgmt", management)
        return (set(self._find(ssid)) - before).pop()

    def _set_psk(self, uuid: str, password: str) -> None:
        """Use the editor: a command-line argument would show the password to other users."""
        # The editor asks before it saves a connection that could start by itself.
        self._nmcli("connection", "edit", uuid,
                    stdin=f"set {PSK} {password}\nsave persistent\nyes\nquit\n")
        # It reports some failures only as text.
        if self._get(uuid, PSK, secret=True) != password:
            raise AppError("The password was not saved")

    def forget(self, ssid: str) -> None:
        found = self._find(ssid)
        if not found:
            raise AppError("The network is already forgotten")
        for uuid in found:
            self._nmcli("connection", "delete", uuid)

    def ap_name(self) -> str:
        return self._get(self._ap(), "802-11-wireless.ssid")

    def ap_password(self) -> str:
        return self._get(self._ap(), PSK, secret=True)

    def _require_ap_stopped(self) -> None:
        if self.status().mode == "ap":
            raise AppError("Stop the access point first")

    def set_ap_name(self, name: str) -> None:
        check_ap_name(name)
        self._require_ap_stopped()
        self._nmcli("connection", "modify", self._ap(), "802-11-wireless.ssid", name)

    def set_ap_password(self, password: str) -> None:
        check_ap_password(password)
        self._require_ap_stopped()
        self._set_psk(self._ap(), password)

    def start_ap(self) -> None:
        self._nmcli("connection", "up", self._ap(), timeout=60)

    def stop_ap(self) -> None:
        """NetworkManager then rejoins a known Wi-Fi network by itself."""
        if self.status().mode == "ap":
            self._nmcli("connection", "down", self._ap(), timeout=30)
