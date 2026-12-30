"""Small, font-independent icons for native-resolution LCD menus."""

from enum import Enum
from functools import lru_cache

from PIL import Image, ImageDraw


ICON_SIZE = 11


class Icon(Enum):
    # Each tile has a colored background and a seven-by-seven small pictogram.
    STATUS = "#49d9a1", "..###../.#...#./.....#./....#../...#.../......./...#..."
    CHIP = "#bd9fff", ".#.#.#./.#####./##...##/.#.#.#./##...##/.#####./.#.#.#."
    WIFI = "#56d8ef", ".#####./#.....#/..###../.#...#./...#.../..#.#../...#..."
    FLASH = "#ffc65c", "...##../..##.../.##..../.#####./...##../..##.../..#...."
    WEB = "#73aaff", "..###../.#.#.#./#..#..#/#######/#..#..#/.#.#.#./..###.."
    POWER = "#ff8b89", "...#.../.#.#.#./#..#..#/#.....#/#.....#/.#...#./..###.."
    LINK = "#56d8ef", "....##./...#..#/..#.#.#/..##.#./#.#.#../#..#.../.##...."
    LOCK = "#ffc65c", "..###../.#...#./.#...#./#######/###.###/###.###/#######"
    EDIT = "#f5abde", ".....#./....###/...###./..###../.###.../.##..../##....."
    PLAY = "#49d9a1", ".#...../.##..../.####../.######/.####../.##..../.#....."
    STOP = "#ff8b89", "......./.#####./.#####./.#####./.#####./.#####./......."
    SEARCH = "#73aaff", ".###.../#...#../#...#../#...#../.####../.....#./......#"
    INFO = "#73aaff", "...#.../......./..##.../...#.../...#.../...#.../..###.."
    FILE = "#ffc65c", ".####../.#..##./.#...#./.#.#.#./.#...#./.#.#.#./.#####."
    TARGET = "#bd9fff", "...#.../.#####./.#.#.#./###.###/.#.#.#./.#####./...#..."
    TRASH = "#ff8b89", "..###../#######/......./.#####./.##.##./.##.##./.#####."
    RESTART = "#f5abde", ".....#./..####./.#...##/#.....#/#....../.#...#./..###.."


@lru_cache(maxsize=len(Icon))
def _large_glyph(icon: Icon) -> Image.Image:
    """Draw a native 16×16 pictogram for the 22×22 tile, not a doubled bitmap."""
    mask = Image.new("1", (16, 16))
    draw = ImageDraw.Draw(mask)

    def line(points, width=2):
        draw.line(points, fill=1, width=width, joint="curve")

    def arc(box, start, end, width=2):
        draw.arc(box, start, end, fill=1, width=width)

    def box(bounds, radius=2, outline=False):
        if outline:
            draw.rounded_rectangle(bounds, radius, outline=1, width=2)
        else:
            draw.rounded_rectangle(bounds, radius, fill=1)

    def dot(bounds):
        draw.ellipse(bounds, fill=1)

    def polygon(points):
        draw.polygon(points, fill=1)

    match icon:
        case Icon.STATUS:
            arc((3, 0, 12, 8), 180, 90)
            line([(8, 7), (7, 9), (7, 10)])
            dot((6, 12, 8, 14))
        case Icon.CHIP:
            box((3, 3, 12, 12), outline=True)
            for pin in (5, 8, 11):
                line((pin, 0, pin, 3), 1)
                line((pin, 12, pin, 15), 1)
                line((0, pin, 3, pin), 1)
                line((12, pin, 15, pin), 1)
            box((6, 6, 9, 9), radius=1)
        case Icon.WIFI:
            for inset in (0, 3, 6):
                arc((inset, 2 + inset, 15 - inset, 17 - inset), 215, 325)
            dot((6, 12, 9, 15))
        case Icon.FLASH:
            polygon([(9, 0), (2, 9), (7, 9), (5, 15), (14, 6), (9, 6), (11, 0)])
        case Icon.WEB:
            draw.ellipse((0, 0, 15, 15), outline=1, width=2)
            draw.ellipse((5, 0, 10, 15), outline=1)
            for y in (5, 10):
                line((2, y, 13, y), 1)
        case Icon.POWER:
            arc((1, 2, 14, 15), 302, 238)
            line((7, 0, 7, 7))
        case Icon.LINK:
            # Two interlocking links, open where their ends overlap.
            line([(8, 3), (10, 1), (12, 1), (14, 3), (14, 5), (10, 9), (8, 9)])
            line([(7, 12), (5, 14), (3, 14), (1, 12), (1, 10), (5, 6), (7, 6)])
            line((5, 10, 10, 5), 1)
        case Icon.LOCK:
            box((3, 0, 12, 10), radius=4, outline=True)
            box((1, 6, 14, 15))
            draw.ellipse((6, 8, 9, 11), fill=0)
            draw.rectangle((7, 10, 8, 13), fill=0)
        case Icon.EDIT:
            polygon([(4, 9), (11, 2), (14, 5), (7, 12), (2, 14)])
            line((12, 1, 14, 3), 1)
            draw.point((3, 12), fill=0)
        case Icon.PLAY:
            polygon([(3, 1), (14, 7), (14, 8), (3, 14)])
        case Icon.STOP:
            box((2, 2, 13, 13))
        case Icon.SEARCH:
            draw.ellipse((0, 0, 10, 10), outline=1, width=2)
            line((9, 9, 14, 14), 3)
        case Icon.INFO:
            dot((6, 0, 9, 3))
            box((6, 5, 9, 12), radius=1)
            line((4, 13, 11, 13))
        case Icon.FILE:
            line([(9, 1), (3, 1), (3, 14), (12, 14), (12, 5), (8, 1)])
            line([(8, 2), (8, 5), (12, 5)], 1)
            for y in (8, 11):
                line((5, y, 10, y), 1)
        case Icon.TARGET:
            draw.ellipse((2, 2, 13, 13), outline=1, width=2)
            for points in ((7, 0, 7, 4), (7, 11, 7, 15), (0, 7, 4, 7), (11, 7, 15, 7)):
                line(points)
            dot((7, 7, 8, 8))
        case Icon.TRASH:
            line((1, 3, 14, 3))
            line([(5, 3), (5, 1), (10, 1), (10, 3)])
            line([(3, 6), (4, 14), (11, 14), (12, 6)])
            for x in (6, 9):
                line((x, 6, x, 11), 1)
        case Icon.RESTART:
            arc((1, 1, 14, 14), 10, 315)
            polygon([(13, 0), (14, 7), (8, 5)])
    return mask


def draw_icon(draw: ImageDraw.ImageDraw, x: int, y: int, icon: Icon, scale: int = 1) -> None:
    color, _ = icon.value
    size = ICON_SIZE * scale
    draw.rounded_rectangle((x, y, x + size - 1, y + size - 1), radius=2 * scale, fill=color)
    draw_glyph(draw, x, y, icon, scale, fill="#172535")


def draw_glyph(draw: ImageDraw.ImageDraw, x: int, y: int, icon: Icon, scale: int = 1,
               *, fill="white") -> None:
    """Draw only the pictogram, leaving the surrounding pixels untouched."""
    _, glyph = icon.value
    if scale == 2:
        draw.bitmap((x + 3, y + 3), _large_glyph(icon), fill=fill)
        return
    for row, pixels in enumerate(glyph.split("/")):
        for col, pixel in enumerate(pixels):
            if pixel == "#":
                left, top = x + (2 + col) * scale, y + (2 + row) * scale
                draw.rectangle((left, top, left + scale - 1, top + scale - 1), fill=fill)