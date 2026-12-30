"""The event type determines its route. Never include payloads in diagnostics."""

from dataclasses import dataclass, field

from ..hardware.interfaces import Button as Key


class Attachment:
    """Opaque address for one lifetime in a managed tree. Safe to give a worker."""


@dataclass(frozen=True)
class Operation:
    recipient: Attachment
    name: str
    id: int


@dataclass(frozen=True)
class ButtonPress:
    key: Key


class FocusGained:
    pass


class FocusLost:
    pass


@dataclass(frozen=True)
class Event:
    name: str
    value: object = field(default=None, repr=False)


class Command(Event):
    """Consumable request, optionally accepted by covered roots."""


class Notification(Event):
    """Public fact for every attached widget."""


@dataclass(frozen=True)
class Direct(Event):
    """Private update, progress or result for exactly one attachment."""

    operation: Operation | None = None


@dataclass(frozen=True)
class Action(Event):
    """Intent for the application, never routed through the widget tree."""

    operation: Operation | None = None