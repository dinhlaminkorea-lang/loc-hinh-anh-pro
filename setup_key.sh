#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if ! python3 -c "import google.genai" >/dev/null 2>&1; then
  echo "Đang cài đặt thư viện cần thiết cho Lọc Hình Ảnh Pro..."
  python3 -m pip install -r requirements.txt
fi

exec python3 setup_key.py "$@"
