import unittest
from unittest.mock import Mock, patch

from remote_debugger.app import root_screen
from remote_debugger.hardware import HAT_SIZES
from remote_debugger.hardware.display import LumaDisplay
from remote_debugger.hardware.interfaces import Button
from remote_debugger.ui.drawing import HEADER, text
from remote_debugger.ui.icons import Icon
from remote_debugger.ui.menu import MenuItem, MenuScreen
from remote_debugger.ui.stack import Destination, Emission, ScreenStack, UIEvent


class MenuTests(unittest.TestCase):
    def open_menu(self, menu, size=(128, 128), on_application_event=None):
        device = Mock(size=size, mode="RGB")
        stack = ScreenStack(LumaDisplay(device), menu, on_application_event)
        return stack, device

    def test_device_menu_sections_and_network_entries(self):
        root = root_screen()
        self.assertEqual(root.title, "Remote Debugger")
        self.assertEqual([item.label for item in root.items], [
            "Status", "Debugger", "Network", "Flash from SD", "Web interface", "Device",
        ])
        network = root.items[2].open_screen()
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

    def test_device_menu_has_icons_for_every_item(self):
        root = root_screen()
        self.assertEqual(len({item.icon for item in root.items}), len(root.items))
        pending = [root]
        while pending:
            for item in pending.pop().items:
                with self.subTest(item=item.label):
                    self.assertIsInstance(item.icon, Icon)
                if item.open_screen is not None:
                    pending.append(item.open_screen())

    def test_icons_keep_contrast_and_label_spacing_while_scrolling(self):
        long_label = "A long submenu label that must be truncated on either display size"
        items = [
            MenuItem("sub", long_label, open_screen=lambda: MenuScreen("Submenu", []), icon=Icon.WIFI),
            MenuItem("plain", "No icon"),
            *(MenuItem(str(i), f"Item {i}") for i in range(10)),
            MenuItem("last", "Last item", icon=Icon.FLASH),
        ]
        for size in HAT_SIZES.values():
            with self.subTest(size=size):
                menu = MenuScreen("Mixed items", items)
                with patch("remote_debugger.ui.menu.text", wraps=text) as draw_text:
                    stack, device = self.open_menu(menu, size)
                first, second = [call.args for call in draw_text.call_args_list[:2]]
                self.assertEqual(first[3], long_label)
                self.assertEqual(second[3], "No icon")
                self.assertEqual(first[1], second[1])
                self.assertLess(first[1] + first[4], size[0] - 14)

                frame = device.display.call_args.args[0]
                self.assertEqual(frame.getpixel((13, 25)), (86, 216, 239))
                self.assertEqual(frame.getpixel((13, 27)), (23, 37, 53))
                self.assertEqual(frame.getpixel((13, 42)), (0, 0, 0))
                self.assertEqual(frame.getpixel((size[0] - 14, 30)), (0, 0, 0))
                stack.press(Button.DOWN)
                frame = device.display.call_args.args[0]
                self.assertEqual(frame.getpixel((13, 25)), (86, 216, 239))
                self.assertEqual(frame.getpixel((13, 27)), (23, 37, 53))
                self.assertEqual(frame.getpixel((13, 42)), (255, 255, 255))
                self.assertEqual(frame.getpixel((size[0] - 14, 30)), (255, 255, 255))

                for _ in range(len(items) - 2):
                    self.assertTrue(stack.press(Button.DOWN))
                self.assertGreater(menu.first_visible, 0)
                frame = device.display.call_args.args[0]
                icon_top = HEADER + (menu.selected - menu.first_visible) * 17 + 3
                self.assertEqual(frame.getpixel((13, icon_top)), (255, 198, 92))

    def test_all_device_menu_entries_are_reachable_and_back_restores_state(self):
        for size in HAT_SIZES.values():
            with self.subTest(size=size):
                root = root_screen()
                application = Mock()
                stack, device = self.open_menu(root, size, application)

                def visit(menu):
                    for index, item in enumerate(menu.items):
                        if index:
                            self.assertTrue(stack.press(Button.DOWN))
                        first = menu.first_visible
                        self.assertEqual(menu.selected, index)
                        self.assertIn(index, range(first, first + menu.visible_rows))
                        frame = device.display.call_args.args[0].tobytes()
                        if item.open_screen is not None:
                            self.assertTrue(stack.press(Button.CENTER))
                            self.assertEqual(stack.top.title, item.label)
                            self.assertIs(stack.top.parent, menu)
                            visit(stack.top)
                            self.assertTrue(stack.press(Button.LEFT))
                        else:
                            self.assertFalse(stack.press(Button.CENTER))
                        self.assertIs(stack.top, menu)
                        self.assertEqual((menu.selected, menu.first_visible), (index, first))
                        self.assertEqual(device.display.call_args.args[0].tobytes(), frame)
                    self.assertFalse(stack.press(Button.DOWN))

                self.assertFalse(stack.press(Button.UP))
                visit(root)
                self.assertFalse(stack.press(Button.LEFT))
                application.assert_not_called()

    def test_scrollbar_only_appears_for_overflow_and_tracks_scroll_position(self):
        gray = (128, 128, 128)
        white = (255, 255, 255)
        items = [MenuItem(str(i), f"Item {i}") for i in range(12)]
        for size, rows in ((HAT_SIZES["1.44"], 5), (HAT_SIZES["1.3"], 11)):
            for enabled, count in ((True, rows), (True, 12), (False, 12)):
                with self.subTest(size=size, scrollbar=enabled, count=count):
                    menu = MenuScreen("Items", items[:count], scrollbar=enabled)
                    stack, device = self.open_menu(menu, size)
                    x = size[0] - 7

                    def track_column():
                        image = device.display.call_args.args[0]
                        return [image.getpixel((x, y)) for y in range(HEADER, size[1])]

                    self.assertEqual(menu.visible_rows, rows)
                    overflow = count > rows
                    before = track_column()
                    self.assertEqual(gray in before, enabled and overflow)
                    for _ in range(count - 1):
                        self.assertTrue(stack.press(Button.DOWN))
                    self.assertEqual(menu.first_visible, max(0, count - menu.visible_rows))
                    after = track_column()
                    self.assertEqual(gray in after, enabled and overflow)
                    if enabled and overflow:
                        self.assertGreater(after.index(white), before.index(white))
                    for _ in range(count - 1):
                        self.assertTrue(stack.press(Button.UP))
                    self.assertEqual(menu.first_visible, 0)
                    self.assertEqual(track_column(), before)

    def test_empty_menu_ignores_selection_buttons_but_can_go_back(self):
        child = MenuScreen("Empty", [])
        root = MenuScreen("Root", [MenuItem("empty", "Empty", open_screen=lambda: child)])
        stack, device = self.open_menu(root)
        with patch("remote_debugger.ui.menu.text", wraps=text) as draw_text:
            self.assertTrue(stack.press(Button.CENTER))
        self.assertIn("No items", [call.args[3] for call in draw_text.call_args_list])
        device.display.reset_mock()
        for button in (Button.UP, Button.DOWN, Button.CENTER):
            self.assertFalse(stack.press(button))
        device.display.assert_not_called()
        self.assertTrue(stack.press(Button.LEFT))
        self.assertIs(stack.top, root)

    def test_menu_action_emits_once_without_navigation_or_redraw(self):
        event = UIEvent("requested", "details")
        action = MenuItem("details", "Details", emit=Emission(Destination.APPLICATION, event))
        root = MenuScreen("Actions", [action])
        application = Mock()
        stack, device = self.open_menu(root, on_application_event=application)
        self.assertFalse(stack.press(Button.CENTER))
        application.assert_called_once_with(event)
        device.display.assert_called_once()
        self.assertIs(stack.top, root)

    def test_submenu_arrow_has_a_shaft_and_head_in_both_selection_states(self):
        submenu = MenuItem("child", "Child", open_screen=lambda: MenuScreen("Child", []))
        root = MenuScreen("Root", [submenu, MenuItem("leaf", "Leaf")])
        stack, device = self.open_menu(root)

        def arrow_pixels():
            image = device.display.call_args.args[0]
            return [image.getpixel(point) for point in ((112, 30), (116, 26), (120, 30), (116, 34))]

        self.assertEqual(arrow_pixels(), [(0, 0, 0)] * 4)
        stack.press(Button.DOWN)
        self.assertEqual(arrow_pixels(), [(255, 255, 255)] * 4)
        image = device.display.call_args.args[0]
        self.assertEqual(image.getpixel((120, 47)), (255, 255, 255))

    def test_item_ids_must_be_unique_and_actions_cannot_also_open_screens(self):
        with self.assertRaises(ValueError):
            MenuScreen("Items", [MenuItem("item", "First"), MenuItem("item", "Second")])
        with self.assertRaises(ValueError):
            MenuItem("both", "Both", open_screen=lambda: MenuScreen("Child", []),
                     emit=Emission(Destination.APPLICATION, UIEvent("action")))