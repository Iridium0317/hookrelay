"""A fake customer server for demos. FAIL_RATE=0.3 makes about 30% of calls return 500."""
import os
import random
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FAIL_RATE = float(os.getenv("FAIL_RATE", "0"))
DELAY_SECONDS = float(os.getenv("DELAY_SECONDS", "0"))  # simulate a slow customer server


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        time.sleep(DELAY_SECONDS)
        self.send_response(500 if random.random() < FAIL_RATE else 200)
        self.end_headers()


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 9999), Handler).serve_forever()
