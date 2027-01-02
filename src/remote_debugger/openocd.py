"""Run OpenOCD as a child process and translate its log for people.

OpenOCD reports everything on stderr. Our own `RD:` markers show progress;
its stock messages show GDB clients, target voltage and failures.
"""

import logging
import os
import re
import shutil
import subprocess
from collections import deque
from collections.abc import Callable
from pathlib import Path
from threading import Event, Lock, Thread, Timer

from .errors import AppError
from .probes import PROBE_TYPES, TARGET_PROFILES
from .settings import Settings

log = logging.getLogger("openocd")

START_TIMEOUT = 30
FLASH_TIMEOUT = 600
STOP_TIMEOUT = 3
PROBE_CHECK_INTERVAL = 2
MIN_TARGET_VOLTAGE = 1.0
DEVICE_FOLDERS = ("/dev/bus/usb/", "/dev/hidraw")

# The first match in the whole log wins, so list causes before their symptoms.
_FAILURES = tuple((re.compile(pattern, re.IGNORECASE), message) for pattern, message in (
    (r"failed to execute", "OpenOCD is not installed"),
    (r"LIBUSB_ERROR_ACCESS", "No permission to use the probe"),
    (r"LIBUSB_ERROR_NO_DEVICE|no such device", "Probe disconnected"),
    (r"^Error: open failed|unable to find a matching CMSIS-DAP device", "Probe not found"),
    (r"target voltage (?:may be )?too low", "No target voltage"),
    (r"couldn't bind|address already in use", "Network port already in use"),
    (r"can't find (interface|target)/", "OpenOCD lacks this probe or target"),
    (r"security bit set|read.?protect|device protected|\bRDP\b", "Target is read-protected"),
    (r"checksum mismatch|contents differ|verify failed", "Verification failed"),
    (r"RD:unexamined|init mode failed|unable to connect to the target|cannot read IDR"
     r"|error connecting DP", "Target not responding"),
    (r"no flash bank found|not in flash|outside of .*flash", "Address is not in flash"),
))
# A lost Probe makes OpenOCD poll forever instead of exiting.
_PROBE_LOST = re.compile(r"LIBUSB_ERROR_NO_DEVICE|no such device", re.IGNORECASE)
_VOLTAGE = re.compile(r"Target voltage: ([0-9.]+)")


def explain(lines: list[str]) -> str:
    """Reduce an OpenOCD log to one short message."""
    for line in lines:
        voltage = _VOLTAGE.search(line)
        if voltage and float(voltage[1]) < MIN_TARGET_VOLTAGE:
            return "No target voltage"
    for pattern, message in _FAILURES:
        if any(pattern.search(line) for line in lines):
            return message
    errors = [line.removeprefix("Error: ") for line in lines if line.startswith("Error: ")]
    return errors[-1][:80] if errors else "OpenOCD stopped unexpectedly"


def probe_removed(pid: int) -> bool:
    """Whether a process still holds a USB device that has been unplugged.

    OpenOCD does not always say so, but Linux marks the open file as deleted.
    """
    try:
        for entry in os.scandir(f"/proc/{pid}/fd"):
            path = os.readlink(entry.path)
            if path.startswith(DEVICE_FOLDERS) and path.endswith(" (deleted)"):
                return True
    except OSError:
        pass  # It is exiting, or closed the file meanwhile.
    return False


def quote(word: str) -> str:
    """Quote any path as a single Tcl word."""
    if "\n" in word:
        raise AppError("Unsupported file name")
    return re.sub(r'([\\\s\[\]{}$";#])', r"\\\1", word)


def _connection(settings: Settings) -> list[str]:
    if settings.probe is None:
        raise AppError("Select a probe first")
    if settings.profile is None:
        raise AppError("Select a target first")
    probe = PROBE_TYPES[settings.probe]
    args = ["-f", probe.interface, "-c", probe.transport,
            "-f", TARGET_PROFILES[settings.profile].script,
            "-c", "bindto 127.0.0.1", "-c", "telnet_port disabled", "-c", "tcl_port disabled"]
    if settings.connect_under_reset:
        args += ["-c", "reset_config srst_only srst_nogate connect_assert_srst"]
    if settings.speed_khz is not None:
        speed = f"adapter speed {settings.speed_khz}"
        # Stock profiles pick their own speed again during a reset.
        args += ["-c", speed, "-c",
                 "foreach t [target names] { foreach e {reset-start reset-init} { "
                 "if {![catch {$t cget -event $e} body] && $body ne {}} { "
                 f"$t configure -event $e [regsub -all {{adapter speed [0-9]+}} $body {{{speed}}}]"
                 " } } }"]
    return args


_CHECK_TARGET = ("if {![[target current] was_examined]} "
                 "{ echo RD:unexamined; shutdown error }")


def server_args(settings: Settings, port: int) -> list[str]:
    return [*_connection(settings), "-c", f"gdb_port {port}", "-c", "init",
            "-c", _CHECK_TARGET, "-c", "echo RD:ready"]


def flash_args(settings: Settings, path: Path, address: int | None) -> list[str]:
    """A BIN needs an address. Never unlock: that would erase the whole chip."""
    image = f"{quote(str(path))} " + ("0 ihex" if address is None else f"{address:#010x} bin")
    return [*_connection(settings), "-c", "gdb_port disabled", "-c", "init",
            "-c", _CHECK_TARGET, "-c", "reset init",
            "-c", "echo RD:writing", "-c", f"flash write_image erase {image}",
            "-c", "echo RD:verifying", "-c", f"verify_image {image}",
            "-c", "echo RD:resetting", "-c", "reset run", "-c", "echo RD:done",
            "-c", "shutdown"]


