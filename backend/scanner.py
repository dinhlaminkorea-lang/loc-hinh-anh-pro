"""High-speed multi-threaded photo/video scanner with SQLite cache, draft() fast JPEG decode, native Sony ARW / XML sidecar & iPhone HEIC/Live Photo support, and PyAV NONKEY frame extraction."""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import re
import tempfile
import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional

import av
from PIL import Image, ImageDraw, ImageOps

from .ai_classifier import classify_media_item, evaluate_review_flag, extract_visual_features
from .cache_db import clear_cache, count_cached_rows, get_cached_batch, get_vision_batch, put_cached_batch
from .camera_formats import (
    RAW_EXTS,
    detect_shot_pairs,
    extract_raw_exif_and_preview,
    normalize_device_info,
    read_sony_xml_sidecar,
)
from .geocoder import reverse_geocode
from .learning_memory import apply_learned_memory_to_items
from .models import MediaItem, ScanResult, ScanSummary
from .quality_dedup import (
    compute_dhash,
    compute_quality_metrics,
    detect_duplicates_and_bursts,
    evaluate_quality_flags,
)

IMAGE_EXTS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".gif",
    ".bmp",
    ".tiff",
    ".tif",
    ".heic",
    ".heif",
    ".avif",
    ".cr2",
    ".nef",
    ".arw",
    ".dng",
    ".raw",
}
VIDEO_EXTS = {
    ".mp4",
    ".mov",
    ".mkv",
    ".avi",
    ".webm",
    ".m4v",
    ".3gp",
    ".flv",
    ".wmv",
    ".mpeg",
    ".mpg",
}

CACHE_DIR = Path(tempfile.gettempdir()) / "loc_hinh_anh_pro_cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

SCANS: dict[str, ScanResult] = {}
FILE_INDEX: dict[str, Path] = {}
THUMB_INDEX: dict[str, Path] = {}
CACHE_KEY_INDEX: dict[str, str] = {}

CANONICAL_VISION_CATEGORIES = {
    "Đồ ăn & Ẩm thực",
    "Chân dung & Con người",
    "Phong cảnh & Du lịch",
    "Ảnh chụp màn hình",
    "Tài liệu & Hóa đơn",
    "Đồ họa & Khác",
}


def apply_vision_record_to_item(item: MediaItem, rec: dict) -> None:
    """Hydrate a MediaItem in place with a cached or freshly inferred Layer 2 vision record."""
    if not rec:
        return
    caption = str(rec.get("caption_vi") or "").strip()
    tags = [str(t).strip() for t in (rec.get("tags_vi") or []) if str(t).strip()]
    ocr = str(rec.get("ocr_text") or "").strip()
    model = str(rec.get("model") or "").strip()
    cat = str(rec.get("category") or "").strip()
    conf = float(rec.get("confidence") or 0.85)

    item.vision_analyzed = True
    item.vision_caption = caption
    item.vision_tags = tags[:12]
    item.vision_ocr = ocr
    item.vision_model = model

    # Deduplicate merged tags while preserving order (capped at 12)
    merged: list[str] = []
    seen_low: set[str] = set()
    for t in list(tags) + list(item.ai_tags or []):
        tl = t.strip().lower()
        if not tl or tl in seen_low:
            continue
        seen_low.add(tl)
        merged.append(t.strip())
        if len(merged) >= 12:
            break
    item.ai_tags = merged

    if item.media_type == "image":
        if cat in CANONICAL_VISION_CATEGORIES:
            item.content_category = cat
        item.content_confidence = max(float(item.content_confidence or 0.0), conf)
        if caption:
            item.ai_reason = f"AI Vision ({model or 'Gemini'}): {caption}"
        if item.content_confidence >= 0.72 and item.review_needed:
            rr_low = (item.review_reason or "").lower()
            is_meta_issue = any(
                k in rr_low for k in ("gps", "ngày", "exif", "mtime", "tọa độ", "thiếu thông tin thời gian")
            )
            if not is_meta_issue:
                item.review_needed = False
                item.review_reason = ""
    else:
        # Keep video category intact for Smart/Content grouping
        if caption:
            item.ai_reason = f"AI Vision ({model or 'Gemini'}): {caption}"


