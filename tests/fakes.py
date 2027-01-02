"""A controller wired to simulated parts and a stand-in OpenOCD."""

import os
import sys
import tempfile
from pathlib import Path

from remote_debugger.app import run
from remote_debugger.config import Config
from remote_debugger.controller import Controller
from remote_debugger.firmware import FirmwareLibrary
from remote_debugger.lcd import Lcd
from remote_debugger.settings import Settings, SettingsStore
from remote_debugger.simulated import SimulatedNetwork, SimulatedSystem

FAKE_OPENOCD = Path(__file__).with_name("fake_openocd.py")


class MemoryStore(SettingsStore):
    def __init__(self, settings=Settings()):
        self.saved = settings

    def load(self):
        return self.saved

    def save(self, settings):
        self.saved = settings


def executable(folder: Path, **environment: str) -> str:
    """A command that runs the stand-in OpenOCD with its own environment."""
    script = folder / "openocd"
    exports = "".join(f"export {name}='{value}'\n" for name, value in environment.items())
    script.write_text(f"#!/bin/sh\n{exports}exec '{sys.executable}' '{FAKE_OPENOCD}' \"$@\"\n")
    script.chmod(0o755)
    return str(script)


def controller(settings=Settings(), *, folder=None, config=Config(), **options) -> Controller:
    # Without a folder nothing is written, and both firmware folders are empty.
    folder = Path(folder or os.path.join(tempfile.gettempdir(), "remote-debugger-missing"))
    options.setdefault("network", SimulatedNetwork(delay=0))
    options.setdefault("system", SimulatedSystem())
    options.setdefault("firmware", FirmwareLibrary(folder / "boot", folder / "uploads"))
    options.setdefault("store", MemoryStore(settings))
    return Controller(config, **options)


class OfflineNetwork(SimulatedNetwork):
    """The state stays as it was at startup, so frames are predictable."""

    def __init__(self):
        super().__init__(delay=0)
        self._ssid = None
        self._known = set()


def run_offline(display, buttons, *, ui_scale=None, **options) -> None:
    run(display, buttons, controller(network=OfflineNetwork(), **options), ui_scale=ui_scale)


def home(state_snapshot=None):
    """The home screen alone. Its actions need an application."""
    root = Lcd(controller()).home()
    if state_snapshot is not None:
        root.header.snapshot = state_snapshot
    return root
