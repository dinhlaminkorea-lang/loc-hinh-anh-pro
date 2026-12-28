"""Persistent desktop preferences, workflow presets, recent/pinned folders, update check, and Windows Explorer context menu."""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable, Optional

from .app_paths import _atomic_write_text, get_app_icon_path, get_persistent_data_dir, is_frozen

CURRENT_APP_VERSION = "4.4.1"
GITHUB_REPO = "dinhlaminkorea-lang/loc-hinh-anh-pro"
UPDATE_CACHE_TTL_SECONDS = 86_400  # 24 hours
MAX_RECENT_FOLDERS = 6
MAX_PINNED_FOLDERS = 12
EXPLORER_MENU_KEY_NAME = "LocHinhAnhPro"
EXPLORER_MENU_LABEL = "Phân loại bằng Lọc Hình Ảnh Pro"

DEFAULT_PREFS_FILE = get_persistent_data_dir() / "desktop_prefs.json"
PREFS_FILE = DEFAULT_PREFS_FILE

BUILTIN_WORKFLOW_PROFILES: list[dict[str, Any]] = [
    {
        "id": "sony_ingest",
        "name": "Đổ thẻ Sony (RAW/JPG)",
        "description": "Sao chép an toàn, tách 2 cấp RAW/JPG, bỏ qua trùng SHA-256 và đổi tên theo Ngày_ĐịaĐiểm_Máy_STT.",
        "builtin": True,
        "op_mode": "copy",
        "strategy_mode": "smart",
        "isolate_duplicates": True,
        "split_raw_jpg": True,
        "skip_existing": True,
        "rename_template": "{date}_{location}_{device}_{seq}",
        "dup_sensitivity": "balanced",
    },
    {
        "id": "iphone_clean",
        "name": "Dọn kho iPhone / PC",
        "description": "Di chuyển gọn gàng, tách ảnh trùng/burst nét kém, giữ nguyên tên tệp gốc.",
        "builtin": True,
        "op_mode": "move",
        "strategy_mode": "smart",
        "isolate_duplicates": True,
        "split_raw_jpg": False,
        "skip_existing": False,
        "rename_template": "",
        "dup_sensitivity": "balanced",
    },
    {
        "id": "docs_receipts",
        "name": "Gom hóa đơn & tài liệu",
        "description": "Phân nhóm theo Chủ đề AI, kiểm tra trùng chặt SHA-256 và đổi tên theo Tháng_ChủĐề_TênGốc.",
        "builtin": True,
        "op_mode": "move",
        "strategy_mode": "content",
        "isolate_duplicates": False,
        "split_raw_jpg": False,
        "skip_existing": False,
        "rename_template": "{ym}_{category}_{orig}",
        "dup_sensitivity": "strict",
    },
]


def _default_prefs() -> dict[str, Any]:
    return {
        "recent_folders": [],
        "pinned_folders": [],
        "custom_profiles": [],
        "update_check_enabled": True,
        "last_update_check": 0.0,
        "last_update_result": None,
    }


