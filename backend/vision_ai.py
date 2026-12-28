"""Layer 2 Real Visual Understanding Engine via Gemini Interactions API for Lọc Hình Ảnh Pro v4.0.

Privacy-first & cost-efficient:
- Sends only downscaled <=384px JPEG thumbnails (or 3-frame video storyboards) with store=False.
- Deduplicates locked RAW+JPG / Live Photo pairs (1 image sent per pair).
- Persists every visual caption, category, tags, and OCR snippet in SQLite vision_cache (by cache_key & dHash).
- Injects concise few-shot preferences learned from user corrections into Gemini Vision prompts.
- Uses the modern Gemini Interactions API (client.interactions.create) with strict JSON schema output.
"""

from __future__ import annotations

import base64
import concurrent.futures
import copy
import io
import json
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Callable, Iterator, Optional

from PIL import Image, ImageDraw

from .app_paths import LEGACY_APP_DATA_DIR, get_persistent_data_dir, migrate_json_if_needed
from .cache_db import clear_vision_cache, count_vision_rows, put_vision_batch
from .learning_memory import apply_learned_memory_to_items, build_few_shot_memory_prompt
from .models import (
    MediaItem,
    NLCriteriaChip,
    NLFilterResponse,
    ProposedFolder,
    ScanResult,
)
from .nl_filter import (
    _drop_chip_from_criteria,
    build_criteria_chips,
    build_visual_folder_name,
    extract_visual_query_parts,
    match_items_by_criteria,
    parse_vietnamese_query,
    run_nl_filter,
)
from .organizer import sanitize_folder_name
from .scanner import (
    CACHE_KEY_INDEX,
    FILE_INDEX,
    THUMB_INDEX,
    apply_vision_record_to_item,
    recompute_scan_summary,
)

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_APP_DATA_DIR = get_persistent_data_dir()
DEFAULT_VISION_CONFIG_FILE = DEFAULT_APP_DATA_DIR / "vision_config.json"
LEGACY_VISION_CONFIG_FILE = LEGACY_APP_DATA_DIR / "vision_config.json"
APP_DATA_DIR = DEFAULT_APP_DATA_DIR
VISION_CONFIG_FILE = DEFAULT_VISION_CONFIG_FILE

DEFAULT_VISION_MODEL = "gemini-3.1-flash-lite"
ALLOWED_VISION_MODELS = (
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash-lite",
    "gemini-helium",
)
CONFIG_SCHEMA_VERSION = 2

CANONICAL_CATEGORIES = [
    "Đồ ăn & Ẩm thực",
    "Chân dung & Con người",
    "Phong cảnh & Du lịch",
    "Ảnh chụp màn hình",
    "Tài liệu & Hóa đơn",
    "Đồ họa & Khác",
]

SPEED_PROFILES: dict[str, dict] = {
    "hyper": {
        "batch_size": 16,
        "concurrency": 4,
        "use_mosaic": True,
        "mosaic_cols": 4,
        "mosaic_cell": 256,
        "auto_verify_low_conf": True,
        "fast_video_thumb": True,
        "label": "Siêu tốc Lưới 4×4 (4 luồng × 16 ảnh · Nhanh & Rẻ gấp 4×)",
    },
    "turbo": {
        "batch_size": 12,
        "concurrency": 4,
        "use_mosaic": False,
        "auto_verify_low_conf": False,
        "fast_video_thumb": True,
        "label": "Nhanh ảnh đơn (4 luồng × 12 ảnh · Rất nét)",
    },
    "balanced": {
        "batch_size": 10,
        "concurrency": 3,
        "use_mosaic": False,
        "auto_verify_low_conf": False,
        "fast_video_thumb": False,
        "label": "Chuyên sâu (3 luồng × 10 ảnh · Tua 3 khung video)",
    },
    "free_tier": {
        "batch_size": 16,
        "concurrency": 1,
        "use_mosaic": True,
        "mosaic_cols": 4,
        "mosaic_cell": 256,
        "auto_verify_low_conf": True,
        "fast_video_thumb": True,
        "label": "Tiết kiệm Free Tier (1 luồng × lưới 16 ảnh · Rẻ gấp 4×)",
    },
}
DEFAULT_SPEED_PROFILE = "hyper"
DEFAULT_BATCH_SIZE = 16
DEFAULT_CONCURRENCY = 4
DEFAULT_AUTO_VISION_LIMIT = 96
DEFAULT_MAX_CANDIDATES = 80
MOSAIC_MIN_BATCH = 4
AUTO_VERIFY_CONFIDENCE_THRESHOLD = 0.78
CHAT_CACHE_RERANK_MIN = 4
MATCH_SCORE_THRESHOLD = 0.55

_JOBS_LOCK = threading.Lock()
_ACTIVE_VISION_JOBS: dict[str, threading.Event] = {}


def cancel_vision_job(job_id: Optional[str] = None) -> dict:
    """Cooperatively cancel an active AI Vision scan job (or all active jobs if job_id omitted)."""
    cancelled_ids: list[str] = []
    with _JOBS_LOCK:
        if job_id:
            ev = _ACTIVE_VISION_JOBS.get(job_id)
            if ev is not None:
                ev.set()
                cancelled_ids.append(job_id)
        else:
            for jid, ev in _ACTIVE_VISION_JOBS.items():
                ev.set()
                cancelled_ids.append(jid)
    return {"ok": True, "cancelled": bool(cancelled_ids), "job_ids": cancelled_ids}

_INDEX_BATCH_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "category": {"type": "string", "enum": CANONICAL_CATEGORIES},
                    "confidence": {"type": "number"},
                    "caption_vi": {"type": "string"},
                    "tags_vi": {"type": "array", "items": {"type": "string"}},
                    "ocr_text": {"type": "string"},
                },
                "required": ["id", "category", "confidence", "caption_vi", "tags_vi"],
            },
        }
    },
    "required": ["items"],
}

_MOSAIC_BATCH_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "n": {"type": "integer"},
                    "c": {"type": "integer"},
                    "cf": {"type": "number"},
                    "cap": {"type": "string"},
                    "tags": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["n", "c", "cf", "cap"],
            },
        }
    },
    "required": ["items"],
}

_CHAT_CACHE_RERANK_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "suggested_folder_name": {"type": "string"},
        "matches": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "match_score": {"type": "number"},
                    "match_reason_vi": {"type": "string"},
                },
                "required": ["id", "match_score", "match_reason_vi"],
            },
        },
    },
    "required": ["suggested_folder_name", "matches"],
}

_CHAT_MATCH_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "suggested_folder_name": {"type": "string"},
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "matches_query": {"type": "boolean"},
                    "match_score": {"type": "number"},
                    "match_reason_vi": {"type": "string"},
                    "category": {"type": "string", "enum": CANONICAL_CATEGORIES},
                    "confidence": {"type": "number"},
                    "caption_vi": {"type": "string"},
                    "tags_vi": {"type": "array", "items": {"type": "string"}},
                    "ocr_text": {"type": "string"},
                },
                "required": [
                    "id",
                    "matches_query",
                    "match_score",
                    "match_reason_vi",
                    "category",
                    "confidence",
                    "caption_vi",
                    "tags_vi",
                ],
            },
        },
    },
    "required": ["suggested_folder_name", "items"],
}


def sdk_available() -> bool:
    try:
        from google import genai  # noqa: F401
        return True
    except Exception:
        return False


def _clean_api_key(raw: str) -> str:
    return (raw or "").strip().strip('"\'`').strip()


def _write_json_atomic(path: Path, payload: dict, chmod_secret: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)
    if chmod_secret:
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass


