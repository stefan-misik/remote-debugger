"""Button events shared by the emulator and both Waveshare LCD HATs."""

from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
from importlib import import_module
from time import monotonic_ns


class Button(Enum):
    UP = "Up"
    DOWN = "Down"
    LEFT = "Left"
    RIGHT = "Right"
    CENTER = "Center"
    KEY1 = "Key 1"
    KEY2 = "Key 2"
    KEY3 = "Key 3"


BUTTON_PINS = {
    Button.UP: 6,
    Button.DOWN: 19,
    Button.LEFT: 5,
    Button.RIGHT: 26,
    Button.CENTER: 13,
    Button.KEY1: 21,
    Button.KEY2: 20,
    Button.KEY3: 16,
}
POLL_INTERVAL = 0.01
DEBOUNCE_NS = 30_000_000


@dataclass
class _ButtonState:
    raw: bool
    stable: bool
    changed_at: int = 0


class _GpioButtons:
    def __init__(self, gpio):
        self._gpio = gpio
        self._states = {}
        for button, pin in BUTTON_PINS.items():
            pressed = gpio.input(pin) == gpio.LOW
            self._states[button] = _ButtonState(pressed, pressed)

    def read(self):
        """Return newly pressed buttons, ignoring bounce and held buttons."""
        now = monotonic_ns()
        presses = []
        for button, pin in BUTTON_PINS.items():
            state = self._states[button]
            pressed = self._gpio.input(pin) == self._gpio.LOW
            if pressed != state.raw:
                state.raw = pressed
                state.changed_at = now
            elif pressed != state.stable and now - state.changed_at >= DEBOUNCE_NS:
                state.stable = pressed
                if pressed:
                    presses.append(button)
        return presses


@contextmanager
def gpio_buttons():
    """Open the HAT inputs without importing GPIO on the desktop."""
    gpio = import_module("RPi.GPIO")
    configured = []
    try:
        gpio.setmode(gpio.BCM)
        for pin in BUTTON_PINS.values():
            gpio.setup(pin, gpio.IN, pull_up_down=gpio.PUD_UP)
            configured.append(pin)
        yield _GpioButtons(gpio)
    finally:
        if configured:
            gpio.cleanup(configured)