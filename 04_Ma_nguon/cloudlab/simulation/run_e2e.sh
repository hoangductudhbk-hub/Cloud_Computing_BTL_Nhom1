#!/usr/bin/env bash
# Thử cả chuỗi cục bộ: IaaS giả lập -> discovery -> Prometheus thật -> autoscaler -> Nginx thật <- tải.
# KHÔNG thay cho demo OpenNebula thật. Kết quả ghi ở $WD/*.log
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WD=${WD:-/tmp/e2e2}
PROM=${PROMETHEUS_BIN:-/home/claude/dl/prometheus-2.53.0.linux-amd64/prometheus}
pkill -f "nginx -c $WD" 2>/dev/null; pkill -f run_autoscaler.py; pkill -f run_discovery.py; pkill -f "prometheus --config.file=$WD" 2>/dev/null
rm -rf "$WD"; mkdir -p "$WD/logs"; cd "$WD"
cat > nginx.conf <<NG
pid $WD/nginx.pid;
error_log $WD/logs/nginx_error.log;
events { worker_connections 256; }
http {
  log_format m "\$upstream_addr \$status";
  access_log $WD/logs/access.log m;
  include $WD/upstream.conf;
  server { listen 127.0.0.1:8088; location / { proxy_pass http://quiz_backend; } }
}
NG
echo "upstream quiz_backend { server 127.0.0.1:65535; }" > upstream.conf
cat > prom.yml <<PM
global: {scrape_interval: 2s}
scrape_configs:
  - job_name: quiz-vms
    file_sd_configs:
      - files: ['$WD/targets.json']
        refresh_interval: 2s
PM
echo "[]" > targets.json
cd "$ROOT"
"$PROM" --config.file="$WD/prom.yml" --storage.tsdb.path="$WD/tsdb" --web.listen-address=127.0.0.1:19091 >"$WD/logs/prom.log" 2>&1 &
python3 - <<PY
import sys; sys.path.insert(0, "$ROOT/simulation")
from local_backend import LocalProcessBackend
LocalProcessBackend("$WD/iaas.json").create_instance()
print("đã tạo VM đầu tiên")
PY
python3 simulation/run_discovery.py "$WD" >"$WD/logs/discovery.log" 2>&1 &
nginx -c "$WD/nginx.conf" -p "$WD" 2>>"$WD/logs/nginx_start.log"
sleep 12
python3 simulation/run_autoscaler.py "$WD" >"$WD/logs/autoscaler.log" 2>&1 &
sleep 10
echo "== TẢI vào Nginx 127.0.0.1:8088 trong 70s"
python3 scripts/loadgen.py --url http://127.0.0.1:8088 --threads 10 --duration 70 --burn-ms 100
echo "== ngừng tải, chờ scale in"
for i in $(seq 1 24); do sleep 5; grep -q "SCALE IN" "$WD/logs/autoscaler.log" && break; done
sleep 8
echo "== Đếm request theo máy (access log của Nginx)"
awk '{print $1}' "$WD/logs/access.log" | sort | uniq -c | sort -rn
pkill -f run_autoscaler.py; pkill -f run_discovery.py
python3 - <<PY
import sys; sys.path.insert(0, "$ROOT/simulation")
from local_backend import LocalProcessBackend
LocalProcessBackend("$WD/iaas.json").destroy_all()
PY
nginx -c "$WD/nginx.conf" -p "$WD" -s stop; pkill -f "prometheus --config.file=$WD"
echo "== xong. Log: $WD/logs"
