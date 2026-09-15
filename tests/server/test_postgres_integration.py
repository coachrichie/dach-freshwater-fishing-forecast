"""Opt-in PostgreSQL migration and concurrency coverage.

Run with ``FEEDBACK_POSTGRES_TEST_URL=postgresql+psycopg://... pytest -m
integration tests/server/test_postgres_integration.py -q``. The URL must point
to a disposable PostgreSQL database where the caller can create schemas. Each
run creates a random ``test_feedback_*`` schema, applies and rolls back the
Alembic migration there, then drops only that schema.
"""

from __future__ import annotations

import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from server.app.db import FeedbackEventRow

pytestmark = pytest.mark.integration

_SCHEMA_PATTERN = re.compile(r"^test_feedback_[0-9a-f]{32}$")


def _require_postgres_url(raw_url: str) -> URL:
    parsed = make_url(raw_url)
    if parsed.get_backend_name() != "postgresql":
        raise AssertionError(
            "FEEDBACK_POSTGRES_TEST_URL must use a PostgreSQL dialect; "
            f"received {parsed.get_backend_name()!r}"
        )
    return parsed


def test_non_postgres_url_fails_clearly() -> None:
    with pytest.raises(AssertionError, match="must use a PostgreSQL dialect"):
        _require_postgres_url("sqlite+pysqlite:///:memory:")


@pytest.mark.skipif(
    not os.getenv("FEEDBACK_POSTGRES_TEST_URL"),
    reason="set FEEDBACK_POSTGRES_TEST_URL to run PostgreSQL integration coverage",
)
def test_migration_and_concurrent_duplicate_nonce() -> None:
    raw_url = os.environ["FEEDBACK_POSTGRES_TEST_URL"]
    base_url = _require_postgres_url(raw_url)
    schema = f"test_feedback_{uuid4().hex}"
    assert _SCHEMA_PATTERN.fullmatch(schema)

    admin_engine = create_engine(base_url)
    migrated = False
    target_url: URL | None = None
    previous_database_url = os.environ.get("FEEDBACK_DATABASE_URL")
    try:
        with admin_engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))

        target_url = base_url.update_query_dict({"options": f"-csearch_path={schema}"})
        os.environ["FEEDBACK_DATABASE_URL"] = str(target_url)
        alembic_config = Config("alembic.ini")
        command.upgrade(alembic_config, "head")
        migrated = True

        barrier = threading.Barrier(2)

        def insert_once() -> str:
            assert target_url is not None
            engine = create_engine(target_url)
            try:
                with Session(engine) as database:
                    database.add(
                        FeedbackEventRow(
                            event_id=str(uuid4()),
                            event_nonce="concurrent-nonce-0000001",
                            model_version="baseline-1",
                            species="pike",
                            caught=True,
                            prediction_score=7.0,
                            time_bucket="dawn",
                            water_type="lake",
                            coarse_region="DE-S",
                            effort_bucket="one_to_three_hours",
                            environmental_features={"water_temperature_c": 13.0},
                        )
                    )
                    barrier.wait(timeout=10)
                    try:
                        database.commit()
                    except IntegrityError:
                        database.rollback()
                        return "duplicate"
                    return "accepted"
            finally:
                engine.dispose()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: insert_once(), range(2)))
        assert sorted(results) == ["accepted", "duplicate"]

        verification_engine = create_engine(target_url)
        try:
            with Session(verification_engine) as database:
                assert database.scalar(select(FeedbackEventRow.event_nonce)) == (
                    "concurrent-nonce-0000001"
                )
        finally:
            verification_engine.dispose()

        command.downgrade(alembic_config, "base")
        migrated = False
    finally:
        if migrated:
            try:
                command.downgrade(Config("alembic.ini"), "base")
            except Exception:
                pass
        with admin_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        admin_engine.dispose()
        if previous_database_url is None:
            os.environ.pop("FEEDBACK_DATABASE_URL", None)
        else:
            os.environ["FEEDBACK_DATABASE_URL"] = previous_database_url
