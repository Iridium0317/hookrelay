import re
import time

from app import db


def oldest_age(api):
    text = api.get("/metrics").text
    return float(re.search(r"^hookrelay_oldest_pending_event_age_seconds (\S+)$", text, re.M).group(1))


def test_oldest_pending_age_is_zero_when_nothing_waits(api):
    assert oldest_age(api) == 0


def test_oldest_pending_age_grows_and_ignores_delivered_events(api, endpoint_id, run_until_idle):
    api.post("/v1/events", json={"endpoint_id": endpoint_id, "type": "t", "payload": {}})
    time.sleep(1.1)
    assert oldest_age(api) >= 1
    run_until_idle()  # delivers it
    assert oldest_age(api) == 0
