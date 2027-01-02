"""Firmware files from the boot partition (read-only) and from web uploads."""

import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .errors import AppError

MAX_SIZE = 16 * 1024 * 1024
SUFFIXES = (".bin", ".hex")
_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_ .()+-]{0,99}")


class FileExists(AppError):
    pass


@dataclass(frozen=True)
class Firmware:
    path: Path
    uploaded: bool
    size: int

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def label(self) -> str:
        return f"{self.name} (web)" if self.uploaded else self.name

    @property
    def needs_address(self) -> bool:
        return self.path.suffix.lower() == ".bin"


class FirmwareLibrary:
    def __init__(self, boot: Path, uploads: Path):
        self._boot = boot
        self._uploads = uploads

    def list(self) -> list[Firmware]:
        """A missing folder is normal: nothing has been copied or uploaded yet."""
        found = []
        for folder, uploaded in ((self._boot, False), (self._uploads, True)):
            try:
                entries = sorted(folder.iterdir(), key=lambda path: path.name.lower())
            except OSError:
                continue
            for path in entries:
                # macOS and Windows leave hidden companion files on FAT cards.
                if path.name.startswith(".") or path.suffix.lower() not in SUFFIXES:
                    continue
                try:
                    if path.is_file():
                        found.append(Firmware(path, uploaded, path.stat().st_size))
                except OSError:
                    continue
        return found

    def _upload_path(self, name: str) -> Path:
        if not _NAME.fullmatch(name) or Path(name).suffix.lower() not in SUFFIXES:
            raise AppError("Use a simple .bin or .hex file name")
        return self._uploads / name

    def save(self, name: str, data: bytes, *, replace: bool = False) -> Firmware:
        path = self._upload_path(name)
        if not data:
            raise AppError("The file is empty")
        if len(data) > MAX_SIZE:
            raise AppError("The file is larger than 16 MB")
        if path.exists() and not replace:
            raise FileExists(f"{name} already exists")
        try:
            self._uploads.mkdir(parents=True, exist_ok=True)
            descriptor, draft = tempfile.mkstemp(prefix=".upload-", dir=self._uploads)
            try:
                with os.fdopen(descriptor, "wb") as file:
                    file.write(data)
                    file.flush()
                    os.fsync(file.fileno())
                os.replace(draft, path)
            except BaseException:
                os.unlink(draft)
                raise
        except OSError as error:
            raise AppError(f"Cannot save: {error.strerror}") from error
        return Firmware(path, True, len(data))

    def delete(self, name: str) -> None:
        try:
            self._upload_path(name).unlink()
        except FileNotFoundError:
            raise AppError("The file no longer exists") from None
        except OSError as error:
            raise AppError(f"Cannot delete: {error.strerror}") from error
