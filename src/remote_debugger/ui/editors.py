"""Draft-only editing. A field consumes editing keys; its root confirms or cancels."""

from ipaddress import IPv4Address
from string import ascii_letters, digits, punctuation

from ..hardware.interfaces import Button as Key
from .controls import Title
from .drawing import text
from .events import ButtonPress, Direct
from .widget import Container, Rect, Widget

PRINTABLE = " " + ascii_letters + digits + punctuation


class TextField(Widget):
    def __init__(self, draft: str, alphabet: str, max_length: int):
        super().__init__(focusable=True)
        if not alphabet or len(set(alphabet)) != len(alphabet) or not alphabet.isprintable():
            raise ValueError("Choose a nonempty alphabet of distinct printable characters")
        if max_length < 1 or len(draft) > max_length or any(c not in alphabet for c in draft):
            raise ValueError("Invalid initial value or length limit")
        self._draft = draft
        self._alphabet = alphabet
        self._max_length = max_length
        self._cursor = 0
        self.error = ""
        self.short_error = ""

    def _cursor_limit(self) -> int:
        return len(self._draft)

    def _edit(self, key: Key) -> None:
        i = self._cursor
        if key in (Key.LEFT, Key.RIGHT):
            step = 1 if key == Key.RIGHT else -1
            self._cursor = min(max(i + step, 0), self._cursor_limit())
        elif key in (Key.UP, Key.DOWN) and i < self._max_length:
            step = 1 if key == Key.UP else -1
            if i < len(self._draft):
                index = self._alphabet.index(self._draft[i]) + step
            else:
                index = 0 if step == 1 else -1
            char = self._alphabet[index % len(self._alphabet)]
            self._draft = self._draft[:i] + char + self._draft[i + 1:]
        elif key == Key.KEY1 and len(self._draft) < self._max_length:
            self._draft = self._draft[:i] + self._alphabet[0] + self._draft[i:]
        elif key == Key.KEY2 and self._draft:
            i = min(i, len(self._draft) - 1)
            self._draft = self._draft[:i] + self._draft[i + 1:]
            self._cursor = min(i, self._cursor_limit())

    def _cells(self) -> tuple[str, int]:
        return self._draft, self._cursor

    def _hint(self) -> str:
        return "1 Insert  2 Delete"

    def onEvent(self, event) -> bool:
        if not isinstance(event, ButtonPress) or event.key in (Key.CENTER, Key.KEY3):
            return False
        before = self._cells(), self._hint()
        self._edit(event.key)
        if before != (self._cells(), self._hint()):
            self.error = ""
            self.invalidateLayout()
        return True

    def layout(self, rect: Rect) -> None:
        super().layout(rect)
        self.m = m = self._metrics(rect.width)
        cells, cursor = self._cells()
        self.box = Rect(rect.x + m.pad, rect.y + m.pad, rect.width - 2 * m.pad,
                        m.height + 2 * m.pad + 2)
        width = self.box.width - 2 * m.pad
        # Measure the displayed glyphs only, including a blank insertion cell.
        widths = [max(4, m.width(char) + 2) for char in cells + " "]
        self.first_visible = 0
        extent = sum(widths[:cursor + 1])
        while extent > width and self.first_visible < cursor:
            extent -= widths[self.first_visible]
            self.first_visible += 1
        self.glyphs = []
        x = self.box.x + m.pad
        for i in range(self.first_visible, len(widths)):
            if x + widths[i] > self.box.x + self.box.width - m.pad:
                break
            self.glyphs.append((x, widths[i], cells[i:i + 1], i == cursor))
            x += widths[i]
        self.hint = m.fit(self._hint(), self.box.width)
        self.help_y = rect.y + rect.height - m.pad - 2 * m.line
        self.error_y = self.box.y + self.box.height + m.pad
        self.lines = m.wrap(self.error, self.box.width)
        if self.error_y + len(self.lines) * m.line > self.help_y:
            self.lines = m.wrap(self.short_error, self.box.width)

    def paintTo(self, canvas, rect: Rect) -> None:
        m = self.m
        x, y, _, height = self.box
        for left, w, char, cursor in self.glyphs:
            if cursor:
                canvas.rectangle((left, y + 2, left + w - 1, y + height - 3), fill="white")
            text(canvas, m, left + 1, y + m.pad + 1, char, "black" if cursor else "white")
        for i, line in enumerate(self.lines):
            text(canvas, m, x, self.error_y + i * m.line, line, "#ff998f")
        text(canvas, m, x, self.help_y, self.hint)
        text(canvas, m, x, self.help_y + m.line, "OK Done  3 Back")


class _IPv4Field(TextField):
    def _cursor_limit(self) -> int:
        return 11

    def _edit(self, key: Key) -> None:
        if key not in (Key.KEY1, Key.KEY2):
            super()._edit(key)

    def _cells(self) -> tuple[str, int]:
        cells = ".".join(self._draft[i:i + 3] for i in range(0, 12, 3))
        return cells, self._cursor + self._cursor // 3

    def _hint(self) -> str:
        return "Arrows edit digits"


