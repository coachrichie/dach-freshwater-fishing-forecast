# Second final fix wave — DACH freshwater forecast core

Status: DONE_WITH_CONCERNS

## Red evidence and residual mapping

The required regression file was written before production changes and run with:

`.venv\\Scripts\\python.exe -m pytest tests/test_second_final_fix.py -q`

The red run produced 12 failures / 9 passes. Failures covered Linz and Salzburg rejection, Enschede and Bolzano acceptance, URL/coordinate leakage from chained HTTPX exceptions, provider `OverflowError`, missing hourly coverage, the absent coverage API, absent prediction audit fields, and absent report audit markup.

Residual mapping:

1. DACH boundaries: replaced hand-drawn polygons with an offline Natural Earth 5.1.2 Admin 0 Countries 1:10m extract containing unmodified DEU/AUT/CHE feature geometry. The exact source URL, dataset version, public-domain license, extraction rule, and runtime/offline statement are in `data/dach-boundaries.metadata.json`; `scripts/derive_dach_boundaries.py` reproduces `data/dach-boundaries.geojson`. The package copy is included in the wheel. Boundary precision is regional 1:10m input gating, not cadastral or border-dispute precision.
2. Provider exception-chain privacy: `OpenMeteoClient.fetch` now raises the same public `TimeoutError("weather provider timed out")` and `RuntimeError("weather provider request failed")` with `from None` for terminal timeout and HTTP/transport failures. Retry loops and CLI exit 3 handling remain unchanged.
3. Provider validation: numeric conversion is centralized through controlled finite-number validation that converts overflow/type/nonfinite input to `ValueError`; requested coverage now compares every expected local hourly instant by UTC epoch, naturally requiring 23-hour spring-forward and 25-hour fall-back days. The fixture was expanded to a complete spring DST day.
4. Auditable report arithmetic: scoring now stores normalized `effective_weights` and score-fraction `contributions` per prediction; report JSON/CSV expose both and HTML renders a per-prediction audit table. Contributions sum to `prediction.score / 10` and retain species/hour-level facts; overview tables are summaries only.

## Security source-to-sink and invariant

The source is the HTTPX request/transport exception or `HTTPStatusError`, whose message/request can contain the full provider URL and exact latitude/longitude. The enforcement boundary is the `OpenMeteoClient.fetch` exception handler, immediately before the public exception is returned to direct callers or mapped by the CLI. Terminal timeout and generic HTTP-error paths suppress exception chaining, so `traceback.format_exception` cannot traverse the request exception. Focused regressions cover `HTTPStatusError` (terminal 503), `ConnectError`, and terminal `ReadTimeout`; each asserts the full URL, latitude, longitude, and `https://` are absent from the formatted traceback while public type/message behavior is retained.

## Changed files

`data/dach-boundaries.geojson`; `data/dach-boundaries.metadata.json`; `scripts/derive_dach_boundaries.py`; `pyproject.toml`; `src/fishing_forecast/data/dach-boundaries.geojson`; `src/fishing_forecast/{cli,geography,models,reporting,scoring,weather}.py`; `tests/fixtures/open_meteo.json`; `tests/test_weather.py`; `tests/test_second_final_fix.py`.

## Verification

- `.venv\\Scripts\\python.exe -m pytest tests/test_second_final_fix.py -q` — 21 passed.
- `.venv\\Scripts\\python.exe -m pytest -q` — 103 passed.
- `.venv\\Scripts\\python.exe -m ruff check src tests` — all checks passed.
- `.venv\\Scripts\\python.exe -m mypy src` — success, no issues in 11 source files.
- `.venv\\Scripts\\python.exe -m build --wheel --outdir dist` — built `dach_freshwater_fishing_forecast-0.1.0-py3-none-any.whl`.
- Wheel installed with `pip --target` outside the checkout; from that isolated target, all 9 profiles and the Linz boundary loaded successfully.
- `git diff --check` — clean.

## Commits

`4228492 fix: close forecast core residual findings`

## Concerns

- Natural Earth 1:10m is intentionally not cadastral precision; the report and metadata state this limitation.
- `dist/` and runtime caches are ignored and were not committed. No live provider network call or secret was used.
