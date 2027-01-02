"""NiceGUI pages. Like the LCD, they show the state and ask for operations.

Only import this module when the web interface starts: loading NiceGUI is slow.
"""

from asyncio import wrap_future
from collections.abc import Awaitable, Callable
from concurrent.futures import Future
from contextlib import contextmanager
from functools import cache, partial

from fastapi import FastAPI
from nicegui import ui

from .controller import AppState, Controller
from .errors import AppError
from .firmware import MAX_SIZE, FileExists, Firmware
from .lcd import GDB_LABELS, MODE_LABELS, probe_label, speed_label, target_label, tunnel_text
from .network import WifiNetwork
from .probes import PROBE_TYPES, TARGET_PROFILES
from .settings import MAX_ADDRESS, MAX_SPEED_KHZ

REFRESH_INTERVAL = 1.0
PAGES = (("/", "Status"), ("/debugger", "Debugger"), ("/network", "Network"),
         ("/flash", "Flash"), ("/device", "Device"))
CUTS_CONNECTION = "This cuts your own connection to this page."

_controller: Controller | None = None


def create_app(controller: Controller) -> FastAPI:
    """Serve this controller. NiceGUI allows one app per process, so reuse it."""
    global _controller
    _controller = controller
    return _app()


@cache
def _app() -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    ui.run_with(app, title="Remote Debugger", dark=None, tailwind=False,
                binding_refresh_interval=None, show_welcome_message=False)
    return app


# Shared parts

def _live(render: Callable[[AppState], None], key: Callable[[AppState], object] = lambda s: s) -> None:
    """Draw now, and again whenever the relevant part of the state changes."""
    shown = key(_controller.state)

    @ui.refreshable
    def content() -> None:
        render(_controller.state)

    def update() -> None:
        nonlocal shown
        current = key(_controller.state)
        if current != shown:
            shown = current
            content.refresh()

    content()
    ui.timer(REFRESH_INTERVAL, update)


def _follow(control, setting: str) -> None:
    """Show changes made on the LCD or another page, without redrawing the control."""
    shown = getattr(_controller.state.settings, setting)

    def update() -> None:
        nonlocal shown
        current = getattr(_controller.state.settings, setting)
        if current != shown:
            shown = current
            control.value = current

    ui.timer(REFRESH_INTERVAL, update)


async def _run(start: Callable[[], Future], done: str | None = "Done") -> object:
    """Wait for an operation and announce its outcome. Return None if it failed."""
    try:
        result = await wrap_future(start())
    except AppError as error:
        ui.notify(str(error), type="negative")
        return None
    if done:
        ui.notify(done, type="positive")
    return result


def _change(**values) -> None:
    try:
        _controller.change(**values)
    except AppError as error:
        ui.notify(str(error), type="negative")


async def _confirm(question: str, accept: str) -> bool:
    with ui.dialog() as dialog, ui.card():
        ui.label(question)
        with ui.row():
            ui.button("Cancel", on_click=lambda: dialog.submit(False)).props("flat")
            ui.button(accept, on_click=lambda: dialog.submit(True)).props("color=negative")
    accepted = await dialog
    dialog.delete()
    return bool(accepted)


async def _ask_password(title: str) -> str | None:
    with ui.dialog() as dialog, ui.card():
        ui.label(title)
        field = ui.input("Password", password=True, password_toggle_button=True)
        field.on("keydown.enter", lambda: dialog.submit(field.value))
        with ui.row():
            ui.button("Cancel", on_click=lambda: dialog.submit(None)).props("flat")
            ui.button("OK", on_click=lambda: dialog.submit(field.value))
    password = await dialog
    dialog.delete()
    return password


@contextmanager
def _page(title: str):
    ui.colors(primary="#1d5c96")
    with ui.header().props("elevated"):
        with ui.row().style("align-items: center; gap: 1.25rem"):
            ui.label("Remote Debugger").style("font-weight: 600")
            for path, label in PAGES:
                link = ui.link(label, path).style("color: inherit")
                if label == title:
                    link.props("aria-current=page").style("font-weight: 600")
                else:
                    link.style("text-decoration: none; opacity: 0.85")
    with ui.column().style("width: 100%; max-width: 44rem; margin: 0 auto; gap: 1rem"):
        ui.label(title).props("role=heading aria-level=1").style("font-size: 1.5rem; font-weight: 600")
        _live(_task, lambda state: state.task)
        yield