class _HexField(TextField):
    """A fixed number of digits behind a 0x prefix."""

    def _cursor_limit(self) -> int:
        return self._max_length - 1

    def _edit(self, key: Key) -> None:
        if key not in (Key.KEY1, Key.KEY2):
            super()._edit(key)

    def _cells(self) -> tuple[str, int]:
        return "0x" + self._draft, self._cursor + 2

    def _hint(self) -> str:
        return "Arrows edit digits"


class _PasswordField(TextField):
    _candidate: int | None = None

    def _detach(self) -> None:
        super()._detach()
        self._draft = ""
        self._cursor = 0
        self._candidate = None
        self.hint = self._hint()

    def _edit(self, key: Key) -> None:
        if key in (Key.UP, Key.DOWN):
            step = 1 if key == Key.UP else -1
            if self._candidate is None:
                self._candidate = 0 if step == 1 else len(self._alphabet) - 1
            else:
                self._candidate = (self._candidate + step) % len(self._alphabet)
            return
        if key == Key.KEY1:
            if self._candidate is not None and len(self._draft) < self._max_length:
                i = self._cursor
                self._draft = self._draft[:i] + self._alphabet[self._candidate] + self._draft[i:]
                self._cursor += 1
        else:
            super()._edit(key)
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


class _Editor(Container):
    def __init__(self, title: str, field: TextField, event_name: str):
        self.title = Title(title)
        self.field = field
        self._event_name = event_name
        super().__init__([self.title, field])

    def layout(self, rect: Rect) -> None:
        Widget.layout(self, rect)
        x, y, width, height = rect
        header = self._metrics(width).header if self.title.visible else 0
        if self.title.visible:
            self.title.layout(Rect(x, y, width, header))
        if self.field.visible:
            self.field.layout(Rect(x, y + header, width, height - header))

    def _value(self) -> str | int:
        return self.field._draft

    def onEvent(self, event) -> bool:
        if not isinstance(event, ButtonPress):
            return False
        result = None
        if event.key == Key.CENTER:
            try:
                result = Direct(self._event_name, self._value())
            except _InvalidInput as error:
                if self.field.error != str(error):
                    self.field.error = str(error)
                    self.field.short_error = error.short
                    self.field.invalidateLayout()
                return True
        elif event.key != Key.KEY3:
            return False
        self.ui.pop(self, result)
        return True


class _InvalidInput(ValueError):
    def __init__(self, message: str, short: str):
        super().__init__(message)
        self.short = short


class TextEditor(_Editor):
    field_type = TextField

    def __init__(self, title: str, initial: str = "", *, alphabet: str = PRINTABLE,
                 max_length: int = 64, event_name: str = "value.confirmed"):
        super().__init__(title, self.field_type(initial, alphabet, max_length), event_name)


class IntegerEditor(_Editor):
    def __init__(self, title: str, initial: int | None = None, *, minimum: int | None = None,
                 maximum: int | None = None, max_length: int = 20,
                 event_name: str = "value.confirmed"):
        if minimum is not None and maximum is not None and minimum > maximum:
            raise ValueError("Minimum cannot exceed maximum")
        self._minimum, self._maximum = minimum, maximum
        draft = "" if initial is None else str(initial)
        super().__init__(title, TextField(draft, digits + "-", max_length), event_name)

    def _value(self) -> int:
        draft = self.field._draft
        if not draft.removeprefix("-").isdigit():
            raise _InvalidInput("Enter a whole number", "Use an integer")
        value = int(draft)
        if self._minimum is not None and value < self._minimum:
            raise _InvalidInput(f"Minimum: {self._minimum}", "Increase value")
        if self._maximum is not None and value > self._maximum:
            raise _InvalidInput(f"Maximum: {self._maximum}", "Reduce value")
        return value


class IPv4Editor(_Editor):
    def __init__(self, title: str, initial: str = "0.0.0.0", *, event_name: str = "value.confirmed"):
        draft = "".join(f"{byte:03d}" for byte in IPv4Address(initial).packed)
        super().__init__(title, _IPv4Field(draft, digits, 12), event_name)

    def _value(self) -> str:
        octets = [int(self.field._draft[i:i + 3]) for i in range(0, 12, 3)]
        if any(octet > 255 for octet in octets):
            raise _InvalidInput("Octet must be 0-255", "Use 0-255")
        return ".".join(map(str, octets))


class HexEditor(_Editor):
    """An unsigned 32-bit value, such as a flash address."""

    def __init__(self, title: str, initial: int = 0, *, event_name: str = "value.confirmed"):
        if not 0 <= initial <= 0xFFFF_FFFF:
            raise ValueError("Expected an unsigned 32-bit value")
        super().__init__(title, _HexField(f"{initial:08X}", "0123456789ABCDEF", 8), event_name)

    def _value(self) -> int:
        return int(self.field._draft, 16)


class PasswordEditor(TextEditor):
    field_type = _PasswordField