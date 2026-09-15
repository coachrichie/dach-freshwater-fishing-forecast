"""Opt-in PostgreSQL integration coverage.

Run with ``FEEDBACK_POSTGRES_TEST_URL=postgresql+psycopg://... pytest -m
integration tests/server/test_postgres_integration.py``. The test is only
skipped when the caller has not supplied a disposable PostgreSQL URL; it does
not turn a requested integration run into a green result without PostgreSQL.
"""

from __future__ import annotations

import os

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from server.app.db import Base, FeedbackEventRow

pytestmark = pytest.mark.integration


@pytest.mark.skipif(
    not os.getenv("FEEDBACK_POSTGRES_TEST_URL"),
    reason="set FEEDBACK_POSTGRES_TEST_URL to run PostgreSQL integration coverage",
)
def test_feedback_table_round_trip_on_postgresql() -> None:
    url = os.environ["FEEDBACK_POSTGRES_TEST_URL"]
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as database:
            database.add(
                FeedbackEventRow(
                    event_id="00000000-0000-0000-0000-000000000001",
                    event_nonce="integration-nonce-0000001",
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
            database.commit()
            assert database.scalar(select(FeedbackEventRow.event_nonce)) == (
                "integration-nonce-0000001"
            )
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()
