"""Versioned, data-backed freshwater species biology profiles.

The profile file intentionally contains only transparent preference parameters;
it is not a catch-probability model.  Values are broad baseline assumptions
for DACH freshwater species and should be refined with local evidence.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from importlib import resources
from typing import Any

from .models import Species, SpeciesProfile

PROFILE_VERSION = "biology-1"
PROFILE_RESOURCE = "data/species_profiles.yml"


def load_species_profiles() -> dict[Species, SpeciesProfile]:
    """Load and validate exactly one documented profile for every species."""

    try:
        resource = resources.files("fishing_forecast").joinpath(PROFILE_RESOURCE)
        payload: Any = json.loads(resource.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, ModuleNotFoundError) as exc:
        raise RuntimeError("could not load species profiles resource") from exc

    if not isinstance(payload, Mapping):
        raise ValueError("species profile root must be an object")
    if payload.get("version") != PROFILE_VERSION:
        raise ValueError("species profile version is unsupported")
    raw_profiles = payload.get("profiles")
    if not isinstance(raw_profiles, list):
        raise ValueError("species profile data must contain a profiles list")

    profiles: dict[Species, SpeciesProfile] = {}
    for raw_profile in raw_profiles:
        if not isinstance(raw_profile, dict):
            raise ValueError("each species profile must be an object")
        # The application models are intentionally strict. Convert the
        # serialized enum and YAML sequence into their typed counterparts
        # before handing the data to the strict Pydantic model.
        try:
            typed_profile = dict(raw_profile)
            typed_profile["species"] = Species(typed_profile["species"])
            typed_profile["temperature_optimum_c"] = tuple(typed_profile["temperature_optimum_c"])
            typed_profile["temperature_tolerance_c"] = tuple(
                typed_profile["temperature_tolerance_c"]
            )
            profile = SpeciesProfile.model_validate(typed_profile)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("species profile entry failed schema validation") from exc
        if profile.species in profiles:
            raise ValueError(f"duplicate profile for {profile.species.value}")
        profiles[profile.species] = profile

    if set(profiles) != set(Species):
        missing = ", ".join(species.value for species in set(Species) - set(profiles))
        extra = ", ".join(species.value for species in set(profiles) - set(Species))
        detail = f"missing: {missing}" if missing else f"unsupported: {extra}"
        raise ValueError(f"species profiles must cover exactly all species ({detail})")
    return profiles
