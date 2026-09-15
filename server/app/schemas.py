"""Strict public feedback request and response schemas."""

from __future__ import annotations

from math import isfinite
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from fishing_forecast.models import Species  # type: ignore[import-untyped]


class StrictModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        str_strip_whitespace=True,
        validate_assignment=True,
    )


TimeBucket = Literal[
    "pre_dawn",
    "dawn",
    "morning",
    "midday",
    "afternoon",
    "dusk",
    "evening",
    "night",
]
WaterType = Literal[
    "lake",
    "river",
    "stream",
    "pond",
    "reservoir",
    "canal",
    "gravel_pit",
    "alpine_lake",
    "other",
]
EffortBucket = Literal[
    "under_one_hour",
    "one_to_three_hours",
    "over_three_hours",
    "short",
    "medium",
    "long",
]
CoarseRegion = Literal[
    "DE",
    "AT",
    "CH",
    "DE-N",
    "DE-S",
    "DE-E",
    "DE-W",
    "AT-N",
    "AT-S",
    "AT-E",
    "AT-W",
    "CH-N",
    "CH-S",
    "CH-E",
    "CH-W",
    "dach",
]

_FEATURE_RANGES: dict[str, tuple[float, float]] = {
    "air_temperature_c": (-60.0, 60.0),
    "temperature_c": (-60.0, 60.0),
    "air_temp_c": (-60.0, 60.0),
    "water_temperature_c": (-5.0, 45.0),
    "water_temp_c": (-5.0, 45.0),
    "apparent_temperature_c": (-60.0, 60.0),
    "wind_speed_mps": (0.0, 100.0),
    "wind_mps": (0.0, 100.0),
    "wind_speed_ms": (0.0, 100.0),
    "wind_direction_deg": (0.0, 360.0),
    "cloud_cover_pct": (0.0, 100.0),
    "precipitation_probability_pct": (0.0, 100.0),
    "precipitation_probability": (0.0, 100.0),
    "precipitation_mm": (0.0, 500.0),
    "surface_pressure_hpa": (800.0, 1200.0),
    "pressure_hpa": (800.0, 1200.0),
    "weather_code": (0.0, 99.0),
}


class FeedbackEvent(StrictModel):
    """Anonymous, consented feedback event accepted by the public endpoint."""

    model_version: Annotated[str, Field(min_length=1, max_length=64)]
    species: Species
    caught: bool = Field(  # type: ignore[pydantic-alias]
        validation_alias=AliasChoices("caught", "outcome")
    )
    prediction_score: float = Field(  # type: ignore[pydantic-alias]
        ge=0.0,
        le=10.0,
        validation_alias=AliasChoices(
            "prediction_score", "original_prediction", "baseline_score", "prediction"
        ),
    )
    time_bucket: TimeBucket
    water_type: WaterType
    coarse_region: CoarseRegion | None = Field(  # type: ignore[pydantic-alias]
        default=None,
        validation_alias=AliasChoices("coarse_region", "region"),
    )
    effort_bucket: EffortBucket | None = None
    environmental_features: dict[str, float] = Field(  # type: ignore[pydantic-alias]
        min_length=1,
        max_length=32,
        validation_alias=AliasChoices("environmental_features", "feature_vector", "features"),
    )
    event_nonce: Annotated[
        str,
        Field(
            min_length=16,
            max_length=128,
            pattern=r"^[A-Za-z0-9_-]+$",
            validation_alias=AliasChoices("event_nonce", "nonce"),
        ),
    ]
    consent: Literal[True]

    @field_validator("species", mode="before")
    @classmethod
    def validate_species(cls, value: object) -> Species:
        if isinstance(value, Species):
            return value
        if not isinstance(value, str):
            raise ValueError("species must be an approved species value")
        try:
            return Species(value)
        except ValueError as exc:
            raise ValueError("species must be an approved species value") from exc

    @field_validator("caught", mode="before")
    @classmethod
    def validate_caught(cls, value: object) -> object:
        if not isinstance(value, bool):
            raise ValueError("caught must be a boolean")
        return value

    @field_validator("prediction_score", mode="before")
    @classmethod
    def validate_score(cls, value: object) -> object:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("prediction_score must be numeric")
        if not isfinite(float(value)):
            raise ValueError("prediction_score must be finite")
        return float(value)

    @field_validator("environmental_features", mode="before")
    @classmethod
    def validate_features(cls, value: object) -> object:
        if not isinstance(value, dict):
            raise ValueError("environmental_features must be an object")
        if not value:
            raise ValueError("environmental_features must not be empty")
        if len(value) > 32:
            raise ValueError("environmental_features contains too many values")
        converted: dict[str, float] = {}
        for name, raw in value.items():
            if name not in _FEATURE_RANGES:
                raise ValueError(f"unsupported environmental feature: {name}")
            if not isinstance(name, str) or not name:
                raise ValueError("environmental feature names must be non-empty strings")
            if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                raise ValueError(f"environmental feature {name} must be numeric")
            numeric = float(raw)
            if not isfinite(numeric):
                raise ValueError(f"environmental feature {name} must be finite")
            low, high = _FEATURE_RANGES[name]
            if not low <= numeric <= high:
                raise ValueError(f"environmental feature {name} is outside its allowed range")
            converted[name] = numeric
        return converted

    @model_validator(mode="after")
    def validate_privacy_fields(self) -> FeedbackEvent:
        if self.consent is not True:
            raise ValueError("explicit consent is required")
        return self


class FeedbackAccepted(StrictModel):
    """Public acknowledgement; it contains no submitted user data."""

    event_id: UUID
    status: Literal["accepted"] = "accepted"
