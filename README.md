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
- [x] M4 Kubernetes on kind
- [x] M5 Load test results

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

## Kubernetes on kind (M4)

```bash
kind create cluster --name hookrelay --config k8s/kind-config.yaml
docker build -t hookrelay:dev . && kind load docker-image hookrelay:dev --name hookrelay
kubectl --context kind-hookrelay apply -f k8s/hookrelay.yaml
```

`k8s/hookrelay.yaml` has Deployments for postgres, sqs (moto), receiver, api, relay and worker (2 replicas),
Services, a Secret (database URL, credentials) and a ConfigMap. The API has a liveness probe (`/healthz`, the process
is up) and a readiness probe (`/readyz`, the database answers). The worker probes its metrics port.
Postgres uses `emptyDir`, so data is lost if its pod restarts: demo only.

**Graceful shutdown:** the worker handles SIGTERM. It finishes the message in hand, returns messages it has
received but not started to the queue (visibility 0) and exits. `terminationGracePeriodSeconds` is 30.

**Experiment** (`scripts/kill_worker_test.py`, receiver delay 50 ms, 2 workers): send 1,000 events; when about 30%
are delivered, `kubectl delete pod` one worker.

| Run | Delivered before kill | Final delivered | Attempts | Events with >1 attempt |
|---|---|---|---|---|
| 1 | 300 | **1000 / 1000** | 1000 | 0 |
| 2 | 303 | **1000 / 1000** | 1000 | 0 |
| 3 | 302 | **1000 / 1000** | 1000 | 0 |

The killed worker's log shows `signal 15 received, finishing the current message and exiting`, then
`worker stopped cleanly`. Without graceful shutdown a killed worker would still lose nothing (the message
reappears after the 60 s visibility timeout), but that event would wait a minute and might be sent twice.
I did not measure that case.

## Load test (M5)

**Machine:** MacBook, Apple M2, 8 cores, macOS 27.0.1. Docker Desktop VM: 8 CPUs, 8 GB. Everything (k6, API, Postgres,
SQS emulator, workers, receiver) runs on this one machine, so the numbers are relative, not production capacity.
A separate local kind cluster was also running (about 45% of one core of background noise).

### API (k6)
```bash
DELAY_SECONDS=0.05 docker compose up -d --build postgres sqs api relay receiver   # no worker: API only
k6 run -e VUS=50 -e DURATION=30s scripts/api_load.js
```
50 virtual users, 30 s, `POST /v1/events`, 3 runs, every response was 202 (0 failed checks). One uvicorn process.

| Run | requests/s | p95 | avg |
|---|---|---|---|
| 1 (cold) | 756 | 131.8 ms | 65.8 ms |
| 2 | 919 | 97.6 ms | 54.2 ms |
| 3 | 985 | 88.7 ms | 50.6 ms |

### Delivery speed by worker count
```bash
python scripts/drain_bench.py 1200 3      # 1200 events, 3 repeats each for 1, 2, 4 workers
```
The receiver waits 50 ms per request (`DELAY_SECONDS=0.05`) like a real customer server. Events are queued with no worker
running, then W workers start; events/s = 1200 / (last delivery - first delivery). Mean of 3 runs.

| Workers | Before (1 message at a time) | After (10 at a time) |
|---|---|---|
| 1 | 12.3 events/s | 31.3 events/s |
| 2 | 20.2 events/s | 40.9 events/s |
| 4 | 26.8 events/s | 40.9 events/s |

Single runs (events/s). Before: 1 worker 12.2, 12.3, 12.2; 2 workers 20.6, 21.3, 18.7; 4 workers 27.6, 27.3, 25.4.
After: 1 worker 30.5, 31.9, 31.5; 2 workers 41.9, 39.9, 41.0; 4 workers 41.5, 42.7, 38.4.

**Bottleneck:** a worker handled one message at a time, and most of each message's ~80 ms was waiting for the receiver.
**Change (one):** `app/worker.py` now handles each received batch (up to 10 messages) with a thread pool
(`WORKER_CONCURRENCY`, default 10). One worker went from 12.3 to 31.3 events/s (2.5x).

### Why 4 workers were no faster than 2

The limit is the SQS emulator (moto), not HookRelay.

1. While 4 workers drained the queue, the `sqs` container sat at about 100% of one CPU. The workers, the receiver and
   Postgres were each below 10%.
2. In moto, `receive_message` takes time proportional to the queue length (it scans the queue; moto is one
   single-threaded Python process). One call for 10 messages: 41 ms with 100 messages in the queue, 255 ms with 500,
   392 ms with 1,200, 1,017 ms with 3,000. `delete_message` stays at about 3 ms.
3. Every worker's requests wait in line at that one process, so more workers do not help. With 4 workers the speed
   depends on how big the backlog is:

| Backlog at start | 4 workers, events/s (mean of 2 runs) |
|---|---|
| 100 | 118.0 |
| 300 | 70.6 |
| 1,200 | 42.3 |
| 3,000 | 16.6 |

So the "about 41 events/s" above is a limit of this test setup with a 1,200-event backlog, not of the service. Real
AWS SQS does not slow down like this, so I would not quote it as the capacity of HookRelay. I did not re-run the
benchmark against real SQS.

## Known limits

- There is no authentication, and the service will call any URL it is given, including internal ones. Do not expose it publicly.
- Secrets are stored in plain text.
