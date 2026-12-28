#!/usr/bin/env python3
"""Native local-machine Gemini API Key installer for Lọc Hình Ảnh Pro v4.1.

Saves the key permanently OUTSIDE the repo/ZIP folder:
- OS persistent config (%APPDATA%\\LocHinhAnhPro\\vision_config.json on Windows)
- OS Credential Manager / Keyring (if `keyring` is installed)
- Windows User Environment Variable GEMINI_VISION_KEY (via setx, best-effort)

Verifies the key immediately against the Gemini Interactions API without printing it back.
"""

from __future__ import annotations

import argparse
import getpass
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app_paths import configure_utf8_stdio
from backend.vision_ai import (
    VISION_CONFIG_FILE,
    get_vision_status,
    save_vision_config,
    test_vision_connection,
)


def _persist_windows_user_env(key: str) -> bool:
    if sys.platform != "win32":
        return False
    try:
        res = subprocess.run(
            ["setx", "GEMINI_VISION_KEY", key],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return res.returncode == 0
    except Exception:
        return False


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Cài đặt Gemini API Key cho Lọc Hình Ảnh Pro")
    parser.add_argument("--key", help="Truyền trực tiếp Gemini API Key (tùy chọn)")
    parser.add_argument("--test-only", action="store_true", help="Chỉ kiểm tra kết nối với key đã lưu")
    args = parser.parse_args()

    print("=" * 64)
    print("  Lọc Hình Ảnh Pro v4.3 — Cài đặt Gemini API Key (AI Lớp 2)")
    print("=" * 64)
    st = get_vision_status()
    print(f"Đường dẫn lưu vĩnh viễn: {VISION_CONFIG_FILE}")
    if st["configured"]:
        print(f"Trạng thái hiện tại    : Đã có key ({st['key_masked']} · nguồn: {st['key_source']})")
    else:
        print("Trạng thái hiện tại    : Chưa gắn key")
    print()

    if args.test_only:
        res = test_vision_connection()
        print(res["message"])
        return 0 if res["ok"] else 1

    raw_key = args.key
    if raw_key is None:
        print("Lấy key tại: https://aistudio.google.com/apikey")
        print("Lưu ý: dán key xong bấm Enter (ký tự sẽ được ẩn để bảo mật).")
        try:
            raw_key = getpass.getpass("Dán Gemini API Key: ")
        except (EOFError, KeyboardInterrupt):
            print("\nĐã hủy.")
            return 1

    try:
        updated = save_vision_config(api_key=raw_key)
    except ValueError as exc:
        print(f"\n[LỖI] {exc}")
        return 1

    if not updated.get("has_saved_config_key"):
        print("\n[LỖI] Không có khóa nào được nhập. Vui lòng thử lại.")
        return 1

    env_saved = _persist_windows_user_env(raw_key.strip().strip('"\'`').strip())
    print(f"\n[OK] Đã lưu vĩnh viễn ({updated['key_masked']}) tại: {updated['config_path']}")
    if updated.get("keyring_available"):
        print("[OK] Đã sao lưu vào Kho mật khẩu hệ điều hành (OS Keyring).")
    if env_saved:
        print("[OK] Đã lưu thêm vào biến môi trường người dùng Windows (GEMINI_VISION_KEY).")

    print("\nĐang kiểm tra kết nối trực tiếp với Gemini...")
    res = test_vision_connection()
    if res["ok"]:
        print(f"[THÀNH CÔNG] {res['message']} ({res['key_masked']})")
        print("Từ giờ bạn chỉ cần mở start.bat / start.sh là AI Lớp 2 tự động bật sẵn!")
        return 0
    else:
        print(f"[CẢNH BÁO] Key đã được lưu nhưng kiểm tra thất bại: {res['message']}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
