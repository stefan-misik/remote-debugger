"""Full-screen text, a yes/no question, and the progress of one operation."""

from collections.abc import Callable
from concurrent.futures import Future

from ..hardware.interfaces import Button as Key
from .controls import Title
from .drawing import text
from .events import ButtonPress, Direct, FocusGained
from .widget import Container, Rect, Widget

OPERATION = "operation.run"
REPLACE = "screen.open"


class TextScreen(Container):
    """Wrapped, scrolling text. Center, Left and Key 3 close it."""

    footer = ""

    def __init__(self, title: str, body: str):
        self.title = Title(title)
        self._body = body
        self._first = 0
        super().__init__([self.title], focusable=True)

    @property
    def body(self) -> str:
        return self._body

    @body.setter
    def body(self, value: str) -> None:
        if value != self._body:
            self._body = value
            self.invalidateLayout()

    def layout(self, rect: Rect) -> None:
        Widget.layout(self, rect)
        x, y, width, height = rect
        self.m = m = self._metrics(width)
        self.title.layout(Rect(x, y, width, m.header))
        self._top = y + m.header + m.pad
        self._lines = []
        for paragraph in self._body.split("\n"):
            self._lines += m.wrap(paragraph, width - 6 * m.pad) or [""]
        bottom = height - m.pad - (m.line + m.pad if self.footer else 0)
        self._visible = max(1, (y + bottom - self._top) // m.line)
        self._first = max(0, min(self._first, len(self._lines) - self._visible))

    def paintTo(self, canvas, rect: Rect) -> None:
        x, y, width, height = rect
        m = self.m
        for i, line in enumerate(self._lines[self._first:self._first + self._visible]):
            text(canvas, m, x + 2 * m.pad, self._top + i * m.line, line)
        if len(self._lines) > self._visible:
            track = self._visible * m.line
            thumb = max(4, track * self._visible // len(self._lines))
            start = self._top + (track - thumb) * self._first // (len(self._lines) - self._visible)
            bar = x + width - m.pad - 1
            canvas.line((bar, self._top, bar, self._top + track - 1), fill="gray")
            canvas.rectangle((bar - 1, start, bar + 1, start + thumb - 1), fill="white")
        if self.footer:
            text(canvas, m, x + 2 * m.pad, y + height - m.pad - m.line, self.footer, "#b4dcef")

    def _close(self, key: Key) -> bool:
        if key in (Key.CENTER, Key.LEFT, Key.KEY3):
            self.ui.pop(self)
            return True
        return False

    def onEvent(self, event) -> bool:
        if not isinstance(event, ButtonPress):
            return False
        if event.key in (Key.UP, Key.DOWN):
            first = self._first + (1 if event.key == Key.DOWN else -1)
            first = max(0, min(first, len(self._lines) - self._visible))
            if first != self._first:
                self._first = first
                self.invalidate()
            return True
        return self._close(event.key)


class ConfirmScreen(TextScreen):
    """Center returns the given event to the recipient. Left and Key 3 cancel."""

    footer = "OK Yes  3 No"

    def __init__(self, title: str, body: str, result: Direct):
        super().__init__(title, body)
        self._result = result

    def _close(self, key: Key) -> bool:
        if key == Key.CENTER:
            self.ui.pop(self, self._result)
            return True
        return super()._close(key)


class OperationScreen(TextScreen):
    """Ask the application to start one operation, then show its outcome.

    `outcome` turns the result into text, another screen to show instead, or
    None to close. Leaving early does not cancel the operation.
    """

    def __init__(self, title: str, start: Callable[[], Future],
                 outcome: Callable[[object], "str | Widget | None"]):
        super().__init__(title, "Please wait")
        self._start = start
        self._outcome = outcome
        self._requested = False
        self._finished = False

    def onEvent(self, event) -> bool:
        if isinstance(event, FocusGained) and not self._requested:
            self._requested = True
            self.ui.requestOperation(self, OPERATION, self._start)
            return True
        if isinstance(event, Direct) and event.name == "stage":
            if not self._finished:
                self.body = event.value
            return True
        if isinstance(event, Direct) and event.name == "finished":
            self._finished = True
            self._show(event.value)
            return True
        return super().onEvent(event)

    def _show(self, future: Future) -> None:
        error = future.exception()
        result = str(error) if error is not None else self._outcome(future.result())
        if isinstance(result, str):
            self.body = result
            return
        self.ui.pop(self, Direct(REPLACE, result) if result is not None else None)
