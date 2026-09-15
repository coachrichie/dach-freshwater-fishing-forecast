"""Public FastAPI endpoints for anonymous feedback ingestion."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Generator, Iterator
from typing import Any
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import MAX_FEEDBACK_BODY_BYTES
from .db import FeedbackEventRow, session
from .schemas import FeedbackAccepted, FeedbackEvent

app = FastAPI(title="Fishing Forecast Feedback API", version="1.0")


ASGIMessage = dict[str, Any]
Receive = Callable[[], Awaitable[ASGIMessage]]
Send = Callable[[ASGIMessage], Awaitable[None]]


async def _send_error(send: Send, code: int, detail: str) -> None:
    body = (f'{{"detail":"{detail}"}}').encode()
    await send(
        {
            "type": "http.response.start",
            "status": code,
            "headers": [
                (b"content-length", str(len(body)).encode("ascii")),
                (b"content-type", b"application/json"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body, "more_body": False})


class FeedbackBodyLimitMiddleware:
    """Bound request buffering before FastAPI or Pydantic sees the body.

    ASGI servers may omit Content-Length for chunked requests. The middleware
    therefore reads one message at a time, counting bytes and stopping as soon
    as the configured limit is crossed. At most the bounded body is replayed to
    the downstream application.
    """

    def __init__(self, application: Callable[..., Awaitable[None]]) -> None:
        self.application = application

    @staticmethod
    def _declared_length(scope: dict[str, Any]) -> int | None:
        values: list[str] = []
        for name, raw_value in scope.get("headers", []):
            if name.lower() == b"content-length":
                try:
                    value = raw_value.decode("ascii").strip(" \t")
                except UnicodeDecodeError as exc:
                    raise ValueError("invalid Content-Length header") from exc
                # OWS around an HTTP field value is semantically insignificant,
                # but alternate decimal spellings must not be normalized.
                if (
                    not value
                    or not value.isascii()
                    or not value.isdigit()
                    or (len(value) > 1 and value.startswith("0"))
                ):
                    raise ValueError("invalid Content-Length header")
                values.append(value)
        if not values:
            return None
        if len(set(values)) != 1:
            raise ValueError("invalid Content-Length header")
        length = int(values[0])
        if length < 0 or length > 2**63 - 1:
            raise ValueError("invalid Content-Length header")
        return length

    async def __call__(self, scope: dict[str, Any], receive: Receive, send: Send) -> None:
        if scope.get("type") != "http" or scope.get("path") != "/v1/feedback":
            await self.application(scope, receive, send)
            return
        try:
            declared = self._declared_length(scope)
        except ValueError:
            await _send_error(send, status.HTTP_400_BAD_REQUEST, "invalid Content-Length header")
            return
        if declared is not None and declared > MAX_FEEDBACK_BODY_BYTES:
            await _send_error(
                send,
                status.HTTP_413_CONTENT_TOO_LARGE,
                "feedback payload exceeds the maximum size",
            )
            return

        buffered: list[ASGIMessage] = []
        total = 0
        while True:
            message = await receive()
            if message.get("type") != "http.request":
                buffered.append(message)
                break
            body = message.get("body", b"")
            if not isinstance(body, bytes):
                await _send_error(send, status.HTTP_400_BAD_REQUEST, "invalid request body")
                return
            total += len(body)
            if total > MAX_FEEDBACK_BODY_BYTES:
                await _send_error(
                    send,
                    status.HTTP_413_CONTENT_TOO_LARGE,
                    "feedback payload exceeds the maximum size",
                )
                return
            buffered.append(message)
            if not message.get("more_body", False):
                break

        buffered_messages: Iterator[ASGIMessage] = iter(buffered)

        async def replay_receive() -> ASGIMessage:
            nonlocal buffered_messages
            try:
                return next(buffered_messages)
            except StopIteration:
                return await receive()

        await self.application(scope, replay_receive, send)


app.add_middleware(FeedbackBodyLimitMiddleware)


def get_session() -> Generator[Session, None, None]:
    database = session()
    try:
        yield database
    finally:
        database.close()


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
