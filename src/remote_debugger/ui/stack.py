"""UI-thread ownership, atomic transitions and one presentation per turn."""

from __future__ import annotations

import logging
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from itertools import count
from threading import get_ident
from time import monotonic

from PIL import Image, ImageDraw

from ..hardware.interfaces import Button as Key, Display
from .events import (Action, Attachment, ButtonPress, Command, Direct, FocusGained,
                     FocusLost, Notification, Operation)
from .widget import Container, Rect, Widget


@dataclass
class _Tree:
    ui: UIManager
    root: Widget
    recipient: Attachment | None
    target: Widget | None = None
    dirty: bool = True
    layout_dirty: bool = True

    def ensure_layout(self) -> None:
        if self.layout_dirty:
            self.ui._check_thread()
            self.layout_dirty = False
            self.root.layout(self.ui.bounds)

    def fallback(self) -> Widget:
        return next((w for w in self.root.walk() if w is not self.root and w.eligible), self.root)


def paint(root: Widget, frame: Image.Image) -> None:
    """Share one absolute-coordinate drawing surface. Commit only each clip.

    ImageDraw has no clip stack. Seed each clip with the already painted
    background, so even an overpainting sibling cannot leak into the next one.
    """
    surface = Image.new(frame.mode, frame.size)
    canvas = ImageDraw.Draw(surface)

    def visit(widget: Widget, bounds: Rect) -> None:
        if not widget.visible:
            return
        clip = bounds.intersect(widget.rect)
        if not clip.width or not clip.height:
            return
        surface.paste(frame.crop(clip.box), clip.box)
        widget.paintTo(canvas, widget.rect)
        frame.paste(surface.crop(clip.box), clip.box)
        for child in widget.children:
            visit(child, clip)

    visit(root, Rect(0, 0, *frame.size))


