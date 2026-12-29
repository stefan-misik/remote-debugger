"""Pygame window and keyboard input for local development."""

from collections.abc import Iterator
from contextlib import contextmanager

from . import HAT_SIZES
from .display import LumaDisplay
from .interfaces import Button, Devices, Input


class _Keyboard(Input):
    def __init__(self, pygame):
        self._pygame = pygame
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

    def presses(self) -> Iterator[Button]:
        pygame = self._pygame
        while True:
            event = pygame.event.wait(100)
            if event.type == pygame.QUIT:
                return
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    return
                if event.key in self._keys:
                    yield self._keys[event.key]


@contextmanager
def open_emulator(hat: str) -> Iterator[Devices]:
    import pygame
    from luma.emulator.device import pygame as emulator_display

    width, height = HAT_SIZES[hat]
    try:
        device = emulator_display(width=width, height=height)
        pygame.display.set_caption(f"Remote Debugger — {hat}-inch HAT")
        yield Devices(LumaDisplay(device), _Keyboard(pygame))
    finally:
        pygame.quit()