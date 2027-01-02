# Testing

Nothing here replaces the [hardware checklist](#hardware-checklist). Until it
passes, treat the Probe, flashing, LCD and GPIO as **not verified on hardware**.

| What | How | Real parts |
|---|---|---|
| Logic, LCD menus, OpenOCD command lines | Unit tests | OpenOCD's configuration scripts, if installed |
| A Debug Session | `test_gdb_session.py` | GDB, SSH, QEMU's STM32F4 |
| Wi-Fi and the access point | `check_network.py` | NetworkManager and polkit, with simulated radios |
| The web interface | `check_web.py` | NiceGUI and Chromium |
| The installer | Raspberry Pi OS in a container | apt, pip and systemd on ARMv6 |

## Unit tests

With the [development environment](../README.md#desktop-emulator) set up:

```sh
bash scripts/run_tests.sh
```

It runs all test files at the same time. Without NiceGUI, the web server test is
skipped; without OpenOCD, so are the checks of its scripts.
[`fake_openocd.py`](../tests/fake_openocd.py) stands in for OpenOCD where a test
needs a Probe. It prints OpenOCD's own messages and can imitate common failures.

## A Debug Session

Needs `sshd`, `qemu-system-arm` and the `arm-none-eabi` GCC and GDB. It uses a
temporary SSH server and keys on loopback:

```sh
PYTHONPATH=src python tests/integration/test_gdb_session.py
```

QEMU's STM32 machines have no debug port, so OpenOCD cannot attach to them. The
stand-in passes GDB on to QEMU's own GDB server instead. This covers everything
from GDB to the GDB Server's port, but not OpenOCD, the Probe or the Target.

## Wi-Fi and the access point

This takes over the machine's Wi-Fi, so it refuses to run outside a virtual
machine. Use a disposable Debian Trixie VM with `network-manager`, `polkitd`,
`hostapd`, `dnsmasq-base`, `iw` and `wireless-regdb`:

```sh
sudo python3 tests/integration/check_network.py
```

Linux's `mac80211_hwsim` module provides three radios: the Appliance, a home
router, and a laptop that joins the access point.

## The web interface

Needs the `web` extra, `selenium`, Chromium and its driver. It clicks through
every page and saves screenshots:

```sh
python tests/integration/check_web.py /tmp/screenshots
```

## The installer

There is no script for this yet. Import the root partition of the official
Raspberry Pi OS Lite image into Podman and run it with `QEMU_CPU=arm1176`, which
needs `qemu-user-static` and its binfmt rules. The container has no
`/proc/device-tree/model`, so point a copy of the installer at a stand-in file.

Also run `tests/test_openocd.py` there. Raspberry Pi OS ships a later OpenOCD
snapshot than Debian, and the two accept different ST-Link options. systemd units
do not run under this emulation; check the service in the Wi-Fi VM instead.

## Hardware checklist

Use the reference setup: a Raspberry Pi Zero W, the 1.44-inch HAT, an ST-Link V2
and an STM32F4 board connected over SWD. Repeat the display and probe steps for
other hardware before listing it as tested.

### Installation and display

- [ ] The installer finishes on a fresh Raspberry Pi OS Lite (Trixie, 32-bit).
- [ ] After a reboot, the menu appears and all eight buttons work.
- [ ] `systemctl status remote-debugger` shows no errors after an hour.

### Debugging

- [ ] Starting the GDB Server shows the target voltage in **Diagnostics**.
- [ ] From the PC, GDB connects through the SSH tunnel, loads a program, stops at
      a breakpoint and steps. The LCD shows that GDB is connected.
- [ ] After GDB disconnects, a new GDB can connect. A second one at the same time
      is refused.
- [ ] Unplugging the Probe shows **Probe disconnected** within a few seconds.
- [ ] Starting without a Probe, and with an unpowered Target, each show a clear
      error.
- [ ] A custom debug speed works, and the OpenOCD log shows it.
- [ ] **Connect under reset** attaches to a program that disables SWD.

### Flashing

- [ ] A BIN and a HEX file flash, verify and run.
- [ ] With the GDB Server running but idle, flashing works and the server returns.
- [ ] A read-protected chip gives an error and stays protected.

### Network

- [ ] Joining Wi-Fi from the LCD works, and a wrong password is reported.
- [ ] A phone or PC joins the access point with the password shown on the LCD, and
      an SSH tunnel works over it.
- [ ] Each network mode returns after a reboot.

### Web interface

- [ ] The page opens within 60 seconds of enabling it. Record the time.
- [ ] The LCD stays responsive while the web interface starts and is used.
- [ ] Free memory in **Diagnostics** stays above 100 MB with the page open.

### Device

- [ ] **Restart** and **Shut down** work from the LCD.
- [ ] A weak power supply shows a low-voltage warning in **Diagnostics**.
