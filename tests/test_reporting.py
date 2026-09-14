from datetime import UTC, datetime
from pathlib import Path

from fishing_forecast.models import Prediction, Species
from fishing_forecast.reporting import render_html, write_outputs


def _prediction(explanation: str = "Typical conditions") -> Prediction:
    return Prediction(
        species=Species.PIKE,
        timestamp=datetime(2026, 3, 29, 0, tzinfo=UTC),
        score=6.5,
        confidence=0.72,
        explanation=explanation,
        components={"temperature": 0.8, "wind": 0.6},
        missing_inputs=["precipitation"],
        model_version="baseline-1+biology-1",
        water_temperature_c=12.0,
        water_temperature_provenance="estimated",
    )


def test_render_html_escapes_provider_strings_and_includes_required_disclaimers() -> None:
    html = render_html(
        [_prediction("<script>alert('xss')</script>")],
        {
            "location": "<img src=x onerror=alert(1)>",
            "provider_url": "https://weather.example/<unsafe>",
            "timezone": "Europe/Berlin",
            "retrieved_at": "2026-03-29T00:00:00Z",
            "warnings": ["Estimated water temperature"],
        },
    )

    assert "<script>alert('xss')</script>" not in html
    assert "&lt;script&gt;alert(&#x27;xss&#x27;)&lt;/script&gt;" in html
    assert "&lt;img src=x onerror=alert(1)&gt;" in html
    assert "Open-Meteo" in html
    assert "FCI conditions index, not a catch guarantee" in html
    assert "confidence" in html.lower()
    assert "missing-data" in html.lower() or "missing data" in html.lower()


def test_write_outputs_is_deterministic_and_writes_json_csv_html(tmp_path: Path) -> None:
    metadata = {
        "location": "48.137,11.575",
        "provider_url": "https://api.open-meteo.com/v1/forecast",
        "timezone": "Europe/Berlin",
        "retrieved_at": "2026-03-29T00:00:00Z",
    }
    first = write_outputs([_prediction()], metadata, tmp_path)
    first_json = first.json_path.read_text(encoding="utf-8")
    first_csv = first.csv_path.read_text(encoding="utf-8")
    second = write_outputs([_prediction()], metadata, tmp_path)

    assert first == second
    assert first.html_path.exists()
    assert first.json_path.exists()
    assert first.csv_path.exists()
    assert first_json == second.json_path.read_text(encoding="utf-8")
    assert first_csv == second.csv_path.read_text(encoding="utf-8")
    assert '"retrieved_at": "2026-03-29T00:00:00Z"' in first_json
    assert "species,timestamp,score,confidence" in first_csv


def test_render_html_is_byte_identical_for_repeated_nonempty_and_empty_inputs() -> None:
    metadata = {"location": "48.137,11.575", "timezone": "Europe/Berlin"}

    assert render_html([_prediction()], metadata) == render_html([_prediction()], metadata)
    assert render_html([], metadata) == render_html([], metadata)
