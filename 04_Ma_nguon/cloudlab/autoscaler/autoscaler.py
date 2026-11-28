#!/usr/bin/env python3
"""Autoscaler: co giãn máy ảo theo CPU trung bình của nhóm, điều khiển IaaS qua API.

Mỗi chu kỳ:
  1. Đồng bộ upstream Nginx với danh sách máy ĐÃ SẴN SÀNG (máy chưa sẵn sàng không nhận tải).
  2. Nếu đang có máy chưa sẵn sàng thì bỏ qua chu kỳ (mỗi lúc chỉ một thao tác).
  3. Hỏi Prometheus: CPU trung bình nhóm + số target UP; dữ liệu thiếu thì không quyết định.
  4. decide(): so với ngưỡng, cooldown, min/max, số chu kỳ xác nhận.
  5. Scale out: tạo máy -> chờ chạy + /health -> thêm vào Nginx.
     Scale in : rút khỏi Nginx -> chờ rút tải -> xoá máy qua API.
"""
from __future__ import annotations

import argparse
import logging
import os
import time
from dataclasses import dataclass

import requests

from backends import MockBackend, OpenNebulaBackend, OpenStackBackend, opennebula_from_env
from lb import LoadBalancer

log = logging.getLogger("autoscaler")


# ----------------------------------------------------------------------------
# Cấu hình và quyết định (hàm thuần => dễ kiểm thử)
# ----------------------------------------------------------------------------
@dataclass
class Config:
    scale_out_threshold: float = 80.0   # >= ngưỡng => thêm 1 máy        (theo ví dụ của đề)
    scale_in_threshold: float = 20.0    # <= ngưỡng => bớt 1 máy         (theo ví dụ của đề)
    min_instances: int = 1
    max_instances: int = 2              # GIẢ ĐỊNH: giới hạn theo RAM laptop
    cooldown_seconds: int = 120         # GIẢ ĐỊNH
    breach_samples: int = 2             # GIẢ ĐỊNH: số chu kỳ liên tiếp vượt ngưỡng
    interval_seconds: int = 15
    ready_timeout: int = 240            # chờ máy mới chạy + health tối đa bấy nhiêu giây
    drain_seconds: int = 5              # chờ sau khi rút khỏi Nginx rồi mới xoá
    health_port: int = 8080
    health_path: str = "/health"
    job: str = "quiz-vms"


@dataclass
class State:
    last_action_ts: float = float("-inf")
    out_breaches: int = 0
    in_breaches: int = 0


def decide(cpu: float | None, count: int, cfg: Config, st: State, now: float) -> str | None:
    """Trả về 'out', 'in' hoặc None. Cập nhật bộ đếm vi phạm trong st."""
    if cpu is None:
        st.out_breaches = st.in_breaches = 0
        return None
    st.out_breaches = st.out_breaches + 1 if cpu >= cfg.scale_out_threshold else 0
    st.in_breaches = st.in_breaches + 1 if cpu <= cfg.scale_in_threshold else 0
    if now - st.last_action_ts < cfg.cooldown_seconds:
        return None
    if st.out_breaches >= cfg.breach_samples and count < cfg.max_instances:
        return "out"
    if st.in_breaches >= cfg.breach_samples and count > cfg.min_instances:
        return "in"
    return None


# ----------------------------------------------------------------------------
# Prometheus
# ----------------------------------------------------------------------------
CPU_QUERY = '100 - (avg(rate(node_cpu_seconds_total{{mode="idle",job="{job}"}}[1m])) * 100)'
UP_QUERY = 'count(up{{job="{job}"}} == 1)'


def query_scalar(prom_url: str, expr: str, timeout: int = 5) -> float | None:
    r = requests.get(f"{prom_url}/api/v1/query", params={"query": expr}, timeout=timeout)
    r.raise_for_status()
    result = r.json()["data"]["result"]
    if not result:
        return None
    val = float(result[0]["value"][1])
    return None if val != val else val   # NaN => None


def read_metrics(prom_url: str, job: str, ready_count: int) -> float | None:
    """CPU trung bình nhóm, hoặc None nếu dữ liệu không đủ tin cậy (số target UP khác số máy sẵn sàng)."""
    up = query_scalar(prom_url, UP_QUERY.format(job=job))
    if up is None or int(up) != ready_count:
        log.warning("Số target UP (%s) khác số máy sẵn sàng (%d): bỏ qua chu kỳ", up, ready_count)
        return None
    return query_scalar(prom_url, CPU_QUERY.format(job=job))


# ----------------------------------------------------------------------------
# Chờ máy sẵn sàng
# ----------------------------------------------------------------------------
def http_health(ip: str, port: int, path: str, timeout: int = 3) -> bool:
    try:
        return requests.get(f"http://{ip}:{port}{path}", timeout=timeout).status_code == 200
    except requests.RequestException:
        return False


