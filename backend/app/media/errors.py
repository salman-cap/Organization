from __future__ import annotations

from app.core.errors import AppError


class UnsupportedMediaError(AppError):
    status_code = 415
    code = "unsupported_media_type"


class PayloadTooLargeError(AppError):
    status_code = 413
    code = "payload_too_large"


class InvalidImageError(AppError):
    status_code = 422
    code = "invalid_image"
