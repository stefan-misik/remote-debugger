# Remote access only through SSH tunnels

The GDB protocol has no authentication, and a GDB client can also send commands
to OpenOCD. An open port would let anyone on the network read, change or
reflash the Target. All remote access, including the GDB Server and the web
interface, therefore goes through an SSH tunnel. These services listen only on
the Appliance's loopback interface, and SSH provides authentication and
encryption.

## Considered Options

- **Open the GDB port on a trusted network:** simplest for the user, but relies
  on every network being trusted.
- **Allow access only through the Appliance's own access point:** limits who
  can connect, but rules out use over an existing network.

## Consequences

- Users need SSH access to the Appliance before they can debug, and the tunnel
  is an extra step in every GDB setup.
- The web interface needs the same tunnel, so a phone or PC browser cannot open
  it directly.
