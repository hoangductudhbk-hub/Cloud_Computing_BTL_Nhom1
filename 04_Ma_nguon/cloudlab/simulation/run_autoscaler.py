"""Chạy autoscaler THẬT (cùng mã với bản dùng cho OpenNebula) trên IaaS giả lập cục bộ."""
import logging
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "autoscaler"))
from autoscaler import Config, State, read_metrics, step  # noqa: E402
from lb import LoadBalancer  # noqa: E402
from local_backend import LocalProcessBackend  # noqa: E402

wd = sys.argv[1]
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
cfg = Config(cooldown_seconds=25, breach_samples=2, min_instances=1, max_instances=2, interval_seconds=4,
             ready_timeout=60, drain_seconds=3)
backend = LocalProcessBackend(os.path.join(wd, "iaas.json"), boot_delay=4)
ng = f"nginx -c {wd}/nginx.conf -p {wd}"
lb = LoadBalancer(os.path.join(wd, "upstream.conf"), test_cmd=f"{ng} -t", reload_cmd=f"{ng} -s reload")
st = State()
metrics = lambda n: read_metrics("http://127.0.0.1:19091", cfg.job, n)
while True:
    try:
        step(backend, cfg, st, time.time(), lb, metrics)
    except Exception:
        logging.exception("lỗi chu kỳ")
    time.sleep(cfg.interval_seconds)
