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
import time
import uuid
from pathlib import Path
from typing import Callable, Iterator, Optional

from PIL import Image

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

DEFAULT_VISION_MODEL = "gemini-3.5-flash-lite"
ALLOWED_VISION_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-helium",
    "gemini-3.1-flash-lite",
)

CANONICAL_CATEGORIES = [
    "Đồ ăn & Ẩm thực",
    "Chân dung & Con người",
    "Phong cảnh & Du lịch",
    "Ảnh chụp màn hình",
    "Tài liệu & Hóa đơn",
    "Đồ họa & Khác",
]

DEFAULT_BATCH_SIZE = 8
DEFAULT_MAX_CANDIDATES = 80
MATCH_SCORE_THRESHOLD = 0.55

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
        "batch_size": DEFAULT_BATCH_SIZE,
        "max_candidates": DEFAULT_MAX_CANDIDATES,
        "auto_vision_on_scan": True,
        "auto_vision_limit": 40,
    }
    if VISION_CONFIG_FILE.exists():
        try:
            raw = json.loads(VISION_CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                cfg["api_key"] = _clean_api_key(str(raw.get("api_key") or ""))
                m = str(raw.get("model") or DEFAULT_VISION_MODEL).strip()
                cfg["model"] = m if m in ALLOWED_VISION_MODELS else DEFAULT_VISION_MODEL
                bs = int(raw.get("batch_size") or DEFAULT_BATCH_SIZE)
                cfg["batch_size"] = max(1, min(16, bs))
                mc = int(raw.get("max_candidates") or DEFAULT_MAX_CANDIDATES)
                cfg["max_candidates"] = max(10, min(500, mc))
                if "auto_vision_on_scan" in raw:
                    cfg["auto_vision_on_scan"] = bool(raw.get("auto_vision_on_scan"))
                if raw.get("auto_vision_limit") is not None:
                    cfg["auto_vision_limit"] = max(10, min(200, int(raw.get("auto_vision_limit"))))
        except Exception:
            pass
    return cfg


def save_vision_config(
    api_key: Optional[str] = None,
    model: Optional[str] = None,
    batch_size: Optional[int] = None,
    max_candidates: Optional[int] = None,
    auto_vision_on_scan: Optional[bool] = None,
    auto_vision_limit: Optional[int] = None,
    clear_key: bool = False,
) -> dict:
    cfg = load_vision_config()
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
    if batch_size is not None:
        cfg["batch_size"] = max(1, min(16, int(batch_size)))
    if max_candidates is not None:
        cfg["max_candidates"] = max(10, min(500, int(max_candidates)))
    if auto_vision_on_scan is not None:
        cfg["auto_vision_on_scan"] = bool(auto_vision_on_scan)
    if auto_vision_limit is not None:
        cfg["auto_vision_limit"] = max(10, min(200, int(auto_vision_limit)))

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
        "allowed_models": list(ALLOWED_VISION_MODELS),
        "batch_size": cfg["batch_size"],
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
        return "Đã chạm giới hạn tốc độ/quota Gemini API. Chờ vài giây rồi thử lại hoặc đổi sang model gemini-3.1-flash-lite."
    if len(msg) > 260:
        msg = msg[:260] + "…"
    return f"Lỗi Gemini Vision: {msg}"


def _create_genai_client(api_key: str):
    from google import genai
    return genai.Client(api_key=api_key)


def _strip_json_fences(text: str) -> str:
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _call_interactions_json(
    client,
    model: str,
    input_blocks: list[dict],
    schema: dict,
) -> dict:
    last_exc: Optional[Exception] = None
    interaction = None
    for attempt in range(3):
        try:
            interaction = client.interactions.create(
                model=model,
                store=False,
                input=input_blocks,
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": schema,
                },
            )
            break
        except Exception as exc:
            last_exc = exc
            low = str(exc).lower()
            is_transient = any(
                tok in low for tok in ("429", "quota", "rate", "resource_exhausted", "temporarily unavailable")
            )
            if is_transient and attempt < 2:
                time.sleep(1.2 if attempt == 0 else 2.5)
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


def _load_thumbnail_b64(item: MediaItem, max_side: int = 384) -> Optional[str]:
    src: Optional[Path] = THUMB_INDEX.get(item.id)
    if not src or not src.exists():
        cand = FILE_INDEX.get(item.id)
        if cand and cand.exists() and item.media_type == "image":
            src = cand
        else:
            return None
    try:
        with Image.open(src) as img:
            rgb = img.convert("RGB")
            if max(rgb.size) > max_side:
                rgb.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=80, optimize=True)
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
                        rgb = rgb.resize((nw, nh), Image.Resampling.LANCZOS)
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
        strip.save(buf, format="JPEG", quality=78, optimize=True)
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return None


