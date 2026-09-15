from __future__ import annotations

import asyncio
import importlib
import sys
from collections.abc import Iterable
from copy import deepcopy
from typing import Any

import pytest


def _event(**overrides: object) -> dict[str, object]:
    event: dict[str, object] = {
        "model_version": "baseline-1",
        "species": "pike",
        "caught": True,
        "prediction_score": 7.5,
        "time_bucket": "dawn",
        "water_type": "lake",
        "coarse_region": "DE-S",
        "effort_bucket": "one_to_three_hours",
        "environmental_features": {
            "air_temperature_c": 16.0,
            "water_temperature_c": 13.0,
            "wind_speed_mps": 2.5,
            "cloud_cover_pct": 35.0,
            "precipitation_mm": 0.0,
            "surface_pressure_hpa": 1015.0,
        },
        "event_nonce": "nonce-000000000000000000000000000001",
        "consent": True,
    }
    event.update(overrides)
    return event


@pytest.fixture(autouse=True)
def disposable_schema() -> Iterable[None]:
    """Explicitly create/drop the SQLite test schema around each API test."""

    from server.app.db import Base, engine

    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


def test_valid_feedback_event_is_accepted() -> None:
    from server.app.schemas import FeedbackEvent

    event = FeedbackEvent.model_validate(_event())

    assert event.species.value == "pike"
    assert event.caught is True
    assert event.consent is True


def test_unknown_species_is_rejected() -> None:
    from pydantic import ValidationError

    from server.app.schemas import FeedbackEvent

    with pytest.raises(ValidationError):
        FeedbackEvent.model_validate(_event(species="marlin"))


def test_caught_must_be_a_boolean() -> None:
    from pydantic import ValidationError

    from server.app.schemas import FeedbackEvent

    with pytest.raises(ValidationError):
        FeedbackEvent.model_validate(_event(caught="yes"))


def test_impossible_environmental_feature_is_rejected() -> None:
    from pydantic import ValidationError

    from server.app.schemas import FeedbackEvent

    features = deepcopy(_event()["environmental_features"])
    assert isinstance(features, dict)
    features["cloud_cover_pct"] = 101.0
    with pytest.raises(ValidationError):
        FeedbackEvent.model_validate(_event(environmental_features=features))


def test_oversized_event_is_rejected() -> None:
    from pydantic import ValidationError

    from server.app.schemas import FeedbackEvent

    features = {f"feature_{index}": 1.0 for index in range(65)}
    with pytest.raises(ValidationError):
        FeedbackEvent.model_validate(_event(environmental_features=features))


def test_oversized_http_payload_is_rejected() -> None:
    from fastapi.testclient import TestClient

    from server.app.main import app

    oversized = _event()
    oversized["event_nonce"] = "nonce-000000000000000000000000000099"
    oversized["model_version"] = "x" * 64
    oversized["environmental_features"] = {
        "air_temperature_c": 16.0,
        "water_temperature_c": 13.0,
        "wind_speed_mps": 2.5,
        "cloud_cover_pct": 35.0,
        "precipitation_mm": 0.0,
        "surface_pressure_hpa": 1015.0,
    }
    oversized["padding"] = "x" * 20_000

    response = TestClient(app).post("/v1/feedback", json=oversized)

    assert response.status_code == 413


def test_consent_is_required_and_must_be_true() -> None:
    from pydantic import ValidationError

    from server.app.schemas import FeedbackEvent

    with pytest.raises(ValidationError):
        FeedbackEvent.model_validate(_event(consent=False))


def test_importing_app_does_not_run_create_all(monkeypatch: pytest.MonkeyPatch) -> None:
    import server.app.db as db

    def fail_if_called(*args: object, **kwargs: object) -> None:
        raise AssertionError("app import must not create database tables")

    monkeypatch.setattr(db.Base.metadata, "create_all", fail_if_called)
    sys.modules.pop("server.app.main", None)

    importlib.import_module("server.app.main")


