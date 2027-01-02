"""A whole Debug Session: GDB, an SSH tunnel, the application, and an emulated STM32F4.

QEMU has no debug port for OpenOCD, so the stand-in OpenOCD passes GDB on to
QEMU's own GDB server. Needs sshd, ssh, qemu-system-arm and the Arm toolchain.
Everything runs as the current user, in a temporary folder, on loopback.

Run with: python -m unittest discover -s tests/integration -t tests
"""

import getpass
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fakes import controller, executable
from remote_debugger.config import Config
from remote_debugger.ui.status import GDBState
from test_openocd import READY, free_port

SSHD = shutil.which("sshd", path=os.environ.get("PATH", "") + ":/usr/sbin")
TOOLS = ("ssh", "ssh-keygen", "qemu-system-arm", "arm-none-eabi-gdb", "arm-none-eabi-gcc")
PROGRAM = """
.syntax unified
.cpu cortex-m4
.thumb
.section .text
.word 0x20001000
.word start
.global start
.thumb_func
start:
    movs r0, #0
.global count
.thumb_func
count:
    adds r0, r0, #1
    b count
"""


@unittest.skipUnless(SSHD and all(map(shutil.which, TOOLS)), "needs SSH, QEMU and the Arm toolchain")
class SessionTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))

    def spawn(self, *command, ready_port=None):
        log = self.folder / f"{Path(command[0]).name}.log"
        with log.open("w") as output:
            process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=output, stderr=output)
        self.addCleanup(process.wait)
        self.addCleanup(process.terminate)
        deadline = time.monotonic() + 10
        while ready_port and not self.listening(ready_port):
            self.assertIsNone(process.poll(), log.read_text())
            self.assertLess(time.monotonic(), deadline, log.read_text())
            time.sleep(0.05)
        return process

    @staticmethod
    def listening(port):
        # Connecting would use up QEMU's only client.
        return any(line.split()[1].endswith(f":{port:04X}") and line.split()[3] == "0A"
                   for line in Path("/proc/net/tcp").read_text().splitlines()[1:])

    def gdb(self, port, *commands):
        args = [word for command in commands for word in ("-ex", command)]
        result = subprocess.run(
            ("arm-none-eabi-gdb", "-nx", "-batch", *args, str(self.folder / "app.elf")),
            capture_output=True, text=True, timeout=30)
        return result.stdout + result.stderr

    def tunnel(self, remote_port):
        """Start a private SSH server and open the tunnel that the LCD describes."""
        ssh_port, local_port = free_port(), free_port()
        for name in ("host", "client"):
            subprocess.run(("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(self.folder / name)), check=True)
        config = self.folder / "sshd_config"
        config.write_text(f"Port {ssh_port}\nListenAddress 127.0.0.1\nHostKey {self.folder}/host\n"
                          f"AuthorizedKeysFile {self.folder}/client.pub\nPidFile none\nStrictModes no\n"
                          "UsePAM no\nPasswordAuthentication no\n")
        self.spawn(SSHD, "-D", "-e", "-f", str(config), ready_port=ssh_port)
        self.spawn("ssh", "-N", "-L", f"{local_port}:localhost:{remote_port}", "-F", "none",
                   "-i", str(self.folder / "client"), "-p", str(ssh_port),
                   "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null",
                   "-o", "ExitOnForwardFailure=yes", f"{getpass.getuser()}@127.0.0.1", ready_port=local_port)
        return local_port

    def test_load_break_and_reconnect_through_the_tunnel(self):
        source = self.folder / "app.S"
        source.write_text(PROGRAM)
        subprocess.run(("arm-none-eabi-gcc", "-nostdlib", "-g", "-Wl,-Ttext=0x08000000,-estart",
                        "-o", str(self.folder / "app.elf"), str(source)), check=True)
        target = free_port()
        self.spawn("qemu-system-arm", "-M", "netduinoplus2", "-kernel", str(self.folder / "app.elf"),
                   "-display", "none", "-monitor", "none", "-serial", "none", "-S",
                   "-gdb", f"tcp:127.0.0.1:{target}", ready_port=target)
        port = free_port()
        app = controller(READY, folder=self.folder, config=Config(gdb_port=port),
                         executable=executable(self.folder, FAKE_GDB=f"127.0.0.1:{target}"))
        states = []
        app.subscribe(lambda state: states.append(state.gdb))
        app.start()
        self.addCleanup(app.close)
        while app.state.task is not None:
            time.sleep(0.01)
        app.start_server().result(20)
        local = self.tunnel(port)

        output = self.gdb(local, f"target extended-remote localhost:{local}", "break count", "continue",
                          "continue", "continue", "print $r0", "x/2xw 0x08000000", "delete", "detach")
        self.assertIn("Breakpoint 1, count", output)
        self.assertIn("$1 = 2", output)
        self.assertRegex(output, r"0x8000000\b.*0x20001000\s+0x08000009")
        self.assertIn(GDBState.CONNECTED, states)

        deadline = time.monotonic() + 5
        while app.state.gdb is not GDBState.LISTENING:
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.01)
        self.assertIn("$1 = 0x", self.gdb(local, f"target extended-remote localhost:{local}", "print/x $pc", "detach"))


if __name__ == "__main__":
    unittest.main()
