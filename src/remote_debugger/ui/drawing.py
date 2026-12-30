"""Pixel metrics and line breaking shared by controls and editors."""

from functools import lru_cache

from PIL import ImageFont

from .icons import ICON_SIZE


class Metrics:
    def __init__(self, large: bool):
        size = 17 if large else 11
        try:
            self.font = ImageFont.load_default(size=size)
        except TypeError:  # Pillow before 10.1
            try:
                self.font = ImageFont.truetype("DejaVuSans.ttf", size)
            except OSError:
                self.font = ImageFont.load_default()
        _, self.top, _, bottom = self.font.getbbox("Ag|_()")
        self.height = bottom - self.top
        self.line = self.height + 3
        self.scale = 2 if large else 1
        self.pad = 4 if large else 3
        self.icon = ICON_SIZE * self.scale
        self.row = max(self.height, self.icon) + self.pad * 2 + 1
        self.header = self.row + 4

    def width(self, label: str) -> int:
        left, _, right, _ = self.font.getbbox(label)
        return right - left

    def fit(self, label: str, width: int) -> str:
        if self.width(label) <= width:
            return label
        if self.width("...") > width:
            return ""
        low, high = 0, len(label)
        while high - low > 1:
            mid = (low + high) // 2
            if self.width(label[:mid] + "...") <= width:
                low = mid
            else:
                high = mid
        return label[:low] + "..."

    def wrap(self, label: str, width: int) -> list[str]:
        lines = []
        while label:
            end = 1
            while end < len(label) and self.width(label[:end + 1]) <= width:
                end += 1
            if end < len(label):
                end = label.rfind(" ", 0, end + 1) if " " in label[:end + 1] else end
            lines.append(label[:end])
            label = label[end:].lstrip()
        return lines


@lru_cache(maxsize=2)
def metrics(large: bool) -> Metrics:
    return Metrics(large)


def text(canvas, m: Metrics, x: int, y: int, label: str, fill="white") -> None:
    left = m.font.getbbox(label)[0]
    canvas.text((x - left, y - m.top), label, font=m.font, fill=fill)