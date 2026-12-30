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

 * Target connection and supported debug interfaces (for example, SWD): TBD
 * Display, button, GPIO, and SPI wiring for each hat: TBD
 * Power supply, target voltage, and USB power requirements: TBD
 * Supported hardware combinations and known constraints: TBD
 

## Tech Stack

| Component | Tool/Library |
|---|---|
| Main app | Python application |
| App lifetime | systemd unit that auto-starts the application on Raspberry Pi OS |
| UI | luma.lcd + RPi.GPIO (buttons) |
| Probe control | OpenOCD |
| Development | venv environment with luma.emulator and PC keyboard for input |
| OS Image | Official 32-bit Raspberry Pi OS Lite; Nix-based image is a possible future option |

### Software Architecture

 * Components and responsibilities: TBD
 * Data flow between the remote client, OpenOCD, probe, and target: TBD
 * Configuration and state storage: TBD
 * Dependencies, versions, and platform constraints: TBD


## Remote Debugging

 * Network connectivity and discovery: TBD
 * Client connection protocol, address, and ports: TBD
 * Probe selection and target configuration: TBD
 * Debug session startup, shutdown, and concurrent-client behavior: TBD
 * Supported target families and OpenOCD configuration files: TBD


## Security

 * Trust model and intended network environment: TBD
 * Authentication, authorization, and remote access protection: TBD
 * Network exposure and firewall policy for debugging services: TBD
 * Secrets management and software update policy: TBD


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
 * Status indicators, errors, and recovery actions: TBD
 * Emulator behavior and differences from hardware: TBD


## Menu Structure

Proposed top-level menu:

 * **Status** — network mode and IP address, selected probe and target, and
   GDB server state.
 * **Debugger**
   * Select probe — ST-Link, CMSIS-DAP, or a detected probe.
   * Select MCU/target.
   * Start or stop the GDB server.
   * Show connection details — IP address and port.
 * **Network**
   * Wi-Fi — scan, connect, enter password, or forget a network.
   * Access point — configure name and password, or start and stop it.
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
errors. Passwords should be masked. The security approach for exposing the
GDB and web services remains to be determined.


## Configuration and Deployment

 * Application, probe, target, display, and network settings: TBD
 * Raspberry Pi OS installation and initial provisioning: TBD
 * Nix-based image as a possible future option: TBD
 * Systemd service dependencies, permissions, and startup behavior: TBD
 * Updates, rollback, and persistent configuration: TBD


## Operations and Reliability

 * Logging and diagnostics: TBD
 * Behavior when the network, probe, target, or display is unavailable: TBD
 * Service restart, session cleanup, and recovery: TBD
 * Performance and resource constraints on the Pi Zero W: TBD


## Development and Testing

 * Development environment and emulator setup: TBD
 * Unit, integration, and end-to-end testing: TBD
 * Hardware test matrix for displays, probes, and targets: TBD
 * CI checks and release verification: TBD


## Milestones and Acceptance Criteria

 * MVP milestones and dependencies: TBD
 * Acceptance criteria for a successful remote debugging session: TBD
 * Later milestones and release criteria: TBD


## Risks and Open Questions

 * Hardware compatibility and availability: TBD
 * Network security and remote access approach: TBD
 * Resource limits and performance: TBD
 * Other unresolved decisions and mitigation plans: TBD