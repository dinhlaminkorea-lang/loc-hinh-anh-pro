#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if ! python3 -c "import fastapi, uvicorn, PIL, pillow_heif, av, google.genai" >/dev/null 2>&1; then
  echo "Đang cài đặt thư viện cần thiết cho Lọc Hình Ảnh Pro..."
  python3 -m pip install -r requirements.txt
fi

if ! python3 -c "from backend.vision_ai import get_vision_status; import sys; sys.exit(0 if get_vision_status()['configured'] else 1)" >/dev/null 2>&1; then
  echo "[LƯU Ý] Chưa phát hiện Gemini API Key (AI Lớp 2). Hãy chạy ./setup_key.sh để lưu vĩnh viễn trên máy!"
fi

echo "Đang khởi động Lọc Hình Ảnh Pro tại http://127.0.0.1:8765 ..."
exec python3 app.py --host 127.0.0.1 --port 8765 --open-browser