def recompute_scan_summary(scan_result: ScanResult) -> None:
    """Refresh mutable summary counters after Layer 2 vision indexing or learning feedback."""
    items = scan_result.items
    s = scan_result.summary
    s.category_counts = dict(Counter(it.content_category for it in items).most_common())
    s.review_needed_count = sum(1 for it in items if it.review_needed)
    s.vision_analyzed_count = sum(1 for it in items if it.vision_analyzed)
    s.learned_matched_count = sum(1 for it in items if it.learned_target_folder)

BLOCKED_PREFIXES = (
    "/bin",
    "/sbin",
    "/etc",
    "/usr",
    "/lib",
    "/lib64",
    "/proc",
    "/sys",
    "/dev",
    "/boot",
    "/run",
    "/var/lib",
    "/System",
)

ISO6709_RE = re.compile(r"([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)")
EXIF_ORIENTATION_SWAP = {5, 6, 7, 8}
CACHE_SCHEMA_VERSION = "v4"


def is_safe_workspace_path(path: Path) -> bool:
    """Block dangerous OS system directories from being scanned or reorganized."""
    try:
        resolved = path.resolve()
    except Exception:
        return False

    text = str(resolved)
    if text in {"/", "\\"}:
        return False

    norm = text.replace("\\", "/")
    if re.match(r"^[A-Za-z]:/?$", norm):
        return False
    if norm.lower().startswith("c:/windows") or norm.lower().startswith("c:/program files"):
        return False

    for prefix in BLOCKED_PREFIXES:
        if norm == prefix or norm.startswith(prefix + "/"):
            return False
    return True


def _make_file_id_and_key(file_path: Path, stat: os.stat_result) -> tuple[str, str]:
    resolved = str(file_path.resolve())
    cache_key = f"{resolved}|{stat.st_size}|{stat.st_mtime_ns}|{CACHE_SCHEMA_VERSION}"
    file_id = hashlib.sha1(cache_key.encode("utf-8")).hexdigest()[:16]
    return file_id, cache_key


def _rational_to_float(val: object) -> Optional[float]:
    try:
        if isinstance(val, tuple) and len(val) == 2:
            num, den = float(val[0]), float(val[1])
            return num / den if den != 0 else None
        return float(val)
    except Exception:
        return None


def _dms_to_decimal(dms: object, ref: object) -> Optional[float]:
    if not isinstance(dms, (list, tuple)) or len(dms) != 3:
        return None
    d = _rational_to_float(dms[0])
    m = _rational_to_float(dms[1])
    s = _rational_to_float(dms[2])
    if d is None or m is None or s is None:
        return None
    dec = d + m / 60.0 + s / 3600.0
    ref_s = ref.decode("utf-8", "ignore").strip().upper() if isinstance(ref, bytes) else str(ref or "").strip().upper()
    if ref_s in {"S", "W"}:
        dec = -abs(dec)
    return dec


def _parse_exif_datetime(val: object) -> Optional[str]:
    if not val:
        return None
    text = val.decode("utf-8", "ignore").strip() if isinstance(val, bytes) else str(val).strip()
    text = text.strip("\x00")
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y:%m:%d %H:%M"):
        try:
            return datetime.strptime(text[:19], fmt).isoformat()
        except ValueError:
            continue
    return None


def _parse_iso_datetime(val: object) -> Optional[str]:
    if not val:
        return None
    text = str(val).strip()
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None).isoformat()
    except ValueError:
        return None


def _parse_iso6709_gps(val: object) -> tuple[Optional[float], Optional[float]]:
    if not val:
        return (None, None)
    m = ISO6709_RE.search(str(val))
    if not m:
        return (None, None)
    try:
        lat, lon = float(m.group(1)), float(m.group(2))
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            return (lat, lon)
    except ValueError:
        pass
    return (None, None)