def _load_visual_payload_b64(item: MediaItem, max_side: int = 384) -> tuple[Optional[str], bool]:
    """Return (jpeg_b64, is_storyboard). Videos prefer 3-frame storyboard with fallback to single thumbnail."""
    if item.media_type == "video":
        sb = _load_video_storyboard_b64(item)
        if sb:
            return sb, True
    return _load_thumbnail_b64(item, max_side=max_side), False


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


def _persist_and_hydrate(
    rep: MediaItem,
    companions: list[MediaItem],
    model: str,
    entry: dict,
) -> list[MediaItem]:
    cat = str(entry.get("category") or "").strip()
    if cat not in CANONICAL_CATEGORIES:
        cat = rep.content_category if rep.content_category in CANONICAL_CATEGORIES else "Đồ họa & Khác"
    conf = max(0.0, min(1.0, float(entry.get("confidence") or 0.85)))
    caption = str(entry.get("caption_vi") or "").strip()
    tags_raw = entry.get("tags_vi") or []
    tags = [str(t).strip() for t in tags_raw if str(t).strip()][:10]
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
    if cache_rows:
        put_vision_batch(cache_rows)
    return companions


def _unpack_batch_entry(entry: tuple) -> tuple[MediaItem, str, bool]:
    if len(entry) >= 3:
        return entry[0], entry[1], bool(entry[2])
    return entry[0], entry[1], False


def _build_index_input(batch: list[tuple]) -> list[dict]:
    mem_prompt = build_few_shot_memory_prompt()
    mem_section = (
        f"\nSổ tay gu phân loại đã học từ người dùng (ưu tiên tuân theo):\n{mem_prompt}\n"
        if mem_prompt
        else ""
    )
    blocks: list[dict] = [
        {
            "type": "text",
            "text": (
                "Bạn là chuyên gia phân loại ảnh & video gia đình tiếng Việt. "
                "Hãy quan sát kỹ nội dung THẬT bên trong từng ảnh thumbnail dưới đây (không suy đoán từ tên file). "
                "Trả về JSON theo đúng schema với từng `id` đã cung cấp:\n"
                "- `category`: chọn 1 trong 6 nhóm chính xác.\n"
                "- `confidence`: 0.0–1.0.\n"
                "- `caption_vi`: mô tả ngắn gọn 1 câu tiếng Việt tự nhiên những gì thấy trong ảnh (món ăn, cảnh vật, hành động, vật thể, màu sắc, bối cảnh).\n"
                "- `tags_vi`: 3–8 từ khóa tiếng Việt ngắn gọn (có dấu) phục vụ tìm kiếm.\n"
                "- `ocr_text`: chữ/số nổi bật đọc được trên ảnh (nếu có hóa đơn, phiếu lương, màn hình, biển hiệu), ngược lại để rỗng.\n"
                f"{mem_section}"
            ),
        }
    ]
    for raw_entry in batch:
        it, b64, is_sb = _unpack_batch_entry(raw_entry)
        if it.media_type == "video":
            kind_lbl = "video — ghép 3 khung hình Đầu/Giữa/Cuối" if is_sb else "video keyframe"
        else:
            kind_lbl = "ảnh"
        blocks.append({"type": "text", "text": f"ITEM_ID={it.id} ({kind_lbl})"})
        blocks.append(
            {
                "type": "image",
                "data": b64,
                "mime_type": "image/jpeg",
                "resolution": "low",
            }
        )
    return blocks


def _build_chat_match_input(visual_prompt: str, batch: list[tuple]) -> list[dict]:
    mem_prompt = build_few_shot_memory_prompt()
    mem_section = (
        f"\nSổ tay gu phân loại đã học từ người dùng (ưu tiên tuân theo):\n{mem_prompt}\n"
        if mem_prompt
        else ""
    )
    blocks: list[dict] = [
        {
            "type": "text",
            "text": (
                "Bạn là trợ lý AI lọc ảnh bằng mắt thật (tiếng Việt). "
                f"Yêu cầu nội dung hình ảnh của người dùng: \"{visual_prompt}\".\n"
                "Hãy quan sát kỹ NỘI DUNG THẬT trong từng ảnh thumbnail dưới đây (KHÔNG dựa vào tên file). "
                "Với mỗi ITEM_ID, đánh giá ảnh có thực sự khớp yêu cầu hình ảnh không:\n"
                "- `matches_query`: true chỉ khi nội dung ảnh thực sự đáp ứng rõ yêu cầu.\n"
                "- `match_score`: 0.0–1.0 (≥0.55 là khớp).\n"
                "- `match_reason_vi`: lý do ngắn 1 câu tiếng Việt (vì sao khớp hoặc không khớp).\n"
                "- Đồng thời điền `category`, `confidence`, `caption_vi`, `tags_vi` (3–8 từ), `ocr_text` để lưu cache.\n"
                "- `suggested_folder_name`: gợi ý 1 tên thư mục tiếng Việt ngắn gọn (2–5 từ, không dấu gạch chéo) mô tả nhóm ảnh này."
                f"{mem_section}"
            ),
        }
    ]
    for raw_entry in batch:
        it, b64, is_sb = _unpack_batch_entry(raw_entry)
        if it.media_type == "video":
            kind_lbl = "video — ghép 3 khung hình Đầu/Giữa/Cuối" if is_sb else "video keyframe"
        else:
            kind_lbl = "ảnh"
        blocks.append({"type": "text", "text": f"ITEM_ID={it.id} ({kind_lbl})"})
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


