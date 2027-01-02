"""The model and every device operation, shared by the LCD and the web interface.

Settings change immediately. Slow work runs on one worker thread, one
operation at a time. Listeners get each new state and must return quickly.
"""

import logging
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass, replace
from ipaddress import IPv4Address
from queue import SimpleQueue
from threading import Event, RLock, Thread
from typing import Any

from . import openocd
from .config import Config
from .errors import AppError, Busy
from .firmware import Firmware, FirmwareLibrary
from .network import Network, NetworkStatus, WifiNetwork
from .settings import Settings, SettingsStore, is_valid
from .system import System, app_version
from .ui.status import GDBState

log = logging.getLogger(__name__)

ADDRESS_INTERVAL = 3
NETWORK_INTERVAL = 30


@dataclass(frozen=True)
class Task:
    """The operation in progress."""

    label: str
    stage: str = "Please wait"


@dataclass(frozen=True)
class AppState:
    settings: Settings = Settings()
    gdb: GDBState = GDBState.STOPPED
    address: IPv4Address | None = None
    network: NetworkStatus = NetworkStatus()
    hostname: str = ""
    task: Task | None = None
    last_error: str | None = None
    target_voltage: float | None = None
    web_running: bool = False
    web_error: str | None = None

    @property
    def in_session(self) -> bool:
        """Whether a Debug Session is active."""
        return self.gdb is GDBState.CONNECTED

    @property
    def server_running(self) -> bool:
        return self.gdb in (GDBState.LISTENING, GDBState.CONNECTED)


