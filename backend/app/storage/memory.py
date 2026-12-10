from __future__ import annotations

import io
from typing import BinaryIO

from app.storage.base import StorageKeyError, StorageNotFoundError, is_private, validate_key


class InMemoryStorage:
    """Dict-backed storage for tests; proves the backend is swappable by configuration."""

    def __init__(self, public_base_url: str = "/media") -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}
        self._public_base_url = public_base_url.rstrip("/")

    def put(self, key: str, data: BinaryIO, content_type: str, *, private: bool = False) -> None:
        validate_key(key)
        if private != is_private(key):
            raise StorageKeyError("The private flag must match the key's 'private/' prefix.")
        self.objects[key] = (data.read(), content_type)

    def open(self, key: str) -> BinaryIO:
        validate_key(key)
        try:
            return io.BytesIO(self.objects[key][0])
        except KeyError as exc:
            raise StorageNotFoundError(key) from exc

    def delete(self, key: str) -> None:
        validate_key(key)
        self.objects.pop(key, None)

    def public_url(self, key: str, variant: str | None = None) -> str:
        validate_key(key)
        if is_private(key):
            raise StorageKeyError("Private objects have no public URL.")
        return f"{self._public_base_url}/{key}"
