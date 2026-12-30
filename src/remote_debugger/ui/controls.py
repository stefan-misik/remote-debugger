"""Reusable vertical rows, title and button widgets."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from .drawing import text, text_mask, viewport_text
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
        self.m = self._metrics(rect.width)
        self.caption = self.m.fit(self.label, rect.width - 4 * self.m.pad)

    def paintTo(self, canvas, rect: Rect) -> None:
        x, y, width, height = rect
        m = self.m
        text(canvas, m, x + 2 * m.pad, y + (height - m.height) // 2, self.caption)
        canvas.line((x + m.pad, y + height - 2, x + width - m.pad - 1, y + height - 2),
                    fill="#72899e")


class Button(Label):
    """One full-width row. Selection and focus are independent."""

    SCROLL_PAUSE = 1.0
    SCROLL_STEP = 0.05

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
        self._selected = False
        self.gutter = icon is not None
        self._scroll_offset: int | None = None
        self._reset_animation()

    @property
    def id(self) -> str:
        return self._id

    @property
    def selected(self) -> bool:
        return self._selected

    @selected.setter
    def selected(self, value: bool) -> None:
        if value != self._selected:
            self.invalidate()
            self._selected = value
            if not value:
                self._reset_animation()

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
        self.m = m = self._metrics(rect.width)
        self.label_x = rect.x + m.pad + (m.icon + m.pad if self.gutter else 0)
        indicator = m.icon + m.pad if self.open_screen or not self.enabled else 0
        self._label_width = max(0, rect.x + rect.width - m.pad - indicator - self.label_x)
        self._overflow = max(0, m.width(self.label) - self._label_width)
        self.caption = m.fit(self.label, self._label_width)

    def _reset_animation(self) -> None:
        if self._scroll_offset is not None:
            self.invalidate()
        self._scroll_offset = None
        self._scroll_mask = None
        self._scroll_direction = 1
        self._scroll_at = 0.0
        self._scroll_key = None

    def _animate(self, now: float, clip: Rect) -> float | None:
        if self.selected and self.interactive and self._overflow:
            viewport = Rect(self.label_x, self._rect.y, self._label_width, self._rect.height)
            visible = clip.intersect(viewport)
            if visible.width and visible.height:
                key = (self.label, self.m, viewport, visible)
                if key != self._scroll_key:
                    self._reset_animation()
                    self._scroll_mask = text_mask(self.m, self._label_width + self._overflow,
                                                  viewport.height, self.label)
                    self._scroll_key = key
                    self._scroll_at = now + self.SCROLL_PAUSE
                elif now >= self._scroll_at:
                    offset = (self._scroll_offset or 0) + self._scroll_direction * self.m.scale
                    offset = max(0, min(self._overflow, offset))
                    self._scroll_offset = offset
                    if offset in (0, self._overflow):
                        self._scroll_direction *= -1
                        self._scroll_at = now + self.SCROLL_PAUSE
                    else:
                        self._scroll_at = now + self.SCROLL_STEP
                    self.invalidate()
                return self._scroll_at
        self._reset_animation()
        return None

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
        if self._scroll_mask is not None:
            offset = self._scroll_offset or 0
            ink = self._scroll_mask.crop((offset, 0, offset + self._label_width, height))
            canvas.bitmap((self.label_x, y), ink, fill=color)
        elif self._overflow:
            viewport_text(canvas, m, self.label_x, y, self._label_width, height, self.label,
                          color, fade=0 if self.selected else 3 * m.pad)
        else:
            text(canvas, m, self.label_x, y + (height - m.height) // 2, self.caption, color)
        tip, arm = right - m.pad, 4 * m.scale
        if not self.enabled:
            canvas.line((tip - 2 * arm, middle, tip, middle), fill=color, width=2)
        elif self.open_screen:
            stroke = 2 * m.scale - 1  # Odd widths keep diagonal endpoints centered.
            canvas.line((tip - 2 * arm, middle, tip, middle), fill=color, width=stroke)
            canvas.line(((tip - arm, middle - arm), (tip, middle), (tip - arm, middle + arm)),
                        fill=color, width=stroke)