# DACH Freshwater Fishing Forecast Showcase

## Goal

Create a Python command-line application that combines seven-day hourly weather forecasts with transparent DACH freshwater-fish activity profiles, generates interactive HTML reports, and optionally calibrates its index from privacy-preserving user catch feedback.

## Scope

The first release covers freshwater fishing conditions in Germany, Austria, and Switzerland for brown trout, lake trout, pike, zander, perch, carp, tench, eel, and wels catfish. It produces an explainable Fishing Conditions Index from 0 to 10; it does not claim catch probability, stock abundance, legal permission, or a guaranteed catch.

## User Experience

The CLI accepts a place or latitude/longitude, date range up to seven days, target species, water type, and an optional measured water temperature. It fetches forecast data, prints a concise hourly/daily summary, and writes a self-contained HTML report plus machine-readable JSON/CSV outputs. A second CLI workflow records, lists, evaluates, exports, and deletes local catch feedback.

## Architecture

```text
CLI -> location/time validation -> weather provider -> normalized weather records
                                      |                         |
                                      v                         v
                              astronomy features        species profiles
                                      \                         /
                                       -> transparent baseline score
                                                       |
                                                       v
                                         optional feedback calibration
                                                       |
                                                       v
                                  explainable report + local feedback store
```

Modules:

- `src/fishing_forecast/config.py`: typed settings, supported species, provider defaults, and model version.
- `src/fishing_forecast/weather.py`: Open-Meteo HTTP adapter, response validation, retry/timeout behavior, and normalized records.
- `src/fishing_forecast/astronomy.py`: timezone-aware sunrise, sunset, civil dawn, and civil dusk.
- `src/fishing_forecast/biology.py`: versioned species profiles, habitat/water-type modifiers, and biological notes.
- `src/fishing_forecast/scoring.py`: pure baseline component scores and weighted index.
- `src/fishing_forecast/feedback.py`: consent-safe event validation, local offline queue, redaction, and API client.
- `src/fishing_forecast/calibration.py`: optional per-species calibration with minimum-data and time-split validation gates.
- `src/fishing_forecast/reporting.py`: JSON/CSV serialization and self-contained HTML charts/tables.
- `src/fishing_forecast/cli.py`: user-facing commands and exit codes.
- `server/app/`: FastAPI ingestion and administration API.
- `server/migrations/`: PostgreSQL schema migrations.
- `server/jobs/`: aggregation, quality checks, and model-training jobs.
- `docker-compose.yml`: local API, PostgreSQL, and worker development stack.

## Weather and Astronomy Data

Use Open-Meteo forecast data with automatic timezone handling. Request hourly temperature, apparent temperature, precipitation probability and amount, cloud cover, wind speed/direction, surface pressure, and a suitable weather-code field. Request daily sunrise, sunset, and daylight metadata for the selected location. Store the provider URL, retrieval timestamp, timezone, and model version in every forecast run so reports are reproducible.

All external responses are treated as untrusted: validate schema, lengths, units, timestamps, nulls, and monotonic ordering before scoring. Use bounded timeouts and retries with exponential backoff. Never log full URLs containing user-entered data or raw provider payloads.

## Baseline Biology Model

Each species profile contains:

- water-temperature optimum and tolerance in Celsius;
- preferred light phase;
- wind and cloud sensitivity;
- precipitation preference/penalty;
- pressure-trend sensitivity;
- habitat/water-type modifiers;
- source note and confidence label.

Water temperature is estimated only when no measurement is provided. The estimator uses a documented lagged air-temperature baseline with seasonal damping; it exposes `estimated` versus `measured` provenance and lowers confidence for estimated values. It must never imply that air temperature equals water temperature.

The baseline score is a weighted, normalized combination of temperature, light phase, wind, cloud, precipitation, pressure trend, weather-change penalty, and water-type modifier. Each component returns both a score and an explanation. Missing optional variables reduce confidence and renormalize only documented weights; they do not silently become zero.

## Global Feedback and Machine Learning Calibration

Feedback is opt-in and submitted to the project API as an anonymous event. The CLI keeps a local encrypted-at-rest queue only until the event is accepted or the user deletes it. A feedback event stores the original prediction and model version, target species, caught/no-catch outcome, a coarse time bucket, water type, optional coarse region, optional effort bucket, and the environmental feature vector used by the forecast. The event never stores a name, email address, account identifier, exact coordinates, free text, photo, or raw provider payload.

The FastAPI service validates the schema, rejects unknown species and impossible values, applies a per-client rate limit without requiring an identity account, assigns a random event ID, and stores only the minimum required fields in PostgreSQL. IP addresses are not persisted; transient infrastructure logs follow a documented short retention period. Duplicate submissions use a client-generated one-time event nonce and are rejected after acceptance. CORS, request-size limits, HTTPS deployment, database least privilege, and secret management are documented.

