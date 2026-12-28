#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

if ! python3 -c "import fastapi, uvicorn, PIL, pillow_heif, av, google.genai, webview, keyring, certifi" >/dev/null 2>&1; then
  echo "Đang cài đặt thư viện Desktop cho Lọc Hình Ảnh Pro v4.2..."
  python3 -m pip install -r requirements-desktop.txt
fi

exec python3 desktop_app.py
