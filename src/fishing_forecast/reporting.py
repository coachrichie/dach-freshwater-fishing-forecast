"""Deterministic machine-readable and interactive forecast reports."""

from __future__ import annotations

import csv
import html
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from math import isfinite
from pathlib import Path
from typing import Any

import plotly.graph_objects as go  # type: ignore[import-untyped]

from .models import Prediction


@dataclass(frozen=True)
class OutputManifest:
    """Paths generated for one forecast report."""

    html_path: Path
    json_path: Path
    csv_path: Path

    @property
    def html(self) -> Path:
        return self.html_path

    @property
    def json(self) -> Path:
        return self.json_path

    @property
    def csv(self) -> Path:
        return self.csv_path


def _json_ready(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, Mapping):
        return {str(key): _json_ready(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_ready(item) for item in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def _escaped(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _safe_url(value: Any) -> str:
    candidate = str(value)
    if candidate.startswith(("https://", "http://")):
        return _escaped(candidate)
    return "#"


def _audit_values(
    prediction: Prediction, component_weights: Mapping[str, Any]
) -> tuple[dict[str, float], dict[str, float]]:
    """Return normalized effective weights and score-fraction contributions."""

    if prediction.effective_weights and prediction.contributions:
        return prediction.effective_weights, prediction.contributions
    available = {
        name: value
        for name, value in prediction.components.items()
        if (
            name in component_weights
            and isinstance(value, (int, float))
            and not isinstance(value, bool)
        )
    }
    total = sum(float(component_weights[name]) for name in available)
    if not total:
        return {}, {}
    effective = {name: float(component_weights[name]) / total for name in available}
    return effective, {name: effective[name] * float(available[name]) for name in available}


def render_html(predictions: Sequence[Prediction], metadata: Mapping[str, Any]) -> str:
    """Render a self-contained HTML report from trusted typed predictions.

    Provider and user-controlled metadata is escaped before it enters HTML. The
    Plotly payload contains only numeric scores and ISO timestamps from the
    typed predictions, so untrusted strings are never interpolated into script.
    """

    rows: list[str] = []
    missing: set[str] = set()
    for prediction in predictions:
        missing.update(prediction.missing_inputs)
        rows.append(
            "<tr>"
            f"<td>{_escaped(prediction.timestamp.isoformat())}</td>"
            f"<td>{_escaped(prediction.species.value)}</td>"
            f"<td>{prediction.score:.2f}</td>"
            f"<td>{prediction.confidence:.0%}</td>"
            f"<td>{_escaped(prediction.explanation)}</td>"
            "</tr>"
        )
    warning_values = metadata.get("warnings", [])
    warnings = (
        list(warning_values) if isinstance(warning_values, (list, tuple)) else [warning_values]
    )
    if missing:
        warnings.append("Missing data: " + ", ".join(sorted(missing)))
    if not warnings:
        warnings.append("No missing-data warnings for this run.")
    warning_html = "".join(f"<li>{_escaped(item)}</li>" for item in warnings)

    grouped: dict[str, list[Prediction]] = {}
    for prediction in predictions:
        grouped.setdefault(prediction.species.value, []).append(prediction)
    traces = [
        go.Scatter(
            x=[
                item.timestamp.isoformat()
                for item in sorted(grouped[name], key=lambda p: p.timestamp)
            ],
            y=[item.score for item in sorted(grouped[name], key=lambda p: p.timestamp)],
            mode="lines+markers",
            name=name,
            hovertemplate=f"%{{x}}<br>{name} FCI %{{y:.2f}}<extra></extra>",
        )
        for name in sorted(grouped)
    ]
    chart = go.Figure(data=traces)
    chart.update_layout(
        title="Fishing Conditions Index",
        yaxis={"range": [0, 10], "title": "FCI (0–10)"},
        xaxis_title="Forecast time",
        template="plotly_white",
    )
    chart_html = chart.to_html(
        full_html=False,
        include_plotlyjs=True,
        config={"displaylogo": False},
        div_id="forecast-chart",
    )

    weather_values = metadata.get("weather_records", [])
    weather_records: list[Mapping[str, Any]] = []
    if isinstance(weather_values, Sequence) and not isinstance(weather_values, (str, bytes)):
        for item in weather_values:
            if not isinstance(item, Mapping):
                continue
            try:
                timestamp = datetime.fromisoformat(str(item.get("timestamp", ""))).isoformat()
            except ValueError:
                continue
            clean: dict[str, Any] = {"timestamp": timestamp}
            for key in (
                "temperature_c",
                "precipitation_mm",
                "wind_speed_mps",
                "surface_pressure_hpa",
            ):
                value = item.get(key)
                if value is None or (
                    isinstance(value, bool) or not isinstance(value, (int, float))
                ):
                    clean[key] = None
                elif isfinite(float(value)):
                    clean[key] = float(value)
                else:
                    clean[key] = None
            weather_records.append(clean)
    weather_chart = ""
    if weather_records:
        weather_figure = go.Figure(
            data=[
                go.Scatter(
                    x=[str(item.get("timestamp", "")) for item in weather_records],
                    y=[item.get("temperature_c") for item in weather_records],
                    mode="lines+markers",
                    name="air temperature (°C)",
                ),
                go.Bar(
                    x=[str(item.get("timestamp", "")) for item in weather_records],
                    y=[item.get("precipitation_mm") for item in weather_records],
                    name="precipitation (mm)",
                    opacity=0.35,
                ),
                go.Scatter(
                    x=[str(item["timestamp"]) for item in weather_records],
                    y=[item.get("wind_speed_mps") for item in weather_records],
                    mode="lines",
                    name="wind speed (m/s)",
                    yaxis="y2",
                ),
                go.Scatter(
                    x=[str(item["timestamp"]) for item in weather_records],
                    y=[item.get("surface_pressure_hpa") for item in weather_records],
                    mode="lines",
                    name="surface pressure (hPa)",
                    yaxis="y3",
                ),
            ]
        )
        weather_figure.update_layout(
            title="Weather overview",
            template="plotly_white",
            yaxis2={"overlaying": "y", "side": "right", "title": "Wind (m/s)"},
            yaxis3={
                "overlaying": "y",
                "side": "right",
                "position": 0.95,
                "title": "Pressure (hPa)",
            },
        )
        weather_chart = weather_figure.to_html(
            full_html=False,
            include_plotlyjs=False,
            config={"displaylogo": False},
            div_id="weather-chart",
        )

    solar_values = metadata.get("solar_events", {})
    solar_rows: list[str] = []
    if isinstance(solar_values, Mapping):
        for day in sorted(solar_values):
            events = solar_values[day]
            if isinstance(events, Mapping):
                solar_rows.append(
                    f"<tr><td>{_escaped(day)}</td>"
                    f"<td>{_escaped(events.get('sunrise', 'unavailable'))}</td>"
                    f"<td>{_escaped(events.get('sunset', 'unavailable'))}</td>"
                    f"<td>{_escaped(events.get('civil_dawn', 'unavailable'))}</td>"
                    f"<td>{_escaped(events.get('civil_dusk', 'unavailable'))}</td></tr>"
                )
    solar_html = (
        "<table><thead><tr><th>Date</th><th>Sunrise</th><th>Sunset</th>"
        "<th>Civil dawn</th><th>Civil dusk</th></tr></thead><tbody>"
        + "".join(solar_rows)
        + "</tbody></table>"
        if solar_rows
        else "<p>No solar events supplied.</p>"
    )

    weights = metadata.get("component_weights", {})
    audit_weights: Mapping[str, Any] = weights if isinstance(weights, Mapping) else {}
    contribution_rows: list[str] = []
    audit_data = [_audit_values(prediction, audit_weights) for prediction in predictions]
    if audit_weights:
        names = sorted({name for effective, _ in audit_data for name in effective})
        for name in names:
            effective_values = [
                effective[name] for effective, _ in audit_data if name in effective
            ]
            contribution_values = [
                contributions[name]
                for _, contributions in audit_data
                if name in contributions
            ]
            contribution_rows.append(
                f"<tr><td>{_escaped(name)}</td>"
                f"<td>{sum(effective_values) / len(effective_values):.3f}</td>"
                f"<td>{sum(contribution_values) / len(contribution_values):.3f}</td>"
                f"<td>{sum(contribution_values) / len(contribution_values) * 10:.2f}</td></tr>"
            )
    contributions_html = (
        "<table><thead><tr><th>Component</th><th>Mean effective weight</th>"
        "<th>Mean score fraction</th><th>Mean FCI contribution</th></tr></thead><tbody>"
        + "".join(contribution_rows)
        + "</tbody></table>"
        if contribution_rows
        else "<p>No component weights supplied.</p>"
    )

    audit_rows: list[str] = []
    for prediction, (effective, contributions) in zip(predictions, audit_data, strict=True):
        for name in sorted(effective):
            audit_rows.append(
                "<tr>"
                f"<td>{_escaped(prediction.timestamp.isoformat())}</td>"
                f"<td>{_escaped(prediction.species.value)}</td>"
                f"<td>{_escaped(name)}</td>"
                f"<td>{effective[name]:.6f}</td>"
                f"<td>{prediction.components[name]:.6f}</td>"
                f"<td>{contributions[name]:.6f}</td>"
                f"<td>{contributions[name] * 10:.6f}</td>"
                "</tr>"
            )
    audit_html = (
        "<table><thead><tr><th>Time</th><th>Species</th><th>Component</th>"
        "<th>Effective weight</th><th>Normalized component</th><th>Score fraction</th>"
        "<th>FCI contribution</th></tr></thead><tbody>"
        + "".join(audit_rows)
        + "</tbody></table>"
        if audit_rows
        else "<p>No prediction audit data supplied.</p>"
    )

    daily: dict[str, list[float]] = {}
    for prediction in predictions:
        daily.setdefault(prediction.timestamp.date().isoformat(), []).append(prediction.score)
    daily_rows = "".join(
        f"<tr><td>{_escaped(day)}</td>"
        f"<td>{sum(values) / len(values):.2f}</td><td>{len(values)}</td></tr>"
        for day, values in sorted(daily.items())
    )
    daily_html = (
        "<table><thead><tr><th>Date</th><th>Mean FCI</th><th>Predictions</th></tr></thead><tbody>"
        + daily_rows
        + "</tbody></table>"
        if daily_rows
        else "<p>No daily predictions available.</p>"
    )

    location = _escaped(metadata.get("location", "DACH coordinates"))
    timezone = _escaped(metadata.get("timezone", "unknown"))
    retrieved_at = _escaped(metadata.get("retrieved_at", "unknown"))
    provider_url = _safe_url(metadata.get("provider_url", "https://open-meteo.com/"))
    provider = _escaped(metadata.get("provider", "Open-Meteo"))
    model_version = _escaped(
        metadata.get("effective_model_version", metadata.get("model_version", "unknown"))
    )
    table_rows = "".join(rows) or '<tr><td colspan="5">No predictions available.</td></tr>'
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>DACH freshwater fishing forecast</title>
<style>
body{{font:16px system-ui,sans-serif;max-width:1100px;margin:2rem auto;
padding:0 1rem;color:#17202a}}
table{{border-collapse:collapse;width:100%}}
th,td{{border:1px solid #ccd;padding:.45rem;text-align:left;vertical-align:top}}
th{{background:#edf2f7}}
.notice{{background:#fff7df;padding:1rem;border-left:4px solid #d69e2e}}
.muted{{color:#52606d}}
</style>
</head><body>
<h1>DACH freshwater fishing forecast</h1>
<p><strong>Location:</strong> {location}<br>
<strong>Timezone:</strong> {timezone}<br>
<strong>Retrieved:</strong> {retrieved_at}<br>
<strong>Model:</strong> {model_version}</p>
<p class="muted">Weather data provided by <a href="{provider_url}">{provider}</a>.
This report shows an FCI conditions index, not a catch guarantee.</p>
<section class="notice">
<h2>Confidence and missing-data warnings</h2><ul>{warning_html}</ul>
</section>
{chart_html}
<h2>Weather overview</h2>
{weather_chart or '<p>No normalized weather records supplied.</p>'}
<h2>Daily overview</h2>
{daily_html}
<h2>Sunrise, sunset and civil twilight</h2>
{solar_html}
<h2>Component contributions</h2>
{contributions_html}
<h2>Prediction audit</h2>
{audit_html}
<h2>Hourly predictions</h2>
<table><thead><tr><th>Time</th><th>Species</th><th>FCI</th>
<th>Confidence</th><th>Explanation</th></tr></thead><tbody>{table_rows}</tbody></table>
<h2>Important limits</h2>
<p>The FCI is an explainable conditions index, not a catch probability, stock estimate,
legal permission, or catch guarantee. Check local regulations, closed seasons, minimum sizes,
access rules, and weather warnings separately.</p>
<p class="muted">Provider attribution: <a href="https://open-meteo.com/">Open-Meteo</a>.</p>
</body></html>"""


def write_outputs(
    predictions: Sequence[Prediction],
    metadata: Mapping[str, Any],
    output_dir: str | Path,
    *,
    html_filename: str = "forecast.html",
) -> OutputManifest:
    """Write deterministic HTML, JSON, and CSV siblings in ``output_dir``."""

    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    html_path = directory / html_filename
    if html_path.suffix.lower() != ".html":
        raise ValueError("HTML output filename must end in .html")
    json_path = html_path.with_suffix(".json")
    csv_path = html_path.with_suffix(".csv")
    if len({str(path).casefold() for path in (html_path, json_path, csv_path)}) != 3:
        raise ValueError("HTML, JSON, and CSV output paths must be distinct")
    safe_metadata = _json_ready(metadata)
    payload = {
        "metadata": safe_metadata,
        "predictions": [_json_ready(prediction) for prediction in predictions],
    }
    json_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    fieldnames = [
        "species",
        "timestamp",
        "score",
        "confidence",
        "water_temperature_c",
        "water_temperature_provenance",
        "model_version",
        "missing_inputs",
        "components",
        "effective_weights",
        "contributions",
        "explanation",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for prediction in predictions:
            writer.writerow(
                {
                    "species": prediction.species.value,
                    "timestamp": prediction.timestamp.isoformat(),
                    "score": f"{prediction.score:.6f}",
                    "confidence": f"{prediction.confidence:.6f}",
                    "water_temperature_c": (
                        ""
                        if prediction.water_temperature_c is None
                        else f"{prediction.water_temperature_c:.6f}"
                    ),
                    "water_temperature_provenance": prediction.water_temperature_provenance or "",
                    "model_version": prediction.model_version or "",
                    "missing_inputs": json.dumps(prediction.missing_inputs, ensure_ascii=False),
                    "components": json.dumps(
                        prediction.components, ensure_ascii=False, sort_keys=True
                    ),
                    "effective_weights": json.dumps(
                        prediction.effective_weights, ensure_ascii=False, sort_keys=True
                    ),
                    "contributions": json.dumps(
                        prediction.contributions, ensure_ascii=False, sort_keys=True
                    ),
                    "explanation": prediction.explanation,
                }
            )
    html_path.write_text(render_html(predictions, safe_metadata), encoding="utf-8")
    return OutputManifest(html_path=html_path, json_path=json_path, csv_path=csv_path)