def index_scan_vision_stream(
    scan_result: ScanResult,
    force: bool = False,
    model_override: Optional[str] = None,
    limit: Optional[int] = None,
    client_factory: Optional[Callable[[str], object]] = None,
) -> Iterator[str]:
    """Stream NDJSON progress while indexing real visual content of scan_result into SQLite vision_cache."""
    cfg = load_vision_config()
    model = model_override if (model_override in ALLOWED_VISION_MODELS) else cfg["model"]
    batch_size = cfg["batch_size"]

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
        client = _create_genai_client(api_key)
    else:
        api_key = ""
        client = client_factory("")

    target_items = scan_result.items if force else [it for it in scan_result.items if not it.vision_analyzed]
    reps, rep_map = _dedupe_by_pair(target_items)
    if limit is not None and limit > 0:
        selected_reps = reps[:limit]
        remaining_unanalyzed = max(0, len(reps) - len(selected_reps))
    else:
        selected_reps = reps
        remaining_unanalyzed = 0

    encoded: list[tuple[MediaItem, str, bool]] = []
    for rep in selected_reps:
        b64, is_sb = _load_visual_payload_b64(rep, max_side=384)
        if b64:
            encoded.append((rep, b64, is_sb))

    total_reps = len(encoded)
    if total_reps == 0:
        apply_learned_memory_to_items(scan_result.items)
        recompute_scan_summary(scan_result)
        yield json.dumps(
            {
                "type": "done",
                "model": model,
                "analyzed_count": 0,
                "total_reps": 0,
                "remaining_unanalyzed": remaining_unanalyzed,
                "cache_rows": count_vision_rows(),
                "scan": scan_result.model_dump(mode="json"),
            },
            ensure_ascii=False,
        ) + "\n"
        return

    batches = _chunk_list(encoded, batch_size)
    yield json.dumps(
        {
            "type": "start",
            "model": model,
            "total_reps": total_reps,
            "batches": len(batches),
            "remaining_unanalyzed": remaining_unanalyzed,
        },
        ensure_ascii=False,
    ) + "\n"

    def _run_batch(batch: list[tuple[MediaItem, str, bool]]) -> dict:
        blocks = _build_index_input(batch)
        return _call_interactions_json(client, model, blocks, _INDEX_BATCH_SCHEMA)

    done_reps = 0
    analyzed_members = 0
    errors: list[str] = []

    try:
        if len(batches) >= 2:
            workers = min(2, len(batches))
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
                future_to_batch = {pool.submit(_run_batch, b): b for b in batches}
                for fut in concurrent.futures.as_completed(future_to_batch):
                    batch = future_to_batch[fut]
                    payload = fut.result()
                    by_id = {
                        str(e.get("id")): e
                        for e in (payload.get("items") or [])
                        if isinstance(e, dict) and e.get("id")
                    }
                    for rep, _b64, _is_sb in batch:
                        entry = by_id.get(rep.id)
                        if entry:
                            updated = _persist_and_hydrate(rep, rep_map.get(rep.id, [rep]), model, entry)
                            analyzed_members += len(updated)
                        done_reps += 1
                    yield json.dumps(
                        {
                            "type": "progress",
                            "done": done_reps,
                            "total": total_reps,
                            "analyzed_members": analyzed_members,
                            "model": model,
                        },
                        ensure_ascii=False,
                    ) + "\n"
        else:
            batch = batches[0]
            payload = _run_batch(batch)
            by_id = {
                str(e.get("id")): e
                for e in (payload.get("items") or [])
                if isinstance(e, dict) and e.get("id")
            }
            for rep, _b64, _is_sb in batch:
                entry = by_id.get(rep.id)
                if entry:
                    updated = _persist_and_hydrate(rep, rep_map.get(rep.id, [rep]), model, entry)
                    analyzed_members += len(updated)
                done_reps += 1
            yield json.dumps(
                {
                    "type": "progress",
                    "done": done_reps,
                    "total": total_reps,
                    "analyzed_members": analyzed_members,
                    "model": model,
                },
                ensure_ascii=False,
            ) + "\n"
    except Exception as exc:
        err_msg = _sanitize_error_message(exc, api_key)
        errors.append(err_msg)
        yield json.dumps({"type": "error", "code": "api_error", "message": err_msg}, ensure_ascii=False) + "\n"
        return

    apply_learned_memory_to_items(scan_result.items)
    recompute_scan_summary(scan_result)
    yield json.dumps(
        {
            "type": "done",
            "model": model,
            "analyzed_count": analyzed_members,
            "total_reps": total_reps,
            "remaining_unanalyzed": remaining_unanalyzed,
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
    """Hybrid Layer 1 metadata pre-filter + Layer 2 Gemini Vision verification stream."""
    t0 = time.perf_counter()
    cfg = load_vision_config()
    model = model_override if (model_override in ALLOWED_VISION_MODELS) else cfg["model"]
    batch_size = cfg["batch_size"]
    max_candidates = cfg["max_candidates"]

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
                    "message": "Chưa cấu hình Gemini API Key cho Lớp 2 — bấm Tùy chọn Pro → AI Nhìn ảnh để nhập khóa hoặc chuyển về Lớp 1 Offline.",
                },
                ensure_ascii=False,
            ) + "\n"
            return
        client = _create_genai_client(api_key)
    else:
        api_key = ""
        client = client_factory("")

    reps, rep_map = _dedupe_by_pair(candidates)
    cached_hits = sum(1 for r in reps if r.vision_analyzed)
    truncated_count = max(0, len(reps) - max_candidates)
    selected_reps = reps[:max_candidates]

    encoded: list[tuple[MediaItem, str, bool]] = []
    for rep in selected_reps:
        b64, is_sb = _load_visual_payload_b64(rep, max_side=384)
        if b64:
            encoded.append((rep, b64, is_sb))

    batches = _chunk_list(encoded, batch_size)
    yield json.dumps(
        {
            "type": "stage",
            "metadata_candidates": len(candidates),
            "to_inspect": len(encoded),
            "batches": len(batches),
            "cached_hits": cached_hits,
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

    try:
        for batch in batches:
            blocks = _build_chat_match_input(visual_prompt, batch)
            payload = _call_interactions_json(client, model, blocks, _CHAT_MATCH_SCHEMA)
            if not suggested_name and payload.get("suggested_folder_name"):
                suggested_name = str(payload.get("suggested_folder_name") or "").strip()

            by_id = {
                str(e.get("id")): e
                for e in (payload.get("items") or [])
                if isinstance(e, dict) and e.get("id")
            }
            for rep, _b64, _is_sb in batch:
                entry = by_id.get(rep.id)
                companions = rep_map.get(rep.id, [rep])
                if entry:
                    updated_members = _persist_and_hydrate(rep, companions, model, entry)
                    for um in updated_members:
                        updated_map[um.id] = um
                    score = float(entry.get("match_score") or 0.0)
                    is_match = bool(entry.get("matches_query")) and score >= MATCH_SCORE_THRESHOLD
                    reason_vi = str(entry.get("match_reason_vi") or "").strip()
                    if is_match:
                        for um in updated_members:
                            matched_ids_set.add(um.id)
                            if reason_vi:
                                um.vision_match_reason = reason_vi
                                match_reasons[um.id] = reason_vi
                done_reps += 1

            yield json.dumps(
                {
                    "type": "progress",
                    "done": done_reps,
                    "total": len(encoded),
                    "matched_so_far": len(matched_ids_set),
                    "model": model,
                },
                ensure_ascii=False,
            ) + "\n"
    except Exception as exc:
        err_msg = _sanitize_error_message(exc, api_key)
        yield json.dumps({"type": "error", "code": "api_error", "message": err_msg}, ensure_ascii=False) + "\n"
        return

    apply_learned_memory_to_items(scan_result.items)
    recompute_scan_summary(scan_result)

    # Preserve original scan order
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
        proposed_folder = ProposedFolder(
            id=f"ai_vis_{uuid.uuid4().hex[:8]}",
            name=folder_name,
            original_name=folder_name,
            reason=f'Lớp 2 AI Vision ({model}): "{visual_prompt[:48]}" ({len(matched_items)} tệp)',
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
        reply = f"Lớp 2 · {len(matched_items)}/{len(encoded)} ảnh khớp → '{folder_name}'{trunc_note}"
    else:
        relaxed_hint = f"AI đã nhìn {len(encoded)} ảnh nhưng không thấy tấm nào khớp '{visual_prompt[:42]}'."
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
        vision_inspected_count=len(encoded),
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
