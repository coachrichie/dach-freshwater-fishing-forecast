# DACH Freshwater Fishing Forecast

A Python portfolio project that turns hourly Open-Meteo data into an explainable fishing conditions index for Germany, Austria, and Switzerland. It covers nine freshwater fish species and generates interactive HTML plus JSON and CSV for up to seven days.

## Run the offline demo

Install Python 3.12 or later, then run these commands from the repository root:

```sh
python -m pip install -e ".[dev]"
fishing-forecast forecast --location 48.137,11.575 --start-date 2026-03-29 --days 1 --species pike --water-type lake --timezone Europe/Berlin --offline-fixture examples/forecast.fixture.json --output reports/demo.html
python -m pytest -q
```

Open `reports/demo.html` in your browser. The demo uses synthetic weather for a 23-hour daylight-saving transition and works offline after installation. For a live run use a forecast date supported by Open-Meteo and omit `--offline-fixture`.

## How it works

The pipeline validates the forecast window and coordinates, normalizes hourly weather, calculates solar events, and scores the conditions against versioned species profiles. Reports show component weights, contributions, data gaps, and water-temperature provenance. The conditions index is a heuristic on a 0–10 scale. The project has yet to establish real-world catch probabilities.

Live forecasts send the selected coordinates to [Open-Meteo](https://open-meteo.com/). Local reports can contain coordinates, so check them before sharing. Regional boundaries use [Natural Earth](https://www.naturalearthdata.com/) data at 1:10m scale.

## Shared feedback status

The FastAPI ingestion endpoint validates consent, catch outcome, species, and bounded environmental features before saving an event. PostgreSQL enforces nonce uniqueness. Database tests cover Alembic migrations and concurrent duplicate submissions. The global learning loop still needs CLI submission and synchronization, abuse controls, calibration, deployment, and verification of the full workflow.
