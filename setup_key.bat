@echo off
chcp 65001 >nul
cd /d "%~dp0"

python -c "import google.genai" >nul 2>nul
if errorlevel 1 (
  echo Đang cài đặt thư viện cần thiết cho Lọc Hình Ảnh Pro...
  python -m pip install -r requirements.txt
)

python setup_key.py
echo.
pause
