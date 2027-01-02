import unittest
from unittest.mock import Mock, patch

from PIL import Image

from remote_debugger.hardware import HAT_SIZES
from remote_debugger.hardware.display import LumaDisplay
from remote_debugger.hardware.interfaces import Button as Key
from remote_debugger.ui.controls import Button
from remote_debugger.ui.drawing import metrics, text
from remote_debugger.ui.editors import HexEditor, IPv4Editor, IntegerEditor, PasswordEditor, TextEditor
from remote_debugger.ui.events import Action, Direct, FocusGained
from remote_debugger.ui.menu import MenuScreen
from remote_debugger.ui.stack import UIManager, paint
from remote_debugger.ui.status import StatusStrip, draw_glyph
from remote_debugger.ui.widget import Container


class EditorTests(unittest.TestCase):
    def open(self, editor, size=(128, 128)):
        self.device = Mock(size=size, mode="RGB")
        self.parent = Container()
        self.ui = UIManager(LumaDisplay(self.device), self.parent)
        self.parent.onEvent = Mock(return_value=False)
        self.ui.push(self.parent, editor, recipient=self.parent)
        self.assertIs(self.ui.focused, editor.field)
        self.parent.onEvent.reset_mock()

    def press(self, *keys):
        for key in keys:
            self.ui.press(key)

    @property
    def results(self):
        return [args[0] for args, _ in self.parent.onEvent.call_args_list if isinstance(args[0], Direct)]

    def test_menu_opens_editor_and_updates_labels_in_one_frame_after_focus(self):
        device = Mock(size=(128, 128), mode="RGB")
        application = Mock()
        order = []

        class Settings(MenuScreen):
            def onEvent(self, event):
                if isinstance(event, FocusGained):
                    order.append("focus")
                if isinstance(event, Direct):
                    order.append("result")
                    self.title.label = "Saved"
                    self.items[1].label = event.value
                    self.ui.sendAction(Action("apply", event.value))
                    return True
                return super().onEvent(event)

        menu = Settings("Settings", [Button("info", "Information"),
                        Button("name", "Edit name", open_screen=lambda: TextEditor(
                            "Name", "a", alphabet="ab"))])
        self.ui = UIManager(LumaDisplay(device), menu, application)
        self.press(Key.DOWN, Key.CENTER, Key.UP)
        order.clear()
        device.display.reset_mock()
        self.press(Key.CENTER)
        self.assertIs(self.ui.top, menu)
        self.assertEqual(menu.selected, 1)
        self.assertEqual(order, ["focus", "result"])
        self.assertEqual((menu.title.caption, menu.items[1].caption), ("Saved", "b"))
        device.display.assert_called_once()
        application.assert_called_once_with(Action("apply", "b"))

    def test_scale_override_applies_to_menu_and_editor_widgets(self):
        for hat, scale in (("1.44", 2), ("1.3", 1)):
            with self.subTest(hat=hat, scale=scale):
                device = Mock(size=HAT_SIZES[hat], mode="RGB")
                editor = TextEditor("Name", "a")
                row = Button("name", "Edit name", open_screen=lambda: editor)
                menu = MenuScreen("Settings", [row], header=StatusStrip())
                expected = metrics(scale == 2)
                with patch("remote_debugger.ui.status.draw_glyph", wraps=draw_glyph) as glyph:
                    ui = UIManager(LumaDisplay(device), menu, ui_scale=scale)
                self.assertIs(menu.m, expected)
                self.assertIs(menu.title.m, expected)
                self.assertIs(row.m, expected)
                self.assertEqual(menu.header.rect.height, max(expected.line, expected.icon) + 2)
                self.assertEqual([call.args[4] for call in glyph.call_args_list], [scale, scale])
                ui.press(Key.CENTER)
                self.assertIs(ui.top, editor)
                self.assertIs(editor.title.m, expected)
                self.assertIs(editor.field.m, expected)
                self.assertEqual(editor.field.rect.y, expected.header)

    def test_text_confirm_cancel_and_consumed_boundaries(self):
        editor = TextEditor("Name", "a", alphabet="abc", max_length=2)
        self.open(editor)
        with patch.object(editor, "onEvent", wraps=editor.onEvent) as handler:
            self.assertFalse(self.ui.press(Key.LEFT))
            handler.assert_not_called()
        self.press(Key.RIGHT, Key.UP, Key.UP, Key.KEY1, Key.CENTER)
        self.assertIs(self.ui.top, self.parent)
        self.assertEqual(self.results, [Direct("value.confirmed", "ab")])
        self.open(TextEditor("Name", "a", alphabet="abc"))
        self.press(Key.UP, Key.KEY3)
        self.assertIs(self.ui.top, self.parent)
        self.assertEqual(self.results, [])
        with self.assertRaises(ValueError):
            TextEditor("Name", alphabet="aa")
        with self.assertRaises(ValueError):
            TextEditor("Name", "abc", max_length=2)

    def test_integer_validation_and_custom_result(self):
        editor = IntegerEditor("Count", -3, minimum=-2, maximum=3, event_name="count")
        self.open(editor)
        self.press(Key.CENTER)
        self.assertIs(self.ui.top, editor)
        self.assertTrue(editor.field.lines)
        self.assertFalse(self.ui.press(Key.CENTER))
        self.assertEqual(self.results, [])
        self.press(Key.RIGHT, Key.DOWN, Key.CENTER)
        self.assertEqual(self.results, [Direct("count", -2)])
        self.assertIs(self.ui.top, self.parent)
        with self.assertRaises(ValueError):
            IntegerEditor("Count", minimum=4, maximum=1)

    def test_ipv4_fixed_fields_invalid_octet_and_normalized_output(self):
        for size in HAT_SIZES.values():
            with self.subTest(size=size):
                editor = IPv4Editor("Address", "255.0.1.2")
                self.open(editor, size)
                self.assertEqual(editor.field._cells(), ("255.000.001.002", 0))
                self.press(Key.UP, Key.CENTER)
                self.assertIs(self.ui.top, editor)
                self.assertEqual(self.results, [])
                self.press(Key.DOWN, Key.KEY1, Key.KEY2, Key.RIGHT, Key.RIGHT, Key.RIGHT)
                self.assertEqual(editor.field._cells()[1], 4)
                self.press(Key.CENTER)
                self.assertEqual(self.results, [Direct("value.confirmed", "255.0.1.2")])
                self.assertEqual(self.device.display.call_args.args[0].size, size)

    def test_hex_keeps_eight_digits_and_returns_a_number(self):
        for size in HAT_SIZES.values():
            with self.subTest(size=size):
                editor = HexEditor("Address", 0x0800_0000)
                self.open(editor, size)
                self.assertEqual(editor.field._cells(), ("0x08000000", 2))
                self.press(Key.KEY1, Key.KEY2, Key.DOWN, *[Key.RIGHT] * 9, Key.UP)
                self.assertEqual(editor.field._cells(), ("0xF8000001", 9))
                self.assertEqual(len(editor.field.glyphs), len("0xF8000001") + 1)
                self.press(Key.CENTER)
                self.assertEqual(self.results, [Direct("value.confirmed", 0xF800_0001)])
        for value in (-1, 1 << 32):
            with self.assertRaises(ValueError):
                HexEditor("Address", value)

    def test_editor_shows_cursor_without_focus_outline(self):
        for size in HAT_SIZES.values():
            with self.subTest(size=size):
                editor = TextEditor("Name")
                self.open(editor, size)
                frame = self.device.display.call_args.args[0]
                x, y, width, _ = editor.field.box
                self.assertIsNone(frame.crop((x, y, x + width, y + 1)).getbbox())
                cursor_x = editor.field.glyphs[0][0]
                self.assertEqual(frame.getpixel((cursor_x, y + 2)), (255, 255, 255))

    def test_long_invalid_draft_keeps_end_cursor_and_correction_with_pure_paint(self):
        for size in HAT_SIZES.values():
            with self.subTest(size=size):
                editor = IntegerEditor("Count", 10**39, maximum=12345678901234567890, max_length=40)
                self.open(editor, size)
                self.press(*([Key.RIGHT] * 40), Key.CENTER)
                field = editor.field
                self.assertGreater(field.first_visible, 0)
                x, width, glyph, cursor = field.glyphs[-1]
                self.assertEqual((glyph, cursor), ("", True))
                self.assertLessEqual(x + width, field.box.x + field.box.width)
                self.assertTrue(field.lines)
                self.assertTrue(all(field.m.width(line) <= field.box.width for line in field.lines))
                self.assertLessEqual(field.error_y + len(field.lines) * field.m.line, field.help_y)
                state = vars(field).copy()
                frames = [Image.new("RGB", size) for _ in range(2)]
                for frame in frames:
                    paint(editor, frame)
                self.assertEqual(frames[0].tobytes(), frames[1].tobytes())
                self.assertEqual(vars(field), state)
                self.assertFalse(self.ui.press(Key.RIGHT))

    def test_oversized_bound_has_a_short_corrective_message(self):
        editor = IntegerEditor("Count", 1, minimum=10**160, max_length=170)
        self.open(editor)
        self.press(Key.CENTER)
        self.assertEqual(editor.field.lines, ["Increase value"])

    def test_password_preserved_on_cover_but_cleared_on_programmatic_pop(self):
        editor = PasswordEditor("Password", "sample")
        self.open(editor)
        modal = Container()
        self.ui.push(editor, modal)
        self.ui.pop(modal)
        self.assertEqual(editor.field._cells(), ("******", 0))
        self.ui.pop(editor)
        self.assertEqual(editor.field._draft, "")

    def test_password_picker_never_draws_or_measures_the_saved_draft(self):
        for size in HAT_SIZES.values():
            with self.subTest(size=size):
                editor = PasswordEditor("Password", "bb", alphabet="ab")
                m = metrics(size[0] >= 180)
                with (patch("remote_debugger.ui.editors.text", wraps=text) as draw_text,
                      patch.object(m, "width", wraps=m.width) as measure):
                    self.open(editor, size)
                    self.press(Key.UP, Key.KEY1)
                    self.assertEqual(editor.field._cells(), ("***", 1))
                    self.assertIsNone(editor.field._candidate)
                    self.press(Key.CENTER)
                labels = [args[4] for args, _ in draw_text.call_args_list]
                self.assertIn("*", labels)
                self.assertIn("1 Insert [a]", labels)
                self.assertNotIn("b", labels)
                self.assertNotIn("b", [args[0] for args, _ in measure.call_args_list])
                event, = self.results
                self.assertEqual(event.value, "abb")
                self.assertNotIn(event.value, repr(event))
                self.assertEqual(editor.field._draft, "")
                editor = PasswordEditor("Password", "bb")
                self.open(editor, size)
                self.press(Key.UP, Key.KEY3)
                self.assertEqual(editor.field._draft, "")
                self.assertEqual(self.results, [])