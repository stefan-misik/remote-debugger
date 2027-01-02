# Master Plan

Remote debugger for ARM micro-controllers (primarily STM32) that runs on
Raspberry PI Zero W with attached USB probe and Waveshare 1.44 or 1.3 display
hat.


## Documentation

Application planning and decision are documented in `docs/` directory consisting of several markdown files following naming convention: `xx-subject-of-the-document.md`, where `xx` is number as follows:

| Range | Type of Document |
|---|---|
| 00 - 09 | Root specification documentation |
| 10 - 29 | Components |
| 70 - 99 | Implementation decisions |


See the [Glossary](01-glossary.md) for the project's terms.


## Goals and Scope

Goal is to have an remote debugger with some configuration UI provided via LCD
hat with control buttons. The debugger allows to configure the probe and
attached MCU type via its menus. Then user connects to Wifi or creates a Wifi
access point via the menus. When everything is setup, user can start the GDB
server to which will user connect from his PC's GDB.

Bonus feature is to allow flashing binaries located on SD Card via menu controls.

Extra Bonus feature Web Interface that makes it possible to control the device
similar fashion as the main UI on the display hat with addition of firmware to
be deployed upload.

All of these features, including both bonus features, are in scope.


## Basic Structure

Need to have following hardware
 * Raspberry PI Zero W
 * LCD hat for UI:
   * Waveshare 1.44inch LCD Hat
   * Waveshare 1.3inch IPS LCD Hat
 * USB debug probe:
   * ST-Link V2/V3/V3 Minie
   * CMSIS-DAP compatible probe

### Hardware Integration

 * Target connection: SWD only
 * Display, button, GPIO, and SPI wiring for each hat: TBD
 * Target power: the user's responsibility. The Appliance never promises to
   power the Target, and reports missing target voltage where the Probe can
   measure it.
 * Appliance power supply and USB power requirements: TBD
 * Reference setup: Raspberry Pi Zero W, 1.44inch HAT, ST-Link V2 and an STM32F4
   board over SWD. Other listed hardware is expected to work until tested.
 

## Tech Stack

| Component | Tool/Library |
|---|---|
| Main app | Python application |
| App lifetime | systemd unit that auto-starts the application on Raspberry Pi OS |
| UI | luma.lcd + RPi.GPIO (buttons) |
| Probe control | OpenOCD |
| Web interface | NiceGUI |
| Network control | NetworkManager |
| Development | venv environment with luma.emulator and PC keyboard for input |
| OS Image | Official 32-bit Raspberry Pi OS Lite (Trixie); Nix-based image is a possible future option |

### Software Architecture

 * Components: one controller owns the state and runs operations one at a time.
   The LCD and the [web interface](71-web-interface-in-process.md) both show its
   state and can be used at the same time.
 * Data flow: PC GDB → SSH tunnel → OpenOCD on loopback → Probe → Target
 * OpenOCD is a child process of the application, with at most one running. It
   stops when the application stops.
 * Configuration: a YAML file, loaded from `/etc` unless a command-line switch
   names another. It sets the HAT size, UI scale, service ports and firmware
   folders, and the application only reads it. An invalid file stops startup.
 * Settings kept across reboots: Probe Type, Target Profile, network mode, access
   point name, last flash address, and whether the web interface is enabled.
   The debug speed and connect-under-reset choices are kept too. The GDB Server
   always starts off. No setting is both in the configuration file and here.
 * Dependencies, versions, and platform constraints: TBD


## Remote Debugging

 * Network connectivity and discovery: TBD
 * Client connection: GDB remote protocol through an
   [SSH tunnel](70-ssh-tunnel-remote-access.md). The default ports are 3333 for
   GDB and 8080 for the web interface. The LCD shows the hostname, IP address and
   port.
 * Debug speed: configurable from the menu.
 * Probe selection: the user picks the Probe Type, ST-Link or CMSIS-DAP. There is
   no automatic detection.
 * Target configuration: the user picks the Target Profile manually. There is no
   automatic detection.
 * The GDB Server keeps running when a client disconnects, until the user stops
   it. It accepts one client at a time.
 * Supported target families: a curated list of the STM32 families in stock
   OpenOCD 0.12.0 (F0–F4, F7, G0, G4, H7, L0, L1, L4, L5, U5, WB, WL).
   Raspberry Pi OS ships a later OpenOCD snapshot that differs from 0.12.0, for
   example in how it selects an ST-Link's transport. Keep both working. The
   snapshot also supports C0, U0 and WBA, which are not on the list yet.


## Security

 * Trust model: the network is not trusted. All remote access uses an
   [SSH tunnel](70-ssh-tunnel-remote-access.md).
 * SSH account: the normal account created in Raspberry Pi Imager. The
   application does not manage SSH keys or passwords.
 * Access point password: generated at the first start and masked, with an action to show
   it on the LCD. Wi-Fi passwords can never be shown.
 * Network exposure: the GDB Server and web interface listen only on loopback.
   OpenOCD's telnet and Tcl ports are disabled, and it runs as a non-root user.


