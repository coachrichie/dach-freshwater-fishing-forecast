import json
from datetime import UTC, date
from pathlib import Path

import httpx
import pytest

from fishing_forecast.models import ForecastSettings, Species
from fishing_forecast.weather import OpenMeteoClient, parse_open_meteo

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "open_meteo.json").read_text())


def settings() -> ForecastSettings:
    return ForecastSettings(
        latitude=48.137,
        longitude=11.575,
        start_date=date(2026, 3, 29),
        end_date=date(2026, 3, 29),
        species=[Species.PIKE],
        water_type="lake",
        timezone="Europe/Berlin",
    )


def test_parse_open_meteo_normalizes_arrays_units_and_dst_timestamps() -> None:
    records = parse_open_meteo(FIXTURE)
    assert len(records) == 23
    assert records[0].timestamp.isoformat() == "2026-03-29T00:00:00+01:00"
    assert records[1].wind_speed_mps == pytest.approx(2.0)
    assert records[1].apparent_temperature_c is None
    assert records[3].timestamp.utcoffset().total_seconds() == 7200


def test_parse_open_meteo_distinguishes_autumn_dst_fold() -> None:
    payload = json.loads(json.dumps(FIXTURE))
    payload["hourly"]["time"] = [1792886400, 1792890000]
    for key, values in payload["hourly"].items():
        if key != "time":
            payload["hourly"][key] = values[:2]
    records = parse_open_meteo(payload)
    assert [record.timestamp.isoformat() for record in records] == [
        "2026-10-25T02:00:00+02:00",
        "2026-10-25T02:00:00+01:00",
    ]
    assert records[0].timestamp.timestamp() != records[1].timestamp.timestamp()


def test_parse_open_meteo_rejects_unexpected_units() -> None:
    payload = json.loads(json.dumps(FIXTURE))
    payload["hourly_units"]["wind_speed_10m"] = "m/s"
    with pytest.raises(ValueError, match="wind_speed_10m.*km/h"):
        parse_open_meteo(payload)


def test_parse_open_meteo_rejects_malformed_or_mismatched_arrays() -> None:
    payload = json.loads(json.dumps(FIXTURE))
    payload["hourly"]["temperature_2m"] = [1.0]
    with pytest.raises(ValueError, match="same length"):
        parse_open_meteo(payload)

    payload = json.loads(json.dumps(FIXTURE))
    payload["hourly"]["time"] = "not-an-array"
    with pytest.raises(ValueError, match="array"):
        parse_open_meteo(payload)


def test_open_meteo_retries_429_then_returns_forecast_run() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        assert request.url.params["timeformat"] == "unixtime"
        assert request.url.params["wind_speed_unit"] == "kmh"
        if calls == 1:
            return httpx.Response(429, request=request)
        return httpx.Response(200, json=FIXTURE, request=request)

    client = OpenMeteoClient(
        transport=httpx.MockTransport(handler), sleep=lambda _: None, max_retries=1
    )
    result = client.fetch(settings())
    assert calls == 2
    assert result.records[0].temperature_c == 8.0
    assert result.provider_url.startswith("https://api.open-meteo.com")
    assert result.retrieved_at.tzinfo is UTC


def test_open_meteo_timeout_is_reported_without_unbounded_retry() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    client = OpenMeteoClient(
        transport=httpx.MockTransport(handler), sleep=lambda _: None, max_retries=1
    )
    with pytest.raises(TimeoutError, match="timed out"):
        client.fetch(settings())