def load_desktop_prefs() -> dict[str, Any]:
    prefs = _default_prefs()
    if PREFS_FILE.exists():
        try:
            raw = json.loads(PREFS_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                if isinstance(raw.get("recent_folders"), list):
                    prefs["recent_folders"] = [str(p) for p in raw["recent_folders"] if str(p).strip()][:MAX_RECENT_FOLDERS]
                if isinstance(raw.get("pinned_folders"), list):
                    prefs["pinned_folders"] = [str(p) for p in raw["pinned_folders"] if str(p).strip()][:MAX_PINNED_FOLDERS]
                if isinstance(raw.get("custom_profiles"), list):
                    prefs["custom_profiles"] = [p for p in raw["custom_profiles"] if isinstance(p, dict) and p.get("id") and p.get("name")]
                if "update_check_enabled" in raw:
                    prefs["update_check_enabled"] = bool(raw.get("update_check_enabled"))
                if raw.get("last_update_check") is not None:
                    prefs["last_update_check"] = float(raw.get("last_update_check") or 0.0)
                if isinstance(raw.get("last_update_result"), dict):
                    prefs["last_update_result"] = raw["last_update_result"]
        except Exception:
            pass
    return prefs


def save_desktop_prefs(data: dict[str, Any]) -> dict[str, Any]:
    _atomic_write_text(PREFS_FILE, json.dumps(data, ensure_ascii=False, indent=2), chmod_secret=False)
    return data


def _norm_dir_key(path_str: str) -> str:
    try:
        return os.path.normcase(str(Path(path_str).expanduser().resolve()))
    except Exception:
        return os.path.normcase(path_str.strip())


def record_recent_folder(path_str: str, demo_dir: Optional[Path] = None) -> list[str]:
    clean = (path_str or "").strip()
    if not clean:
        return load_desktop_prefs()["recent_folders"]
    try:
        resolved = Path(clean).expanduser().resolve()
        if not resolved.exists() or not resolved.is_dir():
            return load_desktop_prefs()["recent_folders"]
    except Exception:
        return load_desktop_prefs()["recent_folders"]

    if demo_dir is not None:
        try:
            if _norm_dir_key(str(resolved)) == _norm_dir_key(str(demo_dir)):
                return load_desktop_prefs()["recent_folders"]
        except Exception:
            pass

    prefs = load_desktop_prefs()
    norm_new = _norm_dir_key(str(resolved))
    recent = [str(resolved)]
    for existing in prefs["recent_folders"]:
        if _norm_dir_key(existing) != norm_new:
            recent.append(existing)
        if len(recent) >= MAX_RECENT_FOLDERS:
            break
    prefs["recent_folders"] = recent
    save_desktop_prefs(prefs)
    return recent


def get_recent_and_pinned_folders() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    prefs = load_desktop_prefs()
    pinned_keys = {_norm_dir_key(p) for p in prefs["pinned_folders"]}

    def _serialize(paths: list[str], is_pinned_list: bool) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for p_str in paths:
            try:
                p = Path(p_str).expanduser().resolve()
                if not p.exists() or not p.is_dir():
                    continue
            except Exception:
                continue
            key = _norm_dir_key(str(p))
            if key in seen:
                continue
            seen.add(key)
            out.append(
                {
                    "path": str(p),
                    "name": p.name or str(p),
                    "pinned": True if is_pinned_list else (key in pinned_keys),
                }
            )
        return out

    return _serialize(prefs["recent_folders"], False), _serialize(prefs["pinned_folders"], True)


def toggle_pin_folder(path_str: str) -> dict[str, Any]:
    clean = (path_str or "").strip()
    if not clean:
        raise ValueError("Thiếu đường dẫn thư mục.")
    target = Path(clean).expanduser().resolve()
    if not target.exists() or not target.is_dir():
        raise ValueError("Thư mục không tồn tại.")

    prefs = load_desktop_prefs()
    key = _norm_dir_key(str(target))
    existing = prefs["pinned_folders"]
    if any(_norm_dir_key(p) == key for p in existing):
        prefs["pinned_folders"] = [p for p in existing if _norm_dir_key(p) != key]
        pinned = False
    else:
        prefs["pinned_folders"] = ([str(target)] + existing)[:MAX_PINNED_FOLDERS]
        pinned = True
    save_desktop_prefs(prefs)
    _recent, pinned_items = get_recent_and_pinned_folders()
    return {"pinned": pinned, "pinned_folders": pinned_items}


def list_workflow_profiles() -> list[dict[str, Any]]:
    prefs = load_desktop_prefs()
    return list(BUILTIN_WORKFLOW_PROFILES) + list(prefs["custom_profiles"])


def save_custom_profile(name: str, config: dict[str, Any]) -> dict[str, Any]:
    clean_name = re.sub(r"\s+", " ", (name or "").strip())[:60]
    if not clean_name:
        raise ValueError("Vui lòng nhập tên kịch bản làm việc.")
    op_mode = "copy" if config.get("op_mode") == "copy" else "move"
    strategy = str(config.get("strategy_mode") or "smart").strip()
    if strategy not in {"smart", "date", "location", "content", "format"}:
        strategy = "smart"
    sens = str(config.get("dup_sensitivity") or "balanced").strip()
    if sens not in {"strict", "balanced", "broad"}:
        sens = "balanced"

    profile = {
        "id": f"custom_{uuid.uuid4().hex[:8]}",
        "name": clean_name,
        "description": str(config.get("description") or f"Kịch bản tự lưu ({'Sao chép' if op_mode == 'copy' else 'Di chuyển'})").strip(),
        "builtin": False,
        "op_mode": op_mode,
        "strategy_mode": strategy,
        "isolate_duplicates": bool(config.get("isolate_duplicates", True)),
        "split_raw_jpg": bool(config.get("split_raw_jpg", False)),
        "skip_existing": bool(config.get("skip_existing", False)),
        "rename_template": str(config.get("rename_template") or "").strip()[:120],
        "dup_sensitivity": sens,
    }
    prefs = load_desktop_prefs()
    prefs["custom_profiles"] = (prefs["custom_profiles"] + [profile])[:20]
    save_desktop_prefs(prefs)
    return profile


def delete_custom_profile(profile_id: str) -> bool:
    prefs = load_desktop_prefs()
    before = len(prefs["custom_profiles"])
    prefs["custom_profiles"] = [p for p in prefs["custom_profiles"] if str(p.get("id")) != profile_id]
    if len(prefs["custom_profiles"]) == before:
        return False
    save_desktop_prefs(prefs)
    return True


def parse_semver(tag: str) -> tuple[int, ...]:
    cleaned = re.sub(r"^[vV]+", "", (tag or "").strip())
    nums = [int(x) for x in re.findall(r"\d+", cleaned.split("-")[0])]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums[:4])


