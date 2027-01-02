# Remote Debugger using RPi Zero

Remote debugger for ARM micro-controllers (primarily STM32) that runs on
Raspberry PI Zero W with attached USB probe and Waveshare 1.44 or 1.3 display hat.

Choose the probe and target on the LCD, start the GDB server, and debug from your
PC over Wi-Fi. The device can also run its own Wi-Fi access point, flash `.bin`
and `.hex` files from its SD card, and offer a web interface.

> **Not verified on hardware yet.** Everything is tested with emulators and
> simulated radios only. The [hardware checklist](docs/11-testing.md#hardware-checklist)
> lists what still needs a real Pi, probe and target.

![Main menu with the status strip and title on the emulated 1.44-inch LCD](docs/images/lcd-1.44-menu.png)

*1.44-inch LCD emulator (128×128, shown at 2× scale) with an example IPv4 address.*

## Debug from your PC

1. On the LCD, open **Debugger** and set **Probe** and **Target**.
2. Select **Start GDB server**. The screen then shows the address and port.
3. On the PC, open an SSH tunnel with the account you created for the Pi, and
   leave it running:

   ```sh
   ssh -N -L 3333:localhost:3333 USER@HOSTNAME.local
   ```

4. In another terminal, connect GDB through the tunnel:

   ```sh
   arm-none-eabi-gdb firmware.elf -ex 'target extended-remote localhost:3333'
   ```

   Then use GDB as usual, for example `load`, `break main` and `continue`.

The GDB server and the web interface listen only on the device itself, so the
[SSH tunnel is always needed](docs/70-ssh-tunnel-remote-access.md). The server
keeps running when GDB disconnects, accepts one GDB at a time, and is always off
after a reboot. If the probe is lost, the LCD shows an error; fix the cause and
start the server again.

Supported probes are ST-Link and CMSIS-DAP, over SWD. Supported targets are the
STM32 families in OpenOCD 0.12.0: F0, F1, F2, F3, F4, F7, G0, G4, H7, L0, L1, L4,
L5, U5, WB and WL. The target needs its own power supply.

If a target does not connect, try a lower **Speed**, or turn on **Under reset** if
its program disables SWD or sleeps. The latter needs the probe's reset wire.

## Flash from the SD card

Copy `.bin` or `.hex` files into the `remote-debugger` folder on the card's boot
partition, which any PC can open. You can also upload them on the web interface.
Then open **Flash from SD**, choose the file, check the target and, for a BIN
file, the address, and select **Flash now**. The device verifies the result and
starts the program. Read-protected chips are refused, never unlocked.

## Web interface

Enable it under **Web interface** on the LCD; the first start can take a minute.
Open a tunnel to its port, then browse to <http://localhost:8080>:

```sh
ssh -N -L 8080:localhost:8080 USER@HOSTNAME.local
```

It has no login of its own: anyone with SSH access to the device can use it.

## Network

**Network → Wi-Fi** scans for networks and remembers the ones you join. **Network
→ Access point** starts the device's own network; **Show password** displays its
password. Only one of the two can run at a time, and switching cuts open tunnels.
The last choice returns after a reboot.

## Desktop emulator

From the project directory on Linux, using Python 3.11 or later:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[emulator,web,build]'
remote-debugger                 # 1.44-inch HAT, 128×128
remote-debugger --hat 1.3        # 1.3-inch HAT, 240×240
remote-debugger --hat 1.3 --ui-scale 1  # Compact UI on the 1.3-inch HAT
```

Use `--ui-scale 1` for the compact UI or `--ui-scale 2` for the large UI on
either backend. This does not change the display resolution or emulator window
size. Without the option, the 1.44-inch HAT uses scale 1 and the 1.3-inch HAT
uses scale 2 by default.

The emulator simulates Wi-Fi, the access point, restarting and shutting down, so
it never changes your PC. OpenOCD and the web interface are real. Settings and
uploads go to `~/.local/state/remote-debugger`; use `--state-dir` to change that.

In VS Code, install the **Python** and **Python Debugger** extensions and use
**Python: Select Interpreter** to select the project virtual environment. In
**Run and Debug**, select **Emulator: 1.44-inch HAT**, **Emulator: 1.3-inch HAT**,
or **Emulator: 1.3-inch HAT (1× UI scale)**.
Press **F5** to debug or **Ctrl+F5** to run without debugging.

Close the Luma/Pygame window or press Escape to exit. If Pygame is built from
source, install your distribution's SDL2, SDL2_image, and SDL2_ttf development
packages first so Luma can load its PNG assets and initialize fonts.

Run the tests with `bash scripts/run_tests.sh`. See [Testing](docs/11-testing.md)
for the integration tests, which use real GDB, SSH and NetworkManager.

Run `python scripts/update_screenshot.py` from the project directory with the
emulator environment active to refresh the screenshot without opening a window.

## Button controls

Use **Up/Down** to move the highlight, **Center** to select, and **Left** to go
back. Editors and questions show their extra keys at the bottom of the screen.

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

Use official **32-bit Raspberry Pi OS Lite** (Trixie), with internet
access for apt and Python dependencies. Enable SPI in `sudo raspi-config`
under **Interface Options → SPI**. Reboot after enabling it. Both Waveshare
HATs use SPI0/CE0, with DC on BCM 25, reset on BCM 27, and backlight on BCM 24.

Transfer the built wheel and the project checkout (or extract the built source
archive) to the Pi. From the project or extracted source directory, run the
installer with the path to your wheel and the attached HAT size, for example:

```sh
sudo bash scripts/package.sh install /path/to/remote_debugger-0.2.0-py3-none-any.whl 1.44
```

Use `1.3` for the 1.3-inch HAT. The installer adds OpenOCD, a dedicated venv under
`/opt/remote-debugger`, and a non-root systemd service for the next boot. That
service may manage Wi-Fi, restart and shut down the Pi, and nothing else. To start
it before the next boot, run `sudo systemctl start remote-debugger.service`.

To update, run the same command with a newer wheel; the HAT size is optional then.
Your configuration and settings stay as they are.

## Configuration

The HAT size, UI scale, ports and firmware folders are in
`/etc/remote-debugger/config.yaml`; see the comments in
[the installed file](deploy/config.yaml). Use `--config FILE` to load another one.
Apply changes with `sudo systemctl restart remote-debugger.service`. If the file
has an error, the service does not start and logs the reason.

Logs, including OpenOCD's full output, are in
`journalctl -u remote-debugger.service`.
