import json
import traceback
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest

from fishing_forecast.astronomy import SunEvents
from fishing_forecast.biology import load_species_profiles
from fishing_forecast.geography import is_dach_coordinate
from fishing_forecast.models import ForecastSettings, Species, WeatherRecord
from fishing_forecast.reporting import render_html, write_outputs
from fishing_forecast.scoring import score_prediction
from fishing_forecast.weather import OpenMeteoClient, ensure_requested_coverage, parse_open_meteo


def _settings(start: date = date(2026, 3, 29), end: date | None = None) -> ForecastSettings:
    return ForecastSettings(
        latitude=48.137,
        longitude=11.575,
        start_date=start,
        end_date=end or start,
        species=[Species.PIKE],
        water_type="lake",
        timezone="Europe/Berlin",
    )


@pytest.mark.parametrize(
    "latitude,longitude",
    [
        (52.52, 13.405),  # Berlin
        (48.2082, 16.3738),  # Vienna
        (47.3769, 8.5417),  # Zurich
        (48.3069, 14.2858),  # Linz
        (47.8095, 13.0550),  # Salzburg
        (47.5596, 7.5886),  # Basel
        (47.6779, 9.1732),  # Konstanz
    ],
)
def test_versioned_dach_boundaries_accept_dach_locations(latitude: float, longitude: float) -> None:
    assert is_dach_coordinate(latitude, longitude)


@pytest.mark.parametrize(
    "latitude,longitude",
    [
        (50.0755, 14.4378),  # Prague
        (53.2194, 6.5665),  # Groningen
        (52.2215, 6.8937),  # Enschede
        (48.5734, 7.7521),  # Strasbourg
        (45.4642, 9.1900),  # Milan
        (46.4983, 11.3548),  # Bolzano
    ],
)
def test_versioned_dach_boundaries_reject_surrounding_locations(
    latitude: float, longitude: float
) -> None:
    assert not is_dach_coordinate(latitude, longitude)


def test_terminal_http_status_traceback_does_not_chain_request_details() -> None:
    secret_url = "https://api.open-meteo.com/v1/forecast?latitude=48.137&longitude=11.575"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text=f"backend failed at {secret_url}", request=request)

    client = OpenMeteoClient(transport=httpx.MockTransport(handler), max_retries=0)
    with pytest.raises(RuntimeError, match="weather provider request failed") as caught:
        client.fetch(_settings())
    formatted = "".join(traceback.format_exception(caught.value))
    assert secret_url not in formatted
    assert "48.137" not in formatted
    assert "11.575" not in formatted
    assert "https://" not in formatted
    assert caught.value.__cause__ is None
    assert caught.value.__context__ is None


@pytest.mark.parametrize("exception_type", [httpx.ConnectError, httpx.ReadTimeout])
def test_terminal_transport_traceback_does_not_chain_request_details(
    exception_type: type[httpx.HTTPError],
) -> None:
    secret_url = "https://api.open-meteo.com/v1/forecast?latitude=48.137&longitude=11.575"

    def handler(request: httpx.Request) -> httpx.Response:
        raise exception_type(f"failed for {secret_url}", request=request)

    client = OpenMeteoClient(transport=httpx.MockTransport(handler), max_retries=0)
    expected_type = TimeoutError if exception_type is httpx.ReadTimeout else RuntimeError
    with pytest.raises(expected_type) as caught:
        client.fetch(_settings())
    formatted = "".join(traceback.format_exception(caught.value))
    assert secret_url not in formatted
    assert "48.137" not in formatted
    assert "11.575" not in formatted
    assert "https://" not in formatted
    assert caught.value.__cause__ is None
    assert caught.value.__context__ is None


def test_terminal_timeout_translation_preserves_retry_count_and_clears_context() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("timed out", request=request)

    client = OpenMeteoClient(
        transport=httpx.MockTransport(handler), sleep=lambda _: None, max_retries=2
    )
    with pytest.raises(TimeoutError, match="weather provider timed out") as caught:
        client.fetch(_settings())
    assert calls == 3
    assert caught.value.__cause__ is None
    assert caught.value.__context__ is None


