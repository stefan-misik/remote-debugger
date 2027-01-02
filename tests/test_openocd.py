import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
import time
import unittest
from unittest.mock import patch

from fakes import executable
from remote_debugger import openocd
from remote_debugger.errors import AppError
from remote_debugger.openocd import GdbServer, explain, flash, flash_args, quote, server_args
from remote_debugger.probes import PROBE_TYPES, TARGET_PROFILES
from remote_debugger.settings import Settings

READY = Settings("st-link", "stm32f4x")


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class CommandTests(unittest.TestCase):
    def test_server_is_loopback_only_without_other_ports(self):
        args = server_args(READY, 3333)
        for command in ("bindto 127.0.0.1", "telnet_port disabled", "tcl_port disabled", "gdb_port 3333"):
            self.assertIn(command, args)
            self.assertLess(args.index(command), args.index("init"))

    def test_missing_selection_is_reported(self):
        with self.assertRaisesRegex(AppError, "probe"):
            server_args(Settings(profile="stm32f4x"), 3333)
        with self.assertRaisesRegex(AppError, "target"):
            server_args(Settings(probe="st-link"), 3333)

    def test_flash_verifies_and_never_unlocks(self):
        args = flash_args(READY, Path("/a b/{x}.bin"), 0x0800_4000)
        image = r"/a\ b/\{x\}.bin 0x08004000 bin"
        self.assertLess(args.index(f"flash write_image erase {image}"), args.index(f"verify_image {image}"))
        self.assertLess(args.index(f"verify_image {image}"), args.index("reset run"))
        self.assertIn("gdb_port disabled", args)
        self.assertNotIn("unlock", " ".join(args))
        self.assertIn("verify_image /a.hex 0 ihex", flash_args(READY, Path("/a.hex"), None))

    def test_line_breaks_cannot_inject_commands(self):
        with self.assertRaises(AppError):
            quote("a\nshutdown")

    def test_explanations_prefer_the_cause(self):
        for lines, message in (
            (["Error: open failed"], "Probe not found"),
            (["Error: unable to find a matching CMSIS-DAP device"], "Probe not found"),
            (["Info : Target voltage: 0.02", "Error: init mode failed (unable to connect to the target)"],
             "No target voltage"),
            (["Info : Target voltage: 3.2", "Error: init mode failed (unable to connect to the target)"],
             "Target not responding"),
            (["setpriv: failed to execute openocd: No such file"], "OpenOCD is not installed"),
            (["Error: first", "Error: last"], "last"), ([], "OpenOCD stopped unexpectedly"),
        ):
            with self.subTest(lines=lines):
                self.assertEqual(explain(lines), message)


@unittest.skipUnless(shutil.which("openocd"), "needs OpenOCD")
class RealOpenOCDTests(unittest.TestCase):
    """Stop each command line before `init`, which needs a probe."""

    def run_all(self, commands):
        running = [(name, subprocess.Popen(("openocd", *args), stdin=subprocess.DEVNULL,
                                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True))
                   for name, args in commands]
        for name, process in running:
            output, _ = process.communicate(timeout=30)
            yield name, process.returncode, output

    def test_every_probe_and_profile_is_accepted(self):
        def commands(probe):
            for profile in TARGET_PROFILES:
                args = server_args(Settings(probe, profile, 480, True), 3333)
                args = args[:args.index("init") - 1]
                # Show the speeds that a reset would select.
                yield (probe, profile), [*args, "-c", "foreach t [target names] { foreach e "
                                         "{reset-start reset-init} { if {![catch {$t cget -event $e} b]} "
                                         "{ echo $b } } }", "-c", "shutdown"]

        for probe in PROBE_TYPES:
            for name, code, output in self.run_all(commands(probe)):
                with self.subTest(name=name):
                    self.assertEqual(code, 0, output)
                    speeds = {line.split()[2] for line in output.splitlines()
                              if line.strip().startswith("adapter speed ") and len(line.split()) > 2}
                    self.assertLessEqual(speeds - {"480"}, set(), output)

    def test_quoting_survives_tcl(self):
        name = r'/a b/$x[y]{z};"q"\#.bin'
        (_, code, output), = self.run_all([("quote", ["-c", f"echo {quote(name)}", "-c", "shutdown"])])
        self.assertEqual(code, 0)
        self.assertIn(name, output.splitlines())

    def test_missing_probe(self):
        for probe in PROBE_TYPES:
            with self.subTest(probe=probe):
                server = GdbServer("openocd", Settings(probe, "stm32f4x"), free_port())
                with self.assertLogs("openocd"), self.assertRaisesRegex(AppError, "Probe not found"):
                    server.start()


class ProcessTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(self.assertLogs("openocd", "INFO"))
        openocd.log.info("start")

    def server(self, *, timeout=10, **environment):
        self.port = free_port()
        self.clients, self.lost = [], []
        self.changed = Event()
        server = GdbServer(executable(self.folder, **environment), READY, self.port,
                           on_client=lambda value: (self.clients.append(value), self.changed.set()),
                           on_lost=lambda message: (self.lost.append(message), self.changed.set()))
        server.start(timeout)
        self.addCleanup(server.stop)
        return server

    def wait(self):
        self.assertTrue(self.changed.wait(5))
        self.changed.clear()

    def test_clients_are_reported_and_server_survives_them(self):
        server = self.server()
        for _ in range(2):
            with socket.create_connection(("127.0.0.1", self.port), 5):
                self.wait()
            self.wait()
        self.assertEqual(self.clients, [True, False, True, False])
        server.stop()
        self.assertEqual(self.lost, [])
        with self.assertRaises(OSError):
            socket.create_connection(("127.0.0.1", self.port), 1)

    def test_start_failures(self):
        for mode, message in (("no-probe", "Probe not found"), ("no-voltage", "No target voltage")):
            with self.subTest(mode=mode), self.assertRaisesRegex(AppError, message):
                self.server(FAKE_MODE=mode)
            self.assertEqual(self.lost, [])
        with self.assertRaisesRegex(AppError, "did not start"):
            self.server(timeout=0.5, FAKE_MODE="hang")
        with self.assertRaisesRegex(AppError, "not installed|Cannot run"):
            GdbServer("/missing/openocd", READY, 3333).start()

    def test_port_in_use(self):
        with socket.socket() as other:
            other.bind(("127.0.0.1", 0))
            other.listen()
            server = GdbServer(executable(self.folder), READY, other.getsockname()[1])
            with self.assertRaisesRegex(AppError, "port already in use"):
                server.start()

    def test_losing_openocd_or_the_probe_is_reported_once(self):
        for mode, message in (("crash", "something unexpected"), ("unplugged", "Probe disconnected")):
            with self.subTest(mode=mode):
                self.server(FAKE_MODE=mode)
                self.wait()
                self.assertEqual(self.lost, [message])

    def test_a_removed_usb_device_is_noticed_without_any_message(self):
        device = self.folder / "usb" / "001"
        device.parent.mkdir()
        device.touch()
        with (patch.object(openocd, "DEVICE_FOLDERS", (str(device.parent),)),
              patch.object(openocd, "PROBE_CHECK_INTERVAL", 0.05)):
            self.server(FAKE_DEVICE=str(device))
            self.assertFalse(self.changed.wait(0.3))
            device.unlink()
            self.wait()
        self.assertEqual(self.lost, ["Probe disconnected"])

    def test_bad_memory_reads_do_not_look_like_a_lost_probe(self):
        for line in ("Error reading data", "Error: Failed to read memory at 0xfffffff0"):
            self.assertIsNone(openocd._PROBE_LOST.search(line))

    def test_flash_stages_and_failures(self):
        path, stages = Path("/firmware.bin"), []
        flash(executable(self.folder), READY, path, 0x0800_0000, on_stage=stages.append)
        self.assertEqual(stages, ["Erasing and writing", "Verifying", "Starting target"])
        for mode, message in (("protected", "read-protected"), ("mismatch", "Verification failed"),
                              ("no-probe", "Probe not found")):
            with self.subTest(mode=mode), self.assertRaisesRegex(AppError, message):
                flash(executable(self.folder, FAKE_MODE=mode), READY, path, 0x0800_0000)
        with self.assertRaisesRegex(AppError, "too long"):
            flash(executable(self.folder, FAKE_MODE="hang"), READY, path, 0, timeout=0.5)

    @unittest.skipUnless(shutil.which("setpriv"), "needs util-linux")
    def test_openocd_dies_with_a_killed_application(self):
        command = executable(self.folder)
        port = free_port()
        program = ("import sys, time; from remote_debugger.openocd import GdbServer; "
                   "from remote_debugger.settings import Settings; "
                   f"GdbServer({command!r}, Settings('st-link', 'stm32f4x'), {port}).start(); "
                   "print('ready', flush=True); time.sleep(60)")
        app = subprocess.Popen((sys.executable, "-c", program), stdout=subprocess.PIPE, text=True,
                               env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)})
        with app:
            self.assertEqual(app.stdout.readline(), "ready\n")
            socket.create_connection(("127.0.0.1", port), 5).close()
            app.send_signal(signal.SIGKILL)
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", port), 1).close()
            except ConnectionRefusedError:
                return
            time.sleep(0.05)
        self.fail("OpenOCD outlived the application")


if __name__ == "__main__":
    unittest.main()
