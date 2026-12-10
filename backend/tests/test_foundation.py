"""BE-1 foundation: error envelope, request IDs, structured logging, pagination, mixins."""

from __future__ import annotations

import json
import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import ForeignKey, Uuid, create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from app.core.errors import ConflictError
from app.core.logging import JsonFormatter, RequestIdFilter, request_id_ctx
from app.db.mixins import ContentMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.main import app, create_app
from app.utils.pagination import PageParams, Pagination, page_meta, paginated

client = TestClient(app)


# --- Error envelope -------------------------------------------------------------------


def _assert_error_envelope(body: dict, status_code: int, code: str) -> dict:
    assert set(body) == {"error"}
    error = body["error"]
    assert set(error) == {"code", "message", "details", "request_id"}
    assert error["code"] == code
    assert isinstance(error["message"], str) and error["message"]
    return error


def test_unknown_route_returns_not_found_envelope() -> None:
    response = client.get("/api/v1/does-not-exist")

    assert response.status_code == 404
    error = _assert_error_envelope(response.json(), 404, "not_found")
    assert error["request_id"] == response.headers["X-Request-ID"]


def test_validation_errors_list_fields_without_echoing_input() -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "not-an-email", "password": "SuperSecretPassword!"},
    )

    assert response.status_code == 422
    error = _assert_error_envelope(response.json(), 422, "validation_error")
    assert [detail["field"] for detail in error["details"]] == ["body.email"]
    assert "SuperSecretPassword!" not in response.text
    assert "not-an-email" not in response.text


def test_csrf_rejection_uses_envelope() -> None:
    response = client.post(
        "/api/v1/auth/logout", headers={"origin": "https://evil.example"}
    )

    assert response.status_code == 403
    _assert_error_envelope(response.json(), 403, "origin_not_allowed")
    assert "X-Request-ID" in response.headers


def _app_with_failing_routes() -> FastAPI:
    test_app = create_app()

    @test_app.get("/boom")
    def boom() -> None:
        raise RuntimeError("database password is hunter2")

    @test_app.get("/conflict")
    def conflict() -> None:
        raise ConflictError("Slug already in use.", details={"field": "slug"})

    return test_app


def test_unhandled_exception_returns_generic_500(caplog: pytest.LogCaptureFixture) -> None:
    test_client = TestClient(_app_with_failing_routes(), raise_server_exceptions=False)

    with caplog.at_level(logging.ERROR, logger="savexa.error"):
        response = test_client.get("/boom")

    assert response.status_code == 500
    error = _assert_error_envelope(response.json(), 500, "internal_error")
    assert "hunter2" not in response.text
    assert "Traceback" not in response.text
    assert error["request_id"] == response.headers["X-Request-ID"]
    # The real cause is logged server-side, tied to the same request ID.
    failure = next(r for r in caplog.records if r.name == "savexa.error")
    assert failure.exc_info is not None


def test_app_error_maps_to_status_and_code() -> None:
    response = TestClient(_app_with_failing_routes()).get("/conflict")

    assert response.status_code == 409
    error = _assert_error_envelope(response.json(), 409, "conflict")
    assert error["details"] == {"field": "slug"}


# --- Request ID ----------------------------------------------------------------------


def test_safe_incoming_request_id_is_propagated() -> None:
    response = client.get("/health", headers={"X-Request-ID": "proxy-abc.123"})
    assert response.headers["X-Request-ID"] == "proxy-abc.123"


def test_unsafe_incoming_request_id_is_replaced() -> None:
    response = client.get("/health", headers={"X-Request-ID": "bad id\nforged-log-line"})
    request_id = response.headers["X-Request-ID"]
    assert request_id != "bad id\nforged-log-line"
    assert len(request_id) == 32


