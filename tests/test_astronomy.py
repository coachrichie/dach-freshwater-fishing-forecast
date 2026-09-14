from datetime import date

import pytest

from fishing_forecast.astronomy import SunEvents, sun_events


def test_sun_events_are_timezone_aware_and_follow_dst() -> None:
    winter = sun_events(date(2026, 1, 15), 48.137, 11.575, "Europe/Berlin")
    summer = sun_events(date(2026, 7, 15), 48.137, 11.575, "Europe/Berlin")
    assert isinstance(winter, SunEvents)
    assert winter.sunrise is not None and winter.sunset is not None
    assert winter.sunrise.tzinfo is not None
    assert winter.sunrise.utcoffset().total_seconds() == 3600
    assert summer.sunrise is not None
    assert summer.sunrise.utcoffset().total_seconds() == 7200
    assert winter.sunrise < winter.sunset
    assert winter.civil_dawn < winter.sunrise
    assert winter.sunset < winter.civil_dusk
    assert 7 <= winter.sunrise.hour <= 9
    assert 15 <= winter.sunset.hour <= 17
    assert summer.civil_dawn < summer.sunrise < summer.sunset < summer.civil_dusk
    assert 4 <= summer.sunrise.hour <= 6
    assert 20 <= summer.sunset.hour <= 22


def test_sun_events_can_represent_missing_sunrise() -> None:
    events = sun_events(date(2026, 6, 21), 70.0, 20.0, "Europe/Oslo")
    assert events.sunrise is None
    assert events.sunset is None
    assert events.civil_dawn is None
    assert events.civil_dusk is None


def test_sun_events_reject_invalid_timezone() -> None:
    with pytest.raises(ValueError, match="timezone"):
        sun_events(date(2026, 6, 1), 48.137, 11.575, "Not/AZone")
