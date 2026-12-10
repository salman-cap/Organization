from __future__ import annotations

import re
from typing import BinaryIO, Protocol

PRIVATE_PREFIX = "private/"

# Lower-case letters, digits and a few separators; no empty or dot-only segments, so a key
# can never climb out of the storage root (``..``), be absolute, or hide a file (``.x``).
_SEGMENT = re.compile(r"^[a-z0-9_][a-z0-9_.\-]*$")


class StorageKeyError(ValueError):
    """The key is malformed or unsafe."""


class StorageNotFoundError(LookupError):
    """No object exists for the key."""


def validate_key(key: str) -> str:
    segments = key.split("/")
    if not key or len(key) > 512 or not all(_SEGMENT.match(s) and ".." not in s for s in segments):
        raise StorageKeyError(f"Invalid storage key: {key!r}")
    return key


def is_private(key: str) -> bool:
    return key.startswith(PRIVATE_PREFIX)


class StorageBackend(Protocol):
    """Where media bytes live. Keys starting with ``private/`` are never publicly reachable."""

    def put(self, key: str, data: BinaryIO, content_type: str, *, private: bool = False) -> None:
        """Store ``data`` under ``key``; ``private`` must agree with the key's prefix."""
        ...

    def open(self, key: str) -> BinaryIO:
        """Return a readable binary stream or raise :class:`StorageNotFoundError`."""
        ...

    def delete(self, key: str) -> None:
        """Remove the object; deleting a missing key is not an error."""
        ...

    def public_url(self, key: str, variant: str | None = None) -> str:
        """URL for a public key. Raises :class:`StorageKeyError` for private keys."""
        ...
