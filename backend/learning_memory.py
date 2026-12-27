"""Self-learning preference memory ('AI tự học — càng dùng càng thông minh') for Lọc Hình Ảnh Pro v4.0.

Learns from user folder corrections via:
1. Perceptual dHash matching (Hamming distance <= 8) for visually similar documents/shots.
2. Distinctive Vietnamese token & OCR bigram overlap (ASCII-folded) for semantic reuse.
3. Concise few-shot preference bullets injected directly into Gemini Vision prompts.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Optional

from .cache_db import (
    clear_learning_entries,
    count_learning_entries,
    delete_learning_entry,
    list_learning_entries,
    upsert_learning_entry,
)
from .models import MediaItem


def _strip_vn(text: str) -> str:
    """Fold Vietnamese diacritics to lowercase ASCII for resilient matching."""
    t = (text or "").replace("đ", "d").replace("Đ", "d").lower()
    nfkd = unicodedata.normalize("NFKD", t)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))

CANONICAL_CATEGORIES = {
    "Đồ ăn & Ẩm thực",
    "Chân dung & Con người",
    "Phong cảnh & Du lịch",
    "Ảnh chụp màn hình",
    "Tài liệu & Hóa đơn",
    "Đồ họa & Khác",
}

_GENERIC_TOKENS = {
    "anh", "hinh", "jpg", "jpeg", "png", "webp", "gif", "heic", "heif", "arw", "dng",
    "mp4", "mov", "mkv", "avi", "webm", "video", "clip", "file", "tep", "cua", "voi",
    "tren", "duoi", "trong", "mot", "cac", "nhung", "duoc", "chup", "quay", "tai",
    "khong", "can", "duyet", "do", "hoa", "khac", "mau", "nen", "man", "goc", "theo",
    "nhan", "dien", "phat", "hien", "phan", "loai", "tich", "tu", "dong", "voi",
    "va", "hay", "cho", "la", "co", "den", "tu", "thieu", "exif", "gps", "metadata",
    "img", "dsc", "vid", "photo", "image", "gemini", "vision", "offline", "chu", "de",
    "ngay", "thang", "nam", "may", "sony", "iphone", "camera", "chua", "ro", "the",
    "nen", "kiem", "tra", "lai", "bang", "sang", "toi", "thap", "cao", "mat", "do",
    "sac", "net", "vung", "khung", "tam", "nay", "kia", "rat", "kha", "hoac",
}

_HIGH_SIGNAL_BIGRAMS = (
    "phieu luong",
    "bang luong",
    "hoa don",
    "bien lai",
    "sao ke",
    "bang ke",
    "chung tu",
    "hop dong",
    "to khai",
    "chuyen khoan",
    "ho chieu",
    "the can cuoc",
    "giay to",
    "bao cao",
    "ca phe",
    "pho bo",
    "tra sua",
    "banh mi",
    "com tam",
    "hoang hon",
    "binh minh",
    "bai bien",
    "doi thong",
    "chan dung",
    "gia dinh",
    "man hinh",
    "cau rong",
)


def _hamming_hex(a: str, b: str) -> int:
    ha = (a or "").strip()
    hb = (b or "").strip()
    if len(ha) != 16 or len(hb) != 16:
        return 999
    try:
        return (int(ha, 16) ^ int(hb, 16)).bit_count()
    except ValueError:
        return 999


def _infer_category_from_folder(target_folder: str) -> str:
    norm = _strip_vn(target_folder or "")
    if any(k in norm for k in ("phieu luong", "bang luong", "hoa don", "bien lai", "tai lieu", "sao ke", "chung tu", "giay to", "hop dong", "cccd", "cmnd", "ho chieu", "payslip", "salary", "invoice", "receipt", "bao cao", "bang ke")):
        return "Tài liệu & Hóa đơn"
    if any(k in norm for k in ("man hinh", "screenshot", "giao dien", "capture")):
        return "Ảnh chụp màn hình"
    if any(k in norm for k in ("do an", "am thuc", "cafe", "ca phe", "coffee", "quan", "nha hang", "mon an", "food")):
        return "Đồ ăn & Ẩm thực"
    if any(k in norm for k in ("chan dung", "con nguoi", "gia dinh", "ban be", "selfie", "portrait", "em be", "anh cuoi")):
        return "Chân dung & Con người"
    if any(k in norm for k in ("phong canh", "du lich", "chuyen di", "bien", "nui", "hoang hon", "da lat", "phu quoc", "da nang")):
        return "Phong cảnh & Du lịch"
    return ""


def _extract_distinctive_tokens(text: str, tags: Optional[list[str]] = None) -> tuple[set[str], set[str]]:
    """Return (distinctive_tokens, distinctive_bigrams) from Vietnamese text & tags."""
    combined = f"{text or ''} {' '.join(tags or [])}"
    norm = _strip_vn(combined).replace("_", " ").replace("-", " ")
    raw_words = [
        w
        for w in re.split(r"[^a-z0-9]+", norm)
        if w and len(w) >= 3 and not w.isdigit() and w not in _GENERIC_TOKENS
    ]
    tokens = set(raw_words)
    bigrams: set[str] = set()
    for bg in _HIGH_SIGNAL_BIGRAMS:
        if bg in norm:
            bigrams.add(bg)
    for i in range(len(raw_words) - 1):
        bg = f"{raw_words[i]} {raw_words[i + 1]}"
        if bg in _HIGH_SIGNAL_BIGRAMS:
            bigrams.add(bg)
    return tokens, bigrams


def record_correction(
    item: MediaItem,
    target_folder: str,
    target_category: str = "",
    db_path: Optional[Path] = None,
) -> dict:
    """Persist a user folder correction so similar future photos/documents route accurately."""
    clean_folder = (target_folder or "").strip()
    if not clean_folder:
        raise ValueError("Tên thư mục đích không được để trống.")
    cat = (target_category or "").strip()
    if cat not in CANONICAL_CATEGORIES:
        cat = _infer_category_from_folder(clean_folder)

    caption = (item.vision_caption or item.ai_reason or item.filename).strip()
    # Keep caption focused rather than storing verbose generic fallback explanations
    if not item.vision_caption and caption.startswith(("Ảnh ", "Đoán theo ", "Phát hiện ")):
        caption = f"{item.filename} ({clean_folder})"
    tags = list(item.vision_tags or []) or [
        t for t in (item.ai_tags or []) if _strip_vn(t) not in {"can duyet", "jpg", "jpeg", "png", "webp", "raw", "video"}
    ]

    return upsert_learning_entry(
        {
            "dhash": (item.dhash or "").strip(),
            "source_category": item.content_category or "",
            "target_folder": clean_folder,
            "target_category": cat,
            "caption_vi": caption,
            "tags_vi": tags,
            "ocr_text": item.vision_ocr or "",
            "camera_model": item.device_display or "",
            "city": item.city or "",
            "ext": item.ext or "",
        },
        db_path=db_path,
    )


def apply_learned_memory_to_items(items: list[MediaItem], db_path: Optional[Path] = None) -> int:
    """Match items against learned user corrections using dHash proximity or semantic/OCR token overlap."""
    for it in items:
        it.learned_target_folder = ""
        it.learned_reason = ""

    entries = list_learning_entries(limit=150, db_path=db_path)
    if not entries or not items:
        return 0

    prepped = []
    for e in entries:
        toks, bigrams = _extract_distinctive_tokens(
            f"{e.get('caption_vi', '')} {e.get('ocr_text', '')} {e.get('target_folder', '')}",
            e.get("tags_vi") or [],
        )
        prepped.append((e, toks, bigrams))

    matched_count = 0
    for it in items:
        it_text = f"{it.vision_caption or ''} {it.vision_ocr or ''} {it.filename or ''}"
        it_tags = list(it.vision_tags or []) or [
            t for t in (it.ai_tags or []) if _strip_vn(t) not in {"can duyet", "jpg", "jpeg", "png", "webp", "raw", "video"}
        ]
        it_toks, it_bigrams = _extract_distinctive_tokens(it_text, it_tags)

        best_entry = None
        best_reason = ""
        best_score = 0.0

        for e, e_toks, e_bigrams in prepped:
            # 1. Perceptual dHash match (same visual template/layout/document!)
            if e.get("dhash") and it.dhash:
                dist = _hamming_hex(e["dhash"], it.dhash)
                if dist <= 8:
                    score = 100.0 - dist + min(10.0, float(e.get("hits") or 1))
                    if score > best_score:
                        best_score = score
                        best_entry = e
                        best_reason = f"AI đã học mẫu tương tự (dHash Δ={dist}) → '{e['target_folder']}'"
                    continue

            # 2. High-signal OCR/tag bigram match (e.g. "phieu luong", "bang luong", "hoa don")
            shared_bi = it_bigrams & e_bigrams
            if shared_bi:
                bi_label = sorted(shared_bi)[0]
                score = 40.0 + len(shared_bi) * 8.0 + min(10.0, float(e.get("hits") or 1))
                if score > best_score:
                    best_score = score
                    best_entry = e
                    best_reason = f"AI đã học từ khóa '{bi_label}' → '{e['target_folder']}'"
                continue

            # 3. General distinctive token overlap (>= 2 shared meaningful tokens)
            if e_toks and it_toks:
                shared = it_toks & e_toks
                if len(shared) >= 2:
                    score = 20.0 + len(shared) * 5.0 + min(8.0, float(e.get("hits") or 1))
                    if score > best_score:
                        best_score = score
                        best_entry = e
                        top_shared = ", ".join(sorted(shared)[:3])
                        best_reason = f"AI đã học từ chỉnh sửa trước ({top_shared}) → '{e['target_folder']}'"

        if best_entry:
            it.learned_target_folder = best_entry["target_folder"]
            it.learned_reason = best_reason
            if it.media_type == "image" and best_entry.get("target_category") in CANONICAL_CATEGORIES:
                it.content_category = best_entry["target_category"]
            it.content_confidence = max(float(it.content_confidence or 0.0), 0.90)
            if it.review_needed:
                rr_low = (it.review_reason or "").lower()
                is_meta_issue = any(
                    k in rr_low for k in ("gps", "ngày", "exif", "mtime", "tọa độ", "thiếu thông tin thời gian")
                )
                if not is_meta_issue:
                    it.review_needed = False
                    it.review_reason = ""
            matched_count += 1

    return matched_count


def build_few_shot_memory_prompt(max_items: int = 10, db_path: Optional[Path] = None) -> str:
    """Format top learned preferences into concise Vietnamese few-shot instructions for Gemini Vision."""
    entries = list_learning_entries(limit=max_items, db_path=db_path)
    if not entries:
        return ""
    lines: list[str] = []
    for e in entries:
        desc = (e.get("caption_vi") or ", ".join(e.get("tags_vi") or []) or e.get("ocr_text") or "").strip()
        if len(desc) > 90:
            desc = desc[:90] + "…"
        cat_part = f'nhóm "{e["target_category"]}", ' if e.get("target_category") else ""
        hit_part = f" (đã xác nhận {e['hits']}×)" if int(e.get("hits") or 1) >= 2 else ""
        lines.append(f'- Ảnh dạng "{desc}" → {cat_part}thư mục ưa thích "{e["target_folder"]}"{hit_part}')
    return "\n".join(lines)


__all__ = [
    "record_correction",
    "apply_learned_memory_to_items",
    "build_few_shot_memory_prompt",
    "list_learning_entries",
    "delete_learning_entry",
    "clear_learning_entries",
    "count_learning_entries",
]
