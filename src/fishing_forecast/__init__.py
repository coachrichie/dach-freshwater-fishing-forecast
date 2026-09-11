"""Typed building blocks for the DACH freshwater fishing forecast."""

from .config import MODEL_VERSION, PROVIDER_URL, SUPPORTED_SPECIES
from .models import (
    ForecastRun,
    ForecastSettings,
    Prediction,
    Species,
    SpeciesProfile,
    WeatherRecord,
)

__all__ = [
    "MODEL_VERSION",
    "PROVIDER_URL",
    "SUPPORTED_SPECIES",
    "ForecastRun",
    "ForecastSettings",
    "Prediction",
    "Species",
    "SpeciesProfile",
    "WeatherRecord",
]
