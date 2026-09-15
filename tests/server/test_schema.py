from __future__ import annotations

from copy import deepcopy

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