def test_provider_numeric_overflow_is_controlled_value_error() -> None:
    payload = json.loads(
        (Path(__file__).parent / "fixtures" / "open_meteo.json").read_text(encoding="utf-8")
    )
    payload["hourly"]["temperature_2m"][1] = 10**400
    with pytest.raises(ValueError, match="finite|numeric|extreme"):
        parse_open_meteo(payload)


def _record(timestamp: datetime) -> WeatherRecord:
    return WeatherRecord(timestamp=timestamp, temperature_c=10.0)


def test_requested_coverage_requires_every_hour_not_just_each_date() -> None:
    zone = ZoneInfo("Europe/Berlin")
    start = date(2026, 3, 29)
    local_start = datetime.combine(start, time.min, tzinfo=zone).astimezone(UTC)
    records = [_record(local_start + timedelta(hours=offset)) for offset in range(22)]
    with pytest.raises(ValueError, match="hourly coverage"):
        ensure_requested_coverage(records, start, start, "Europe/Berlin")


def test_requested_coverage_counts_dst_fold_hours_by_utc_instant() -> None:
    zone = ZoneInfo("Europe/Berlin")
    start = date(2026, 10, 25)
    local_start = datetime.combine(start, time.min, tzinfo=zone).astimezone(UTC)
    local_end = datetime.combine(start + timedelta(days=1), time.min, tzinfo=zone).astimezone(UTC)
    records = []
    instant = local_start
    while instant < local_end:
        records.append(_record(instant.astimezone(zone)))
        instant += timedelta(hours=1)
    ensure_requested_coverage(records, start, start, "Europe/Berlin")


def _sun() -> SunEvents:
    return SunEvents(
        civil_dawn=datetime(2026, 6, 15, 4, 30, tzinfo=UTC),
        sunrise=datetime(2026, 6, 15, 5, tzinfo=UTC),
        sunset=datetime(2026, 6, 15, 21, tzinfo=UTC),
        civil_dusk=datetime(2026, 6, 15, 21, 30, tzinfo=UTC),
    )


def test_prediction_exposes_normalized_weights_and_reconciling_contributions() -> None:
    record = WeatherRecord(
        timestamp=datetime(2026, 6, 15, 12, tzinfo=UTC),
        temperature_c=12.0,
        cloud_cover_pct=30.0,
        wind_speed_mps=2.0,
        surface_pressure_hpa=1015.0,
        weather_code=3,
    )
    prediction = score_prediction(
        Species.PIKE, record, _sun(), load_species_profiles()[Species.PIKE], water_type="lake"
    )
    assert prediction.effective_weights
    assert prediction.contributions
    assert set(prediction.effective_weights) == set(prediction.contributions)
    assert sum(prediction.contributions.values()) == pytest.approx(prediction.score / 10)
    assert sum(prediction.effective_weights.values()) == pytest.approx(1.0)


def test_report_renders_per_prediction_audit_and_machine_visible_arithmetic(tmp_path: Path) -> None:
    record = WeatherRecord(
        timestamp=datetime(2026, 6, 15, 12, tzinfo=UTC),
        temperature_c=12.0,
        cloud_cover_pct=30.0,
        wind_speed_mps=2.0,
        surface_pressure_hpa=1015.0,
        weather_code=3,
    )
    prediction = score_prediction(
        Species.PIKE, record, _sun(), load_species_profiles()[Species.PIKE], water_type="lake"
    )
    metadata = {"component_weights": {"temperature": 0.28, "wind": 0.10}}
    html = render_html([prediction], metadata)
    manifest = write_outputs([prediction], metadata, tmp_path)
    assert "Prediction audit" in html
    assert "Effective weight" in html
    payload = json.loads(manifest.json_path.read_text(encoding="utf-8"))
    dumped = payload["predictions"][0]
    assert dumped["effective_weights"] == prediction.effective_weights
    assert dumped["contributions"] == prediction.contributions
