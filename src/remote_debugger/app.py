"""Show the remote debugger menu in the emulator or on a Pi LCD HAT."""

import argparse
from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import partial
from ipaddress import IPv4Address
from threading import Event, Thread

from .hardware import HATS, open_devices
from .hardware.interfaces import Display, Input
from .local_address import read_ipv4
from .ui.controls import Button
from .ui.events import Notification
from .ui.icons import Icon
from .ui.loop import UILoop
from .ui.menu import MenuScreen
from .ui.stack import UIManager
from .ui.status import STATUS_CHANGED, StatusSnapshot, StatusStrip


@dataclass(frozen=True)
class Entry:
    id: str
    label: str
    icon: Icon
    entries: tuple["Entry", ...] = ()

    def button(self) -> Button:
        return Button(self.id, self.label, icon=self.icon,
                      open_screen=self.screen if self.entries else None)

    def screen(self) -> MenuScreen:
        return MenuScreen(self.label, (entry.button() for entry in self.entries))


_HOME = Entry("home", "Remote Debugger", Icon.STATUS, (
    Entry("status", "Status", Icon.STATUS, (
        Entry("mode", "Network mode: --", Icon.WIFI),
        Entry("ip", "IP address: --", Icon.WEB),
        Entry("probe", "Probe: --", Icon.CHIP),
        Entry("target", "Target: --", Icon.TARGET),
        Entry("gdb", "GDB state: --", Icon.STATUS),
    )),
    Entry("debugger", "Debugger", Icon.CHIP, (
        Entry("probe", "Select probe", Icon.CHIP, (
            Entry("st-link", "ST-Link", Icon.CHIP),
            Entry("cmsis-dap", "CMSIS-DAP", Icon.CHIP),
            Entry("detected", "Detected probe", Icon.SEARCH),
        )),
        Entry("target", "Select MCU/target", Icon.TARGET),
        Entry("start", "Start GDB server", Icon.PLAY),
        Entry("stop", "Stop GDB server", Icon.STOP),
        Entry("details", "Connection details", Icon.INFO),
    )),
    Entry("network", "Network", Icon.WIFI, (
        Entry("wifi", "Wi-Fi", Icon.WIFI, (
            Entry("scan", "Scan networks", Icon.SEARCH),
            Entry("connect", "Connect", Icon.LINK),
            Entry("password", "Enter password", Icon.LOCK),
            Entry("forget", "Forget network", Icon.TRASH),
        )),
        Entry("ap", "Access point", Icon.LINK, (
            Entry("name", "Set name", Icon.EDIT),
            Entry("password", "Set password", Icon.LOCK),
            Entry("start", "Start", Icon.PLAY),
            Entry("stop", "Stop", Icon.STOP),
        )),
        Entry("status", "Connection status", Icon.STATUS),
    )),
    Entry("flash", "Flash from SD", Icon.FLASH, (
        Entry("file", "File (BIN/HEX)", Icon.FILE),
        Entry("target", "Select target", Icon.TARGET),
        Entry("address", "Address (BIN only)", Icon.EDIT),
        Entry("confirm", "Confirm and flash", Icon.FLASH),
        Entry("progress", "Progress/errors", Icon.STATUS),
    )),
    Entry("web", "Web interface", Icon.WEB, (
        Entry("enable", "Enable", Icon.PLAY),
        Entry("disable", "Disable", Icon.STOP),
        Entry("address", "Access address", Icon.WEB),
        Entry("status", "Status", Icon.STATUS),
    )),
    Entry("device", "Device", Icon.POWER, (
        Entry("diagnostics", "Diagnostics", Icon.SEARCH),
        Entry("restart", "Restart", Icon.RESTART),
        Entry("shutdown", "Shut down", Icon.POWER),
    )),
))


def root_screen(snapshot: StatusSnapshot = StatusSnapshot()) -> MenuScreen:
    return MenuScreen(_HOME.label, (entry.button() for entry in _HOME.entries),
                      header=StatusStrip(snapshot))


def _watch_address(read_address: Callable[[], IPv4Address | None], loop: UILoop,
                   stop: Event, snapshot: StatusSnapshot) -> None:
    while not stop.is_set():
        address = read_address()
        if address != snapshot.address and not stop.is_set():
            snapshot = replace(snapshot, address=address)
            loop.post(Notification(STATUS_CHANGED, snapshot))
        stop.wait(3)


def run(display: Display, buttons: Input, *,
        read_address: Callable[[], IPv4Address | None] | None = None,
        ui_scale: int | None = None) -> None:
    snapshot = StatusSnapshot()
    loop = UILoop(UIManager(display, root_screen(snapshot), ui_scale=ui_scale), buttons)
    if read_address is None:
        loop.run()
        return

    stop = Event()
    worker = Thread(target=_watch_address, args=(read_address, loop, stop, snapshot),
                    name="local-address")
    worker.start()
    try:
        loop.run()
    finally:
        stop.set()
        worker.join()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("emulator", "pi"), default="emulator")
    parser.add_argument("--hat", choices=HATS, help="Waveshare HAT size in inches")
    parser.add_argument("--ui-scale", type=int, choices=(1, 2),
                        help="override the automatic UI scale (1: compact, 2: large)")
    args = parser.parse_args(argv)
    if args.backend == "pi" and args.hat is None:
        parser.error("--backend pi requires --hat")

    try:
        with open_devices(args.backend, args.hat or "1.44") as devices:
            read_address = read_ipv4
            if args.backend == "pi":
                read_address = partial(read_ipv4, preferred_interface="wlan0")
            run(devices.display, devices.input, read_address=read_address, ui_scale=args.ui_scale)
    except KeyboardInterrupt:
        pass
    except ImportError as error:
        parser.exit(1, f"{parser.prog}: {error}. Install the '{args.backend}' extra.\n")


if __name__ == "__main__":
    main()