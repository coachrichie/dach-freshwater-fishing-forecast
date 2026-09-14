"""Deterministic timezone-aware solar events."""

from __future__ import annotations

import math
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, field_validator


class SunEvents(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    sunrise: datetime | None
    sunset: datetime | None
    civil_dawn: datetime | None
    civil_dusk: datetime | None

    @field_validator("sunrise", "sunset", "civil_dawn", "civil_dusk")
    @classmethod
    def timezone_aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("sun event must be timezone-aware")
        return value


def _event(
    day: date, latitude: float, longitude: float, zenith: float, zone: ZoneInfo, rising: bool
) -> datetime | None:
    day_of_year = day.timetuple().tm_yday
    lng_hour = longitude / 15.0
    approx = day_of_year + ((6 - lng_hour) / 24 if rising else (18 - lng_hour) / 24)
    mean_anomaly = (0.9856 * approx) - 3.289
    true_longitude = mean_anomaly + 1.916 * math.sin(math.radians(mean_anomaly))
    true_longitude += 0.020 * math.sin(math.radians(2 * mean_anomaly)) + 282.634
    true_longitude %= 360
    right_ascension = math.degrees(
        math.atan(0.91764 * math.tan(math.radians(true_longitude)))
    ) % 360
    longitude_quadrant = math.floor(true_longitude / 90) * 90
    right_ascension_quadrant = math.floor(right_ascension / 90) * 90
    right_ascension += longitude_quadrant - right_ascension_quadrant
    right_ascension /= 15
    sin_declination = 0.39782 * math.sin(math.radians(true_longitude))
    cos_declination = math.cos(math.asin(sin_declination))
    cos_hour = (
        math.cos(math.radians(zenith))
        - sin_declination * math.sin(math.radians(latitude))
    ) / (cos_declination * math.cos(math.radians(latitude)))
    if cos_hour > 1 or cos_hour < -1:
        return None
    hour_angle = math.degrees(math.acos(cos_hour))
    if rising:
        hour_angle = 360 - hour_angle
    local_mean_time = hour_angle / 15 + right_ascension - 0.06571 * approx - 6.622
    utc_hours = (local_mean_time - lng_hour) % 24
    utc_dt = datetime.combine(day, time.min).replace(tzinfo=ZoneInfo("UTC"))
    event_utc = utc_dt + timedelta(hours=utc_hours)
    return event_utc.astimezone(zone)


def sun_events(day: date, latitude: float, longitude: float, timezone: str) -> SunEvents:
    try:
        zone = ZoneInfo(timezone)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"invalid timezone: {timezone}") from exc
    return SunEvents(
        sunrise=_event(day, latitude, longitude, 90.833, zone, True),
        sunset=_event(day, latitude, longitude, 90.833, zone, False),
        civil_dawn=_event(day, latitude, longitude, 96.0, zone, True),
        civil_dusk=_event(day, latitude, longitude, 96.0, zone, False),
    )
