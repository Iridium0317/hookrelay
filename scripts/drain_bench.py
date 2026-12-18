"""M5: delivery throughput with 1, 2, 4 workers (docker compose).

Queue N events with no worker running, then start W workers and measure how fast the backlog drains:
events/s = N / (time of last delivery - time of first delivery), from the attempts table.
Usage: python scripts/drain_bench.py [N] [REPEATS] [WORKERS...]
"""
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

N = int(sys.argv[1]) if len(sys.argv) > 1 else 1200
REPEATS = int(sys.argv[2]) if len(sys.argv) > 2 else 3
WORKERS = [int(w) for w in sys.argv[3:]] or [1, 2, 4]
API = "http://localhost:8000"


def sh(*args: str) -> str:
    return subprocess.run(args, capture_output=True, text=True, check=True).stdout.strip()


def stop_workers() -> None:
    subprocess.run(["docker", "compose", "rm", "-sf", "worker"], capture_output=True)


def sql(query: str) -> str:
    return sh("docker", "compose", "exec", "-T", "postgres", "psql", "-U", "postgres", "-d", "hookrelay", "-Atc", query)


def run(workers: int) -> float:
    stop_workers()
    sql("TRUNCATE endpoints, events, attempts, outbox CASCADE")
    endpoint = httpx.post(f"{API}/v1/endpoints", json={"url": "http://receiver:9999/hook", "secret": "x"}).json()["id"]

    def send(i):
        httpx.post(f"{API}/v1/events", timeout=30, json={"endpoint_id": endpoint, "type": "t", "payload": {"i": i}})

    with ThreadPoolExecutor(16) as pool:
        list(pool.map(send, range(N)))
    while sql("SELECT count(*) FROM outbox") != "0":  # wait until the relay moved everything to the queue
        time.sleep(0.5)
    sh("docker", "compose", "up", "-d", "--scale", f"worker={workers}", "worker")
    while sql("SELECT count(*) FROM events WHERE status = 'delivered'") != str(N):
        time.sleep(1)
    seconds = float(sql("SELECT EXTRACT(EPOCH FROM max(created_at) - min(created_at)) FROM attempts"))
    return N / seconds


if __name__ == "__main__":
    for w in WORKERS:
        rates = []
        for rep in range(REPEATS):
            rates.append(run(w))
            print(f"workers={w} run={rep + 1} events/s={rates[-1]:.1f}", flush=True)
        print(f"workers={w} mean={sum(rates) / len(rates):.1f} events/s", flush=True)
    stop_workers()
