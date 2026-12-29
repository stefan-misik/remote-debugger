import unittest

from remote_debugger.hardware.interfaces import Button
from remote_debugger.menu import ROOT, MenuNavigation


class MenuTests(unittest.TestCase):
    def test_planned_sections_and_network_entries(self):
        self.assertEqual([item.label for item in ROOT.children], [
            "Status", "Debugger", "Network", "Flash from SD", "Web interface", "Device",
        ])
        wifi, access_point, status = ROOT.children[2].children
        self.assertEqual([item.label for item in wifi.children], [
            "Scan networks", "Connect", "Enter password", "Forget network",
        ])
        self.assertEqual([item.label for item in access_point.children], [
            "Set name", "Set password", "Start", "Stop",
        ])
        self.assertEqual(status.label, "Connection status")

    def test_all_entries_are_reachable_and_leaves_are_inert(self):
        navigation = MenuNavigation(2)

        def visit(menu):
            for index, item in enumerate(menu.children):
                if index:
                    self.assertTrue(navigation.handle(Button.DOWN))
                before = navigation.view
                self.assertEqual(before.selected, index)
                self.assertLessEqual(before.first_visible, index)
                self.assertLess(index, before.first_visible + navigation.visible_rows)
                if item.children:
                    self.assertTrue(navigation.handle(Button.CENTER))
                    self.assertIs(navigation.view.menu, item)
                    visit(item)
                    self.assertTrue(navigation.handle(Button.LEFT))
                else:
                    self.assertFalse(navigation.handle(Button.CENTER))
                self.assertEqual(navigation.view, before)
            self.assertFalse(navigation.handle(Button.DOWN))

        visit(ROOT)

    def test_bounds_and_scrolling_back_up(self):
        navigation = MenuNavigation(2)
        for button in (Button.UP, Button.LEFT, Button.RIGHT, Button.KEY1, Button.KEY2, Button.KEY3):
            self.assertFalse(navigation.handle(button))
        for _ in range(3):
            self.assertTrue(navigation.handle(Button.DOWN))
        self.assertEqual(navigation.view.first_visible, 2)
        for _ in range(3):
            self.assertTrue(navigation.handle(Button.UP))
        self.assertEqual(navigation.view.first_visible, 0)
        self.assertFalse(navigation.handle(Button.UP))