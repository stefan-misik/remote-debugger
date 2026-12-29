"""Reusable list screen and the device's default menu tree."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from ..hardware.interfaces import Button, Display
from .drawing import HEADER, header, text
from .icons import ICON_SIZE, Icon, draw_icon
from .stack import Emission, Response, Screen

_ROW = 17
_FOOTER = 17


@dataclass(frozen=True)
class MenuItem:
    id: str
    label: str
    open_screen: Callable[[], Screen] | None = None
    emit: Emission | None = None
    icon: Icon | None = None

    def __post_init__(self):
        if self.open_screen is not None and self.emit is not None:
            raise ValueError("An item can open a screen or emit an event, not both")


class MenuScreen(Screen):
    def __init__(self, title: str, items: Iterable[MenuItem], *, scrollbar: bool = True):
        self.title = title
        self.items = tuple(items)
        if len({item.id for item in self.items}) != len(self.items):
            raise ValueError("Menu item IDs must be unique within a menu")
        self._label_x = 8 + (ICON_SIZE + 3 if any(item.icon is not None for item in self.items) else 0)
        self.scrollbar = scrollbar
        self.selected = 0
        self.first_visible = 0
        self.visible_rows = 1

    def _follow_selection(self) -> None:
        first = max(self.first_visible, self.selected - self.visible_rows + 1)
        self.first_visible = min(first, self.selected, max(0, len(self.items) - self.visible_rows))

    def on_button(self, button: Button) -> Response:
        if button == Button.LEFT:
            return Response(pop=True)
        if not self.items:
            return Response()
        if button == Button.CENTER:
            item = self.items[self.selected]
            if item.open_screen is not None:
                return Response(push=item.open_screen())
            return Response(emit=item.emit)
        if button in (Button.UP, Button.DOWN):
            step = 1 if button == Button.DOWN else -1
            old = self.selected
            self.selected = min(max(old + step, 0), len(self.items) - 1)
            self._follow_selection()
            return Response(changed=old != self.selected)
        return Response()

    def render(self, display: Display) -> None:
        from luma.core.render import canvas

        device = display.device
        width, height = device.size
        self.visible_rows = max(1, (height - HEADER - _FOOTER) // _ROW)
        self._follow_selection()
        total = len(self.items)
        stop = min(self.first_visible + self.visible_rows, total)
        show_scrollbar = self.scrollbar and total > self.visible_rows
        right = width - (11 if show_scrollbar else 5)
        with canvas(device) as draw:
            header(draw, width, self.title)
            if not total:
                text(draw, 8, HEADER + 3, "No items", width - 16)
            for index in range(self.first_visible, stop):
                item = self.items[index]
                y = HEADER + (index - self.first_visible) * _ROW
                selected = index == self.selected
                if selected:
                    draw.rectangle((4, y, right, y + _ROW - 2), fill="white")
                foreground = "black" if selected else "white"
                arrow = item.open_screen is not None
                if item.icon is not None:
                    draw_icon(draw, 8, y + (_ROW - ICON_SIZE) // 2, item.icon)
                label_width = right - self._label_x - (14 if arrow else 3)
                text(draw, self._label_x, y + 3, item.label, label_width, foreground)
                if arrow:
                    tip_x, mid_y = right - 3, y + (_ROW - 1) // 2
                    draw.line((tip_x - 8, mid_y, tip_x, mid_y), fill=foreground)
                    draw.line(((tip_x - 4, mid_y - 4), (tip_x, mid_y),
                               (tip_x - 4, mid_y + 4)), fill=foreground)

            if show_scrollbar:
                track = self.visible_rows * _ROW - 1
                thumb = max(2, track * self.visible_rows // total)
                offset = (track - thumb) * self.first_visible // (total - self.visible_rows)
                x = width - 7
                draw.line((x, HEADER, x, HEADER + track - 1), fill="gray")
                draw.rectangle((x - 1, HEADER + offset, x + 1, HEADER + offset + thumb - 1), fill="white")