## User Interface

The LCD framework is the View in MVC. It manages a stack of widget trees for
presentation and local interaction. Only the top screen renders and receives
button input. The application/controller owns the model and device operations,
supplies data to widgets through the UI loop, and handles application actions.
Widgets can return values to an explicit recipient; a widget's parent is its
container, not the previous screen. See the [UI Framework](10-ui-framework.md)
for navigation, menus, and value editors.

 * Display layouts and supported resolutions: TBD
 * Button controls and navigation: TBD
 * The status strip also shows when a GDB client is connected.
 * Other status indicators, errors, and recovery actions: TBD
 * Emulator behavior and differences from hardware: TBD


## Menu Structure

Proposed top-level menu:

 * **Status** — network mode and IP address, selected probe and target, and
   GDB server state.
 * **Debugger**
   * Select probe — ST-Link or CMSIS-DAP.
   * Select MCU/target (the Target Profile).
   * Set debug speed — default, or a value in kHz.
   * Connect under reset — off by default; needs the Probe's reset wire.
   * Start or stop the GDB server.
   * Show connection details — hostname, IP address and port.
 * **Network**
   * Wi-Fi — scan, connect, enter password, or forget a network.
   * Access point — configure name and password, show the password, or start and
     stop it.
   * Show connection status.
 * **Flash from SD** (bonus)
   * Select binary or an Intel HEX file and target.
   * Enter flash address (only for non-Intel HEX files).
   * Confirm and flash; show progress or errors.
 * **Web interface** (extra bonus)
   * Enable or disable.
   * Show access address and status.
 * **Device**
   * Diagnostics.
   * Restart or shut down.

Starting the debugger should report missing configuration or connection
errors. Passwords should be masked. The GDB and web services are reached only
through an SSH tunnel.

Flash from SD lists firmware from two folders together: one on the card's boot
partition, which any PC can write, and one for web uploads. Flashing is refused
during a Debug Session. If the GDB Server is running without a client, it stops
for flashing and then starts again. Flashing always verifies, then resets and runs
the Target. Read-protected Targets give an error and are never unlocked.

Changes to the probe, target or speed apply when the GDB Server next starts.

The web interface has its own pages for each feature rather than a copy of the
LCD. It can do everything the LCD can and has no login of its own. It warns
before actions that cut the user's connection. Uploads are BIN or HEX files of up
to 16 MB, and only uploads can be replaced or deleted there.

Diagnostics show the application and OpenOCD versions, CPU temperature, free
memory, low-voltage warnings, the last target voltage and the last error.


## Configuration and Deployment

 * Raspberry Pi OS installation and initial provisioning: TBD
 * Nix-based image: out of scope for now
 * Permissions: the non-root service gets only the polkit rights to manage
   Wi-Fi, restart and shut down. NetworkManager stores the Wi-Fi passwords.
 * The systemd service starts after NetworkManager and restarts after a failure,
   but not after a configuration error.
 * Updates: run the installer again with a new package. It keeps the
   configuration and settings. There are no automatic updates.


## Operations and Reliability

 * Logging: the system log, including OpenOCD's full output
 * Wi-Fi and the access point are exclusive modes, and the last one is restored at
   boot. If known Wi-Fi is unavailable, show "No IP"; never start the access point
   automatically. Switching asks for confirmation during a Debug Session.
 * If OpenOCD exits or the Probe is lost, show a short error and wait for the user
   to start again. The full output goes to the system log.
 * Behavior when the display is unavailable: TBD
 * Service restart, session cleanup, and recovery: TBD
 * Performance on the Pi Zero W: the web page must open within 60 seconds of
   enabling it, and the LCD must stay responsive meanwhile.


## Development and Testing

See [Testing](11-testing.md) for the commands and the hardware checklist.

 * Test locally with the emulator where possible, and otherwise with QEMU.
   QEMU's STM32 machines have no SWD port, so OpenOCD cannot attach to them.
 * Debugging: a stand-in `openocd` backed by QEMU's STM32F4 machine, with real GDB
   through a real SSH tunnel.
 * Wi-Fi and access point: a virtual machine with simulated radios. Installer: a
   32-bit ARM container.
 * Probe, flashing, LCD and GPIO: a checklist run on the reference setup. Until it
   passes, features are marked "not verified on hardware".
 * CI checks and release verification: TBD


## Milestones and Acceptance Criteria

 * MVP milestones and dependencies: TBD
 * Acceptance: the [hardware checklist](11-testing.md#hardware-checklist) passes
   on the reference setup
 * Later milestones and release criteria: TBD


## Risks and Open Questions

 * Hardware compatibility and availability: TBD
 * Resource limits and performance: TBD
 * Other unresolved decisions and mitigation plans: TBD