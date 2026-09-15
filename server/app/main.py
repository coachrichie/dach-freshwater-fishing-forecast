"""Public FastAPI endpoints for anonymous feedback ingestion."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import MAX_PAYLOAD_BYTES
from .db import FeedbackEventRow, create_schema, session
from .schemas import FeedbackAccepted, FeedbackEvent

app = FastAPI(title="Fishing Forecast Feedback API", version="1.0")
create_schema()


def get_session() -> Generator[Session, None, None]:
    database = session()
    try:
        yield database
    finally:
        database.close()


@app.middleware("http")
async def enforce_payload_size(request: Request, call_next: Any) -> Any:
    if request.url.path == "/v1/feedback":
        declared = request.headers.get("content-length")
        if declared is not None and declared.isdigit() and int(declared) > MAX_PAYLOAD_BYTES:
            return JSONResponse(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                content={"detail": "feedback payload exceeds the maximum size"},
            )
        body = await request.body()
        if len(body) > MAX_PAYLOAD_BYTES:
            return JSONResponse(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                content={"detail": "feedback payload exceeds the maximum size"},
            )
    return await call_next(request)


@app.get("/v1/health")
def health() -> dict[str, str]:
    """Return a data-free liveness response."""

    return {"status": "ok"}


@app.post(
    "/v1/feedback",
    response_model=FeedbackAccepted,
    status_code=status.HTTP_201_CREATED,
)
def submit_feedback(
    event: FeedbackEvent,
    database: Session = Depends(get_session),  # noqa: B008
) -> FeedbackAccepted | JSONResponse:
    """Validate and durably accept one anonymous event.

    No request metadata is read. Only validated fields are copied into the
    persistence row, and the unique nonce gives deterministic duplicate
    semantics under concurrent requests.
    """

    event_uuid = uuid4()
    row = FeedbackEventRow(
        event_id=str(event_uuid),
        event_nonce=event.event_nonce,
        model_version=event.model_version,
        species=event.species.value,
        caught=event.caught,
        prediction_score=event.prediction_score,
        time_bucket=event.time_bucket,
        water_type=event.water_type,
        coarse_region=event.coarse_region,
        effort_bucket=event.effort_bucket,
        environmental_features=event.environmental_features,
    )
    database.add(row)
    try:
        database.commit()
    except IntegrityError:
        database.rollback()
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"detail": "event nonce already accepted"},
        )
    return FeedbackAccepted(event_id=UUID(str(event_uuid)))
