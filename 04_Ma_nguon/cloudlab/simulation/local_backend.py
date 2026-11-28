"""IaaS GIẢ LẬP chạy cục bộ để thử CẢ CHUỖI (không phải OpenNebula, không có KVM).

"Máy ảo" = một node_exporter + một ứng dụng gunicorn cùng bind vào địa chỉ 127.0.0.N (cổng 9100 và 8080).
Trạng thái "IaaS" lưu trong một file JSON để autoscaler và discovery (2 tiến trình riêng) cùng thấy.
Máy chỉ được coi là `running` sau boot_delay giây (mô phỏng thời gian khởi động).
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "autoscaler"))
from backends import Instance  # noqa: E402

APP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app")
NODE_EXPORTER = os.environ.get("NODE_EXPORTER_BIN", "/home/claude/dl/node_exporter-1.8.1.linux-amd64/node_exporter")


class LocalProcessBackend:
    def __init__(self, state_file: str, boot_delay: float = 4.0, prefix: str = "quiz-web-", workers: int = 2):
        self.state_file, self.boot_delay, self.prefix, self.workers = state_file, boot_delay, prefix, workers
        if not os.path.exists(state_file):
            self._save({"next": 1, "vms": {}})

    def _load(self):
        with open(self.state_file, encoding="utf-8") as f:
            return json.load(f)

    def _save(self, st):
        tmp = self.state_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(st, f)
        os.replace(tmp, self.state_file)

    @staticmethod
    def _alive(pid: int) -> bool:
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False

    def _inst(self, vid, vm) -> Instance:
        up = time.time() - vm["started"] >= self.boot_delay and all(self._alive(p) for p in vm["pids"])
        return Instance(id=str(vid), name=vm["name"], ip=vm["ip"], running=up, created=vm["started"])

    def list_instances(self):
        st = self._load()
        return sorted((self._inst(k, v) for k, v in st["vms"].items()), key=lambda i: (i.created, i.name))

    def get_instance(self, inst_id):
        vm = self._load()["vms"].get(str(inst_id))
        return self._inst(inst_id, vm) if vm else None

    def create_instance(self):
        st = self._load()
        n = st["next"]
        st["next"] = n + 1
        ip = f"127.0.0.{10 + n}"
        pids = []
        pids.append(subprocess.Popen([NODE_EXPORTER, f"--web.listen-address={ip}:9100"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True).pid)
        pids.append(subprocess.Popen([sys.executable, "-m", "gunicorn", "-w", str(self.workers), "-b", f"{ip}:8080", "app:app"],
                                     cwd=APP_DIR, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True).pid)
        st["vms"][str(n)] = {"name": f"{self.prefix}{n}", "ip": ip, "pids": pids, "started": time.time()}
        self._save(st)
        return self._inst(n, st["vms"][str(n)])

    def delete_instance(self, inst):
        st = self._load()
        vm = st["vms"].pop(str(inst.id), None)
        if vm:
            for pid in vm["pids"]:
                try:
                    os.killpg(os.getpgid(pid), signal.SIGTERM)
                except OSError:
                    pass
        self._save(st)

    def destroy_all(self):
        for inst in self.list_instances():
            self.delete_instance(inst)
