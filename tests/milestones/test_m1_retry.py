"""Milestone 1 spec. These fail until you write it: pytest -m m1

Contract: app/retry.py has backoff_seconds(attempt, base), MAX_ATTEMPTS is 5, and the
base delay comes from RETRY_BASE_SECONDS (tests set it to 0 so retries are immediate).
"""
import pytest

pytestmark = pytest.mark.m1


def send(api, endpoint_id):
    return api.post("/v1/events", json={"endpoint_id": endpoint_id, "type": "t", "payload": {}}).json()["id"]


def test_retries_until_the_receiver_recovers(api, endpoint_id, receiver, run_until_idle):
    receiver.replies = [500, 503]
    event_id = send(api, endpoint_id)
    run_until_idle()
    event = api.get(f"/v1/events/{event_id}").json()
    assert event["status"] == "delivered"
    assert [a["status_code"] for a in event["attempts"]] == [500, 503, 200]


def test_becomes_dead_after_five_attempts(api, endpoint_id, receiver, run_until_idle):
    receiver.replies = [500] * 10
    event_id = send(api, endpoint_id)
    run_until_idle()
    assert api.get(f"/v1/events/{event_id}").json()["status"] == "dead"
    assert len(receiver.requests) == 5


@pytest.mark.parametrize("code,expected_calls", [(400, 1), (404, 1), (429, 2)])
def test_client_errors_are_not_retried_except_429(api, endpoint_id, receiver, run_until_idle, code, expected_calls):
    receiver.replies = [code]
    event_id = send(api, endpoint_id)
    run_until_idle()
    assert len(receiver.requests) == expected_calls
    assert api.get(f"/v1/events/{event_id}").json()["status"] == ("delivered" if code == 429 else "dead")


def test_backoff_doubles_and_is_capped():
    from app.retry import backoff_seconds
    assert [backoff_seconds(n, base=2) for n in (1, 2, 3)] == [2, 4, 8]
    assert backoff_seconds(30, base=2) == 300