def _create_fallback_thumbnail(thumb_path: Path, ext_label: str, media_type: str) -> None:
    img = Image.new("RGB", (320, 240), (239, 236, 229))
    draw = ImageDraw.Draw(img)
    accent = (217, 78, 40) if media_type == "video" else (35, 87, 137)
    draw.rounded_rectangle((95, 72, 225, 168), radius=14, fill=accent)
    draw.text((130, 112), ext_label[:6], fill=(255, 255, 255))
    img.save(thumb_path, format="JPEG", quality=86)


def _save_cover_thumb(pil_img: Image.Image, thumb_path: Path, max_side: int = 360) -> None:
    thumb = pil_img.convert("RGB")
    thumb.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    thumb.save(thumb_path, format="JPEG", quality=84, optimize=True)


def _extract_image_info(file_path: Path, file_id: str, size_bytes: int) -> tuple[dict, Optional[dict[str, float]]]:
    thumb_path = CACHE_DIR / f"{file_id}.jpg"
    ext_l = file_path.suffix.lower()
    info = {
        "width": 0,
        "height": 0,
        "taken_at": None,
        "date_source": "file_mtime",
        "camera_make": "",
        "camera_model": "",
        "lens_model": "",
        "gps_lat": None,
        "gps_lon": None,
    }
    features: Optional[dict[str, float]] = None

    # Fast native path for Sony .ARW, Apple ProRAW .DNG, .CR2, .NEF, .RAW
    if ext_l in RAW_EXTS:
        raw_info, preview = extract_raw_exif_and_preview(file_path)
        info.update(raw_info)
        if preview is not None:
            features = extract_visual_features(preview)
            info["dhash"] = compute_dhash(preview)
            sharp, bright = compute_quality_metrics(preview)
            info["sharpness_score"] = sharp
            info["brightness_mean"] = bright
            if not thumb_path.exists():
                _save_cover_thumb(preview, thumb_path)
        elif not thumb_path.exists():
            _create_fallback_thumbnail(thumb_path, ext_l.lstrip(".").upper(), "image")
        return info, features

    try:
        from PIL import ExifTags

        with Image.open(file_path) as raw_img:
            # Capture true full-resolution dimensions & orientation BEFORE draft()
            orig_w, orig_h = raw_img.size
            orientation = 1
            exif = raw_img.getexif()
            if exif:
                orientation = int(exif.get(0x0112) or 1) if isinstance(exif.get(0x0112), int) else 1
                info["camera_make"] = str(exif.get(0x010F) or "").strip("\x00 ").strip()
                info["camera_model"] = str(exif.get(0x0110) or "").strip("\x00 ").strip()

                exif_ifd = exif.get_ifd(ExifTags.IFD.Exif)
                dt_str = (
                    _parse_exif_datetime(exif_ifd.get(0x9003))
                    or _parse_exif_datetime(exif_ifd.get(0x9004))
                    or _parse_exif_datetime(exif.get(0x0132))
                )
                if dt_str:
                    info["taken_at"] = dt_str
                    info["date_source"] = "exif"
                lens = exif_ifd.get(0xA434)
                if lens:
                    info["lens_model"] = str(lens).strip("\x00 ").strip()

                gps_ifd = exif.get_ifd(ExifTags.IFD.GPSInfo)
                if gps_ifd:
                    lat = _dms_to_decimal(gps_ifd.get(2), gps_ifd.get(1))
                    lon = _dms_to_decimal(gps_ifd.get(4), gps_ifd.get(3))
                    if lat is not None and lon is not None:
                        info["gps_lat"] = round(lat, 6)
                        info["gps_lon"] = round(lon, 6)

            if orientation in EXIF_ORIENTATION_SWAP:
                info["width"], info["height"] = orig_h, orig_w
            else:
                info["width"], info["height"] = orig_w, orig_h

            # Fast JPEG sub-sampling decode for multi-MP Sony/iPhone JPEGs
            if raw_img.format == "JPEG" and (orig_w > 960 or orig_h > 960 or size_bytes > 1_000_000):
                try:
                    raw_img.draft("RGB", (360, 360))
                except Exception:
                    pass

            transposed = ImageOps.exif_transpose(raw_img)
            features = extract_visual_features(transposed)
            info["dhash"] = compute_dhash(transposed)
            sharp, bright = compute_quality_metrics(transposed)
            info["sharpness_score"] = sharp
            info["brightness_mean"] = bright
            if not thumb_path.exists():
                _save_cover_thumb(transposed, thumb_path)
    except Exception:
        ext_label = ext_l.lstrip(".").upper() or "IMG"
        if not thumb_path.exists():
            _create_fallback_thumbnail(thumb_path, ext_label, "image")

    return info, features


