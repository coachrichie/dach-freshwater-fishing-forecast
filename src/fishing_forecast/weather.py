"""Open-Meteo adapter and normalized weather payload parser."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime, timedelta
from math import isfinite
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx

from .config import MODEL_VERSION, PROVIDER_URL
from .models import ForecastRun, ForecastSettings, WeatherRecord

_HOURLY_FIELDS = {
    "temperature_2m": "temperature_c",
    "apparent_temperature": "apparent_temperature_c",
    "precipitation_probability": "precipitation_probability_pct",
    "precipitation": "precipitation_mm",
    "cloud_cover": "cloud_cover_pct",
    "wind_speed_10m": "wind_speed_mps",
    "wind_direction_10m": "wind_direction_deg",
    "surface_pressure": "surface_pressure_hpa",
    "weather_code": "weather_code",
}
_REQUIRED_ARRAYS = ("time", *_HOURLY_FIELDS)
_EXPECTED_UNITS = {
    "time": "unixtime",
    "temperature_2m": "\N{DEGREE SIGN}C",
    "apparent_temperature": "\N{DEGREE SIGN}C",
    "precipitation_probability": "%",
    "precipitation": "mm",
    "cloud_cover": "%",
    "wind_speed_10m": "km/h",
    "wind_direction_10m": "\N{DEGREE SIGN}",
    "surface_pressure": "hPa",
    "weather_code": "wmo code",
}


def _timezone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"invalid timezone: {name}") from exc


def parse_open_meteo(payload: Mapping[str, Any]) -> list[WeatherRecord]:
    """Validate and normalize an Open-Meteo hourly response."""
    if not isinstance(payload, Mapping) or not isinstance(payload.get("hourly"), Mapping):
        raise ValueError("Open-Meteo payload must contain an hourly object")
    hourly = payload["hourly"]
    timezone_name = payload.get("timezone")
    if not isinstance(timezone_name, str) or not timezone_name:
        raise ValueError("Open-Meteo payload must contain a timezone")
    zone = _timezone(timezone_name)
    units = payload.get("hourly_units")
    if not isinstance(units, Mapping):
        raise ValueError("Open-Meteo payload must contain hourly_units")
    for field, expected in _EXPECTED_UNITS.items():
        if units.get(field) != expected:
            raise ValueError(f"hourly_units {field} must be {expected}")
    arrays: dict[str, list[Any]] = {}
    for provider_key in _REQUIRED_ARRAYS:
        value = hourly.get(provider_key)
        if not isinstance(value, list):
            raise ValueError(f"hourly field {provider_key} must be an array")
        arrays[provider_key] = value
    length = len(arrays["time"])
    if length == 0:
        raise ValueError("hourly arrays must be non-empty")
    if any(len(values) != length for values in arrays.values()):
        raise ValueError("hourly arrays must have the same length")
    records: list[WeatherRecord] = []
    previous_timestamp: datetime | None = None
    for index, raw_time in enumerate(arrays["time"]):
        if isinstance(raw_time, bool) or not isinstance(raw_time, (int, float)):
            raise ValueError("hourly time values must be numeric Unix timestamps")
        if not isfinite(float(raw_time)):
            raise ValueError("hourly time values must be finite")
        try:
            timestamp = datetime.fromtimestamp(raw_time, UTC).astimezone(zone)
        except (OverflowError, OSError, ValueError) as exc:
            raise ValueError("hourly time values must be valid timestamps") from exc
        if previous_timestamp is not None:
            previous_utc = previous_timestamp.astimezone(UTC)
            if timestamp.astimezone(UTC) <= previous_utc:
                raise ValueError("hourly timestamps must be strictly increasing and unique")
        values = {field: arrays[key][index] for key, field in _HOURLY_FIELDS.items()}
        for field, value in values.items():
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, (int, float))
            ):
                raise ValueError(f"hourly field {field} must contain numeric values or null")
            if value is not None and not isfinite(float(value)):
                raise ValueError(f"hourly field {field} must contain finite values")
        if values["wind_speed_mps"] is not None:
            values["wind_speed_mps"] = values["wind_speed_mps"] / 3.6
        try:
            records.append(WeatherRecord(timestamp=timestamp, **values))
        except ValueError as exc:
            raise ValueError("hourly weather record failed schema validation") from exc
        previous_timestamp = timestamp
    return records


def ensure_requested_coverage(records: list[WeatherRecord], start: date, end: date) -> None:
    covered = {record.timestamp.date() for record in records}
    requested = {start + timedelta(days=offset) for offset in range((end - start).days + 1)}
    if not requested.issubset(covered):
        raise ValueError("weather response does not provide requested coverage")


class OpenMeteoClient:
    """Bounded, injectable HTTP client for Open-Meteo."""

    def __init__(
        self,
        *,
        timeout: float = 10.0,
        max_retries: int = 2,
        backoff_seconds: float = 0.25,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if max_retries < 0:
            raise ValueError("max_retries must be non-negative")
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff_seconds = backoff_seconds
        self.transport = transport
        self.sleep = sleep

    def fetch(self, settings: ForecastSettings) -> ForecastRun:
        params: dict[str, str | float] = {
            "latitude": settings.latitude,
            "longitude": settings.longitude,
            "start_date": settings.start_date.isoformat(),
            "end_date": settings.end_date.isoformat(),
            "timezone": settings.timezone,
            "hourly": ",".join(_HOURLY_FIELDS),
            "timeformat": "unixtime",
            "wind_speed_unit": "kmh",
        }
        response: httpx.Response | None = None
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
                for attempt in range(self.max_retries + 1):
                    try:
                        response = client.get(PROVIDER_URL, params=params)
                    except httpx.TimeoutException as exc:
                        if attempt >= self.max_retries:
                            raise TimeoutError("weather provider timed out") from exc
                        self.sleep(self.backoff_seconds * (2**attempt))
                        continue
                    if response.status_code == 429 or response.status_code >= 500:
                        if attempt < self.max_retries:
                            self.sleep(self.backoff_seconds * (2**attempt))
                            continue
                    response.raise_for_status()
                    break
        except httpx.HTTPError as exc:
            raise RuntimeError("weather provider request failed") from exc
        assert response is not None
        try:
            payload = response.json()
        except ValueError as exc:
            raise ValueError("Open-Meteo response was not valid JSON") from exc
        records = parse_open_meteo(payload)
        if payload["timezone"] != settings.timezone:
            raise ValueError("weather response timezone does not match requested timezone")
        ensure_requested_coverage(records, settings.start_date, settings.end_date)
        timezone_name = payload["timezone"]
        return ForecastRun(
            records=records,
            provider_url=PROVIDER_URL,
            retrieved_at=datetime.now(UTC),
            timezone=timezone_name,
            model_version=MODEL_VERSION,
        )
