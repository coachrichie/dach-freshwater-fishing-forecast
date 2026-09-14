# Final review fix wave — DACH freshwater forecast core

Status: DONE_WITH_CONCERNS

## Findings mapped to changes and tests

1. **Packaged profile resource.** Profiles are bundled at `fishing_forecast/data/species_profiles.yml`, included by Hatch wheel `force-include`, and loaded through `importlib.resources`. Tests cover a changed working directory and an installed wheel in a temporary target (`tests/test_final_review.py`). Malformed roots and entries now produce controlled schema errors.
2. **DACH boundaries.** `geography.py` now carries versioned Natural Earth-derived offline country outlines and source/license metadata; `data/dach-boundaries.metadata.json` records dataset provenance. Regression tests reject Prague, Groningen, Strasbourg, and Milan while accepting Berlin, Vienna, Zurich and border-near Basel/Konstanz behavior.
3. **Provider privacy.** HTTPX failures map to safe category-only errors; CLI provider/scoring/report-write failures no longer interpolate exception text. A mocked URL containing exact coordinates is asserted absent from the provider exception.
4. **Provider schema validation.** Empty arrays, nonnumeric/boolean values, non-finite values, duplicate/reversed UTC instants, mismatched arrays, invalid ranges, timezone mismatch, and missing requested date coverage are controlled `ValueError` cases. DST-fold ordering remains UTC-based and covered by the existing weather tests.
5. **Water type.** `score_prediction` accepts validated `water_type`, chooses the matching profile habitat modifier with an explicit `default fallback`, stores it on `Prediction`, and explains the choice. CLI passes the selected water type; lake/river regressions verify different habitat contributions.
6. **Species traces.** Reports group predictions into deterministically ordered Plotly traces named by species. Multi-species report regression verifies separate pike and carp traces.
7. **Report context.** CLI/report metadata now carries normalized weather, solar events, daily aggregates, component weights, baseline version, and combined effective scoring/profile version. Reports include weather, daily overview, sunrise/sunset/civil twilight, component contribution tables, separate species charts, warnings, and concise CLI summary. JSON/CSV remain stable and HTML values are escaped/sanitized.
8. **Water temperature.** The estimator now uses prior hourly air history plus a day-of-year seasonal baseline when history exists. Public single-record calls have a deterministic seasonal fallback and explicit method/confidence metadata; measured values retain authoritative provenance. Tests prove history affects the estimate and explanations no longer claim unsupported lagged behavior.

## TDD evidence

- RED: `.venv\\Scripts\\python.exe -m pytest tests/test_final_review.py -q` — 9 failures, including Prague/Groningen acceptance, URL leakage, empty/boolean acceptance, missing coverage, absent water type/history API, and flattened report behavior.
- GREEN: `.venv\\Scripts\\python.exe -m pytest -q` — 81 passed.
- Focused final review: `.venv\\Scripts\\python.exe -m pytest tests/test_final_review.py -q` — 16 passed (wheel test included when `dist/` exists).

## Verification

- Ruff: `.venv\\Scripts\\python.exe -m ruff check src tests` — all checks passed.
- Mypy: `.venv\\Scripts\\python.exe -m mypy src` — success, no issues in 11 source files.
- Wheel: `.venv\\Scripts\\python.exe -m build --wheel --outdir dist` — successfully built `dach_freshwater_fishing_forecast-0.1.0-py3-none-any.whl`.
- Installed-wheel proof: wheel installed with `pip --target` into a temporary directory; from a temporary working directory, `load_species_profiles()` loaded all 9 profiles successfully.
- `git diff --check` — no whitespace errors.
- No live network was used by tests; the only provider tests use local `httpx.MockTransport`.

## Changed files

`pyproject.toml`; `data/dach-boundaries.metadata.json`; `src/fishing_forecast/{biology,cli,geography,models,reporting,scoring,weather}.py`; `src/fishing_forecast/data/{__init__.py,species_profiles.yml}`; `tests/test_final_review.py`.

## Self-review and concerns

- Boundary geometry is a deliberately reviewable simplification of Natural Earth 1:10m outlines, suitable for DACH input gating but not cadastral precision. The metadata makes the source/version and public-domain licensing explicit for a future exact-boundary refresh.
- The generated `dist/` wheel is ignored and is not committed; no report/cache/build artifact or sensitive coordinate data was added.
- Backend feedback implementation remains out of scope.

## Commits

`98de382 fix: close forecast core final review findings`