class _Process:
    """One OpenOCD run. A reader thread passes each line to on_line."""

    def __init__(self, executable: str, args: list[str], on_line: Callable[[str], None],
                 on_exit: Callable[[], None] = lambda: None):
        command = [executable, *args]
        # Linux ends the child with the thread that started it, even after a
        # crash. The controller's worker thread lives as long as the application.
        if setpriv := shutil.which("setpriv"):
            command = [setpriv, "--pdeathsig", "KILL", "--", *command]
        self._on_line = on_line
        self._on_exit = on_exit
        self.tail: deque[str] = deque(maxlen=200)
        try:
            self._process = subprocess.Popen(
                command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE, text=True, errors="replace")
        except OSError as error:
            raise AppError("Cannot run OpenOCD") from error
        self._reader = Thread(target=self._read, name="openocd", daemon=True)

    def watch(self) -> None:
        """Start reading. Callbacks may use the stored process from here on."""
        self._reader.start()

    def _read(self) -> None:
        with self._process.stderr as lines:
            for line in lines:
                line = line.strip()
                if line:
                    log.info("%s", line)
                    self.tail.append(line)
                    self._on_line(line)
        self._process.wait()
        self._on_exit()

    @property
    def pid(self) -> int:
        return self._process.pid

    @property
    def returncode(self) -> int | None:
        return self._process.returncode

    def kill(self) -> None:
        self._process.kill()

    def wait(self) -> None:
        """Wait until the log is fully processed, not just until the process ends."""
        self._reader.join()

    def stop(self) -> None:
        self._process.terminate()
        timer = Timer(STOP_TIMEOUT, self._process.kill)
        timer.start()
        self.wait()
        timer.cancel()


class GdbServer:
    """A running GDB Server. Callbacks arrive on the reader thread."""

    def __init__(self, executable: str, settings: Settings, port: int, *,
                 on_client: Callable[[bool], None] = lambda connected: None,
                 on_voltage: Callable[[float], None] = lambda voltage: None,
                 on_lost: Callable[[str], None] = lambda message: None):
        self._executable = executable
        self._args = server_args(settings, port)
        self._on_client = on_client
        self._on_voltage = on_voltage
        self._on_lost = on_lost
        self._settled = Event()
        self._lock = Lock()
        self._ended = Event()
        self._ready = False
        self._stopping = False
        self._removed = False
        self._process: _Process | None = None

    def start(self, timeout: float = START_TIMEOUT) -> None:
        self._process = _Process(self._executable, self._args, self._line, self._exited)
        self._process.watch()
        in_time = self._settled.wait(timeout)
        with self._lock:
            if self._ready:
                Thread(target=self._watch_probe, name="probe", daemon=True).start()
                return
            self._stopping = True
        self._process.stop()
        raise AppError(explain(list(self._process.tail)) if in_time else "OpenOCD did not start")

    def stop(self) -> None:
        with self._lock:
            self._stopping = True
        self._process.stop()

    def _watch_probe(self) -> None:
        while not self._ended.wait(PROBE_CHECK_INTERVAL):
            if probe_removed(self._process.pid):
                self._removed = True
                self._process.kill()
                return

    def _line(self, line: str) -> None:
        if line == "RD:ready":
            with self._lock:
                self._ready = not self._stopping
            self._settled.set()
        elif voltage := _VOLTAGE.search(line):
            self._on_voltage(float(voltage[1]))
        elif "accepting 'gdb' connection" in line:
            self._on_client(True)
        elif "dropped 'gdb' connection" in line:
            self._on_client(False)
        elif self._ready and _PROBE_LOST.search(line):
            self._process.kill()

    def _exited(self) -> None:
        with self._lock:
            lost = self._ready and not self._stopping
        self._ended.set()
        self._settled.set()
        if lost:
            self._on_lost("Probe disconnected" if self._removed
                          else explain(list(self._process.tail)))


_STAGES = {"RD:writing": "Erasing and writing", "RD:verifying": "Verifying",
           "RD:resetting": "Starting target"}


def flash(executable: str, settings: Settings, path: Path, address: int | None, *,
          on_stage: Callable[[str], None] = lambda stage: None,
          on_voltage: Callable[[float], None] = lambda voltage: None,
          timeout: float = FLASH_TIMEOUT) -> None:
    done = Event()
    expired = Event()

    def line(text: str) -> None:
        if text in _STAGES:
            on_stage(_STAGES[text])
        elif text == "RD:done":
            done.set()
        elif voltage := _VOLTAGE.search(text):
            on_voltage(float(voltage[1]))

    process = _Process(executable, flash_args(settings, path, address), line)

    def expire() -> None:
        expired.set()
        process.kill()

    timer = Timer(timeout, expire)
    timer.start()
    process.watch()
    process.wait()
    timer.cancel()
    if expired.is_set():
        raise AppError("Flashing took too long")
    if process.returncode != 0 or not done.is_set():
        raise AppError(explain(list(process.tail)))


def version(executable: str) -> str:
    try:
        result = subprocess.run((executable, "--version"), capture_output=True, text=True,
                                timeout=10)
    except (OSError, subprocess.SubprocessError):
        return "not found"
    match = re.search(r"Open On-Chip Debugger (\S+)", result.stderr + result.stdout)
    return match[1] if match else "unknown"
