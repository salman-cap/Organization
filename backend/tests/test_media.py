from __future__ import annotations

import io
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.media.processing import process_image, sniff
from app.media.svg import sanitize_svg
from app.models import AuditLog, MediaAsset
from app.services.media_service import clean_filename
from app.storage import StorageKeyError, StorageNotFoundError
from app.storage.local import LocalDiskStorage
from app.storage.memory import InMemoryStorage
from tests.factories import make_project
from tests.helpers import csrf_headers, login

ADMIN = ("admin@savexa.com", "TestPass123!")
EDITOR = ("editor@savexa.com", "EditorPass123!")
URL = "/api/v1/admin/media"


def image_bytes(fmt: str = "PNG", size: tuple[int, int] = (1200, 800), **save: object) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, (200, 30, 90)).save(out, format=fmt, **save)
    return out.getvalue()


def upload(
    client: TestClient,
    data: bytes,
    name: str = "photo.png",
    kind: str = "project",
    **extra: str,
):
    return client.post(
        URL,
        files={"file": (name, data, "application/octet-stream")},
        data={"kind": kind, **extra},
        headers=csrf_headers(client),
    )


@pytest.fixture
def admin(client: TestClient) -> TestClient:
    assert login(client, *ADMIN).status_code == 200
    return client


# --- Upload, re-encoding and delivery -------------------------------------------------------


def test_upload_stores_original_and_webp_variants_and_serves_them(
    admin: TestClient, storage: InMemoryStorage
) -> None:
    response = upload(admin, image_bytes(), alt_text="A red banner")
    assert response.status_code == 201
    media = response.json()["data"]
    assert media["mime_type"] == "image/png"
    assert (media["width"], media["height"]) == (1200, 800)
    assert media["alt_text"] == "A red banner"
    assert set(media["variants"]) == {"480", "960"}  # 1600 would upscale a 1200px image
    assert media["usage_count"] == 0
    assert "storage_key" not in media

    served = admin.get(media["url"])
    assert served.status_code == 200
    assert served.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert served.headers["x-content-type-options"] == "nosniff"
    assert served.headers["content-type"] == "image/png"
    variant = admin.get(media["variants"]["480"])
    assert variant.headers["content-type"] == "image/webp"
    assert Image.open(io.BytesIO(variant.content)).width == 480
    assert len(storage.objects) == 3


def test_small_images_get_no_variants(admin: TestClient) -> None:
    media = upload(admin, image_bytes(size=(300, 200))).json()["data"]
    assert media["variants"] == {}


def test_exif_metadata_is_stripped(admin: TestClient) -> None:
    exif = Image.Exif()
    exif[0x010F] = "SecretCameraMaker"
    exif[0x8825] = {1: "N", 2: (51.0, 30.0, 0.0)}  # GPS block
    original = image_bytes("JPEG", exif=exif)
    assert b"SecretCameraMaker" in original

    media = upload(admin, original, name="holiday.jpg").json()["data"]
    stored = admin.get(media["url"]).content
    assert b"SecretCameraMaker" not in stored
    assert len(Image.open(io.BytesIO(stored)).getexif()) == 0


def test_renamed_executable_is_rejected(admin: TestClient, storage: InMemoryStorage) -> None:
    response = upload(admin, b"MZ\x90\x00" + b"\x00" * 200, name="logo.png")
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "unsupported_media_type"
    assert storage.objects == {}


def test_polyglot_trailing_payload_is_not_stored(admin: TestClient) -> None:
    payload = b"<?php system($_GET['c']); ?>"
    media = upload(admin, image_bytes() + payload).json()["data"]
    assert payload not in admin.get(media["url"]).content


def test_corrupt_image_is_rejected(admin: TestClient) -> None:
    truncated = image_bytes()[:60]
    assert upload(admin, truncated).status_code == 422
    garbage = b"\x89PNG\r\n\x1a\n" + b"not really a png" * 10
    assert upload(admin, garbage).json()["error"]["code"] == "invalid_image"


def test_oversized_upload_returns_413(admin: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "max_upload_bytes", 2000)
    response = upload(admin, b"\x89PNG\r\n\x1a\n" + b"0" * 5000)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


def test_huge_dimensions_are_rejected(admin: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "max_image_pixels", 10_000)
    response = upload(admin, image_bytes(size=(200, 200)))
    assert response.status_code == 422


def test_identical_upload_is_deduplicated(admin: TestClient, storage: InMemoryStorage) -> None:
    data = image_bytes()
    first = upload(admin, data)
    second = upload(admin, data, name="copy.png")
    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["data"]["id"] == first.json()["data"]["id"]
    assert len(admin.get(URL).json()["data"]) == 1
    assert len(storage.objects) == 3


def test_unknown_kind_is_rejected(admin: TestClient) -> None:
    assert upload(admin, image_bytes(), kind="memes").status_code == 422