def _decode_video_keyframe(container: av.container.InputContainer, vs: av.video.stream.VideoStream) -> Optional[Image.Image]:
    """Decode a single keyframe quickly and scale at the C libswscale layer."""
    out_w = int(vs.width or 0)
    out_h = int(vs.height or 0)

    def _to_small_pil(frame: av.VideoFrame) -> Image.Image:
        if out_w > 0 and out_h > 0:
            scale = min(1.0, 360.0 / max(out_w, out_h))
            tw = max(16, int(round(out_w * scale / 2)) * 2)
            th = max(16, int(round(out_h * scale / 2)) * 2)
            return frame.reformat(width=tw, height=th, format="rgb24").to_image()
        return frame.to_image()

    try:
        vs.codec_context.thread_type = "AUTO"
        vs.codec_context.skip_frame = "NONKEY"
        if container.duration and container.duration > 1_000_000:
            container.seek(int(container.duration * 0.15))
        for frame in container.decode(video=0):
            return _to_small_pil(frame)
    except Exception:
        pass

    # Fallback for ultra-short clips (e.g. Live Photos) where NONKEY seek lands past EOF
    try:
        vs.codec_context.skip_frame = "DEFAULT"
        container.seek(0)
        for frame in container.decode(video=0):
            return _to_small_pil(frame)
    except Exception:
        pass
    return None


def _extract_video_info(file_path: Path, file_id: str) -> tuple[dict, Optional[dict[str, float]]]:
    thumb_path = CACHE_DIR / f"{file_id}.jpg"
    info = {
        "width": 0,
        "height": 0,
        "duration_seconds": None,
        "codec": None,
        "taken_at": None,
        "date_source": "file_mtime",
        "camera_make": "",
        "camera_model": "",
        "lens_model": "",
        "gps_lat": None,
        "gps_lon": None,
        "sidecar_path": None,
    }
    features: Optional[dict[str, float]] = None

    # Read Sony XAVC XML sidecar if present next to video
    xml_meta, sidecar_path = read_sony_xml_sidecar(file_path)
    if sidecar_path is not None:
        info["sidecar_path"] = str(sidecar_path)
        for k, v in xml_meta.items():
            if v is not None and v != "":
                info[k] = v

    try:
        with av.open(str(file_path)) as container:
            meta = container.metadata or {}
            if not info["taken_at"]:
                ct = meta.get("creation_time") or meta.get("com.apple.quicktime.creationdate")
                parsed_ct = _parse_iso_datetime(ct)
                if parsed_ct:
                    info["taken_at"] = parsed_ct
                    info["date_source"] = "video_meta"

            if not info["camera_make"]:
                info["camera_make"] = str(meta.get("com.apple.quicktime.make") or meta.get("make") or "").strip()
            if not info["camera_model"]:
                info["camera_model"] = str(meta.get("com.apple.quicktime.model") or meta.get("model") or "").strip()

            if info["gps_lat"] is None:
                gps_str = meta.get("com.apple.quicktime.location.ISO6709") or meta.get("location")
                lat, lon = _parse_iso6709_gps(gps_str)
                if lat is not None and lon is not None:
                    info["gps_lat"] = round(lat, 6)
                    info["gps_lon"] = round(lon, 6)

            if container.duration:
                info["duration_seconds"] = round(float(container.duration) / av.time_base, 2)

            if container.streams.video:
                vs = container.streams.video[0]
                info["width"] = int(vs.width or 0)
                info["height"] = int(vs.height or 0)
                info["codec"] = vs.codec_context.name if vs.codec_context else None

                frame_img = _decode_video_keyframe(container, vs)
                if frame_img is not None:
                    features = extract_visual_features(frame_img)
                    if not thumb_path.exists():
                        _save_cover_thumb(frame_img, thumb_path)
    except Exception:
        pass

    if not thumb_path.exists():
        ext_label = file_path.suffix.lstrip(".").upper() or "VID"
        _create_fallback_thumbnail(thumb_path, ext_label, "video")

    return info, features


