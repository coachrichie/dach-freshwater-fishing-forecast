"""SQLAlchemy metadata and session factory for the feedback store."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import JSON, Boolean, DateTime, Float, String, create_engine, func
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool

from .config import database_url


class Base(DeclarativeBase):
    """Base class for the service's private persistence schema."""


def _make_engine() -> Any:
    url = database_url()
    kwargs: dict[str, Any] = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if ":memory:" in url:
            kwargs["poolclass"] = StaticPool
    return create_engine(url, **kwargs)


engine = _make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class FeedbackEventRow(Base):
    """Minimum fields needed for later aggregate calibration.

    The table intentionally has no identity, location, request metadata, or
    raw payload columns. ``event_nonce`` is the one-time client idempotency
    key and is unique at the database level.
    """

    __tablename__ = "feedback_events"

    event_id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    event_nonce: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    species: Mapped[str] = mapped_column(String(32), nullable=False)
    caught: Mapped[bool] = mapped_column(Boolean, nullable=False)
    prediction_score: Mapped[float] = mapped_column(Float, nullable=False)
    time_bucket: Mapped[str] = mapped_column(String(32), nullable=False)
    water_type: Mapped[str] = mapped_column(String(32), nullable=False)
    coarse_region: Mapped[str | None] = mapped_column(String(16), nullable=True)
    effort_bucket: Mapped[str | None] = mapped_column(String(32), nullable=True)
    environmental_features: Mapped[dict[str, float]] = mapped_column(JSON, nullable=False)
    accepted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


def create_schema() -> None:
    """Create local tables for development and SQLite test databases."""

    Base.metadata.create_all(engine)


def session() -> Session:
    """Return a new database session for dependency injection."""

    return SessionLocal()