def test_access_log_records_request(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="savexa.access"):
        response = client.get("/health?token=should-not-be-logged")

    record = next(r for r in caplog.records if r.name == "savexa.access")
    assert record.path == "/health"  # type: ignore[attr-defined]
    assert record.status == 200  # type: ignore[attr-defined]
    assert record.duration_ms >= 0  # type: ignore[attr-defined]
    assert "should-not-be-logged" not in record.getMessage()
    assert response.headers["X-Request-ID"]


def test_json_formatter_includes_request_id_and_extras() -> None:
    record = logging.LogRecord("savexa.test", logging.INFO, __file__, 1, "hello %s", ("x",), None)
    record.status = 201
    token = request_id_ctx.set("req-1")
    try:
        RequestIdFilter().filter(record)
    finally:
        request_id_ctx.reset(token)

    payload = json.loads(JsonFormatter().format(record))

    assert payload["message"] == "hello x"
    assert payload["level"] == "INFO"
    assert payload["request_id"] == "req-1"
    assert payload["status"] == 201


# --- Client IP -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("203.0.113.7", "203.0.113.7"),
        ("2001:db8::1", "2001:db8::1"),
        ("testclient", None),  # TestClient / some proxies report a name, not an IP
        ("", None),
    ],
)
def test_client_ip_only_returns_valid_addresses(host: str, expected: str | None) -> None:
    from starlette.requests import Request

    from app.utils.net import client_ip

    request = Request({"type": "http", "client": (host, 1234), "headers": []})
    assert client_ip(request) == expected
    assert client_ip(Request({"type": "http", "client": None, "headers": []})) is None


# --- Pagination ----------------------------------------------------------------------


def test_page_meta_and_offsets() -> None:
    params = PageParams(page=3, page_size=10)
    assert (params.offset, params.limit) == (20, 10)
    assert page_meta(params, 25).model_dump() == {
        "page": 3,
        "page_size": 10,
        "total": 25,
        "total_pages": 3,
    }
    assert page_meta(params, 0).total_pages == 0
    assert paginated(["a"], 1, PageParams())["meta"]["page_size"] == 12


def test_pagination_dependency_enforces_limits() -> None:
    test_app = FastAPI()
    from app.core.errors import register_exception_handlers

    register_exception_handlers(test_app)

    @test_app.get("/items")
    def items(pagination: Pagination) -> dict:
        return paginated([], 0, pagination)

    test_client = TestClient(test_app)
    assert test_client.get("/items").json()["meta"]["page_size"] == 12
    assert test_client.get("/items?page_size=50").status_code == 200
    assert test_client.get("/items?page_size=51").status_code == 422
    assert test_client.get("/items?page=0").status_code == 422


# --- Mixins --------------------------------------------------------------------------


class _MixinBase(DeclarativeBase):
    pass


class _User(_MixinBase, UUIDPrimaryKeyMixin):
    __tablename__ = "users"


class _Media(_MixinBase, UUIDPrimaryKeyMixin):
    __tablename__ = "media_assets"


class _Article(_MixinBase, UUIDPrimaryKeyMixin, TimestampMixin, ContentMixin):
    __tablename__ = "articles"
    owner_id: Mapped[object | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True
    )


def test_content_mixin_columns_defaults_and_checks() -> None:
    engine = create_engine("sqlite://")
    _MixinBase.metadata.create_all(engine)

    columns = {column["name"] for column in inspect(engine).get_columns("articles")}
    assert {
        "id",
        "created_at",
        "updated_at",
        "slug",
        "publication_state",
        "visibility",
        "published_at",
        "published_by",
        "seo_title",
        "seo_description",
        "og_media_id",
        "created_by",
        "updated_by",
    } <= columns

    with Session(engine) as session:
        article = _Article(slug="first")
        session.add(article)
        session.commit()
        # Safe defaults: new content is a private draft.
        assert (article.publication_state, article.visibility) == ("draft", "private")

        session.add(_Article(slug="second", publication_state="live"))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        session.add(_Article(slug="first"))
        with pytest.raises(IntegrityError):
            session.commit()
    engine.dispose()