class Controller:
    def __init__(self, config: Config, store: SettingsStore, network: Network, system: System,
                 firmware: FirmwareLibrary, *, executable: str = "openocd",
                 read_address: Callable[[], IPv4Address | None] = lambda: None,
                 web: "Any | None" = None):
        self.config = config
        self.firmware = firmware
        self._store = store
        self._network = network
        self._system = system
        self._executable = executable
        self._read_address = read_address
        self._web = web
        self._lock = RLock()
        self._listeners: list[Callable[[AppState], None]] = []
        self._state = AppState(settings=store.load(), hostname=system.hostname())
        self._server: openocd.GdbServer | None = None
        self._jobs: SimpleQueue[tuple[Callable[[], Any], Future] | None] = SimpleQueue()
        self._closing = Event()
        self._refresh = Event()
        self._worker = Thread(target=self._work, name="operations", daemon=True)
        self._monitor = Thread(target=self._watch_network, name="network", daemon=True)

    # State

    @property
    def state(self) -> AppState:
        return self._state

    def subscribe(self, listener: Callable[[AppState], None]) -> None:
        with self._lock:
            self._listeners.append(listener)

    def _update(self, **changes) -> None:
        with self._lock:
            state = replace(self._state, **changes)
            if state != self._state:
                self._state = state
                for listener in self._listeners:
                    listener(state)

    # Lifecycle

    def start(self) -> None:
        """Restore the saved modes. The GDB Server always starts off."""
        self._worker.start()
        self._submit("Starting", self._restore)
        self._monitor.start()

    def close(self) -> None:
        self._closing.set()
        self._refresh.set()
        self._jobs.put(None)
        if self._worker.ident is not None:
            self._worker.join()
            self._monitor.join()
        if self._web is not None:
            self._web.stop()

    def _restore(self) -> None:
        try:
            self._network.prepare()
            if self._state.settings.network_mode == "ap" and self._network.status().mode != "ap":
                self._network.start_ap()
        except AppError as error:
            log.error("Cannot restore the network mode: %s", error)
            self._update(last_error=str(error))
        self._refresh.set()
        if self._state.settings.web_enabled:
            self._start_web()

    def _watch_network(self) -> None:
        """Poll addresses often. NetworkManager's details cost more on a Pi Zero."""
        idle = NETWORK_INTERVAL
        while not self._closing.is_set():
            address = self._read_address()
            requested = self._refresh.is_set()
            self._refresh.clear()
            if requested or address != self._state.address or idle >= NETWORK_INTERVAL:
                idle = 0
                try:
                    self._update(address=address, network=self._network.status())
                except AppError:
                    self._update(address=address, network=NetworkStatus())
            if not self._closing.is_set():
                self._refresh.wait(ADDRESS_INTERVAL)
            idle += ADDRESS_INTERVAL

    # Operations

    def _submit(self, label: str, call: Callable[[], Any]) -> Future:
        with self._lock:
            if self._closing.is_set():
                raise AppError("Shutting down")
            if self._state.task is not None:
                raise Busy(f"Busy: {self._state.task.label}")
            self._update(task=Task(label))
            future: Future = Future()
            # A closed web page cancels what it waits for. The operation goes on.
            future.set_running_or_notify_cancel()
            self._jobs.put((call, future))
            return future

    def _work(self) -> None:
        while job := self._jobs.get():
            call, future = job
            result = error = None
            try:
                result = call()
            except AppError as problem:
                error = problem
            except Exception as problem:
                log.exception("Operation failed")
                error = AppError("Internal error, see the system log")
                error.__cause__ = problem
            # Clear the task first, so a waiting caller can start the next one.
            self._update(task=None)
            if error is not None:
                future.set_exception(error)
            else:
                future.set_result(result)
        # Linux ends OpenOCD abruptly with this thread. Stop it cleanly first.
        self._stop_server()

    def _stage(self, stage: str) -> None:
        with self._lock:
            if self._state.task is not None:
                self._update(task=replace(self._state.task, stage=stage))

    # Settings

    def change(self, **values) -> None:
        """Save menu settings. They apply when OpenOCD next starts."""
        with self._lock:
            for name, value in values.items():
                if not is_valid(name, value):
                    raise AppError("This value is not allowed")
            settings = replace(self._state.settings, **values)
            if settings == self._state.settings:
                return
            try:
                self._store.save(settings)
            except OSError as error:
                raise AppError("Cannot save settings") from error
            self._update(settings=settings)

    # GDB Server

    def start_server(self) -> Future:
        return self._submit("Starting GDB server", self._start_server)

    def stop_server(self) -> Future:
        return self._submit("Stopping GDB server", self._stop_server)

    def _start_server(self) -> None:
        if self._server is not None:
            return
        self._update(gdb=GDBState.STARTING, last_error=None, target_voltage=None)
        server = None

        def current(**changes) -> None:
            with self._lock:
                if self._server is server:
                    self._update(**changes)

        def lost(message: str) -> None:
            with self._lock:
                if self._server is server:
                    self._server = None
                    self._update(gdb=GDBState.ERROR, last_error=message)

        try:
            server = openocd.GdbServer(
                self._executable, self._state.settings, self.config.gdb_port,
                on_client=lambda connected: current(
                    gdb=GDBState.CONNECTED if connected else GDBState.LISTENING),
                on_voltage=lambda voltage: self._update(target_voltage=voltage),
                on_lost=lost)
            self._server = server
            server.start()
        except AppError as error:
            self._server = None
            self._update(gdb=GDBState.ERROR, last_error=str(error))
            raise
        with self._lock:
            if self._server is not server:  # Lost again right after it became ready.
                raise AppError(self._state.last_error or "OpenOCD stopped unexpectedly")
            if self._state.gdb is GDBState.STARTING:
                self._update(gdb=GDBState.LISTENING)

    def _stop_server(self) -> None:
        with self._lock:
            server, self._server = self._server, None
        if server is not None:
            server.stop()
        self._update(gdb=GDBState.STOPPED)

    # Flashing

    def flash(self, firmware: Firmware, address: int | None = None) -> Future:
        if firmware.needs_address:
            if address is None:
                raise AppError("A BIN file needs an address")
            self.change(flash_address=address)
        else:
            address = None
        return self._submit("Flashing", lambda: self._flash(firmware, address))

    def _flash(self, firmware: Firmware, address: int | None) -> None:
        if self._state.in_session:
            raise AppError("A GDB client is connected")
        resume = self._server is not None
        if resume:
            self._stop_server()
        self._update(last_error=None)
        self._stage("Connecting")
        try:
            openocd.flash(self._executable, self._state.settings, firmware.path, address,
                          on_stage=self._stage,
                          on_voltage=lambda voltage: self._update(target_voltage=voltage))
        except AppError as error:
            self._update(last_error=str(error))
            raise
        finally:
            if resume:
                self._stage("Restarting GDB server")
                failure = self._state.last_error
                try:
                    self._start_server()
                    self._update(last_error=failure)
                except AppError:
                    pass  # The state already shows it. Report the flashing result itself.

    def delete_firmware(self, name: str) -> Future:
        """An operation, so that a file cannot disappear while it is being flashed."""
        return self._submit("Deleting file", lambda: self.firmware.delete(name))

    def save_firmware(self, name: str, data: bytes, *, replace: bool = False) -> Future:
        return self._submit("Saving file",
                            lambda: self.firmware.save(name, data, replace=replace))

    # Network

    def _network_job(self, label: str, call: Callable[[], Any], mode: str | None = None) -> Future:
        def job():
            try:
                result = call()
                if mode is not None:
                    self.change(network_mode=mode)
                return result
            finally:
                self._refresh.set()

        return self._submit(label, job)

    def scan(self) -> "Future[list[WifiNetwork]]":
        return self._submit("Scanning", self._network.scan)

    def known_networks(self) -> "Future[list[str]]":
        return self._submit("Reading networks", self._network.known)

    def connect_wifi(self, ssid: str, password: str | None = None) -> Future:
        return self._network_job("Connecting", lambda: self._network.connect(ssid, password), "wifi")

    def forget_wifi(self, ssid: str) -> Future:
        return self._network_job("Forgetting network", lambda: self._network.forget(ssid))

    def start_ap(self) -> Future:
        return self._network_job("Starting access point", self._network.start_ap, "ap")

    def stop_ap(self) -> Future:
        return self._network_job("Stopping access point", self._network.stop_ap, "wifi")

    def ap_name(self) -> Future:
        return self._submit("Reading access point", self._network.ap_name)

    def ap_password(self) -> Future:
        return self._submit("Reading access point", self._network.ap_password)

    def set_ap_name(self, name: str) -> Future:
        return self._network_job("Saving access point", lambda: self._network.set_ap_name(name))

    def set_ap_password(self, password: str) -> Future:
        return self._network_job("Saving access point",
                                 lambda: self._network.set_ap_password(password))

    # Web interface

    def enable_web(self) -> Future:
        def job():
            self.change(web_enabled=True)
            self._start_web()
            if self._state.web_error:
                raise AppError(self._state.web_error)

        return self._submit("Starting web interface", job)

    def disable_web(self) -> Future:
        def job():
            self.change(web_enabled=False)
            if self._web is not None:
                self._web.stop()
            self._update(web_running=False, web_error=None)

        return self._submit("Stopping web interface", job)

    def _start_web(self) -> None:
        self._stage("This can take a minute")
        try:
            if self._web is None:
                raise AppError("The web interface is not available")
            self._web.start(self)
            self._update(web_running=True, web_error=None)
        except AppError as error:
            log.error("Cannot start the web interface: %s", error)
            self._update(web_running=False, web_error=str(error))

    # Device

    def diagnostics(self) -> "Future[list[tuple[str, str]]]":
        def job():
            state = self._state
            voltage = f"{state.target_voltage:.1f} V" if state.target_voltage is not None else "unknown"
            return [("App", app_version()), ("OpenOCD", openocd.version(self._executable)),
                    *self._system.health(), ("Target voltage", voltage),
                    ("Last error", state.last_error or "none")]

        return self._submit("Reading diagnostics", job)

    def restart_device(self) -> Future:
        return self._power("Restarting", self._system.restart)

    def shut_down_device(self) -> Future:
        return self._power("Shutting down", self._system.shut_down)

    def _power(self, label: str, call: Callable[[], None]) -> Future:
        def job():
            self._stop_server()
            call()

        return self._submit(label, job)
