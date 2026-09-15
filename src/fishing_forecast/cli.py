"""Typer command-line interface for offline-friendly DACH forecasts."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Annotated, Any, NoReturn
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import typer
from pydantic import ValidationError

from .astronomy import sun_events
from .biology import load_species_profiles
from .config import MODEL_VERSION, PROVIDER_URL
from .models import ForecastRun, ForecastSettings, Prediction, Species
from .reporting import write_outputs
from .scoring import COMPONENT_WEIGHTS, SCORING_MODEL_VERSION, score_prediction
from .weather import OpenMeteoClient, ensure_requested_coverage, parse_open_meteo

app = typer.Typer(
    help="Explainable DACH freshwater fishing conditions forecasts.", no_args_is_help=True
)
feedback_app = typer.Typer(help="Privacy-safe feedback workflow stubs.", no_args_is_help=True)
app.add_typer(feedback_app, name="feedback")


def _fail(message: str, code: int) -> NoReturn:
    typer.echo(message)
    raise typer.Exit(code)


def _parse_location(
    location: str | None, latitude: float | None, longitude: float | None
) -> tuple[float, float]:
    if location is not None:
        if latitude is not None or longitude is not None:
            _fail("do not combine --location with explicit --latitude/--longitude", 2)
        parts = location.replace(";", ",").split(",")
        if len(parts) != 2:
            _fail("location must be provided as latitude,longitude", 2)
        try:
            latitude, longitude = float(parts[0].strip()), float(parts[1].strip())
        except ValueError:
            _fail("location must contain numeric latitude and longitude", 2)
    if latitude is None or longitude is None:
        _fail("provide --location latitude,longitude or both --latitude and --longitude", 2)
    return latitude, longitude


def _validate_timezone(timezone: str) -> None:
    try:
        ZoneInfo(timezone)
    except ZoneInfoNotFoundError:
        _fail(f"invalid IANA timezone: {timezone}", 2)


def _parse_species(values: list[str]) -> list[Species]:
    names = [part.strip().lower() for value in values for part in value.split(",") if part.strip()]
    try:
        return [Species(name) for name in names]
    except ValueError as exc:
        _fail(f"unsupported species: {exc}", 2)
    raise AssertionError("unreachable")


def _load_fixture(path: Path, settings: ForecastSettings) -> ForecastRun:
    try:
        payload: Any = json.loads(path.read_text(encoding="utf-8"))
        records = parse_open_meteo(payload)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise RuntimeError("offline fixture weather schema error") from exc
    fixture_timezone = str(payload["timezone"])
    if fixture_timezone != settings.timezone:
        raise ValueError(
            f"fixture timezone {fixture_timezone} does not match requested timezone "
            f"{settings.timezone}"
        )
    # Fixture retrieval time is tied to the requested start date so repeated
    # runs are byte-for-byte stable while still looking like run metadata.
    retrieved_at = datetime.combine(settings.start_date, time.min, tzinfo=UTC)
    return ForecastRun(
        records=records,
        provider_url=PROVIDER_URL,
        retrieved_at=retrieved_at,
        timezone=str(payload["timezone"]),
        model_version=MODEL_VERSION,
    )


def _forecast_command(
    location: str | None,
    latitude: float | None,
    longitude: float | None,
    start_date: str,
    days: int,
    species: list[str],
    water_type: str,
    timezone: str,
    measured_water_temp: float | None,
    offline_fixture: Path | None,
    output: Path,
) -> None:
    if days < 1 or days > 7:
        _fail("forecast range must be between one and seven days", 2)
    try:
        parsed_start = date.fromisoformat(start_date)
    except ValueError:
        _fail("start-date must use YYYY-MM-DD", 2)
    lat, lon = _parse_location(location, latitude, longitude)
    _validate_timezone(timezone)
    selected_species = _parse_species(species)
    if output.suffix.lower() != ".html":
        _fail("output filename must end in .html so JSON and CSV siblings remain distinct", 2)
    output_paths = (output, output.with_suffix(".json"), output.with_suffix(".csv"))
    if len({str(path).casefold() for path in output_paths}) != 3:
        _fail("HTML, JSON, and CSV output paths must be distinct", 2)
    try:
        settings = ForecastSettings(
            latitude=lat,
            longitude=lon,
            start_date=parsed_start,
            end_date=parsed_start + timedelta(days=days - 1),
            species=selected_species,
            water_type=water_type,
            timezone=timezone,
        )
    except (ValidationError, ValueError) as exc:
        _fail(f"invalid forecast input: {exc}", 2)
    if offline_fixture is not None:
        try:
            run = _load_fixture(offline_fixture, settings)
        except ValueError as exc:
            _fail(f"invalid offline fixture input: {exc}", 2)
        except (OSError, RuntimeError, TimeoutError):
            _fail("provider error: invalid weather response", 3)
    else:
        try:
            run = OpenMeteoClient().fetch(settings)
        except (OSError, RuntimeError, TimeoutError, ValueError):
            _fail("provider error: weather service unavailable or response invalid", 3)
    try:
        profiles = load_species_profiles()
        records = [
            record
            for record in run.records
            if settings.start_date <= record.timestamp.date() <= settings.end_date
        ]
        ensure_requested_coverage(
            records, settings.start_date, settings.end_date, settings.timezone
        )
        predictions: list[Prediction] = []
        for record in records:
            events = sun_events(record.timestamp.date(), lat, lon, run.timezone)
            for selected in selected_species:
                predictions.append(
                    score_prediction(
                        selected,
                        record,
                        events,
                        profiles[selected],
                        measured_water_temp=measured_water_temp,
                        water_type=water_type,
                        weather_history=run.records,
                    )
                )
    except (OSError, RuntimeError, ValueError):
        _fail("forecast scoring error: normalized forecast could not be scored", 3)
    warnings = [
        "Water temperature is estimated unless a measured override is supplied.",
        "FCI conditions index, not a catch guarantee.",
    ]
    if any(prediction.missing_inputs for prediction in predictions):
        warnings.append("Some optional weather or astronomy inputs are missing.")
    metadata = {
        "location": f"{settings.latitude:.6f},{settings.longitude:.6f}",
        "timezone": run.timezone,
        "provider": "Open-Meteo",
        "provider_url": run.provider_url,
        "retrieved_at": run.retrieved_at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        "model_version": run.model_version,
        "effective_model_version": SCORING_MODEL_VERSION,
        "species": [item.value for item in selected_species],
        "water_type": water_type,
        "weather_records": [record.model_dump(mode="json") for record in records],
        "solar_events": {
            day.isoformat(): sun_events(day, lat, lon, run.timezone).model_dump(mode="json")
            for day in sorted({record.timestamp.date() for record in records})
        },
        "component_weights": COMPONENT_WEIGHTS,
        "daily_aggregates": {
            day.isoformat(): {
                "mean_fci": round(
                    sum(item.score for item in predictions if item.timestamp.date() == day)
                    / max(1, sum(item.timestamp.date() == day for item in predictions)),
                6
                ),
                "prediction_count": sum(item.timestamp.date() == day for item in predictions),
            }
            for day in sorted({item.timestamp.date() for item in predictions})
        },
        "warnings": warnings,
    }
    try:
        manifest = write_outputs(predictions, metadata, output.parent, html_filename=output.name)
    except OSError:
        _fail("could not write report outputs", 3)
    mean_score = sum(item.score for item in predictions) / len(predictions) if predictions else 0.0
    typer.echo(f"Forecast summary: {len(predictions)} predictions, mean FCI {mean_score:.2f}/10")
    typer.echo(f"Wrote {manifest.html_path}, {manifest.json_path}, and {manifest.csv_path}")


@app.command("forecast")
def forecast(
    location: Annotated[
        str | None,
        typer.Option(
            help="Latitude,longitude (inside Germany, Austria, or Switzerland).", show_default=False
        ),
    ] = None,
    latitude: Annotated[
        float | None, typer.Option(help="Latitude when --location is not used.", show_default=False)
    ] = None,
    longitude: Annotated[
        float | None,
        typer.Option(help="Longitude when --location is not used.", show_default=False),
    ] = None,
    start_date: Annotated[
        str, typer.Option("--start-date", help="First forecast date (YYYY-MM-DD).")
    ] = date.today().isoformat(),
    days: Annotated[int, typer.Option(help="Number of calendar days (maximum seven). ")] = 7,
    species: Annotated[
        list[str] | None,
        typer.Option("--species", help="Species name; repeat for multiple species."),
    ] = None,
    water_type: Annotated[
        str, typer.Option("--water-type", help="Water context, such as lake or river.")
    ] = "lake",
    timezone: Annotated[
        str, typer.Option(help="IANA timezone for the forecast.")
    ] = "Europe/Berlin",
    measured_water_temp: Annotated[
        float | None,
        typer.Option(
            "--measured-water-temp",
            help="Optional measured water temperature in °C.",
            show_default=False,
        ),
    ] = None,
    offline_fixture: Annotated[
        Path | None,
        typer.Option(
            "--offline-fixture",
            "--fixture",
            help="Read an Open-Meteo JSON fixture without network access.",
            show_default=False,
        ),
    ] = None,
    output: Annotated[
        Path, typer.Option("--output", help="HTML output path; JSON and CSV are written beside it.")
    ] = Path("forecast.html"),
) -> None:
    _forecast_command(
        location,
        latitude,
        longitude,
        start_date,
        days,
        species or ["pike"],
        water_type,
        timezone,
        measured_water_temp,
        offline_fixture,
        output,
    )


@feedback_app.command("add")
def feedback_add(
    species: Annotated[str, typer.Option(help="Target species.")],
    water_type: Annotated[str, typer.Option("--water-type")],
    caught: Annotated[bool, typer.Option("--caught/--no-caught")],
    consent: Annotated[
        bool, typer.Option("--consent", help="Explicitly consent to anonymous feedback storage.")
    ] = False,
) -> None:
    if not consent:
        _fail("explicit --consent is required; no feedback was stored", 2)
    typer.echo(
        f"Feedback stub accepted for {species} ({water_type}, caught={caught}); "
        "sync is not enabled yet."
    )


@feedback_app.command("sync")
def feedback_sync() -> None:
    typer.echo("Feedback sync stub: no events were submitted.")


@feedback_app.command("evaluate")
def feedback_evaluate(species: Annotated[str, typer.Option(help="Species to evaluate.")]) -> None:
    typer.echo(
        f"Insufficient feedback data to evaluate {species}; at least 30 valid records are required."
    )
    raise typer.Exit(4)


@feedback_app.command("privacy-status")
def feedback_privacy_status() -> None:
    typer.echo("No local feedback queue is active; no exact location or identity is stored.")


@feedback_app.command("delete-queue")
def feedback_delete_queue(
    confirm: Annotated[
        bool, typer.Option("--confirm", help="Confirm deletion of the local feedback queue.")
    ] = False,
) -> None:
    if not confirm:
        _fail("deleting the feedback queue requires explicit --confirm", 2)
    typer.echo("Feedback queue deletion stub: no queued events were present.")
