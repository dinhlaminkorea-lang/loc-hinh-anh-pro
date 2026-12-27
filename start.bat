@echo off
chcp 65001 >nul
cd /d "%~dp0"

python -c "import fastapi, uvicorn, PIL, pillow_heif, av, google.genai" >nul 2>nul
if errorlevel 1 (
  echo Đang cài đặt thư viện cần thiết cho Lọc Hình Ảnh Pro...
  python -m pip install -r requirements.txt
)

echo Đang khởi động Lọc Hình Ảnh Pro tại http://127.0.0.1:8765 ...
python app.py --host 127.0.0.1 --port 8765 --open-browser
pause
