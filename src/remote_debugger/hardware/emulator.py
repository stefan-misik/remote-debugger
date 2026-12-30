"""Pygame window and keyboard input for local development."""

from collections.abc import Iterator
from contextlib import contextmanager
from math import ceil

from . import HAT_SIZES
from .display import LumaDisplay
from .interfaces import Button, Devices, Input


class _Keyboard(Input):
    def __init__(self, pygame):
        self._pygame = pygame
        self._wake_event = pygame.event.custom_type()
        self._keys = {
            pygame.K_UP: Button.UP,
            pygame.K_DOWN: Button.DOWN,
            pygame.K_LEFT: Button.LEFT,
            pygame.K_RIGHT: Button.RIGHT,
            pygame.K_RETURN: Button.CENTER,
            pygame.K_q: Button.KEY1,
            pygame.K_a: Button.KEY2,
            pygame.K_z: Button.KEY3,
        }

    def wake(self) -> None:
        self._pygame.event.post(self._pygame.event.Event(self._wake_event))

    def poll(self, *, wait: bool, timeout: float | None = None) -> list[Button | None]:
        pygame = self._pygame
        # Pygame treats a zero-millisecond timeout as an indefinite wait.
        milliseconds = 100 if timeout is None else ceil(min(0.1, timeout) * 1000)
        events = [pygame.event.wait(milliseconds)] if wait and milliseconds > 0 else []
        events.extend(pygame.event.get())
        presses = []
        for event in events:
            if event.type == pygame.QUIT or (event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE):
                presses.append(None)
                break
            if event.type == pygame.KEYDOWN and event.key in self._keys:
                presses.append(self._keys[event.key])
        return presses


@contextmanager
def open_emulator(hat: str) -> Iterator[Devices]:
    import pygame
    from luma.emulator.device import pygame as emulator_display

    class Window(emulator_display):
        def _abort(self):
            # Let the input loop process Escape/QUIT in order, not during display().
            return False

    width, height = HAT_SIZES[hat]
    try:
        device = Window(width=width, height=height)
        pygame.display.set_caption(f"Remote Debugger — {hat}-inch HAT")
        yield Devices(LumaDisplay(device), _Keyboard(pygame))
    finally:
        pygame.quit()