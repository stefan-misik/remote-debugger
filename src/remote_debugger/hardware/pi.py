"""SPI LCDs and GPIO buttons for both Waveshare HATs."""

import signal
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from importlib import import_module
from threading import Event
from time import monotonic_ns

from . import HAT_SIZES
from .display import LumaDisplay
from .interfaces import Button, Devices, Input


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


class _GpioButtons(Input):
    def __init__(self, gpio):
        self._gpio = gpio
        self._wake = Event()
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

    def wake(self) -> None:
        self._wake.set()

    def poll(self, *, wait: bool, timeout: float | None = None) -> list[Button | None]:
        if wait:
            self._wake.wait(POLL_INTERVAL if timeout is None else min(POLL_INTERVAL, timeout))
        self._wake.clear()
        return self.read()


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


def create_lcd(hat: str):
    from luma.core.interface.serial import spi
    from luma.lcd.device import st7735, st7789

    width, height = HAT_SIZES[hat]
    serial = spi(
        port=0, device=0, gpio_DC=25, gpio_RST=27, spi_mode=0,
        bus_speed_hz=16_000_000, reset_hold_time=0.1, reset_release_time=0.1,
    )
    if hat == "1.44":
        return st7735(
            serial, width=width, height=height, gpio_LIGHT=24,
            h_offset=2, v_offset=1, bgr=True,
        )
    return st7789(serial, width=width, height=height, gpio_LIGHT=24, rotate=3)


@contextmanager
def open_pi(hat: str) -> Iterator[Devices]:
    previous_handler = signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        # Luma registers display cleanup at process exit.
        display = LumaDisplay(create_lcd(hat))
        with gpio_buttons() as buttons:
            yield Devices(display, buttons)
    finally:
        signal.signal(signal.SIGTERM, previous_handler)