def _iter_media_files(root: Path, recursive: bool) -> list[Path]:
    found: list[Path] = []
    if recursive:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in sorted(dirnames) if not d.startswith(".") and d != "_Trash_TrungLap"]
            for name in sorted(filenames):
                if name.startswith("."):
                    continue
                p = Path(dirpath) / name
                ext = p.suffix.lower()
                if ext in IMAGE_EXTS or ext in VIDEO_EXTS:
                    found.append(p)
    else:
        for entry in sorted(root.iterdir(), key=lambda p: p.name.lower()):
            if entry.is_file() and not entry.name.startswith("."):
                ext = entry.suffix.lower()
                if ext in IMAGE_EXTS or ext in VIDEO_EXTS:
                    found.append(entry)
    return found


def _format_label(ext: str) -> str:
    label = ext.lstrip(".").upper()
    if label == "JPEG":
        return "JPG"
    return label


def _process_single_file(p: Path, root: Path, stat: os.stat_result, file_id: str, cache_key: str) -> tuple[str, str, dict, str]:
    ext = p.suffix.lower()
    media_type = "video" if ext in VIDEO_EXTS else "image"

    if media_type == "video":
        meta, features = _extract_video_info(p, file_id)
    else:
        meta, features = _extract_image_info(p, file_id, stat.st_size)

    taken_at = meta.get("taken_at") or datetime.fromtimestamp(stat.st_mtime).isoformat()
    date_source = meta.get("date_source") or "file_mtime"
    gps_lat = meta.get("gps_lat")
    gps_lon = meta.get("gps_lon")

    loc_name, city, country = "", "", ""
    geo = reverse_geocode(gps_lat, gps_lon)
    if geo:
        loc_name, city, country = geo

    cam_make = meta.get("camera_make", "")
    cam_model = meta.get("camera_model", "")
    lens_model = meta.get("lens_model", "")
    device_brand, device_display = normalize_device_info(cam_make, cam_model, ext)
    has_camera_exif = bool(cam_make or cam_model or ext in RAW_EXTS)

    cat, conf, tags, reason = classify_media_item(
        filename=p.name,
        ext=ext,
        media_type=media_type,
        width=int(meta.get("width") or 0),
        height=int(meta.get("height") or 0),
        has_camera_exif=has_camera_exif,
        location_name=loc_name,
        city=city,
        features=features,
    )
    review_needed, review_reason = evaluate_review_flag(
        content_category=cat,
        confidence=conf,
        date_source=date_source,
        media_type=media_type,
        city=city,
    )
    quality_flags = evaluate_quality_flags(
        media_type=media_type,
        content_category=cat,
        sharpness_score=meta.get("sharpness_score"),
        brightness_mean=meta.get("brightness_mean"),
        ext=ext,
    )
    if "blurry" in quality_flags and "Hơi mờ" not in tags:
        tags = [*tags, "Hơi mờ"][:4]
    if "dark" in quality_flags and "Thiếu sáng" not in tags:
        tags = [*tags, "Thiếu sáng"][:4]

    try:
        rel_path = str(p.relative_to(root))
    except ValueError:
        rel_path = p.name

    payload = {
        "id": file_id,
        "filename": p.name,
        "path": str(p),
        "relative_path": rel_path,
        "ext": ext,
        "media_type": media_type,
        "format_label": _format_label(ext),
        "size_bytes": stat.st_size,
        "width": int(meta.get("width") or 0),
        "height": int(meta.get("height") or 0),
        "duration_seconds": meta.get("duration_seconds"),
        "codec": meta.get("codec"),
        "taken_at": taken_at,
        "date_source": date_source,
        "camera_make": cam_make,
        "camera_model": cam_model,
        "lens_model": lens_model,
        "device_brand": device_brand,
        "device_display": device_display,
        "gps_lat": gps_lat,
        "gps_lon": gps_lon,
        "location_name": loc_name,
        "city": city,
        "country": country,
        "content_category": cat,
        "content_confidence": conf,
        "ai_tags": tags,
        "ai_reason": reason,
        "thumbnail_url": f"/api/thumbnail/{file_id}",
        "media_url": f"/api/media/{file_id}",
        "sidecar_path": meta.get("sidecar_path"),
        "review_needed": review_needed,
        "review_reason": review_reason,
        "dhash": meta.get("dhash", ""),
        "sharpness_score": meta.get("sharpness_score"),
        "brightness_mean": meta.get("brightness_mean"),
        "quality_flags": quality_flags,
    }
    thumb_path = str(CACHE_DIR / f"{file_id}.jpg")
    return cache_key, str(p), payload, thumb_path


