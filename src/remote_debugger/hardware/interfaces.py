"""Hardware contracts shared by both backends."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator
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
    def presses(self) -> Iterator[Button]:
        """Yield button presses in order, waiting for input until closing."""
        ...


@dataclass(frozen=True)
class Devices:
    display: Display
    input: Input