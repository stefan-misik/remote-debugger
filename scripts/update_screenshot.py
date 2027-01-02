"""Regenerate the README's 1.44-inch emulator screenshot."""

import os
from ipaddress import IPv4Address
from pathlib import Path

from remote_debugger.app import create_controller
from remote_debugger.config import Config
from remote_debugger.hardware import open_devices
from remote_debugger.lcd import Lcd
from remote_debugger.ui.stack import UIManager
from remote_debugger.ui.status import GDBState, StatusSnapshot


def main() -> None:
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
    import pygame

    root = Path(__file__).resolve().parents[1]
    output = root / "docs" / "images" / "lcd-1.44-menu.png"
    # Use a documentation address rather than capturing the host's network details.
    home = Lcd(create_controller("emulator", Config(), root)).home()
    home.header.snapshot = StatusSnapshot(GDBState.STOPPED, IPv4Address("192.0.2.10"))
    with open_devices("emulator", "1.44") as devices:
        UIManager(devices.display, home)
        pygame.image.save(pygame.display.get_surface(), str(output))

    print(f"Updated {output.relative_to(root)}")


if __name__ == "__main__":
    main()