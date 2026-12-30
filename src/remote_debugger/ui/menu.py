"""Pinned header content and a scrolling column of independently addressable buttons."""

from collections.abc import Iterable

from ..hardware.interfaces import Button as Key
from .controls import Button, RowContainer, Title
from .drawing import text
from .events import ButtonPress, Direct
from .widget import Rect, Widget


class MenuScreen(RowContainer):
    def __init__(self, title: str | Title, items: Iterable[Button], *, scrollbar: bool = True,
                 covered_commands: Iterable[str] = (), header: Widget | None = None):
        self.header = header
        self.title = title if isinstance(title, Title) else Title(title)
        pinned = [self.title] if header is None else [header, self.title]
        super().__init__([*pinned, *items], focusable=True, covered_commands=covered_commands)
        self.scrollbar = scrollbar
        self.first_visible = 0
        self.selected: int | None = None
        self._rows: list[Button] = []
        self._selection: Button | None = None

    @property
    def items(self) -> tuple[Button, ...]:
        return self.children[1 if self.header is None else 2:]

    def _append(self, child: Widget) -> None:
        if child is not self.title and child is not self.header:
            if not isinstance(child, Button):
                raise TypeError("Menu rows must be buttons")
            if any(item.id == child.id for item in self.items):
                raise ValueError("Button IDs must be unique within a menu")
        super()._append(child)

    def remove(self, child: Widget) -> None:
        if child is self.title:
            raise ValueError("A menu requires a title")
        if child is self.header:
            raise ValueError("Cannot remove a pinned header; hide it instead")
        super().remove(child)

    def _select(self, index: int | None) -> None:
        item = self._rows[index] if index is not None else None
        if (self._selection is not None and self._selection is not item
                and self._selection.parent is self):
            self._selection.selected = False
        self.selected = index
        self._selection = item
        if item is not None:
            item.selected = True

    def _ambiguous(self) -> bool:
        item = self._selection
        return item is not None and any(
            other.caption == item.caption and other.label != item.label for other in self._rows
        )

    def onEvent(self, event) -> bool:
        if not isinstance(event, ButtonPress):
            return False
        key = event.key
        if key == Key.LEFT:
            self.ui.pop(self)
        elif key == Key.CENTER:
            if self._selection is not None:
                self.ui.sendTo(self._selection, Direct("activate"))
        elif key in (Key.UP, Key.DOWN):
            if self.selected is not None:
                step = 1 if key == Key.DOWN else -1
                index = self.selected + step
                while 0 <= index < len(self._rows):
                    if self._rows[index].enabled:
                        self._select(index)
                        if (not self.first_visible <= index < self.first_visible + self.visible_rows
                                or self.detail or self._ambiguous()):
                            self.invalidateLayout()
                        else:
                            self.invalidate()
                        break
                    index += step
        else:
            return False
        return True

    def _viewport(self, available: int) -> None:
        m = self.m
        total = len(self._rows)
        self.visible_rows = max(1, available // m.row)
        index = self.selected or 0
        first = max(self.first_visible, index - self.visible_rows + 1)
        self.first_visible = min(first, index, max(0, total - self.visible_rows))
        self.show_bar = self.scrollbar and total > self.visible_rows
        width = self.rect.width - 2 * self.margin - (2 * m.pad if self.show_bar else 0)
        self.viewport = Rect(self.rect.x + self.margin, self.rows_y, width, self.visible_rows * m.row)
        self.layoutRows(self.viewport, self._rows, m.row, self.first_visible)

    def layout(self, rect: Rect) -> None:
        Widget.layout(self, rect)
        x, y, width, height = rect
        self.m = m = self._metrics(width)
        self.margin = m.pad + 1
        self.rows_y = y
        if self.header is not None and self.header.visible:
            header_height = max(m.line, m.icon) + 2
            self.header.layout(Rect(x, y, width, header_height))
            self.rows_y += header_height
        if self.title.visible:
            self.title.layout(Rect(x, self.rows_y, width, m.header))
            self.rows_y += m.header
        self._rows = [item for item in self.items if item.visible]
        gutter = any(item.icon is not None for item in self._rows)
        selected_id = self._selection.id if self._selection is not None else None
        enabled = []
        for i, item in enumerate(self._rows):
            item.gutter = gutter
            if item.enabled:
                enabled.append(i)
        self._select(next((i for i in enabled if self._rows[i].id == selected_id),
                          enabled[0] if enabled else None))
        available = y + height - self.margin - self.rows_y
        self._viewport(available)
        self.detail = []
        if self._ambiguous():
            lines = m.wrap(self._selection.label, width - 2 * self.margin)
            limit = max(1, (available - m.row - m.pad) // m.line)
            self.detail = lines if len(lines) <= limit else lines[-limit:]
            self._viewport(available - len(self.detail) * m.line - m.pad)

    def paintTo(self, canvas, rect: Rect) -> None:
        x, _, width, _ = rect
        m = self.m
        if not self._rows:
            text(canvas, m, x + 2 * m.pad, self.rows_y + m.pad, "No items")
        if self.show_bar:
            track = self.viewport.height - 1
            thumb = max(2, track * self.visible_rows // len(self._rows))
            offset = (track - thumb) * self.first_visible // (len(self._rows) - self.visible_rows)
            bar_x = x + width - self.margin - m.pad
            start = self.rows_y + offset
            canvas.line((bar_x, self.rows_y, bar_x, self.rows_y + track - 1), fill="gray")
            canvas.rectangle((bar_x - 1, start, bar_x + 1, start + thumb - 1), fill="white")
        for i, line in enumerate(self.detail):
            top = self.rows_y + self.viewport.height + m.pad + i * m.line
            text(canvas, m, x + self.margin, top, line, "#b4dcef")