from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from remote_debugger import config
from remote_debugger.config import Config, ConfigError, load_config, parse_config
from remote_debugger.settings import Settings, SettingsStore


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "config.yaml"

    def test_every_setting(self):
        self.path.write_text("hat: 1.44\nui_scale: 2\nports: {gdb: 4000, web: 4001}\n"
                             "firmware: {boot: /a, uploads: /b}\n")
        self.assertEqual(load_config(self.path),
                         Config("1.44", 2, 4000, 4001, Path("/a"), Path("/b")))

    def test_default_file_is_optional_but_a_named_one_is_not(self):
        with patch.object(config, "DEFAULT_PATH", self.path):
            self.assertEqual(load_config(), Config())
        with self.assertRaisesRegex(ConfigError, "not found"):
            load_config(self.path)

    def test_installed_configuration_matches_the_defaults(self):
        template = Path(__file__).parents[1] / "deploy" / "config.yaml"
        self.path.write_text(template.read_text().replace("@HAT@", "1.3"))
        self.assertEqual(load_config(self.path), Config(
            "1.3", uploaded_firmware=Path("/var/lib/remote-debugger/firmware")))

    def test_empty_file_and_sections_use_defaults(self):
        self.assertEqual(parse_config(None), Config())
        self.assertEqual(parse_config({"ports": None, "firmware": None}), Config())

    def test_invalid_settings_name_the_problem(self):
        for data, message in (
            ([], "mapping"), ({"ports": 3333}, "ports must be"), ({"prots": {}}, "prots"),
            ({"hat": "2.8"}, "hat"), ({"ui_scale": True}, "ui_scale"),
            ({"ports": {"gdb": 80}}, "ports.gdb"), ({"ports": {"web": "8080"}}, "ports.web"),
            ({"ports": {"gdb": 8080}}, "must differ"), ({"firmware": {"boot": "here"}}, "absolute"),
            ({"bind": "0.0.0.0"}, "bind"),
        ):
            with self.subTest(data=data), self.assertRaisesRegex(ConfigError, message):
                parse_config(data)
        self.path.write_text("hat: [")
        with self.assertRaisesRegex(ConfigError, "config.yaml"):
            load_config(self.path)


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "state" / "settings.json"
        self.store = SettingsStore(self.path)

    def test_round_trip_leaves_no_draft(self):
        settings = Settings("st-link", "stm32f4x", 480, True, 0x0800_4000, "ap", True)
        self.assertEqual(self.store.load(), Settings())
        self.store.save(settings)
        self.assertEqual(self.store.load(), settings)
        self.assertEqual([path.name for path in self.path.parent.iterdir()], ["settings.json"])

    def test_damaged_file_keeps_every_usable_value(self):
        self.path.parent.mkdir()
        for content, expected in (
            ("{", Settings()), ("[]", Settings()), ("\xff", Settings()),
            ('{"probe": "j-link", "profile": [], "speed_khz": true, "flash_address": -1,'
             ' "network_mode": "ap", "old": 1}', Settings(network_mode="ap")),
        ):
            with self.subTest(content=content), self.assertLogs(level="WARNING"):
                self.path.write_text(content, encoding="latin-1")
                self.assertEqual(self.store.load(), expected)


if __name__ == "__main__":
    unittest.main()
