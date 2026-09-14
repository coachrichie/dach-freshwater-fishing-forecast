import json
import os
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from fishing_forecast.astronomy import SunEvents
from fishing_forecast.biology import load_species_profiles
from fishing_forecast.geography import is_dach_coordinate
from fishing_forecast.models import ForecastSettings, Species, WeatherRecord
from fishing_forecast.reporting import render_html
from fishing_forecast.scoring import score_prediction
from fishing_forecast.weather import OpenMeteoClient, parse_open_meteo


def _settings(days: int = 1) -> ForecastSettings:
    return ForecastSettings(
        latitude=48.137,
        longitude=11.575,
        start_date=date(2026, 3, 29),
        end_date=date(2026, 3, 29) + timedelta(days=days - 1),
        species=[Species.PIKE],
        water_type="lake",
        timezone="Europe/Berlin",
    )


def _sun() -> SunEvents:
    return SunEvents(
        civil_dawn=datetime(2026, 6, 15, 4, 30, tzinfo=UTC),
        sunrise=datetime(2026, 6, 15, 5, tzinfo=UTC),
        sunset=datetime(2026, 6, 15, 21, tzinfo=UTC),
        civil_dusk=datetime(2026, 6, 15, 21, 30, tzinfo=UTC),
    )


def _record(**changes: object) -> WeatherRecord:
    values: dict[str, object] = {
        "timestamp": datetime(2026, 6, 15, 12, tzinfo=UTC),
        "temperature_c": 12.0,
        "precipitation_probability_pct": 10.0,
        "precipitation_mm": 0.0,
        "cloud_cover_pct": 30.0,
        "wind_speed_mps": 2.0,
        "surface_pressure_hpa": 1015.0,
    }
    values.update(changes)
    return WeatherRecord(**values)


def test_profiles_load_from_package_resource_when_cwd_is_not_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    profiles = load_species_profiles()
    assert set(profiles) == set(Species)


def test_built_wheel_loads_profiles_outside_checkout(tmp_path: Path) -> None:
    wheels = sorted((Path(__file__).parents[1] / "dist").glob("*.whl"))
    if not wheels:
        pytest.skip("wheel is built by the packaging verification job")
    target = tmp_path / "installed"
    target.mkdir()
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--target",
            str(target),
            "--no-deps",
            str(wheels[-1]),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    env = os.environ.copy()
    env["PYTHONPATH"] = str(target)
    check_script = (
        "from fishing_forecast.biology import load_species_profiles; "
        "assert len(load_species_profiles()) == 9"
    )
    result = subprocess.run(
        [sys.executable, "-c", check_script],
        cwd=tmp_path,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0


@pytest.mark.parametrize(
    "latitude,longitude",
    [
        (50.0755, 14.4378),  # Prague
        (53.2194, 6.5665),  # Groningen
        (48.5734, 7.7521),  # Strasbourg
        (45.4642, 9.1900),  # Milan
    ],
)
def test_surrounding_country_cities_are_rejected(latitude: float, longitude: float) -> None:
    assert not is_dach_coordinate(latitude, longitude)


@pytest.mark.parametrize(
    "latitude,longitude",
    [(52.52, 13.405), (48.2082, 16.3738), (47.3769, 8.5417)],
)
def test_representative_dach_cities_are_accepted(latitude: float, longitude: float) -> None:
    assert is_dach_coordinate(latitude, longitude)


def test_provider_error_does_not_expose_url_or_coordinates() -> None:
    secret_url = "https://api.open-meteo.com/v1/forecast?latitude=48.137&longitude=11.575"

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"failed for {secret_url}", request=request)

    client = OpenMeteoClient(transport=httpx.MockTransport(handler), max_retries=0)
    with pytest.raises(RuntimeError) as error:
        client.fetch(_settings())
    assert "48.137" not in str(error.value)
    assert "11.575" not in str(error.value)
    assert "http" not in str(error.value).lower()


