import os
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from remote_debugger.app import main, render_hello, run_emulator
from remote_debugger.hardware import HAT_SIZES, create_lcd


class DisplayTests(unittest.TestCase):
    def test_greeting_is_centered_at_both_native_sizes(self):
        for width, height in HAT_SIZES.values():
            with self.subTest(size=(width, height)):
                device = SimpleNamespace(
                    width=width, height=height, size=(width, height),
                    mode="RGB", display=Mock(),
                )
                render_hello(device)
                device.display.assert_called_once()
                (image,), _ = device.display.call_args
                self.assertEqual(image.size, (width, height))
                left, top, right, bottom = image.getbbox()
                self.assertAlmostEqual(left + right, width, delta=3)
                self.assertAlmostEqual(top + bottom, height, delta=3)

    def test_luma_emulator_renders_and_exits(self):
        import pygame

        cases = (
            ("1.44", pygame.event.Event(pygame.QUIT)),
            ("1.3", pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE)),
        )
        for hat, exit_event in cases:
            with self.subTest(hat=hat), patch.dict(os.environ, SDL_VIDEODRIVER="dummy"):
                def render_and_exit(device):
                    render_hello(device)
                    width, height = HAT_SIZES[hat]
                    surface = pygame.display.get_surface()
                    self.assertEqual(surface.get_size(), (width * 2, height * 2))
                    black = pygame.mask.from_threshold(surface, (0, 0, 0), (1, 1, 1))
                    self.assertLess(black.count(), surface.get_width() * surface.get_height())
                    pygame.event.post(exit_event)

                with patch("remote_debugger.app.render_hello", side_effect=render_and_exit):
                    run_emulator(hat)
                self.assertFalse(pygame.display.get_init())

    def test_cli_selects_emulator_without_starting_hardware(self):
        with patch("remote_debugger.app.run_emulator") as emulator:
            with patch("remote_debugger.app.run_lcd") as lcd:
                main([])
                emulator.assert_called_once_with("1.44")
                lcd.assert_not_called()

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