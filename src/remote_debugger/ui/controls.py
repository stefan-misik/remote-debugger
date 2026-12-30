"""Reusable vertical rows, title and button widgets."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from .drawing import metrics, text
from .events import Action, Direct
from .icons import Icon, draw_icon
from .widget import Container, Rect, Widget


class RowContainer(Container):
    @staticmethod
    def layoutRows(rect: Rect, rows: Sequence[Widget], height: int, first: int = 0) -> None:
        """Offscreen rows stay attached, but have an empty clip."""
        x, y, width, available = rect
        count = available // height
        for i, row in enumerate(rows):
            row.layout(Rect(x, y + (i - first) * height, width,
                            height if first <= i < first + count else 0))

    def layout(self, rect: Rect) -> None:
        Widget.layout(self, rect)
        rows = [child for child in self.children if child.visible]
        if rows:
            self.layoutRows(rect, rows, max(1, rect.height // len(rows)))


class Label(Widget):
    def __init__(self, label: str, **options):
        super().__init__(**options)
        self._label = label

    @property
    def label(self) -> str:
        return self._label

    @label.setter
    def label(self, value: str) -> None:
        if value != self._label:
            self.invalidateLayout()
            self._label = value

    def onEvent(self, event) -> bool:
        if isinstance(event, Direct) and event.name == "label":
            self.label = event.value
            return True
        return False


class Title(Label):
    def layout(self, rect: Rect) -> None:
        super().layout(rect)
        self.m = metrics(rect.width >= 180)
        self.caption = self.m.fit(self.label, rect.width - 4 * self.m.pad)

    def paintTo(self, canvas, rect: Rect) -> None:
        x, y, width, height = rect
        m = self.m
        text(canvas, m, x + 2 * m.pad, y + (height - m.height) // 2, self.caption)
        canvas.line((x + m.pad, y + height - 2, x + width - m.pad - 1, y + height - 2),
                    fill="#72899e")


class Button(Label):
    """One full-width row. Selection and focus are independent."""

    def __init__(self, id: str, label: str, *, icon: Icon | None = None,
                 open_screen: Callable[[], Widget] | None = None,
                 action: Action | None = None, enabled=True, visible=True):
        super().__init__(label, enabled=enabled, visible=visible)
        if open_screen is not None and action is not None:
            raise ValueError("A button cannot both navigate and send an action")
        self._id = id
        self.icon = icon
        self.open_screen = open_screen
        self.action = action
        self.selected = False
        self.gutter = icon is not None

    @property
    def id(self) -> str:
        return self._id

    def onEvent(self, event) -> bool:
        if isinstance(event, Direct) and event.name == "activate":
            if not self.interactive or not self.ui.top.contains(self):
                return False
            if self.open_screen is not None:
                self.ui.push(self, self.open_screen(), recipient=self.parent)
            elif self.action is not None:
                self.ui.sendAction(self.action)
            return True
        return super().onEvent(event)

    def layout(self, rect: Rect) -> None:
        super().layout(rect)
        self.m = m = metrics(rect.width >= 180)
        self.label_x = rect.x + m.pad + (m.icon + m.pad if self.gutter else 0)
        indicator = m.icon + m.pad if self.open_screen or not self.enabled else 0
        self.caption = m.fit(self.label, rect.x + rect.width - m.pad - indicator - self.label_x)

    def paintTo(self, canvas, rect: Rect) -> None:
        x, y, width, height = rect
        m = self.m
        right, middle = x + width - 1, y + (height - 1) // 2
        if self.selected:
            canvas.rectangle((x, y, right, y + height - 2), fill="white")
        color = "black" if self.selected else "white"
        if not self.enabled:
            color = "#8998a5"
        if self.icon is not None:
            draw_icon(canvas, x + m.pad, y + (height - m.icon) // 2, self.icon, m.scale)
        text(canvas, m, self.label_x, y + (height - m.height) // 2, self.caption, color)
        tip, arm = right - m.pad, 4 * m.scale
        if not self.enabled:
            canvas.line((tip - 2 * arm, middle, tip, middle), fill=color, width=2)
        elif self.open_screen:
            stroke = 2 * m.scale - 1  # Odd widths keep diagonal endpoints centered.
            canvas.line((tip - 2 * arm, middle, tip, middle), fill=color, width=stroke)
            canvas.line(((tip - arm, middle - arm), (tip, middle), (tip - arm, middle + arm)),
                        fill=color, width=stroke)