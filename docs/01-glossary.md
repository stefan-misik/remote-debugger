# Glossary

The language of the remote debugger: a handheld device that lets a developer
debug a microcontroller over the network.

## Hardware

**Appliance**:
The Raspberry Pi, display HAT and this project's software, taken as one device.
_Avoid_: Debugger, server, box

**Probe**:
The USB debug adapter that connects the **Appliance** to the **Target**.
_Avoid_: Debugger, programmer, dongle

**Probe Type**:
The kind of **Probe** the user says is attached: ST-Link or CMSIS-DAP.
_Avoid_: Detected probe, interface

**Target**:
The physical microcontroller being debugged or flashed.
_Avoid_: Device, board, chip

**Target Profile**:
The microcontroller family the user selects to describe the **Target**.
_Avoid_: Target (for the setting), MCU type

## Debugging

**GDB Server**:
The endpoint the **Appliance** offers for debugging the **Target**. It can be
running with no client connected.
_Avoid_: Debugger, OpenOCD (for the endpoint)

**Debug Session**:
The period during which a GDB client is connected to the **GDB Server**.
_Avoid_: Connection, GDB Server run
