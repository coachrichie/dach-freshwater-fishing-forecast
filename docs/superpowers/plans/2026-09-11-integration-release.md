# Fishing Forecast Integration and Release Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Connect forecast predictions, anonymous feedback queue/sync, global API, reports, documentation, CI, and public GitHub publication.

**Architecture:** The client stores only pending consented events locally, posts them to the API with a one-time nonce, and records acceptance without retaining server data. Forecast reports remain usable offline; calibration metadata is fetched only as aggregate model metadata.

**Tech Stack:** Python 3.12, Typer, httpx, pytest, Docker Compose, GitHub Actions, Ruff, mypy

**Spec:** `docs/superpowers/specs/2026-09-11-fishing-forecast-showcase-design.md`

## Global Constraints

- Repository name: `dach-freshwater-fishing-forecast`; public English README; MIT License.
- No real feedback, coordinates, secrets, logs, database dumps, deployed hostnames, or generated reports in Git history.
- Feedback submission is explicit, opt-in, anonymized, rate-limited, and deletable before sync.
- CI is offline for weather and uses disposable services for backend integration.

---

### Task 1: Client feedback queue and API sync

**Files:** Modify `src/fishing_forecast/feedback.py`, `src/fishing_forecast/cli.py`; create `tests/test_feedback_client.py`, `tests/fixtures/feedback.json`.

**Interfaces:** `queue_feedback(event) -> QueueItem`; `sync_feedback(client, queue) -> SyncSummary`; `delete_queue(confirm) -> int`.

- [ ] **Step 1: Write tests for explicit consent, offline queue, retry on 503, duplicate nonce, accepted deletion, privacy-status, and no exact-coordinate serialization.**
- [ ] **Step 2: Run focused tests; expect missing queue/sync behavior.**
- [ ] **Step 3: Implement local encrypted-at-rest queue, bounded retry, API client, one-time nonce, queue deletion, and CLI commands.**
- [ ] **Step 4: Run tests with stubbed API; expect all pass.**
- [ ] **Step 5: Commit `feat: add consented global feedback sync`.**

### Task 2: Forecast calibration and report integration

**Files:** Modify `src/fishing_forecast/{scoring,reporting,models}.py`; create `tests/test_calibrated_reporting.py`.

**Interfaces:** `apply_calibration(prediction, calibration_metadata) -> Prediction`; `render_feedback_status(metadata) -> str`.

- [ ] **Step 1: Write tests for no metadata baseline, active calibration, low-confidence metadata, rollback metadata, and visible sample-size/Brier-score warnings.**
- [ ] **Step 2: Run focused tests; expect integration failures.**
- [ ] **Step 3: Implement calibration application without changing component explanations, report model versions and limitations, and preserve reproducibility.**
- [ ] **Step 4: Run the complete client test suite; expect no live API calls.**
- [ ] **Step 5: Commit `feat: show global calibration in reports`.**

### Task 3: Documentation, examples, and CI

**Files:** Create `README.md`, `LICENSE`, `CONTRIBUTING.md`, `CHANGELOG.md`, `.github/workflows/ci.yml`, `docs/{model.md,feedback-privacy.md,backend-deployment.md,limitations.md}`, `.env.example`, and synthetic fixtures.

**Interfaces:** A new user can run an offline fixture forecast, start Docker Compose, submit explicit synthetic feedback, run tests, and understand the science/privacy/legal boundaries.

- [ ] **Step 1: Document installation, CLI commands, Open-Meteo attribution, species assumptions, global feedback consent, API deployment, retention, calibration, and deletion.**
- [ ] **Step 2: Add CI for Ruff, mypy, pytest, HTML escaping, secret scans, and disposable PostgreSQL; disable network-dependent tests.**
- [ ] **Step 3: Run a full clean-tree scan for credentials, coordinates, emails, database dumps, real feedback, generated artifacts, and vendor binaries.**
- [ ] **Step 4: Build an offline fixture report and Compose smoke test; verify exit codes and artifact ignore rules.**
- [ ] **Step 5: Commit `docs: prepare public fishing forecast release`.**

### Task 4: GitHub publication and post-upload verification

**Files:** Repository metadata only; no production source edits.

**Interfaces:** Public repository `coachrichie/dach-freshwater-fishing-forecast` with `main`, MIT detection, README, CI, and no sensitive reachable refs.

- [ ] **Step 1: Re-query `coachrichie` repositories and stop creation if the target now exists.**
- [ ] **Step 2: Verify every branch/tag with a forbidden-artifact and privacy scan before push.**
- [ ] **Step 3: Create the public repository, push reviewed `main`, set description/topics, and enable the workflow.**
- [ ] **Step 4: Fresh-clone the remote, verify tree/history/README/license/CI, and query the API to confirm no forbidden path is reachable.**
- [ ] **Step 5: Commit `chore: finalize GitHub publication evidence`.**
