"""The LCD menus. Screens show state; this class turns their actions into operations."""

from collections.abc import Callable, Iterable
from concurrent.futures import Future
from functools import partial

from .controller import AppState, Controller
from .errors import AppError
from .firmware import Firmware
from .network import WifiNetwork
from .probes import PROBE_TYPES, TARGET_PROFILES
from .settings import MAX_SPEED_KHZ
from .ui.controls import Button
from .ui.dialogs import OPERATION, REPLACE, ConfirmScreen, OperationScreen, TextScreen
from .ui.editors import HexEditor, IntegerEditor, PasswordEditor, TextEditor
from .ui.events import Action, Direct, Notification
from .ui.icons import Icon
from .ui.loop import UILoop
from .ui.menu import MenuScreen
from .ui.stack import UIManager
from .ui.status import GDBState, STATUS_CHANGED, StatusSnapshot, StatusStrip
from .ui.widget import Widget

STATE_CHANGED = "state_changed"
ANSWER = "answer"
CALL = "call"

GDB_LABELS = {
    GDBState.UNKNOWN: "unknown", GDBState.STOPPED: "stopped", GDBState.STARTING: "starting",
    GDBState.LISTENING: "waiting for GDB", GDBState.CONNECTED: "GDB connected",
    GDBState.ERROR: "error",
}
MODE_LABELS = {"wifi": "Wi-Fi", "ap": "Access point", None: "offline"}


def snapshot(state: AppState) -> StatusSnapshot:
    return StatusSnapshot(state.gdb, state.address)


def probe_label(state: AppState) -> str:
    probe = PROBE_TYPES.get(state.settings.probe)
    return probe.label if probe else "not set"


def target_label(state: AppState) -> str:
    profile = TARGET_PROFILES.get(state.settings.profile)
    return profile.label if profile else "not set"


def speed_label(state: AppState) -> str:
    speed = state.settings.speed_khz
    return f"{speed} kHz" if speed else "default"


def tunnel_text(state: AppState, port: int) -> str:
    """What a PC needs to open the SSH tunnel."""
    return (f"Host: {state.hostname}.local\nIP: {state.address or 'No IP'}\nPort: {port}\n"
            f"On the PC:\nssh -N -L {port}:localhost:{port} USER@{state.address or state.hostname + '.local'}")


class StateMenu(MenuScreen):
    """A menu that follows the state and passes answers on to the application."""

    def __init__(self, title: str, items: Iterable[Button],
                 refresh: Callable[["StateMenu", AppState], None] | None = None,
                 state: AppState | None = None, **options):
        super().__init__(title, items, **options)
        self._refresh = refresh
        if state is not None:
            self._apply(state)

    def _apply(self, state: AppState) -> None:
        if self._refresh is not None:
            self._refresh(self, state)

    def __getitem__(self, id: str) -> Button:
        return next(item for item in self.items if item.id == id)

    def onEvent(self, event) -> bool:
        if isinstance(event, Notification) and event.name == STATE_CHANGED:
            self._apply(event.value)
            return False
        if isinstance(event, Direct):
            self.ui.sendAction(Action(event.name, event.value))
            return True
        return super().onEvent(event)


class ChoiceMenu(StateMenu):
    """Return the chosen value to the recipient and close."""

    def __init__(self, title: str, choices: Iterable[tuple[str, str, object]], icon: Icon,
                 current: object = None):
        choices = list(choices)
        self._values = {id: value for id, _, value in choices}
        super().__init__(title, (Button(id, label, icon=icon, action=Action(CALL, partial(self._pick, id)))
                                 for id, label, _ in choices))
        self._selection = next((item for item in self.items if self._values[item.id] == current), None)

    def _pick(self, id: str) -> None:
        self.ui.pop(self, Direct(ANSWER, self._values[id]))