def test_filename_is_sanitised(admin: TestClient) -> None:
    media = upload(admin, image_bytes(), name="..\\..\\etc/passwd.png").json()["data"]
    assert media["original_filename"] == "passwd.png"
    assert clean_filename("a\x00b\x1f.png") == "ab.png"
    assert clean_filename(None) == "upload"
    assert clean_filename("x" * 400) == "x" * 255


# --- SVG logos ------------------------------------------------------------------------------

HOSTILE_SVG = b"""<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"
 onload="alert(1)" viewBox="0 0 10 10">
<script>alert(2)</script>
<style>@import url(http://evil.test/x.css);</style>
<foreignObject><iframe src="http://evil.test"></iframe></foreignObject>
<image href="http://evil.test/track.png"/>
<a xlink:href="javascript:alert(3)"><rect width="5" height="5" fill="url(http://evil.test/#x)"/></a>
<circle r="2" fill="red" onclick="alert(4)"/>
<use xlink:href="#ok"/>
<use href="http://evil.test/sprite.svg#a"/>
</svg>"""


def test_svg_is_sanitised_for_logos() -> None:
    clean = sanitize_svg(HOSTILE_SVG).decode()
    forbidden_markup = ("script", "alert", "onload", "onclick", "evil.test", "foreignObject")
    for forbidden in (*forbidden_markup, "iframe"):
        assert forbidden not in clean
    assert "<circle" in clean and 'fill="red"' in clean
    assert 'href="#ok"' in clean


def test_svg_upload_only_for_logo_kind(admin: TestClient) -> None:
    assert upload(admin, HOSTILE_SVG, name="x.svg", kind="blog").status_code == 415
    response = upload(admin, HOSTILE_SVG, name="x.svg", kind="logo")
    assert response.status_code == 201
    served = admin.get(response.json()["data"]["url"])
    assert b"alert" not in served.content
    assert served.headers["content-type"].startswith("image/svg+xml")
    assert "sandbox" in served.headers["content-security-policy"]


@pytest.mark.parametrize(
    "svg",
    [
        b'<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY a "aaaa">]><svg xmlns="http://www.w3.org/2000/svg">&a;</svg>',
        b"<svg xmlns='http://www.w3.org/2000/svg'><g></svg>",
        b"<svg xmlns='http://example.com/other'/>",
    ],
)
def test_malformed_or_dangerous_svg_is_rejected(svg: bytes) -> None:
    with pytest.raises(Exception, match="SVG|valid"):
        sanitize_svg(svg)


def test_sniff_ignores_filenames_and_trusts_content() -> None:
    assert sniff(image_bytes("PNG")) == "PNG"
    assert sniff(image_bytes("JPEG")) == "JPEG"
    assert sniff(image_bytes("WEBP")) == "WEBP"
    assert sniff(b"%PDF-1.7") is None
    assert process_image(image_bytes("WEBP"), allow_svg=False, max_pixels=10**7).extension == "webp"


# --- Permissions, listing, update and delete -------------------------------------------------


def test_anonymous_cannot_use_admin_media(client: TestClient) -> None:
    assert client.get(URL).status_code == 401


def test_editor_can_upload_but_not_delete(client: TestClient) -> None:
    assert login(client, *EDITOR).status_code == 200
    created = upload(client, image_bytes())
    assert created.status_code == 201
    media_id = created.json()["data"]["id"]
    denied = client.delete(f"{URL}/{media_id}", headers=csrf_headers(client))
    assert denied.status_code == 403


def test_list_filters_and_paginates(admin: TestClient) -> None:
    upload(admin, image_bytes(size=(100, 100)), name="alpha-logo.png", kind="company")
    upload(admin, image_bytes(size=(120, 100)), name="beta.png", kind="blog", alt_text="Team photo")
    upload(admin, image_bytes(size=(140, 100)), name="gamma.png", kind="blog")

    assert len(admin.get(f"{URL}?kind=blog").json()["data"]) == 2
    assert [m["original_filename"] for m in admin.get(f"{URL}?q=alpha").json()["data"]] == [
        "alpha-logo.png"
    ]
    assert len(admin.get(f"{URL}?q=team").json()["data"]) == 1  # matches alt text
    assert admin.get(f"{URL}?q=%25").json()["data"] == []  # wildcard is escaped, not a match-all
    page = admin.get(f"{URL}?page=1&page_size=2").json()
    assert len(page["data"]) == 2
    assert page["meta"]["total"] == 3
    assert admin.get(f"{URL}?kind=memes").status_code == 422


def test_patch_updates_alt_text_and_kind(admin: TestClient) -> None:
    media_id = upload(admin, image_bytes()).json()["data"]["id"]
    response = admin.patch(
        f"{URL}/{media_id}",
        json={"alt_text": "New alt", "kind": "blog"},
        headers=csrf_headers(admin),
    )
    assert response.status_code == 200
    assert response.json()["data"]["alt_text"] == "New alt"
    assert response.json()["data"]["kind"] == "blog"
    bad = admin.patch(f"{URL}/{media_id}", json={"kind": "memes"}, headers=csrf_headers(admin))
    assert bad.status_code == 422


