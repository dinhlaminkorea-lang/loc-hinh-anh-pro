"""Persistent WAL-mode SQLite metadata & AI cache for fast re-scanning of large media libraries."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

from .app_paths import LEGACY_APP_DATA_DIR, get_persistent_data_dir, migrate_sqlite_if_needed

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CACHE_DB_PATH = get_persistent_data_dir() / "media_cache.sqlite"
LEGACY_CACHE_DB_PATH = LEGACY_APP_DATA_DIR / "media_cache.sqlite"
CACHE_DB_PATH = DEFAULT_CACHE_DB_PATH
_DB_LOCK = threading.Lock()


def _connect(db_path: Optional[Path] = None) -> sqlite3.Connection:
    target = Path(db_path or CACHE_DB_PATH)
    if db_path is None and target == DEFAULT_CACHE_DB_PATH:
        migrate_sqlite_if_needed(LEGACY_CACHE_DB_PATH, target)
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=15.0)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS media_cache (
            cache_key TEXT PRIMARY KEY,
            path TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            thumb_path TEXT NOT NULL,
            updated_at REAL NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS vision_cache (
            cache_key TEXT PRIMARY KEY,
            dhash TEXT NOT NULL DEFAULT '',
            model TEXT NOT NULL,
            category TEXT NOT NULL,
            confidence REAL NOT NULL,
            caption_vi TEXT NOT NULL,
            tags_json TEXT NOT NULL,
            ocr_text TEXT NOT NULL DEFAULT '',
            updated_at REAL NOT NULL
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_vision_dhash ON vision_cache(dhash)")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS learning_memory (
            id TEXT PRIMARY KEY,
            dhash TEXT NOT NULL DEFAULT '',
            source_category TEXT NOT NULL DEFAULT '',
            target_folder TEXT NOT NULL,
            target_category TEXT NOT NULL DEFAULT '',
            caption_vi TEXT NOT NULL DEFAULT '',
            tags_json TEXT NOT NULL DEFAULT '[]',
            ocr_text TEXT NOT NULL DEFAULT '',
            camera_model TEXT NOT NULL DEFAULT '',
            city TEXT NOT NULL DEFAULT '',
            ext TEXT NOT NULL DEFAULT '',
            hits INTEGER NOT NULL DEFAULT 1,
            updated_at REAL NOT NULL
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_learn_dhash ON learning_memory(dhash)")
    return conn


def get_cached_batch(keys: list[str], db_path: Optional[Path] = None) -> dict[str, dict]:
    """Fetch cached metadata entries in batches, validating thumbnail presence."""
    if not keys:
        return {}
    hits: dict[str, dict] = {}
    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            for idx in range(0, len(keys), 500):
                chunk = keys[idx : idx + 500]
                placeholders = ",".join("?" for _ in chunk)
                rows = conn.execute(
                    f"SELECT cache_key, payload_json, thumb_path FROM media_cache WHERE cache_key IN ({placeholders})",
                    chunk,
                ).fetchall()
                for cache_key, payload_json, thumb_path in rows:
                    if not thumb_path or not Path(thumb_path).exists():
                        continue
                    try:
                        payload = json.loads(payload_json)
                        payload["_cached_thumb_path"] = thumb_path
                        hits[cache_key] = payload
                    except Exception:
                        continue
        finally:
            conn.close()
    return hits


def put_cached_batch(
    entries: list[tuple[str, str, dict, str]],
    db_path: Optional[Path] = None,
) -> None:
    """Upsert (cache_key, path, payload_dict, thumb_path) rows atomically."""
    if not entries:
        return
    now = time.time()
    rows = [
        (key, path_str, json.dumps(payload, ensure_ascii=False), thumb_path, now)
        for key, path_str, payload, thumb_path in entries
    ]
    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            conn.executemany(
                """
                INSERT INTO media_cache (cache_key, path, payload_json, thumb_path, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    path = excluded.path,
                    payload_json = excluded.payload_json,
                    thumb_path = excluded.thumb_path,
                    updated_at = excluded.updated_at
                """,
                rows,
            )
            conn.commit()
        finally:
            conn.close()


def clear_cache(db_path: Optional[Path] = None) -> None:
    """Delete all rows from the metadata cache."""
    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            conn.execute("DELETE FROM media_cache")
            conn.commit()
        finally:
            conn.close()


def count_cached_rows(db_path: Optional[Path] = None) -> int:
    """Return total rows stored in the metadata cache."""
    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            row = conn.execute("SELECT COUNT(*) FROM media_cache").fetchone()
            return int(row[0]) if row else 0
        finally:
            conn.close()


def get_vision_batch(
    keys: list[str],
    dhashes: Optional[list[str]] = None,
    db_path: Optional[Path] = None,
) -> tuple[dict[str, dict], dict[str, dict]]:
    """Fetch cached Layer 2 vision analyses keyed by cache_key and non-empty dhash."""
    by_key: dict[str, dict] = {}
    by_dhash: dict[str, dict] = {}
    clean_keys = [k for k in keys if k]
    clean_dhashes = list({d.strip() for d in (dhashes or []) if d and d.strip()})
    if not clean_keys and not clean_dhashes:
        return by_key, by_dhash

    def _row_to_rec(row: tuple) -> dict:
        _k, _dh, model, category, confidence, caption_vi, tags_json, ocr_text, updated_at = row
        try:
            tags = json.loads(tags_json) if tags_json else []
            if not isinstance(tags, list):
                tags = []
        except Exception:
            tags = []
        return {
            "model": model or "",
            "category": category or "",
            "confidence": float(confidence or 0.0),
            "caption_vi": caption_vi or "",
            "tags_vi": [str(t) for t in tags if t],
            "ocr_text": ocr_text or "",
            "updated_at": float(updated_at or 0.0),
        }

    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            for idx in range(0, len(clean_keys), 500):
                chunk = clean_keys[idx : idx + 500]
                placeholders = ",".join("?" for _ in chunk)
                rows = conn.execute(
                    f"SELECT cache_key, dhash, model, category, confidence, caption_vi, tags_json, ocr_text, updated_at "
                    f"FROM vision_cache WHERE cache_key IN ({placeholders})",
                    chunk,
                ).fetchall()
                for row in rows:
                    by_key[row[0]] = _row_to_rec(row)

            for idx in range(0, len(clean_dhashes), 500):
                chunk = clean_dhashes[idx : idx + 500]
                placeholders = ",".join("?" for _ in chunk)
                rows = conn.execute(
                    f"SELECT cache_key, dhash, model, category, confidence, caption_vi, tags_json, ocr_text, updated_at "
                    f"FROM vision_cache WHERE dhash IN ({placeholders}) ORDER BY updated_at ASC",
                    chunk,
                ).fetchall()
                for row in rows:
                    dh = (row[1] or "").strip()
                    if dh:
                        by_dhash[dh] = _row_to_rec(row)
        finally:
            conn.close()
    return by_key, by_dhash


def put_vision_batch(entries: list[dict], db_path: Optional[Path] = None) -> None:
    """Upsert Layer 2 vision analysis records atomically."""
    if not entries:
        return
    now = time.time()
    rows = [
        (
            str(e["cache_key"]),
            str(e.get("dhash") or "").strip(),
            str(e.get("model") or ""),
            str(e.get("category") or "Đồ họa & Khác"),
            float(e.get("confidence") or 0.0),
            str(e.get("caption_vi") or ""),
            json.dumps(list(e.get("tags_vi") or []), ensure_ascii=False),
            str(e.get("ocr_text") or ""),
            now,
        )
        for e in entries
        if e.get("cache_key")
    ]
    if not rows:
        return
    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            conn.executemany(
                """
                INSERT INTO vision_cache (
                    cache_key, dhash, model, category, confidence,
                    caption_vi, tags_json, ocr_text, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    dhash = excluded.dhash,
                    model = excluded.model,
                    category = excluded.category,
                    confidence = excluded.confidence,
                    caption_vi = excluded.caption_vi,
                    tags_json = excluded.tags_json,
                    ocr_text = excluded.ocr_text,
                    updated_at = excluded.updated_at
                """,
                rows,
            )
            conn.commit()
        finally:
            conn.close()


def count_vision_rows(db_path: Optional[Path] = None) -> int:
    """Return total rows stored in vision_cache."""
    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            row = conn.execute("SELECT COUNT(*) FROM vision_cache").fetchone()
            return int(row[0]) if row else 0
        finally:
            conn.close()


def clear_vision_cache(db_path: Optional[Path] = None) -> int:
    """Delete all rows from vision_cache and return removed row count."""
    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            cur = conn.execute("DELETE FROM vision_cache")
            conn.commit()
            return int(cur.rowcount or 0)
        finally:
            conn.close()


def _row_to_learning_dict(row: tuple) -> dict:
    (
        entry_id, dhash, source_category, target_folder, target_category,
        caption_vi, tags_json, ocr_text, camera_model, city, ext, hits, updated_at,
    ) = row
    try:
        tags = json.loads(tags_json) if tags_json else []
        if not isinstance(tags, list):
            tags = []
    except Exception:
        tags = []
    return {
        "id": entry_id,
        "dhash": dhash or "",
        "source_category": source_category or "",
        "target_folder": target_folder or "",
        "target_category": target_category or "",
        "caption_vi": caption_vi or "",
        "tags_vi": [str(t) for t in tags if t],
        "ocr_text": ocr_text or "",
        "camera_model": camera_model or "",
        "city": city or "",
        "ext": ext or "",
        "hits": int(hits or 1),
        "updated_at": float(updated_at or 0.0),
    }


def upsert_learning_entry(entry: dict, db_path: Optional[Path] = None) -> dict:
    """Insert or update a learned preference row (incrementing hits on duplicate dHash or caption+folder)."""
    now = time.time()
    dhash = str(entry.get("dhash") or "").strip()
    source_category = str(entry.get("source_category") or "").strip()
    target_folder = str(entry.get("target_folder") or "").strip()
    target_category = str(entry.get("target_category") or "").strip()
    caption_vi = str(entry.get("caption_vi") or "").strip()[:300]
    tags_vi = [str(t).strip() for t in (entry.get("tags_vi") or []) if str(t).strip()][:12]
    tags_json = json.dumps(tags_vi, ensure_ascii=False)
    ocr_text = str(entry.get("ocr_text") or "").strip()[:300]
    camera_model = str(entry.get("camera_model") or "").strip()
    city = str(entry.get("city") or "").strip()
    ext = str(entry.get("ext") or "").strip()

    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            existing = None
            if dhash:
                existing = conn.execute(
                    "SELECT id, hits FROM learning_memory WHERE dhash = ? LIMIT 1",
                    (dhash,),
                ).fetchone()
            if existing is None and caption_vi:
                existing = conn.execute(
                    "SELECT id, hits FROM learning_memory WHERE target_folder = ? AND caption_vi = ? LIMIT 1",
                    (target_folder, caption_vi),
                ).fetchone()

            if existing is not None:
                entry_id = existing[0]
                new_hits = int(existing[1] or 1) + 1
                conn.execute(
                    """
                    UPDATE learning_memory
                    SET dhash = ?, source_category = ?, target_folder = ?, target_category = ?,
                        caption_vi = ?, tags_json = ?, ocr_text = ?, camera_model = ?,
                        city = ?, ext = ?, hits = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        dhash, source_category, target_folder, target_category,
                        caption_vi, tags_json, ocr_text, camera_model,
                        city, ext, new_hits, now, entry_id,
                    ),
                )
            else:
                entry_id = f"lrn_{uuid.uuid4().hex[:8]}"
                new_hits = 1
                conn.execute(
                    """
                    INSERT INTO learning_memory (
                        id, dhash, source_category, target_folder, target_category,
                        caption_vi, tags_json, ocr_text, camera_model, city, ext, hits, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        entry_id, dhash, source_category, target_folder, target_category,
                        caption_vi, tags_json, ocr_text, camera_model, city, ext, new_hits, now,
                    ),
                )
            conn.commit()
            row = conn.execute(
                "SELECT id, dhash, source_category, target_folder, target_category, caption_vi, tags_json, ocr_text, camera_model, city, ext, hits, updated_at FROM learning_memory WHERE id = ?",
                (entry_id,),
            ).fetchone()
            return _row_to_learning_dict(row)
        finally:
            conn.close()


def list_learning_entries(limit: int = 100, db_path: Optional[Path] = None) -> list[dict]:
    """Return learned preferences ordered by hits DESC, updated_at DESC."""
    lim = max(1, min(500, int(limit or 100)))
    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            rows = conn.execute(
                """
                SELECT id, dhash, source_category, target_folder, target_category,
                       caption_vi, tags_json, ocr_text, camera_model, city, ext, hits, updated_at
                FROM learning_memory
                ORDER BY hits DESC, updated_at DESC
                LIMIT ?
                """,
                (lim,),
            ).fetchall()
            return [_row_to_learning_dict(r) for r in rows]
        finally:
            conn.close()


def delete_learning_entry(entry_id: str, db_path: Optional[Path] = None) -> bool:
    """Delete a single learned preference by id."""
    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            cur = conn.execute("DELETE FROM learning_memory WHERE id = ?", (entry_id,))
            conn.commit()
            return bool(cur.rowcount and cur.rowcount > 0)
        finally:
            conn.close()


def clear_learning_entries(db_path: Optional[Path] = None) -> int:
    """Delete all rows from learning_memory and return deleted count."""
    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            cur = conn.execute("DELETE FROM learning_memory")
            conn.commit()
            return int(cur.rowcount or 0)
        finally:
            conn.close()


def count_learning_entries(db_path: Optional[Path] = None) -> int:
    """Return total rows stored in learning_memory."""
    with _DB_LOCK:
        conn = _connect(db_path)
        try:
            row = conn.execute("SELECT COUNT(*) FROM learning_memory").fetchone()
            return int(row[0]) if row else 0
        finally:
            conn.close()
