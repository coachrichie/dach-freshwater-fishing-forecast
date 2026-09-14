# Task 3 report: biology profiles and transparent scoring

## Red/green evidence

The focused tests were written before the implementation. The first run was intentionally red:

```text
\.venv\Scripts\python.exe -m pytest tests\test_scoring.py
collected 0 items / 1 error
ModuleNotFoundError: No module named 'fishing_forecast.biology'
```

After adding the profile loader and scoring implementation:

```text
\.venv\Scripts\python.exe -m pytest tests\test_scoring.py
11 passed in 0.10s
```

The final verification suite is green:

```text
\.venv\Scripts\python.exe -m pytest tests
34 passed in 0.17s
\.venv\Scripts\ruff.exe check src tests
All checks passed!
\.venv\Scripts\mypy.exe src
Success: no issues found in 8 source files
```

## Changed files

- `src/fishing_forecast/biology.py`: strict, version-checked loader for the data-backed profiles.
- `src/fishing_forecast/scoring.py`: pure weighted FCI scoring, component explanations, confidence degradation, measured-temperature override, and score clamp.
- `data/species_profiles.yml`: versioned JSON-compatible YAML data covering exactly all nine supported species.
- `tests/test_scoring.py`: profile coverage, temperature boundaries, light phases, precipitation/pressure, provenance, missing data, and clamping tests.

## Design decisions

- The profile file is valid YAML using a JSON-compatible representation so it can be loaded without adding a runtime dependency. Strict Pydantic models still validate every profile after serialized enum/sequence conversion.
- Component weights are explicit and sum to 1.0: temperature 0.28, light phase 0.17, wind 0.10, cloud 0.08, precipitation 0.10, pressure 0.10, weather-change proxy 0.07, and habitat 0.10.
- Missing optional components are excluded from the weighted denominator (documented renormalization), reported in the explanation, and reduce confidence. Their rendered component value is a neutral 0.5 only because the existing `Prediction.components` contract accepts floats rather than nullable values.
- Water temperature uses a measured override when supplied. Otherwise it uses a documented lagged proxy (`0.75 * air temperature + 0.25 * 12°C`) and lowers confidence.
- A single weather record cannot establish pressure trend or weather change. Pressure is therefore explicitly labelled as a pressure-level proxy, and WMO weather code severity is used only as an explicit weather-change proxy when available.
- The result is a 0–10 conditions index and its explanation states that it is not a catch guarantee.

## Self-review

- All nine profiles have source notes, confidence labels, ordered optimum/tolerance ranges, and bounded sensitivities.
- Timestamp and solar-event comparisons remain timezone-aware through the established models.
- The scoring function rejects a species/profile mismatch and non-finite measured temperatures.
- Tests cover every requested behavior and the pre-existing model/weather/astronomy suite remains green.

## Concerns and follow-up

- The current public scoring interface has no water-type argument, so only a profile's documented `default` habitat modifier can be applied. Water-type-specific modifiers remain in the profiles for later integration when the interface carries that context.
- The biology source notes are intentionally broad baseline documentation; domain review and local calibration should refine them before interpreting scores operationally.
