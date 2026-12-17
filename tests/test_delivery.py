import json
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from app import db
from app.relay import relay_once
from app.signing import sign


def send(api, endpoint_id, payload=None):
    return api.post("/v1/events", json={"endpoint_id": endpoint_id, "type": "order.paid",
                                        "payload": payload or {"order": 1}})


def test_event_is_delivered_with_a_valid_signature(api, endpoint_id, receiver, run_until_idle):
    reply = send(api, endpoint_id)
    assert reply.status_code == 202
    run_until_idle()

    (headers, body), = receiver.requests
    assert headers["X-Signature"] == sign("s3cret", body)
    assert headers["X-Event-Id"] == reply.json()["id"]
    assert json.loads(body)["data"] == {"order": 1}
    event = api.get(f"/v1/events/{reply.json()['id']}").json()
    assert event["status"] == "delivered"
    assert [a["status_code"] for a in event["attempts"]] == [200]


def test_unknown_endpoint_saves_nothing(api):
    assert send(api, str(uuid4())).status_code == 404
    with db.pool.connection() as conn:
        assert conn.execute("SELECT count(*) AS n FROM events").fetchone()["n"] == 0


def test_event_stays_in_outbox_when_the_queue_is_down(api, endpoint_id):
    send(api, endpoint_id)

    class BrokenQueue:
        def send(self, _):
            raise ConnectionError

    with pytest.raises(ConnectionError):
        relay_once(BrokenQueue())
    with db.pool.connection() as conn:
        assert conn.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 1


def test_two_relays_do_not_send_the_same_event(api, endpoint_id):
    for _ in range(40):
        send(api, endpoint_id)
    sent = []

    class ListQueue:
        def send(self, event_id):
            sent.append(event_id)

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: relay_once(ListQueue(), limit=10), range(8)))
    while relay_once(ListQueue()):
        pass
    assert len(sent) == len(set(sent)) == 40


def test_duplicate_message_is_not_delivered_twice(api, endpoint_id, receiver, queue, run_until_idle):
    event_id = send(api, endpoint_id).json()["id"]
    run_until_idle()
    queue.send(event_id)
    run_until_idle()
    assert len(receiver.requests) == 1


def test_metrics_are_exposed(api, endpoint_id):
    send(api, endpoint_id)
    assert "hookrelay_events_accepted_total" in api.get("/metrics").text
