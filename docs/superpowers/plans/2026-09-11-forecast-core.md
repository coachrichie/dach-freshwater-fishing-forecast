# DACH Fishing Forecast Core Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement the offline-testable weather, astronomy, biology, scoring, and CLI core for a seven-day DACH freshwater forecast.

**Architecture:** Typed normalized weather records flow through pure astronomy and scoring functions. A provider adapter handles HTTP only; the CLI composes pure functions and report serialization. No core function depends on a live service during tests.

**Tech Stack:** Python 3.12, `httpx`, `pydantic`, `typer`, `pandas`, `plotly`, `pytest`, `responses`, `ruff`, `mypy`

**Spec:** `docs/superpowers/specs/2026-09-11-fishing-forecast-showcase-design.md`

## Global Constraints

- Repository name: `dach-freshwater-fishing-forecast`; English documentation; MIT License.
- Support DACH freshwater species: brown trout, lake trout, pike, zander, perch, carp, tench, eel, and wels catfish.
- Forecast horizon is at most seven days; output is a Fishing Conditions Index, never a catch guarantee.
- No live network calls in CI; all provider responses are schema-validated and units are explicit.

---

### Task 1: Project package and typed models

**Files:** Create `pyproject.toml`, `src/fishing_forecast/{__init__,config,models}.py`, `tests/test_models.py`, `.gitignore`.

**Interfaces:** `SpeciesProfile`, `WeatherRecord`, `ForecastRun`, `Prediction`, and `ForecastSettings` are Pydantic models; `ForecastSettings.validate_dates()` rejects ranges over seven days.

- [ ] **Step 1: Write tests for valid DACH coordinates, seven-day boundary, invalid species, timezone-aware timestamps, null optional weather fields, and unit labels.**
- [ ] **Step 2: Run `pytest tests/test_models.py -q`; expect import/model failures.**
- [ ] **Step 3: Implement typed models, species enum, and strict date/coordinate validation.**
- [ ] **Step 4: Run focused tests; expect all pass.**
- [ ] **Step 5: Commit `feat: add typed forecast models`.**

### Task 2: Weather provider and astronomy

**Files:** Create `src/fishing_forecast/{weather,astronomy}.py`, `tests/{test_weather,test_astronomy}.py`, `tests/fixtures/open_meteo.json`.

**Interfaces:** `OpenMeteoClient.fetch(settings) -> ForecastRun`; `parse_open_meteo(payload) -> list[WeatherRecord]`; `sun_events(date, latitude, longitude, timezone) -> SunEvents`.

- [ ] **Step 1: Write stubbed HTTP tests for valid response, null field, malformed arrays, HTTP 429 retry, timeout, DST boundary, and missing sunrise.**
- [ ] **Step 2: Run focused tests; expect missing adapter/parser errors.**
- [ ] **Step 3: Implement bounded `httpx` timeout/retry, schema validation, km/h-to-m/s conversion, timezone-aware parsing, and astronomy calculations.**
- [ ] **Step 4: Run tests; expect no live network access and all fixtures pass.**
- [ ] **Step 5: Commit `feat: add weather and astronomy adapters`.**

### Task 3: Biology profiles and transparent scoring

**Files:** Create `src/fishing_forecast/{biology,scoring}.py`, `tests/test_scoring.py`, `data/species_profiles.yml`.

**Interfaces:** `load_species_profiles() -> dict[Species, SpeciesProfile]`; `score_prediction(species, record, sun_events, profile, measured_water_temp=None) -> Prediction`.

- [ ] **Step 1: Write tests for all nine species, optimal/tolerance temperature boundaries, day/night/dusk phases, precipitation, pressure trend, measured-temperature override, missing-data confidence, and score clamp 0–10.**
- [ ] **Step 2: Run focused tests; expect missing profile/scoring functions.**
- [ ] **Step 3: Implement versioned profiles, documented weights, component scores, explanations, and confidence degradation.**
- [ ] **Step 4: Run tests and assert every profile has source note, confidence, and valid ranges.**
- [ ] **Step 5: Commit `feat: add explainable species scoring`.**

### Task 4: CLI and HTML/JSON/CSV reporting

**Files:** Create `src/fishing_forecast/{cli,reporting}.py`, `tests/{test_cli,test_reporting}.py`, `examples/forecast.fixture.json`.

**Interfaces:** Typer commands `forecast` and `feedback` stubs; `render_html(predictions, metadata) -> str`; `write_outputs(..., output_dir) -> OutputManifest`.

- [ ] **Step 1: Write CLI tests for valid forecast invocation, invalid coordinates, seven-day rejection, offline fixture mode, escaped provider strings, and deterministic JSON/CSV output.**
- [ ] **Step 2: Run focused tests; expect command/report failures.**
- [ ] **Step 3: Implement CLI composition, HTML escaping, Plotly charts, attribution, warnings, and stable exit codes `0/2/3/4`.**
- [ ] **Step 4: Run full core tests, Ruff, and mypy; expect clean output.**
- [ ] **Step 5: Commit `feat: add forecast CLI and HTML report`.**

