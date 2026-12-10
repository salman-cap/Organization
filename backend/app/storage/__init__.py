"""Pluggable binary storage for media (plan §7)."""

from app.storage.base import PRIVATE_PREFIX, StorageBackend, StorageKeyError, StorageNotFoundError
from app.storage.factory import get_storage

__all__ = [
    "PRIVATE_PREFIX",
    "StorageBackend",
    "StorageKeyError",
    "StorageNotFoundError",
    "get_storage",
]
