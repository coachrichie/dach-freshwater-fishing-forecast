"""Pydantic models for normalized forecast data and reproducible predictions."""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Species(StrEnum):
    """Freshwater species supported by the first DACH release."""

    BROWN_TROUT = "brown_trout"
    LAKE_TROUT = "lake_trout"
    PIKE = "pike"
    ZANDER = "zander"
    PERCH = "perch"
    CARP = "carp"
    TENCH = "tench"
    EEL = "eel"
    WELS_CATFISH = "wels_catfish"


Confidence = Literal["low", "medium", "high"]


class ModelBase(BaseModel):
    """Shared strict model settings."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        validate_assignment=True,
    )


class SpeciesProfile(ModelBase):
    """Versioned, transparent biological preferences for one species."""

    species: Species
    temperature_optimum_c: tuple[float, float] = Field(min_length=2, max_length=2)
    temperature_tolerance_c: tuple[float, float] = Field(min_length=2, max_length=2)
    preferred_light_phase: str = Field(min_length=1)
    wind_sensitivity: float = Field(ge=-1, le=1)
    cloud_sensitivity: float = Field(ge=-1, le=1)
    precipitation_preference: float = Field(ge=-1, le=1)
    pressure_trend_sensitivity: float = Field(ge=-1, le=1)
    habitat_modifiers: dict[str, float] = Field(default_factory=dict)
    source_note: str = Field(min_length=1)
    confidence: Confidence

    temperature_unit: ClassVar[str] = "°C"

    @property
    def units(self) -> dict[str, str]:
        return {"temperature": self.temperature_unit}

    @field_validator("temperature_optimum_c", "temperature_tolerance_c")
    @classmethod
    def validate_temperature_range(cls, value: tuple[float, float]) -> tuple[float, float]:
        if value[0] > value[1]:
            raise ValueError("temperature range minimum must not exceed maximum")
        return value


class WeatherRecord(ModelBase):
    """One normalized hourly weather observation with explicit SI-like units."""

    timestamp: datetime
    temperature_c: float
    apparent_temperature_c: float | None = None
    precipitation_probability_pct: float | None = Field(default=None, ge=0, le=100)
    precipitation_mm: float | None = Field(default=None, ge=0)
    cloud_cover_pct: float | None = Field(default=None, ge=0, le=100)
    wind_speed_mps: float | None = Field(default=None, ge=0)
    wind_direction_deg: float | None = Field(default=None, ge=0, lt=360)
    surface_pressure_hpa: float | None = Field(default=None, gt=0)
    weather_code: int | None = None

    temperature_unit: ClassVar[str] = "°C"
    precipitation_unit: ClassVar[str] = "mm"
    wind_speed_unit: ClassVar[str] = "m/s"
    pressure_unit: ClassVar[str] = "hPa"

    @property
    def units(self) -> dict[str, str]:
        return {
            "temperature": self.temperature_unit,
            "precipitation": self.precipitation_unit,
            "wind_speed": self.wind_speed_unit,
            "pressure": self.pressure_unit,
        }

    @field_validator("timestamp")
    @classmethod
    def require_timezone_aware_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamp must be timezone-aware")
        return value


class ForecastRun(ModelBase):
    """Normalized provider output plus the metadata needed to reproduce it."""

    records: list[WeatherRecord]
    provider_url: str = Field(min_length=1)
    retrieved_at: datetime
    timezone: str = Field(min_length=1)
    model_version: str = Field(min_length=1)

    @field_validator("retrieved_at")
    @classmethod
    def require_timezone_aware_retrieval(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("retrieved_at must be timezone-aware")
        return value


class Prediction(ModelBase):
    """Explainable Fishing Conditions Index prediction for one species and hour."""

    species: Species
    timestamp: datetime
    score: float = Field(ge=0, le=10)
    confidence: float = Field(ge=0, le=1)
    explanation: str = Field(min_length=1)
    components: dict[str, float] = Field(default_factory=dict)
    model_version: str | None = None
    water_temperature_c: float | None = None
    water_temperature_provenance: Literal["measured", "estimated"] | None = None

    score_unit: ClassVar[str] = "FCI (0-10)"

    @field_validator("timestamp")
    @classmethod
    def require_timezone_aware_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamp must be timezone-aware")
        return value


class ForecastSettings(ModelBase):
    """Validated user input for a forecast request."""

    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    start_date: date
    end_date: date
    species: list[Species] = Field(min_length=1)
    water_type: str = Field(min_length=1)
    timezone: str = Field(min_length=1)

    @field_validator("latitude")
    @classmethod
    def validate_dach_latitude(cls, value: float) -> float:
        if not 45.0 <= value <= 56.0:
            raise ValueError("latitude must be within the DACH region")
        return value

    @field_validator("longitude")
    @classmethod
    def validate_dach_longitude(cls, value: float) -> float:
        if not 5.0 <= value <= 18.0:
            raise ValueError("longitude must be within the DACH region")
        return value

    def validate_dates(self) -> None:
        """Reject reversed or longer-than-seven-calendar-day forecast ranges."""

        if self.end_date < self.start_date:
            raise ValueError("end date must not be before start date")
        if (self.end_date - self.start_date).days + 1 > 7:
            raise ValueError("forecast range must not exceed seven days")

    @property
    def forecast_days(self) -> int:
        self.validate_dates()
        return (self.end_date - self.start_date).days + 1