DEFAULT_CACHE_MAX_BYTES = 400 * 1024 * 1024


def get_cache_stats() -> dict:
    """Return thumbnail disk cache usage and SQLite metadata row count."""
    thumb_count = 0
    thumb_bytes = 0
    if CACHE_DIR.exists():
        for entry in CACHE_DIR.glob("*.jpg"):
            try:
                thumb_bytes += entry.stat().st_size
                thumb_count += 1
            except OSError:
                continue
    return {
        "thumb_count": thumb_count,
        "thumb_bytes": thumb_bytes,
        "db_rows": count_cached_rows(),
        "max_bytes": DEFAULT_CACHE_MAX_BYTES,
        "cache_dir": str(CACHE_DIR),
    }


def prune_thumbnail_cache(max_bytes: int = DEFAULT_CACHE_MAX_BYTES, clear_all: bool = False) -> dict:
    """Prune oldest thumbnail JPEGs via LRU when exceeding max_bytes, or clear entire cache."""
    entries: list[tuple[float, int, Path]] = []
    total_bytes = 0
    if CACHE_DIR.exists():
        for entry in CACHE_DIR.glob("*.jpg"):
            try:
                st = entry.stat()
                entries.append((st.st_mtime, st.st_size, entry))
                total_bytes += st.st_size
            except OSError:
                continue

    removed_thumbs = 0
    freed_bytes = 0

    if clear_all:
        for _, sz, path in entries:
            try:
                path.unlink()
                removed_thumbs += 1
                freed_bytes += sz
            except OSError:
                continue
        clear_cache()
        return {
            "removed_thumbs": removed_thumbs,
            "freed_bytes": freed_bytes,
            "remaining_thumbs": 0,
            "remaining_bytes": 0,
        }

    if total_bytes > max_bytes:
        target_bytes = int(max_bytes * 0.85)
        entries.sort(key=lambda t: t[0])  # oldest mtime first
        for _, sz, path in entries:
            if total_bytes <= target_bytes:
                break
            try:
                path.unlink()
                total_bytes -= sz
                removed_thumbs += 1
                freed_bytes += sz
            except OSError:
                continue

    remaining_thumbs = len(entries) - removed_thumbs
    return {
        "removed_thumbs": removed_thumbs,
        "freed_bytes": freed_bytes,
        "remaining_thumbs": remaining_thumbs,
        "remaining_bytes": max(0, total_bytes),
    }


