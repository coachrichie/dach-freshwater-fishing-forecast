"""Open-Meteo adapter and normalized weather payload parser."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime, timedelta
from datetime import time as datetime_time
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


def _finite_number(value: object, label: str) -> float:
    """Convert provider numerics without leaking OverflowError or TypeError."""

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must contain numeric values")
    try:
        converted = float(value)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError(f"{label} must contain finite numeric values") from exc
    if not isfinite(converted):
        raise ValueError(f"{label} must contain finite numeric values")
    return converted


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
    if length > 1 and all(
        isinstance(value, (int, float)) and not isinstance(value, bool)
        for value in arrays["time"]
    ):
        previous_raw = _finite_number(arrays["time"][0], "hourly time values")
        for raw_time in arrays["time"][1:]:
            current_raw = _finite_number(raw_time, "hourly time values")
            if current_raw <= previous_raw:
                raise ValueError("hourly timestamps must be strictly increasing and unique")
            previous_raw = current_raw
    if any(len(values) != length for values in arrays.values()):
        raise ValueError("hourly arrays must have the same length")
    records: list[WeatherRecord] = []
    previous_timestamp: datetime | None = None
    for index, raw_time in enumerate(arrays["time"]):
        _finite_number(raw_time, "hourly time values")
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
            if value is not None:
                _finite_number(value, f"hourly field {field}")
        if values["wind_speed_mps"] is not None:
            values["wind_speed_mps"] = values["wind_speed_mps"] / 3.6
        try:
            records.append(WeatherRecord(timestamp=timestamp, **values))
        except ValueError as exc:
            raise ValueError("hourly weather record failed schema validation") from exc
        previous_timestamp = timestamp
    return records


def ensure_requested_coverage(
    records: list[WeatherRecord],
    start: date,
    end: date,
    timezone: str | None = None,
) -> None:
    """Require every requested local hourly instant, including DST folds."""

    if not records:
        raise ValueError("weather response does not provide hourly coverage")
    zone = _timezone(timezone) if timezone is not None else records[0].timestamp.tzinfo
    if not isinstance(zone, ZoneInfo):
        raise ValueError("hourly coverage timezone must be an IANA timezone")
    start_utc = datetime.combine(start, datetime_time.min, tzinfo=zone).astimezone(UTC)
    end_utc = datetime.combine(
        end + timedelta(days=1), datetime_time.min, tzinfo=zone
    ).astimezone(UTC)
    expected: set[int] = set()
    instant = start_utc
    while instant < end_utc:
        expected.add(int(instant.timestamp()))
        instant += timedelta(hours=1)
    covered = {int(record.timestamp.astimezone(UTC).timestamp()) for record in records}
    if not expected.issubset(covered):
        raise ValueError("weather response does not provide hourly coverage")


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
        terminal_error: str | None = None
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
                for attempt in range(self.max_retries + 1):
                    try:
                        response = client.get(PROVIDER_URL, params=params)
                    except httpx.TimeoutException:
                        if attempt >= self.max_retries:
                            terminal_error = "timeout"
                            break
                        self.sleep(self.backoff_seconds * (2**attempt))
                        continue
                    if response.status_code == 429 or response.status_code >= 500:
                        if attempt < self.max_retries:
                            self.sleep(self.backoff_seconds * (2**attempt))
                            continue
                    response.raise_for_status()
                    break
        except httpx.HTTPError:
            terminal_error = "request"
        if terminal_error == "timeout":
            raise TimeoutError("weather provider timed out")
        if terminal_error == "request":
            raise RuntimeError("weather provider request failed")
        assert response is not None
        try:
            payload = response.json()
        except ValueError as exc:
            raise ValueError("Open-Meteo response was not valid JSON") from exc
        records = parse_open_meteo(payload)
        if payload["timezone"] != settings.timezone:
            raise ValueError("weather response timezone does not match requested timezone")
        ensure_requested_coverage(
            records, settings.start_date, settings.end_date, settings.timezone
        )
        timezone_name = payload["timezone"]
        return ForecastRun(
            records=records,
            provider_url=PROVIDER_URL,
            retrieved_at=datetime.now(UTC),
            timezone=timezone_name,
            model_version=MODEL_VERSION,
        )
