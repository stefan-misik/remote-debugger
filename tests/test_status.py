from ipaddress import IPv4Address
from subprocess import TimeoutExpired
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from remote_debugger.local_address import read_ipv4
from remote_debugger.ui.drawing import metrics
from remote_debugger.ui.status import GDBState, StatusSnapshot, StatusStrip
from remote_debugger.ui.widget import Rect


def _link(name, *addresses):
    return {"ifname": name, "addr_info": [{"local": address} for address in addresses]}


class LocalAddressTests(unittest.TestCase):
    @patch("remote_debugger.local_address._ip")
    def test_wifi_ap_address_works_without_a_default_route(self, ip):
        ip.return_value = [_link("wlan0", "192.168.4.1")]
        self.assertEqual(read_ipv4(preferred_interface="wlan0"), IPv4Address("192.168.4.1"))
        ip.assert_called_once_with("address", "show", "up", "scope", "global")

    @patch("remote_debugger.local_address._ip")
    def test_choose_default_route_and_preferred_source(self, ip):
        ip.side_effect = [
            [_link("eth0", "192.168.1.2"), _link("wlan0", "192.168.4.1", "192.168.4.2")],
            [{"dev": "eth0", "metric": 200},
             {"dev": "wlan0", "metric": 100, "prefsrc": "192.168.4.2"}],
        ]
        self.assertEqual(read_ipv4(), IPv4Address("192.168.4.2"))

    @patch("remote_debugger.local_address._ip")
    def test_missing_utility_timeout_and_unusable_addresses_show_no_ip(self, ip):
        for failure in (FileNotFoundError(), TimeoutExpired("ip", 1), ValueError()):
            ip.side_effect = failure
            self.assertIsNone(read_ipv4())
        ip.side_effect = None
        ip.return_value = [_link("wlan0", "169.254.1.1", "127.0.0.1", "0.0.0.0")]
        self.assertIsNone(read_ipv4(preferred_interface="wlan0"))


class StatusDrawingTests(unittest.TestCase):
    def test_network_icon_uses_foreground_only_and_gdb_shapes_are_distinct(self):
        label = "192.168.4.1"
        background = (67, 45, 99)
        for width in (128, 240):
            with self.subTest(width=width):
                m = metrics(width >= 180)
                height = max(m.line, m.icon) + 2
                icon_x = width - 2 * m.pad - m.width(label) - m.icon
                icon_y = (height - m.icon) // 2
                shapes = set()
                for state in GDBState:
                    strip = StatusStrip(StatusSnapshot(state, IPv4Address(label)))
                    image = Image.new("RGB", (width, height), background)
                    strip.paintTo(ImageDraw.Draw(image), Rect(0, 0, width, height))
                    glyph = image.crop((icon_x, icon_y, icon_x + m.icon, icon_y + m.icon))
                    self.assertEqual({color for _, color in glyph.getcolors()},
                                     {background, (255, 255, 255)})
                    self.assertEqual(glyph.getpixel((0, 0)), background)
                    shapes.add(tuple(image.getpixel((x, y)) != background
                                     for y in range(height) for x in range(m.icon + m.pad)))
                self.assertEqual(len(shapes), len(GDBState))