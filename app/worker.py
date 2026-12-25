"""Takes event ids from the queue and POSTs the events to their receivers."""
import json
import logging
import signal
from concurrent.futures import ThreadPoolExecutor

import httpx
from prometheus_client import start_http_server

from app import config, db, metrics, retry
from app.queue import Queue
from app.signing import sign

log = logging.getLogger("worker")


def deliver(client: httpx.Client, event: dict) -> tuple[int | None, str | None]:
    """Make one HTTP request. Returns (status code, error)."""
    body = json.dumps({"id": str(event["id"]), "type": event["type"], "data": event["payload"]}).encode()
    headers = {"Content-Type": "application/json", "X-Event-Id": str(event["id"]),
               "X-Signature": sign(event["secret"], body)}
    try:
        with metrics.DELIVERY_SECONDS.time():
            return client.post(event["url"], content=body, headers=headers).status_code, None
    except httpx.HTTPError as error:
        return None, type(error).__name__


def process(client: httpx.Client, queue: Queue, message: dict) -> None:
    event_id = message["Body"]
    with db.pool.connection() as conn:
        event = conn.execute(
            "SELECT e.*, p.url, p.secret FROM events e JOIN endpoints p ON p.id = e.endpoint_id WHERE e.id = %s",
            (event_id,)).fetchone()
    if event is None or event["status"] != "pending":
        queue.delete(message)  # duplicate message for an event that is already finished
        return

    status_code, error = deliver(client, event)
    ok = status_code is not None and 200 <= status_code < 300
    metrics.DELIVERIES.labels("success" if ok else "failure").inc()

    with db.pool.connection() as conn:
        conn.execute("INSERT INTO attempts (event_id, status_code, error) VALUES (%s, %s, %s)",
                     (event_id, status_code, error))
        attempts = conn.execute("SELECT count(*) AS n FROM attempts WHERE event_id = %s",
                                (event_id,)).fetchone()["n"]
        if ok:
            status = "delivered"
        elif retry.should_retry(status_code) and attempts < retry.MAX_ATTEMPTS:
            status = "pending"
        else:
            status = "dead"
        conn.execute("UPDATE events SET status = %s WHERE id = %s", (status, event_id))

    if status == "pending":
        # Keep the message; SQS shows it again after the backoff. The worker never sleeps.
        queue.delay(message, retry.backoff_seconds(attempts))
    else:
        queue.delete(message)
    log.info("event=%s status_code=%s error=%s -> %s (attempt %d)", event_id, status_code, error, status, attempts)


stopping = False


def request_stop(signum, _frame) -> None:
    """SIGTERM (what Kubernetes sends on `kubectl delete pod`): finish the current message, then exit."""
    global stopping
    stopping = True
    log.info("signal %s received, finishing the current message and exiting", signum)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    db.init()
    queue = Queue()
    start_http_server(9101)
    with httpx.Client(timeout=config.DELIVERY_TIMEOUT_SECONDS) as client:
        with ThreadPoolExecutor(config.WORKER_CONCURRENCY) as pool:
            def handle(message: dict) -> None:
                if stopping:
                    queue.delay(message, 0)  # not started: let another worker take it right away
                    return
                try:
                    process(client, queue, message)
                except Exception:
                    # Not deleted, so SQS shows the message again after its visibility timeout.
                    log.exception("could not process message")

            while not stopping:
                # Waiting for the receiver is most of the time, so handle one received batch concurrently.
                # Leaving the loop waits for in-flight messages (graceful shutdown).
                list(pool.map(handle, queue.receive()))
    log.info("worker stopped cleanly")


if __name__ == "__main__":
    main()
