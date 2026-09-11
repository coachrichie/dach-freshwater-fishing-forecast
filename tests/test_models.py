from datetime import UTC, date, datetime

import pytest
from pydantic import ValidationError

from fishing_forecast.models import (
    ForecastRun,
    ForecastSettings,
    Prediction,
    Species,
    SpeciesProfile,
    WeatherRecord,
)


def test_species_profile_accepts_supported_dach_species_and_explicit_units() -> None:
    profile = SpeciesProfile(
        species=Species.BROWN_TROUT,
        temperature_optimum_c=(9.0, 14.0),
        temperature_tolerance_c=(2.0, 20.0),
        preferred_light_phase="dawn",
        wind_sensitivity=0.2,
        cloud_sensitivity=0.3,
        precipitation_preference=0.1,
        pressure_trend_sensitivity=0.4,
        habitat_modifiers={"river": 1.0},
        source_note="Synthetic test profile",
        confidence="medium",
    )

    assert profile.species is Species.BROWN_TROUT
    assert profile.temperature_unit == "°C"
    assert profile.habitat_modifiers["river"] == 1.0


def test_forecast_settings_accept_valid_dach_coordinates_and_seven_calendar_days() -> None:
    settings = ForecastSettings(
        latitude=48.137,
        longitude=11.575,
        start_date=date(2026, 6, 1),
        end_date=date(2026, 6, 7),
        species=[Species.PIKE, Species.PERCH],
        water_type="lake",
        timezone="Europe/Berlin",
    )

    assert settings.validate_dates() is None
    assert settings.forecast_days == 7


def test_forecast_settings_reject_more_than_seven_days() -> None:
    with pytest.raises(ValueError, match="seven days"):
        ForecastSettings(
            latitude=47.3769,
            longitude=8.5417,
            start_date=date(2026, 6, 1),
            end_date=date(2026, 6, 8),
            species=[Species.CARP],
            water_type="lake",
            timezone="Europe/Zurich",
        )


def test_forecast_settings_reject_reversed_dates_during_construction() -> None:
    with pytest.raises(ValueError, match="before start date"):
        ForecastSettings(
            latitude=47.3769,
            longitude=8.5417,
            start_date=date(2026, 6, 8),
            end_date=date(2026, 6, 1),
            species=[Species.CARP],
            water_type="lake",
            timezone="Europe/Zurich",
        )


def test_models_reject_coercible_strings_in_strict_mode() -> None:
    with pytest.raises(ValidationError):
        WeatherRecord(
            timestamp=datetime(2026, 6, 1, 12, tzinfo=UTC),
            temperature_c="18.5",
        )

    with pytest.raises(ValidationError):
        ForecastSettings(
            latitude="48.137",
            longitude=11.575,
            start_date=date(2026, 6, 1),
            end_date=date(2026, 6, 2),
            species=[Species.PIKE],
            water_type="river",
            timezone="Europe/Berlin",
        )


def test_forecast_settings_reject_coordinates_outside_dach() -> None:
    with pytest.raises(ValidationError, match="DACH"):
        ForecastSettings(
            latitude=40.7128,
            longitude=-74.0060,
            start_date=date(2026, 6, 1),
            end_date=date(2026, 6, 2),
            species=[Species.PIKE],
            water_type="river",
            timezone="Europe/Berlin",
        )


@pytest.mark.parametrize(
    ("latitude", "longitude"),
    [
        (52.5200, 13.4050),  # Berlin, Germany
        (48.2082, 16.3738),  # Vienna, Austria
        (47.3769, 8.5417),  # Zurich, Switzerland
    ],
)
def test_forecast_settings_accept_representative_dach_points(
    latitude: float, longitude: float
) -> None:
    settings = ForecastSettings(
        latitude=latitude,
        longitude=longitude,
        start_date=date(2026, 6, 1),
        end_date=date(2026, 6, 2),
        species=[Species.PIKE],
        water_type="river",
        timezone="Europe/Berlin",
    )

    assert settings.latitude == latitude


@pytest.mark.parametrize(
    ("latitude", "longitude"),
    [
        (48.5734, 7.7521),  # Strasbourg, France
        (45.4642, 9.1900),  # Milan, Italy
    ],
)
def test_forecast_settings_reject_nearby_non_dach_points(latitude: float, longitude: float) -> None:
    with pytest.raises(ValidationError, match="DACH"):
        ForecastSettings(
            latitude=latitude,
            longitude=longitude,
            start_date=date(2026, 6, 1),
            end_date=date(2026, 6, 2),
            species=[Species.PIKE],
            water_type="river",
            timezone="Europe/Berlin",
        )


def test_species_enum_rejects_unknown_species() -> None:
    with pytest.raises(ValidationError):
        ForecastSettings(
            latitude=48.137,
            longitude=11.575,
            start_date=date(2026, 6, 1),
            end_date=date(2026, 6, 2),
            species=["salmon"],
            water_type="river",
            timezone="Europe/Berlin",
        )


def test_weather_record_requires_timezone_aware_timestamp_and_allows_null_optional_fields() -> None:
    record = WeatherRecord(
        timestamp=datetime(2026, 6, 1, 12, tzinfo=UTC),
        temperature_c=18.5,
        apparent_temperature_c=None,
        precipitation_probability_pct=None,
        precipitation_mm=None,
        cloud_cover_pct=None,
        wind_speed_mps=2.5,
        wind_direction_deg=None,
        surface_pressure_hpa=None,
        weather_code=None,
    )

    assert record.timestamp.tzinfo is not None
    assert record.precipitation_mm is None
    assert record.temperature_unit == "°C"
    assert record.wind_speed_unit == "m/s"
    assert record.precipitation_unit == "mm"

    with pytest.raises(ValidationError, match="timezone-aware"):
        WeatherRecord(
            timestamp=datetime(2026, 6, 1, 12),
            temperature_c=18.5,
        )


def test_forecast_run_and_prediction_keep_reproducibility_metadata() -> None:
    timestamp = datetime(2026, 6, 1, 12, tzinfo=UTC)
    record = WeatherRecord(timestamp=timestamp, temperature_c=18.5)
    run = ForecastRun(
        records=[record],
        provider_url="https://api.open-meteo.com/v1/forecast",
        retrieved_at=timestamp,
        timezone="Europe/Berlin",
        model_version="baseline-1",
    )
    prediction = Prediction(
        species=Species.PIKE,
        timestamp=timestamp,
        score=6.5,
        confidence=0.8,
        explanation="Moderate conditions",
        components={"temperature": 7.0},
    )

    assert run.model_version == "baseline-1"
    assert run.records[0].timestamp == timestamp
    assert prediction.score == 6.5
    assert prediction.score_unit == "FCI (0-10)"
