"""Read-only GDB and network status for the home menu."""

from dataclasses import dataclass
from enum import Enum, auto
from ipaddress import IPv4Address

from .drawing import text
from .events import Notification
from .icons import Icon, draw_glyph
from .widget import Rect, Widget


class GDBState(Enum):
    UNKNOWN = auto()
    STOPPED = auto()
    STARTING = auto()
    LISTENING = auto()
    CONNECTED = auto()
    ERROR = auto()


@dataclass(frozen=True)
class StatusSnapshot:
    gdb: GDBState = GDBState.UNKNOWN
    address: IPv4Address | None = None


STATUS_CHANGED = "status_changed"
_GDB_GLYPHS = {
    GDBState.UNKNOWN: (Icon.STATUS, "#b0b9c3"),
    GDBState.STOPPED: (Icon.STOP, "#b0b9c3"),
    GDBState.STARTING: (Icon.RESTART, "#ffc65c"),
    GDBState.LISTENING: (Icon.PLAY, "#49d9a1"),
    GDBState.CONNECTED: (Icon.LINK, "#56d8ef"),
}


class StatusStrip(Widget):
    def __init__(self, snapshot: StatusSnapshot = StatusSnapshot()):
        super().__init__()
        self.snapshot = snapshot

    def onEvent(self, event) -> bool:
        if (isinstance(event, Notification) and event.name == STATUS_CHANGED
                and isinstance(event.value, StatusSnapshot) and event.value != self.snapshot):
            self.snapshot = event.value
            self.invalidate()
        return False

    def paintTo(self, canvas, rect: Rect) -> None:
        x, y, width, height = rect
        m = self._metrics(width)
        icon_y = y + (height - m.icon) // 2
        if self.snapshot.gdb is GDBState.ERROR:
            center = x + m.pad + m.icon // 2
            top = y + (height - 7 * m.scale) // 2
            for offset, length in ((0, 4), (5, 2)):
                start = top + offset * m.scale
                canvas.rectangle((center, start, center + m.scale - 1,
                                  start + length * m.scale - 1), fill="#ff8b89")
        else:
            icon, color = _GDB_GLYPHS[self.snapshot.gdb]
            draw_glyph(canvas, x + m.pad, icon_y, icon, m.scale, fill=color)

        address = str(self.snapshot.address) if self.snapshot.address is not None else "No IP"
        address = m.fit(address, width - 4 * m.pad - 2 * m.icon)
        address_x = x + width - m.pad - m.width(address)
        draw_glyph(canvas, address_x - m.pad - m.icon, icon_y, Icon.WEB, m.scale)
        text(canvas, m, address_x, y + (height - m.height) // 2, address)