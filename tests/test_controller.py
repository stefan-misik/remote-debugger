from concurrent.futures import Future
from ipaddress import IPv4Address
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import Event
import time
import unittest
from unittest.mock import Mock

from fakes import MemoryStore, OfflineNetwork, controller, executable
from remote_debugger.config import Config
from remote_debugger.errors import AppError, Busy
from remote_debugger.firmware import Firmware
from remote_debugger.network import NetworkStatus
from remote_debugger.settings import Settings
from remote_debugger.ui.status import GDBState
from test_openocd import READY, free_port


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.log = self.folder / "commands"

    def open(self, settings=READY, *, environment=None, **options):
        self.port = free_port()
        command = executable(self.folder, FAKE_LOG=str(self.log), **(environment or {}))
        self.app = controller(settings, folder=self.folder, executable=command,
                              config=Config(gdb_port=self.port), **options)
        self.states = []
        self.app.subscribe(self.states.append)
        self.app.start()
        self.addCleanup(self.app.close)
        self.until(lambda state: state.task is None)
        return self.app

    def until(self, condition):
        deadline = time.monotonic() + 10
        while not condition(self.app.state):
            self.assertLess(time.monotonic(), deadline, self.app.state)
            time.sleep(0.005)

    def commands(self):
        return [line.split("\x1f") for line in self.log.read_text().splitlines()]

    def test_session_lifecycle(self):
        app = self.open()
        self.assertIs(app.state.gdb, GDBState.STOPPED)
        app.start_server().result(10)
        self.assertIs(app.state.gdb, GDBState.LISTENING)
        self.assertEqual(app.state.target_voltage, 3.24)
        with socket.create_connection(("127.0.0.1", self.port), 5):
            self.until(lambda state: state.in_session)
        self.until(lambda state: state.gdb is GDBState.LISTENING)
        app.start_server().result(10)  # Already running: nothing to do.
        self.assertEqual(len(self.commands()), 1)
        app.stop_server().result(10)
        self.assertIs(app.state.gdb, GDBState.STOPPED)
        self.assertEqual([state.gdb for state in self.states if state.gdb is GDBState.ERROR], [])

    def test_failed_start_and_lost_probe_wait_for_the_user(self):
        app = self.open(Settings())
        with self.assertRaisesRegex(AppError, "Select a probe"):
            app.start_server().result(10)
        self.assertEqual((app.state.gdb, app.state.last_error), (GDBState.ERROR, "Select a probe first"))
        app = self.open(environment={"FAKE_MODE": "unplugged"})
        try:
            app.start_server().result(10)
        except AppError:
            pass  # Lost before the start was reported.
        self.until(lambda state: state.gdb is GDBState.ERROR)
        self.assertEqual(app.state.last_error, "Probe disconnected")
        self.assertEqual(len(self.commands()), 1)

    def test_one_operation_at_a_time(self):
        gate, entered = Event(), Event()
        network = OfflineNetwork()
        network.scan = lambda: (entered.set(), gate.wait(10), [])[2]
        app = self.open(network=network)
        scan = app.scan()
        self.assertTrue(entered.wait(5))
        with self.assertRaisesRegex(Busy, "Scanning"):
            app.start_server()
        app.change(probe="cmsis-dap")  # Settings are not operations.
        gate.set()
        self.assertEqual(scan.result(10), [])
        self.assertIsNone(app.state.task)

    def test_a_finished_operation_lets_its_callback_start_the_next(self):
        app, second = self.open(), Future()
        app.scan().add_done_callback(lambda _: second.set_result(app.scan()))
        self.assertTrue(second.result(10).result(10) is not None)

    def test_a_caller_that_gives_up_does_not_stop_the_worker(self):
        gate, network = Event(), OfflineNetwork()
        network.scan = lambda: (gate.wait(10), [])[1]
        app = self.open(network=network)
        scan = app.scan()
        self.assertFalse(scan.cancel())
        gate.set()
        self.assertEqual(scan.result(10), [])
        app.start_server().result(10)

    def test_unexpected_failure_is_short_and_logged(self):
        network = OfflineNetwork()
        network.scan = Mock(side_effect=ValueError("secret detail"))
        app = self.open(network=network)
        with self.assertLogs("remote_debugger.controller", "ERROR"):
            with self.assertRaisesRegex(AppError, "^Internal error"):
                app.scan().result(10)
        app.start_server().result(10)

    def test_settings_are_checked_and_saved(self):
        store = MemoryStore()
        app = self.open(store=store)
        app.change(probe="st-link", speed_khz=480)
        self.assertEqual(store.saved, Settings("st-link", speed_khz=480))
        for name, value in (("probe", "j-link"), ("speed_khz", 0), ("flash_address", 1 << 32)):
            with self.subTest(name=name), self.assertRaises(AppError):
                app.change(**{name: value})
        store.save = Mock(side_effect=OSError())
        with self.assertRaisesRegex(AppError, "Cannot save"):
            app.change(probe="cmsis-dap")
        self.assertEqual(app.state.settings.probe, "st-link")

    def test_flash_needs_an_address_only_for_bin(self):
        app = self.open()
        with self.assertRaisesRegex(AppError, "address"):
            app.flash(Firmware(Path("/a.bin"), False, 1))
        app.flash(Firmware(Path("/a.bin"), False, 1), 0x0800_4000).result(10)
        self.assertEqual(app.state.settings.flash_address, 0x0800_4000)
        app.flash(Firmware(Path("/a.HEX"), False, 1), 0x1234).result(10)
        self.assertEqual(app.state.settings.flash_address, 0x0800_4000)
        self.assertIn("verify_image /a.bin 0x08004000 bin", self.commands()[0])
        self.assertIn("verify_image /a.HEX 0 ihex", self.commands()[1])
        stages = [state.task.stage for state in self.states if state.task]
        self.assertIn("Verifying", stages)
        self.assertIs(app.state.gdb, GDBState.STOPPED)

    def test_flash_pauses_an_idle_server_and_resumes_it(self):
        for mode in ("", "protected"):
            with self.subTest(mode=mode):
                self.log.unlink(missing_ok=True)
                app = self.open(environment={"FAKE_MODE": mode})
                app.start_server().result(10)
                flashing = app.flash(Firmware(Path("/a.hex"), False, 1))
                if mode:
                    with self.assertRaisesRegex(AppError, "read-protected"):
                        flashing.result(10)
                    self.assertEqual(app.state.last_error, "Target is read-protected")
                else:
                    flashing.result(10)
                self.assertIs(app.state.gdb, GDBState.LISTENING)
                self.assertEqual(["gdb_port disabled" in command for command in self.commands()],
                                 [False, True, False])

    def test_flash_is_refused_during_a_debug_session(self):
        app = self.open()
        app.start_server().result(10)
        with socket.create_connection(("127.0.0.1", self.port), 5):
            self.until(lambda state: state.in_session)
            with self.assertRaisesRegex(AppError, "client is connected"):
                app.flash(Firmware(Path("/a.hex"), False, 1)).result(10)
            self.assertTrue(app.state.in_session)
        self.assertEqual(len(self.commands()), 1)

    def test_access_point_mode_is_restored_but_the_server_is_not(self):
        app = self.open(Settings("st-link", "stm32f4x", network_mode="ap"))
        self.until(lambda state: state.network.mode == "ap")
        self.assertIs(app.state.gdb, GDBState.STOPPED)
        app.stop_ap().result(10)
        self.assertEqual(app.state.settings.network_mode, "wifi")
        self.until(lambda state: state.network == NetworkStatus("wifi", "Workshop"))

    def test_missing_wifi_never_starts_the_access_point(self):
        network = OfflineNetwork()
        network.start_ap = Mock()
        app = self.open(network=network)
        self.assertEqual(app.state.network, NetworkStatus())
        network.start_ap.assert_not_called()

    def test_failed_mode_change_keeps_the_saved_mode(self):
        network = OfflineNetwork()
        network.start_ap = Mock(side_effect=AppError("No Wi-Fi adapter"))
        app = self.open(network=network)
        with self.assertRaises(AppError):
            app.start_ap().result(10)
        self.assertEqual(app.state.settings.network_mode, "wifi")

    def test_address_changes_reach_the_state(self):
        address = IPv4Address("192.0.2.10")
        self.open(read_address=lambda: address)
        self.until(lambda state: state.address == address)

    def test_web_interface_follows_its_setting(self):
        web = Mock()
        app = self.open(Settings(web_enabled=True), web=web)
        self.until(lambda state: state.web_running)
        web.start.assert_called_once_with(app)
        app.disable_web().result(10)
        web.stop.assert_called_once_with()
        self.assertFalse(app.state.settings.web_enabled)
        web.start.side_effect = AppError("Port in use")
        with self.assertLogs(level="ERROR"), self.assertRaisesRegex(AppError, "Port in use"):
            app.enable_web().result(10)
        self.assertEqual((app.state.web_running, app.state.web_error), (False, "Port in use"))

    def test_power_off_stops_the_server_first(self):
        system = Mock()
        system.hostname.return_value = "pi"
        app = self.open(system=system)
        app.start_server().result(10)
        system.shut_down.side_effect = lambda: self.assertIs(app.state.gdb, GDBState.STOPPED)
        app.shut_down_device().result(10)
        system.shut_down.assert_called_once_with()

    def test_diagnostics_and_closing(self):
        app = self.open()
        app.start_server().result(10)
        rows = dict(app.diagnostics().result(10))
        self.assertEqual((rows["OpenOCD"], rows["Target voltage"], rows["Last error"]),
                         ("0.12.0", "3.2 V", "none"))
        app.close()
        with self.assertRaises(AppError):
            app.scan()
        with self.assertRaises(OSError):
            socket.create_connection(("127.0.0.1", self.port), 1)


if __name__ == "__main__":
    unittest.main()