class Lcd:
    def __init__(self, controller: Controller):
        self._controller = controller
        self._firmware: Firmware | None = None
        self._answer: Callable[[object], None] = lambda value: None
        self._snapshot = snapshot(controller.state)
        self._ui: UIManager | None = None
        self._loop: UILoop | None = None
        self._operation = None

    def attach(self, ui: UIManager, loop: UILoop) -> None:
        """Start following the state. The first update covers changes made so far."""
        self._ui, self._loop = ui, loop
        self._controller.subscribe(self._changed)
        self._changed(self._controller.state)

    def _changed(self, state: AppState) -> None:
        """Runs on any thread, so only post."""
        self._loop.post(Notification(STATUS_CHANGED, snapshot(state)))
        self._loop.post(Notification(STATE_CHANGED, state))
        operation = self._operation
        if operation is not None and state.task is not None:
            self._loop.post(Direct("stage", f"{state.task.label}\n{state.task.stage}", operation))

    @property
    def _state(self) -> AppState:
        return self._controller.state

    # Actions

    def handle(self, action: Action) -> None:
        if action.name == OPERATION:
            self._run(action)
            return
        try:
            if action.name == ANSWER:
                answer, self._answer = self._answer, lambda value: None
                answer(action.value)
            elif action.name == REPLACE:
                self._push(action.value)
            elif action.name == CALL:
                action.value()
        except AppError as error:
            self._push(TextScreen("Not possible", str(error)))

    def _run(self, action: Action) -> None:
        self._operation = action.operation

        def finished(future: Future) -> None:
            self._loop.post(Direct("finished", future, action.operation))

        try:
            action.value().add_done_callback(finished)
        except AppError as error:
            future: Future = Future()
            future.set_exception(error)
            finished(future)

    def _push(self, screen: Widget) -> None:
        self._ui.push(self._ui.top, screen, recipient=self._ui.top)

    def _ask(self, screen: Widget, answer: Callable[[object], None]) -> None:
        self._answer = answer
        self._push(screen)

    def _confirm(self, title: str, body: str, then: Callable[[], None]) -> None:
        self._ask(ConfirmScreen(title, body, Direct(ANSWER)), lambda _: then())

    def _perform(self, title: str, start: Callable[[], Future],
                 outcome: Callable[[object], "str | Widget | None"] = lambda _: "Done") -> None:
        self._push(OperationScreen(title, start, outcome))

    def _change(self, **values) -> None:
        self._controller.change(**values)

    @staticmethod
    def _row(id: str, label: str, icon: Icon, call: Callable[[], None] | None = None) -> Button:
        return Button(id, label, icon=icon, action=Action(CALL, call) if call else None)

    def _menu(self, title: str, rows: Iterable[Button], refresh=None) -> StateMenu:
        return StateMenu(title, rows, refresh, self._state)

    # Home and status

    def home(self) -> StateMenu:
        def screen(id: str, label: str, icon: Icon, build: Callable[[], Widget]) -> Button:
            return Button(id, label, icon=icon, open_screen=build)

        return StateMenu("Remote Debugger", (
            screen("status", "Status", Icon.STATUS, self._status_menu),
            screen("debugger", "Debugger", Icon.CHIP, self._debugger_menu),
            screen("network", "Network", Icon.WIFI, self._network_menu),
            screen("flash", "Flash from SD", Icon.FLASH, self._flash_menu),
            screen("web", "Web interface", Icon.WEB, self._web_menu),
            screen("device", "Device", Icon.POWER, self._device_menu),
        ), header=StatusStrip(self._snapshot))

    def _status_menu(self) -> StateMenu:
        def refresh(menu: StateMenu, state: AppState) -> None:
            menu["mode"].label = f"Network: {MODE_LABELS[state.network.mode]}"
            menu["ssid"].label = f"Name: {state.network.ssid or '--'}"
            menu["ip"].label = f"IP: {state.address or 'No IP'}"
            menu["probe"].label = f"Probe: {probe_label(state)}"
            menu["target"].label = f"Target: {target_label(state)}"
            menu["gdb"].label = f"GDB: {GDB_LABELS[state.gdb]}"
            menu["error"].label = f"Error: {state.last_error or 'none'}"

        return self._menu("Status", (
            self._row("mode", "", Icon.WIFI), self._row("ssid", "", Icon.LINK),
            self._row("ip", "", Icon.WEB), self._row("probe", "", Icon.CHIP),
            self._row("target", "", Icon.TARGET), self._row("gdb", "", Icon.STATUS),
            self._row("error", "", Icon.INFO),
        ), refresh)

    # Debugger

    def _debugger_menu(self) -> StateMenu:
        def refresh(menu: StateMenu, state: AppState) -> None:
            menu["probe"].label = f"Probe: {probe_label(state)}"
            menu["target"].label = f"Target: {target_label(state)}"
            menu["speed"].label = f"Speed: {speed_label(state)}"
            reset = "on" if state.settings.connect_under_reset else "off"
            menu["reset"].label = f"Under reset: {reset}"
            row = menu["server"]
            row.label = "Stop GDB server" if state.server_running else "Start GDB server"
            row.icon = Icon.STOP if state.server_running else Icon.PLAY

        return self._menu("Debugger", (
            self._row("server", "", Icon.PLAY, self._toggle_server),
            self._row("details", "Connection details", Icon.INFO, lambda: self._push(
                TextScreen("Connect GDB", tunnel_text(self._state, self._controller.config.gdb_port)
                           + "\nThen in GDB:\ntarget extended-remote localhost:"
                           + str(self._controller.config.gdb_port)))),
            self._row("probe", "", Icon.CHIP, self._choose_probe),
            self._row("target", "", Icon.TARGET, self._choose_target),
            self._row("speed", "", Icon.EDIT, self._choose_speed),
            self._row("reset", "", Icon.RESTART, lambda: self._change(
                connect_under_reset=not self._state.settings.connect_under_reset)),
        ), refresh)

    def _toggle_server(self) -> None:
        if not self._state.server_running:
            self._perform("GDB server", self._controller.start_server,
                          lambda _: "Running\n" + tunnel_text(self._state, self._controller.config.gdb_port))
        elif self._state.in_session:
            self._confirm("Stop server?", "GDB is connected. This ends the debug session.",
                          self._stop_server)
        else:
            self._stop_server()

    def _stop_server(self) -> None:
        self._perform("GDB server", self._controller.stop_server, lambda _: None)

    def _choose_probe(self) -> None:
        self._ask(ChoiceMenu("Probe", ((p.id, p.label, p.id) for p in PROBE_TYPES.values()),
                             Icon.CHIP, self._state.settings.probe),
                  lambda value: self._change(probe=value))

    def _choose_target(self) -> None:
        self._ask(ChoiceMenu("Target", ((p.id, p.label, p.id) for p in TARGET_PROFILES.values()),
                             Icon.TARGET, self._state.settings.profile),
                  lambda value: self._change(profile=value))

    def _choose_speed(self) -> None:
        def chosen(custom: object) -> None:
            if not custom:
                self._change(speed_khz=None)
                return
            self._ask(IntegerEditor("Speed (kHz)", self._state.settings.speed_khz or 1000, minimum=1,
                                    maximum=MAX_SPEED_KHZ, max_length=5, event_name=ANSWER),
                      lambda value: self._change(speed_khz=value))

        self._ask(ChoiceMenu("Speed", (("default", "Default", False), ("custom", "Set kHz", True)),
                             Icon.EDIT, self._state.settings.speed_khz is not None), chosen)

    # Network

    def _network_menu(self) -> StateMenu:
        return self._menu("Network", (
            Button("wifi", "Wi-Fi", icon=Icon.WIFI, open_screen=self._wifi_menu),
            Button("ap", "Access point", icon=Icon.LINK, open_screen=self._ap_menu),
            self._row("status", "Connection status", Icon.STATUS, self._show_network),
        ))

    def _show_network(self) -> None:
        state = self._state
        self._push(TextScreen("Connection", f"{MODE_LABELS[state.network.mode]}\n"
                              f"Name: {state.network.ssid or '--'}\n"
                              f"Host: {state.hostname}.local\nIP: {state.address or 'No IP'}"))

    def _wifi_menu(self) -> StateMenu:
        return self._menu("Wi-Fi", (
            self._row("scan", "Scan networks", Icon.SEARCH, lambda: self._perform(
                "Scan", self._controller.scan, self._scan_results)),
            self._row("known", "Known networks", Icon.WIFI, lambda: self._perform(
                "Known networks", self._controller.known_networks, self._known_results)),
        ))

    def _scan_results(self, networks: list[WifiNetwork]) -> "str | Widget":
        if not networks:
            return "No networks found"
        return self._menu("Networks", [
            self._row(network.ssid, network.ssid, Icon.LOCK if network.secured else Icon.WIFI,
                      partial(self._pick_network, network)) for network in networks])

    def _known_results(self, names: list[str]) -> "str | Widget":
        if not names:
            return "No known networks"
        return self._menu("Known networks", [
            self._row(name, name, Icon.WIFI, partial(self._open_known, name)) for name in names])

    def _pick_network(self, network: WifiNetwork) -> None:
        if network.known:
            self._open_known(network.ssid)
        elif network.enterprise:
            raise AppError("Company networks with user names are not supported")
        elif network.secured:
            self._ask_wifi_password(network.ssid)
        else:
            self._join(network.ssid, None)

    def _ask_wifi_password(self, ssid: str) -> None:
        self._ask(PasswordEditor("Password", event_name=ANSWER),
                  lambda password: self._join(ssid, password))

    def _open_known(self, ssid: str) -> None:
        def chosen(call: object) -> None:
            call()

        self._ask(ChoiceMenu(ssid, (
            ("connect", "Connect", lambda: self._join(ssid, None)),
            ("password", "New password", lambda: self._ask_wifi_password(ssid)),
            ("forget", "Forget network", lambda: self._confirm(
                "Forget?", f"Forget {ssid} and its password?", lambda: self._perform(
                    "Forget", lambda: self._controller.forget_wifi(ssid)))),
        ), Icon.WIFI), chosen)

    def _join(self, ssid: str, password: str | None) -> None:
        self._switch_network(lambda: self._perform(
            "Wi-Fi", lambda: self._controller.connect_wifi(ssid, password),
            lambda _: f"Connected to {ssid}"))

    def _switch_network(self, then: Callable[[], None]) -> None:
        if self._state.in_session:
            self._confirm("Switch network?", "GDB is connected. This cuts its SSH tunnel.", then)
        else:
            then()

    def _ap_menu(self) -> StateMenu:
        def refresh(menu: StateMenu, state: AppState) -> None:
            active = state.network.mode == "ap"
            menu["power"].label = "Stop" if active else "Start"
            menu["power"].icon = Icon.STOP if active else Icon.PLAY

        return self._menu("Access point", (
            self._row("power", "", Icon.PLAY, self._toggle_ap),
            self._row("show", "Show password", Icon.LOCK, lambda: self._perform(
                "AP password", self._controller.ap_password, str)),
            self._row("name", "Set name", Icon.EDIT, lambda: self._perform(
                "Access point", self._controller.ap_name, self._edit_ap_name)),
            self._row("password", "Set password", Icon.LOCK, lambda: self._ask(
                PasswordEditor("AP password", max_length=63, event_name=ANSWER),
                lambda value: self._perform(
                    "Access point", lambda: self._controller.set_ap_password(value)))),
        ), refresh)

    def _edit_ap_name(self, name: str) -> Widget:
        self._answer = lambda value: self._perform(
            "Access point", lambda: self._controller.set_ap_name(value))
        # A name set elsewhere may use characters that the editor cannot show.
        editable = name if name.isascii() and name.isprintable() else ""
        return TextEditor("AP name", editable, max_length=32, event_name=ANSWER)

    def _toggle_ap(self) -> None:
        if self._state.network.mode == "ap":
            self._switch_network(lambda: self._perform(
                "Access point", self._controller.stop_ap, lambda _: "Stopped"))
        else:
            self._switch_network(lambda: self._perform(
                "Access point", self._controller.start_ap,
                lambda _: "Started. Status shows its address."))

    # Flashing

    def _flash_menu(self) -> StateMenu:
        def refresh(menu: StateMenu, state: AppState) -> None:
            file = self._firmware
            menu["file"].label = f"File: {file.label if file else 'none'}"
            menu["target"].label = f"Target: {target_label(state)}"
            menu["address"].label = f"Addr: {state.settings.flash_address:#010x}"
            shown = file is None or file.needs_address
            if menu["address"].visible != shown:
                menu["address"].visible = shown

        return self._menu("Flash from SD", (
            self._row("file", "", Icon.FILE, self._choose_file),
            self._row("target", "", Icon.TARGET, self._choose_target),
            self._row("address", "", Icon.EDIT, lambda: self._ask(
                HexEditor("Flash address", self._state.settings.flash_address, event_name=ANSWER),
                lambda value: self._change(flash_address=value))),
            self._row("confirm", "Flash now", Icon.FLASH, self._confirm_flash),
        ), refresh)

    def _choose_file(self) -> None:
        files = self._controller.firmware.list()
        if not files:
            raise AppError("No .bin or .hex files. Copy them to the card or upload them on the web page.")

        def chosen(file: object) -> None:
            self._firmware = file
            self._ui.broadcastEvent(Notification(STATE_CHANGED, self._state))

        self._ask(ChoiceMenu("File", ((str(file.path), file.label, file) for file in files),
                             Icon.FILE, self._firmware), chosen)

    def _confirm_flash(self) -> None:
        file, state = self._firmware, self._state
        if file is None:
            raise AppError("Select a file first")
        address = state.settings.flash_address if file.needs_address else None
        place = f"\nAddress: {address:#010x}" if address is not None else ""
        self._confirm("Flash now?", f"{file.label}\nTarget: {target_label(state)}{place}",
                      lambda: self._perform("Flashing", lambda: self._controller.flash(file, address),
                                            lambda _: "Flashed and verified. The target is running."))

    # Web interface

    def _web_menu(self) -> StateMenu:
        def refresh(menu: StateMenu, state: AppState) -> None:
            menu["power"].label = "Disable" if state.settings.web_enabled else "Enable"
            menu["power"].icon = Icon.STOP if state.settings.web_enabled else Icon.PLAY
            status = "error" if state.web_error else "running" if state.web_running else "off"
            menu["status"].label = f"Status: {status}"

        port = self._controller.config.web_port
        return self._menu("Web interface", (
            self._row("power", "", Icon.PLAY, self._toggle_web),
            self._row("address", "Access address", Icon.WEB, lambda: self._push(TextScreen(
                "Open web page", f"{tunnel_text(self._state, port)}\nThen open:\nhttp://localhost:{port}"))),
            self._row("status", "", Icon.STATUS, lambda: self._push(TextScreen(
                "Web interface", self._state.web_error or
                ("Running" if self._state.web_running else "Off")))),
        ), refresh)

    def _toggle_web(self) -> None:
        if self._state.settings.web_enabled:
            self._perform("Web interface", self._controller.disable_web, lambda _: "Disabled")
        else:
            self._perform("Web interface", self._controller.enable_web, lambda _: "Enabled")

    # Device

    def _device_menu(self) -> StateMenu:
        return self._menu("Device", (
            self._row("diagnostics", "Diagnostics", Icon.SEARCH, lambda: self._perform(
                "Diagnostics", self._controller.diagnostics,
                lambda rows: "\n".join(f"{name}: {value}" for name, value in rows))),
            self._row("restart", "Restart", Icon.RESTART, lambda: self._confirm(
                "Restart?", "Restart the device?", lambda: self._perform(
                    "Restart", self._controller.restart_device, lambda _: "Restarting"))),
            self._row("shutdown", "Shut down", Icon.POWER, lambda: self._confirm(
                "Shut down?", "Shut down the device?", lambda: self._perform(
                    "Shut down", self._controller.shut_down_device, lambda _: "Shutting down"))),
        ))
