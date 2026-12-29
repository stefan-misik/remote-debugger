"""Show the remote debugger menu in the emulator or on a Pi LCD HAT."""

import argparse

from .hardware import HATS, open_devices
from .hardware.interfaces import Display, Input
from .ui.icons import Icon
from .ui.menu import MenuItem, MenuScreen
from .ui.stack import ScreenStack


def _item(label: str, icon: Icon) -> MenuItem:
    return MenuItem(label, label, icon=icon)


def _section(label: str, icon: Icon, *items: MenuItem) -> MenuItem:
    return MenuItem(label, label, open_screen=lambda: MenuScreen(label, items), icon=icon)


_ROOT_ITEMS = (
    _section(
        "Status", Icon.STATUS,
        _item("Network mode: --", Icon.WIFI),
        _item("IP address: --", Icon.WEB),
        _item("Probe: --", Icon.CHIP),
        _item("Target: --", Icon.TARGET),
        _item("GDB state: --", Icon.STATUS),
    ),
    _section(
        "Debugger", Icon.CHIP,
        _section(
            "Select probe", Icon.CHIP,
            _item("ST-Link", Icon.CHIP),
            _item("CMSIS-DAP", Icon.CHIP),
            _item("Detected probe", Icon.SEARCH),
        ),
        _item("Select MCU/target", Icon.TARGET),
        _item("Start GDB server", Icon.PLAY),
        _item("Stop GDB server", Icon.STOP),
        _item("Connection details", Icon.INFO),
    ),
    _section(
        "Network", Icon.WIFI,
        _section(
            "Wi-Fi", Icon.WIFI,
            _item("Scan networks", Icon.SEARCH),
            _item("Connect", Icon.LINK),
            _item("Enter password", Icon.LOCK),
            _item("Forget network", Icon.TRASH),
        ),
        _section(
            "Access point", Icon.LINK,
            _item("Set name", Icon.EDIT),
            _item("Set password", Icon.LOCK),
            _item("Start", Icon.PLAY),
            _item("Stop", Icon.STOP),
        ),
        _item("Connection status", Icon.STATUS),
    ),
    _section(
        "Flash from SD", Icon.FLASH,
        _item("File (BIN/HEX)", Icon.FILE),
        _item("Select target", Icon.TARGET),
        _item("Address (BIN only)", Icon.EDIT),
        _item("Confirm and flash", Icon.FLASH),
        _item("Progress/errors", Icon.STATUS),
    ),
    _section(
        "Web interface", Icon.WEB,
        _item("Enable", Icon.PLAY),
        _item("Disable", Icon.STOP),
        _item("Access address", Icon.WEB),
        _item("Status", Icon.STATUS),
    ),
    _section(
        "Device", Icon.POWER,
        _item("Diagnostics", Icon.SEARCH),
        _item("Restart", Icon.RESTART),
        _item("Shut down", Icon.POWER),
    ),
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