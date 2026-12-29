"""Pass-through wrapper for a concrete Luma device."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .interfaces import Display

if TYPE_CHECKING:
    from luma.core.device import device as LumaDevice


class LumaDisplay(Display):
    def __init__(self, device: LumaDevice):
        self._device = device

    @property
    def device(self) -> LumaDevice:
        return self._device