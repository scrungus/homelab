"""A single writer. Retry on partial scans and wait for local model startup."""
import json
import http.client
import time
from pathlib import Path

from notes import STATE, reconcile
from benchmark import benchmark

result = STATE / "benchmark-v1.json"
retry = 0
while True:
    if Path("/ready/initial").exists():
        try:
            health = http.client.HTTPConnection("127.0.0.1", 11436, timeout=5)
            try:
                health.request("GET", "/health")
                if health.getresponse().status != 200:
                    raise RuntimeError("metadata model loading")
            finally:
                health.close()
            status = reconcile()
            if (status["indexed"] and not status["failed"] and not result.exists()
                    and time.time() > retry):
                retry = time.time() + 3600
                scores = benchmark()
                temp = result.with_suffix(".tmp")
                temp.write_text(json.dumps(scores))
                temp.replace(result)
        except Exception as exc:
            print("reconciliation or benchmark failed", type(exc).__name__, flush=True)
    time.sleep(30)
