"""Pure parts only. tests/integration/check_network.py covers NetworkManager itself."""

import subprocess
import unittest
from unittest.mock import patch

from remote_debugger.errors import AppError
from remote_debugger.network import (NetworkManager, check_ap_name, check_ap_password,
                                     check_wifi_password, generate_password, split_terse)


class NetworkTests(unittest.TestCase):
    def test_terse_fields_keep_escaped_separators(self):
        self.assertEqual(split_terse(r"Home\: net\\work:82:WPA2"), ["Home: net\\work", "82", "WPA2"])
        self.assertEqual(split_terse("::"), ["", "", ""])

    def test_password_rules(self):
        for check, good, bad in (
            (check_wifi_password, ("12345678", "two words"), ("1234567", "x" * 65, "pässword1", " 12345678")),
            (check_ap_password, ("12345678", "x" * 63, "a\\b:c#d\"e"), ("1234567", "x" * 64, "two words")),
            (check_ap_name, ("a", "Bench 7", "é" * 16), ("", " a", "é" * 17, "a\nb")),
        ):
            for value in good:
                self.assertEqual(check(value), value)
            for value in bad:
                with self.subTest(check=check.__name__, value=value), self.assertRaises(AppError):
                    check(value)

    def test_generated_passwords_are_valid_and_differ(self):
        passwords = {generate_password() for _ in range(50)}
        self.assertEqual(len(passwords), 50)
        for password in passwords:
            check_ap_password(password)

    def test_passwords_never_reach_a_command_line_or_an_error(self):
        secret = "correct horse"
        commands = []

        def nmcli(command, **options):
            commands.append(command)
            if "WPA2" not in str(options) and "list" in command:
                return subprocess.CompletedProcess(command, 0, "Home:WPA2:80\n", "")
            if "up" in command:
                return subprocess.CompletedProcess(command, 4, "", "Error: Secrets were required")
            if "--show-secrets" in command:
                return subprocess.CompletedProcess(command, 0, secret + "\n", "")
            if "add" in command:
                nmcli.added = True
            if "UUID,TYPE,NAME" in command and getattr(nmcli, "added", False):
                return subprocess.CompletedProcess(command, 0, "u1:802-11-wireless:Home\n", "")
            if command[-1] == "u1" and "--get-values" in command:
                return subprocess.CompletedProcess(command, 0, "Home\n", "")
            return subprocess.CompletedProcess(command, 0, "", "")

        with patch("remote_debugger.network.subprocess.run", side_effect=nmcli):
            with self.assertRaisesRegex(AppError, "^Wrong password$"):
                NetworkManager().connect("Home", secret)
        self.assertNotIn(secret, str(commands))
        self.assertEqual(commands[-1], ("nmcli", "connection", "delete", "u1"))

    def test_missing_or_stuck_networkmanager(self):
        for failure, message in ((FileNotFoundError(), "not installed"),
                                 (subprocess.TimeoutExpired("nmcli", 1), "did not respond")):
            with patch("remote_debugger.network.subprocess.run", side_effect=failure):
                with self.subTest(message=message), self.assertRaisesRegex(AppError, message):
                    NetworkManager().status()


if __name__ == "__main__":
    unittest.main()
