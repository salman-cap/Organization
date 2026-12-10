from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from typing import BinaryIO

from app.storage.base import (
    StorageKeyError,
    StorageNotFoundError,
    is_private,
    validate_key,
)


class LocalDiskStorage:
    """Filesystem storage with separate public and private roots."""

    def __init__(self, public_root: Path, private_root: Path, public_base_url: str) -> None:
        self._public_root = public_root.resolve()
        self._private_root = private_root.resolve()
        self._public_base_url = public_base_url.rstrip("/")
        if self._public_root == self._private_root or self._private_root.is_relative_to(
            self._public_root
        ):
            raise ValueError("The private root must not live inside the public root.")

    def _path(self, key: str) -> Path:
        validate_key(key)
        root = self._private_root if is_private(key) else self._public_root
        path = (root / key).resolve()
        if not path.is_relative_to(root):  # belt and braces on top of validate_key
            raise StorageKeyError(f"Key escapes the storage root: {key!r}")
        return path

    def put(self, key: str, data: BinaryIO, content_type: str, *, private: bool = False) -> None:
        if private != is_private(key):
            raise StorageKeyError("The private flag must match the key's 'private/' prefix.")
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Write to a temp file in the same directory then rename: readers never see a partial
        # object, and a crash cannot leave a truncated file under the real key.
        fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=".upload-")
        try:
            with os.fdopen(fd, "wb") as out:
                shutil.copyfileobj(data, out)
            os.replace(tmp_name, path)
        except BaseException:
            Path(tmp_name).unlink(missing_ok=True)
            raise

    def open(self, key: str) -> BinaryIO:
        try:
            return self._path(key).open("rb")
        except FileNotFoundError as exc:
            raise StorageNotFoundError(key) from exc

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def public_url(self, key: str, variant: str | None = None) -> str:
        validate_key(key)
        if is_private(key):
            raise StorageKeyError("Private objects have no public URL.")
        return f"{self._public_base_url}/{key}"