def _task(state: AppState) -> None:
    if state.task is not None:
        with ui.row().style("align-items: center").props("role=status"):
            ui.spinner()
            ui.label(f"{state.task.label}: {state.task.stage}")


@contextmanager
def _section(title: str):
    with ui.card().style("width: 100%"):
        ui.label(title).props("role=heading aria-level=2").style("font-size: 1.1rem; font-weight: 600")
        yield


def _facts(rows: list[tuple[str, str]]) -> None:
    with ui.grid(columns="max-content 1fr").style("gap: 0.35rem 1.5rem"):
        for name, value in rows:
            ui.label(name).style("opacity: 0.7")
            ui.label(value).style("overflow-wrap: anywhere")


# Pages

@ui.page("/")
def status_page() -> None:
    def status(state: AppState) -> None:
        _facts([
            ("GDB server", GDB_LABELS[state.gdb]), ("Probe", probe_label(state)),
            ("Target", target_label(state)),
            ("Target voltage", f"{state.target_voltage:.1f} V" if state.target_voltage is not None
             else "unknown"),
            ("Network", MODE_LABELS[state.network.mode]), ("Network name", state.network.ssid or "--"),
            ("Address", str(state.address or "No IP")), ("Last error", state.last_error or "none"),
        ])

    with _page("Status"), _section("Now"):
        _live(status)


@ui.page("/debugger")
def debugger_page() -> None:
    async def stop() -> None:
        if not _controller.state.in_session or await _confirm(
                "GDB is connected. Stopping the server ends the debug session.", "Stop server"):
            await _run(_controller.stop_server, "GDB server stopped")

    def server(state: AppState) -> None:
        ui.label(f"GDB server: {GDB_LABELS[state.gdb]}")
        if state.last_error:
            ui.label(state.last_error).style("color: var(--q-negative)")
        if state.server_running:
            ui.button("Stop GDB server", on_click=stop).props("color=negative")
        else:
            ui.button("Start GDB server", on_click=lambda: _run(
                _controller.start_server, "GDB server is running"))

    def connection(state: AppState) -> None:
        port = _controller.config.gdb_port
        ui.code(tunnel_text(state, port).split("On the PC:\n")[1], language="bash").style("width: 100%")
        ui.code(f"target extended-remote localhost:{port}", language="text").style("width: 100%")

    def options() -> None:
        settings = _controller.state.settings
        _follow(ui.select({probe.id: probe.label for probe in PROBE_TYPES.values()}, label="Probe",
                          value=settings.probe, on_change=lambda event: _change(probe=event.value)
                          ).style("width: 100%"), "probe")
        _follow(ui.select({profile.id: profile.label for profile in TARGET_PROFILES.values()},
                          label="Target", value=settings.profile,
                          on_change=lambda event: _change(profile=event.value)
                          ).style("width: 100%"), "profile")
        speed = ui.number("Debug speed in kHz (empty for default)", value=settings.speed_khz, min=1,
                          max=MAX_SPEED_KHZ, precision=0).props("clearable").style("width: 100%")

        def save_speed() -> None:
            _change(speed_khz=int(speed.value) if speed.value else None)

        for event in ("blur", "keydown.enter", "clear"):
            speed.on(event, save_speed)
        _follow(speed, "speed_khz")
        _follow(ui.switch("Connect under reset", value=settings.connect_under_reset,
                          on_change=lambda event: _change(connect_under_reset=event.value)),
                "connect_under_reset")
        ui.label("Changes apply the next time the GDB server starts.").style("opacity: 0.7")

    with _page("Debugger"):
        with _section("GDB server"):
            _live(server, lambda state: (state.gdb, state.last_error))
        with _section("Connect from your PC"):
            ui.label("Open the tunnel, then connect GDB:")
            _live(connection, lambda state: (state.address, state.hostname))
        with _section("Settings"):
            options()


