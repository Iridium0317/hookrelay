import hashlib
import json
from contextlib import asynccontextmanager
from uuid import UUID

from fastapi import FastAPI, Header, HTTPException, Response
from prometheus_client import CONTENT_TYPE_LATEST, REGISTRY, generate_latest
from psycopg.errors import ForeignKeyViolation
from psycopg.types.json import Jsonb
from pydantic import BaseModel, HttpUrl

from app import db, metrics


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init()
    collector = metrics.OldestPendingEvent()
    REGISTRY.register(collector)
    yield
    REGISTRY.unregister(collector)
    db.pool.close()


app = FastAPI(title="HookRelay", lifespan=lifespan)


class EndpointIn(BaseModel):
    url: HttpUrl
    secret: str


class EventIn(BaseModel):
    endpoint_id: UUID
    type: str
    payload: dict


@app.post("/v1/endpoints", status_code=201)
def create_endpoint(body: EndpointIn):
    with db.pool.connection() as conn:
        return conn.execute("INSERT INTO endpoints (url, secret) VALUES (%s, %s) RETURNING id, url",
                            (str(body.url), body.secret)).fetchone()


def request_hash(body: EventIn) -> str:
    canonical = json.dumps({"type": body.type, "payload": body.payload}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


@app.post("/v1/events", status_code=202)
def create_event(body: EventIn, response: Response, idempotency_key: str | None = Header(default=None)):
    digest = request_hash(body)
    try:
        # One transaction: the event and its outbox row are both saved, or neither is.
        with db.pool.connection() as conn:
            # ON CONFLICT DO NOTHING: if another request holds the same key, Postgres waits for it
            # to commit, then skips our insert. No "check then insert" gap.
            event = conn.execute(
                "INSERT INTO events (endpoint_id, type, payload, idempotency_key, request_hash) "
                "VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING RETURNING id, status",
                (body.endpoint_id, body.type, Jsonb(body.payload), idempotency_key, digest)).fetchone()
            if event is not None:
                conn.execute("INSERT INTO outbox (event_id) VALUES (%s)", (event["id"],))
            else:
                # Only the idempotency index can conflict, so the row exists and is committed.
                event = conn.execute(
                    "SELECT id, status, request_hash FROM events WHERE endpoint_id = %s AND idempotency_key = %s",
                    (body.endpoint_id, idempotency_key)).fetchone()
                if event.pop("request_hash") != digest:
                    raise HTTPException(409, "Idempotency-Key was used with a different request body")
                response.status_code = 200
                return event
    except ForeignKeyViolation:
        raise HTTPException(404, "endpoint not found")
    metrics.EVENTS_ACCEPTED.inc()
    return event


@app.get("/v1/events/{event_id}")
def get_event(event_id: UUID):
    with db.pool.connection() as conn:
        event = conn.execute("SELECT id, type, status, created_at FROM events WHERE id = %s",
                             (event_id,)).fetchone()
        if event is None:
            raise HTTPException(404, "event not found")
        event["attempts"] = conn.execute(
            "SELECT status_code, error, created_at FROM attempts WHERE event_id = %s ORDER BY id",
            (event_id,)).fetchall()
        return event


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/readyz")
def readyz():
    try:
        with db.pool.connection() as conn:
            conn.execute("SELECT 1")
    except Exception:
        raise HTTPException(503, "database unreachable")
    return {"ok": True}


@app.get("/metrics")
def prometheus_metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
