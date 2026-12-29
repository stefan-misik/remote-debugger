from inspect import isabstract
import os
import sys
from types import ModuleType
import unittest
from unittest.mock import MagicMock, Mock, patch

from remote_debugger.app import main, run
from remote_debugger.hardware import HAT_SIZES, open_devices
from remote_debugger.hardware.display import LumaDisplay
from remote_debugger.hardware.interfaces import Button, Display, Input
from remote_debugger.hardware.pi import create_lcd
from remote_debugger.ui.menu import MenuScreen


class _Buttons(Input):
    def __init__(self, presses=()):
        self._presses = presses

    def presses(self):
        return iter(self._presses)


class DisplayTests(unittest.TestCase):
    def test_device_contracts_are_abstract(self):
        self.assertTrue(isabstract(Display))
        self.assertTrue(isabstract(Input))

    def test_display_exposes_original_device(self):
        device = Mock()
        display = LumaDisplay(device)
        self.assertIsInstance(display, Display)
        self.assertIs(display.device, device)

    def test_menu_renders_within_both_native_sizes(self):
        for width, height in HAT_SIZES.values():
            with self.subTest(size=(width, height)):
                device = Mock(
                    width=width, height=height, size=(width, height),
                    mode="RGB",
                )
                run(LumaDisplay(device), _Buttons())
                device.display.assert_called_once()
                (image,), _ = device.display.call_args
                self.assertEqual(image.size, (width, height))
                left, top, right, bottom = image.getbbox()
                self.assertGreater(left, 0)
                self.assertGreater(top, 0)
                self.assertLess(right, width)
                self.assertLess(bottom, height)
                self.assertEqual(image.getpixel((4, 22)), (255, 255, 255))

    def test_luma_emulator_renders_and_exits(self):
        import pygame

        cases = (
            ("1.44", pygame.event.Event(pygame.QUIT)),
            ("1.3", pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE)),
        )
        render = MenuScreen.render
        for hat, exit_event in cases:
            with self.subTest(hat=hat), patch.dict(os.environ, SDL_VIDEODRIVER="dummy"):
                def render_and_exit(screen, display):
                    render(screen, display)
                    width, height = HAT_SIZES[hat]
                    surface = pygame.display.get_surface()
                    self.assertEqual(surface.get_size(), (width * 2, height * 2))
                    black = pygame.mask.from_threshold(surface, (0, 0, 0), (1, 1, 1))
                    self.assertLess(black.count(), surface.get_width() * surface.get_height())
                    pygame.event.post(exit_event)

                with patch.object(MenuScreen, "render", autospec=True, side_effect=render_and_exit):
                    with open_devices("emulator", hat) as devices:
                        run(devices.display, devices.input)
                self.assertFalse(pygame.display.get_init())

    def test_shared_loop_redraws_only_when_menu_changes(self):
        device = Mock(width=128, height=128, size=(128, 128), mode="RGB")
        run(LumaDisplay(device), _Buttons((Button.UP, Button.DOWN, Button.KEY2, Button.CENTER, Button.LEFT)))
        frames = [args[0] for args, _ in device.display.call_args_list]
        self.assertEqual(len(frames), 4)
        root, selected, submenu, restored = (frame.tobytes() for frame in frames)
        self.assertNotEqual(root, selected)
        self.assertNotEqual(selected, submenu)
        self.assertEqual(selected, restored)

    def test_cli_selects_devices_and_runs_shared_loop(self):
        for args, expected in (([], ("emulator", "1.44")),
                               (["--backend", "pi", "--hat", "1.3"], ("pi", "1.3"))):
            with self.subTest(args=args):
                with patch("remote_debugger.app.open_devices") as factory:
                    with patch("remote_debugger.app.run") as run_app:
                        context = MagicMock()
                        factory.return_value = context
                        devices = context.__enter__.return_value
                        main(args)
                        factory.assert_called_once_with(*expected)
                        run_app.assert_called_once_with(devices.display, devices.input)
                        context.__exit__.assert_called_once_with(None, None, None)

    def test_pi_cli_requires_hat(self):
        with patch("sys.stderr"), self.assertRaises(SystemExit) as result:
            main(["--backend", "pi"])
        self.assertEqual(result.exception.code, 2)

    def test_pi_configures_each_controller_on_spi0_ce0(self):
        lcd = ModuleType("luma.lcd.device")
        lcd.st7735 = Mock()
        lcd.st7789 = Mock()
        with patch.dict(sys.modules, {"luma.lcd.device": lcd}):
            with patch("luma.core.interface.serial.spi") as spi:
                self.assertIs(create_lcd("1.44"), lcd.st7735.return_value)
                self.assertIs(create_lcd("1.3"), lcd.st7789.return_value)
        self.assertEqual(spi.call_count, 2)
        for call in spi.call_args_list:
            for key, value in {"port": 0, "device": 0, "gpio_DC": 25, "gpio_RST": 27}.items():
                self.assertEqual(call.kwargs[key], value)
        lcd.st7735.assert_called_once_with(
            spi.return_value, width=128, height=128, gpio_LIGHT=24,
            h_offset=2, v_offset=1, bgr=True,
        )
        lcd.st7789.assert_called_once_with(
            spi.return_value, width=240, height=240, gpio_LIGHT=24, rotate=3,
        )