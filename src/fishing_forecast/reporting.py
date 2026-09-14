"""Deterministic machine-readable and interactive forecast reports."""

from __future__ import annotations

import csv
import html
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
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

    timestamps = [prediction.timestamp.isoformat() for prediction in predictions]
    scores = [prediction.score for prediction in predictions]
    chart = go.Figure(
        data=[
            go.Scatter(
                x=timestamps,
                y=scores,
                mode="lines+markers",
                name="FCI",
                hovertemplate="%{x}<br>FCI %{y:.2f}<extra></extra>",
            )
        ]
    )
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

    location = _escaped(metadata.get("location", "DACH coordinates"))
    timezone = _escaped(metadata.get("timezone", "unknown"))
    retrieved_at = _escaped(metadata.get("retrieved_at", "unknown"))
    provider_url = _safe_url(metadata.get("provider_url", "https://open-meteo.com/"))
    provider = _escaped(metadata.get("provider", "Open-Meteo"))
    model_version = _escaped(metadata.get("model_version", "unknown"))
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
                    "explanation": prediction.explanation,
                }
            )
    html_path.write_text(render_html(predictions, safe_metadata), encoding="utf-8")
    return OutputManifest(html_path=html_path, json_path=json_path, csv_path=csv_path)
