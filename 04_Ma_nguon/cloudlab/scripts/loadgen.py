#!/usr/bin/env python3
"""Công cụ tạo tải thay thế JMeter (dùng để thử cục bộ, kiểm chứng logic).
Khi demo thật với thầy: dùng JMeter (jmeter/quiz-load.jmx).

Ví dụ: loadgen.py --url http://127.0.0.1:8080 --threads 8 --duration 60 --burn-ms 60
"""
import argparse
import threading
import time

import requests


def worker(url, burn_ms, stop_at, counters):
    s = requests.Session()
    while time.time() < stop_at:
        try:
            s.get(f"{url}/api/burn", params={"ms": burn_ms}, timeout=10)
            counters["ok"] += 1
        except Exception:
            counters["err"] += 1


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--url", default="http://127.0.0.1:8080")
    p.add_argument("--threads", type=int, default=8)
    p.add_argument("--duration", type=int, default=60)
    p.add_argument("--burn-ms", type=int, default=60)
    a = p.parse_args()
    counters = {"ok": 0, "err": 0}
    stop_at = time.time() + a.duration
    ts = [threading.Thread(target=worker, args=(a.url, a.burn_ms, stop_at, counters)) for _ in range(a.threads)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    print(f"xong: {counters['ok']} yêu cầu thành công, {counters['err']} lỗi")


if __name__ == "__main__":
    main()
