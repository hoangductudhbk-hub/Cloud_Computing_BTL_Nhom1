"""Kiểm thử tích hợp với Prometheus THẬT: file_sd tự nhận máy mới và bỏ máy đã xoá (yêu cầu 2b)."""
import json
import os
import shutil
import subprocess
import time

import pytest
import requests

from backends import MockBackend
from discovery import sync_once

PROM = os.environ.get("PROMETHEUS_BIN", "/home/claude/dl/prometheus-2.53.0.linux-amd64/prometheus")
pytestmark = pytest.mark.skipif(not os.path.exists(PROM), reason="không có binary Prometheus")


def targets(url):
    try:   # Prometheus có thể chưa mở cổng ngay khi vừa khởi động
        r = requests.get(f"{url}/api/v1/targets", timeout=5).json()["data"]["activeTargets"]
    except requests.RequestException:
        return []
    return sorted(t["labels"]["instance"] for t in r if t["labels"]["job"] == "quiz-vms")


def wait_for(cond, timeout=25):
    end = time.time() + timeout
    while time.time() < end:
        v = cond()
        if v:
            return v
        time.sleep(0.5)
    return None


def test_prometheus_file_sd_follows_discovery(tmp_path):
    tj = tmp_path / "targets.json"
    cfg = tmp_path / "prom.yml"
    cfg.write_text(f"""global: {{scrape_interval: 1s}}
scrape_configs:
  - job_name: quiz-vms
    file_sd_configs:
      - files: ['{tj}']
        refresh_interval: 1s
""")
    be = MockBackend(1)
    sync_once(be, str(tj))
    port = 19090
    proc = subprocess.Popen([PROM, f"--config.file={cfg}", f"--storage.tsdb.path={tmp_path/'d'}",
                             f"--web.listen-address=127.0.0.1:{port}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    try:
        assert wait_for(lambda: targets(url) == ["10.0.0.11:9100"]), "Prometheus không nhận máy đầu tiên"
        be.create_instance()                                   # máy mới xuất hiện trong IaaS
        sync_once(be, str(tj))
        assert wait_for(lambda: targets(url) == ["10.0.0.11:9100", "10.0.0.12:9100"]), "máy mới không tự vào Prometheus"
        be.delete_instance(be.instances[-1])                   # xoá máy
        sync_once(be, str(tj))
        assert wait_for(lambda: targets(url) == ["10.0.0.11:9100"]), "máy đã xoá không bị loại"
    finally:
        proc.terminate()
        proc.wait(timeout=10)
