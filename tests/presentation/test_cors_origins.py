"""The browser origins the private API trusts, held as an exact list."""

from __future__ import annotations

import pytest
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from app.presentation.api import app

LOCAL_ORIGINS = [
    "http://localhost:5173",
    "http://localhost:5174",
    "http://localhost:5175",
]


def preflight(origin: str) -> str | None:
    response = TestClient(app).options(
        "/jobs",
        headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
    )
    return response.headers.get("access-control-allow-origin")


def test_the_trusted_origins_are_exactly_the_local_ones() -> None:
    found = [m.kwargs["allow_origins"] for m in app.user_middleware if m.cls is CORSMiddleware]
    assert found == [LOCAL_ORIGINS]


@pytest.mark.parametrize("origin", LOCAL_ORIGINS)
def test_a_local_origin_is_allowed(origin: str) -> None:
    assert preflight(origin) == origin


def test_another_origin_is_not_allowed() -> None:
    assert preflight("https://elsewhere.example") is None
