"""Show the remote debugger menu in the emulator or on a Pi LCD HAT."""

import argparse
from typing import TYPE_CHECKING

from .hardware import HATS, open_devices
from .hardware.interfaces import Display, Input
from .menu import MenuNavigation, MenuView

if TYPE_CHECKING:
    from luma.core.device import device as LumaDevice


_HEADER = 22
_ROW = 17
_FOOTER = 17


def _render(device: LumaDevice, view: MenuView, visible_rows: int) -> None:
    from luma.core.render import canvas

    width, height = device.size
    with canvas(device) as draw:
        def text(x, y, label, max_width, fill="white"):
            if draw.textlength(label) > max_width:
                while label and draw.textlength(label + "...") > max_width:
                    label = label[:-1]
                label += "..."
            left, top, _, _ = draw.textbbox((0, 0), label)
            draw.text((x - left, y - top), label, fill=fill)

        text(5, 6, view.menu.label, width - 10)
        draw.line((4, _HEADER - 3, width - 5, _HEADER - 3), fill="white")
        stop = min(view.first_visible + visible_rows, len(view.menu.children))
        for index in range(view.first_visible, stop):
            item = view.menu.children[index]
            y = _HEADER + (index - view.first_visible) * _ROW
            selected = index == view.selected
            if selected:
                draw.rectangle((4, y, width - 5, y + _ROW - 2), fill="white")
            foreground = "black" if selected else "white"
            text(8, y + 3, item.label, width - (26 if item.children else 16), foreground)
            if item.children:
                text(width - 14, y + 3, ">", 8, foreground)

        if view.first_visible or stop < len(view.menu.children):
            above = "^ " if view.first_visible else ""
            below = " v" if stop < len(view.menu.children) else ""
            text(5, height - 12, f"{above}{view.selected + 1}/{len(view.menu.children)}{below}", width - 10)


def run(display: Display, buttons: Input) -> None:
    device = display.device
    navigation = MenuNavigation(max(1, (device.height - _HEADER - _FOOTER) // _ROW))
    _render(device, navigation.view, navigation.visible_rows)
    for button in buttons.presses():
        if navigation.handle(button):
            _render(device, navigation.view, navigation.visible_rows)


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