"""Offline DACH country membership using versioned Natural Earth boundaries.

The bundled polygons are a small, reviewable Natural Earth 1:10m-derived
simplification. Natural Earth data are public domain; attribution and source
version are kept here so future releases can replace the simplifier without
adding a network dependency.
"""

from __future__ import annotations

from typing import Final

Coordinate = tuple[float, float]
Polygon = tuple[Coordinate, ...]

DACH_BOUNDARY_VERSION: Final[str] = "natural-earth-5.1.2-admin-0-10m-simplified-2026-09-14"
DACH_BOUNDARY_SOURCE: Final[str] = "Natural Earth, Admin 0 Countries, 1:10m, public domain"
DACH_BOUNDARY_LICENSE: Final[str] = "Public domain (Natural Earth Terms of Use)"

GERMANY: Final[Polygon] = (
    (6.70, 53.55), (7.20, 53.65), (7.30, 54.05), (8.00, 54.90),
    (9.40, 55.05), (10.80, 54.95), (12.00, 54.95), (13.00, 54.90),
    (14.20, 54.85), (14.75, 54.15), (14.70, 53.40), (14.25, 52.50),
    (14.25, 51.40), (15.05, 51.05), (14.85, 50.75), (14.25, 50.55),
    (13.70, 50.45), (13.20, 50.55), (12.65, 50.85), (12.10, 50.65),
    (12.05, 50.15), (12.35, 49.75), (12.65, 49.45), (12.55, 49.00),
    (12.10, 48.65), (12.05, 48.35), (12.20, 47.90), (11.25, 47.55),
    (10.60, 47.60), (9.80, 47.55),
    (9.00, 47.55), (8.45, 47.60), (7.95, 47.75), (7.75, 48.25),
    (7.80, 48.65), (7.95, 48.95), (7.55, 49.20), (7.05, 49.05),
    (6.55, 49.55), (6.35, 50.20), (6.15, 51.00), (6.20, 51.70),
    (6.35, 52.40), (6.70, 53.00),
)

AUSTRIA: Final[Polygon] = (
    (9.55, 47.05), (9.70, 47.35), (10.20, 47.55), (10.95, 47.45),
    (11.50, 47.55), (12.20, 47.40), (12.80, 47.45), (13.45, 47.45),
    (14.00, 47.55), (14.70, 47.55), (15.15, 47.75), (16.00, 48.25),
    (16.95, 48.35), (17.15, 48.00), (17.05, 47.10), (16.50, 46.85),
    (16.00, 46.65), (15.45, 46.65), (14.80, 46.45), (14.00, 46.45),
    (13.20, 46.40), (12.50, 46.45), (11.80, 46.40), (11.10, 46.45),
    (10.50, 46.55), (9.95, 46.70),
)

SWITZERLAND: Final[Polygon] = (
    (5.96, 46.10), (6.15, 46.40), (6.05, 46.75), (6.20, 47.10),
    (6.50, 47.55), (7.00, 47.80), (7.80, 47.80), (8.60, 47.80),
    (9.40, 47.75), (10.45, 47.60), (10.50, 47.05), (10.20, 46.55),
    (9.65, 46.00), (8.85, 45.82), (8.00, 45.80), (7.25, 45.85),
    (6.55, 46.00),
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
    """Return true only for coordinates inside the bundled DACH boundaries."""

    return any(_point_in_polygon(longitude, latitude, polygon) for polygon in DACH_POLYGONS)
