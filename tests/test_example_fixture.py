from pathlib import Path

from typer.testing import CliRunner

from fishing_forecast.cli import app


def test_shipped_spring_dst_example_is_runnable_offline(tmp_path: Path) -> None:
    output = tmp_path / "example.html"
    result = CliRunner().invoke(
        app,
        [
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
            str(Path(__file__).parents[1] / "examples" / "forecast.fixture.json"),
            "--output",
            str(output),
        ],
    )

    assert result.exit_code == 0, result.stdout
    assert "example.html" in result.stdout
    assert output.exists()
    assert output.with_suffix(".json").exists()
    assert output.with_suffix(".csv").exists()
