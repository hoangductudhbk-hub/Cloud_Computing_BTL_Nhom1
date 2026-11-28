#!/usr/bin/env bash
# Đóng gói bản NỘP cho thầy: loại nhật ký nội bộ, cache, kết quả chạy thử.
set -eu
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-$ROOT/../cloudlab_nop.zip}"
cd "$ROOT/.."
rm -f "$OUT"
zip -qr "$OUT" "$(basename "$ROOT")" \
  -x '*/docs/NHAT_KY_THAY_DOI.md' '*/docs/TIEN_DO_TRIEN_KHAI.md' '*/docs/THONG_TIN_DANG_NHAP_NOI_BO.md' '*/__pycache__/*' '*/.pytest_cache/*' '*.pyc'
echo "đã tạo $OUT (không có nhật ký nội bộ)"
