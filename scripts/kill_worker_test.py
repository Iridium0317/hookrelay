"""M4 experiment: send N events, delete one worker pod mid-run, report how many were delivered.

Needs: kind cluster "hookrelay" with k8s/hookrelay.yaml applied, and `kubectl port-forward svc/api 18001:8000`.
Usage: python scripts/kill_worker_test.py [N]
"""
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

N = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
API = "http://localhost:18001"
K = ["kubectl", "--context", "kind-hookrelay"]


def sql(query: str) -> str:
    out = subprocess.run(K + ["exec", "deploy/postgres", "--", "psql", "-U", "postgres", "-d", "hookrelay", "-Atc", query],
                         capture_output=True, text=True, check=True)
    return out.stdout.strip()


def main() -> None:
    sql("TRUNCATE endpoints, events, attempts, outbox CASCADE")
    client = httpx.Client(base_url=API, timeout=30)
    endpoint = client.post("/v1/endpoints", json={"url": "http://receiver:9999/hook", "secret": "demo"}).json()["id"]

    def send(i: int) -> int:
        return httpx.post(f"{API}/v1/events", timeout=30, json={"endpoint_id": endpoint, "type": "order.paid",
                                                                "payload": {"order": i}}).status_code

    start = time.time()
    with ThreadPoolExecutor(1) as bg, ThreadPoolExecutor(16) as pool:
        sending = bg.submit(lambda: list(pool.map(send, range(N))))
        while int(sql("SELECT count(*) FROM events WHERE status = 'delivered'")) < N * 0.3:
            time.sleep(0.3)  # wait until about 30% are delivered, then kill a worker mid-run
        delivered = sql("SELECT count(*) FROM events WHERE status = 'delivered'")
        victim = subprocess.run(K + ["get", "pods", "-l", "app=worker", "-o", "jsonpath={.items[0].metadata.name}"],
                                capture_output=True, text=True, check=True).stdout
        print(f"delivered before kill: {delivered} of {N}; deleting {victim}")
        logs = subprocess.Popen(K + ["logs", "-f", victim], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        subprocess.run(K + ["delete", "pod", victim, "--wait=false"], check=True)
        codes = sending.result()
    print(f"sent {N} events in {time.time() - start:.1f}s, accepted={codes.count(202)}")

    deadline = time.time() + 300
    while time.time() < deadline:
        counts = sql("SELECT status, count(*) FROM events GROUP BY status ORDER BY status")
        if "pending" not in counts:
            break
        time.sleep(2)
    try:
        tail = logs.communicate(timeout=40)[0].strip().splitlines()[-3:]
    except subprocess.TimeoutExpired:
        logs.kill()
        tail = ["(no logs)"]
    print("last log lines of the killed worker:\n  " + "\n  ".join(tail))
    print("final status counts (status|count):\n" + sql("SELECT status || '|' || count(*) FROM events GROUP BY status"))
    print("attempts total:", sql("SELECT count(*) FROM attempts"))
    print("events with more than one attempt:", sql(
        "SELECT count(*) FROM (SELECT event_id FROM attempts GROUP BY event_id HAVING count(*) > 1) t"))
    print("elapsed since send finished: %.1fs" % (time.time() - start))


if __name__ == "__main__":
    main()
