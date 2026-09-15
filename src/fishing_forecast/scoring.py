"""Pure, explainable baseline Fishing Conditions Index scoring."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from math import isfinite, pi, sin
from typing import Literal

from .astronomy import SunEvents
from .biology import PROFILE_VERSION
from .config import MODEL_VERSION
from .models import Prediction, Species, SpeciesProfile, WeatherRecord

# Weights are deliberately kept in code beside the component names so reports
# and reviewers can inspect the exact baseline. They sum to one.
COMPONENT_WEIGHTS: dict[str, float] = {
    "temperature": 0.28,
    "light_phase": 0.17,
    "wind": 0.10,
    "cloud": 0.08,
    "precipitation": 0.10,
    "pressure_trend": 0.10,
    "weather_change": 0.07,
    "habitat": 0.10,
}
SCORING_MODEL_VERSION = f"{MODEL_VERSION}+{PROFILE_VERSION}"


def _clamp(value: float, lower: float = 0.0, upper: float = 1.0) -> float:
    return max(lower, min(upper, value))


def _temperature_score(value: float, profile: SpeciesProfile) -> float:
    optimum_low, optimum_high = profile.temperature_optimum_c
    tolerance_low, tolerance_high = profile.temperature_tolerance_c
    if not isfinite(value) or value < tolerance_low or value > tolerance_high:
        return 0.0
    if optimum_low <= value <= optimum_high:
        return 1.0
    if value < optimum_low:
        span = optimum_low - tolerance_low
        return _clamp((value - tolerance_low) / span) if span else 1.0
    span = tolerance_high - optimum_high
    return _clamp((tolerance_high - value) / span) if span else 1.0


def _phase(timestamp: datetime, events: SunEvents) -> str | None:
    if events.sunrise is None or events.sunset is None:
        return None
    if events.civil_dawn is not None and events.civil_dawn <= timestamp < events.sunrise:
        return "dawn"
    if events.sunrise <= timestamp < events.sunset:
        return "day"
    if events.civil_dusk is not None and events.sunset <= timestamp <= events.civil_dusk:
        return "dusk"
    return "night"


def _light_score(
    timestamp: datetime, events: SunEvents, preferred: str
) -> tuple[float | None, str]:
    phase = _phase(timestamp, events)
    if phase is None:
        return None, "light phase unavailable"
    preferred = preferred.strip().lower()
    if preferred in {"twilight", "dawn_dusk", "dawn/dusk"}:
        score = 1.0 if phase in {"dawn", "dusk"} else 0.35
    elif phase == preferred:
        score = 1.0
    elif {phase, preferred} <= {"dawn", "day"} or {phase, preferred} <= {"dusk", "night"}:
        score = 0.72
    else:
        score = 0.30
    return score, f"light phase {phase} (preferred {preferred})"


def _signed_preference(signal: float, sensitivity: float) -> float:
    return _clamp(0.5 + sensitivity * (_clamp(signal) - 0.5))


def _weather_change_score(weather_code: int | None) -> float | None:
    """Approximate short-term change/stability from a WMO weather code.

    A single record cannot measure change over time. When a code is present,
    this transparent severity proxy penalizes disruptive conditions; otherwise
    the component is omitted and its weight is renormalized.
    """

    if weather_code is None:
        return None
    if weather_code >= 95:
        return 0.15
    if weather_code >= 80:
        return 0.30
    if weather_code >= 70:
        return 0.40
    if weather_code >= 50:
        return 0.55
    if weather_code in {45, 48}:
        return 0.65
    if weather_code >= 1:
        return 0.80
    return 0.90


def _optional_components(
    record: WeatherRecord, profile: SpeciesProfile
) -> tuple[dict[str, float | None], list[str], list[str]]:
    components: dict[str, float | None] = {}
    missing: list[str] = []
    proxies: list[str] = []

    if record.wind_speed_mps is None:
        components["wind"] = None
        missing.append("wind")
    else:
        components["wind"] = _signed_preference(
            record.wind_speed_mps / 8.0, profile.wind_sensitivity
        )

    if record.cloud_cover_pct is None:
        components["cloud"] = None
        missing.append("cloud")
    else:
        components["cloud"] = _signed_preference(
            record.cloud_cover_pct / 100.0, profile.cloud_sensitivity
        )

    if record.precipitation_probability_pct is None and record.precipitation_mm is None:
        components["precipitation"] = None
        missing.append("precipitation")
    else:
        probability = (
            record.precipitation_probability_pct / 100.0
            if record.precipitation_probability_pct is not None
            else 0.0
        )
        amount = (
            _clamp(record.precipitation_mm / 10.0)
            if record.precipitation_mm is not None
            else probability
        )
        components["precipitation"] = _signed_preference(
            max(probability, amount), profile.precipitation_preference
        )

    if record.surface_pressure_hpa is None:
        components["pressure_trend"] = None
        missing.append("pressure trend")
    else:
        # A single hourly record cannot establish a true trend. This is an
        # explicit pressure-level proxy and is labelled as such in the text.
        proxies.append("pressure level proxy")
        pressure_signal = _clamp((record.surface_pressure_hpa - 1013.25) / 30.0, -1.0, 1.0)
        components["pressure_trend"] = _clamp(
            0.5 + profile.pressure_trend_sensitivity * pressure_signal
        )
    return components, missing, proxies


def score_prediction(
    species: Species,
    record: WeatherRecord,
    sun_events: SunEvents,
    profile: SpeciesProfile,
    measured_water_temp: float | None = None,
    water_type: str = "default",
    weather_history: Sequence[WeatherRecord] | None = None,
) -> Prediction:
    """Return a transparent 0-10 conditions index, never a catch guarantee.

    Measured water temperature is authoritative. Without it, prior weather
    history is blended with a day-of-year seasonal baseline. A single-record
    call uses an explicit air-temperature fallback and reports that limitation.
    """

    if profile.species is not species:
        raise ValueError("profile species does not match requested species")
    if not isfinite(record.temperature_c):
        raise ValueError("record temperature_c must be finite")
    if measured_water_temp is not None and not isfinite(measured_water_temp):
        raise ValueError("measured_water_temp must be finite")
    if not isinstance(water_type, str) or not water_type.strip():
        raise ValueError("water_type must be a non-empty string")
    normalized_water_type = water_type.strip().lower()

    method: str
    water_confidence: float
    if measured_water_temp is not None:
        water_temperature = measured_water_temp
        method = "measured override"
        water_confidence = 1.0
    else:
        seasonal_baseline = 12.0 + 8.0 * sin(
            2.0 * pi * (record.timestamp.timetuple().tm_yday - 100) / 365.25
        )
        prior = [
            item.temperature_c
            for item in (weather_history or ())
            if item.timestamp < record.timestamp and isfinite(item.temperature_c)
        ]
        if prior:
            recent_air = sum(prior[-24:]) / min(len(prior), 24)
            water_temperature = (
                0.55 * recent_air + 0.25 * record.temperature_c + 0.20 * seasonal_baseline
            )
            method = "prior hourly air history plus seasonal day-of-year baseline"
            water_confidence = 0.65
        else:
            water_temperature = 0.75 * record.temperature_c + 0.25 * seasonal_baseline
            method = "single-record air-temperature fallback with seasonal baseline"
            water_confidence = 0.40
    provenance: Literal["measured", "estimated"] = (
        "measured" if measured_water_temp is not None else "estimated"
    )
    components: dict[str, float | None] = {
        "temperature": _temperature_score(water_temperature, profile),
    }
    light_score, light_text = _light_score(
        record.timestamp, sun_events, profile.preferred_light_phase
    )
    components["light_phase"] = light_score
    optional, missing, proxies = _optional_components(record, profile)
    components.update(optional)
    components["weather_change"] = _weather_change_score(record.weather_code)
    if components["weather_change"] is None:
        missing.append("weather change")
    else:
        proxies.append("WMO weather-code severity proxy")

    if any(
        event is None
        for event in (
            sun_events.sunrise,
            sun_events.sunset,
            sun_events.civil_dawn,
            sun_events.civil_dusk,
        )
    ):
        missing.append("sun event")

    habitat = profile.habitat_modifiers.get(normalized_water_type)
    habitat_source = normalized_water_type
    if habitat is None:
        habitat = profile.habitat_modifiers.get("default")
        habitat_source = "default fallback"
    if habitat is None:
        components["habitat"] = None
        missing.append("habitat context")
    else:
        components["habitat"] = _clamp(0.5 + habitat)

    available = {
        name: value
        for name, value in components.items()
        if value is not None and name in COMPONENT_WEIGHTS
    }
    weight_total = sum(COMPONENT_WEIGHTS[name] for name in available)
    effective_weights = (
        {name: COMPONENT_WEIGHTS[name] / weight_total for name in available}
        if weight_total
        else {}
    )
    contributions = {
        name: effective_weights[name] * value for name, value in available.items()
    }
    weighted = sum(contributions.values())
    score = _clamp(weighted) * 10.0

    confidence = {"low": 0.60, "medium": 0.75, "high": 0.90}[profile.confidence]
    if provenance == "estimated":
        confidence *= 0.85
    confidence *= 0.96 ** len(missing)
    confidence *= 0.92 ** len(proxies)
    if light_score is None:
        confidence *= 0.94

    component_text = ", ".join(
        f"{name}={value:.2f}" for name, value in components.items() if value is not None
    )
    explanation = (
        f"FCI conditions index (not a catch guarantee): {component_text}; {light_text}; "
        f"water temperature {water_temperature:.1f}°C ({provenance}; {method}); "
        f"water type {normalized_water_type} ({habitat_source}); "
        "component availability is shown explicitly below."
    )
    if "pressure level proxy" in proxies:
        explanation += (
            " Pressure component uses a pressure level proxy because one record "
            "cannot establish trend."
        )
    if proxies:
        explanation += " Proxy inputs: " + ", ".join(proxies) + "."
    if missing:
        explanation += " Missing optional inputs: " + ", ".join(missing) + "."

    return Prediction(
        species=species,
        timestamp=record.timestamp,
        score=max(0.0, min(10.0, score)),
        confidence=max(0.0, min(1.0, confidence)),
        explanation=explanation,
        components={name: value for name, value in components.items() if value is not None},
        effective_weights=effective_weights,
        contributions=contributions,
        missing_inputs=missing,
        model_version=SCORING_MODEL_VERSION,
        water_temperature_c=water_temperature,
        water_temperature_provenance=provenance,
        water_temperature_confidence=water_confidence,
        water_temperature_method=method,
        water_type=normalized_water_type,
    )
