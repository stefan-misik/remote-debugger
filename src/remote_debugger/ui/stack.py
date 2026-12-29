"""Screen lifecycle and event routing, independent of application operations."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum, auto

from ..hardware.interfaces import Button, Display


@dataclass(frozen=True)
class UIEvent:
    name: str
    value: object = field(default=None, repr=False)


class Destination(Enum):
    PARENT = auto()
    APPLICATION = auto()


@dataclass(frozen=True)
class Emission:
    destination: Destination
    event: UIEvent


@dataclass(frozen=True)
class Response:
    changed: bool = False
    push: Screen | None = None
    pop: bool = False
    emit: Emission | None = None

    def __post_init__(self):
        if self.push is not None and self.pop:
            raise ValueError("A response cannot both push and pop a screen")


class Screen(ABC):
    _parent: Screen | None = None
    _attached = False

    @property
    def parent(self) -> Screen | None:
        return self._parent

    @abstractmethod
    def render(self, display: Display) -> None:
        """Draw a complete frame."""

    def on_button(self, button: Button) -> Response:
        return Response()

    def on_event(self, event: UIEvent) -> Response:
        return Response()


class ScreenStack:
    def __init__(
        self, display: Display, root: Screen,
        on_application_event: Callable[[UIEvent], None] | None = None,
    ):
        self._display = display
        self._screens: list[Screen] = []
        self._on_application_event = on_application_event
        self._push(root)
        self.top.render(display)

    @property
    def top(self) -> Screen:
        return self._screens[-1]

    def press(self, button: Button) -> bool:
        origin = self.top
        return self._dispatch(origin, origin.on_button(button))

    def update(self, screen: Screen, event: UIEvent) -> bool:
        """Deliver an application update on the UI loop; ignore closed screens."""
        if not any(screen is entry for entry in self._screens):
            return False
        return self._dispatch(screen, screen.on_event(event))

    def _push(self, screen: Screen) -> None:
        if screen._attached:
            raise ValueError("Screen is already on a stack")
        screen._parent = self.top if self._screens else None
        screen._attached = True
        self._screens.append(screen)

    def _dispatch(self, origin: Screen, response: Response) -> bool:
        redraw = False
        while True:
            parent = origin.parent
            active = origin is self.top
            if active:
                redraw |= response.changed
                if response.push is not None:
                    self._push(response.push)
                    redraw = True
                elif response.pop and parent is not None:
                    self._screens.pop()
                    origin._attached = False
                    origin._parent = None
                    redraw = True

            emission = response.emit
            if emission is None:
                break
            if emission.destination is Destination.APPLICATION:
                if self._on_application_event is not None:
                    self._on_application_event(emission.event)
                break
            if parent is None:
                break
            origin, response = parent, parent.on_event(emission.event)

        if redraw:
            self.top.render(self._display)
        return redraw