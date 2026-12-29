"""Show a shared greeting in the desktop emulator or on a Pi LCD HAT."""

import argparse
from typing import TYPE_CHECKING

from .hardware import HATS, open_devices
from .hardware.interfaces import Display, Input

if TYPE_CHECKING:
    from luma.core.device import device as LumaDevice


def _render(device: LumaDevice, lines: tuple[str, ...]) -> None:
    from luma.core.render import canvas

    with canvas(device) as draw:
        for index, message in enumerate(lines):
            left, top, right, bottom = draw.textbbox((0, 0), message)
            x = (device.width - (right - left)) // 2 - left
            y = (device.height - (bottom - top)) // 2 - top + 20 * index
            draw.text((x, y), message, fill="white")


def run(display: Display, buttons: Input) -> None:
    device = display.device
    greeting = "Hello, world!"
    _render(device, (greeting,))
    for button in buttons.presses():
        _render(device, (greeting, f"Last: {button.value}"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("emulator", "pi"), default="emulator")
    parser.add_argument("--hat", choices=HATS, help="Waveshare HAT size in inches")
    args = parser.parse_args(argv)
    if args.backend == "pi" and args.hat is None:
        parser.error("--backend pi requires --hat")

    try:
        with open_devices(args.backend, args.hat or "1.44") as devices:
            run(devices.display, devices.input)
    except KeyboardInterrupt:
        pass
    except ImportError as error:
        parser.exit(1, f"{parser.prog}: {error}. Install the '{args.backend}' extra.\n")


if __name__ == "__main__":
    main()