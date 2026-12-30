# Remote Debugger using RPi Zero

Remote debugger for ARM micro-controllers (primarily STM32) that runs on
Raspberry PI Zero W with attached USB probe and Waveshare 1.44 or 1.3 display hat.

The current app shows the planned menu structure. You can browse submenus,
but selecting an action does nothing. The home status strip shows the local
IPv4 address (using Linux's `ip` command from iproute2), or **No IP** if none
is available. Its GDB icon shows **unknown** until server status is wired up.
There are no networking, debugger, flashing, web, or device-management actions yet.

![Main menu with the status strip and title on the emulated 1.44-inch LCD](docs/images/lcd-1.44-menu.png)

*1.44-inch LCD emulator (128×128, shown at 2× scale) with an example IPv4 address.*

## Desktop emulator

From the project directory on Linux, using Python 3.10 or later:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[emulator,build]'
remote-debugger                 # 1.44-inch HAT, 128×128
remote-debugger --hat 1.3        # 1.3-inch HAT, 240×240
remote-debugger --hat 1.3 --ui-scale 1  # Compact UI on the 1.3-inch HAT
```

Use `--ui-scale 1` for the compact UI or `--ui-scale 2` for the large UI on
either backend. This does not change the display resolution or emulator window
size. Without the option, the 1.44-inch HAT uses scale 1 and the 1.3-inch HAT
uses scale 2 by default.

In VS Code, install the **Python** and **Python Debugger** extensions and use
**Python: Select Interpreter** to select the project virtual environment. In
**Run and Debug**, select **Emulator: 1.44-inch HAT**, **Emulator: 1.3-inch HAT**,
or **Emulator: 1.3-inch HAT (1× UI scale)**.
Press **F5** to debug or **Ctrl+F5** to run without debugging.

Close the Luma/Pygame window or press Escape to exit. If Pygame is built from
source, install your distribution's SDL2, SDL2_image, and SDL2_ttf development
packages first so Luma can load its PNG assets and initialize fonts.

Run the local tests with `python -m unittest discover -s tests -v`. The
emulator tests use SDL's dummy display, and the Pi tests mock LCD, SPI, and GPIO.

Run `python scripts/update_screenshot.py` from the project directory with the
emulator environment active to refresh the screenshot without opening a window.

## Button controls

Use **Up/Down** to move the highlight, **Center** to open a submenu, and
**Left** to go back. Right and the three side buttons are not used by the menu.

Focus the emulator window before pressing keys. Both Waveshare HATs use the
same active-low GPIO inputs with pull-ups. Each debounced HAT press is reported
once; holding a button does not repeat it.

| HAT button | Emulator key | GPIO (BCM) |
|---|---|---:|
| Up | Up arrow | 6 |
| Down | Down arrow | 19 |
| Left | Left arrow | 5 |
| Right | Right arrow | 26 |
| D-pad center | Enter | 13 |
| Key 1 | Q | 21 |
| Key 2 | A | 20 |
| Key 3 | Z | 16 |

## UI development

The [UI framework](docs/10-ui-framework.md) separates screen navigation from
containment. `UIManager` owns the stack and presents frames. Each `MenuScreen`
owns a pinned `Title` and a `Button` per row. The menu keeps focus while the
selection moves. Give each row a stable ID and either a fresh screen factory
or an application `Action`; omit both for a placeholder.

For a custom screen, implement `layout`, `paintTo` and `onEvent`. Request
repaint with `invalidate()` or a new layout with `invalidateLayout()`. When
opening an editor, pass the result recipient to `UIManager.push`. Confirmation
delivers a `Direct` event after focus returns; cancellation sends no value.

Workers use `UILoop.post`, not widget methods. Capture the widget's `attachment`
on the UI thread before starting work. For superseding requests, use
`UIManager.requestOperation` and include the returned `Operation` in progress
and result events. Replies for a prior attachment or operation are discarded.

## Build the Python package

With the same virtual environment active, run `bash scripts/package.sh build`.
It writes a platform-independent wheel and source archive to `dist/`. No OS
image is built.

## Install on Raspberry Pi OS Lite

Use official **32-bit Raspberry Pi OS Lite** (Bookworm or newer), with internet
access for apt and Python dependencies. Enable SPI in `sudo raspi-config`
under **Interface Options → SPI**. Reboot after enabling it. Both Waveshare
HATs use SPI0/CE0, with DC on BCM 25, reset on BCM 27, and backlight on BCM 24.

Transfer the built wheel and the project checkout (or extract the built source
archive) to the Pi. From the project or extracted source directory, run the
installer with the path to your wheel and the attached HAT size, for example:

```sh
sudo bash scripts/package.sh install /path/to/remote_debugger-0.1.0-py3-none-any.whl 1.44
```

Use `1.3` for the 1.3-inch HAT. The installer uses a dedicated venv under
`/opt/remote-debugger` and enables a non-root systemd service for the next boot.
It does not start the service or edit boot settings. To start it before the
next boot, run `sudo systemctl start remote-debugger.service`. Use
`sudo systemctl restart remote-debugger.service` to apply a changed HAT choice
to a running service, and `journalctl -u remote-debugger.service` for logs.

The Pi backend and installer have not been verified on physical hardware.