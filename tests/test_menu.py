from ipaddress import IPv4Address
import unittest
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

from fakes import home
from remote_debugger.hardware import HAT_SIZES
from remote_debugger.hardware.display import LumaDisplay
from remote_debugger.hardware.interfaces import Button as Key
from remote_debugger.lcd import CALL
from remote_debugger.ui.controls import Button, RowContainer, Title
from remote_debugger.ui.drawing import text, text_mask, viewport_text
from remote_debugger.ui.events import Action, Direct, Notification
from remote_debugger.ui.icons import Icon
from remote_debugger.ui.menu import MenuScreen
from remote_debugger.ui.stack import UIManager
from remote_debugger.ui.status import GDBState, STATUS_CHANGED, StatusSnapshot, StatusStrip
from remote_debugger.ui.widget import Container


class MenuTests(unittest.TestCase):
    def open_menu(self, menu, size=(128, 128), **options):
        self.device = Mock(size=size, mode="RGB")
        self.application = Mock()
        self.ui = UIManager(LumaDisplay(self.device), menu, self.application, **options)
        return self.ui

    @property
    def frame(self):
        return self.device.display.call_args.args[0]

    def test_device_menu_is_a_fresh_tree_of_widgets(self):
        root = home()
        self.assertIsInstance(root, RowContainer)
        self.assertIsInstance(root.title, Title)
        self.assertEqual(root.title.label, "Remote Debugger")
        self.assertEqual(root.children, (root.header, root.title, *root.items))
        start = next(i for i, item in enumerate(root.items) if item.id == "status")
        sections = root.items[start:]
        self.assertEqual([item.label for item in sections], [
            "Status", "Debugger", "Network", "Flash from SD", "Web interface", "Device",
        ])
        self.assertEqual(len({item.icon for item in sections}), len(sections))
        network = sections[2].open_screen()
        self.assertIsNot(network.items[0], sections[2].open_screen().items[0])
        self.assertEqual([item.label for item in network.items], [
            "Wi-Fi", "Access point", "Connection status",
        ])
        wifi, access_point, _ = network.items
        self.assertEqual([item.label for item in wifi.open_screen().items], [
            "Scan networks", "Known networks",
        ])
        self.assertEqual([item.label for item in access_point.open_screen().items], [
            "Start", "Show password", "Set name", "Set password",
        ])

    def test_home_strip_fits_longest_ipv4_and_stays_pinned(self):
        address = "255.255.255.255"
        for size in HAT_SIZES.values():
            with self.subTest(size=size):
                root = home(StatusSnapshot(address=IPv4Address(address)))
                ui = self.open_menu(root, size)
                self.assertIs(ui.focused, root)
                self.assertIsInstance(root.header, StatusStrip)
                self.assertFalse(root.header.focusable)
                strip = root.header.rect
                title = root.title.rect
                self.assertEqual(strip.y, 0)
                self.assertEqual(root.m.fit(address, size[0] - 4 * root.m.pad - 2 * root.m.icon), address)
                self.assertEqual(title.y, strip.y + strip.height)
                self.assertEqual(title.height, root.m.header)
                self.assertEqual(root.rows_y, title.y + title.height)
                pinned_bounds = (0, 0, size[0], root.rows_y)
                pinned = self.frame.crop(pinned_bounds).tobytes()
                for _ in root.items[1:]:
                    ui.press(Key.DOWN)
                self.assertGreater(root.first_visible, 0)
                self.assertEqual(self.frame.crop(pinned_bounds).tobytes(), pinned)

    def test_status_changes_repaint_without_layout_and_reach_covered_home(self):
        root = home()
        ui = self.open_menu(root)
        address = IPv4Address("192.168.4.1")
        initial = self.frame.crop(root.header.rect.box).tobytes()
        event = Notification(STATUS_CHANGED, StatusSnapshot(GDBState.LISTENING, address))
        with patch.object(root, "layout", wraps=root.layout) as layout:
            self.assertTrue(ui.broadcastEvent(event))
            self.assertNotEqual(self.frame.crop(root.header.rect.box).tobytes(), initial)
            self.assertFalse(ui.broadcastEvent(event))
            layout.assert_not_called()
        ui.press(Key.CENTER)
        self.assertIsNone(ui.top.header)
        frames = self.device.display.call_count
        offline = StatusSnapshot(GDBState.ERROR)
        ui.broadcastEvent(Notification(STATUS_CHANGED, offline))
        self.assertEqual(self.device.display.call_count, frames)
        self.assertTrue(ui.press(Key.LEFT))
        self.assertEqual(root.header.snapshot, offline)

    def test_all_sections_reachable_with_focus_selection_and_frame_restored(self):
        for size in HAT_SIZES.values():
            with self.subTest(size=size):
                root = home()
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
                # Rows without a screen of their own only ask the application.
                self.assertEqual({call.args[0].name for call in self.application.call_args_list}, {CALL})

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

    def test_unselected_overflow_fades_only_inside_the_label_area(self):
        for size in HAT_SIZES.values():
            for enabled, color in [(True, 'white'), (False, '#8998a5')]:
                with self.subTest(size=size, enabled=enabled):
                    row = Button('long', 'W' * 40, icon=Icon.WIFI,
                                 open_screen=Container, enabled=enabled)
                    ui = self.open_menu(MenuScreen('Menu', [Button('top', 'Top'), row]), size)
                    x, y, width, height = row.rect
                    start = row.label_x
                    end = start + row._label_width
                    band = 3 * row.m.pad
                    full = Image.new('RGB', size)
                    actual = self.frame
                    text(ImageDraw.Draw(full), row.m, start, y + (height - row.m.height) // 2,
                         row.label, color)
                    before_fade = (start, y, end - band, y + height)
                    self.assertIsNotNone(full.crop(before_fade).getbbox())
                    self.assertEqual(actual.crop(before_fade), full.crop(before_fade))
                    faded = (end - band, y, end, y + height)
                    self.assertNotEqual(actual.crop(faded), full.crop(faded))
                    self.assertIsNotNone(actual.crop(faded).getbbox())
                    self.assertIsNone(actual.crop((end - 1, y, end, y + height)).getbbox())
                    ui.sendTo(row, Direct('label', ''))
                    for bounds in [(x, y, start, y + height), (end, y, x + width, y + height)]:
                        self.assertEqual(actual.crop(bounds), self.frame.crop(bounds))

    def test_selected_overflow_reuses_full_text_mask_at_both_scales(self):
        for scale in (1, 2):
            with self.subTest(scale=scale), patch(
                    'remote_debugger.ui.controls.text_mask', wraps=text_mask) as rasterize:
                clock = Mock(return_value=0.0)
                row = Button('long', 'Scrolling label: Ag|_() ' * 2, open_screen=Container)
                menu = MenuScreen('Menu', [row])
                ui = self.open_menu(menu, clock=clock, ui_scale=scale)
                mask = row._scroll_mask
                _, y, _, height = row.rect
                width = row._label_width
                bounds = (row.label_x, y, row.label_x + width, y + height)
                self.assertEqual(mask.size, (row.m.width(row.label), height))

                def check_frame(offset):
                    expected = Image.new('RGB', (width, height))
                    canvas = ImageDraw.Draw(expected)
                    canvas.rectangle((0, 0, width - 1, height - 2), fill='white')
                    viewport_text(canvas, row.m, 0, 0, width, height, row.label,
                                  'black', offset=offset)
                    self.assertEqual(self.frame.crop(bounds), expected)
                    self.assertIs(row._scroll_mask, mask)

                check_frame(0)
                clock.return_value += Button.SCROLL_PAUSE
                ui._animate_if_due()
                self.assertEqual(row._scroll_offset, scale)
                check_frame(scale)

                menu.invalidateLayout()
                ui.press(Key.UP)
                self.assertEqual(row._scroll_offset, scale)
                check_frame(scale)

                for _ in range((row._overflow - 1) // scale):
                    clock.return_value += 1.0
                    ui._animate_if_due()
                self.assertEqual(row._scroll_offset, row._overflow)
                check_frame(row._overflow)
                clock.return_value += Button.SCROLL_PAUSE
                ui._animate_if_due()
                check_frame(row._overflow - scale)
                rasterize.assert_called_once_with(row.m, row.m.width(row.label), height, row.label)
                row.selected = False
                self.assertIsNone(row._scroll_mask)

    def test_scroll_restarts_on_label_change_and_after_cover(self):
        clock = Mock(return_value=0.0)
        row = Button('long', 'Scrolling label ' * 3, open_screen=lambda: MenuScreen('Child', []))
        menu = MenuScreen('Menu', [row, Button('short', 'Short')])
        ui = self.open_menu(menu, clock=clock)
        startup = self.frame.copy()
        clock.return_value = 1.0
        ui._animate_if_due()
        self.assertEqual(row._scroll_offset, 1)
        self.assertNotEqual(self.frame, startup)
        menu.invalidateLayout()
        ui.press(Key.UP)
        self.assertEqual(row._scroll_offset, 1)
        ui.press(Key.CENTER)
        self.assertIsNone(row._scroll_offset)
        self.assertIsNone(row._scroll_mask)
        self.assertIsNone(ui._animation_delay())
        clock.return_value = 10.0
        ui.press(Key.LEFT)
        self.assertEqual(self.frame, startup)
        self.assertEqual(ui._animation_delay(), 1.0)
        clock.return_value = 11.0
        ui._animate_if_due()
        self.assertEqual(row._scroll_offset, 1)
        original_mask = row._scroll_mask
        ui.sendTo(row, Direct('label', 'Replacement label ' * 3))
        self.assertIsNone(row._scroll_offset)
        replacement_mask = row._scroll_mask
        self.assertIsNotNone(replacement_mask)
        self.assertIsNot(replacement_mask, original_mask)
        self.assertEqual(ui._animation_delay(), 1.0)
        ui.press(Key.DOWN)
        self.assertIsNone(row._scroll_mask)
        self.assertIsNone(ui._animation_delay())
        ui.press(Key.UP)
        self.assertIsNotNone(row._scroll_mask)
        self.assertIsNot(row._scroll_mask, replacement_mask)
        self.assertEqual(ui._animation_delay(), 1.0)
        row.enabled = False
        self.assertIsNone(row._scroll_mask)
        self.assertIsNone(ui._animation_delay())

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
        root = self.open_menu(home()).top
        with self.assertRaises(ValueError):
            root.add(Button(root.items[0].id, "Duplicate"))