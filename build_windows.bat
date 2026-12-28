@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo [1/4] Cài đặt thư viện Desktop & PyInstaller...
python -m pip install -r requirements-desktop.txt "pyinstaller>=6.10"
if errorlevel 1 goto :fail

echo [2/4] Chạy kiểm thử tự động...
python -m unittest tests/test_backend.py -v
if errorlevel 1 goto :fail

echo [3/4] Đóng gói LocHinhAnhPro.exe bằng PyInstaller...
pyinstaller --clean --noconfirm LocHinhAnhPro.spec
if errorlevel 1 goto :fail

echo [4/4] Kiểm tra nhanh bản đóng gói (--smoke-test)...
powershell -NoProfile -Command "$p = Start-Process -FilePath '.\dist\LocHinhAnhPro\LocHinhAnhPro.exe' -ArgumentList '--smoke-test','--require-webview','--smoke-test-out','smoke_result.json' -Wait -PassThru; if (Test-Path smoke_result.json) { Get-Content smoke_result.json }; exit $p.ExitCode"
if errorlevel 1 goto :fail

copy /Y HUONG_DAN_WINDOWS.txt "dist\LocHinhAnhPro\HUONG_DAN_WINDOWS.txt" >nul
copy /Y README.md "dist\LocHinhAnhPro\README.md" >nul

echo.
echo [THÀNH CÔNG] Bản đóng gói nằm tại: dist\LocHinhAnhPro\LocHinhAnhPro.exe
pause
exit /b 0

:fail
echo.
echo [LỖI] Quá trình đóng gói gặp sự cố. Xem chi tiết phía trên.
pause
exit /b 1