def test_health_does_not_connect_to_database(monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi.testclient import TestClient

    import server.app.db as db
    from server.app.main import app

    def fail_if_connected(*args: object, **kwargs: object) -> None:
        raise AssertionError("health must not connect to the database")

    monkeypatch.setattr(db.engine, "connect", fail_if_connected)

    response = TestClient(app).get("/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def _call_asgi(
    body_messages: list[dict[str, Any]],
    headers: list[tuple[bytes, bytes]] | None = None,
) -> list[dict[str, Any]]:
    from server.app.main import app

    messages = iter(body_messages)
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        try:
            return next(messages)
        except StopIteration:
            return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    await app(
        {
            "type": "http",
            "method": "POST",
            "path": "/v1/feedback",
            "raw_path": b"/v1/feedback",
            "query_string": b"",
            "headers": headers or [(b"content-type", b"application/json")],
            "scheme": "http",
            "http_version": "1.1",
            "server": ("testserver", 80),
            "client": ("testclient", 123),
        },
        receive,
        send,  # type: ignore[arg-type]
    )
    return sent


def _chunked_json(payload: bytes, chunk_size: int = 17) -> list[dict[str, Any]]:
    chunks = [payload[index : index + chunk_size] for index in range(0, len(payload), chunk_size)]
    return [
        {"type": "http.request", "body": chunk, "more_body": index < len(chunks) - 1}
        for index, chunk in enumerate(chunks)
    ]


def _status(messages: list[dict[str, Any]]) -> int:
    return int(
        next(message["status"] for message in messages if message["type"] == "http.response.start")
    )


def test_chunked_body_without_content_length_is_accepted() -> None:
    import json

    messages = asyncio.run(_call_asgi(_chunked_json(json.dumps(_event()).encode())))

    assert _status(messages) == 201


def test_invalid_content_length_is_rejected_before_body_read() -> None:
    import json

    messages = asyncio.run(
        _call_asgi(
            _chunked_json(json.dumps(_event()).encode()),
            headers=[
                (b"content-type", b"application/json"),
                (b"content-length", b"not-a-number"),
            ],
        )
    )

    assert _status(messages) == 400


def test_negative_content_length_is_rejected_before_body_read() -> None:
    import json

    messages = asyncio.run(
        _call_asgi(
            _chunked_json(json.dumps(_event()).encode()),
            headers=[
                (b"content-type", b"application/json"),
                (b"content-length", b"-1"),
            ],
        )
    )

    assert _status(messages) == 400


def test_identical_duplicate_content_lengths_are_accepted() -> None:
    import json

    body = json.dumps(_event()).encode()
    length = str(len(body)).encode()
    messages = asyncio.run(
        _call_asgi(
            _chunked_json(body),
            headers=[
                (b"content-type", b"application/json"),
                (b"content-length", length),
                (b"content-length", length),
            ],
        )
    )

    assert _status(messages) == 201


def test_alternate_numeric_content_lengths_are_rejected() -> None:
    import json

    body = json.dumps(_event()).encode()
    length = str(len(body))
    messages = asyncio.run(
        _call_asgi(
            _chunked_json(body),
            headers=[
                (b"content-type", b"application/json"),
                (b"content-length", f"0{length}".encode()),
                (b"content-length", length.encode()),
            ],
        )
    )

    assert _status(messages) == 400


def test_differing_duplicate_content_lengths_are_rejected() -> None:
    import json

    body = json.dumps(_event()).encode()
    length = str(len(body)).encode()
    messages = asyncio.run(
        _call_asgi(
            _chunked_json(body),
            headers=[
                (b"content-type", b"application/json"),
                (b"content-length", length),
                (b"content-length", str(len(body) + 1).encode()),
            ],
        )
    )

    assert _status(messages) == 400


def test_oversized_chunked_body_is_rejected_without_full_accumulation() -> None:
    from server.app.config import MAX_PAYLOAD_BYTES

    messages = asyncio.run(
        _call_asgi(
            [
                {"type": "http.request", "body": b"x" * (MAX_PAYLOAD_BYTES + 1), "more_body": True}
            ]
        )
    )

    assert _status(messages) == 413


def test_duplicate_nonce_is_deterministically_conflict() -> None:
    from fastapi.testclient import TestClient

    from server.app.main import app

    client = TestClient(app)
    first = client.post("/v1/feedback", json=_event())
    second = client.post("/v1/feedback", json=_event())

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json() == {"detail": "event nonce already accepted"}


def test_health_has_no_user_data() -> None:
    from fastapi.testclient import TestClient

    from server.app.main import app

    response = TestClient(app).get("/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
