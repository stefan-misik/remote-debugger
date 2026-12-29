import unittest
from unittest.mock import Mock, patch

from remote_debugger.hardware import HAT_SIZES
from remote_debugger.hardware.display import LumaDisplay
from remote_debugger.hardware.interfaces import Button
from remote_debugger.ui.drawing import text
from remote_debugger.ui.editors import IntegerEditor, IPv4Editor, PasswordEditor, TextEditor
from remote_debugger.ui.menu import MenuItem, MenuScreen
from remote_debugger.ui.stack import Destination, Emission, Response, Screen, ScreenStack, UIEvent


class RecordingScreen(Screen):
    def __init__(self):
        self.draw = Mock()
        self.button_response = Response()
        self.event_response = Response(changed=True)
        self.events = []
        self.buttons = []

    def render(self, display):
        self.draw(display)

    def on_button(self, button):
        self.buttons.append(button)
        return self.button_response

    def on_event(self, event):
        self.events.append(event)
        return self.event_response


class StackTests(unittest.TestCase):
    def setUp(self):
        self.display = Mock()
        self.root, self.child = RecordingScreen(), RecordingScreen()
        self.application = Mock()
        self.stack = ScreenStack(self.display, self.root, self.application)
        self.root.button_response = Response(push=self.child)
        self.stack.press(Button.CENTER)

    def test_only_top_renders_and_buttons_are_not_bubbled(self):
        self.assertIs(self.child.parent, self.root)
        self.assertIsNone(self.root.parent)
        self.assertFalse(self.stack.press(Button.UP))
        self.assertEqual(self.root.buttons, [Button.CENTER])
        self.assertEqual(self.child.buttons, [Button.UP])
        self.root.draw.assert_called_once_with(self.display)
        self.child.draw.assert_called_once_with(self.display)

    def test_pop_delivers_to_parent_and_can_forward_to_app(self):
        original = UIEvent("confirmed", "example")
        forwarded = UIEvent("apply", "example")
        self.child.button_response = Response(pop=True, emit=Emission(Destination.PARENT, original))
        self.root.event_response = Response(emit=Emission(Destination.APPLICATION, forwarded))
        self.assertTrue(self.stack.press(Button.CENTER))
        self.assertIs(self.stack.top, self.root)
        self.assertIsNone(self.child.parent)
        self.assertEqual(self.root.events, [original])
        self.application.assert_called_once_with(forwarded)
        self.assertEqual(self.root.draw.call_count, 2)
        self.child.draw.assert_called_once()
        self.assertFalse(self.stack.update(self.child, UIEvent("stale")))
        self.assertEqual(self.child.events, [])

    def test_application_update_does_not_render_inactive_screen(self):
        update = UIEvent("status", "ready")
        self.root.event_response = Response(changed=True, push=RecordingScreen())
        self.assertFalse(self.stack.update(self.root, update))
        self.assertIs(self.stack.top, self.child)
        self.assertEqual(self.root.events, [update])
        self.root.draw.assert_called_once()
        self.assertTrue(self.stack.update(self.child, update))
        self.assertEqual(self.child.draw.call_count, 2)


class EditorTests(unittest.TestCase):
    def open(self, editor, size=(128, 128)):
        self.device = Mock(size=size, mode="RGB")
        self.application = Mock()
        self.parent = RecordingScreen()
        self.parent.button_response = Response(push=editor)
        self.stack = ScreenStack(LumaDisplay(self.device), self.parent, self.application)
        self.stack.press(Button.CENTER)

    def press(self, *buttons):
        for button in buttons:
            self.stack.press(button)

    def test_menu_opens_editor_and_restores_selection_after_confirmation(self):
        device = Mock(size=(128, 128), mode="RGB")
        received = Mock()
        menu = MenuScreen("Settings", [
            MenuItem("info", "Information"),
            MenuItem("name", "Edit name", open_screen=lambda: TextEditor(
                "Name", "a", alphabet="ab", destination=Destination.APPLICATION)),
        ])
        self.stack = ScreenStack(LumaDisplay(device), menu, received)
        self.press(Button.DOWN, Button.CENTER, Button.UP, Button.CENTER)
        self.assertIs(self.stack.top, menu)
        self.assertEqual(menu.selected, 1)
        received.assert_called_once_with(UIEvent("value.confirmed", "b"))

    def test_text_confirms_to_parent_and_cancels_without_value(self):
        self.open(TextEditor("Name", "a", alphabet="abc", max_length=2))
        self.press(Button.RIGHT, Button.UP, Button.UP, Button.CENTER)
        self.assertIs(self.stack.top, self.parent)
        self.assertEqual(self.parent.events, [UIEvent("value.confirmed", "ab")])
        self.application.assert_not_called()

        self.open(TextEditor("Name", "a", alphabet="abc"))
        self.press(Button.UP, Button.KEY3)
        self.assertIs(self.stack.top, self.parent)
        self.assertEqual(self.parent.events, [])
        self.application.assert_not_called()

    def test_integer_validation_and_explicit_application_destination(self):
        editor = IntegerEditor("Count", -3, minimum=-2, maximum=3,
                               event_name="count", destination=Destination.APPLICATION)
        self.open(editor)
        self.press(Button.CENTER)
        self.assertIs(self.stack.top, editor)
        self.application.assert_not_called()
        self.press(Button.RIGHT, Button.DOWN, Button.CENTER)
        self.application.assert_called_once_with(UIEvent("count", -2))
        self.assertEqual(self.parent.events, [])
        self.assertIs(self.stack.top, self.parent)

    def test_ipv4_rejects_an_invalid_octet_and_normalizes_output(self):
        for size in HAT_SIZES.values():
            with self.subTest(size=size):
                editor = IPv4Editor("Address", "255.0.1.2")
                self.open(editor, size)
                self.press(Button.UP, Button.CENTER)
                self.assertIs(self.stack.top, editor)
                self.assertEqual(self.parent.events, [])
                self.press(Button.DOWN, Button.KEY2, Button.CENTER)
                self.assertEqual(self.parent.events, [UIEvent("value.confirmed", "255.0.1.2")])
                (image,), _ = self.device.display.call_args
                self.assertEqual(image.size, size)

    def test_password_picker_never_draws_the_saved_draft(self):
        editor = PasswordEditor("Password", "bb", alphabet="ab")
        with patch("remote_debugger.ui.editors.text", wraps=text) as draw_text:
            self.open(editor)
            self.press(Button.UP, Button.KEY1, Button.CENTER)
        labels = [args[3] for args, _ in draw_text.call_args_list]
        self.assertIn("*", labels)
        self.assertIn("1 Insert [a]", labels)
        self.assertNotIn("b", labels)
        event, = self.parent.events
        self.assertEqual(event.value, "abb")
        self.assertNotIn(event.value, repr(event))