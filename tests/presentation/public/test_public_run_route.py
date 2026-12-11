"""
ADR 0116, decision 6. GET /public/run answers with one snapshot through a
strict model, with a fixed 404 when no run is recorded, and fails the way
the list routes fail.
"""

from __future__ import annotations

import dataclasses
import logging

import pytest
from fastapi.testclient import TestClient

from app.application.public_read_port import PublicRunSnapshot, RunSnapshotRefused
from app.presentation.public import app as app_module
from app.presentation.public.responses import (
    PublicEventResponse,
    PublicJobResponse,
    PublicLeaseReclaimResponse,
    PublicLeaseRefusalResponse,
    PublicNodeResponse,
    PublicRunResponse,
    PublicScenarioRunResponse,
    PublicWorkerResponse,
)
from tests.support.public_app import (
    FakePublicReader,
    make_settings,
    node,
    run_snapshot,
)

UNAVAILABLE = (503, b'{"error":"unavailable"}')


def client(reader: FakePublicReader) -> TestClient:
    return TestClient(app_module.create_public_app(make_settings(), reader=reader))


def answer(http: TestClient) -> tuple[int, bytes]:
    response = http.get("/public/run")

    return response.status_code, response.content


def test_the_response_has_the_parts_of_the_snapshot() -> None:
    names = [field.name for field in dataclasses.fields(PublicRunSnapshot)]

    assert list(PublicRunResponse.model_fields) == names


def test_the_run_is_served_with_the_parts_of_the_record() -> None:
    snapshot = run_snapshot()

    response = client(FakePublicReader(run_snapshot=snapshot)).get("/public/run")

    assert response.status_code == 200
    body = response.json()
    expected = {
        "run": PublicScenarioRunResponse.from_record(snapshot.run),
        "job": PublicJobResponse.from_record(snapshot.job),
    }
    for name, model in expected.items():
        assert body[name] == model.model_dump(mode="json")

    parts = {
        "events": PublicEventResponse,
        "reclaims": PublicLeaseReclaimResponse,
        "refusals": PublicLeaseRefusalResponse,
        "nodes": PublicNodeResponse,
        "workers": PublicWorkerResponse,
    }
    for name, model_type in parts.items():
        assert body[name] == [
            model_type.from_record(row).model_dump(mode="json")
            for row in getattr(snapshot, name)
        ]

    assert body["read_at"] == "2026-01-02T03:09:05Z"


def test_two_requests_in_the_window_cause_one_read() -> None:
    reader = FakePublicReader(run_snapshot=run_snapshot())
    http = client(reader)

    http.get("/public/run")
    http.get("/public/run")

    assert reader.calls == [("read_latest_run", 0)]


def test_no_run_recorded_is_a_fixed_404() -> None:
    assert answer(client(FakePublicReader())) == (404, b'{"error":"not_found"}')


def test_a_failed_read_is_a_fixed_503_and_logs_its_cause_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    http = client(FakePublicReader(error=RuntimeError("secret detail")))

    with caplog.at_level(logging.ERROR):
        assert [answer(http), answer(http)] == [UNAVAILABLE, UNAVAILABLE]

    assert len([record for record in caplog.records if record.exc_info]) == 1


def test_a_refused_snapshot_is_the_same_503() -> None:
    reader = FakePublicReader(error=RunSnapshotRefused("secret detail"))

    assert answer(client(reader)) == UNAVAILABLE


def test_a_row_that_cannot_be_mapped_is_the_same_503() -> None:
    snapshot = run_snapshot(nodes=(node(available_cpu_cores=99),))

    assert answer(client(FakePublicReader(run_snapshot=snapshot))) == UNAVAILABLE


def test_the_run_route_is_behind_the_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app_module, "MAX_READS_IN_FLIGHT", 0)
    reader = FakePublicReader(run_snapshot=run_snapshot())

    assert answer(client(reader)) == UNAVAILABLE
    assert reader.calls == []