def _default_release_fetcher(url: str) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"LocHinhAnhPro/{CURRENT_APP_VERSION}",
        },
    )
    with urllib.request.urlopen(req, timeout=4.0) as resp:
        return json.loads(resp.read().decode("utf-8"))


def check_github_update(
    current_version: str = CURRENT_APP_VERSION,
    force: bool = False,
    fetcher: Optional[Callable[[str], dict[str, Any]]] = None,
) -> dict[str, Any]:
    prefs = load_desktop_prefs()
    enabled = bool(prefs.get("update_check_enabled", True))
    if not enabled and not force:
        return {
            "enabled": False,
            "current_version": current_version,
            "latest_version": current_version,
            "update_available": False,
            "cached": False,
            "release_url": f"https://github.com/{GITHUB_REPO}/releases",
            "download_url": "",
            "message": "Đã tắt tự động kiểm tra cập nhật.",
        }

    now = time.time()
    cached = prefs.get("last_update_result")
    last_ts = float(prefs.get("last_update_check") or 0.0)
    if not force and isinstance(cached, dict) and (now - last_ts) < UPDATE_CACHE_TTL_SECONDS:
        latest_ver = str(cached.get("latest_version") or current_version)
        return {
            **cached,
            "enabled": enabled,
            "current_version": current_version,
            "update_available": parse_semver(latest_ver) > parse_semver(current_version),
            "cached": True,
        }

    api_url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
    fn = fetcher or _default_release_fetcher
    try:
        payload = fn(api_url)
        tag = str(payload.get("tag_name") or "").strip()
        html_url = str(payload.get("html_url") or f"https://github.com/{GITHUB_REPO}/releases").strip()
        download_url = ""
        for asset in payload.get("assets") or []:
            if isinstance(asset, dict):
                name = str(asset.get("name") or "").lower()
                if name.endswith(".zip"):
                    download_url = str(asset.get("browser_download_url") or "").strip()
                    break
        latest_ver = tag.lstrip("vV") or current_version
        available = parse_semver(latest_ver) > parse_semver(current_version)
        result = {
            "enabled": enabled,
            "ok": True,
            "current_version": current_version,
            "latest_version": latest_ver,
            "tag_name": tag or f"v{latest_ver}",
            "update_available": available,
            "release_url": html_url,
            "download_url": download_url,
            "checked_at": now,
            "cached": False,
            "message": (
                f"Đã có phiên bản mới v{latest_ver}!"
                if available
                else f"Bạn đang dùng phiên bản mới nhất (v{current_version})."
            ),
        }
        prefs["last_update_check"] = now
        prefs["last_update_result"] = result
        save_desktop_prefs(prefs)
        return result
    except Exception as exc:
        return {
            "enabled": enabled,
            "ok": False,
            "current_version": current_version,
            "latest_version": current_version,
            "update_available": False,
            "release_url": f"https://github.com/{GITHUB_REPO}/releases",
            "download_url": "",
            "cached": False,
            "message": f"Không thể kiểm tra cập nhật lúc này ({type(exc).__name__}).",
        }


