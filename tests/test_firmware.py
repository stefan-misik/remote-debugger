from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from remote_debugger.errors import AppError
from remote_debugger.firmware import FileExists, FirmwareLibrary
from remote_debugger.system import LinuxSystem


class FirmwareTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.boot, self.uploads = root / "boot", root / "uploads"
        self.library = FirmwareLibrary(self.boot, self.uploads)

    def test_both_folders_form_one_list_of_usable_files(self):
        self.assertEqual(self.library.list(), [])
        self.boot.mkdir()
        for name in ("b.HEX", "a.bin", "._a.bin", "notes.txt"):
            (self.boot / name).write_bytes(b"12")
        (self.boot / "folder.bin").mkdir()
        self.library.save("a.bin", b"1")
        self.assertEqual([(file.label, file.size, file.needs_address) for file in self.library.list()],
                         [("a.bin", 2, True), ("b.HEX", 2, False), ("a.bin (web)", 1, True)])

    def test_replacing_needs_consent_and_failures_leave_no_draft(self):
        self.library.save("a.bin", b"old")
        with self.assertRaises(FileExists):
            self.library.save("a.bin", b"new")
        with patch("remote_debugger.firmware.os.replace", side_effect=OSError(28, "No space left")):
            with self.assertRaisesRegex(AppError, "No space"):
                self.library.save("a.bin", b"new", replace=True)
        self.assertEqual([path.name for path in self.uploads.iterdir()], ["a.bin"])
        self.assertEqual(self.library.save("a.bin", b"new", replace=True).path.read_bytes(), b"new")

    def test_rejects_unsafe_names_and_sizes(self):
        for name in ("../a.bin", "/a.bin", ".a.bin", "a.elf", "a\n.bin", "-a.bin", "", "a/b.hex"):
            with self.subTest(name=name), self.assertRaises(AppError):
                self.library.save(name, b"1")
        with patch("remote_debugger.firmware.MAX_SIZE", 3):
            self.library.save("a.bin", b"123")
            with self.assertRaisesRegex(AppError, "16 MB"):
                self.library.save("b.bin", b"1234")
        with self.assertRaisesRegex(AppError, "empty"):
            self.library.save("b.bin", b"")

    def test_only_uploads_can_be_deleted(self):
        self.boot.mkdir()
        (self.boot / "a.bin").write_bytes(b"1")
        with self.assertRaisesRegex(AppError, "no longer exists"):
            self.library.delete("a.bin")
        with self.assertRaises(AppError):
            self.library.delete("../boot/a.bin")
        self.library.save("a.bin", b"1")
        self.library.delete("a.bin")
        self.assertEqual([file.uploaded for file in self.library.list()], [False])


class HealthTests(unittest.TestCase):
    def test_health_from_kernel_files(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        system = LinuxSystem(root)
        self.assertEqual(set(dict(system.health()).values()), {"unknown"})
        for path, content in (("sys/class/thermal/thermal_zone0/temp", "48312\n"),
                              ("proc/meminfo", "MemTotal: 1 kB\nMemAvailable:  204800 kB\n"),
                              ("sys/class/hwmon/hwmon0/name", "cpu_thermal\n"),
                              ("sys/class/hwmon/hwmon1/name", "rpi_volt\n"),
                              ("sys/class/hwmon/hwmon1/in0_lcrit_alarm", "1\n")):
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(content)
        self.assertEqual(system.health(), [("CPU", "48 °C"), ("Free memory", "200 MB"),
                                           ("Pi power", "LOW VOLTAGE")])


if __name__ == "__main__":
    unittest.main()
