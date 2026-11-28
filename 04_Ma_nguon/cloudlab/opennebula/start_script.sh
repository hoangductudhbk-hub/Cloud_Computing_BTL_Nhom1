#!/bin/bash
# START_SCRIPT của one-context: chạy tự động khi máy ảo khởi động (yêu cầu 2a, không cần ai SSH vào).
# - Chạy lại nhiều lần vẫn an toàn (có cờ hoàn tất).
# - Ghi log vào /var/log/quiz-bootstrap.log để biết bước nào lỗi.
# - Biến cần có từ CONTEXT của template: CONTROLLER_IP (máy chủ phát file app.py).
# GIẢ ĐỊNH cần kiểm tra trên image thật: biến CONTEXT được one-context xuất ra /var/run/one-context/one_env.
#
# QUIZ_DRYRUN=1: chỉ in các lệnh sẽ chạy (dùng để kiểm thử logic, không cài gì).

set -u
LOG="${QUIZ_LOG:-/var/log/quiz-bootstrap.log}"
DONE="${QUIZ_DONE:-/var/lib/quiz-bootstrap.done}"
DRY="${QUIZ_DRYRUN:-0}"

log()  { echo "$(date -Is 2>/dev/null) $*"; }
fail() { log "LỖI ở bước: $*"; exit 1; }
run()  { if [ "$DRY" = "1" ]; then echo "RUN: $*"; else "$@"; fi; }

[ "$DRY" = "1" ] || exec >>"$LOG" 2>&1
log "bắt đầu khởi tạo máy"

if [ -f "$DONE" ]; then log "đã khởi tạo trước đó, bỏ qua"; exit 0; fi

ENVFILE="${QUIZ_ENVFILE:-/var/run/one-context/one_env}"
[ -f "$ENVFILE" ] && . "$ENVFILE"
CONTROLLER_IP="${CONTROLLER_IP:-}"
[ -n "$CONTROLLER_IP" ] || fail "thiếu CONTROLLER_IP trong CONTEXT của template"
NE_VERSION="${NE_VERSION:-1.8.1}"
NE_URL="https://github.com/prometheus/node_exporter/releases/download/v${NE_VERSION}/node_exporter-${NE_VERSION}.linux-amd64.tar.gz"

# 1. Gói cần thiết (cần Internet: yêu cầu 1b)
run apt-get update -y                                        || fail "apt-get update (VM có ra Internet không?)"
run apt-get install -y python3-venv curl                     || fail "cài python3-venv/curl"

# 2. node_exporter: agent giám sát
run curl -fsSL -o /tmp/ne.tgz "$NE_URL"                      || fail "tải node_exporter"
run tar -xzf /tmp/ne.tgz -C /tmp                             || fail "giải nén node_exporter"
run install -m 0755 "/tmp/node_exporter-${NE_VERSION}.linux-amd64/node_exporter" /usr/local/bin/node_exporter || fail "cài node_exporter"

# 3. Ứng dụng
run mkdir -p /opt/quiz                                       || fail "tạo /opt/quiz"
run python3 -m venv /opt/quiz/venv                           || fail "tạo venv"
run /opt/quiz/venv/bin/pip install flask gunicorn            || fail "pip install"
run curl -fsSL -o /opt/quiz/app.py "http://${CONTROLLER_IP}:8000/app.py" || fail "tải app.py từ ${CONTROLLER_IP}:8000"

# 4. Dịch vụ systemd
unit() { # unit <tên> <nội dung>
  if [ "$DRY" = "1" ]; then echo "UNIT: $1"; else printf '%s\n' "$2" > "/etc/systemd/system/$1.service"; fi
}
unit node_exporter "[Unit]
Description=Prometheus Node Exporter
After=network-online.target
[Service]
User=nobody
ExecStart=/usr/local/bin/node_exporter --web.listen-address=:9100
Restart=always
[Install]
WantedBy=multi-user.target"
unit quiz "[Unit]
Description=Quiz web app
After=network-online.target
[Service]
WorkingDirectory=/opt/quiz
ExecStart=/opt/quiz/venv/bin/gunicorn -w 2 -b 0.0.0.0:8080 app:app
Restart=always
[Install]
WantedBy=multi-user.target"
run systemctl daemon-reload                                  || fail "daemon-reload"
run systemctl enable --now node_exporter quiz                || fail "bật dịch vụ"

# 5. Chỉ đánh dấu xong khi /health thật sự trả lời
if [ "$DRY" != "1" ]; then
  ok=0
  for _ in $(seq 1 30); do
    curl -fsS http://127.0.0.1:8080/health >/dev/null && curl -fsS http://127.0.0.1:9100/metrics >/dev/null && { ok=1; break; }
    sleep 2
  done
  [ "$ok" = "1" ] || fail "ứng dụng hoặc node_exporter không phản hồi sau khi bật"
  mkdir -p "$(dirname "$DONE")" && touch "$DONE"
fi
log "khởi tạo xong"