def set_update_check_enabled(enabled: bool) -> dict[str, Any]:
    prefs = load_desktop_prefs()
    prefs["update_check_enabled"] = bool(enabled)
    save_desktop_prefs(prefs)
    return {"enabled": prefs["update_check_enabled"]}


# ---- Windows Explorer Right-Click Context Menu (HKCU, zero Admin UAC) ----

def _win_menu_paths() -> tuple[str, str]:
    return (
        rf"Software\Classes\Directory\shell\{EXPLORER_MENU_KEY_NAME}",
        rf"Software\Classes\Directory\Background\shell\{EXPLORER_MENU_KEY_NAME}",
    )


def _win_launch_command(arg_token: str) -> tuple[str, str]:
    if is_frozen():
        exe = str(Path(sys.executable).resolve())
        return f'"{exe}" "{arg_token}"', exe
    desktop_script = Path(__file__).resolve().parent.parent / "desktop_app.py"
    exe = str(Path(sys.executable).resolve())
    icon = str(get_app_icon_path()) if get_app_icon_path().exists() else exe
    return f'"{exe}" "{desktop_script}" "{arg_token}"', icon


def get_explorer_context_menu_status() -> dict[str, Any]:
    if sys.platform != "win32":
        return {"supported": False, "installed": False}
    try:
        import winreg

        dir_key, _bg_key = _win_menu_paths()
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, dir_key):
            return {"supported": True, "installed": True}
    except FileNotFoundError:
        return {"supported": True, "installed": False}
    except Exception as exc:
        return {"supported": True, "installed": False, "error": str(exc)}


def _delete_reg_tree(winreg_mod: Any, root: Any, subkey: str) -> None:
    try:
        with winreg_mod.OpenKey(root, subkey, 0, winreg_mod.KEY_ALL_ACCESS) as key:
            while True:
                try:
                    child = winreg_mod.EnumKey(key, 0)
                except OSError:
                    break
                _delete_reg_tree(winreg_mod, root, f"{subkey}\\{child}")
        winreg_mod.DeleteKey(root, subkey)
    except FileNotFoundError:
        pass


def set_explorer_context_menu(enabled: bool) -> dict[str, Any]:
    if sys.platform != "win32":
        return {
            "supported": False,
            "installed": False,
            "message": "Menu chuột phải Explorer chỉ hỗ trợ trên Windows.",
        }
    try:
        import winreg

        dir_key, bg_key = _win_menu_paths()
        if not enabled:
            _delete_reg_tree(winreg, winreg.HKEY_CURRENT_USER, dir_key)
            _delete_reg_tree(winreg, winreg.HKEY_CURRENT_USER, bg_key)
            return {
                "supported": True,
                "installed": False,
                "message": "Đã gỡ khỏi menu chuột phải Windows Explorer.",
            }

        for reg_path, arg_token in ((dir_key, "%1"), (bg_key, "%V")):
            cmd_str, icon_str = _win_launch_command(arg_token)
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, reg_path) as k:
                winreg.SetValueEx(k, "", 0, winreg.REG_SZ, EXPLORER_MENU_LABEL)
                winreg.SetValueEx(k, "Icon", 0, winreg.REG_SZ, icon_str)
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, f"{reg_path}\\command") as ck:
                winreg.SetValueEx(ck, "", 0, winreg.REG_SZ, cmd_str)

        return {
            "supported": True,
            "installed": True,
            "message": "Đã thêm vào menu chuột phải Windows Explorer (không cần quyền Admin).",
        }
    except Exception as exc:
        return {
            "supported": True,
            "installed": get_explorer_context_menu_status().get("installed", False),
            "error": str(exc),
            "message": f"Không thể cập nhật Registry Windows: {exc}",
        }
