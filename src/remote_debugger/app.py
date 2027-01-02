"""Run the remote debugger on a Pi LCD HAT, or in a desktop emulator."""

import argparse
import logging
import os
from functools import partial
from pathlib import Path

from luma.core.error import Error as LumaError

from .config import Config, ConfigError, load_config
from .controller import Controller
from .firmware import FirmwareLibrary
from .hardware import HATS, open_devices
from .hardware.interfaces import Display, Input
from .lcd import Lcd
from .local_address import read_ipv4
from .network import NetworkManager
from .settings import SettingsStore
from .simulated import SimulatedNetwork, SimulatedSystem
from .system import LinuxSystem
from .ui.loop import UILoop
from .ui.stack import UIManager
from .web import WebInterface


def default_state_dir(backend: str) -> Path:
    if backend == "pi":
        return Path(os.environ.get("STATE_DIRECTORY") or "/var/lib/remote-debugger")
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    return Path(base) / "remote-debugger"


def create_controller(backend: str, config: Config, state_dir: Path) -> Controller:
    """OpenOCD is real on both backends. The emulator only simulates the host itself."""
    if backend == "pi":
        network, system = NetworkManager(), LinuxSystem()
        read_address = partial(read_ipv4, preferred_interface="wlan0")
    else:
        network, system = SimulatedNetwork(), SimulatedSystem()
        read_address = read_ipv4
    firmware = FirmwareLibrary(config.boot_firmware, config.uploaded_firmware or state_dir / "firmware")
    return Controller(config, SettingsStore(state_dir / "settings.json"), network, system, firmware,
                      read_address=read_address, web=WebInterface(config.web_port))


def run(display: Display, buttons: Input, controller: Controller, *,
        ui_scale: int | None = None) -> None:
    lcd = Lcd(controller)
    ui = UIManager(display, lcd.home(), lcd.handle, ui_scale=ui_scale)
    loop = UILoop(ui, buttons)
    lcd.attach(ui, loop)
    controller.start()
    try:
        loop.run()
    finally:
        controller.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("emulator", "pi"), default="emulator")
    parser.add_argument("--config", type=Path, metavar="FILE",
                        help="configuration file (default: /etc/remote-debugger/config.yaml)")
    parser.add_argument("--hat", choices=HATS, help="Waveshare HAT size in inches")
    parser.add_argument("--ui-scale", type=int, choices=(1, 2),
                        help="override the automatic UI scale (1: compact, 2: large)")
    parser.add_argument("--state-dir", type=Path, metavar="DIR",
                        help="folder for saved settings and uploaded firmware")
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
    except ConfigError as error:
        parser.error(str(error))
    hat = args.hat or config.hat
    if args.backend == "pi" and hat is None:
        parser.error("set the HAT size with --hat or in the configuration file")

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    state_dir = args.state_dir or default_state_dir(args.backend)
    try:
        with open_devices(args.backend, hat or "1.44") as devices:
            run(devices.display, devices.input, create_controller(args.backend, config, state_dir),
                ui_scale=args.ui_scale or config.ui_scale)
    except KeyboardInterrupt:
        pass
    except LumaError as error:
        parser.exit(1, f"{parser.prog}: cannot open the display: {error}. Is SPI enabled?\n")
    except ImportError as error:
        parser.exit(1, f"{parser.prog}: {error}. Install the '{args.backend}' extra.\n")


if __name__ == "__main__":
    main()
