"""Fair scheduling of hardware input and worker-safe application posts."""

from collections import deque
from threading import Lock

from ..hardware.interfaces import Button, Input
from .events import Attachment, Command, Direct, Notification
from .stack import UIManager


class UILoop:
    def __init__(self, ui: UIManager, buttons: Input):
        self.ui = ui
        self._input = buttons
        self._buttons: deque[Button | None] = deque()
        self._updates: deque[tuple[Command | Notification | Direct, Attachment | None]] = deque()
        self._lock = Lock()
        self._closed = False
        self._prefer_button = True

    def post(self, event: Command | Notification | Direct, target: Attachment | None = None) -> None:
        """Post data, never a live widget. Operation replies carry their own address."""
        if isinstance(event, Direct):
            if target is None and event.operation is not None:
                target = event.operation.recipient
            if not isinstance(target, Attachment):
                raise TypeError("A direct update needs an attachment")
        elif target is not None or not isinstance(event, (Command, Notification)):
            raise TypeError("Expected a command, notification or addressed update")
        with self._lock:
            if not self._closed:
                self._updates.append((event, target))
                if len(self._updates) == 1:
                    self._input.wake()

    def step(self) -> bool:
        """Wait for at most one turn. False means the application should exit."""
        self.ui._check_thread()
        if not self._buttons:
            with self._lock:
                wait = not self._updates
            timeout = self.ui._animation_delay() if wait else None
            self._buttons.extend(self._input.poll(wait=wait, timeout=timeout))
        with self._lock:
            if self._updates and (not self._buttons or not self._prefer_button):
                update = self._updates.popleft()
            else:
                update = None
        if update is not None:
            self._prefer_button = True
            event, target = update
            if isinstance(event, Notification):
                self.ui.broadcastEvent(event)
            elif isinstance(event, Command):
                self.ui.sendEvent(event)
            else:
                self.ui.sendTo(target, event)
        elif self._buttons:
            self._prefer_button = False
            key = self._buttons.popleft()
            if key is None:
                return False
            self.ui.press(key)
        else:
            self.ui._animate_if_due()
        return True

    def run(self) -> None:
        try:
            while self.step():
                pass
        finally:
            with self._lock:
                self._closed = True
                self._updates.clear()