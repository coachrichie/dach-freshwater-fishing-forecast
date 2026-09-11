# Global Feedback Backend Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build an anonymous FastAPI/PostgreSQL feedback service that validates global catch/no-catch events and supports safe aggregate calibration.

**Architecture:** Public ingestion accepts only a minimal Pydantic event and writes to PostgreSQL through a least-privilege repository. Administrator-only jobs aggregate validated rows and produce versioned model inputs; raw events never have a public read endpoint.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 16, scikit-learn, pytest, Testcontainers, Docker Compose

**Spec:** `docs/superpowers/specs/2026-09-11-fishing-forecast-showcase-design.md`

## Global Constraints

- Endpoint: `POST /v1/feedback`; health endpoint: `GET /v1/health`.
- Never persist IP addresses, names, emails, exact coordinates, free text, photos, or raw provider payloads.
- Validate species, outcome, time bucket, water type, feature ranges, payload size, and one-time nonce.
- Rate-limit anonymous clients and protect aggregation/admin paths separately.

---

### Task 1: Schema and ingestion contract

**Files:** Create `server/app/{main,schemas,config,db}.py`, `server/migrations/`, `tests/server/test_schema.py`, and `docker-compose.yml`.

**Interfaces:** `FeedbackEvent`, `FeedbackAccepted`, `POST /v1/feedback`, and `GET /v1/health`.

- [ ] **Step 1: Write tests for valid event, unknown species, invalid caught value, impossible feature, oversized payload, missing consent, and duplicate nonce.**
- [ ] **Step 2: Run `pytest tests/server/test_schema.py -q`; expect missing app/schema failures.**
- [ ] **Step 3: Implement Pydantic validation, SQLAlchemy table, Alembic migration, health endpoint, and compose-local PostgreSQL.**
- [ ] **Step 4: Run focused tests against a disposable database; expect all pass.**
- [ ] **Step 5: Commit `feat: add anonymous feedback ingestion`.**

### Task 2: Rate limiting, privacy, and repository layer

**Files:** Create `server/app/{feedback_repository,rate_limit,privacy}.py`, `tests/server/test_ingestion.py`, `SECURITY.md`.

**Interfaces:** `accept_feedback(event, request_context) -> FeedbackAccepted`; `enforce_rate_limit(client_bucket) -> None`; `sanitize_event(event) -> StoredFeedback`.

- [ ] **Step 1: Write tests proving IP is not stored, rate limits return 429, duplicate nonces are idempotently rejected, and raw event reads do not exist.**
- [ ] **Step 2: Run focused tests; expect repository/rate-limit failures.**
- [ ] **Step 3: Implement transaction-safe insert, nonce uniqueness, bounded request size, CORS policy, rate-limit storage, and privacy-safe logging.**
- [ ] **Step 4: Run API tests with malformed payloads and concurrent duplicate requests.**
- [ ] **Step 5: Commit `feat: enforce feedback privacy and abuse controls`.**

### Task 3: Aggregation and calibration job

**Files:** Create `server/jobs/{aggregate,train}.py`, `src/fishing_forecast/calibration.py`, `tests/{server/test_aggregation,test_calibration}.py`.

**Interfaces:** `aggregate_feedback(session, species) -> AggregateDataset`; `fit_calibration(dataset, baseline_scores) -> CalibrationArtifact`; `select_active_model(artifact, baseline_metrics) -> ModelDecision`.

- [ ] **Step 1: Write tests for 30-record minimum, two outcome classes, chronological split, lower Brier score activation, drift rejection, rollback, and reproducible artifact metadata.**
- [ ] **Step 2: Run focused tests; expect missing calibration functions.**
- [ ] **Step 3: Implement aggregate-only queries, deterministic calibrator, data-quality guards, source fingerprint, model versioning, and rollback selection.**
- [ ] **Step 4: Run tests with synthetic feedback only; assert raw records never appear in artifacts.**
- [ ] **Step 5: Commit `feat: add global calibration jobs`.**

### Task 4: Docker operations and backend verification

**Files:** Create `server/worker.py`, `Dockerfile`, `docker-compose.yml`, `alembic.ini`, `docs/backend-deployment.md`, `.env.example`, and `tests/server/test_security.py`.

**Interfaces:** Local stack starts API, PostgreSQL, and worker without production secrets; admin job requires a separate secret/configuration path.

- [ ] **Step 1: Write tests that reject committed secrets, public admin routes, raw feedback exports, and unbounded request bodies.**
- [ ] **Step 2: Run security tests; expect missing deployment configuration failures.**
- [ ] **Step 3: Implement container health checks, migrations, least-privilege database user, reverse-proxy TLS guidance, retention job, and monitoring hooks.**
- [ ] **Step 4: Run full pytest, Ruff, mypy, migration-up/down, and disposable Compose smoke test.**
- [ ] **Step 5: Commit `docs: document global feedback backend operations`.**