def test_unknown_media_is_404(admin: TestClient) -> None:
    assert admin.get(f"{URL}/{uuid4()}").status_code == 404


def test_delete_unused_media_removes_files_and_audits(
    admin: TestClient, storage: InMemoryStorage, session_factory: sessionmaker[Session]
) -> None:
    media_id = upload(admin, image_bytes()).json()["data"]["id"]
    assert storage.objects
    response = admin.delete(f"{URL}/{media_id}", headers=csrf_headers(admin))
    assert response.status_code == 204
    assert storage.objects == {}
    assert admin.get(f"{URL}/{media_id}").status_code == 404
    with session_factory() as session:
        actions = set(session.scalars(select(AuditLog.action)))
    assert {"media.upload", "media.delete"} <= actions


def test_delete_in_use_media_is_409_and_keeps_files(
    admin: TestClient, storage: InMemoryStorage, session_factory: sessionmaker[Session]
) -> None:
    media_id = upload(admin, image_bytes()).json()["data"]["id"]
    with session_factory() as session:
        make_project(session, cover_media_id=UUID(media_id))
        session.commit()

    assert admin.get(f"{URL}/{media_id}").json()["data"]["usage_count"] == 1
    response = admin.delete(f"{URL}/{media_id}", headers=csrf_headers(admin))
    assert response.status_code == 409
    assert response.json()["error"]["details"] == {"usage_count": 1}
    assert len(storage.objects) == 3
    with session_factory() as session:
        assert session.get(MediaAsset, UUID(media_id)) is not None


# --- Private storage and swappable backends --------------------------------------------------


@pytest.mark.parametrize(
    "key",
    ["private/inquiries/abc/brief.pdf", "media/../private/x", "../etc/passwd", "%2e%2e/secret"],
)
def test_private_and_traversal_keys_are_unreachable_publicly(
    client: TestClient, storage: InMemoryStorage, key: str
) -> None:
    storage.objects["private/inquiries/abc/brief.pdf"] = (b"secret", "application/pdf")
    response = client.get(f"/api/v1/public/media/{key}")
    assert response.status_code == 404
    assert b"secret" not in response.content


def test_missing_public_object_is_404(client: TestClient) -> None:
    assert client.get("/api/v1/public/media/media/ab/missing/original.png").status_code == 404


def test_in_memory_backend_round_trip_and_private_rules() -> None:
    store = InMemoryStorage()
    store.put("media/aa/x/original.png", io.BytesIO(b"1"), "image/png")
    assert store.open("media/aa/x/original.png").read() == b"1"
    assert store.public_url("media/aa/x/original.png") == "/media/media/aa/x/original.png"
    store.put("private/a/b.pdf", io.BytesIO(b"2"), "application/pdf", private=True)
    with pytest.raises(StorageKeyError):
        store.public_url("private/a/b.pdf")
    with pytest.raises(StorageKeyError):
        store.put("media/aa/y.png", io.BytesIO(b"3"), "image/png", private=True)
    store.delete("media/aa/x/original.png")
    with pytest.raises(StorageNotFoundError):
        store.open("media/aa/x/original.png")


def test_local_disk_backend_keeps_private_files_outside_public_root(tmp_path: Path) -> None:
    public, private = tmp_path / "public", tmp_path / "private"
    store = LocalDiskStorage(public, private, "/m")
    store.put("media/aa/x.png", io.BytesIO(b"pub"), "image/png")
    store.put("private/in/1.pdf", io.BytesIO(b"priv"), "application/pdf", private=True)

    assert (public / "media/aa/x.png").read_bytes() == b"pub"
    assert (private / "private/in/1.pdf").read_bytes() == b"priv"
    assert not (public / "private").exists()
    assert store.open("private/in/1.pdf").read() == b"priv"
    assert store.public_url("media/aa/x.png") == "/m/media/aa/x.png"
    assert not [p for p in tmp_path.rglob(".upload-*")]  # no temp files left behind

    store.delete("media/aa/x.png")
    store.delete("media/aa/x.png")  # idempotent
    with pytest.raises(StorageNotFoundError):
        store.open("media/aa/x.png")


@pytest.mark.parametrize("key", ["../x", "/abs", "a//b", "a/../b", ".hidden", "A/Upper", ""])
def test_local_disk_rejects_unsafe_keys(tmp_path: Path, key: str) -> None:
    store = LocalDiskStorage(tmp_path / "pub", tmp_path / "priv", "/m")
    with pytest.raises(StorageKeyError):
        store.put(key, io.BytesIO(b"x"), "text/plain")
    with pytest.raises(StorageKeyError):
        store.open(key)


def test_private_root_cannot_nest_inside_public_root(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="private root"):
        LocalDiskStorage(tmp_path / "pub", tmp_path / "pub" / "private", "/m")
