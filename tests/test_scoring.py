from datetime import UTC, datetime
from math import inf, nan

import pytest

from fishing_forecast.astronomy import SunEvents
from fishing_forecast.biology import PROFILE_VERSION, load_species_profiles
from fishing_forecast.config import MODEL_VERSION
from fishing_forecast.models import Species, WeatherRecord
from fishing_forecast.scoring import score_prediction

TIMESTAMP = datetime(2026, 6, 15, 12, tzinfo=UTC)


def _sun_events() -> SunEvents:
    return SunEvents(
        civil_dawn=datetime(2026, 6, 15, 4, 30, tzinfo=UTC),
        sunrise=datetime(2026, 6, 15, 5, 0, tzinfo=UTC),
        sunset=datetime(2026, 6, 15, 21, 0, tzinfo=UTC),
        civil_dusk=datetime(2026, 6, 15, 21, 30, tzinfo=UTC),
    )


def _record(**changes: object) -> WeatherRecord:
    values: dict[str, object] = {
        "timestamp": TIMESTAMP,
        "temperature_c": 12.0,
        "precipitation_probability_pct": 10.0,
        "precipitation_mm": 0.0,
        "cloud_cover_pct": 30.0,
        "wind_speed_mps": 2.0,
        "surface_pressure_hpa": 1015.0,
    }
    values.update(changes)
    return WeatherRecord(**values)


def test_profiles_cover_exactly_all_nine_species_and_are_documented() -> None:
    profiles = load_species_profiles()

    assert set(profiles) == set(Species)
    assert len(profiles) == 9
    for profile in profiles.values():
        assert profile.source_note
        assert profile.confidence in {"low", "medium", "high"}
        assert profile.temperature_optimum_c[0] <= profile.temperature_optimum_c[1]
        assert profile.temperature_tolerance_c[0] <= profile.temperature_tolerance_c[1]


def test_temperature_optimum_beats_tolerance_edge() -> None:
    profiles = load_species_profiles()
    profile = profiles[Species.BROWN_TROUT]
    optimum = sum(profile.temperature_optimum_c) / 2
    edge = profile.temperature_tolerance_c[0]

    in_optimum = score_prediction(
        Species.BROWN_TROUT,
        _record(),
        _sun_events(),
        profile,
        measured_water_temp=optimum,
    )
    at_tolerance_edge = score_prediction(
        Species.BROWN_TROUT,
        _record(),
        _sun_events(),
        profile,
        measured_water_temp=edge,
    )

    assert in_optimum.components["temperature"] > at_tolerance_edge.components["temperature"]


@pytest.mark.parametrize(
    ("timestamp", "expected_phase"),
    [
        (datetime(2026, 6, 15, 3, 0, tzinfo=UTC), "night"),
        (datetime(2026, 6, 15, 4, 45, tzinfo=UTC), "dawn"),
        (datetime(2026, 6, 15, 12, 0, tzinfo=UTC), "day"),
        (datetime(2026, 6, 15, 21, 15, tzinfo=UTC), "dusk"),
        (datetime(2026, 6, 15, 23, 0, tzinfo=UTC), "night"),
    ],
)
def test_light_phase_is_explainable_at_day_night_and_twilight(
    timestamp: datetime, expected_phase: str
) -> None:
    profiles = load_species_profiles()
    profile = profiles[Species.PIKE]
    prediction = score_prediction(
        Species.PIKE,
        _record(timestamp=timestamp),
        _sun_events(),
        profile,
    )

    assert f"light phase {expected_phase} (" in prediction.explanation
    assert "light_phase" in prediction.components


@pytest.mark.parametrize(
    ("timestamp", "expected_phase"),
    [
        (datetime(2026, 6, 15, 4, 29, tzinfo=UTC), "night"),
        (datetime(2026, 6, 15, 4, 30, tzinfo=UTC), "dawn"),
        (datetime(2026, 6, 15, 5, 0, tzinfo=UTC), "day"),
        (datetime(2026, 6, 15, 21, 0, tzinfo=UTC), "dusk"),
        (datetime(2026, 6, 15, 21, 30, tzinfo=UTC), "dusk"),
        (datetime(2026, 6, 15, 21, 31, tzinfo=UTC), "night"),
    ],
)
def test_light_phase_uses_explicit_solar_boundaries(
    timestamp: datetime, expected_phase: str
) -> None:
    prediction = score_prediction(
        Species.PIKE,
        _record(timestamp=timestamp),
        _sun_events(),
        load_species_profiles()[Species.PIKE],
    )

    assert f"light phase {expected_phase} (" in prediction.explanation


