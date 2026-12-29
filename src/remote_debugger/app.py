"""Show the remote debugger menu in the emulator or on a Pi LCD HAT."""

import argparse

from .hardware import HATS, open_devices
from .hardware.interfaces import Display, Input
from .ui.menu import MenuItem, MenuScreen
from .ui.stack import ScreenStack


def _entries(*items: str | MenuItem) -> tuple[MenuItem, ...]:
    return tuple(MenuItem(item, item) if isinstance(item, str) else item for item in items)


def _section(label: str, *items: str | MenuItem) -> MenuItem:
    entries = _entries(*items)
    return MenuItem(label, label, open_screen=lambda: MenuScreen(label, entries))


_ROOT_ITEMS = _entries(
    _section("Status", "Network mode: --", "IP address: --", "Probe: --", "Target: --", "GDB state: --"),
    _section(
        "Debugger",
        _section("Select probe", "ST-Link", "CMSIS-DAP", "Detected probe"),
        "Select MCU/target", "Start GDB server", "Stop GDB server", "Connection details",
    ),
    _section(
        "Network",
        _section("Wi-Fi", "Scan networks", "Connect", "Enter password", "Forget network"),
        _section("Access point", "Set name", "Set password", "Start", "Stop"),
        "Connection status",
    ),
    _section(
        "Flash from SD", "File (BIN/HEX)", "Select target", "Address (BIN only)",
        "Confirm and flash", "Progress/errors",
    ),
    _section("Web interface", "Enable", "Disable", "Access address", "Status"),
    _section("Device", "Diagnostics", "Restart", "Shut down"),
)


def root_screen() -> MenuScreen:
    return MenuScreen("Remote Debugger", _ROOT_ITEMS)


def run(display: Display, buttons: Input) -> None:
    screens = ScreenStack(display, root_screen())
    for button in buttons.presses():
        screens.press(button)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("emulator", "pi"), default="emulator")
    parser.add_argument("--hat", choices=HATS, help="Waveshare HAT size in inches")
    args = parser.parse_args(argv)
    if args.backend == "pi" and args.hat is None:
        parser.error("--backend pi requires --hat")

    try:
        with open_devices(args.backend, args.hat or "1.44") as devices:
            run(devices.display, devices.input)
    except KeyboardInterrupt:
        pass
    except ImportError as error:
        parser.exit(1, f"{parser.prog}: {error}. Install the '{args.backend}' extra.\n")


if __name__ == "__main__":
    main()