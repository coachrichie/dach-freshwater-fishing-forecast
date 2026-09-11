"""Application constants shared by providers, scoring, and reports."""

from .models import Species

MODEL_VERSION = "baseline-1"
PROVIDER_URL = "https://api.open-meteo.com/v1/forecast"
SUPPORTED_SPECIES: tuple[Species, ...] = tuple(Species)

# This deliberately conservative rectangle contains Germany, Austria, and
# Switzerland while rejecting obviously unrelated locations before a provider call.
DACH_LATITUDE_BOUNDS = (45.0, 56.0)
DACH_LONGITUDE_BOUNDS = (5.0, 18.0)
