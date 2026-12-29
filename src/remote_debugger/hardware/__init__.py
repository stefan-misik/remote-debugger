"""Select an input and display backend without loading the other backend."""

from contextlib import AbstractContextManager

from .interfaces import Devices

HAT_SIZES = {"1.44": (128, 128), "1.3": (240, 240)}
HATS = tuple(HAT_SIZES)


def open_devices(backend: str, hat: str) -> AbstractContextManager[Devices]:
    if backend == "emulator":
        from .emulator import open_emulator

        return open_emulator(hat)
    if backend == "pi":
        from .pi import open_pi

        return open_pi(hat)
    raise ValueError(f"Unknown backend: {backend}")