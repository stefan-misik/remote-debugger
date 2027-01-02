from itertools import count
import os
import signal
import unittest
from unittest.mock import Mock, call, patch

from fakes import home, run_offline
from remote_debugger.hardware import open_devices
from remote_debugger.hardware.interfaces import Button
from remote_debugger.hardware.pi import gpio_buttons
from remote_debugger.ui.events import ButtonPress
from remote_debugger.ui.menu import MenuScreen


class GpioButtonTests(unittest.TestCase):
    PINS = (6, 19, 5, 26, 13, 21, 20, 16)

    def setUp(self):
        self.levels = dict.fromkeys(self.PINS, 1)
        self.gpio = Mock(LOW=0)
        self.gpio.input.side_effect = self.levels.__getitem__
        backend = patch("remote_debugger.hardware.pi.import_module", return_value=self.gpio)
        self.addCleanup(backend.stop)
        backend.start()
        clock = patch("remote_debugger.hardware.pi.monotonic_ns")
        self.addCleanup(clock.stop)
        self.clock = clock.start()

    def read_at(self, buttons, milliseconds):
        self.clock.return_value = milliseconds * 1_000_000
        return buttons.read()

    def test_setup_mapping_and_pin_scoped_cleanup(self):
        with gpio_buttons() as buttons:
            for index, (pin, expected) in enumerate(zip(self.PINS, Button)):
                with self.subTest(pin=pin):
                    time = 100 * index
                    self.levels[pin] = 0
                    self.assertEqual(self.read_at(buttons, time), [])
                    self.assertEqual(self.read_at(buttons, time + 30), [expected])
                    self.levels[pin] = 1
                    self.assertEqual(self.read_at(buttons, time + 50), [])
                    self.assertEqual(self.read_at(buttons, time + 80), [])
        self.gpio.setmode.assert_called_once_with(self.gpio.BCM)
        self.assertEqual(self.gpio.setup.call_args_list, [
            call(pin, self.gpio.IN, pull_up_down=self.gpio.PUD_UP) for pin in self.PINS
        ])
        self.gpio.cleanup.assert_called_once_with(list(self.PINS))

    def test_debounces_press_and_release_independently_for_each_pin(self):
        with gpio_buttons() as buttons:
            self.levels[6] = 0
            self.assertEqual(self.read_at(buttons, 0), [])
            self.levels[6] = 1
            self.assertEqual(self.read_at(buttons, 10), [])
            self.levels[6] = self.levels[21] = 0
            self.assertEqual(self.read_at(buttons, 20), [])
            self.assertEqual(self.read_at(buttons, 49), [])
            self.assertEqual(self.read_at(buttons, 50), [Button.UP, Button.KEY1])
            self.assertEqual(self.read_at(buttons, 100), [])

            self.levels[6] = 1
            self.assertEqual(self.read_at(buttons, 110), [])
            self.levels[6] = 0
            self.assertEqual(self.read_at(buttons, 120), [])
            self.assertEqual(self.read_at(buttons, 150), [])
            self.levels[6] = 1
            self.assertEqual(self.read_at(buttons, 160), [])
            self.assertEqual(self.read_at(buttons, 190), [])
            self.levels[6] = 0
            self.assertEqual(self.read_at(buttons, 200), [])
            self.assertEqual(self.read_at(buttons, 230), [Button.UP])

    def test_held_at_start_requires_release_before_press(self):
        self.levels[13] = 0
        with gpio_buttons() as buttons:
            self.assertEqual(self.read_at(buttons, 50), [])
            self.levels[13] = 1
            self.assertEqual(self.read_at(buttons, 60), [])
            self.assertEqual(self.read_at(buttons, 90), [])
            self.levels[13] = 0
            self.assertEqual(self.read_at(buttons, 100), [])
            self.assertEqual(self.read_at(buttons, 130), [Button.CENTER])

    def test_setup_failure_cleans_previously_configured_pins(self):
        self.gpio.setup.side_effect = [None, None, RuntimeError("GPIO unavailable")]
        with self.assertRaisesRegex(RuntimeError, "GPIO unavailable"), gpio_buttons():
            self.fail("Setup failure should not enter the input context")
        self.gpio.cleanup.assert_called_once_with([6, 19])

    def test_pi_renders_press_and_releases_inputs_on_interrupt(self):
        previous_handler = signal.getsignal(signal.SIGTERM)
        self.clock.side_effect = count(0, 20_000_000).__next__

        def wait_for_input(_interval):
            self.levels[13] = 0
            if render.call_count == 2:
                raise KeyboardInterrupt

        lcd = Mock(size=(128, 128), mode="RGB")
        with (
            patch("remote_debugger.hardware.pi.create_lcd", return_value=lcd),
            patch.object(MenuScreen, "paintTo", autospec=True) as render,
            patch("remote_debugger.hardware.pi.Event") as wake,
            self.assertRaises(KeyboardInterrupt),
            open_devices("pi", "1.44") as devices,
        ):
            wake.return_value.wait.side_effect = wait_for_input
            self.assertEqual(signal.getsignal(signal.SIGTERM), signal.default_int_handler)
            run_offline(devices.display, devices.input)

        self.assertEqual([args[0].title.label for args, _ in render.call_args_list], [
            "Remote Debugger", home().items[0].label,
        ])
        self.assertEqual(lcd.display.call_count, 2)
        self.gpio.cleanup.assert_called_once_with(list(self.PINS))
        self.assertEqual(signal.getsignal(signal.SIGTERM), previous_handler)


class ButtonFeedbackTests(unittest.TestCase):
    def test_headless_emulator_maps_keys_and_ignores_unrelated_events(self):
        import pygame

        keys = (pygame.K_UP, pygame.K_DOWN, pygame.K_RETURN, pygame.K_LEFT,
            pygame.K_RIGHT, pygame.K_q, pygame.K_a, pygame.K_z)
        for hat in ("1.44", "1.3"):
            with self.subTest(hat=hat), patch.dict(os.environ, SDL_VIDEODRIVER="dummy"):
                seen = []
                views = []
                handle = MenuScreen.onEvent
                render = MenuScreen.paintTo

                def record(navigation, event):
                    if isinstance(event, ButtonPress):
                        seen.append(event.key)
                    return handle(navigation, event)

                def render_and_post(screen, canvas, rect):
                    render(screen, canvas, rect)
                    views.append((screen.title.label, screen.selected))
                    if len(views) == 1:
                        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_x))
                        pygame.event.post(pygame.event.Event(pygame.KEYUP, key=pygame.K_UP))
                        for key in keys:
                            pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key))
                        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))

                with (
                    patch.object(MenuScreen, "paintTo", autospec=True, side_effect=render_and_post),
                    patch.object(MenuScreen, "onEvent", autospec=True, side_effect=record),
                ):
                    with open_devices("emulator", hat) as devices:
                        run_offline(devices.display, devices.input)
                self.assertEqual(seen, [Button.UP, Button.DOWN, Button.CENTER, Button.LEFT,
                                        Button.RIGHT, Button.KEY1, Button.KEY2, Button.KEY3])
                self.assertEqual(views, [("Remote Debugger", 0), ("Remote Debugger", 1),
                                         (home().items[1].label, 0), ("Remote Debugger", 1)])