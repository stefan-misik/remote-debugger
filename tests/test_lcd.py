from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import Event
import time
import unittest
from unittest.mock import Mock

from fakes import OfflineNetwork, controller, executable
from remote_debugger.config import Config
from remote_debugger.hardware import HAT_SIZES
from remote_debugger.hardware.display import LumaDisplay
from remote_debugger.hardware.interfaces import Button as Key, Input
from remote_debugger.lcd import ChoiceMenu, Lcd
from remote_debugger.settings import Settings
from remote_debugger.simulated import SimulatedNetwork
from remote_debugger.ui.dialogs import ConfirmScreen, OperationScreen, TextScreen
from remote_debugger.ui.editors import HexEditor, IntegerEditor, PasswordEditor, TextEditor
from remote_debugger.ui.loop import UILoop
from remote_debugger.ui.stack import UIManager
from test_openocd import READY, free_port


class Keys(Input):
    def __init__(self):
        self.pending = []
        self._woken = Event()

    def wake(self):
        self._woken.set()

    def poll(self, *, wait, timeout=None):
        if wait and not self.pending:
            self._woken.wait(0.01)
        self._woken.clear()
        ready, self.pending = self.pending, []
        return ready


class LcdTests(unittest.TestCase):
    def open(self, settings=READY, *, size=(128, 128), **options):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.port = free_port()
        options.setdefault("network", SimulatedNetwork(delay=0))
        self.app = controller(settings, folder=folder, config=Config(gdb_port=self.port),
                              executable=executable(folder, **options.pop("environment", {})), **options)
        self.folder = folder
        self.device = Mock(size=size, mode="RGB")
        self.lcd = Lcd(self.app)
        self.ui = UIManager(LumaDisplay(self.device), self.lcd.home(), self.lcd.handle)
        self.keys = Keys()
        self.loop = UILoop(self.ui, self.keys)
        self.lcd.attach(self.ui, self.loop)
        self.app.start()
        self.addCleanup(self.app.close)
        self.until(lambda: self.app.state.task is None)

    def until(self, condition):
        deadline = time.monotonic() + 10
        while not condition():
            self.assertLess(time.monotonic(), deadline, self.ui.top.title.label)
            self.loop.step()

    def press(self, *keys):
        for key in keys:
            self.keys.pending.append(key)
            self.until(lambda: not self.keys.pending and not self.loop._buttons and not self.loop._updates)

    def go(self, *ids):
        """Return home, then activate rows by their IDs."""
        while len(self.ui._stack) > 1:
            self.press(Key.KEY3 if not hasattr(self.ui.top, "items") else Key.LEFT)
        for id in ids:
            self.pick(id)

    def pick(self, id):
        menu = self.ui.top
        target = [item.id for item in menu.items if item.visible].index(id)
        while menu.selected != target:
            self.press(Key.DOWN if menu.selected < target else Key.UP)
        self.press(Key.CENTER)

    def finish(self):
        """Wait for the outcome of the operation on the screen."""
        screen = self.ui.top
        if isinstance(screen, OperationScreen):
            self.until(lambda: screen._finished)
        self.press()
        return self.ui.top

    def row(self, id):
        return self.ui.top[id].label

    def test_configure_and_run_the_server(self):
        self.open(Settings())
        self.go("debugger", "server")
        self.assertEqual(self.finish().body, "Select a probe first")
        self.go("debugger", "probe")
        self.assertIsInstance(self.ui.top, ChoiceMenu)
        self.assertEqual([item.label for item in self.ui.top.items], ["ST-Link", "CMSIS-DAP"])
        self.pick("cmsis-dap")
        self.assertEqual(self.row("probe"), "Probe: CMSIS-DAP")
        self.pick("target")
        self.pick("stm32f4x")
        self.assertEqual(self.row("target"), "Target: STM32F4")
        self.pick("target")
        self.assertEqual(self.ui.top.items[self.ui.top.selected].id, "stm32f4x")
        self.press(Key.LEFT)
        self.pick("reset")
        self.assertEqual(self.row("reset"), "Under reset: on")
        self.pick("speed")
        self.pick("custom")
        self.assertIsInstance(self.ui.top, IntegerEditor)
        self.press(Key.CENTER)
        self.assertEqual(self.row("speed"), "Speed: 1000 kHz")
        self.pick("server")
        self.assertIn(f"Port: {self.port}", self.finish().body)
        self.press(Key.CENTER)
        self.assertEqual(self.row("server"), "Stop GDB server")
        with socket.create_connection(("127.0.0.1", self.port), 5):
            self.until(lambda: self.app.state.in_session)
            self.pick("server")
            self.assertIsInstance(self.ui.top, ConfirmScreen)
            self.press(Key.KEY3)
            self.assertTrue(self.app.state.in_session)
            self.pick("server")
            self.press(Key.CENTER)
            self.finish()
        self.assertEqual(self.ui.top.title.label, "Debugger")
        self.assertEqual(self.row("server"), "Start GDB server")
        self.assertEqual(self.app.state.settings,
                         Settings("cmsis-dap", "stm32f4x", 1000, connect_under_reset=True))

    def test_lost_probe_shows_on_a_covered_status_screen(self):
        self.open(environment={"FAKE_MODE": "unplugged"})
        self.go("status")
        try:
            self.app.start_server().result(10)
        except Exception:
            pass
        self.until(lambda: self.row("error") == "Error: Probe disconnected")
        self.assertEqual(self.row("gdb"), "GDB: error")

    def test_join_wifi_and_forget_it(self):
        self.open()
        self.go("network", "wifi", "scan")
        self.finish()
        self.assertEqual(self.ui.top.title.label, "Networks")
        self.pick("Company")
        self.assertEqual(self.ui.top.title.label, "Not possible")
        self.press(Key.CENTER)
        self.pick("Laboratory 2.4 GHz north wing")
        self.assertIsInstance(self.ui.top, PasswordEditor)
        self.press(Key.UP, *[Key.KEY1, Key.UP] * 3, Key.CENTER)
        self.assertIn("8 to 63", self.finish().body)
        self.press(Key.CENTER)
        self.pick("Laboratory 2.4 GHz north wing")
        self.press(*[Key.UP, Key.UP, Key.KEY1] * 8, Key.CENTER)
        self.assertEqual(self.finish().body, "Connected to Laboratory 2.4 GHz north wing")
        self.go("network", "wifi", "known")
        self.finish()
        self.pick("Workshop")
        self.pick("forget")
        self.press(Key.CENTER)
        self.assertEqual(self.finish().body, "Done")
        self.assertNotIn("Workshop", self.app.known_networks().result(10))

    def test_switching_networks_asks_only_during_a_debug_session(self):
        self.open()
        self.app.start_server().result(10)
        with socket.create_connection(("127.0.0.1", self.port), 5):
            self.until(lambda: self.app.state.in_session)
            self.go("network", "ap", "power")
            self.assertIsInstance(self.ui.top, ConfirmScreen)
            self.press(Key.LEFT)
            self.assertEqual(self.app.state.settings.network_mode, "wifi")
        self.until(lambda: not self.app.state.in_session)
        self.pick("power")
        self.assertIn("Started", self.finish().body)
        self.press(Key.CENTER)
        self.until(lambda: self.row("power") == "Stop")

    def test_access_point_name_and_password(self):
        self.open()
        self.go("network", "ap", "show")
        password = self.finish().body
        self.assertEqual(password, self.app.ap_password().result(10))
        self.press(Key.CENTER)
        self.pick("name")
        self.finish()
        self.assertIsInstance(self.ui.top, TextEditor)
        self.press(Key.KEY2, Key.CENTER)
        self.assertEqual(self.finish().body, "Done")
        self.assertEqual(self.app.ap_name().result(10), "emote-debugger")

    def test_flash_from_sd(self):
        self.open()
        self.go("flash", "file")
        self.assertIn("No .bin or .hex", self.ui.top.body)
        (self.folder / "boot").mkdir()
        for name in ("app.bin", "app.hex"):
            (self.folder / "boot" / name).write_bytes(b"1")
        self.go("flash", "confirm")
        self.assertEqual(self.ui.top.body, "Select a file first")
        self.go("flash", "file")
        self.pick(str(self.folder / "boot" / "app.bin"))
        self.assertEqual(self.row("file"), "File: app.bin")
        self.pick("address")
        self.assertIsInstance(self.ui.top, HexEditor)
        self.press(*[Key.RIGHT] * 4, Key.UP, Key.CENTER)
        self.assertEqual(self.row("address"), "Addr: 0x08001000")
        self.pick("confirm")
        self.assertIn("Address: 0x08001000", self.ui.top.body)
        self.press(Key.CENTER)
        self.assertIn("Flashed and verified", self.finish().body)
        self.press(Key.CENTER)
        self.pick("file")
        self.pick(str(self.folder / "boot" / "app.hex"))
        self.assertFalse(self.ui.top["address"].visible)
        self.pick("confirm")
        self.assertNotIn("Address", self.ui.top.body)

    def test_leaving_an_operation_does_not_cancel_it(self):
        gate = Event()
        network = OfflineNetwork()
        network.scan = lambda: (gate.wait(10), [])[1]
        self.open(network=network)
        self.go("network", "wifi", "scan")
        self.assertIn("Scanning", self.ui.top.body)
        self.press(Key.LEFT)
        self.go("device", "diagnostics")
        self.assertEqual(self.finish().body, "Busy: Scanning")
        gate.set()
        self.until(lambda: self.app.state.task is None)
        self.assertEqual(self.ui.top.title.label, "Diagnostics")

    def test_power_actions_need_confirmation(self):
        system = Mock()
        system.hostname.return_value = "pi"
        self.open(system=system)
        self.go("device", "shutdown")
        self.press(Key.LEFT)
        self.pick("shutdown")
        system.shut_down.assert_not_called()
        self.press(Key.CENTER)
        self.finish()
        system.shut_down.assert_called_once_with()
        system.restart.assert_not_called()

    def test_long_text_scrolls_within_both_displays(self):
        for size in HAT_SIZES.values():
            with self.subTest(size=size):
                self.open(size=size)
                self.go("debugger", "details")
                screen = self.ui.top
                self.assertIsInstance(screen, TextScreen)
                self.assertTrue(all(screen.m.width(line) <= size[0] - 4 * screen.m.pad
                                    for line in screen._lines))
                for _ in screen._lines:
                    self.press(Key.DOWN)
                self.assertEqual(screen._first, max(0, len(screen._lines) - screen._visible))
                self.assertLessEqual(screen._top + screen._visible * screen.m.line, size[1])


if __name__ == "__main__":
    unittest.main()