def wait_ready(backend, inst, cfg: Config, health=http_health, sleep=time.sleep, clock=time.monotonic, poll: float = 3.0):
    """Chờ IaaS báo máy chạy, có IP, và /health trả 200. Trả về Instance hoặc None nếu quá hạn."""
    deadline = clock() + cfg.ready_timeout
    while clock() < deadline:
        cur = backend.get_instance(inst.id)
        if cur is None:
            log.error("Máy %s biến mất khi đang chờ", inst.name)
            return None
        if cur.running and cur.ip and health(cur.ip, cfg.health_port, cfg.health_path):
            return cur
        sleep(poll)
    return None


# ----------------------------------------------------------------------------
# Một chu kỳ điều khiển
# ----------------------------------------------------------------------------
def step(backend, cfg: Config, st: State, now: float, lb: LoadBalancer, metrics_fn,
         health=http_health, sleep=time.sleep) -> str | None:
    instances = backend.list_instances()
    ready = [i for i in instances if i.running and i.ip]
    lb.apply([i.ip for i in ready])                       # (1) Nginx luôn khớp với máy sẵn sàng

    if len(ready) != len(instances):                      # (2) có máy đang khởi tạo / đang xoá
        log.info("Có máy chưa sẵn sàng (%d/%d), bỏ qua chu kỳ", len(ready), len(instances))
        return None

    cpu = metrics_fn(len(ready))                          # (3)
    action = decide(cpu, len(ready), cfg, st, now)        # (4)
    if action is None:
        return None

    st.last_action_ts = now
    st.out_breaches = st.in_breaches = 0
    if action == "out":                                   # (5)
        inst = backend.create_instance()
        log.info("SCALE OUT cpu=%.1f%% -> tạo %s (%d -> %d)", cpu, inst.name, len(ready), len(ready) + 1)
        done = wait_ready(backend, inst, cfg, health, sleep)
        if done is None:
            log.error("Máy %s không sẵn sàng sau %ds, KHÔNG thêm vào Nginx (cần kiểm tra thủ công)", inst.name, cfg.ready_timeout)
            return "out-failed"
        lb.apply([i.ip for i in ready] + [done.ip])
        log.info("Máy %s đã sẵn sàng (%s) và nhận tải", done.name, done.ip)
        return "out"
    victim = sorted(ready, key=lambda i: (i.created, i.name))[-1]    # xoá máy mới nhất
    log.info("SCALE IN  cpu=%.1f%% -> rút %s khỏi Nginx rồi xoá (%d -> %d)", cpu, victim.name, len(ready), len(ready) - 1)
    lb.apply([i.ip for i in ready if i.id != victim.id])
    sleep(cfg.drain_seconds)
    backend.delete_instance(victim)
    return "in"


def build_backend(kind: str):
    if kind == "opennebula":
        return opennebula_from_env()
    if kind == "openstack":
        return OpenStackBackend()
    return MockBackend(initial=1)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--backend", choices=["opennebula", "openstack", "mock"], default="opennebula")
    p.add_argument("--prometheus", default="http://localhost:9090")
    p.add_argument("--out", type=float, default=80.0, help="ngưỡng scale out (%% CPU)")
    p.add_argument("--in-threshold", type=float, default=20.0, help="ngưỡng scale in (%% CPU)")
    p.add_argument("--min", type=int, default=1)
    p.add_argument("--max", type=int, default=2)
    p.add_argument("--cooldown", type=int, default=120)
    p.add_argument("--interval", type=int, default=15)
    p.add_argument("--ready-timeout", type=int, default=240, help="chờ máy mới chạy + /health tối đa (giây)")
    p.add_argument("--lb-conf", help="file upstream của Nginx để cập nhật")
    p.add_argument("--lb-test", default=None, help="lệnh kiểm tra cấu hình, ví dụ 'nginx -t'")
    p.add_argument("--lb-reload", default=None, help="lệnh reload, ví dụ 'nginx -s reload'")
    a = p.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = Config(a.out, a.in_threshold, a.min, a.max, a.cooldown, interval_seconds=a.interval, ready_timeout=a.ready_timeout)
    backend, st = build_backend(a.backend), State()
    lb = LoadBalancer(a.lb_conf, a.lb_test, a.lb_reload)
    log.info("Khởi động: out>=%.0f%% in<=%.0f%% min=%d max=%d cooldown=%ds backend=%s",
             cfg.scale_out_threshold, cfg.scale_in_threshold, cfg.min_instances, cfg.max_instances, cfg.cooldown_seconds, a.backend)
    metrics = lambda n: read_metrics(a.prometheus, cfg.job, n)
    while True:
        try:
            step(backend, cfg, st, time.time(), lb, metrics)
        except Exception:
            log.exception("Lỗi chu kỳ, thử lại sau")
        time.sleep(cfg.interval_seconds)


if __name__ == "__main__":
    main()