@ui.page("/network")
def network_page() -> None:
    async def join(ssid: str, password: str | None) -> None:
        if await _confirm(f"Connect to {ssid}? {CUTS_CONNECTION}", "Connect"):
            await _run(lambda: _controller.connect_wifi(ssid, password), f"Connected to {ssid}")

    async def pick(network: WifiNetwork) -> None:
        password = None
        if network.enterprise:
            ui.notify("Company networks with user names are not supported", type="negative")
            return
        if network.secured and not network.known:
            password = await _ask_password(f"Password for {network.ssid}")
            if password is None:
                return
        await join(network.ssid, password)

    async def new_password(ssid: str) -> None:
        password = await _ask_password(f"New password for {ssid}")
        if password is not None:
            await join(ssid, password)

    async def forget(ssid: str) -> None:
        if await _confirm(f"Forget {ssid} and its password?", "Forget"):
            await _run(lambda: _controller.forget_wifi(ssid), f"Forgot {ssid}")
            await show_known()

    async def scan() -> None:
        networks = await _run(_controller.scan, None)
        if networks is None:
            return
        found.clear()
        with found:
            if not networks:
                ui.label("No networks found")
            for network in networks:
                with ui.row().style("align-items: center; width: 100%"):
                    ui.button(network.ssid, icon="lock" if network.secured else "wifi",
                              on_click=partial(pick, network)).props("flat no-caps")
                    ui.label(f"{network.signal}%" + (", known" if network.known else "")).style("opacity: 0.7")

    async def show_known() -> None:
        names = await _run(_controller.known_networks, None)
        if names is None:
            return
        known.clear()
        with known:
            if not names:
                ui.label("No known networks")
            for name in names:
                with ui.row().style("align-items: center; width: 100%"):
                    ui.label(name).style("flex: 1")
                    ui.button("Connect", on_click=partial(join, name, None)).props("flat")
                    ui.button("New password", on_click=partial(new_password, name)).props("flat")
                    ui.button("Forget", on_click=partial(forget, name)).props("flat color=negative")

    async def toggle_ap(start: bool) -> None:
        verb = "Start" if start else "Stop"
        if await _confirm(f"{verb} the access point? {CUTS_CONNECTION}", verb):
            await _run(_controller.start_ap if start else _controller.stop_ap)

    def ap_power(state: AppState) -> None:
        if state.network.mode == "ap":
            ui.label(f"Running as {state.network.ssid}")
            ui.button("Stop access point", on_click=lambda: toggle_ap(False)).props("color=negative")
        else:
            ui.label("Stopped")
            ui.button("Start access point", on_click=lambda: toggle_ap(True))

    async def show_password() -> None:
        password = await _run(_controller.ap_password, None)
        if password is not None:
            with ui.dialog(value=True) as dialog, ui.card():
                ui.label("Access point password")
                ui.label(password).style("font-family: monospace; font-size: 1.25rem")
                ui.button("Close", on_click=dialog.close).props("flat")

    async def rename() -> None:
        name = await _run(_controller.ap_name, None)
        if name is None:
            return
        with ui.dialog() as dialog, ui.card():
            field = ui.input("Access point name", value=name)
            with ui.row():
                ui.button("Cancel", on_click=lambda: dialog.submit(None)).props("flat")
                ui.button("Save", on_click=lambda: dialog.submit(field.value))
        name = await dialog
        dialog.delete()
        if name is not None:
            await _run(lambda: _controller.set_ap_name(name), "Name saved")

    async def set_password() -> None:
        password = await _ask_password("New access point password")
        if password is not None:
            await _run(lambda: _controller.set_ap_password(password), "Password saved")

    with _page("Network"):
        with _section("Connection"):
            _live(lambda state: _facts([
                ("Mode", MODE_LABELS[state.network.mode]), ("Name", state.network.ssid or "--"),
                ("Host", f"{state.hostname}.local"), ("Address", str(state.address or "No IP"))]),
                lambda state: (state.network, state.address))
        with _section("Wi-Fi"):
            with ui.row():
                ui.button("Scan networks", on_click=scan)
                ui.button("Show known networks", on_click=show_known).props("outline")
            found = ui.column().style("width: 100%; gap: 0")
            known = ui.column().style("width: 100%; gap: 0")
        with _section("Access point"):
            _live(ap_power, lambda state: state.network)
            with ui.row():
                ui.button("Show password", on_click=show_password).props("outline")
                ui.button("Set name", on_click=rename).props("outline")
                ui.button("Set password", on_click=set_password).props("outline")


