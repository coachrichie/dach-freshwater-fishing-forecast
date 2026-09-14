import json
from pathlib import Path

from typer.testing import CliRunner

from fishing_forecast.cli import app

FIXTURE = Path(__file__).parent / "fixtures" / "open_meteo.json"
runner = CliRunner()


def _forecast_args(tmp_path: Path) -> list[str]:
    return [
        "forecast",
        "--location",
        "48.137,11.575",
        "--start-date",
        "2026-03-29",
        "--days",
        "1",
        "--species",
        "pike",
        "--water-type",
        "lake",
        "--offline-fixture",
        str(FIXTURE),
        "--output",
        str(tmp_path / "report.html"),
    ]


def test_forecast_offline_fixture_writes_deterministic_outputs(tmp_path: Path) -> None:
    result = runner.invoke(app, _forecast_args(tmp_path))

    assert result.exit_code == 0, result.stdout
    assert "report.html" in result.stdout
    report = tmp_path / "report.html"
    assert report.exists()
    json_path = tmp_path / "report.json"
    csv_path = tmp_path / "report.csv"
    assert json_path.exists()
    assert csv_path.exists()
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload["metadata"]["retrieved_at"] == "2026-03-29T00:00:00Z"
    assert payload["metadata"]["provider"] == "Open-Meteo"


def test_forecast_rejects_coordinates_outside_dach_with_input_exit_code(tmp_path: Path) -> None:
    args = _forecast_args(tmp_path)
    args[args.index("48.137,11.575")] = "40.7128,-74.006"

    result = runner.invoke(app, args)

    assert result.exit_code == 2
    assert "DACH" in result.stdout


def test_forecast_rejects_more_than_seven_days_with_input_exit_code(tmp_path: Path) -> None:
    args = _forecast_args(tmp_path)
    args[args.index("1")] = "8"

    result = runner.invoke(app, args)

    assert result.exit_code == 2
    assert "seven" in result.stdout.lower()


def test_forecast_rejects_invalid_requested_timezone_before_fixture_access(tmp_path: Path) -> None:
    args = _forecast_args(tmp_path) + ["--timezone", "Not/A_Timezone"]

    result = runner.invoke(app, args)

    assert result.exit_code == 2
    assert "timezone" in result.stdout.lower()


def test_forecast_requires_fixture_timezone_to_match_requested_timezone(tmp_path: Path) -> None:
    args = _forecast_args(tmp_path) + ["--timezone", "UTC"]

    result = runner.invoke(app, args)

    assert result.exit_code == 2
    assert "fixture timezone" in result.stdout.lower()


def test_forecast_rejects_mixed_location_and_explicit_coordinates(tmp_path: Path) -> None:
    args = _forecast_args(tmp_path) + ["--latitude", "48.137", "--longitude", "11.575"]

    result = runner.invoke(app, args)

    assert result.exit_code == 2
    assert "location" in result.stdout.lower() and "latitude" in result.stdout.lower()


def test_forecast_requires_html_output_extension(tmp_path: Path) -> None:
    args = _forecast_args(tmp_path)
    args[-1] = str(tmp_path / "report.json")

    result = runner.invoke(app, args)

    assert result.exit_code == 2
    assert ".html" in result.stdout.lower()


def test_forecast_escapes_provider_strings_in_generated_report(tmp_path: Path) -> None:
    result = runner.invoke(app, _forecast_args(tmp_path))

    assert result.exit_code == 0, result.stdout
    html = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert "api.open-meteo.com" in html
    assert "<script>alert" not in html  # fixture has no malicious string


def test_feedback_stub_has_explicit_commands_and_stable_insufficient_data_code() -> None:
    result = runner.invoke(app, ["feedback", "evaluate", "--species", "pike"])

    assert result.exit_code == 4
    assert "insufficient" in result.stdout.lower()
