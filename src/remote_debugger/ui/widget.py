"""Containment, local event routing and layout. Navigation is not containment."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable, Iterator
from typing import TYPE_CHECKING, NamedTuple

from PIL.ImageDraw import ImageDraw

from .drawing import Metrics, metrics
from .events import Attachment, ButtonPress, Command, Notification

if TYPE_CHECKING:
    from .stack import UIManager, _Tree


class Rect(NamedTuple):
    x: int
    y: int
    width: int
    height: int

    @property
    def box(self) -> tuple[int, int, int, int]:
        """Pillow crop box (right and bottom exclusive)."""
        return self.x, self.y, self.x + self.width, self.y + self.height

    def intersect(self, other: Rect) -> Rect:
        x, y = max(self.x, other.x), max(self.y, other.y)
        right = min(self.x + self.width, other.x + other.width)
        bottom = min(self.y + self.height, other.y + other.height)
        return Rect(x, y, max(0, right - x), max(0, bottom - y))


class Widget(ABC):
    def __init__(self, *, focusable=False, visible=True, enabled=True,
                 covered_commands: Iterable[str] = ()):
        self._parent: Container | None = None
        self._tree: _Tree | None = None
        self._attachment: Attachment | None = None
        self._visible = visible
        self._enabled = enabled
        self._focusable = focusable
        self.covered_commands = frozenset(covered_commands)
        self._rect = Rect(0, 0, 0, 0)

    @property
    def parent(self) -> Container | None:
        return self._parent

    @property
    def children(self) -> tuple[Widget, ...]:
        return ()

    def walk(self) -> Iterator[Widget]:
        yield self
        for child in self.children:
            yield from child.walk()

    def contains(self, target: Widget | None) -> bool:
        while target is not None:
            if target is self:
                return True
            target = target.parent
        return False

    @property
    def attachment(self) -> Attachment | None:
        return self._attachment

    def _detach(self) -> None:
        """End this membership. Covering a screen does not detach it."""
        self._attachment = None
        self._tree = None

    @property
    def ui(self) -> UIManager:
        if self._tree is None:
            raise RuntimeError("Widget is not attached")
        return self._tree.ui

    @property
    def focused(self) -> bool:
        return self._tree is not None and self.ui.focused is self

    @property
    def shown(self) -> bool:
        return self.visible and (self.parent is None or self.parent.shown)

    @property
    def interactive(self) -> bool:
        return self.visible and self.enabled and (self.parent is None or self.parent.interactive)

    @property
    def eligible(self) -> bool:
        return self.focusable and self.interactive

    def _set(self, attr: str, value: bool) -> None:
        if self._tree is None:
            setattr(self, attr, value)
        else:
            self.ui._set(self, attr, value)

    @property
    def visible(self) -> bool:
        return self._visible

    @visible.setter
    def visible(self, value: bool) -> None:
        self._set("_visible", value)

    @property
    def enabled(self) -> bool:
        return self._enabled

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._set("_enabled", value)

    @property
    def focusable(self) -> bool:
        return self._focusable

    @focusable.setter
    def focusable(self, value: bool) -> None:
        self._set("_focusable", value)

    @property
    def rect(self) -> Rect:
        # Covered trees need no layout until a handler actually reads geometry.
        if self._tree is not None:
            self._tree.ensure_layout()
        return self._rect

    def layout(self, rect: Rect) -> None:
        self._rect = Rect(*rect)

    def _metrics(self, width: int) -> Metrics:
        scale = self.ui.ui_scale if self._tree is not None else None
        return metrics(width >= 180 if scale is None else scale == 2)

    def _animate(self, now: float, clip: Rect) -> float | None:
        """Update a visible widget and return its next monotonic deadline, if any."""
        return None

    def _reset_animation(self) -> None:
        """End animation when the widget leaves the visible tree."""

    @abstractmethod
    def paintTo(self, canvas: ImageDraw, rect: Rect) -> None:
        """Paint this widget only. The framework paints children afterwards."""

    def invalidate(self) -> None:
        if self._tree is not None:
            self.ui._check_thread()
            if self.shown:
                self._tree.dirty = True

    def invalidateLayout(self) -> None:
        self.invalidate()
        if self._tree is not None and self.shown:
            self._tree.layout_dirty = True

    def handleEvent(self, event: ButtonPress | Command | Notification) -> bool:
        if isinstance(event, ButtonPress):
            target = self.ui.focused
            if not self.contains(target):
                return False
            if target is not self:
                child = next(c for c in self.children if c.contains(target))
                if child.handleEvent(event):
                    return True
        elif isinstance(event, Command):
            if not self.visible or not self.enabled:
                return False
            if any(child.handleEvent(event) for child in self.children):
                return True
        elif isinstance(event, Notification):
            for child in self.children:
                child.handleEvent(event)
            self.onEvent(event)
            return False
        else:
            raise TypeError("Only input, commands and notifications traverse a tree")
        return self.onEvent(event)

    def onEvent(self, event) -> bool:
        return False


class Container(Widget):
    def __init__(self, children: Iterable[Widget] = (), **options):
        super().__init__(**options)
        self._children: list[Widget] = []
        for child in children:
            self.add(child)

    @property
    def children(self) -> tuple[Widget, ...]:
        return tuple(self._children)

    def _append(self, child: Widget) -> None:
        if child.parent is not None or child.attachment is not None or child.contains(self):
            raise ValueError("Cannot share a widget or create a cycle")
        child._parent = self
        self._children.append(child)

    def _remove(self, child: Widget) -> None:
        self._children.remove(child)
        child._parent = None

    def add(self, child: Widget) -> None:
        if self._tree is None:
            self._append(child)
        else:
            self.ui._edit(self, child, adding=True)

    def remove(self, child: Widget) -> None:
        if self._tree is None:
            self._remove(child)
        else:
            self.ui._edit(self, child, adding=False)

    def layout(self, rect: Rect) -> None:
        super().layout(rect)
        for child in self.children:
            if child.visible:
                child.layout(rect)

    def paintTo(self, canvas: ImageDraw, rect: Rect) -> None:
        """A plain container is transparent."""