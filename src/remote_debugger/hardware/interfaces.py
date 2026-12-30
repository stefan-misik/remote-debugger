"""Hardware contracts shared by both backends."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from luma.core.device import device as LumaDevice


class Button(Enum):
    UP = "Up"
    DOWN = "Down"
    LEFT = "Left"
    RIGHT = "Right"
    CENTER = "Center"
    KEY1 = "Key 1"
    KEY2 = "Key 2"
    KEY3 = "Key 3"


class Display(ABC):
    @property
    @abstractmethod
    def device(self) -> LumaDevice:
        """Return the underlying Luma device for drawing."""
        ...


class Input(ABC):
    @abstractmethod
    def poll(self, *, wait: bool, timeout: float | None = None) -> list[Button | None]:
        """Read ready presses in order, waiting at most timeout seconds if given.

        Empty means idle/woken, None marks close.
        """

    @abstractmethod
    def wake(self) -> None:
        """Interrupt a current or impending wait. Safe to call from a worker."""


@dataclass(frozen=True)
class Devices:
    display: Display
    input: Input