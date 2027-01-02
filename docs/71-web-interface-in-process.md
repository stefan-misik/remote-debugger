# The web interface runs inside the application

The web interface uses NiceGUI, a large framework for a Pi Zero W, and shares a
process with the LCD. Both show the same state and only one operation may run at
a time, so sharing one controller avoids a second protocol between two
processes. NiceGUI is loaded only when the web interface is enabled.

## Considered Options

- **A separate process:** isolates the LCD from web failures and returns the
  memory when disabled, but needs its own link to the controller.
- **A live copy of the LCD in the browser:** much lighter and always complete,
  but typing would be as slow as on the device.

## Consequences

- Disabling the web interface closes its port, but its memory is returned only
  when the application restarts.
- If the page takes more than 60 seconds to open on a Pi Zero W, or the LCD
  becomes unresponsive, reconsider the separate process.
