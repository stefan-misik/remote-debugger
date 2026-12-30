import unittest
from unittest.mock import Mock, patch

from remote_debugger.app import root_screen
from remote_debugger.hardware import HAT_SIZES
from remote_debugger.hardware.display import LumaDisplay
from remote_debugger.hardware.interfaces import Button as Key
from remote_debugger.ui.controls import Button, RowContainer, Title
from remote_debugger.ui.events import Action, Direct
from remote_debugger.ui.icons import Icon
from remote_debugger.ui.menu import MenuScreen
from remote_debugger.ui.stack import UIManager
from remote_debugger.ui.widget import Container


class MenuTests(unittest.TestCase):
    def open_menu(self, menu, size=(128, 128)):
        self.device = Mock(size=size, mode="RGB")
        self.application = Mock()
        self.ui = UIManager(LumaDisplay(self.device), menu, self.application)
        return self.ui

    @property
    def frame(self):
        return self.device.display.call_args.args[0]

    def test_device_menu_is_a_fresh_tree_of_widgets(self):
        root = root_screen()
        self.assertIsInstance(root, RowContainer)
        self.assertIsInstance(root.title, Title)
        self.assertEqual(root.title.label, "Remote Debugger")
        self.assertEqual(root.children, (root.title, *root.items))
        self.assertEqual([item.label for item in root.items], [
            "Status", "Debugger", "Network", "Flash from SD", "Web interface", "Device",
        ])
        self.assertEqual(len({item.icon for item in root.items}), len(root.items))
        network = root.items[2].open_screen()
        self.assertIsNot(network.items[0], root.items[2].open_screen().items[0])
        self.assertEqual([item.label for item in network.items], [
            "Wi-Fi", "Access point", "Connection status",
        ])
        wifi, access_point, _ = network.items
        self.assertEqual([item.label for item in wifi.open_screen().items], [
            "Scan networks", "Connect", "Enter password", "Forget network",
        ])
        self.assertEqual([item.label for item in access_point.open_screen().items], [
            "Set name", "Set password", "Start", "Stop",
        ])

    def test_all_sections_reachable_with_focus_selection_and_frame_restored(self):
        for size in HAT_SIZES.values():
            with self.subTest(size=size):
                root = root_screen()
                ui = self.open_menu(root, size)

                def visit(menu):
                    for index, item in enumerate(menu.items):
                        self.assertIsInstance(item, Button)
                        self.assertIsInstance(item.icon, Icon)
                        self.assertIs(item.parent, menu)
                        if index:
                            self.assertTrue(ui.press(Key.DOWN))
                        self.assertIs(ui.focused, menu)
                        first = menu.first_visible
                        self.assertEqual(menu.selected, index)
                        self.assertIn(index, range(first, first + menu.visible_rows))
                        frame = self.frame.tobytes()
                        if item.open_screen is not None:
                            self.assertTrue(ui.press(Key.CENTER))
                            self.assertEqual(ui.top.title.label, item.label)
                            self.assertIsNone(ui.top.parent)
                            visit(ui.top)
                            self.assertTrue(ui.press(Key.LEFT))
                        else:
                            self.assertFalse(ui.press(Key.CENTER))
                        self.assertIs(ui.top, menu)
                        self.assertEqual((menu.selected, menu.first_visible), (index, first))
                        self.assertEqual(self.frame.tobytes(), frame)
                    self.assertFalse(ui.press(Key.DOWN))

                self.assertFalse(ui.press(Key.UP))
                visit(root)
                self.assertFalse(ui.press(Key.LEFT))
                self.application.assert_not_called()

    def test_scrollbar_only_on_overflow_and_title_stays_fixed(self):
        for size in HAT_SIZES.values():
            for enabled, count in ((True, 2), (True, 15), (False, 15)):
                with self.subTest(size=size, scrollbar=enabled, count=count):
                    rows = [Button(str(i), f"Item {i}") for i in range(count)]
                    menu = MenuScreen("Items", rows, scrollbar=enabled)
                    ui = self.open_menu(menu, size)
                    title = self.frame.crop(menu.title.rect.box).tobytes()
                    self.assertEqual(menu.show_bar, enabled and count > menu.visible_rows)
                    x = size[0] - menu.margin - menu.m.pad
                    y = menu.rows_y
                    if menu.show_bar:
                        self.assertEqual(self.frame.getpixel((x, y)), (255, 255, 255))
                    with patch.object(menu, "layout", wraps=menu.layout) as layout:
                        self.assertTrue(ui.press(Key.DOWN))
                        layout.assert_not_called()
                    for _ in range(count - 2):
                        self.assertTrue(ui.press(Key.DOWN))
                    self.assertEqual(menu.first_visible, max(0, count - menu.visible_rows))
                    self.assertEqual(self.frame.crop(menu.title.rect.box).tobytes(), title)
                    if menu.show_bar:
                        self.assertEqual(self.frame.getpixel((x, y)), (128, 128, 128))
                        self.assertEqual(self.frame.getpixel((x, y + menu.viewport.height - 2)),
                                         (255, 255, 255))
                    for _ in range(count - 1):
                        self.assertTrue(ui.press(Key.UP))
                    self.assertEqual(menu.first_visible, 0)

    def test_icons_arrow_contrast_gutter_ellipsis_and_selected_detail(self):
        for size in HAT_SIZES.values():
            with self.subTest(size=size):
                label = "Identical prefix of a very long selection number "
                first = Button("one", label + "1", icon=Icon.WIFI, open_screen=Container)
                second = Button("two", label + "2", open_screen=Container)
                menu = MenuScreen(label, [first, second])
                ui = self.open_menu(menu, size)
                self.assertEqual(first.label_x, second.label_x)
                self.assertTrue(menu.title.caption.endswith("..."))
                self.assertTrue(first.caption.endswith("..."))
                self.assertEqual(first.caption, second.caption)
                self.assertTrue(menu.detail[-1].endswith("1"))
                x, y, width, height = first.rect
                m = menu.m
                tip, mid = x + width - 1 - m.pad, y + (height - 1) // 2
                icon = (x + m.pad + 5 * m.scale, y + (height - m.icon) // 2)
                for color in ((0, 0, 0), (255, 255, 255)):
                    self.assertEqual(self.frame.getpixel(icon), (86, 216, 239))
                    for dx, dy in ((0, 0), (-8, 0), (-4, -4), (-4, 4)):
                        self.assertEqual(self.frame.getpixel((tip + dx * m.scale, mid + dy * m.scale)), color)
                    ui.press(Key.DOWN)
                self.assertTrue(menu.detail[-1].endswith("2"))

    def test_empty_disabled_hidden_and_placeholder_rows(self):
        empty = MenuScreen("Empty", [])
        action = Action("run")
        disabled = Button("off", "Off", action=action, enabled=False)
        hidden = Button("hidden", "Hidden", action=action, visible=False)
        placeholder = Button("none", "No action")
        menu = MenuScreen("Root", [Button("empty", "Empty", open_screen=lambda: empty),
                                   disabled, hidden, placeholder])
        ui = self.open_menu(menu)
        self.assertTrue(ui.press(Key.CENTER))
        self.assertIsNone(empty.selected)
        for key in (Key.UP, Key.DOWN, Key.CENTER):
            self.assertFalse(ui.press(key))
        self.assertTrue(ui.press(Key.LEFT))
        self.assertTrue(ui.press(Key.DOWN))
        self.assertTrue(placeholder.selected)
        self.assertFalse(ui.press(Key.CENTER))
        ui.sendTo(disabled, Direct("activate"))
        ui.sendTo(hidden, Direct("activate"))
        self.application.assert_not_called()
        hidden.visible = True
        self.assertTrue(placeholder.selected)
        placeholder.enabled = False
        self.assertTrue(menu.items[0].selected)

    def test_action_is_a_separate_direct_activation_without_redraw(self):
        event = Action("requested", "details")
        item = Button("details", "Details", action=event)
        root = MenuScreen("Actions", [item])
        ui = self.open_menu(root)
        with patch.object(item, "onEvent", wraps=item.onEvent) as received:
            self.assertFalse(ui.press(Key.CENTER))
        received.assert_called_once_with(Direct("activate"))
        self.application.assert_called_once_with(event)
        self.device.display.assert_called_once()
        self.assertIs(ui.top, root)

    def test_hidden_subtree_gets_updates_without_frames_or_activation(self):
        row = Button("status", "Old", action=Action("run"))
        menu = MenuScreen("Status", [row])
        ui = self.open_menu(Container([menu]))
        menu.visible = False
        self.assertIsNone(self.frame.getbbox())
        self.assertFalse(ui.sendTo(row, Direct("label", "New")))
        ui.sendTo(row, Direct("activate"))
        self.application.assert_not_called()
        menu.visible = True
        self.assertEqual(row.caption, "New")
        self.assertEqual(self.device.display.call_count, 3)

    def test_selection_remains_filled_when_focus_moves(self):
        menu = MenuScreen("Items", [Button("id", "item")])
        other = Container(focusable=True)
        ui = self.open_menu(Container([menu, other]))
        self.assertIs(ui.focused, menu)
        before = self.frame.tobytes()
        ui.requestFocus(menu, other)
        self.assertIs(ui.focused, other)
        self.assertEqual(self.frame.tobytes(), before)
        self.assertEqual(self.frame.getpixel((menu.margin, menu.rows_y)), (255, 255, 255))

    def test_unique_ids_and_mutually_exclusive_actions(self):
        with self.assertRaises(ValueError):
            MenuScreen("Items", [Button("item", "First"), Button("item", "Second")])
        with self.assertRaises(ValueError):
            Button("both", "Both", open_screen=Container, action=Action("action"))
        root = self.open_menu(root_screen()).top
        with self.assertRaises(ValueError):
            root.add(Button(root.items[0].id, "Duplicate"))