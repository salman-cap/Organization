"""Validate and re-encode uploaded images.

Everything stored is *our* encoding of the pixels, never the client's bytes: re-encoding
strips EXIF/GPS metadata and any data appended after the image (polyglot payloads). The
file type comes from the content (magic bytes), never from the filename or client header.
"""

from __future__ import annotations

import io
import warnings
from dataclasses import dataclass, field

from PIL import Image, ImageOps, UnidentifiedImageError

from app.media.errors import InvalidImageError, UnsupportedMediaError
from app.media.svg import sanitize_svg

VARIANT_WIDTHS = (480, 960, 1600)
_FORMATS = {
    "JPEG": ("image/jpeg", "jpg"),
    "PNG": ("image/png", "png"),
    "WEBP": ("image/webp", "webp"),
}


@dataclass(frozen=True)
class ProcessedMedia:
    data: bytes
    mime_type: str
    extension: str
    width: int | None
    height: int | None
    variants: dict[int, bytes] = field(default_factory=dict)  # WebP renditions by width


def sniff(data: bytes) -> str | None:
    """Return 'JPEG', 'PNG', 'WEBP', 'SVG' or None from the leading bytes."""
    if data.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "WEBP"
    head = data[:1024].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if head.startswith(b"<svg") or (head.startswith(b"<?xml") and b"<svg" in data[:4096].lower()):
        return "SVG"
    return None


def _webp(image: Image.Image, width: int) -> bytes:
    height = max(1, round(image.height * width / image.width))
    resized = image.resize((width, height), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    resized.save(out, format="WEBP", quality=82, method=4)
    return out.getvalue()


def _normalise_mode(image: Image.Image) -> Image.Image:
    if image.mode in ("RGB", "RGBA"):
        return image
    return image.convert("RGBA" if "A" in image.mode or "transparency" in image.info else "RGB")


def process_image(data: bytes, *, allow_svg: bool, max_pixels: int) -> ProcessedMedia:
    detected = sniff(data)
    if detected is None:
        raise UnsupportedMediaError("Only JPEG, PNG, WebP or (for logos) SVG images are accepted.")
    if detected == "SVG":
        if not allow_svg:
            raise UnsupportedMediaError("SVG uploads are only accepted for logos.")
        return ProcessedMedia(sanitize_svg(data), "image/svg+xml", "svg", None, None)

    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        try:
            with Image.open(io.BytesIO(data)) as probe:
                if probe.format != detected:
                    raise InvalidImageError("The file content does not match its image type.")
                if probe.width * probe.height > max_pixels:
                    raise InvalidImageError("The image dimensions are too large.")
                if getattr(probe, "n_frames", 1) > 1:
                    raise InvalidImageError("Animated images are not supported.")
                probe.verify()
            with Image.open(io.BytesIO(data)) as source:
                source.load()
                image = ImageOps.exif_transpose(source)
        except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
            raise InvalidImageError("The image is corrupt or cannot be read.") from exc
        except Image.DecompressionBombWarning as exc:
            raise InvalidImageError("The image dimensions are too large.") from exc

    mime_type, extension = _FORMATS[detected]
    image = _normalise_mode(image)
    out = io.BytesIO()
    if detected == "JPEG":
        image.convert("RGB").save(out, format="JPEG", quality=88, optimize=True)
    elif detected == "PNG":
        image.save(out, format="PNG", optimize=True)
    else:
        image.save(out, format="WEBP", quality=88, method=4)

    variants = {w: _webp(image, w) for w in VARIANT_WIDTHS if w < image.width}
    return ProcessedMedia(out.getvalue(), mime_type, extension, image.width, image.height, variants)
