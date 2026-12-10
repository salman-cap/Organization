from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from app.core.config import settings
from app.storage.base import StorageBackend
from app.storage.local import LocalDiskStorage
from app.storage.memory import InMemoryStorage


def public_media_base_url() -> str:
    return f"{settings.api_v1_prefix}/public/media"


@lru_cache
def get_storage() -> StorageBackend:
    """Backend chosen by ``STORAGE_BACKEND``. Also the FastAPI dependency tests override."""
    if settings.storage_backend == "memory":
        return InMemoryStorage(public_media_base_url())
    return LocalDiskStorage(
        Path(settings.media_root), Path(settings.private_media_root), public_media_base_url()
    )
