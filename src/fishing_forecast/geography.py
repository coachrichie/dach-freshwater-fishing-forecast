"""Offline DACH country membership for input validation."""

from __future__ import annotations

from typing import Final

Coordinate = tuple[float, float]  # longitude, latitude
Polygon = tuple[Coordinate, ...]

# Version this small, deliberately offline approximation so validation remains
# reproducible without geocoding or a network dependency.
DACH_BOUNDARY_VERSION: Final[str] = "2026-09-11-approx-v1"

GERMANY: Final[Polygon] = (
    (7.58, 47.58),
    (8.00, 47.58),
    (9.50, 47.55),
    (10.50, 47.45),
    (11.50, 47.35),
    (12.50, 47.45),
    (13.50, 47.55),
    (14.50, 48.00),
    (15.00, 48.30),
    (15.80, 48.60),
    (16.20, 49.20),
    (16.80, 50.00),
    (17.10, 51.00),
    (15.00, 51.00),
    (14.70, 52.00),
    (14.60, 53.00),
    (14.20, 54.00),
    (13.50, 54.70),
    (12.50, 54.80),
    (11.50, 54.90),
    (10.50, 54.90),
    (9.50, 54.85),
    (8.50, 54.90),
    (7.50, 54.80),
    (6.80, 54.50),
    (6.20, 53.80),
    (6.00, 53.00),
    (6.00, 52.00),
    (6.20, 51.20),
    (6.20, 50.80),
    (6.00, 50.00),
    (6.50, 49.30),
    (7.00, 49.00),
    (7.50, 48.80),
    (7.90, 48.90),
    (8.00, 48.50),
    (7.90, 48.10),
)

AUSTRIA: Final[Polygon] = (
    (9.50, 46.60),
    (10.30, 46.40),
    (11.00, 46.40),
    (11.80, 46.50),
    (12.80, 46.40),
    (13.80, 46.40),
    (14.80, 46.40),
    (15.80, 46.55),
    (16.50, 46.75),
    (17.10, 47.00),
    (17.15, 47.60),
    (17.00, 48.00),
    (16.50, 48.20),
    (16.00, 48.30),
    (15.00, 48.90),
    (14.20, 48.80),
    (13.50, 48.90),
    (12.50, 48.90),
    (11.50, 48.80),
    (10.50, 48.70),
    (9.80, 48.30),
    (9.50, 47.70),
)

SWITZERLAND: Final[Polygon] = (
    (5.96, 46.10),
    (6.00, 46.50),
    (6.10, 47.00),
    (6.50, 47.50),
    (7.00, 47.80),
    (8.00, 47.80),
    (9.00, 47.80),
    (10.00, 47.70),
    (10.50, 47.50),
    (10.50, 46.80),
    (10.20, 46.30),
    (9.50, 46.00),
    (8.50, 45.80),
    (7.50, 45.80),
    (6.50, 46.00),
)

DACH_POLYGONS: Final[tuple[Polygon, ...]] = (GERMANY, AUSTRIA, SWITZERLAND)


def _point_in_polygon(longitude: float, latitude: float, polygon: Polygon) -> bool:
    """Return whether a point is inside a polygon using an even-odd ray cast."""

    inside = False
    previous_longitude, previous_latitude = polygon[-1]
    for current_longitude, current_latitude in polygon:
        crosses_latitude = (current_latitude > latitude) != (previous_latitude > latitude)
        if crosses_latitude:
            crossing_longitude = (
                (previous_longitude - current_longitude)
                * (latitude - current_latitude)
                / (previous_latitude - current_latitude)
                + current_longitude
            )
            if longitude < crossing_longitude:
                inside = not inside
        previous_longitude, previous_latitude = current_longitude, current_latitude
    return inside


def is_dach_coordinate(latitude: float, longitude: float) -> bool:
    """Return true only for coordinates inside an offline DACH country polygon."""

    return any(_point_in_polygon(longitude, latitude, polygon) for polygon in DACH_POLYGONS)
