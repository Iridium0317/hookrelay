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
- [x] M1 Retries with backoff and a dead state (`pytest -m m1`)
- [x] M2 Idempotency keys (`pytest -m m2`)
- [x] M3 Grafana dashboard and alerts
- [ ] M4 Kubernetes on kind
- [ ] M5 Load test results

## Monitoring (M3)

`docker compose up` also starts Grafana (http://localhost:3000, dashboard "HookRelay") and Prometheus with two alerts (`ops/alerts.yml`):

| Alert | Fires when |
|---|---|
| `HighDeliveryFailureRate` | more than 10% of delivery attempts fail, for 5 minutes |
| `DeliveryBacklog` | the oldest undelivered event has waited more than 2 minutes, for 2 minutes |

`hookrelay_oldest_pending_event_age_seconds` is computed from the database at scrape time. It is the backlog signal:
a queue can look short while one event has been stuck for an hour.

**Alert test:** `FAIL_RATE=0.5 docker compose up -d receiver`, then send about 4 events/s for 9 minutes
(`curl` in a loop). With 50% of calls failing, `HighDeliveryFailureRate` went from pending to firing after 5 minutes.

![HighDeliveryFailureRate firing](docs/alert-firing.png)
![Grafana dashboard during the test](docs/grafana-dashboard.png)

Set `FAIL_RATE` back with `docker compose up -d receiver` (default 0).

## Known limits

- There is no authentication, and the service will call any URL it is given, including internal ones. Do not expose it publicly.
- Secrets are stored in plain text.