class UIManager:
    def __init__(self, display: Display, home: Widget,
                 on_action: Callable[[Action], None] | None = None, *, limit: int = 256,
                 clock: Callable[[], float] = monotonic, ui_scale: int | None = None):
        if ui_scale not in (None, 1, 2):
            raise ValueError("UI scale must be 1 or 2")
        self._owner = get_ident()
        self._device = display.device
        self.bounds = Rect(0, 0, *self._device.size)
        self._ui_scale = ui_scale
        self._on_action = on_action
        self._stack: list[_Tree] = []
        self._members: dict[Attachment, Widget] = {}
        self._operations: dict[Attachment, dict[str, Operation]] = {}
        self._ids = count(1)
        self._limit = limit
        self._pending: deque[Callable[[], None]] = deque()
        self._running = False
        self._clock = clock
        self._animations: set[Widget] = set()
        self._animation_deadline: float | None = None
        self._submit(lambda: self._push(home, None))

    @property
    def ui_scale(self) -> int | None:
        """The preset override, or None for width-based selection."""
        return self._ui_scale

    @property
    def top(self) -> Widget:
        return self._stack[-1].root

    @property
    def focused(self) -> Widget | None:
        return self._stack[-1].target

    def _check_thread(self) -> None:
        if get_ident() != self._owner:
            raise RuntimeError("Post updates to the UI loop from other threads")

    def _animation_delay(self) -> float | None:
        if self._animation_deadline is not None:
            return max(0.0, self._animation_deadline - self._clock())
        return None

    def _animate_if_due(self) -> None:
        if self._animation_delay() == 0:
            self._submit(lambda: None)

    def _update_animations(self, tree: _Tree) -> None:
        now = self._clock()
        if not tree.dirty and (self._animation_deadline is None or now < self._animation_deadline):
            return
        tree.ensure_layout()
        active: dict[Widget, float] = {}

        def visit(widget: Widget, bounds: Rect) -> None:
            if not widget.visible:
                return
            clip = bounds.intersect(widget.rect)
            if not clip.width or not clip.height:
                return
            deadline = widget._animate(now, clip)
            if deadline is not None:
                active[widget] = deadline
            for child in widget.children:
                visit(child, clip)

        visit(tree.root, self.bounds)
        for widget in self._animations.difference(active):
            widget._reset_animation()
        self._animations = set(active)
        self._animation_deadline = min(active.values(), default=None)

    def _submit(self, request: Callable[[], None]) -> bool:
        """An outer call starts a turn; calls inside handlers append to its FIFO."""
        self._check_thread()
        if self._running:
            self._remaining -= 1
            if self._remaining >= 0:
                self._pending.append(request)
            return False
        self._running = True
        self._remaining = self._limit
        try:
            request()
            while self._pending and self._remaining >= 0:
                self._pending.popleft()()
            if self._remaining < 0:
                logging.getLogger(__name__).error("UI deferred request limit exceeded")
            tree = self._stack[-1]
            self._update_animations(tree)
            if not tree.dirty:
                return False
            frame = Image.new(self._device.mode, self._device.size)
            paint(tree.root, frame)
            self._device.display(frame)
            tree.dirty = False
            return True
        finally:
            self._pending.clear()
            self._running = False

    def _from(self, sender: Widget, request: Callable[[], None], *, active=False) -> None:
        address = sender.attachment

        def valid():
            return (self._members.get(address) is sender and
                    (not active or sender._tree is self._stack[-1]))

        if valid():
            self._submit(lambda: request() if valid() else None)

    def _attach(self, widget: Widget, tree: _Tree) -> None:
        for node in widget.walk():
            node._tree = tree
            node._attachment = Attachment()
            self._members[node.attachment] = node

    def _detach(self, widget: Widget) -> None:
        for node in widget.walk():
            if node in self._animations:
                node._reset_animation()
                self._animations.remove(node)
            del self._members[node.attachment]
            self._operations.pop(node.attachment, None)
            node._detach()

    def _lose(self) -> None:
        target = self.focused
        target.onEvent(FocusLost())
        target.invalidate()

    def _gain(self, target: Widget) -> None:
        tree = self._stack[-1]
        tree.target = target
        tree.ensure_layout()
        target.invalidate()
        target.onEvent(FocusGained())

    def _repair(self, tree: _Tree) -> None:
        if tree is not self._stack[-1]:
            return
        if tree.target is None:
            self._gain(tree.fallback())
        elif tree.target is tree.root:
            target = tree.fallback()
            if target is not tree.root:
                self._lose()
                self._gain(target)

    def _set(self, widget: Widget, attr: str, value: bool) -> None:
        def change():
            tree = widget._tree
            if getattr(widget, attr) == value:
                return
            if widget is tree.root and attr != "_focusable" and not value:
                raise ValueError("A managed root must stay visible and enabled")
            affects_target = (widget is tree.target if attr == "_focusable"
                              else widget.contains(tree.target))
            if (not value and affects_target and tree.target is not tree.root
                    and tree is self._stack[-1]):
                self._lose()
                tree.target = None
            setattr(widget, attr, value)
            if attr == "_visible":
                # A hidden widget cannot invalidate itself, but its old space changed.
                widget.parent.invalidateLayout()
            elif attr == "_enabled":
                widget.invalidateLayout()
            self._repair(tree)

        self._from(widget, change)

    def _edit(self, parent: Container, child: Widget, *, adding: bool) -> None:
        def change():
            tree = parent._tree
            if adding:
                parent._append(child)
                self._attach(child, tree)
            else:
                if child.parent is not parent:
                    raise ValueError("Not a child of this container")
                if child.contains(tree.target):
                    if tree is self._stack[-1]:
                        self._lose()
                    tree.target = None
                self._detach(child)
                parent._remove(child)
            parent.invalidateLayout()
            self._repair(tree)

        self._from(parent, change)

    def requestFocus(self, sender: Widget, target: Widget) -> None:
        address = target.attachment

        def move():
            if (self._members.get(address) is target and target._tree is sender._tree
                    and target is not self.focused and target is not self.top and target.eligible):
                self._lose()
                self._gain(target)

        self._from(sender, move, active=True)

    def push(self, sender: Widget, root: Widget, *, recipient: Widget | None = None) -> None:
        address = recipient.attachment if recipient is not None else None
        self._from(sender, lambda: self._push(root, address), active=True)

    def _push(self, root: Widget, recipient: Attachment | None) -> None:
        if root.parent is not None or root.attachment is not None or not root.visible or not root.enabled:
            raise ValueError("Expected a detached, visible and enabled root")
        if self._stack:
            self._lose()
        tree = _Tree(self, root, recipient)
        self._attach(root, tree)
        self._stack.append(tree)
        self._gain(tree.fallback())

    def pop(self, sender: Widget, result: Direct | None = None) -> None:
        if result is not None and not isinstance(result, Direct):
            raise TypeError("A result must be a direct event")

        def close():
            if len(self._stack) == 1:
                return
            recipient = self._stack[-1].recipient
            self._lose()
            self._detach(self.top)
            self._stack.pop()
            tree = self._stack[-1]
            target = tree.target
            if target is None or target is tree.root or not target.eligible:
                target = tree.fallback()
            self._gain(target)
            if recipient is not None and result is not None:
                self._deliver(recipient, result)

        self._from(sender, close, active=True)

    def press(self, key: Key) -> bool:
        """Return whether this turn presented a frame, not whether input was consumed."""
        return self.sendEvent(ButtonPress(key))

    def sendEvent(self, event: ButtonPress | Command) -> bool:
        if not isinstance(event, (ButtonPress, Command)):
            raise TypeError("Expected input or a command")

        def route():
            if isinstance(event, ButtonPress):
                self._stack[-1].ensure_layout()
                self.top.handleEvent(event)
                return
            for tree in reversed(self._stack):
                if tree.root is self.top or event.name in tree.root.covered_commands:
                    if tree.root.handleEvent(event):
                        break

        return self._submit(route)

    def broadcastEvent(self, event: Notification) -> bool:
        if not isinstance(event, Notification):
            raise TypeError("Only public notifications can be broadcast")

        def broadcast():
            for tree in reversed(self._stack):
                tree.root.handleEvent(event)

        return self._submit(broadcast)

    def sendTo(self, target: Widget | Attachment, event: Direct) -> bool:
        if not isinstance(event, Direct):
            raise TypeError("Expected a direct event")
        address = target.attachment if isinstance(target, Widget) else target
        return self._submit(lambda: self._deliver(address, event))

    def _deliver(self, address: Attachment, event: Direct) -> None:
        target = self._members.get(address)
        if target is None:
            return
        op = event.operation
        if op is not None and self._operations.get(address, {}).get(op.name) != op:
            return
        target.onEvent(event)

    def sendAction(self, action: Action) -> None:
        if not isinstance(action, Action):
            raise TypeError("Expected an application action")
        if self._on_action is not None:
            self._submit(lambda: self._on_action(action))

    def requestOperation(self, recipient: Widget, name: str, value=None) -> Operation:
        """Capture both the recipient lifetime and the latest request of this kind."""
        self._check_thread()
        address = recipient.attachment
        if address not in self._members:
            raise ValueError("Operation recipient must be attached")
        op = Operation(address, name, next(self._ids))
        self._operations.setdefault(address, {})[name] = op
        self.sendAction(Action(name, value, op))
        return op