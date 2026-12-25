# HookRelay

> **About this repo:** this project started from a provided template (the API, the outbox and relay, a basic worker, the
> demo receiver, and a first set of tests). The outbox and relay come from that template. My work is milestones M1-M5,
> one pull request each: retries with backoff (M1), idempotency keys (M2), monitoring and alerts (M3), Kubernetes and
> graceful shutdown (M4), and load tests with a concurrency change in the worker (M5).

A webhook delivery service: it accepts events over HTTP, saves them, and POSTs them to the customer's URL.

```
client -> API -> PostgreSQL (event + outbox, one transaction)
                     |
                   relay -> SQS -> worker -> customer URL
```

- **No lost events:** the API saves the event and an outbox row in one transaction. A relay moves outbox rows to SQS.
- **At-least-once:** a crash at the wrong moment can send an event twice. Receivers can drop repeats by `X-Event-Id`.
- **Signed requests:** `X-Signature` is an HMAC-SHA256 of the body.

## Run

```bash
docker compose up --build
curl localhost:8000/v1/endpoints -H 'content-type: application/json' \
  -d '{"url":"http://receiver:9999/hook","secret":"demo"}'
curl localhost:8000/v1/events -H 'content-type: application/json' \
  -d '{"endpoint_id":"<id from above>","type":"order.paid","payload":{"order":1}}'
curl localhost:8000/v1/events/<event id>
```

API docs: http://localhost:8000/docs. Prometheus: http://localhost:9090.

## Test

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
docker compose up -d postgres
docker compose exec postgres createdb -U postgres hookrelay_test
pytest
```

## Status

- [x] Save, queue, deliver, sign
- [ ] M1 Retries with backoff and a dead state (`pytest -m m1`)
- [ ] M2 Idempotency keys (`pytest -m m2`)
- [ ] M3 Grafana dashboard and alerts
- [ ] M4 Kubernetes on kind
- [ ] M5 Load test results

## Known limits

- A failed delivery is not retried yet (M1).
- There is no authentication, and the service will call any URL it is given, including internal ones. Do not expose it publicly.
- Secrets are stored in plain text.
