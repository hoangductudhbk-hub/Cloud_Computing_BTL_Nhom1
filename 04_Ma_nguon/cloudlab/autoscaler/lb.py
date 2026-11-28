"""Cập nhật upstream của Nginx một cách an toàn: ghi file -> kiểm tra cấu hình -> reload.
Nếu kiểm tra cấu hình thất bại thì khôi phục file cũ và KHÔNG reload (Nginx cũ vẫn phục vụ bình thường).
"""
from __future__ import annotations

import logging
import os
import subprocess

log = logging.getLogger("autoscaler.lb")


def render_upstream(ips: list[str], port: int = 8080, name: str = "quiz_backend") -> str:
    servers = "\n".join(f"    server {ip}:{port};" for ip in sorted(i for i in ips if i))
    if not servers:
        servers = "    server 127.0.0.1:65535;  # chưa có máy nào sẵn sàng"
    return f"upstream {name} {{\n{servers}\n}}\n"


class LoadBalancer:
    def __init__(self, conf_path: str | None, test_cmd: str | None = None, reload_cmd: str | None = None, port: int = 8080):
        self.conf_path, self.test_cmd, self.reload_cmd, self.port = conf_path, test_cmd, reload_cmd, port

    def _run(self, cmd: str) -> bool:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
        if r.returncode != 0:
            log.error("Lệnh '%s' lỗi (%d): %s", cmd, r.returncode, (r.stderr or r.stdout).strip())
        return r.returncode == 0

    def apply(self, ips: list[str]) -> bool:
        """Trả về True nếu cấu hình ĐÃ ĐỔI và được áp dụng thành công; False nếu không đổi hoặc bị hoàn tác."""
        if not self.conf_path:
            return False
        new = render_upstream(ips, self.port)
        old = None
        if os.path.exists(self.conf_path):
            with open(self.conf_path, encoding="utf-8") as f:
                old = f.read()
        if old == new:
            return False
        tmp = self.conf_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(new)
        os.replace(tmp, self.conf_path)            # ghi nguyên tử
        if self.test_cmd and not self._run(self.test_cmd):
            self._restore(old)
            return False
        if self.reload_cmd and not self._run(self.reload_cmd):
            self._restore(old)
            return False
        return True

    def _restore(self, old: str | None) -> None:
        log.error("Hoàn tác cấu hình upstream về bản trước")
        if old is None:
            os.remove(self.conf_path)
        else:
            with open(self.conf_path, "w", encoding="utf-8") as f:
                f.write(old)