The API exposes:

- `POST /v1/feedback` for one validated anonymous event;
- `GET /v1/health` with no user data;
- an administrator-only aggregation endpoint protected outside the public client path;
- no public endpoint for raw feedback, individual events, or exact locations.

The repository includes a Docker Compose development stack with FastAPI, PostgreSQL, and a worker. Production deployment is provider-neutral and documents reverse proxy TLS, database backups, migrations, rate limiting, monitoring, and data-retention controls. The public GitHub repository never contains production credentials, database dumps, user feedback, or deployed hostnames.

Calibration rules:

1. The baseline always produces a score, even when the API is unavailable.
2. A species calibration is eligible only after at least 30 valid global feedback records and at least two outcome classes.
3. Training uses chronological train/validation splits; future observations never influence earlier predictions.
4. Use a documented, deterministic calibrator such as isotonic regression or logistic regression with fixed random state where applicable.
5. Activate calibration only if validation Brier score is lower than the baseline and the sample-size, quality, and drift guards pass.
6. Store aggregate metrics, training range, data count, feature schema, source-data fingerprint, and model version; never publish raw events.
7. Roll back automatically to the last stable calibration or baseline when validation degrades, schema changes, or the data-quality job flags abuse.

The report calls this a feedback calibration, not an autonomous biological model. It displays sample size, validation metrics, calibration status, and limitations.

## Reports

The HTML report contains:

- location, timezone, forecast retrieval time, provider attribution, and model versions;
- daily overview and hourly species cards;
- score decomposition and natural-language explanation;
- sunrise/sunset and civil twilight;
- precipitation, wind, pressure, and temperature charts;
- confidence and missing-data warnings;
- feedback calibration status and metrics, if available;
- legal/safety reminder that local regulations, closed seasons, minimum sizes, weather warnings, and water access rules must be checked separately.

HTML must escape all user/provider strings and avoid inline script injection. Generated reports, databases, logs, and exports are ignored and never committed.

## CLI Contract

- `fishing-forecast forecast --location "..." --days 7 --species pike --water-type lake --output report.html`
- `fishing-forecast feedback add --species pike --caught --water-type lake`
- `fishing-forecast feedback sync`
- `fishing-forecast feedback evaluate --species pike`
- `fishing-forecast feedback privacy-status`
- `fishing-forecast feedback delete-queue` (requires explicit confirmation)

Commands return `0` for a successful result, `2` for validation/input errors, `3` for provider/schema/API errors, and `4` for insufficient feedback data. Submission requires explicit consent and a visible privacy notice. Offline events remain queued only until the user syncs or deletes them. No command submits feedback silently.

## Testing and Quality

- Use pytest with test-first cycles for pure scoring, astronomy, validation, storage, calibration, and rendering.
- Use `responses` or an equivalent local HTTP stub for provider tests; CI never calls live weather services.
- Test timezone boundaries, DST changes, leap days, seven-day maximum, missing/null fields, unit conversion, malformed provider data, and retry exhaustion.
- Test all species profiles, temperature boundaries, light phases, weather-change penalties, measured-temperature override, and confidence degradation.
- Test feedback schema validation, consent-safe defaults, offline queue retry/delete, API rate-limit responses, duplicate nonces, minimum-data gating, chronological splits, calibration rollback, and reproducible model metadata.
- Test the FastAPI service with a disposable PostgreSQL container, including malformed payloads, unknown species, oversized requests, duplicate events, rate limits, and administrator-only aggregation access.
- Run Ruff, mypy (where practical), pytest with coverage, and a secret/privacy scan.

## Public GitHub Release Gate

- Repository name: `dach-freshwater-fishing-forecast`.
- Include the FastAPI/PostgreSQL/Docker backend in the same repository with a clear separation between public client code and administrator-only jobs.
- Public English README, MIT License, SECURITY.md, CONTRIBUTING.md, CHANGELOG.md, and a clear provider attribution.
- No real coordinates, names, personal logs, feedback events, databases, database dumps, API keys, tokens, screenshots, generated reports, deployed hostnames, or forecast exports.
- Synthetic examples use neutral locations and do not imply private fishing spots.
- Include a small deterministic fixture dataset, not live captures or personal feedback.
- CI must run without secrets and without outbound network access.
- Verify every reachable branch and tag for forbidden artifacts before creating the public repository.
- Re-clone the published repository and verify README, license, tests, package metadata, and absence of sensitive data.

## Success Criteria

The repository is ready when a new user can install it, run a seven-day DACH freshwater forecast, inspect why every score was produced, provide explicit anonymous catch/no-catch feedback, queue it offline, sync it to a locally deployed FastAPI/PostgreSQL stack, evaluate global calibration only when eligible, delete queued local data, run the full test suite with disposable services, and understand the scientific, privacy, and legal limits of the result.
