"""Reusable on-device editors. Only confirmation emits a value."""

from __future__ import annotations

from ipaddress import IPv4Address
from string import ascii_letters, digits, punctuation

from ..hardware.interfaces import Button, Display
from .drawing import HEADER, header, text
from .stack import Destination, Emission, Response, Screen, UIEvent


PRINTABLE = " " + ascii_letters + digits + punctuation


class _Editor(Screen):
    def __init__(self, title: str, draft: str, alphabet: str, max_length: int, *,
                 event_name: str = "value.confirmed", destination: Destination = Destination.PARENT):
        if not alphabet or len(set(alphabet)) != len(alphabet) or not alphabet.isprintable():
            raise ValueError("Choose a nonempty alphabet of distinct printable characters")
        if max_length < 1 or len(draft) > max_length or any(c not in alphabet for c in draft):
            raise ValueError("Invalid initial value or length limit")
        self.title = title
        self._draft = draft
        self._alphabet = alphabet
        self._max_length = max_length
        self._event_name = event_name
        self._destination = destination
        self._cursor = 0
        self._error = ""

    def _value(self) -> str | int:
        return self._draft

    def _cursor_limit(self) -> int:
        return min(len(self._draft), self._max_length - 1)

    def _replace(self, character: str) -> None:
        i = self._cursor
        self._draft = self._draft[:i] + character + self._draft[i + 1:]

    def _edit(self, button: Button) -> None:
        i = self._cursor
        if button in (Button.LEFT, Button.RIGHT):
            step = 1 if button == Button.RIGHT else -1
            self._cursor = min(max(i + step, 0), self._cursor_limit())
        elif button in (Button.UP, Button.DOWN):
            step = 1 if button == Button.UP else -1
            if i < len(self._draft):
                index = self._alphabet.index(self._draft[i]) + step
            else:
                index = 0 if step == 1 else -1
            self._replace(self._alphabet[index % len(self._alphabet)])
        elif button == Button.KEY1 and len(self._draft) < self._max_length:
            self._draft = self._draft[:i] + self._alphabet[0] + self._draft[i:]
        elif button == Button.KEY2 and self._draft:
            i = min(i, len(self._draft) - 1)
            self._draft = self._draft[:i] + self._draft[i + 1:]
            self._cursor = min(i, self._cursor_limit())

    def _cells(self) -> tuple[str, int]:
        return self._draft, self._cursor

    def _hint(self) -> str:
        return "1 Insert  2 Delete"

    def on_button(self, button: Button) -> Response:
        if button == Button.KEY3:
            self._clear()
            return Response(pop=True)
        if button == Button.CENTER:
            try:
                value = self._value()
            except ValueError as error:
                message = str(error)
                changed = message != self._error
                self._error = message
                return Response(changed=changed)
            self._clear()
            return Response(pop=True, emit=Emission(self._destination, UIEvent(self._event_name, value)))
        before = (self._cells(), self._hint())
        draft = self._draft
        self._edit(button)
        changed = before != (self._cells(), self._hint())
        if (changed or draft != self._draft) and self._error:
            self._error = ""
            changed = True
        return Response(changed=changed)

    def _clear(self) -> None:
        """Allow an editor to drop sensitive state on close."""

    def render(self, display: Display) -> None:
        from luma.core.render import canvas

        device = display.device
        width, height = device.size
        cells, cursor = self._cells()
        with canvas(device) as draw:
            header(draw, width, self.title)
            cell_width = max(8, int(draw.textlength("W") + 2))
            slots = max(1, (width - 10) // cell_width)
            extent = max(len(cells), cursor + 1)
            first = min(max(0, cursor - slots + 1), max(0, extent - slots))
            for index in range(first, min(first + slots, extent)):
                x = 5 + (index - first) * cell_width
                active = index == cursor
                if active:
                    draw.rectangle((x, HEADER + 4, x + cell_width - 1, HEADER + 20), fill="white")
                char = cells[index:index + 1]
                text(draw, x + 1, HEADER + 8, char, cell_width - 1, "black" if active else "white")
            text(draw, 5, HEADER + 27, self._error, width - 10)
            text(draw, 5, height - 31, self._hint(), width - 10)
            text(draw, 5, height - 15, "OK Done  3 Back", width - 10)


class TextEditor(_Editor):
    def __init__(self, title: str, initial: str = "", *, alphabet: str = PRINTABLE,
                 max_length: int = 64, event_name: str = "value.confirmed",
                 destination: Destination = Destination.PARENT):
        super().__init__(title, initial, alphabet, max_length,
                         event_name=event_name, destination=destination)


class IntegerEditor(_Editor):
    def __init__(self, title: str, initial: int | None = None, *, minimum: int | None = None,
                 maximum: int | None = None, max_length: int = 20,
                 event_name: str = "value.confirmed", destination: Destination = Destination.PARENT):
        if minimum is not None and maximum is not None and minimum > maximum:
            raise ValueError("Minimum cannot exceed maximum")
        self._minimum, self._maximum = minimum, maximum
        super().__init__(title, "" if initial is None else str(initial), digits + "-", max_length,
                         event_name=event_name, destination=destination)

    def _value(self) -> int:
        if not self._draft.removeprefix("-").isdigit():
            raise ValueError("Enter a whole number")
        value = int(self._draft)
        if self._minimum is not None and value < self._minimum:
            raise ValueError(f"Minimum: {self._minimum}")
        if self._maximum is not None and value > self._maximum:
            raise ValueError(f"Maximum: {self._maximum}")
        return value


class IPv4Editor(_Editor):
    def __init__(self, title: str, initial: str = "0.0.0.0", *,
                 event_name: str = "value.confirmed", destination: Destination = Destination.PARENT):
        address = IPv4Address(initial)
        super().__init__(title, "".join(f"{byte:03d}" for byte in address.packed), digits, 12,
                         event_name=event_name, destination=destination)

    def _edit(self, button: Button) -> None:
        if button not in (Button.KEY1, Button.KEY2):
            super()._edit(button)

    def _cells(self) -> tuple[str, int]:
        return ".".join(self._draft[i:i + 3] for i in range(0, 12, 3)), self._cursor + self._cursor // 3

    def _value(self) -> str:
        octets = [int(self._draft[i:i + 3]) for i in range(0, 12, 3)]
        if any(octet > 255 for octet in octets):
            raise ValueError("Octet must be 0-255")
        return ".".join(map(str, octets))

    def _hint(self) -> str:
        return "Arrows edit digits"


class PasswordEditor(TextEditor):
    """Pick a new character without revealing any character from the draft."""

    _candidate: int | None = None

    def _edit(self, button: Button) -> None:
        if button in (Button.UP, Button.DOWN):
            step = 1 if button == Button.UP else -1
            if self._candidate is None:
                self._candidate = 0 if step == 1 else len(self._alphabet) - 1
            else:
                self._candidate = (self._candidate + step) % len(self._alphabet)
            return
        if button == Button.KEY1:
            if self._candidate is not None and len(self._draft) < self._max_length:
                i = self._cursor
                self._draft = self._draft[:i] + self._alphabet[self._candidate] + self._draft[i:]
                self._cursor = min(i + 1, self._cursor_limit())
        else:
            super()._edit(button)
        self._candidate = None

    def _cells(self) -> tuple[str, int]:
        return "*" * len(self._draft), self._cursor

    def _hint(self) -> str:
        if self._candidate is None:
            return "^/v Pick  2 Delete"
        if len(self._draft) == self._max_length:
            return "Full: 2 Delete"
        char = self._alphabet[self._candidate]
        return f"1 Insert [{char}]" if char != " " else "1 Insert [space]"

    def _clear(self) -> None:
        self._draft = ""
        self._cursor = 0
        self._candidate = None