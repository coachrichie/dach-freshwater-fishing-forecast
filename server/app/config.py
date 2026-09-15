"""Environment-backed settings for the feedback API."""

from __future__ import annotations

import os

MAX_FEEDBACK_BODY_BYTES = 16 * 1024
# Backwards-compatible internal name; new code should use the explicit body name.
MAX_PAYLOAD_BYTES = MAX_FEEDBACK_BODY_BYTES


def database_url() -> str:
    """Return the configured database URL.

    SQLite is deliberately the local unit-test default. Production and the
    compose stack set ``FEEDBACK_DATABASE_URL`` to PostgreSQL explicitly.
    """

    return os.getenv("FEEDBACK_DATABASE_URL", "sqlite+pysqlite:///:memory:")
