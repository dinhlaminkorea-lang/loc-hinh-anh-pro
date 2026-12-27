#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if ! python3 -c "import fastapi, uvicorn, PIL, pillow_heif, av, google.genai" >/dev/null 2>&1; then
  echo "Đang cài đặt thư viện cần thiết cho Lọc Hình Ảnh Pro..."
  python3 -m pip install -r requirements.txt
fi

echo "Đang khởi động Lọc Hình Ảnh Pro tại http://127.0.0.1:8765 ..."
exec python3 app.py --host 127.0.0.1 --port 8765 --open-browser
