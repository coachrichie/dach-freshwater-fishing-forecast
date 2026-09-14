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

## Fix Round 1

### Test-first evidence

The review-focused tests were expanded first, including exact light-phase clauses and civil-twilight boundaries. The expected red run was:

```text
\.venv\Scripts\python.exe -m pytest tests\test_scoring.py
31 collected, 6 failed, 25 passed
```

The failures covered neutral serialization of missing components, unlabeled proxies, non-finite air temperature, and profile version provenance. The old dawn assertion was also corrected from 04:00 (night) to a realistic 04:45 dawn case and exact `light phase … (` matching.

### Fixes

- Pressure-level and WMO weather-code severity proxies are explicitly labelled in explanations and each applies a confidence penalty when present. Missing proxy inputs remain absent and trigger documented weight renormalization.
- `Prediction.components` now omits unavailable values rather than serializing neutral 0.5 values. `Prediction.missing_inputs` provides machine-readable missing-input provenance.
- Non-finite air temperatures are rejected before water-temperature proxy estimation.
- Prediction model provenance now composes the baseline and biology profile revisions (`baseline-1+biology-1`).
- Added an all-nine-species smoke invariant and realistic solar boundary coverage.

### Verification

```text
\.venv\Scripts\python.exe -m pytest tests\test_scoring.py
31 passed in 0.12s
\.venv\Scripts\python.exe -m pytest tests
54 passed in 0.18s
\.venv\Scripts\ruff.exe check src tests
All checks passed!
\.venv\Scripts\mypy.exe src
Success: no issues found in 8 source files
git diff --check
clean (only line-ending normalization warnings from Git)
```

### Fix Round 1 concerns

- `Prediction.missing_inputs` is a small additive model-contract change; existing callers remain compatible because it has a default empty list.
- Pressure and weather-code proxies remain deliberately conservative proxies rather than measured trends; explanations and confidence penalties make that limitation visible.

## Fix Round 2

### Covered test file

`tests/test_scoring.py` now checks both sides of the pressure-proxy explanation contract: a present `surface_pressure_hpa` value must label the pressure level proxy, while a missing value must not claim that proxy. The existing WMO weather-code proxy assertion remains covered.

### Test-first evidence and changes

The new missing-pressure assertion was run before the production change and correctly failed because the explanation always contained the pressure proxy clause (`1 failed, 30 passed`). The explanation now appends that clause only when `pressure level proxy` is present in the contributing proxy list; missing pressure is represented through `missing_inputs` instead.

### Verification

```text
\.venv\Scripts\python.exe -m pytest tests\test_scoring.py
31 passed in 0.12s
\.venv\Scripts\python.exe -m pytest tests
54 passed in 0.18s
\.venv\Scripts\ruff.exe check src tests
All checks passed!
\.venv\Scripts\mypy.exe src
Success: no issues found in 8 source files
git diff --check
clean (only Git line-ending normalization warnings)
```

### Fix Round 2 concerns

No new concerns. Pressure-level and WMO weather-code proxy labels remain conditional on actual contribution.
