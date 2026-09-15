"""Derive the bundled D/A/CH GeoJSON from Natural Earth Admin 0 Countries.

Usage: python scripts/derive_dach_boundaries.py SOURCE.geojson OUTPUT.geojson
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

COUNTRIES = {"DEU", "AUT", "CHE"}


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit("usage: derive_dach_boundaries.py SOURCE.geojson OUTPUT.geojson")
    source_path, output_path = map(Path, sys.argv[1:])
    source = json.loads(source_path.read_text(encoding="utf-8"))
    features = [
        feature
        for feature in source["features"]
        if feature.get("properties", {}).get("ADM0_A3") in COUNTRIES
    ]
    if {feature["properties"]["ADM0_A3"] for feature in features} != COUNTRIES:
        raise SystemExit("source is missing one or more D/A/CH countries")
    output = {
        "type": "FeatureCollection",
        "features": sorted(features, key=lambda item: item["properties"]["ADM0_A3"]),
    }
    output_path.write_text(json.dumps(output, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