def test_precipitation_and_pressure_are_component_scores() -> None:
    profiles = load_species_profiles()
    profile = profiles[Species.CARP]
    dry = score_prediction(
        Species.CARP,
        _record(
            precipitation_probability_pct=0.0, precipitation_mm=0.0, surface_pressure_hpa=1025.0
        ),
        _sun_events(),
        profile,
    )
    wet = score_prediction(
        Species.CARP,
        _record(
            precipitation_probability_pct=100.0, precipitation_mm=10.0, surface_pressure_hpa=995.0
        ),
        _sun_events(),
        profile,
    )

    assert 0.0 <= wet.components["precipitation"] <= 1.0
    assert 0.0 <= wet.components["pressure_trend"] <= 1.0
    assert dry.components["precipitation"] != wet.components["precipitation"]
    assert dry.components["pressure_trend"] != wet.components["pressure_trend"]


def test_measured_temperature_overrides_weather_proxy_and_preserves_provenance() -> None:
    profile = load_species_profiles()[Species.PIKE]
    estimated = score_prediction(Species.PIKE, _record(temperature_c=2.0), _sun_events(), profile)
    measured = score_prediction(
        Species.PIKE,
        _record(temperature_c=2.0),
        _sun_events(),
        profile,
        measured_water_temp=18.0,
    )

    assert estimated.water_temperature_provenance == "estimated"
    assert measured.water_temperature_provenance == "measured"
    assert measured.water_temperature_c == 18.0
    assert estimated.water_temperature_c != measured.water_temperature_c
    assert measured.confidence > estimated.confidence


def test_missing_optional_data_reduces_confidence_without_inventing_components() -> None:
    profile = load_species_profiles()[Species.PIKE]
    complete = score_prediction(Species.PIKE, _record(), _sun_events(), profile)
    missing = score_prediction(
        Species.PIKE,
        _record(
            precipitation_probability_pct=None,
            precipitation_mm=None,
            cloud_cover_pct=None,
            wind_speed_mps=None,
            surface_pressure_hpa=None,
        ),
        SunEvents(sunrise=None, sunset=None, civil_dawn=None, civil_dusk=None),
        profile,
    )

    assert missing.confidence < complete.confidence
    assert "missing" in missing.explanation.lower()
    assert "wind" not in missing.components
    assert "cloud" not in missing.components
    assert "precipitation" not in missing.components
    assert "pressure_trend" not in missing.components
    assert "weather_change" not in missing.components
    assert "wind" in missing.missing_inputs


def test_weather_proxies_are_labelled_and_reduce_confidence() -> None:
    profile = load_species_profiles()[Species.PIKE]
    missing_pressure = score_prediction(
        Species.PIKE,
        _record(surface_pressure_hpa=None, weather_code=None),
        _sun_events(),
        profile,
    )
    pressure_proxy = score_prediction(
        Species.PIKE,
        _record(surface_pressure_hpa=1025.0),
        _sun_events(),
        profile,
    )
    weather_code_proxy = score_prediction(
        Species.PIKE,
        _record(surface_pressure_hpa=None, weather_code=95),
        _sun_events(),
        profile,
    )

    assert "pressure level proxy" not in missing_pressure.explanation
    assert "pressure level proxy" in pressure_proxy.explanation
    assert "WMO weather-code severity proxy" in weather_code_proxy.explanation
    assert pressure_proxy.confidence < 0.75 * 0.85
    assert weather_code_proxy.confidence < 0.75 * 0.85


@pytest.mark.parametrize("temperature", [nan, inf, -inf])
def test_non_finite_air_temperature_is_rejected_before_proxy_estimation(
    temperature: float,
) -> None:
    with pytest.raises(ValueError, match="finite"):
        score_prediction(
            Species.PIKE,
            _record(temperature_c=temperature),
            _sun_events(),
            load_species_profiles()[Species.PIKE],
        )


def test_prediction_provenance_includes_profile_version() -> None:
    prediction = score_prediction(
        Species.PIKE,
        _record(),
        _sun_events(),
        load_species_profiles()[Species.PIKE],
    )

    assert prediction.model_version == f"{MODEL_VERSION}+{PROFILE_VERSION}"


@pytest.mark.parametrize("species", list(Species))
def test_score_prediction_smoke_invariant_for_every_species(species: Species) -> None:
    prediction = score_prediction(
        species,
        _record(),
        _sun_events(),
        load_species_profiles()[species],
    )

    assert 0.0 <= prediction.score <= 10.0
    assert 0.0 <= prediction.confidence <= 1.0
    assert prediction.species is species


def test_score_is_clamped_to_fci_range() -> None:
    profile = load_species_profiles()[Species.CARP]
    prediction = score_prediction(
        Species.CARP,
        _record(temperature_c=-50.0, precipitation_probability_pct=100.0, precipitation_mm=100.0),
        _sun_events(),
        profile,
        measured_water_temp=100.0,
    )

    assert 0.0 <= prediction.score <= 10.0
