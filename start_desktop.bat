@echo off
chcp 65001 >nul
cd /d "%~dp0"

python -c "import fastapi, uvicorn, PIL, pillow_heif, av, google.genai, webview, keyring, certifi" >nul 2>nul
if errorlevel 1 (
  echo Đang cài đặt thư viện Desktop cho Lọc Hình Ảnh Pro v4.2...
  python -m pip install -r requirements-desktop.txt
  if errorlevel 1 (
    echo [LỖI] Không thể cài thư viện Desktop. Vui lòng kiểm tra Python và mạng Internet.
    pause
    exit /b 1
  )
)

where pythonw >nul 2>nul
if not errorlevel 1 (
  start "" pythonw desktop_app.py
) else (
  python desktop_app.py
)
