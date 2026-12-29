"""Small, font-independent icons for native-resolution LCD menus."""

from enum import Enum

from PIL.ImageDraw import ImageDraw


ICON_SIZE = 11


class Icon(Enum):
    # Each tile has a colored background and a seven-by-seven pictogram.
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


def draw_icon(draw: ImageDraw, x: int, y: int, icon: Icon) -> None:
    color, glyph = icon.value
    draw.rounded_rectangle((x, y, x + ICON_SIZE - 1, y + ICON_SIZE - 1), radius=2, fill=color)
    draw.point([
        (x + 2 + col, y + 2 + row)
        for row, pixels in enumerate(glyph.split("/"))
        for col, pixel in enumerate(pixels)
        if pixel == "#"
    ], fill="#172535")