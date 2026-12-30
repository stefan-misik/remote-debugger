"""Read the Linux host's IPv4 address without sending network traffic."""

import json
import subprocess
from ipaddress import IPv4Address


def _ip(*args: str) -> list[dict]:
    result = subprocess.run(("ip", "-j", "-4", *args), check=True,
                            capture_output=True, text=True, timeout=1)
    return json.loads(result.stdout)


def read_ipv4(*, preferred_interface: str | None = None) -> IPv4Address | None:
    """Prefer the Pi's Wi-Fi/AP interface, otherwise use a default-route interface."""
    try:
        addresses = {}
        for link in _ip("address", "show", "up", "scope", "global"):
            for entry in link.get("addr_info", []):
                address = IPv4Address(entry["local"])
                if not (address.is_loopback or address.is_link_local or address.is_unspecified):
                    addresses.setdefault(link["ifname"], []).append(address)

        if preferred_interface in addresses:
            return addresses[preferred_interface][0]
        if addresses:
            routes = _ip("route", "show", "default")
            for route in sorted(routes, key=lambda route: route.get("metric", 0)):
                candidates = addresses.get(route.get("dev"), ())
                if candidates:
                    return next((ip for ip in candidates if str(ip) == route.get("prefsrc")),
                                candidates[0])
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        # iproute2 is optional for the emulator; failures leave the strip offline.
        pass
    return None