def scan_directory_stream(
    path_str: str,
    recursive: bool = False,
    dup_sensitivity: str = "balanced",
) -> Iterator[str]:
    """Stream NDJSON progress events for parallel, SQLite-cached media scanning."""
    t0 = time.perf_counter()
    root = Path(path_str).expanduser().resolve()
    if not root.exists() or not root.is_dir():
        yield json.dumps({"type": "error", "message": f"Thư mục không tồn tại: {path_str}"}, ensure_ascii=False) + "\n"
        return
    if not is_safe_workspace_path(root):
        yield json.dumps({"type": "error", "message": "Không thể quét thư mục hệ thống để đảm bảo an toàn."}, ensure_ascii=False) + "\n"
        return

    media_paths = _iter_media_files(root, recursive=recursive)
    file_entries: list[tuple[Path, os.stat_result, str, str]] = []
    for p in media_paths:
        try:
            st = p.stat()
        except OSError:
            continue
        fid, ckey = _make_file_id_and_key(p, st)
        file_entries.append((p, st, fid, ckey))

    total = len(file_entries)
    workers = min(8, max(2, os.cpu_count() or 4))
    yield json.dumps(
        {"type": "discovered", "total": total, "workers": workers, "root_path": str(root)},
        ensure_ascii=False,
    ) + "\n"

    all_keys = [ckey for _, _, _, ckey in file_entries]
    cached_map = get_cached_batch(all_keys)
    cache_hits = 0

    items: list[MediaItem] = []
    uncached: list[tuple[Path, os.stat_result, str, str]] = []

    for p, st, fid, ckey in file_entries:
        FILE_INDEX[fid] = p
        CACHE_KEY_INDEX[fid] = ckey
        hit = cached_map.get(ckey)
        if hit is not None:
            thumb_p = hit.pop("_cached_thumb_path", str(CACHE_DIR / f"{fid}.jpg"))
            THUMB_INDEX[fid] = Path(thumb_p)
            sc = hit.get("sidecar_path")
            if sc and not Path(sc).exists():
                hit["sidecar_path"] = None
            hit["path"] = str(p)
            try:
                hit["relative_path"] = str(p.relative_to(root))
            except ValueError:
                hit["relative_path"] = p.name
            items.append(MediaItem.model_validate(hit))
            cache_hits += 1
        else:
            uncached.append((p, st, fid, ckey))

    done = cache_hits
    if uncached:
        yield json.dumps(
            {"type": "progress", "done": done, "total": total, "cache_hits": cache_hits, "workers": workers},
            ensure_ascii=False,
        ) + "\n"

        to_cache: list[tuple[str, str, dict, str]] = []
        emit_every = max(1, min(12, len(uncached) // 8 or 1))
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(_process_single_file, p, root, st, fid, ckey) for p, st, fid, ckey in uncached]
            for fut in concurrent.futures.as_completed(futures):
                ckey, path_str_item, payload, thumb_path = fut.result()
                fid = payload["id"]
                THUMB_INDEX[fid] = Path(thumb_path)
                CACHE_KEY_INDEX[fid] = ckey
                items.append(MediaItem.model_validate(payload))
                to_cache.append((ckey, path_str_item, payload, thumb_path))
                done += 1
                if done % emit_every == 0 or done == total:
                    yield json.dumps(
                        {"type": "progress", "done": done, "total": total, "cache_hits": cache_hits, "workers": workers},
                        ensure_ascii=False,
                    ) + "\n"

        put_cached_batch(to_cache)
        prune_thumbnail_cache()

    # Cross-file atomic pair detection (Sony RAW+JPG & iPhone Live Photo)
    paired_group_count = detect_shot_pairs(items)
    # Cross-file perceptual / SHA-256 duplicate & burst detection (ignores paired twins!)
    sens = dup_sensitivity if dup_sensitivity in {"strict", "balanced", "broad"} else "balanced"
    dup_group_count = detect_duplicates_and_bursts(items, sensitivity=sens)

    # Auto-hydrate cached Layer 2 AI Vision analyses (by exact cache_key or dHash)
    vis_by_key, vis_by_dhash = get_vision_batch(all_keys, [it.dhash for it in items if it.dhash])
    if vis_by_key or vis_by_dhash:
        for it in items:
            vrec = vis_by_key.get(CACHE_KEY_INDEX.get(it.id, ""))
            if vrec is None and it.dhash:
                vrec = vis_by_dhash.get(it.dhash)
            if vrec is not None:
                apply_vision_record_to_item(it, vrec)

    # Apply self-learned user corrections (dHash twin + Vietnamese token/OCR bigram overlap)
    learned_matched_count = apply_learned_memory_to_items(items)

    # Sort newest first
    items.sort(key=lambda x: x.taken_at, reverse=True)

    format_counter: Counter[str] = Counter(it.format_label for it in items)
    location_counter: Counter[str] = Counter(it.city for it in items if it.city)
    category_counter: Counter[str] = Counter(it.content_category for it in items)
    total_size = sum(it.size_bytes for it in items)
    geotagged = sum(1 for it in items if it.city)
    dates = [it.taken_at for it in items]
    sony_count = sum(1 for it in items if it.device_brand == "sony")
    iphone_count = sum(1 for it in items if it.device_brand == "iphone")
    review_needed_count = sum(1 for it in items if it.review_needed)
    dup_extra_count = sum(1 for it in items if it.dup_group_id and not it.dup_keep_best)
    dup_exact_count = sum(1 for it in items if it.dup_group_id and not it.dup_keep_best and it.dup_kind == "exact")
    dup_reclaimable_bytes = sum(it.size_bytes for it in items if it.dup_group_id and not it.dup_keep_best)
    blurry_count = sum(1 for it in items if "blurry" in it.quality_flags)
    dark_count = sum(1 for it in items if "dark" in it.quality_flags)
    vision_analyzed_count = sum(1 for it in items if it.vision_analyzed)
    elapsed_ms = int(round((time.perf_counter() - t0) * 1000))

    scan_id = f"scan_{uuid.uuid4().hex[:10]}"
    summary = ScanSummary(
        total_files=len(items),
        image_count=sum(1 for i in items if i.media_type == "image"),
        video_count=sum(1 for i in items if i.media_type == "video"),
        total_size_bytes=total_size,
        format_counts=dict(format_counter.most_common()),
        location_counts=dict(location_counter.most_common()),
        category_counts=dict(category_counter.most_common()),
        geotagged_count=geotagged,
        date_min=min(dates) if dates else None,
        date_max=max(dates) if dates else None,
        scan_duration_ms=elapsed_ms,
        cache_hits=cache_hits,
        sony_count=sony_count,
        iphone_count=iphone_count,
        paired_group_count=paired_group_count,
        review_needed_count=review_needed_count,
        dup_group_count=dup_group_count,
        dup_extra_count=dup_extra_count,
        dup_exact_count=dup_exact_count,
        dup_reclaimable_bytes=dup_reclaimable_bytes,
        blurry_count=blurry_count,
        dark_count=dark_count,
        vision_analyzed_count=vision_analyzed_count,
        learned_matched_count=learned_matched_count,
    )

    result = ScanResult(
        scan_id=scan_id,
        root_path=str(root),
        recursive=recursive,
        dup_sensitivity=sens,
        scanned_at=datetime.now(timezone.utc).isoformat(),
        items=items,
        summary=summary,
    )
    SCANS[scan_id] = result
    yield json.dumps({"type": "result", "scan": result.model_dump(mode="json")}, ensure_ascii=False) + "\n"


def scan_directory(
    path_str: str,
    recursive: bool = False,
    dup_sensitivity: str = "balanced",
) -> ScanResult:
    """Synchronous convenience wrapper around scan_directory_stream."""
    final_scan: Optional[ScanResult] = None
    last_error: Optional[str] = None
    for line in scan_directory_stream(path_str, recursive=recursive, dup_sensitivity=dup_sensitivity):
        evt = json.loads(line)
        if evt["type"] == "error":
            last_error = evt["message"]
        elif evt["type"] == "result":
            final_scan = ScanResult.model_validate(evt["scan"])
    if last_error:
        raise ValueError(last_error)
    if final_scan is None:
        raise ValueError("Không thể hoàn tất quá trình quét thư mục.")
    return final_scan
