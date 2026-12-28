"""Cross-platform persistent user-data directory & one-time legacy migration for Lọc Hình Ảnh Pro.

Stores API key config, SQLite cache, learned AI memory, user rules, and history OUTSIDE the
repository/ZIP folder so updating via git pull or Download ZIP never loses saved settings or keys.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
LEGACY_APP_DATA_DIR = REPO_ROOT / ".app_data"


def get_persistent_data_dir() -> Path:
    """Return OS-standard per-user persistent config directory for Lọc Hình Ảnh Pro."""
    override = (os.environ.get("LOC_HINH_ANH_DATA_DIR") or "").strip()
    if override:
        return Path(override).expanduser().resolve()
    if sys.platform == "win32" or os.name == "nt":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / "LocHinhAnhPro"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "LocHinhAnhPro"
    xdg = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(xdg) / "loc-hinh-anh-pro"


def _atomic_write_text(target_path: Path, content: str, chmod_secret: bool = False) -> None:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = target_path.with_name(f"{target_path.name}.tmp.{os.getpid()}")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, target_path)
    if chmod_secret:
        try:
            os.chmod(target_path, 0o600)
        except OSError:
            pass


def migrate_json_if_needed(
    legacy_path: Path,
    target_path: Path,
    prefer_non_empty_key: Optional[str] = None,
    chmod_secret: bool = False,
) -> bool:
    """Copy legacy repo-local JSON into the persistent user-data dir if missing or missing a key."""
    try:
        if not legacy_path.exists():
            return False
        if legacy_path.resolve() == target_path.resolve():
            return False
    except OSError:
        return False

    try:
        legacy_text = legacy_path.read_text(encoding="utf-8")
    except OSError:
        return False

    if not target_path.exists():
        _atomic_write_text(target_path, legacy_text, chmod_secret=chmod_secret)
        return True

    if prefer_non_empty_key:
        try:
            target_obj = json.loads(target_path.read_text(encoding="utf-8"))
            legacy_obj = json.loads(legacy_text)
        except Exception:
            return False
        if isinstance(target_obj, dict) and isinstance(legacy_obj, dict):
            t_val = str(target_obj.get(prefer_non_empty_key) or "").strip()
            l_val = str(legacy_obj.get(prefer_non_empty_key) or "").strip()
            if not t_val and l_val:
                target_obj[prefer_non_empty_key] = l_val
                _atomic_write_text(
                    target_path,
                    json.dumps(target_obj, ensure_ascii=False, indent=2),
                    chmod_secret=chmod_secret,
                )
                return True

    return False


def migrate_sqlite_if_needed(legacy_path: Path, target_path: Path) -> bool:
    """Safely back up a legacy WAL-mode SQLite DB into target_path if target_path doesn't exist yet."""
    try:
        if target_path.exists() or not legacy_path.exists():
            return False
        if legacy_path.resolve() == target_path.resolve():
            return False
    except OSError:
        return False

    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_path.with_suffix(".sqlite.tmp")
    src_conn: Optional[sqlite3.Connection] = None
    dst_conn: Optional[sqlite3.Connection] = None
    try:
        src_conn = sqlite3.connect(str(legacy_path), timeout=15.0)
        dst_conn = sqlite3.connect(str(tmp_path), timeout=15.0)
        src_conn.backup(dst_conn)
        dst_conn.close()
        dst_conn = None
        src_conn.close()
        src_conn = None
        os.replace(tmp_path, target_path)
        return True
    except Exception:
        try:
            if dst_conn is not None:
                dst_conn.close()
        except Exception:
            pass
        try:
            if src_conn is not None:
                src_conn.close()
        except Exception:
            pass
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        return False
