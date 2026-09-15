"""Offline DACH country membership from a bundled Natural Earth GeoJSON.

The resource is a deterministic extraction of the Germany, Austria, and
Switzerland features from Natural Earth Admin 0 Countries 1:10m (v5.1.2).
It is intentionally suitable for regional input gating, not cadastral or
border-dispute precision.
"""

from __future__ import annotations

import json
from importlib.resources import files
from typing import Final

Coordinate = tuple[float, float]
Ring = tuple[Coordinate, ...]
Polygon = tuple[Ring, ...]

DACH_BOUNDARY_VERSION: Final[str] = "natural-earth-5.1.2-admin-0-10m-dach-extract"
DACH_BOUNDARY_SOURCE: Final[str] = (
    "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/"
    "v5.1.2/geojson/ne_10m_admin_0_countries.geojson"
)
DACH_BOUNDARY_LICENSE: Final[str] = "Public domain (Natural Earth Terms of Use)"


def _load_polygons() -> tuple[Polygon, ...]:
    resource = files("fishing_forecast.data").joinpath("dach-boundaries.geojson")
    payload = json.loads(resource.read_text(encoding="utf-8"))
    polygons: list[Polygon] = []
    for feature in payload["features"]:
        geometry = feature["geometry"]
        coordinates = geometry["coordinates"]
        if geometry["type"] == "Polygon":
            coordinates = [coordinates]
        for polygon in coordinates:
            polygons.append(
                tuple(
                    tuple((float(point[0]), float(point[1])) for point in ring)
                    for ring in polygon
                )
            )
    return tuple(polygons)


DACH_POLYGONS: Final[tuple[Polygon, ...]] = _load_polygons()


def _point_in_ring(longitude: float, latitude: float, ring: Ring) -> bool:
    """Return whether a point is inside or exactly on a linear ring."""

    inside = False
    previous_longitude, previous_latitude = ring[-1]
    for current_longitude, current_latitude in ring:
        cross_product = (longitude - previous_longitude) * (
            current_latitude - previous_latitude
        ) - (latitude - previous_latitude) * (current_longitude - previous_longitude)
        if (
            abs(cross_product) < 1e-12
            and min(previous_longitude, current_longitude) <= longitude <= max(
                previous_longitude, current_longitude
            )
            and min(previous_latitude, current_latitude) <= latitude <= max(
                previous_latitude, current_latitude
            )
        ):
            return True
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


def _point_in_polygon(longitude: float, latitude: float, polygon: Polygon) -> bool:
    return _point_in_ring(longitude, latitude, polygon[0]) and not any(
        _point_in_ring(longitude, latitude, hole) for hole in polygon[1:]
    )


def is_dach_coordinate(latitude: float, longitude: float) -> bool:
    """Return true for points inside the bundled D/A/CH country outlines."""

    return any(_point_in_polygon(longitude, latitude, polygon) for polygon in DACH_POLYGONS)