def load_vision_config() -> dict:
    if VISION_CONFIG_FILE == DEFAULT_VISION_CONFIG_FILE:
        migrate_json_if_needed(
            LEGACY_VISION_CONFIG_FILE,
            VISION_CONFIG_FILE,
            prefer_non_empty_key="api_key",
            chmod_secret=True,
        )
    cfg = {
        "api_key": "",
        "model": DEFAULT_VISION_MODEL,
        "model_pinned": False,
        "config_schema_version": CONFIG_SCHEMA_VERSION,
        "speed_profile": DEFAULT_SPEED_PROFILE,
        "batch_size": DEFAULT_BATCH_SIZE,
        "concurrency": DEFAULT_CONCURRENCY,
        "max_candidates": DEFAULT_MAX_CANDIDATES,
        "auto_vision_on_scan": True,
        "auto_vision_limit": DEFAULT_AUTO_VISION_LIMIT,
    }
    if VISION_CONFIG_FILE.exists():
        try:
            raw = json.loads(VISION_CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                cfg["api_key"] = _clean_api_key(str(raw.get("api_key") or ""))
                schema_ver = int(raw.get("config_schema_version") or 1)
                model_pinned = bool(raw.get("model_pinned", False))
                m = str(raw.get("model") or DEFAULT_VISION_MODEL).strip()
                if m not in ALLOWED_VISION_MODELS:
                    m = DEFAULT_VISION_MODEL
                # Auto-upgrade legacy unpinned configs stuck on slow gemini-3.5-flash-lite
                if not model_pinned and m == "gemini-3.5-flash-lite":
                    m = DEFAULT_VISION_MODEL
                cfg["model"] = m
                cfg["model_pinned"] = model_pinned

                raw_sp = str(raw.get("speed_profile") or "").strip()
                if schema_ver < CONFIG_SCHEMA_VERSION and raw_sp in ("", "turbo"):
                    sp = DEFAULT_SPEED_PROFILE
                    prof = SPEED_PROFILES[sp]
                    cfg["speed_profile"] = sp
                    cfg["batch_size"] = prof["batch_size"]
                    cfg["concurrency"] = prof["concurrency"]
                else:
                    sp = raw_sp if raw_sp in SPEED_PROFILES else DEFAULT_SPEED_PROFILE
                    prof = SPEED_PROFILES[sp]
                    cfg["speed_profile"] = sp
                    bs = int(raw.get("batch_size") or prof["batch_size"])
                    cfg["batch_size"] = max(1, min(20, bs))
                    cc = int(raw.get("concurrency") or prof["concurrency"])
                    cfg["concurrency"] = max(1, min(8, cc))

                mc = int(raw.get("max_candidates") or DEFAULT_MAX_CANDIDATES)
                cfg["max_candidates"] = max(10, min(500, mc))
                if "auto_vision_on_scan" in raw:
                    cfg["auto_vision_on_scan"] = bool(raw.get("auto_vision_on_scan"))
                if raw.get("auto_vision_limit") is not None:
                    lim = int(raw.get("auto_vision_limit"))
                    if schema_ver < CONFIG_SCHEMA_VERSION:
                        lim = max(lim, DEFAULT_AUTO_VISION_LIMIT)
                    cfg["auto_vision_limit"] = max(10, min(400, lim))
        except Exception:
            pass
    return cfg


def save_vision_config(
    api_key: Optional[str] = None,
    model: Optional[str] = None,
    speed_profile: Optional[str] = None,
    batch_size: Optional[int] = None,
    concurrency: Optional[int] = None,
    max_candidates: Optional[int] = None,
    auto_vision_on_scan: Optional[bool] = None,
    auto_vision_limit: Optional[int] = None,
    clear_key: bool = False,
) -> dict:
    cfg = load_vision_config()
    cfg["config_schema_version"] = CONFIG_SCHEMA_VERSION
    if clear_key:
        cfg["api_key"] = ""
    elif api_key is not None:
        clean_key = _clean_api_key(api_key)
        if clean_key:
            if len(clean_key) < 20 or any(ch.isspace() for ch in clean_key):
                raise ValueError(
                    "Gemini API Key chưa đúng định dạng (quá ngắn hoặc chứa khoảng trắng). "
                    "Hãy copy đầy đủ khóa từ Google AI Studio."
                )
            cfg["api_key"] = clean_key
    if model is not None:
        m = model.strip()
        if m not in ALLOWED_VISION_MODELS:
            raise ValueError(f"Model không hợp lệ. Chọn một trong: {', '.join(ALLOWED_VISION_MODELS)}")
        cfg["model"] = m
        cfg["model_pinned"] = True
    if speed_profile is not None:
        sp = speed_profile.strip()
        if sp not in SPEED_PROFILES:
            raise ValueError(f"Chế độ tốc độ không hợp lệ. Chọn: {', '.join(SPEED_PROFILES)}")
        cfg["speed_profile"] = sp
        if batch_size is None:
            cfg["batch_size"] = SPEED_PROFILES[sp]["batch_size"]
        if concurrency is None:
            cfg["concurrency"] = SPEED_PROFILES[sp]["concurrency"]
    if batch_size is not None:
        cfg["batch_size"] = max(1, min(20, int(batch_size)))
    if concurrency is not None:
        cfg["concurrency"] = max(1, min(8, int(concurrency)))
    if max_candidates is not None:
        cfg["max_candidates"] = max(10, min(500, int(max_candidates)))
    if auto_vision_on_scan is not None:
        cfg["auto_vision_on_scan"] = bool(auto_vision_on_scan)
    if auto_vision_limit is not None:
        cfg["auto_vision_limit"] = max(10, min(400, int(auto_vision_limit)))

    _write_json_atomic(VISION_CONFIG_FILE, cfg, chmod_secret=True)

    # Mirror into OS Credential Manager / Keyring when available & using default path
    if VISION_CONFIG_FILE == DEFAULT_VISION_CONFIG_FILE:
        if clear_key:
            _delete_keyring_key()
        elif cfg.get("api_key"):
            _write_keyring_key(cfg["api_key"])

    # Ensure a cleared key never resurrects from legacy repo-local .app_data/vision_config.json
    if clear_key and VISION_CONFIG_FILE == DEFAULT_VISION_CONFIG_FILE and LEGACY_VISION_CONFIG_FILE.exists():
        try:
            leg_raw = json.loads(LEGACY_VISION_CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(leg_raw, dict) and leg_raw.get("api_key"):
                leg_raw["api_key"] = ""
                _write_json_atomic(LEGACY_VISION_CONFIG_FILE, leg_raw, chmod_secret=True)
        except Exception:
            pass

    return get_vision_status()


REQUIRE_VISION_L2 = True
KEYRING_SERVICE = "LocHinhAnhPro"
KEYRING_ACCOUNT = "gemini_api_key"


def _keyring_available() -> bool:
    try:
        import keyring  # noqa: F401
        return True
    except Exception:
        return False


def _read_keyring_key() -> str:
    try:
        import keyring
        val = keyring.get_password(KEYRING_SERVICE, KEYRING_ACCOUNT) or ""
        return _clean_api_key(val)
    except Exception:
        return ""


def _write_keyring_key(key: str) -> bool:
    try:
        import keyring
        keyring.set_password(KEYRING_SERVICE, KEYRING_ACCOUNT, key)
        return True
    except Exception:
        return False


def _delete_keyring_key() -> None:
    try:
        import keyring
        keyring.delete_password(KEYRING_SERVICE, KEYRING_ACCOUNT)
    except Exception:
        pass


def resolve_api_key() -> tuple[str, str]:
    """Return (api_key, source): saved UI config -> OS keyring -> OS env vars."""
    cfg_key = load_vision_config().get("api_key") or ""
    if cfg_key:
        return cfg_key, "config"
    if VISION_CONFIG_FILE == DEFAULT_VISION_CONFIG_FILE:
        kr_key = _read_keyring_key()
        if kr_key:
            return kr_key, "keyring"
    for env_name in ("GEMINI_VISION_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        val = _clean_api_key(os.environ.get(env_name) or "")
        if val:
            return val, "env"
    return "", ""


def mask_api_key(key: str) -> str:
    k = (key or "").strip()
    if not k:
        return ""
    if len(k) <= 8:
        return "••••" + k[-2:]
    return f"{k[:4]}••••{k[-4:]}"


def get_vision_status() -> dict:
    cfg = load_vision_config()
    key, source = resolve_api_key()
    prof = SPEED_PROFILES.get(cfg["speed_profile"], SPEED_PROFILES[DEFAULT_SPEED_PROFILE])
    return {
        "sdk_installed": sdk_available(),
        "configured": bool(key) and sdk_available(),
        "require_vision_l2": REQUIRE_VISION_L2,
        "keyring_available": _keyring_available(),
        "has_key": bool(key),
        "has_saved_config_key": bool(cfg.get("api_key")) or (source == "keyring"),
        "key_source": source,
        "key_masked": mask_api_key(key),
        "config_path": str(VISION_CONFIG_FILE),
        "model": cfg["model"],
        "model_pinned": bool(cfg.get("model_pinned", False)),
        "allowed_models": list(ALLOWED_VISION_MODELS),
        "speed_profile": cfg["speed_profile"],
        "speed_profiles": SPEED_PROFILES,
        "use_mosaic": bool(prof.get("use_mosaic", False)),
        "fast_video_thumb": bool(prof.get("fast_video_thumb", True)),
        "batch_size": cfg["batch_size"],
        "concurrency": cfg["concurrency"],
        "max_candidates": cfg["max_candidates"],
        "auto_vision_on_scan": cfg["auto_vision_on_scan"],
        "auto_vision_limit": cfg["auto_vision_limit"],
        "cache_rows": count_vision_rows(),
    }


def check_vision_organize_gate(
    scan_result: ScanResult,
    folder_specs: Optional[list] = None,
) -> tuple[bool, str, int, int]:
    """Enforce mandatory Layer 2 AI Vision before allowing organization.

    Returns (ok, block_reason, analyzed_count, missing_count).
    """
    if folder_specs is not None:
        wanted: set[str] = set()
        for fs in folder_specs:
            fids = getattr(fs, "file_ids", None)
            if fids is None and isinstance(fs, dict):
                fids = fs.get("file_ids") or []
            for fid in fids or []:
                wanted.add(str(fid))
        target_items = [it for it in scan_result.items if it.id in wanted] if wanted else list(scan_result.items)
    else:
        target_items = list(scan_result.items)

    total = len(target_items)
    analyzed = sum(1 for it in target_items if it.vision_analyzed)
    missing = max(0, total - analyzed)

    st = get_vision_status()
    if not st["configured"]:
        return (
            False,
            "Chưa bật AI Lớp 2 (chưa gắn Gemini API Key). Hệ thống không cho phép phân loại bằng Lớp 1 để tránh xếp nhầm.",
            analyzed,
            missing,
        )
    if missing > 0:
        return (
            False,
            f"Còn {missing}/{total} tệp chưa được AI Lớp 2 nhìn nội dung thật. Hãy chạy 'Nhìn ảnh AI' cho đủ 100% trước khi phân loại.",
            analyzed,
            missing,
        )
    return (True, "", analyzed, 0)


def test_vision_connection(
    model_override: Optional[str] = None,
    client_factory: Optional[Callable[[str], object]] = None,
) -> dict:
    """Send a minimal Interactions ping to verify the configured Gemini API key really works."""
    cfg = load_vision_config()
    model = model_override if (model_override in ALLOWED_VISION_MODELS) else cfg["model"]
    key, source = resolve_api_key()
    if client_factory is None:
        if not sdk_available():
            return {
                "ok": False,
                "model": model,
                "message": "Chưa cài thư viện google-genai>=3.8.0.",
            }
        if not key:
            return {
                "ok": False,
                "model": model,
                "message": "Chưa có Gemini API Key. Hãy dán khóa vào ô rồi bấm Lưu key.",
            }
        client = _create_genai_client(key)
    else:
        client = client_factory(key)

    try:
        client.interactions.create(
            model=model,
            store=False,
            input="Reply OK",
        )
        return {
            "ok": True,
            "model": model,
            "key_masked": mask_api_key(key),
            "key_source": source,
            "message": f"Kết nối Gemini ({model}) thành công!",
        }
    except Exception as exc:
        return {
            "ok": False,
            "model": model,
            "key_masked": mask_api_key(key),
            "key_source": source,
            "message": _sanitize_error_message(exc, key),
        }


def clear_vision_cache_all() -> dict:
    removed = clear_vision_cache()
    return {"removed_rows": removed, "cache_rows": count_vision_rows()}


def _sanitize_error_message(exc: Exception, api_key: str) -> str:
    msg = str(exc) or exc.__class__.__name__
    if api_key and api_key in msg:
        msg = msg.replace(api_key, "[REDACTED]")
    msg = re.sub(r"AIza[0-9A-Za-z\-_]{20,}", "[REDACTED]", msg)
    msg = re.sub(r"AQ\.[0-9A-Za-z\-_]{20,}", "[REDACTED]", msg)
    low = msg.lower()
    if "api_key_invalid" in low or "invalid api key" in low or "401" in low or "403" in low:
        return "Gemini API Key không hợp lệ hoặc không có quyền truy cập model này. Kiểm tra lại khóa trong Tùy chọn Pro → AI Nhìn ảnh."
    if "quota" in low or "429" in low or "rate" in low:
        return "Đã chạm giới hạn tốc độ/quota Gemini API. Chờ vài giây rồi bấm 'Nhìn tiếp' hoặc chuyển sang chế độ 'Tiết kiệm Free Tier (1 luồng × lưới 16 ảnh)'."
    if len(msg) > 260:
        msg = msg[:260] + "…"
    return f"Lỗi Gemini Vision: {msg}"


def _create_genai_client(api_key: str, timeout_ms: int = 17_000):
    from google import genai
    try:
        return genai.Client(
            api_key=api_key,
            http_options={
                "timeout": int(timeout_ms),
                "retry_options": {"attempts": 1},
            },
        )
    except (TypeError, ValueError):
        try:
            return genai.Client(api_key=api_key, http_options={"timeout": int(timeout_ms)})
        except (TypeError, ValueError):
            return genai.Client(api_key=api_key)


class _ThreadClientPool:
    """Thread-local Gemini Client pool avoiding shared HTTP/2 connection contention across workers."""

    def __init__(
        self,
        api_key: str,
        client_factory: Optional[Callable[[str], object]] = None,
        timeout_ms: int = 17_000,
    ) -> None:
        self._api_key = api_key
        self._client_factory = client_factory
        self._timeout_ms = int(timeout_ms)
        self._tls = threading.local()
        self._shared_mock = client_factory("") if client_factory is not None else None

    def get(self):
        if self._client_factory is not None:
            return self._shared_mock
        client = getattr(self._tls, "client", None)
        if client is None:
            client = _create_genai_client(self._api_key, timeout_ms=self._timeout_ms)
            self._tls.client = client
        return client

    def reset_current(self):
        if self._client_factory is not None:
            return self._shared_mock
        old = getattr(self._tls, "client", None)
        if old is not None:
            try:
                close_fn = getattr(old, "close", None)
                if callable(close_fn):
                    close_fn()
            except Exception:
                pass
        self._tls.client = None
        return self.get()


def _default_request_timeout_s(model: str) -> float:
    """Per-request hard timeout in seconds tuned to each model's real latency."""
    if model == "gemini-3.1-flash-lite":
        return 15.0
    if model == "gemini-helium":
        return 25.0
    return 50.0


def _strip_json_fences(text: str) -> str:
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _fast_generation_config(model: str, max_output_tokens: int = 2400) -> dict:
    """Return lowest-latency supported thinking_level and safe output token cap."""
    level = "minimal" if model in ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite") else "low"
    return {"thinking_level": level, "max_output_tokens": int(max_output_tokens)}


def _sleep_cancelable(seconds: float, cancel_event: Optional[threading.Event]) -> bool:
    """Sleep up to `seconds`, returning True if cancelled early."""
    if cancel_event is None:
        time.sleep(seconds)
        return False
    return cancel_event.wait(timeout=seconds)


def _is_auth_error(exc: Exception) -> bool:
    low = str(exc).lower()
    return any(tok in low for tok in ("api_key_invalid", "invalid api key", "401", "403", "permission_denied"))


def _is_rate_limit_error(exc: Exception) -> bool:
    low = str(exc).lower()
    return any(tok in low for tok in ("429", "quota", "rate", "resource_exhausted"))


def _is_timeout_or_network_error(exc: Exception) -> bool:
    if isinstance(exc, TimeoutError):
        return True
    low = str(exc).lower()
    return any(
        tok in low
        for tok in (
            "timeout",
            "timed out",
            "readerror",
            "connecterror",
            "connection",
            "reset by peer",
            "broken pipe",
            "remoteprotocolerror",
            "eof",
            "ssl",
        )
    )


def _is_transient_batch_error(exc: Exception) -> bool:
    if _is_auth_error(exc):
        return False
    low = str(exc).lower()
    return (
        _is_timeout_or_network_error(exc)
        or _is_rate_limit_error(exc)
        or ("503" in low)
        or ("temporarily unavailable" in low)
    )


def _call_interactions_json(
    client,
    model: str,
    input_blocks: list[dict],
    schema: dict,
    on_rate_limit: Optional[Callable[[], None]] = None,
    cancel_event: Optional[threading.Event] = None,
    request_timeout_s: Optional[float] = None,
    max_output_tokens: int = 2400,
    on_reset_client: Optional[Callable[[], object]] = None,
) -> dict:
    last_exc: Optional[Exception] = None
    interaction = None
    use_gen_cfg = True
    use_timeout_opts = True
    gen_cfg = _fast_generation_config(model, max_output_tokens=max_output_tokens)
    eff_timeout = float(request_timeout_s if request_timeout_s is not None else _default_request_timeout_s(model))
    active_client = client
    for attempt in range(3):
        if cancel_event is not None and cancel_event.is_set():
            return {}
        try:
            kwargs = {
                "model": model,
                "store": False,
                "input": input_blocks,
                "response_format": {
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": schema,
                },
            }
            if use_gen_cfg and gen_cfg:
                kwargs["generation_config"] = gen_cfg
            if use_timeout_opts:
                kwargs["timeout"] = eff_timeout
                kwargs["automatic_continuation"] = False
            interaction = active_client.interactions.create(**kwargs)
            break
        except TypeError as exc:
            last_exc = exc
            msg = str(exc)
            if use_timeout_opts and ("timeout" in msg or "automatic_continuation" in msg):
                use_timeout_opts = False
                continue
            if use_gen_cfg and "generation_config" in msg:
                use_gen_cfg = False
                continue
            raise
        except Exception as exc:
            last_exc = exc
            low = str(exc).lower()
            if use_gen_cfg and ("thinking" in low or "generation_config" in low or "max_output_tokens" in low) and ("400" in low or "invalid" in low or "unsupported" in low):
                use_gen_cfg = False
                continue
            is_rate = _is_rate_limit_error(exc)
            if is_rate and on_rate_limit is not None:
                try:
                    on_rate_limit()
                except Exception:
                    pass
            is_timeout_or_net = _is_timeout_or_network_error(exc)
            is_transient = is_rate or is_timeout_or_net or ("temporarily unavailable" in low) or ("503" in low)
            if is_transient and attempt < 2:
                if is_timeout_or_net and on_reset_client is not None:
                    try:
                        reset_c = on_reset_client()
                        if reset_c is not None:
                            active_client = reset_c
                    except Exception:
                        pass
                if is_rate:
                    delay = 1.8 if attempt == 0 else 4.0
                elif is_timeout_or_net:
                    delay = 0.4
                else:
                    delay = 1.0 if attempt == 0 else 2.2
                if _sleep_cancelable(delay, cancel_event):
                    return {}
                continue
            raise
    if interaction is None and last_exc is not None:
        raise last_exc
    raw_text = _strip_json_fences(getattr(interaction, "output_text", "") or "")
    if not raw_text:
        return {}
    try:
        parsed = json.loads(raw_text)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", raw_text, flags=re.DOTALL)
        if m:
            try:
                parsed = json.loads(m.group(0))
                return parsed if isinstance(parsed, dict) else {}
            except Exception:
                pass
        return {}


RAW_THUMB_PASSTHROUGH_MAX_BYTES = 65_536


def _load_thumbnail_b64(item: MediaItem, max_side: int = 360) -> Optional[str]:
    src: Optional[Path] = THUMB_INDEX.get(item.id)
    if not src or not src.exists():
        cand = FILE_INDEX.get(item.id)
        if cand and cand.exists() and item.media_type == "image":
            src = cand
        else:
            return None
    try:
        # Zero-reencode fast path: cached scanner JPEG thumbnails are already <=360px
        if src.suffix.lower() in {".jpg", ".jpeg"} and src == THUMB_INDEX.get(item.id):
            try:
                if src.stat().st_size <= RAW_THUMB_PASSTHROUGH_MAX_BYTES:
                    return base64.b64encode(src.read_bytes()).decode("ascii")
            except OSError:
                pass

        with Image.open(src) as img:
            rgb = img.convert("RGB")
            w, h = rgb.size
            # Keep documents/tall screenshots sharper (384px) while regular photos use compact 320px
            eff_max = 384 if (min(w, h) > 0 and max(w, h) / min(w, h) >= 1.65) else min(max_side, 320)
            if max(w, h) > eff_max:
                rgb.thumbnail((eff_max, eff_max), Image.Resampling.BILINEAR)
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=74)
            return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return None


def _load_video_storyboard_b64(item: MediaItem) -> Optional[str]:
    """Decode up to 3 representative keyframes (15%, 50%, 82%) and stitch horizontally for accurate video AI Vision."""
    if item.media_type != "video":
        return None
    src = FILE_INDEX.get(item.id)
    if not src or not src.exists():
        return None
    try:
        import av

        frames: list[Image.Image] = []
        with av.open(str(src)) as container:
            vstream = next((s for s in container.streams if s.type == "video"), None)
            if vstream is None:
                return None
            dur_s = 0.0
            if vstream.duration is not None and vstream.time_base is not None:
                dur_s = float(vstream.duration * vstream.time_base)
            elif container.duration is not None:
                dur_s = float(container.duration) / float(av.time_base)
            if dur_s < 1.5:
                return None

            vstream.codec_context.skip_frame = "NONKEY"
            time_base = vstream.time_base
            if time_base is None or float(time_base) <= 0:
                return None

            target_h = 180
            max_w = 210
            seen_pts: set[int] = set()
            for ratio in (0.15, 0.50, 0.82):
                target_t = dur_s * ratio
                target_pts = int(target_t / float(time_base))
                try:
                    container.seek(target_pts, stream=vstream, any_frame=False, backward=True)
                except Exception:
                    continue
                for frame in container.decode(vstream):
                    if frame.pts is not None and frame.pts in seen_pts:
                        break
                    if frame.pts is not None:
                        seen_pts.add(frame.pts)
                    rgb = frame.to_image().convert("RGB")
                    w, h = rgb.size
                    if h > 0 and w > 0:
                        scale = min(target_h / h, max_w / w)
                        nw = max(1, int(round(w * scale)))
                        nh = max(1, int(round(h * scale)))
                        rgb = rgb.resize((nw, nh), Image.Resampling.BILINEAR)
                        frames.append(rgb)
                    break

        if len(frames) < 2:
            return None

        gap = 2
        total_w = sum(f.size[0] for f in frames) + gap * (len(frames) - 1)
        canvas_h = max(f.size[1] for f in frames)
        strip = Image.new("RGB", (total_w, canvas_h), (24, 24, 27))
        x = 0
        for f in frames:
            y = (canvas_h - f.size[1]) // 2
            strip.paste(f, (x, y))
            x += f.size[0] + gap

        buf = io.BytesIO()
        strip.save(buf, format="JPEG", quality=72)
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return None


def _load_visual_payload_b64(
    item: MediaItem,
    max_side: int = 360,
    use_video_storyboard: bool = True,
) -> tuple[Optional[str], bool]:
    """Return (jpeg_b64, is_storyboard). Videos use cached cover thumb in fast mode or 3-frame storyboard otherwise."""
    if item.media_type == "video" and use_video_storyboard:
        sb = _load_video_storyboard_b64(item)
        if sb:
            return sb, True
    return _load_thumbnail_b64(item, max_side=max_side), False


def _build_contact_sheet_b64(
    encoded_batch: list[tuple],
    cols: int = 4,
    cell: int = 256,
) -> tuple[str, int]:
    """Stitch up to 16 thumbnails into one numbered JPEG contact sheet (4x4) for ~4x faster & cheaper AI Vision."""
    count = len(encoded_batch)
    cols = max(1, min(cols, count))
    rows = (count + cols - 1) // cols
    canvas = Image.new("RGB", (cols * cell, rows * cell), (18, 18, 22))
    draw = ImageDraw.Draw(canvas)
    badge_h = 20

    for idx, raw_entry in enumerate(encoded_batch):
        it, b64, _is_sb = _unpack_batch_entry(raw_entry)
        r, c = divmod(idx, cols)
        x0, y0 = c * cell, r * cell
        draw.rectangle((x0, y0, x0 + cell - 1, y0 + cell - 1), outline=(45, 45, 52), width=1)
        try:
            with Image.open(io.BytesIO(base64.b64decode(b64))) as im:
                rgb = im.convert("RGB")
                rgb.thumbnail((cell - 4, cell - badge_h - 4), Image.Resampling.BILINEAR)
                px = x0 + (cell - rgb.width) // 2
                py = y0 + badge_h + 1 + (cell - badge_h - 2 - rgb.height) // 2
                canvas.paste(rgb, (px, py))
        except Exception:
            pass
        label = f"#{idx + 1}"
        badge_w = 34 if (idx + 1) < 10 else 42
        draw.rectangle((x0 + 2, y0 + 2, x0 + badge_w, y0 + badge_h - 1), fill=(217, 78, 40))
        draw.text((x0 + 6, y0 + 5), label, fill=(255, 255, 255))
        if it.media_type == "video":
            draw.rectangle((x0 + cell - 34, y0 + 2, x0 + cell - 2, y0 + badge_h - 1), fill=(35, 87, 137))
            draw.text((x0 + cell - 30, y0 + 5), "VID", fill=(255, 255, 255))

    buf = io.BytesIO()
    canvas.save(buf, format="JPEG", quality=76)
    raw = buf.getvalue()
    return base64.b64encode(raw).decode("ascii"), len(raw)


def _build_mosaic_input(
    encoded_batch: list[tuple],
    sheet_b64: str,
    mem_prompt: Optional[str] = None,
) -> list[dict]:
    """Build compact Interactions API input blocks for a single numbered contact-sheet image."""
    if mem_prompt is None:
        mem_prompt = build_few_shot_memory_prompt()
    mem_section = f"\nGu đã học (ưu tiên theo):\n{mem_prompt}\n" if mem_prompt else ""
    n_items = len(encoded_batch)
    cats_legend = ", ".join(f"{i}={name}" for i, name in enumerate(CANONICAL_CATEGORIES))
    resolution = "medium" if n_items <= 6 else "high"
    return [
        {
            "type": "text",
            "text": (
                f"Ảnh ghép lưới {n_items} ô đánh số #1..#{n_items} (nhãn VID là video). "
                f"Phân loại TỪNG Ô theo nội dung THẬT (không đoán bừa): {cats_legend}. "
                f"Trả JSON items:[{{n:1..{n_items}, c:0..5, cf:0..1, cap:mô tả ≤7 từ tiếng Việt, tags:[2-3 từ khóa ngắn]}}]. "
                "Nếu ô là hóa đơn/phiếu lương/tài liệu hoặc mờ khó nhìn, đặt cf thấp hơn 0.78 để hệ thống kiểm tra chi tiết."
                f"{mem_section}"
            ),
        },
        {
            "type": "image",
            "data": sheet_b64,
            "mime_type": "image/jpeg",
            "resolution": resolution,
        },
    ]


def _normalize_mosaic_response(encoded_batch: list[tuple], payload: dict) -> dict[str, dict]:
    """Normalize compact mosaic items ({n,c,cf,cap,tags}) into canonical per-item records keyed by item.id."""
    by_id: dict[str, dict] = {}
    for entry in payload.get("items") or []:
        if not isinstance(entry, dict):
            continue
        try:
            idx = int(entry.get("n") or 0)
        except (TypeError, ValueError):
            continue
        if not (1 <= idx <= len(encoded_batch)):
            continue
        rep, _b64, _is_sb = _unpack_batch_entry(encoded_batch[idx - 1])
        try:
            c_idx = int(entry.get("c", 5))
        except (TypeError, ValueError):
            c_idx = 5
        cat = CANONICAL_CATEGORIES[c_idx] if 0 <= c_idx < len(CANONICAL_CATEGORIES) else "Đồ họa & Khác"
        try:
            conf = max(0.0, min(1.0, float(entry.get("cf") if entry.get("cf") is not None else 0.85)))
        except (TypeError, ValueError):
            conf = 0.85
        cap = str(entry.get("cap") or "").strip()
        raw_tags = entry.get("tags") or []
        tags = [str(t).strip() for t in raw_tags if str(t).strip()][:5]
        by_id[rep.id] = {
            "id": rep.id,
            "category": cat,
            "confidence": conf,
            "caption_vi": cap,
            "tags_vi": tags,
            "ocr_text": "",
        }
    return by_id


def _build_chat_cache_rerank_input(
    visual_prompt: str,
    cached_reps: list[MediaItem],
    mem_prompt: Optional[str] = None,
) -> list[dict]:
    """Build zero-image text-only semantic rerank prompt from cached captions, tags, and OCR."""
    if mem_prompt is None:
        mem_prompt = build_few_shot_memory_prompt()
    mem_section = f"\nGu đã học:\n{mem_prompt}\n" if mem_prompt else ""
    lines = []
    for it in cached_reps:
        tags = ", ".join((it.vision_tags or [])[:6])
        ocr = (it.vision_ocr or "").replace("\n", " ")[:120]
        parts = [f"ID={it.id}", f"loại={it.content_category}", f"mô_tả={it.vision_caption or ''}"]
        if tags:
            parts.append(f"tag={tags}")
        if ocr:
            parts.append(f"ocr={ocr}")
        lines.append(" | ".join(parts))
    catalog = "\n".join(lines)
    return [
        {
            "type": "text",
            "text": (
                f"Lọc danh sách ảnh/video đã phân tích sau theo yêu cầu: \"{visual_prompt}\". "
                "Chỉ trả về các ID KHỚP RÕ (matches rỗng nếu không có). "
                "match_score: 0-1 (≥0.55 là khớp). match_reason_vi: ≤12 từ tiếng Việt. "
                "suggested_folder_name: 2-5 từ tiếng Việt không dấu gạch chéo."
                f"{mem_section}\nDANH SÁCH:\n{catalog}"
            ),
        }
    ]


def _dedupe_by_pair(items: list[MediaItem]) -> tuple[list[MediaItem], dict[str, list[MediaItem]]]:
    """Select one visual representative per RAW+JPG / Live Photo pair to halve API calls."""
    from .camera_formats import RAW_EXTS

    groups: dict[str, list[MediaItem]] = {}
    singles: list[MediaItem] = []
    for it in items:
        if it.pair_group_id:
            groups.setdefault(it.pair_group_id, []).append(it)
        else:
            singles.append(it)

    reps: list[MediaItem] = []
    rep_map: dict[str, list[MediaItem]] = {}
    for it in singles:
        reps.append(it)
        rep_map[it.id] = [it]

    for members in groups.values():
        def _rank(m: MediaItem) -> tuple[int, int]:
            is_img = 0 if m.media_type == "image" else 1
            is_raw = 1 if (m.ext or "").lower() in RAW_EXTS else 0
            return (is_img, is_raw)

        ordered = sorted(members, key=_rank)
        rep = ordered[0]
        reps.append(rep)
        rep_map[rep.id] = ordered

    return reps, rep_map


def _dedupe_visual_representatives(
    items: list[MediaItem],
) -> tuple[list[MediaItem], dict[str, list[MediaItem]], int]:
    """Collapse BOTH RAW+JPG/Live pairs AND duplicate/burst groups to 1 representative per visual cluster."""
    from .camera_formats import RAW_EXTS

    pair_reps, pair_map = _dedupe_by_pair(items)
    dup_clusters: dict[tuple[str, str], list[MediaItem]] = {}
    unclustered: list[MediaItem] = []

    for rep in pair_reps:
        if rep.dup_group_id:
            dup_clusters.setdefault((rep.dup_group_id, rep.media_type), []).append(rep)
        else:
            unclustered.append(rep)

    final_reps: list[MediaItem] = []
    final_map: dict[str, list[MediaItem]] = {}
    for rep in unclustered:
        final_reps.append(rep)
        final_map[rep.id] = list(pair_map.get(rep.id, [rep]))

    for cluster_reps in dup_clusters.values():
        def _dup_rank(m: MediaItem) -> tuple[int, int, int]:
            not_best = 0 if m.dup_keep_best else 1
            is_img = 0 if m.media_type == "image" else 1
            is_raw = 1 if (m.ext or "").lower() in RAW_EXTS else 0
            return (not_best, is_img, is_raw)

        ordered = sorted(cluster_reps, key=_dup_rank)
        winner = ordered[0]
        merged: list[MediaItem] = []
        seen_ids: set[str] = set()
        for r in ordered:
            for member in pair_map.get(r.id, [r]):
                if member.id not in seen_ids:
                    seen_ids.add(member.id)
                    merged.append(member)
        final_reps.append(winner)
        final_map[winner.id] = merged

    saved = max(0, len(items) - len(final_reps))
    return final_reps, final_map, saved


def _build_cache_rows_and_hydrate(
    rep: MediaItem,
    companions: list[MediaItem],
    model: str,
    entry: dict,
) -> tuple[list[MediaItem], list[dict]]:
    cat = str(entry.get("category") or "").strip()
    if cat not in CANONICAL_CATEGORIES:
        cat = rep.content_category if rep.content_category in CANONICAL_CATEGORIES else "Đồ họa & Khác"
    conf = max(0.0, min(1.0, float(entry.get("confidence") or 0.85)))
    caption = str(entry.get("caption_vi") or "").strip()
    tags_raw = entry.get("tags_vi") or []
    tags = [str(t).strip() for t in tags_raw if str(t).strip()][:8]
    ocr = str(entry.get("ocr_text") or "").strip()[:400]

    rec = {
        "model": model,
        "category": cat,
        "confidence": conf,
        "caption_vi": caption,
        "tags_vi": tags,
        "ocr_text": ocr,
    }

    cache_rows = []
    for member in companions:
        apply_vision_record_to_item(member, rec)
        ck = CACHE_KEY_INDEX.get(member.id) or ""
        if ck:
            cache_rows.append(
                {
                    "cache_key": ck,
                    "dhash": member.dhash or "",
                    "model": model,
                    "category": cat,
                    "confidence": conf,
                    "caption_vi": caption,
                    "tags_vi": tags,
                    "ocr_text": ocr,
                }
            )
    return companions, cache_rows


def _persist_and_hydrate(
    rep: MediaItem,
    companions: list[MediaItem],
    model: str,
    entry: dict,
) -> list[MediaItem]:
    members, cache_rows = _build_cache_rows_and_hydrate(rep, companions, model, entry)
    if cache_rows:
        put_vision_batch(cache_rows)
    return members


def _persist_batch_results(
    rep_batch: list[MediaItem],
    by_id: dict[str, dict],
    rep_map: dict[str, list[MediaItem]],
    model: str,
) -> list[MediaItem]:
    """Hydrate all items in a batch and flush ONE single batched SQLite transaction."""
    all_members: list[MediaItem] = []
    all_cache_rows: list[dict] = []
    for rep in rep_batch:
        entry = by_id.get(rep.id)
        if not entry:
            continue
        members, cache_rows = _build_cache_rows_and_hydrate(rep, rep_map.get(rep.id, [rep]), model, entry)
        all_members.extend(members)
        all_cache_rows.extend(cache_rows)
    if all_cache_rows:
        put_vision_batch(all_cache_rows)
    return all_members


def _unpack_batch_entry(entry: tuple) -> tuple[MediaItem, str, bool]:
    if len(entry) >= 3:
        return entry[0], entry[1], bool(entry[2])
    return entry[0], entry[1], False


def _build_index_input(batch: list[tuple], mem_prompt: Optional[str] = None) -> list[dict]:
    if mem_prompt is None:
        mem_prompt = build_few_shot_memory_prompt()
    mem_section = (
        f"\nGu đã học (ưu tiên theo):\n{mem_prompt}\n"
        if mem_prompt
        else ""
    )
    blocks: list[dict] = [
        {
            "type": "text",
            "text": (
                "Phân loại ảnh/video theo nội dung THẬT (không đoán từ tên file). "
                "Trả JSON đúng schema cho từng ITEM_ID: "
                "category (1 trong 6 nhóm), confidence (0-1), "
                "caption_vi (ngắn gọn ≤12 từ tiếng Việt mô tả đúng thứ thấy trong ảnh), "
                "tags_vi (3-5 từ khóa tiếng Việt ngắn), "
                "ocr_text (chữ/số nổi bật nếu có hóa đơn/phiếu/màn hình, else rỗng)."
                f"{mem_section}"
            ),
        }
    ]
    for raw_entry in batch:
        it, b64, is_sb = _unpack_batch_entry(raw_entry)
        kind_lbl = "video 3 khung" if (it.media_type == "video" and is_sb) else ("video" if it.media_type == "video" else "ảnh")
        blocks.append({"type": "text", "text": f"ID={it.id} ({kind_lbl})"})
        blocks.append(
            {
                "type": "image",
                "data": b64,
                "mime_type": "image/jpeg",
                "resolution": "low",
            }
        )
    return blocks


def _build_chat_match_input(visual_prompt: str, batch: list[tuple], mem_prompt: Optional[str] = None) -> list[dict]:
    if mem_prompt is None:
        mem_prompt = build_few_shot_memory_prompt()
    mem_section = (
        f"\nGu đã học (ưu tiên theo):\n{mem_prompt}\n"
        if mem_prompt
        else ""
    )
    blocks: list[dict] = [
        {
            "type": "text",
            "text": (
                f"Lọc ảnh theo nội dung THẬT (không dựa tên file). Yêu cầu: \"{visual_prompt}\". "
                "Với mỗi ID trả về: matches_query (true chỉ khi khớp rõ), match_score (0-1, ≥0.55 khớp), "
                "match_reason_vi (≤12 từ), category, confidence, caption_vi (≤12 từ), tags_vi (3-5 từ), ocr_text. "
                "suggested_folder_name: 2-5 từ tiếng Việt không dấu gạch chéo."
                f"{mem_section}"
            ),
        }
    ]
    for raw_entry in batch:
        it, b64, is_sb = _unpack_batch_entry(raw_entry)
        kind_lbl = "video 3 khung" if (it.media_type == "video" and is_sb) else ("video" if it.media_type == "video" else "ảnh")
        blocks.append({"type": "text", "text": f"ID={it.id} ({kind_lbl})"})
        blocks.append(
            {
                "type": "image",
                "data": b64,
                "mime_type": "image/jpeg",
                "resolution": "low",
            }
        )
    return blocks


def _chunk_list(seq: list, size: int) -> list[list]:
    return [seq[i : i + size] for i in range(0, len(seq), size)]


def _encode_batch_parallel(
    rep_batch: list[MediaItem],
    max_side: int = 360,
    use_video_storyboard: bool = True,
) -> list[tuple[MediaItem, str, bool]]:
    """Encode thumbnails/storyboards for one batch in parallel across CPU worker threads."""
    if not rep_batch:
        return []
    if len(rep_batch) == 1:
        b64, is_sb = _load_visual_payload_b64(rep_batch[0], max_side=max_side, use_video_storyboard=use_video_storyboard)
        return [(rep_batch[0], b64, is_sb)] if b64 else []

    def _one(rep: MediaItem) -> Optional[tuple[MediaItem, str, bool]]:
        b64, is_sb = _load_visual_payload_b64(rep, max_side=max_side, use_video_storyboard=use_video_storyboard)
        return (rep, b64, is_sb) if b64 else None

    out: list[tuple[MediaItem, str, bool]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, len(rep_batch))) as enc_pool:
        for res in enc_pool.map(_one, rep_batch):
            if res is not None:
                out.append(res)
    return out


def estimate_vision_index(
    scan_result: ScanResult,
    force: bool = False,
    limit: Optional[int] = None,
    model_override: Optional[str] = None,
) -> dict:
    """Return fast zero-API pre-scan estimate (unique reps, dedup savings, mosaic ETA, approx cost)."""
    cfg = load_vision_config()
    model = model_override if (model_override in ALLOWED_VISION_MODELS) else cfg["model"]
    batch_size = int(cfg["batch_size"])
    concurrency = int(cfg["concurrency"])
    speed_profile = str(cfg["speed_profile"])
    prof = SPEED_PROFILES.get(speed_profile, SPEED_PROFILES[DEFAULT_SPEED_PROFILE])
    use_mosaic = bool(prof.get("use_mosaic", False))

    total_items = len(scan_result.items)
    already_cached = sum(1 for it in scan_result.items if it.vision_analyzed)
    target_items = scan_result.items if force else [it for it in scan_result.items if not it.vision_analyzed]
    reps, _rep_map, dedup_saved = _dedupe_visual_representatives(target_items)
    selected_reps = reps[:limit] if (limit is not None and limit > 0) else reps
    unique_reps = len(selected_reps)
    batches = (unique_reps + batch_size - 1) // batch_size if unique_reps else 0

    if model == "gemini-3.1-flash-lite":
        per_wave_low, per_wave_high = (2.4, 4.8) if use_mosaic else (2.5, 4.5)
    elif model == "gemini-3.5-flash-lite":
        per_wave_low, per_wave_high = (12.0, 25.0)
    else:
        per_wave_low, per_wave_high = (3.5, 6.0)

    waves = (batches + max(1, concurrency) - 1) // max(1, concurrency) if batches else 0
    est_low = max(1, int(round(waves * per_wave_low))) if unique_reps else 0
    est_high = max(est_low, int(round(waves * per_wave_high))) if unique_reps else 0

    base_rate = 0.00008 if model == "gemini-3.1-flash-lite" else (0.00012 if model == "gemini-3.5-flash-lite" else 0.00035)
    rate_per_img = (base_rate * 0.31) if (use_mosaic and unique_reps >= MOSAIC_MIN_BATCH) else base_rate
    est_cost = round(unique_reps * rate_per_img, 4)

    return {
        "total_items": total_items,
        "already_cached": already_cached,
        "to_analyze_items": len(target_items),
        "unique_reps": unique_reps,
        "total_unique_reps": len(reps),
        "dedup_saved": dedup_saved,
        "batches": batches,
        "batch_size": batch_size,
        "concurrency": concurrency,
        "speed_profile": speed_profile,
        "speed_label": prof.get("label", speed_profile),
        "use_mosaic": use_mosaic,
        "model": model,
        "estimated_seconds_low": est_low,
        "estimated_seconds_high": est_high,
        "estimated_cost_usd": est_cost,
    }


def index_scan_vision_stream(
    scan_result: ScanResult,
    force: bool = False,
    model_override: Optional[str] = None,
    limit: Optional[int] = None,
    client_factory: Optional[Callable[[str], object]] = None,
    job_id: Optional[str] = None,
    concurrency_override: Optional[int] = None,
) -> Iterator[str]:
    """Stream NDJSON progress with 4x4 contact-sheet mosaic, fast video thumbs, Pass-2 auto-verify, and cancel/resume."""
    cfg = load_vision_config()
    model = model_override if (model_override in ALLOWED_VISION_MODELS) else cfg["model"]
    speed_profile = str(cfg["speed_profile"])
    prof = SPEED_PROFILES.get(speed_profile, SPEED_PROFILES[DEFAULT_SPEED_PROFILE])
    use_mosaic = bool(prof.get("use_mosaic", False))
    mosaic_cols = int(prof.get("mosaic_cols", 4))
    mosaic_cell = int(prof.get("mosaic_cell", 256))
    auto_verify = bool(prof.get("auto_verify_low_conf", False))
    fast_video_thumb = bool(prof.get("fast_video_thumb", True))
    batch_size = int(cfg["batch_size"])
    max_workers = max(1, min(8, int(concurrency_override if concurrency_override is not None else cfg["concurrency"])))
    run_job_id = (job_id or f"vis_{uuid.uuid4().hex[:10]}").strip()

    if client_factory is None:
        if not sdk_available():
            yield json.dumps(
                {
                    "type": "error",
                    "code": "no_sdk",
                    "message": "Chưa cài thư viện google-genai>=3.8.0. Chạy: pip install -U 'google-genai>=3.8.0'.",
                },
                ensure_ascii=False,
            ) + "\n"
            return
        api_key, _src = resolve_api_key()
        if not api_key:
            yield json.dumps(
                {
                    "type": "error",
                    "code": "no_api_key",
                    "message": "Chưa cấu hình Gemini API Key cho Lớp 2 — bấm Tùy chọn Pro → AI Nhìn ảnh để nhập khóa.",
                },
                ensure_ascii=False,
            ) + "\n"
            return
    else:
        api_key = ""
    client_pool = _ThreadClientPool(
        api_key,
        client_factory=client_factory,
        timeout_ms=int(_default_request_timeout_s(model) * 1000) + 2000,
    )

    target_items = scan_result.items if force else [it for it in scan_result.items if not it.vision_analyzed]
    reps, rep_map, dedup_saved = _dedupe_visual_representatives(target_items)
    if limit is not None and limit > 0:
        selected_reps = reps[:limit]
        remaining_unanalyzed = max(0, len(reps) - len(selected_reps))
    else:
        selected_reps = reps
        remaining_unanalyzed = 0

    total_reps = len(selected_reps)
    if total_reps == 0:
        apply_learned_memory_to_items(scan_result.items)
        recompute_scan_summary(scan_result)
        yield json.dumps(
            {
                "type": "done",
                "job_id": run_job_id,
                "model": model,
                "mode": "single",
                "analyzed_count": 0,
                "verified_count": 0,
                "total_reps": 0,
                "dedup_saved": dedup_saved,
                "remaining_unanalyzed": remaining_unanalyzed,
                "cache_rows": count_vision_rows(),
                "scan": scan_result.model_dump(mode="json"),
            },
            ensure_ascii=False,
        ) + "\n"
        return

    run_mode = "mosaic" if (use_mosaic and total_reps >= MOSAIC_MIN_BATCH) else "single"
    rep_batches = _chunk_list(selected_reps, batch_size)
    mem_prompt = build_few_shot_memory_prompt()
    cancel_event = threading.Event()
    throttle_lock = threading.Lock()
    active_limit = [min(max_workers, len(rep_batches))]
    errors: list[str] = []

    def _on_rate_limit() -> None:
        with throttle_lock:
            if active_limit[0] > 4:
                active_limit[0] = 4
            elif active_limit[0] > 2:
                active_limit[0] = 2
            elif active_limit[0] > 1:
                active_limit[0] = 1

    with _JOBS_LOCK:
        _ACTIVE_VISION_JOBS[run_job_id] = cancel_event

    t_start = time.perf_counter()
    yield json.dumps(
        {
            "type": "start",
            "job_id": run_job_id,
            "model": model,
            "mode": run_mode,
            "total_reps": total_reps,
            "batches": len(rep_batches),
            "dedup_saved": dedup_saved,
            "concurrency": active_limit[0],
            "remaining_unanalyzed": remaining_unanalyzed,
        },
        ensure_ascii=False,
    ) + "\n"

    def _run_rep_batch(rep_batch: list[MediaItem]) -> tuple[list[MediaItem], dict[str, dict], bool]:
        if cancel_event.is_set():
            return [], {}, False
        encoded_batch = _encode_batch_parallel(
            rep_batch,
            max_side=360,
            use_video_storyboard=not fast_video_thumb,
        )
        if not encoded_batch or cancel_event.is_set():
            return [r for r in rep_batch], {}, False

        if use_mosaic and len(encoded_batch) >= MOSAIC_MIN_BATCH:
            sheet_b64, _byte_len = _build_contact_sheet_b64(
                encoded_batch,
                cols=mosaic_cols,
                cell=mosaic_cell,
            )
            blocks = _build_mosaic_input(encoded_batch, sheet_b64, mem_prompt=mem_prompt)
            try:
                payload = _call_interactions_json(
                    client_pool.get(),
                    model,
                    blocks,
                    _MOSAIC_BATCH_SCHEMA,
                    on_rate_limit=_on_rate_limit,
                    cancel_event=cancel_event,
                    max_output_tokens=2048,
                    on_reset_client=client_pool.reset_current,
                )
            except Exception as exc:
                if not _is_transient_batch_error(exc):
                    raise
                with throttle_lock:
                    errors.append(_sanitize_error_message(exc, api_key))
                return [e[0] for e in encoded_batch], {}, True
            return [e[0] for e in encoded_batch], _normalize_mosaic_response(encoded_batch, payload), True

        blocks = _build_index_input(encoded_batch, mem_prompt=mem_prompt)
        try:
            payload = _call_interactions_json(
                client_pool.get(),
                model,
                blocks,
                _INDEX_BATCH_SCHEMA,
                on_rate_limit=_on_rate_limit,
                cancel_event=cancel_event,
                max_output_tokens=3072,
                on_reset_client=client_pool.reset_current,
            )
        except Exception as exc:
            if not _is_transient_batch_error(exc):
                raise
            with throttle_lock:
                errors.append(_sanitize_error_message(exc, api_key))
            return [e[0] for e in encoded_batch], {}, False
        by_id = {
            str(e.get("id")): e
            for e in (payload.get("items") or [])
            if isinstance(e, dict) and e.get("id")
        }
        return [e[0] for e in encoded_batch], by_id, False

    def _run_verify_batch(rep_batch: list[MediaItem]) -> tuple[list[MediaItem], dict[str, dict]]:
        if cancel_event.is_set():
            return [], {}
        encoded_batch = _encode_batch_parallel(
            rep_batch,
            max_side=360,
            use_video_storyboard=not fast_video_thumb,
        )
        if not encoded_batch or cancel_event.is_set():
            return [r for r in rep_batch], {}
        blocks = _build_index_input(encoded_batch, mem_prompt=mem_prompt)
        try:
            payload = _call_interactions_json(
                client_pool.get(),
                model,
                blocks,
                _INDEX_BATCH_SCHEMA,
                on_rate_limit=_on_rate_limit,
                cancel_event=cancel_event,
                max_output_tokens=3072,
                on_reset_client=client_pool.reset_current,
            )
        except Exception as exc:
            if not _is_transient_batch_error(exc):
                raise
            with throttle_lock:
                errors.append(_sanitize_error_message(exc, api_key))
            return [e[0] for e in encoded_batch], {}
        by_id = {
            str(e.get("id")): e
            for e in (payload.get("items") or [])
            if isinstance(e, dict) and e.get("id")
        }
        return [e[0] for e in encoded_batch], by_id

    done_reps = 0
    verified_count = 0
    analyzed_member_ids: set[str] = set()
    pass1_conf_by_id: dict[str, float] = {}
    was_cancelled = False
    next_idx = 0

    try:
        # Pass 1: Pipelined parallel classification (4x4 mosaic or single-image)
        if len(rep_batches) == 1:
            rep_batch = rep_batches[0]
            if cancel_event.is_set():
                was_cancelled = True
            else:
                ok_reps, by_id, _used_m = _run_rep_batch(rep_batch)
                if cancel_event.is_set():
                    was_cancelled = True
                else:
                    for rid, rec in by_id.items():
                        try:
                            pass1_conf_by_id[rid] = float(rec.get("confidence") if rec.get("confidence") is not None else 0.85)
                        except (TypeError, ValueError):
                            pass1_conf_by_id[rid] = 0.85
                    updated = _persist_batch_results(ok_reps, by_id, rep_map, model)
                    for m in updated:
                        analyzed_member_ids.add(m.id)
                    done_reps += len(rep_batch)
                    elapsed_s = max(0.01, time.perf_counter() - t_start)
                    ips = done_reps / elapsed_s
                    eta_s = max(0, int(round((total_reps - done_reps) / max(0.1, ips))))
                    yield json.dumps(
                        {
                            "type": "progress",
                            "job_id": run_job_id,
                            "phase": "pass1",
                            "mode": run_mode,
                            "done": done_reps,
                            "total": total_reps,
                            "analyzed_members": len(analyzed_member_ids),
                            "elapsed_s": round(elapsed_s, 2),
                            "items_per_sec": round(ips, 1),
                            "eta_seconds": eta_s,
                            "active_workers": active_limit[0],
                            "model": model,
                        },
                        ensure_ascii=False,
                    ) + "\n"
        else:
            pool = concurrent.futures.ThreadPoolExecutor(max_workers=min(max_workers, len(rep_batches)))
            in_flight: dict[concurrent.futures.Future, list[MediaItem]] = {}
            try:
                while (next_idx < len(rep_batches) or in_flight):
                    while (
                        not cancel_event.is_set()
                        and next_idx < len(rep_batches)
                        and len(in_flight) < active_limit[0]
                    ):
                        if client_factory is None and next_idx > 0 and len(rep_batches) >= 6:
                            if _sleep_cancelable(0.2, cancel_event):
                                break
                        rb = rep_batches[next_idx]
                        next_idx += 1
                        fut = pool.submit(_run_rep_batch, rb)
                        in_flight[fut] = rb

                    if not in_flight:
                        if cancel_event.is_set():
                            was_cancelled = True
                        break

                    done_futs, _pending = concurrent.futures.wait(
                        list(in_flight.keys()),
                        timeout=0.5,
                        return_when=concurrent.futures.FIRST_COMPLETED,
                    )
                    if not done_futs:
                        if cancel_event.is_set():
                            was_cancelled = True
                            break
                        continue

                    for fut in done_futs:
                        rb = in_flight.pop(fut)
                        ok_reps, by_id, _used_m = fut.result()
                        if not by_id and cancel_event.is_set():
                            was_cancelled = True
                            continue
                        for rid, rec in by_id.items():
                            try:
                                pass1_conf_by_id[rid] = float(rec.get("confidence") if rec.get("confidence") is not None else 0.85)
                            except (TypeError, ValueError):
                                pass1_conf_by_id[rid] = 0.85
                        updated = _persist_batch_results(ok_reps, by_id, rep_map, model)
                        for m in updated:
                            analyzed_member_ids.add(m.id)
                        done_reps += len(rb)

                        elapsed_s = max(0.01, time.perf_counter() - t_start)
                        ips = done_reps / elapsed_s
                        eta_s = max(0, int(round((total_reps - done_reps) / max(0.1, ips))))
                        with throttle_lock:
                            curr_w = active_limit[0]
                        yield json.dumps(
                            {
                                "type": "progress",
                                "job_id": run_job_id,
                                "phase": "pass1",
                                "mode": run_mode,
                                "done": done_reps,
                                "total": total_reps,
                                "analyzed_members": len(analyzed_member_ids),
                                "elapsed_s": round(elapsed_s, 2),
                                "items_per_sec": round(ips, 1),
                                "eta_seconds": eta_s,
                                "active_workers": curr_w,
                                "model": model,
                            },
                            ensure_ascii=False,
                        ) + "\n"

                    if cancel_event.is_set():
                        was_cancelled = True
                        break
            finally:
                pool.shutdown(wait=not was_cancelled, cancel_futures=was_cancelled)

        # Pass 2: Auto-Verify missed, low-confidence, and document/receipt items (single-image detail + OCR)
        if use_mosaic and auto_verify and not was_cancelled and not cancel_event.is_set():
            missed_reps = [r for r in selected_reps if not r.vision_analyzed]
            missed_ids = {r.id for r in missed_reps}
            docs_count = sum(1 for r in selected_reps if r.content_category == "Tài liệu & Hóa đơn")
            pure_docs_folder = total_reps > 0 and (docs_count / total_reps) > 0.35
            verify_extra: list[MediaItem] = []
            for r in selected_reps:
                if r.id in missed_ids:
                    continue
                eff_conf = pass1_conf_by_id.get(r.id, r.content_confidence)
                low_conf = eff_conf < AUTO_VERIFY_CONFIDENCE_THRESHOLD
                needs_doc_ocr = (
                    r.content_category == "Tài liệu & Hóa đơn"
                    and not r.vision_ocr
                    and (not pure_docs_folder or eff_conf < 0.85)
                )
                if low_conf or needs_doc_ocr:
                    verify_extra.append(r)

            extra_cap = max(8, int(total_reps * 0.25))
            verify_reps = missed_reps + verify_extra[:extra_cap]
            if verify_reps:
                v_batches = _chunk_list(verify_reps, 12)
                v_done = 0
                v_total = len(verify_reps)
                v_next = 0
                v_workers = max(1, min(2, active_limit[0], len(v_batches)))
                v_pool = concurrent.futures.ThreadPoolExecutor(max_workers=v_workers)
                v_in_flight: dict[concurrent.futures.Future, list[MediaItem]] = {}
                try:
                    while v_next < len(v_batches) or v_in_flight:
                        while (
                            not cancel_event.is_set()
                            and v_next < len(v_batches)
                            and len(v_in_flight) < min(v_workers, active_limit[0])
                        ):
                            vb = v_batches[v_next]
                            v_next += 1
                            v_in_flight[v_pool.submit(_run_verify_batch, vb)] = vb
                        if not v_in_flight:
                            if cancel_event.is_set():
                                was_cancelled = True
                            break
                        done_futs, _pending = concurrent.futures.wait(
                            list(v_in_flight.keys()),
                            timeout=0.5,
                            return_when=concurrent.futures.FIRST_COMPLETED,
                        )
                        if not done_futs:
                            if cancel_event.is_set():
                                was_cancelled = True
                                break
                            continue
                        for fut in done_futs:
                            vb = v_in_flight.pop(fut)
                            ok_reps, by_id = fut.result()
                            if not by_id and cancel_event.is_set():
                                was_cancelled = True
                                continue
                            updated = _persist_batch_results(ok_reps, by_id, rep_map, model)
                            for m in updated:
                                analyzed_member_ids.add(m.id)
                            v_done += len(vb)
                            verified_count += sum(1 for r in ok_reps if r.id in by_id)
                            elapsed_s = max(0.01, time.perf_counter() - t_start)
                            yield json.dumps(
                                {
                                    "type": "progress",
                                    "job_id": run_job_id,
                                    "phase": "verify",
                                    "mode": "single",
                                    "verify_done": v_done,
                                    "verify_total": v_total,
                                    "done": done_reps,
                                    "total": total_reps,
                                    "analyzed_members": len(analyzed_member_ids),
                                    "elapsed_s": round(elapsed_s, 2),
                                    "active_workers": min(v_workers, active_limit[0]),
                                    "model": model,
                                },
                                ensure_ascii=False,
                            ) + "\n"
                        if cancel_event.is_set():
                            was_cancelled = True
                            break
                finally:
                    v_pool.shutdown(wait=not was_cancelled, cancel_futures=was_cancelled)
    except Exception as exc:
        err_msg = _sanitize_error_message(exc, api_key)
        errors.append(err_msg)
        yield json.dumps({"type": "error", "code": "api_error", "message": err_msg}, ensure_ascii=False) + "\n"
        return
    finally:
        with _JOBS_LOCK:
            _ACTIVE_VISION_JOBS.pop(run_job_id, None)

    apply_learned_memory_to_items(scan_result.items)
    recompute_scan_summary(scan_result)
    elapsed_total = round(time.perf_counter() - t_start, 2)
    still_missing = sum(1 for it in scan_result.items if not it.vision_analyzed)
    analyzed_members = len(analyzed_member_ids)
    if not was_cancelled and analyzed_members == 0 and errors:
        yield json.dumps({"type": "error", "code": "api_error", "message": errors[0]}, ensure_ascii=False) + "\n"
        return
    if was_cancelled:
        yield json.dumps(
            {
                "type": "cancelled",
                "job_id": run_job_id,
                "model": model,
                "mode": run_mode,
                "done": done_reps,
                "total": total_reps,
                "analyzed_count": analyzed_members,
                "verified_count": verified_count,
                "remaining_unanalyzed": still_missing,
                "elapsed_s": elapsed_total,
                "cache_rows": count_vision_rows(),
                "scan": scan_result.model_dump(mode="json"),
            },
            ensure_ascii=False,
        ) + "\n"
        return

    yield json.dumps(
        {
            "type": "done",
            "job_id": run_job_id,
            "model": model,
            "mode": run_mode,
            "analyzed_count": analyzed_members,
            "verified_count": verified_count,
            "total_reps": total_reps,
            "dedup_saved": dedup_saved,
            "elapsed_s": elapsed_total,
            "remaining_unanalyzed": max(remaining_unanalyzed, still_missing),
            "cache_rows": count_vision_rows(),
            "errors": errors,
            "scan": scan_result.model_dump(mode="json"),
        },
        ensure_ascii=False,
    ) + "\n"


def run_vision_chat_filter_stream(
    scan_result: ScanResult,
    query: str,
    criteria_override: Optional[dict] = None,
    folder_name_override: Optional[str] = None,
    model_override: Optional[str] = None,
    use_vision: bool = True,
    client_factory: Optional[Callable[[str], object]] = None,
) -> Iterator[str]:
    """Hybrid Layer 1 metadata pre-filter + cache-first text semantic rerank + parallel Layer 2 Vision stream."""
    t0 = time.perf_counter()
    cfg = load_vision_config()
    model = model_override if (model_override in ALLOWED_VISION_MODELS) else cfg["model"]
    prof = SPEED_PROFILES.get(str(cfg["speed_profile"]), SPEED_PROFILES[DEFAULT_SPEED_PROFILE])
    fast_video_thumb = bool(prof.get("fast_video_thumb", True))
    batch_size = int(cfg["batch_size"])
    max_workers = max(1, min(8, int(cfg["concurrency"])))
    max_candidates = int(cfg["max_candidates"])

    if criteria_override is not None:
        criteria = copy.deepcopy(criteria_override)
    else:
        criteria = parse_vietnamese_query(query)

    meta_criteria, visual_prompt, has_visual_intent = extract_visual_query_parts(query, criteria)

    # Short-circuit 1: Layer 1 offline only if toggle is off or query has no visual content intent
    if not use_vision or not has_visual_intent:
        resp = run_nl_filter(
            scan_result,
            query=query,
            criteria_override=criteria_override,
            folder_name_override=folder_name_override,
        )
        yield json.dumps({"type": "result", "response": resp.model_dump(mode="json")}, ensure_ascii=False) + "\n"
        return

    # Short-circuit 2: Stage A metadata pre-filter (saves API calls!)
    meta_chips = build_criteria_chips(meta_criteria)
    all_chips = build_criteria_chips(criteria)
    if meta_chips:
        candidates = match_items_by_criteria(scan_result.items, meta_criteria)
    else:
        candidates = list(scan_result.items)

    if not candidates:
        relaxed_hint = ""
        best_chip: Optional[NLCriteriaChip] = None
        best_count = 0
        for ch in meta_chips:
            if ch.key == "media_type":
                continue
            alt = _drop_chip_from_criteria(meta_criteria, ch)
            cnt = len(match_items_by_criteria(scan_result.items, alt)) if build_criteria_chips(alt) else len(scan_result.items)
            if cnt > best_count:
                best_count = cnt
                best_chip = ch
        if best_chip and best_count > 0:
            relaxed_hint = f"Không có tệp khớp điều kiện phụ — bỏ chip '{best_chip.label}' sẽ còn {best_count} ứng viên để AI nhìn ảnh!"
        resp = NLFilterResponse(
            scan_id=scan_result.scan_id,
            query=query,
            understood=True,
            assistant_reply=relaxed_hint or "Không có ảnh/video nào khớp điều kiện ngày/địa điểm/thiết bị để gửi cho AI Vision.",
            criteria=criteria,
            criteria_chips=all_chips,
            matched_count=0,
            file_ids=[],
            proposed_folder=None,
            relaxed_hint=relaxed_hint,
            elapsed_ms=int(round((time.perf_counter() - t0) * 1000)),
            vision_used=False,
        )
        yield json.dumps({"type": "result", "response": resp.model_dump(mode="json")}, ensure_ascii=False) + "\n"
        return

    # Verify SDK + API key before making Vision calls
    if client_factory is None:
        if not sdk_available():
            yield json.dumps(
                {
                    "type": "error",
                    "code": "no_sdk",
                    "message": "Chưa cài thư viện google-genai>=3.8.0. Chạy: pip install -U 'google-genai>=3.8.0'.",
                },
                ensure_ascii=False,
            ) + "\n"
            return
        api_key, _src = resolve_api_key()
        if not api_key:
            yield json.dumps(
                {
                    "type": "error",
                    "code": "no_api_key",
                    "message": "Chưa cấu hình Gemini API Key cho Lớp 2 — bấm Tùy chọn Pro → AI Nhìn ảnh để nhập khóa.",
                },
                ensure_ascii=False,
            ) + "\n"
            return
    else:
        api_key = ""
    client_pool = _ThreadClientPool(
        api_key,
        client_factory=client_factory,
        timeout_ms=int(_default_request_timeout_s(model) * 1000) + 2000,
    )

    reps, rep_map, dedup_saved = _dedupe_visual_representatives(candidates)
    cached_hits = sum(1 for r in reps if r.vision_analyzed)
    truncated_count = max(0, len(reps) - max_candidates)
    selected_reps = reps[:max_candidates]
    cached_reps = [
        r for r in selected_reps
        if r.vision_analyzed and (r.vision_caption or r.vision_tags or r.vision_ocr)
    ]
    use_cache_rerank = len(cached_reps) >= CHAT_CACHE_RERANK_MIN
    cached_id_set = {r.id for r in cached_reps} if use_cache_rerank else set()
    visual_reps = [r for r in selected_reps if r.id not in cached_id_set] if use_cache_rerank else list(selected_reps)
    rep_batches = _chunk_list(visual_reps, min(batch_size, 12))
    mem_prompt = build_few_shot_memory_prompt()

    yield json.dumps(
        {
            "type": "stage",
            "metadata_candidates": len(candidates),
            "to_inspect": len(selected_reps),
            "batches": len(rep_batches),
            "dedup_saved": dedup_saved,
            "cached_hits": cached_hits,
            "cache_fast_path": use_cache_rerank,
            "truncated_count": truncated_count,
            "model": model,
        },
        ensure_ascii=False,
    ) + "\n"

    matched_ids_set: set[str] = set()
    match_reasons: dict[str, str] = {}
    updated_map: dict[str, MediaItem] = {}
    suggested_name = ""
    done_reps = 0
    throttle_lock = threading.Lock()
    active_limit = [min(max_workers, max(1, len(rep_batches)))]

    def _on_rate_limit() -> None:
        with throttle_lock:
            if active_limit[0] > 4:
                active_limit[0] = 4
            elif active_limit[0] > 2:
                active_limit[0] = 2
            elif active_limit[0] > 1:
                active_limit[0] = 1

    def _run_chat_batch(rb: list[MediaItem]) -> tuple[list[MediaItem], dict]:
        encoded_batch = _encode_batch_parallel(
            rb,
            max_side=360,
            use_video_storyboard=not fast_video_thumb,
        )
        if not encoded_batch:
            return [], {}
        blocks = _build_chat_match_input(visual_prompt, encoded_batch, mem_prompt=mem_prompt)
        payload = _call_interactions_json(
            client_pool.get(),
            model,
            blocks,
            _CHAT_MATCH_SCHEMA,
            on_rate_limit=_on_rate_limit,
            max_output_tokens=3072,
            on_reset_client=client_pool.reset_current,
        )
        return [e[0] for e in encoded_batch], payload

    def _apply_chat_payload(ok_reps: list[MediaItem], payload: dict) -> None:
        nonlocal suggested_name
        if not suggested_name and payload.get("suggested_folder_name"):
            suggested_name = str(payload.get("suggested_folder_name") or "").strip()
        by_id = {
            str(e.get("id")): e
            for e in (payload.get("items") or [])
            if isinstance(e, dict) and e.get("id")
        }
        updated_members = _persist_batch_results(ok_reps, by_id, rep_map, model)
        for um in updated_members:
            updated_map[um.id] = um
        for rep in ok_reps:
            entry = by_id.get(rep.id)
            if not entry:
                continue
            score = float(entry.get("match_score") or 0.0)
            is_match = bool(entry.get("matches_query")) and score >= MATCH_SCORE_THRESHOLD
            reason_vi = str(entry.get("match_reason_vi") or "").strip()
            if is_match:
                for um in rep_map.get(rep.id, [rep]):
                    matched_ids_set.add(um.id)
                    if reason_vi:
                        um.vision_match_reason = reason_vi
                        match_reasons[um.id] = reason_vi

    def _run_visual_batches(target_batches: list[list[MediaItem]]) -> Iterator[str]:
        nonlocal done_reps
        if not target_batches:
            return
        if len(target_batches) == 1:
            ok_reps, payload = _run_chat_batch(target_batches[0])
            _apply_chat_payload(ok_reps, payload)
            done_reps += len(target_batches[0])
            yield json.dumps(
                {
                    "type": "progress",
                    "done": done_reps,
                    "total": len(selected_reps),
                    "matched_so_far": len(matched_ids_set),
                    "cache_fast_path": False,
                    "model": model,
                },
                ensure_ascii=False,
            ) + "\n"
            return

        next_idx = 0
        in_flight: dict[concurrent.futures.Future, list[MediaItem]] = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(max_workers, len(target_batches))) as pool:
            while next_idx < len(target_batches) or in_flight:
                while next_idx < len(target_batches) and len(in_flight) < active_limit[0]:
                    rb = target_batches[next_idx]
                    next_idx += 1
                    in_flight[pool.submit(_run_chat_batch, rb)] = rb
                done_futs, _pending = concurrent.futures.wait(
                    list(in_flight.keys()),
                    return_when=concurrent.futures.FIRST_COMPLETED,
                )
                for fut in done_futs:
                    rb = in_flight.pop(fut)
                    ok_reps, payload = fut.result()
                    _apply_chat_payload(ok_reps, payload)
                    done_reps += len(rb)
                    yield json.dumps(
                        {
                            "type": "progress",
                            "done": done_reps,
                            "total": len(selected_reps),
                            "matched_so_far": len(matched_ids_set),
                            "cache_fast_path": False,
                            "model": model,
                        },
                        ensure_ascii=False,
                    ) + "\n"

    try:
        # Stage B1: Zero-image text semantic rerank on already-cached items
        if use_cache_rerank:
            by_rep_id = {r.id: r for r in cached_reps}
            for chunk in _chunk_list(cached_reps, 60):
                blocks = _build_chat_cache_rerank_input(visual_prompt, chunk, mem_prompt=mem_prompt)
                payload = _call_interactions_json(
                    client_pool.get(),
                    model,
                    blocks,
                    _CHAT_CACHE_RERANK_SCHEMA,
                    on_rate_limit=_on_rate_limit,
                    max_output_tokens=2048,
                    on_reset_client=client_pool.reset_current,
                )
                if not suggested_name and payload.get("suggested_folder_name"):
                    suggested_name = str(payload.get("suggested_folder_name") or "").strip()
                for m in payload.get("matches") or []:
                    if not isinstance(m, dict):
                        continue
                    rid = str(m.get("id") or "")
                    if rid not in by_rep_id:
                        continue
                    score = float(m.get("match_score") or 0.0)
                    if score < MATCH_SCORE_THRESHOLD:
                        continue
                    reason_vi = str(m.get("match_reason_vi") or "").strip()
                    rep_obj = by_rep_id[rid]
                    for um in rep_map.get(rid, [rep_obj]):
                        matched_ids_set.add(um.id)
                        if reason_vi:
                            um.vision_match_reason = reason_vi
                            match_reasons[um.id] = reason_vi
                done_reps += len(chunk)
                yield json.dumps(
                    {
                        "type": "progress",
                        "done": done_reps,
                        "total": len(selected_reps),
                        "matched_so_far": len(matched_ids_set),
                        "cache_fast_path": True,
                        "model": model,
                    },
                    ensure_ascii=False,
                ) + "\n"

        # Stage B2: Visual inspection for uncached items (or small cache fallback when 0 matches)
        if rep_batches:
            yield from _run_visual_batches(rep_batches)
        elif use_cache_rerank and not matched_ids_set and len(cached_reps) <= 32:
            done_reps = 0
            fallback_batches = _chunk_list(cached_reps, min(batch_size, 12))
            active_limit[0] = min(max_workers, max(1, len(fallback_batches)))
            yield from _run_visual_batches(fallback_batches)
    except Exception as exc:
        err_msg = _sanitize_error_message(exc, api_key)
        yield json.dumps({"type": "error", "code": "api_error", "message": err_msg}, ensure_ascii=False) + "\n"
        return

    apply_learned_memory_to_items(scan_result.items)
    recompute_scan_summary(scan_result)

    matched_items = [it for it in scan_result.items if it.id in matched_ids_set]
    file_ids = [it.id for it in matched_items]

    chips_out = list(all_chips)
    if not any(ch.key in {"categories", "keywords", "sub_keywords", "vision"} for ch in chips_out):
        chips_out.append(
            NLCriteriaChip(
                id="vision:prompt",
                key="vision",
                value=visual_prompt[:40],
                label=f"Nhìn ảnh: {visual_prompt[:32]}",
            )
        )

    if folder_name_override:
        folder_name = sanitize_folder_name(folder_name_override)
    else:
        folder_name = build_visual_folder_name(criteria, visual_prompt, suggested_name=suggested_name)

    proposed_folder: Optional[ProposedFolder] = None
    relaxed_hint = ""
    if matched_items:
        from .camera_formats import RAW_EXTS

        has_raw = any((it.ext or "").lower() in RAW_EXTS for it in matched_items)
        has_jpg = any(it.media_type == "image" and (it.ext or "").lower() not in RAW_EXTS for it in matched_items)
        cache_tag = " · Cache nhanh" if (use_cache_rerank and not visual_reps) else ""
        proposed_folder = ProposedFolder(
            id=f"ai_vis_{uuid.uuid4().hex[:8]}",
            name=folder_name,
            original_name=folder_name,
            reason=f'Lớp 2 AI Vision ({model}{cache_tag}): "{visual_prompt[:48]}" ({len(matched_items)} tệp)',
            accent_color="#D94E28",
            icon_key="sparkles",
            category_type="ai_chat",
            file_ids=file_ids,
            item_count=len(matched_items),
            total_size_bytes=sum(it.size_bytes for it in matched_items),
            preview_thumbs=[it.thumbnail_url for it in matched_items[:4]],
            enabled=True,
            has_raw_and_jpg=has_raw and has_jpg,
            is_ai_chat=True,
        )
        trunc_note = f" (đã giới hạn {max_candidates} ứng viên đầu)" if truncated_count > 0 else ""
        reply = f"Lớp 2{cache_tag} · {len(matched_items)}/{len(selected_reps)} ảnh khớp → '{folder_name}'{trunc_note}"
    else:
        relaxed_hint = f"AI đã nhìn {len(selected_reps)} ảnh nhưng không thấy tấm nào khớp '{visual_prompt[:42]}'."
        reply = relaxed_hint

    elapsed_ms = int(round((time.perf_counter() - t0) * 1000))
    resp = NLFilterResponse(
        scan_id=scan_result.scan_id,
        query=query,
        understood=True,
        assistant_reply=reply,
        criteria=criteria,
        criteria_chips=chips_out,
        matched_count=len(matched_items),
        file_ids=file_ids,
        proposed_folder=proposed_folder,
        relaxed_hint=relaxed_hint,
        elapsed_ms=elapsed_ms,
        vision_used=True,
        vision_model=model,
        vision_inspected_count=len(selected_reps),
        vision_cached_hits=cached_hits,
        vision_truncated_count=truncated_count,
        match_reasons=match_reasons,
    )
    yield json.dumps(
        {
            "type": "result",
            "response": resp.model_dump(mode="json"),
            "updated_items": [it.model_dump(mode="json") for it in updated_map.values()],
            "summary": scan_result.summary.model_dump(mode="json"),
        },
        ensure_ascii=False,
    ) + "\n"

