"""Milestone 2 spec. These fail until you write it: pytest -m m2

Contract: POST /v1/events accepts an Idempotency-Key header, scoped to one endpoint.
"""
from concurrent.futures import ThreadPoolExecutor

import pytest

from app import db

pytestmark = pytest.mark.m2


def send(api, endpoint_id, key="order-1", payload=None):
    return api.post("/v1/events", headers={"Idempotency-Key": key},
                    json={"endpoint_id": endpoint_id, "type": "t", "payload": payload or {"a": 1}})


def test_same_key_returns_the_first_event(api, endpoint_id):
    first, second = send(api, endpoint_id), send(api, endpoint_id)
    assert (first.status_code, second.status_code) == (202, 200)
    assert first.json()["id"] == second.json()["id"]


def test_same_key_with_a_different_body_is_refused(api, endpoint_id):
    send(api, endpoint_id)
    assert send(api, endpoint_id, payload={"a": 2}).status_code == 409


def test_concurrent_requests_create_one_event(api, endpoint_id):
    with ThreadPoolExecutor(8) as pool:
        replies = list(pool.map(lambda _: send(api, endpoint_id), range(8)))
    assert len({r.json()["id"] for r in replies}) == 1
    with db.pool.connection() as conn:
        assert conn.execute("SELECT count(*) AS n FROM events").fetchone()["n"] == 1
        assert conn.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 1