def test_parser_rejects_empty_duplicate_reversed_and_non_finite_payloads() -> None:
    payload = json.loads((Path(__file__).parent / "fixtures" / "open_meteo.json").read_text())
    payload["hourly"]["time"] = []
    for key in payload["hourly"]:
        payload["hourly"][key] = []
    with pytest.raises(ValueError, match="non-empty"):
        parse_open_meteo(payload)

    payload = json.loads((Path(__file__).parent / "fixtures" / "open_meteo.json").read_text())
    payload["hourly"]["time"] = [payload["hourly"]["time"][0]] * 3
    with pytest.raises(ValueError, match="strictly increasing"):
        parse_open_meteo(payload)

    payload = json.loads((Path(__file__).parent / "fixtures" / "open_meteo.json").read_text())
    payload["hourly"]["temperature_2m"][1] = float("inf")
    with pytest.raises(ValueError, match="finite"):
        parse_open_meteo(payload)


def test_parser_rejects_boolean_and_string_numeric_values_without_type_error() -> None:
    payload = json.loads((Path(__file__).parent / "fixtures" / "open_meteo.json").read_text())
    payload["hourly"]["temperature_2m"][1] = True
    with pytest.raises(ValueError, match="numeric"):
        parse_open_meteo(payload)

    payload = json.loads((Path(__file__).parent / "fixtures" / "open_meteo.json").read_text())
    payload["hourly"]["temperature_2m"][1] = "12"
    with pytest.raises(ValueError, match="numeric"):
        parse_open_meteo(payload)


def test_client_rejects_successful_response_without_requested_date_coverage() -> None:
    fixture = json.loads((Path(__file__).parent / "fixtures" / "open_meteo.json").read_text())

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=fixture, request=request)

    client = OpenMeteoClient(transport=httpx.MockTransport(handler), max_retries=0)
    with pytest.raises(ValueError, match="coverage"):
        client.fetch(_settings(days=2))


def test_water_type_changes_habitat_component_and_is_explained() -> None:
    profile = load_species_profiles()[Species.PIKE]
    lake = score_prediction(Species.PIKE, _record(), _sun(), profile, water_type="lake")
    river = score_prediction(Species.PIKE, _record(), _sun(), profile, water_type="river")
    assert lake.components["habitat"] != river.components["habitat"]
    assert "water type lake" in lake.explanation
    assert "water type river" in river.explanation


def test_history_and_season_are_used_by_water_temperature_estimator() -> None:
    profile = load_species_profiles()[Species.PIKE]
    current = _record(temperature_c=5.0)
    prior = _record(timestamp=current.timestamp - timedelta(hours=1), temperature_c=20.0)
    without_history = score_prediction(Species.PIKE, current, _sun(), profile)
    with_history = score_prediction(
        Species.PIKE, current, _sun(), profile, weather_history=[prior]
    )
    assert with_history.water_temperature_c != without_history.water_temperature_c
    assert "single-record" in without_history.explanation
    assert "history" in with_history.explanation


def test_report_renders_separate_species_traces_and_weather_solar_context() -> None:
    profiles = load_species_profiles()
    predictions = [
        score_prediction(
            Species.PIKE, _record(), _sun(), profiles[Species.PIKE], water_type="lake"
        ),
        score_prediction(
            Species.CARP, _record(), _sun(), profiles[Species.CARP], water_type="lake"
        ),
    ]
    html = render_html(
        predictions,
        {
            "location": "48.137,11.575",
            "timezone": "Europe/Berlin",
            "effective_model_version": predictions[0].model_version,
            "weather_records": [_record().model_dump(mode="json")],
            "solar_events": {"2026-06-15": _sun().model_dump(mode="json")},
            "component_weights": {"temperature": 0.28, "habitat": 0.10},
        },
    )
    assert '"name":"pike"' in html
    assert '"name":"carp"' in html
    assert "Weather overview" in html
    assert "Sunrise" in html and "Sunset" in html
    assert "Component contributions" in html