@ui.page("/flash")
def flash_page() -> None:
    files: dict[str, Firmware] = {}

    def refresh_files(selected: str | None = None) -> None:
        files.clear()
        files.update({str(file.path): file for file in _controller.firmware.list()})
        choice.set_options({path: f"{file.label}, {max(1, file.size // 1024)} KB"
                            for path, file in files.items()},
                           value=selected if selected in files else None)
        uploads.clear()
        with uploads:
            for file in files.values():
                if file.uploaded:
                    with ui.row().style("align-items: center; width: 100%"):
                        ui.label(file.name).style("flex: 1; overflow-wrap: anywhere")
                        ui.button("Delete", on_click=partial(delete, file.name)).props("flat color=negative")

    async def delete(name: str) -> None:
        if await _confirm(f"Delete {name}?", "Delete"):
            await _run(lambda: _controller.delete_firmware(name), f"Deleted {name}")
            refresh_files(choice.value)

    async def upload(event) -> None:
        name, data = event.file.name, await event.file.read()
        uploader.reset()
        try:
            file = await wrap_future(_controller.save_firmware(name, data))
        except FileExists:
            if not await _confirm(f"{name} already exists. Replace it?", "Replace"):
                return
            file = await _run(lambda: _controller.save_firmware(name, data, replace=True), None)
        except AppError as error:
            ui.notify(str(error), type="negative")
            return
        if file is not None:
            ui.notify(f"Uploaded {name}", type="positive")
            refresh_files(str(file.path))

    def show_address() -> None:
        file = files.get(choice.value)
        address.set_visibility(file is None or file.needs_address)

    async def flash() -> None:
        file = files.get(choice.value)
        if file is None:
            ui.notify("Select a file first", type="negative")
            return
        value = None
        if file.needs_address:
            try:
                value = int(address.value, 16)
            except (TypeError, ValueError):
                value = -1
            if not 0 <= value <= MAX_ADDRESS:
                ui.notify("Enter an address such as 0x08000000", type="negative")
                return
        place = f" at {value:#010x}" if value is not None else ""
        if await _confirm(f"Flash {file.name} to {target_label(_controller.state)}{place}?", "Flash"):
            await _run(lambda: _controller.flash(file, value), "Flashed and verified. The target is running.")

    with _page("Flash"):
        with _section("Flash a file"):
            _live(lambda state: _facts([("Probe", probe_label(state)), ("Target", target_label(state)),
                                        ("Speed", speed_label(state))]), lambda state: state.settings)
            choice = ui.select({}, label="File", on_change=show_address).style("width: 100%")
            address = ui.input("Flash address", value=f"{_controller.state.settings.flash_address:#010x}")
            ui.button("Flash", on_click=flash)
        with _section("Upload"):
            uploader = ui.upload(label="BIN or HEX, up to 16 MB", auto_upload=True, max_file_size=MAX_SIZE,
                                 on_upload=upload, on_rejected=lambda: ui.notify(
                                     "Use a .bin or .hex file up to 16 MB", type="negative")
                                 ).props('accept=".bin,.hex"').style("width: 100%")
            uploads = ui.column().style("width: 100%; gap: 0")
        refresh_files()


@ui.page("/device")
def device_page() -> None:
    async def diagnose() -> None:
        rows = await _run(_controller.diagnostics, None)
        if rows is not None:
            report.clear()
            with report:
                _facts(rows)

    async def after_confirming(question: str, accept: str, start: Callable[[], Future]) -> None:
        if await _confirm(f"{question} {CUTS_CONNECTION}", accept):
            await _run(start)

    def button(label: str, question: str, start: Callable[[], Future]) -> None:
        handler: Callable[[], Awaitable[None]] = partial(after_confirming, question, label, start)
        ui.button(label, on_click=handler).props("outline color=negative")

    with _page("Device"):
        with _section("Diagnostics"):
            report = ui.column()
            ui.button("Read diagnostics", on_click=diagnose)
        with _section("Power"), ui.row():
            button("Restart", "Restart the device?", _controller.restart_device)
            button("Shut down", "Shut down the device?", _controller.shut_down_device)
        with _section("Web interface"):
            ui.label("You can enable it again on the device's own display.")
            button("Disable", "Disable the web interface?", _controller.disable_web)
