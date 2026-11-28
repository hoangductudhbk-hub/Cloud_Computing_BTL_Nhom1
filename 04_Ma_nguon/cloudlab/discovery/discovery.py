#!/usr/bin/env python3
"""Discovery: hỏi API IaaS danh sách máy ảo, ghi file targets.json cho Prometheus (file_sd_configs).

Vì script đọc TOÀN BỘ máy thuộc nhóm trong IaaS nên máy tạo bằng giao diện web, bằng API, hay do autoscaler
tạo đều tự được giám sát (yêu cầu 2b). Khi API lỗi: giữ nguyên file cũ, ghi log, thử lại chu kỳ sau.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "autoscaler"))
from backends import MockBackend, OpenNebulaBackend, OpenStackBackend, opennebula_from_env  # noqa: E402

log = logging.getLogger("discovery")


def build_targets(instances, port: int = 9100) -> list[dict]:
    """Chỉ đưa vào máy ĐÃ chạy và có IP; mỗi máy kèm nhãn để biết là máy nào."""
    return [
        {"targets": [f"{i.ip}:{port}"], "labels": {"vm_id": str(i.id), "vm_name": i.name}}
        for i in instances if i.running and i.ip
    ]


def write_atomic(path: str, data: list[dict]) -> bool:
    """Ghi tạm rồi thay thế để Prometheus không bao giờ đọc phải file dở dang. True nếu nội dung có đổi."""
    text = json.dumps(data, indent=2, sort_keys=True)
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return False
    except FileNotFoundError:
        pass
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)
    return True


def sync_once(backend, out: str, port: int = 9100) -> bool | None:
    """Trả về True nếu file đổi, False nếu không đổi, None nếu API lỗi (giữ file cũ)."""
    try:
        instances = backend.list_instances()
    except Exception as e:  # lỗi mạng/xác thực: KHÔNG xoá target cũ
        log.error("API IaaS lỗi (%s): giữ nguyên %s", e, out)
        return None
    changed = write_atomic(out, build_targets(instances, port))
    if changed:
        log.info("Cập nhật %s: %d target", out, len(build_targets(instances, port)))
    return changed


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--backend", choices=["opennebula", "openstack", "mock"], default="opennebula")
    p.add_argument("--out", default="targets.json")
    p.add_argument("--port", type=int, default=9100, help="cổng Node Exporter")
    p.add_argument("--interval", type=int, default=10)
    p.add_argument("--once", action="store_true")
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    backend = {"opennebula": opennebula_from_env, "openstack": OpenStackBackend, "mock": lambda: MockBackend(1)}[a.backend]()
    while True:
        sync_once(backend, a.out, a.port)
        if a.once:
            return
        time.sleep(a.interval)


if __name__ == "__main__":
    main()
