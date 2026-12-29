"""Small drawing helpers shared by the HAT screens."""

HEADER = 22


def text(draw, x, y, label, max_width, fill="white"):
    if draw.textlength(label) > max_width:
        suffix = "..."
        if draw.textlength(suffix) > max_width:
            return
        while label and draw.textlength(label + suffix) > max_width:
            label = label[:-1]
        label += suffix
    left, top, _, _ = draw.textbbox((0, 0), label)
    draw.text((x - left, y - top), label, fill=fill)


def header(draw, width, title):
    text(draw, 5, 6, title, width - 10)
    draw.line((4, HEADER - 3, width - 5, HEADER - 3), fill="white")