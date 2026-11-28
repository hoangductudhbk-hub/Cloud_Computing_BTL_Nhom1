#!/usr/bin/env bash
# Chạy toàn bộ kiểm tra tự động. Dùng khi nghi có lỗi: so kết quả với dòng "Kiểm tra" trong docs/NHAT_KY_THAY_DOI.md
set -u
cd "$(dirname "$0")/.."
echo "== cú pháp Python"; python3 -m compileall -q app autoscaler discovery opennebula simulation && echo OK
echo "== cú pháp script bash"; bash -n opennebula/start_script.sh && echo OK
echo "== test tự động"; python3 -m pytest -q
