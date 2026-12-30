import unittest

from PIL import Image, ImageColor, ImageDraw

from remote_debugger.ui.icons import ICON_SIZE, Icon, draw_icon


class IconTests(unittest.TestCase):
    @staticmethod
    def render(icon, scale):
        size = ICON_SIZE * scale
        image = Image.new("RGB", (size + 4, size + 4))
        draw_icon(ImageDraw.Draw(image), 2, 2, icon, scale)
        return image

    def test_small_icons_keep_original_glyphs(self):
        ink = (23, 37, 53)
        for icon in Icon:
            with self.subTest(icon=icon.name):
                image = self.render(icon, 1)
                color, glyph = icon.value
                for y, row in enumerate(glyph.split("/"), start=4):
                    for x, pixel in enumerate(row, start=4):
                        self.assertEqual(image.getpixel((x, y)),
                                         ink if pixel == "#" else ImageColor.getrgb(color))

    def test_large_icons_use_independent_glyphs_that_fit_the_tile(self):
        ink = (23, 37, 53)
        seen = set()
        for icon in Icon:
            with self.subTest(icon=icon.name):
                image = self.render(icon, 2)
                self.assertEqual(image.getbbox(), (2, 2, 24, 24))
                pixels = {(x, y) for y in range(image.height) for x in range(image.width)
                          if image.getpixel((x, y)) == ink}
                self.assertTrue(pixels)
                self.assertTrue(all(5 <= x < 21 and 5 <= y < 21 for x, y in pixels))
                rows = icon.value[1].split("/")
                doubled = {(x, y) for y in range(6, 20) for x in range(6, 20)
                           if rows[(y - 6) // 2][(x - 6) // 2] == "#"}
                self.assertNotEqual(pixels, doubled)
                signature = frozenset(pixels)
                self.assertNotIn(signature, seen)
                seen.add(signature)