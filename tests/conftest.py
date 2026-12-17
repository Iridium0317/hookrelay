"""Tests use a real PostgreSQL database and an in-process SQS emulator (moto)."""
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.environ.setdefault("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/hookrelay_test")
os.environ.update(AWS_ACCESS_KEY_ID="test", AWS_SECRET_ACCESS_KEY="test", RETRY_BASE_SECONDS="0")
os.environ.pop("SQS_ENDPOINT_URL", None)

import httpx
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

from app import db
from app.api import app
from app.queue import Queue
from app.relay import relay_once
from app.worker import process

if not os.environ["DATABASE_URL"].rsplit("/", 1)[-1].endswith("_test"):
    raise RuntimeError("tests empty the tables: use a database whose name ends in _test")


class Receiver:
    """A local HTTP server that replies with `replies` in order, then 200."""

    def __init__(self):
        self.replies, self.requests = [], []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                outer.requests.append((dict(self.headers), body))
                self.send_response(outer.replies.pop(0) if outer.replies else 200)
                self.end_headers()

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/hook"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def receiver():
    r = Receiver()
    yield r
    r.server.shutdown()
    r.server.server_close()


@pytest.fixture(scope="session")
def api():
    with TestClient(app) as client:
        yield client


@pytest.fixture(autouse=True)
def clean_tables(api):
    with db.pool.connection() as conn:
        conn.execute("TRUNCATE endpoints, events, attempts, outbox CASCADE")


@pytest.fixture
def queue():
    with mock_aws():
        yield Queue()


@pytest.fixture
def endpoint_id(api, receiver):
    return api.post("/v1/endpoints", json={"url": receiver.url, "secret": "s3cret"}).json()["id"]


@pytest.fixture
def run_until_idle(queue):
    """Relay and process messages until the queue is empty."""
    def run(max_rounds=20):
        relay_once(queue)
        with httpx.Client(timeout=2, trust_env=False) as client:
            for _ in range(max_rounds):
                messages = queue.receive(wait_seconds=0)
                if not messages:
                    return
                for message in messages:
                    process(client, queue, message)
        raise AssertionError("queue never became empty")
    return run
