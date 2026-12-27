"""Layer 1 Offline Vietnamese Natural-Language Filter Engine for Lọc Hình Ảnh Pro v3.1.

Zero external API calls, sub-20ms matching on 7,600+ items.
Parses Vietnamese queries combining topics/categories, locations/aliases (e.g. Sài Gòn -> TP. Hồ Chí Minh),
dates/ranges/months/years/weekends, media types, devices/lenses, formats, pairs, quality, size, and orientation.
"""

from __future__ import annotations

import copy
import re
import time
import unicodedata
import uuid
from datetime import datetime, timedelta
from typing import Optional

from .camera_formats import RAW_EXTS
from .geocoder import KNOWN_LOCATIONS
from .models import (
    MediaItem,
    NLCriteriaChip,
    NLFilterResponse,
    ProposedFolder,
    ScanResult,
)
from .organizer import sanitize_folder_name


def _strip_vn(text: str) -> str:
    """Lowercase ASCII-folded Vietnamese text with collapsed spaces."""
    if not text:
        return ""
    s = text.replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = s.lower()
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _word_match(norm_text: str, phrase: str) -> bool:
    """Match phrase on token/word boundaries inside normalized ASCII text."""
    pat = r"(?:^|[\s,.;:!?()\"'/_-])" + re.escape(phrase) + r"(?:$|[\s,.;:!?()\"'/_-])"
    return bool(re.search(pat, norm_text))


# Build comprehensive city & country alias dictionaries from geocoder KNOWN_LOCATIONS
_CITY_ALIASES: list[tuple[str, str]] = [
    ("tp ho chi minh", "TP. Hồ Chí Minh"),
    ("tp.ho chi minh", "TP. Hồ Chí Minh"),
    ("tp. hcm", "TP. Hồ Chí Minh"),
    ("ho chi minh", "TP. Hồ Chí Minh"),
    ("sai gon", "TP. Hồ Chí Minh"),
    ("saigon", "TP. Hồ Chí Minh"),
    ("tphcm", "TP. Hồ Chí Minh"),
    ("tp hcm", "TP. Hồ Chí Minh"),
    ("hcm", "TP. Hồ Chí Minh"),
    ("sg", "TP. Hồ Chí Minh"),
    ("ha noi", "Hà Nội"),
    ("hanoi", "Hà Nội"),
    ("hn", "Hà Nội"),
    ("da lat", "Đà Lạt"),
    ("dalat", "Đà Lạt"),
    ("phu quoc", "Phú Quốc"),
    ("phuquoc", "Phú Quốc"),
    ("da nang", "Đà Nẵng"),
    ("danang", "Đà Nẵng"),
    ("nha trang", "Nha Trang"),
    ("nhatrang", "Nha Trang"),
    ("hoi an", "Hội An"),
    ("hoian", "Hội An"),
    ("vung tau", "Vũng Tàu"),
    ("vungtau", "Vũng Tàu"),
    ("ha long", "Hạ Long"),
    ("halong", "Hạ Long"),
    ("sa pa", "Sa Pa"),
    ("sapa", "Sa Pa"),
    ("can tho", "Cần Thơ"),
    ("hai phong", "Hải Phòng"),
    ("quy nhon", "Quy Nhơn"),
    ("mui ne", "Phan Thiết"),
    ("phan thiet", "Phan Thiết"),
    ("con dao", "Côn Đảo"),
    ("ha giang", "Hà Giang"),
    ("ninh binh", "Ninh Bình"),
    ("moc chau", "Mộc Châu"),
    ("hue", "Huế"),
]

_CITY_TO_ALIASES: dict[str, list[str]] = {}
for _loc_name, _city, _country, _lat, _lon in KNOWN_LOCATIONS:
    _norm_city = _strip_vn(_city)
    if _norm_city and len(_norm_city) >= 3:
        _CITY_ALIASES.append((_norm_city, _city))
    _CITY_TO_ALIASES.setdefault(_city, [])
    if _norm_city not in _CITY_TO_ALIASES[_city]:
        _CITY_TO_ALIASES[_city].append(_norm_city)

for _alias, _city in list(_CITY_ALIASES):
    _CITY_TO_ALIASES.setdefault(_city, [])
    if _alias not in _CITY_TO_ALIASES[_city]:
        _CITY_TO_ALIASES[_city].append(_alias)

# Deduplicate & sort longest alias first so "tp ho chi minh" matches before "hcm"
_seen_aliases: set[str] = set()
_SORTED_CITY_ALIASES: list[tuple[str, str]] = []
for _a, _c in sorted(_CITY_ALIASES, key=lambda x: -len(x[0])):
    if _a not in _seen_aliases:
        _seen_aliases.add(_a)
        _SORTED_CITY_ALIASES.append((_a, _c))

_COUNTRIES: list[tuple[str, str]] = sorted(
    list({(_strip_vn(c), c) for _, _, c, _, _ in KNOWN_LOCATIONS if c}),
    key=lambda x: -len(x[0]),
)

# Categories: (canonical_category, short_label, generic_phrases, specific_phrases)
_CATEGORY_DEFS: list[tuple[str, str, list[str], list[str]]] = [
    (
        "Đồ ăn & Ẩm thực",
        "Đồ ăn",
        ["do an", "am thuc", "mon an", "an uong", "thuc an", "quan an", "nha hang", "bua an", "food", "brunch", "lunch", "dinner"],
        ["cafe", "ca phe", "coffee", "pho", "bun bo", "bun", "com tam", "banh mi", "banh", "tra sua", "latte"],
    ),
    (
        "Phong cảnh & Du lịch",
        "Phong cảnh",
        ["phong canh", "du lich", "canh dep", "thien nhien", "chuyen di", "landscape", "travel"],
        ["bai bien", "bien", "nui", "doi thong", "hoang hon", "binh minh", "cau rong", "sunset", "sunrise", "beach"],
    ),
    (
        "Chân dung & Con người",
        "Chân dung",
        ["chan dung", "con nguoi", "portrait", "selfie", "gia dinh", "ban be", "em be", "anh cuoi", "ky yeu"],
        [],
    ),
    (
        "Tài liệu & Hóa đơn",
        "Hóa đơn",
        [
            "hoa don", "bien lai", "tai lieu", "giay to", "chung tu", "bill", "receipt",
            "invoice", "hop dong", "cccd", "cmnd", "phieu luong", "bang luong",
            "payslip", "salary", "payroll", "sao ke", "bang ke", "ho chieu", "passport",
        ],
        [],
    ),
    (
        "Ảnh chụp màn hình",
        "Màn hình",
        ["chup man hinh", "anh man hinh", "man hinh", "screenshot", "capture", "giao dien"],
        [],
    ),
    (
        "Đồ họa & Khác",
        "Đồ họa",
        ["do hoa", "banner", "poster", "logo", "icon", "sticker", "meme", "thiet ke", "graphic", "design"],
        [],
    ),
]

_FOOD_ITEM_MARKERS = (
    "pho",
    "phobo",
    "cafe",
    "caphe",
    "ca phe",
    "coffee",
    "food",
    "banh",
    "trasua",
    "tra sua",
    "comtam",
    "com tam",
    "amthuc",
    "am thuc",
    "monan",
    "mon an",
    "latte",
    "brunch",
    "bua an",
    "do an",
)

_STOP_WORDS = {
    "loc", "tim", "xem", "lay", "chon", "gom", "tach", "tao", "cho", "toi", "giup", "minh",
    "em", "anh", "chi", "nhung", "cac", "tat", "ca", "cua", "duoc", "chup", "quay", "o", "tai",
    "vao", "tu", "den", "la", "co", "va", "voi", "hay", "hoac", "nha", "nhe", "di", "na", "nao",
    "hinh", "anh", "tam", "buc", "file", "tep", "thu", "muc", "ngay", "thang", "nam",
    "photo", "photos", "image", "images", "pic", "pics", "in", "on", "at", "from", "to", "the", "of", "and",
}

_FORMAT_EXPANSIONS = {
    "raw": ["ARW", "DNG", "CR2", "NEF", "RAW"],
    "arw": ["ARW"],
    "dng": ["DNG"],
    "cr2": ["CR2"],
    "nef": ["NEF"],
    "heic": ["HEIC", "HEIF"],
    "heif": ["HEIC", "HEIF"],
    "jpg": ["JPG"],
    "jpeg": ["JPG"],
    "png": ["PNG"],
    "webp": ["WEBP"],
    "gif": ["GIF"],
    "mp4": ["MP4"],
    "mov": ["MOV"],
    "webm": ["WEBM"],
    "mkv": ["MKV"],
    "avi": ["AVI"],
}

_IMAGE_ONLY_FORMATS = {"ARW", "DNG", "CR2", "NEF", "RAW", "HEIC", "HEIF", "JPG", "PNG", "WEBP", "GIF"}
_VIDEO_ONLY_FORMATS = {"MP4", "MOV", "WEBM", "MKV", "AVI"}


def _empty_criteria() -> dict:
    return {
        "categories": [],
        "sub_keywords": [],
        "cities": [],
        "countries": [],
        "gps_mode": None,
        "media_type": None,
        "exact_date": None,
        "day_month": None,
        "date_from": None,
        "date_to": None,
        "month_day_from": None,
        "month_day_to": None,
        "year": None,
        "month": None,
        "weekend_only": False,
        "no_exif": False,
        "relative_days": None,
        "device_brands": [],
        "device_keywords": [],
        "lens_keywords": [],
        "formats": [],
        "pair_kinds": [],
        "has_sidecar": False,
        "quality_flags": [],
        "exclude_blurry": False,
        "dup_only": False,
        "review_only": False,
        "size_min_mb": None,
        "size_max_mb": None,
        "orientation": None,
        "keywords": [],
        "custom_folder_name": None,
    }


def _valid_dm(d: int, m: int) -> bool:
    return 1 <= m <= 12 and 1 <= d <= 31


def parse_vietnamese_query(query: str) -> dict:
    """Parse a natural-language Vietnamese photo filter query into structured criteria."""
    c = _empty_criteria()
    raw = (query or "").strip()
    if not raw:
        return c

    working_raw = raw

    # 1. Optional explicit target folder name
    m_folder = re.search(
        r'(?:vào|tao|tạo|đặt\s+tên|dat\s+ten|thành|thanh)\s+(?:thư\s+mục|thu\s+muc)\s+["“]?([^"”\n,;.]+)["”]?',
        working_raw,
        flags=re.IGNORECASE,
    )
    if not m_folder:
        m_folder = re.search(
            r'(?:đặt\s+tên|dat\s+ten)\s+["“]([^"”]+)["”]',
            working_raw,
            flags=re.IGNORECASE,
        )
    if m_folder:
        c["custom_folder_name"] = sanitize_folder_name(m_folder.group(1).strip())
        working_raw = working_raw[: m_folder.start()] + " " + working_raw[m_folder.end() :]

    norm = _strip_vn(working_raw)
    now = datetime.now()

    # 2. Dates & Ranges
    m_range = re.search(
        r"tu\s+(?:ngay\s+)?(\d{1,2})[/-](\d{1,2})(?:[/-](\d{4}))?\s*(?:den|toi|-)\s*(?:ngay\s+)?(\d{1,2})[/-](\d{1,2})(?:[/-](\d{4}))?",
        norm,
    )
    if m_range:
        d1, m1, y1, d2, m2, y2 = m_range.groups()
        d1i, m1i, d2i, m2i = int(d1), int(m1), int(d2), int(m2)
        if _valid_dm(d1i, m1i) and _valid_dm(d2i, m2i):
            if y1 or y2:
                yy1 = int(y1 or y2)
                yy2 = int(y2 or y1)
                c["date_from"] = f"{yy1:04d}-{m1i:02d}-{d1i:02d}"
                c["date_to"] = f"{yy2:04d}-{m2i:02d}-{d2i:02d}"
            else:
                c["month_day_from"] = f"{m1i:02d}-{d1i:02d}"
                c["month_day_to"] = f"{m2i:02d}-{d2i:02d}"
            norm = norm[: m_range.start()] + " " + norm[m_range.end() :]
    else:
        # Full date DD/MM/YYYY or DD-MM-YYYY
        m_full = re.search(r"(?:ngay\s+)?(\d{1,2})[/-](\d{1,2})[/-](\d{4})", norm)
        m_iso = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", norm)
        m_vn_full = re.search(r"ngay\s+(\d{1,2})\s+thang\s+(\d{1,2})\s+nam\s+(\d{4})", norm)
        if m_full and _valid_dm(int(m_full.group(1)), int(m_full.group(2))):
            d, m, y = int(m_full.group(1)), int(m_full.group(2)), int(m_full.group(3))
            c["exact_date"] = f"{y:04d}-{m:02d}-{d:02d}"
            norm = norm[: m_full.start()] + " " + norm[m_full.end() :]
        elif m_iso and _valid_dm(int(m_iso.group(3)), int(m_iso.group(2))):
            y, m, d = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
            c["exact_date"] = f"{y:04d}-{m:02d}-{d:02d}"
            norm = norm[: m_iso.start()] + " " + norm[m_iso.end() :]
        elif m_vn_full and _valid_dm(int(m_vn_full.group(1)), int(m_vn_full.group(2))):
            d, m, y = int(m_vn_full.group(1)), int(m_vn_full.group(2)), int(m_vn_full.group(3))
            c["exact_date"] = f"{y:04d}-{m:02d}-{d:02d}"
            norm = norm[: m_vn_full.start()] + " " + norm[m_vn_full.end() :]
        else:
            # Month + Year (e.g. "tháng 8/2026", "tháng 8 năm 2026", "t8/2026")
            m_my = re.search(r"(?:thang\s+|\bt)(\d{1,2})(?:\s*/\s*|\s+nam\s+)(\d{4})\b", norm)
            if m_my and 1 <= int(m_my.group(1)) <= 12:
                c["month"] = int(m_my.group(1))
                c["year"] = int(m_my.group(2))
                norm = norm[: m_my.start()] + " " + norm[m_my.end() :]
            else:
                # Day + Month without year (e.g. "ngày 1/1", "ngày 2/11", "15/8", "ngày 15 tháng 8")
                m_dm_text = re.search(r"ngay\s+(\d{1,2})\s+thang\s+(\d{1,2})\b", norm)
                m_dm = re.search(r"(?:ngay\s+)?(\d{1,2})[/-](\d{1,2})(?![/-]\d)", norm)
                if m_dm_text and _valid_dm(int(m_dm_text.group(1)), int(m_dm_text.group(2))):
                    d, m = int(m_dm_text.group(1)), int(m_dm_text.group(2))
                    c["day_month"] = f"{m:02d}-{d:02d}"
                    norm = norm[: m_dm_text.start()] + " " + norm[m_dm_text.end() :]
                elif m_dm and _valid_dm(int(m_dm.group(1)), int(m_dm.group(2))):
                    d, m = int(m_dm.group(1)), int(m_dm.group(2))
                    c["day_month"] = f"{m:02d}-{d:02d}"
                    norm = norm[: m_dm.start()] + " " + norm[m_dm.end() :]

    if not c["exact_date"] and not c["day_month"] and not c["month"]:
        m_mon = re.search(r"(?:thang\s+|\bt)(1[0-2]|[1-9])\b", norm)
        if m_mon:
            c["month"] = int(m_mon.group(1))
    if not c["exact_date"] and not c["year"]:
        m_yr = re.search(r"(?:nam\s+)?\b(20\d{2}|199\d)\b", norm)
        if m_yr:
            c["year"] = int(m_yr.group(1))

    # Relative dates
    if _word_match(norm, "hom nay"):
        c["exact_date"] = now.strftime("%Y-%m-%d")
    elif _word_match(norm, "hom qua"):
        c["exact_date"] = (now - timedelta(days=1)).strftime("%Y-%m-%d")
    elif re.search(r"\b7\s*ngay\b", norm) or _word_match(norm, "tuan nay") or _word_match(norm, "tuan qua"):
        c["relative_days"] = 7
    elif re.search(r"\b30\s*ngay\b", norm) or _word_match(norm, "thang nay"):
        c["relative_days"] = 30
    elif _word_match(norm, "nam nay") and not c["year"]:
        c["year"] = now.year

    if _word_match(norm, "cuoi tuan"):
        c["weekend_only"] = True
    if _word_match(norm, "thieu exif") or _word_match(norm, "khong co ngay") or _word_match(norm, "khong exif"):
        c["no_exif"] = True

    # 3. Locations (GPS status, cities, countries)
    if _word_match(norm, "thieu gps") or _word_match(norm, "khong co gps") or _word_match(norm, "khong gps"):
        c["gps_mode"] = "no_gps"
    elif _word_match(norm, "co gps"):
        c["gps_mode"] = "has_gps"

    loc_scan = norm
    for alias, city in _SORTED_CITY_ALIASES:
        if alias == "sg" and re.search(r"\b(do|mon)\s+sg\b", loc_scan):
            continue
        if _word_match(loc_scan, alias):
            if city not in c["cities"]:
                c["cities"].append(city)
            pat = r"(?:^|[\s,.;:!?()\"'/_-])" + re.escape(alias) + r"(?:$|[\s,.;:!?()\"'/_-])"
            loc_scan = re.sub(pat, " ", loc_scan)

    if not c["cities"]:
        ambiguous_countries = {"anh", "y", "ao", "my", "duc", "lao", "uc", "sec"}
        raw_lower = working_raw.lower()
        for c_norm, c_name in _COUNTRIES:
            if c_norm == "viet nam":
                continue
            if c_norm in ambiguous_countries:
                # Avoid false positives like "ảnh" -> "anh" or "áo" -> "ao"
                prep_pat = r"(?:^|[\s,.;:!?()\"'/_-])(?:o|tai|nuoc|ben)\s+" + re.escape(c_norm) + r"(?:$|[\s,.;:!?()\"'/_-])"
                if not re.search(prep_pat, loc_scan):
                    continue
                if c_norm == "anh" and not re.search(r"(?:^|\s)(?:ở|tại|nước|bên|o|tai|nuoc|ben)\s+anh(?:$|\s|[.,!?])", raw_lower):
                    continue
                if c_norm == "ao" and re.search(r"\báo\b", raw_lower):
                    continue
            elif not _word_match(loc_scan, c_norm):
                continue
            if c_name not in c["countries"]:
                c["countries"].append(c_name)

    # 4. Categories / Subjects
    for cat_canon, _short, generics, specifics in _CATEGORY_DEFS:
        hit_generic = any(_word_match(norm, p) for p in generics)
        hit_specifics = [p for p in specifics if _word_match(norm, p)]
        if hit_generic or hit_specifics:
            if cat_canon not in c["categories"]:
                c["categories"].append(cat_canon)
            # Only restrict to specific dish/subject when user did NOT use the generic category phrase
            if cat_canon == "Đồ ăn & Ẩm thực" and not hit_generic and hit_specifics:
                for sp in hit_specifics:
                    if sp not in c["sub_keywords"]:
                        c["sub_keywords"].append(sp)

    # 5. Devices, Lenses, Formats & Pairs
    if _word_match(norm, "sony"):
        c["device_brands"].append("sony")
    if _word_match(norm, "iphone") or _word_match(norm, "apple"):
        c["device_brands"].append("iphone")

    for dk in ("fujifilm", "fuji", "canon", "samsung", "nikon", "a7iv", "a7 iv", "a7cm2", "a7c", "x-t5", "x100vi", "16 pro", "15 pro"):
        if _word_match(norm, dk):
            c["device_keywords"].append("fuji" if dk == "fujifilm" else dk.replace(" ", ""))

    for lk in ("24-70", "50mm", "35mm", "85mm", "70-200"):
        if _word_match(norm, lk) or lk in norm:
            c["lens_keywords"].append(lk)

    for fmt_key, expanded in _FORMAT_EXPANSIONS.items():
        if _word_match(norm, fmt_key):
            for ex in expanded:
                if ex not in c["formats"]:
                    c["formats"].append(ex)

    if _word_match(norm, "raw+jpg") or _word_match(norm, "cap raw") or _word_match(norm, "raw jpg"):
        c["pair_kinds"].append("raw_jpg")
    if _word_match(norm, "live photo") or _word_match(norm, "livephoto") or _word_match(norm, "anh live"):
        c["pair_kinds"].append("live_photo")
    if _word_match(norm, "xml") or _word_match(norm, "sidecar"):
        c["has_sidecar"] = True

    # 6. Quality / Duplicates / Review
    if _word_match(norm, "khong mo") or _word_match(norm, "ro net") or _word_match(norm, "net nhat") or _word_match(norm, "anh net"):
        c["exclude_blurry"] = True
    elif _word_match(norm, "bi mo") or _word_match(norm, "mo") or _word_match(norm, "out net") or _word_match(norm, "blurry"):
        c["quality_flags"].append("blurry")

    if _word_match(norm, "thieu sang") or _word_match(norm, "bi toi") or _word_match(norm, "anh toi") or _word_match(norm, "chup toi"):
        c["quality_flags"].append("dark")

    if _word_match(norm, "trung") or _word_match(norm, "burst") or _word_match(norm, "duplicate"):
        c["dup_only"] = True
    if _word_match(norm, "can duyet") or _word_match(norm, "nghi ngo") or _word_match(norm, "kiem tra lai"):
        c["review_only"] = True

    # 7. Size & Orientation
    m_gt = re.search(r"(?:tren|lon hon|>|>=)\s*(\d+(?:\.\d+)?)\s*mb\b", norm)
    m_lt = re.search(r"(?:duoi|nho hon|<|<=)\s*(\d+(?:\.\d+)?)\s*mb\b", norm)
    if m_gt:
        c["size_min_mb"] = float(m_gt.group(1))
    elif _word_match(norm, "anh nang") or _word_match(norm, "file nang") or _word_match(norm, "nang"):
        c["size_min_mb"] = 5.0
    if m_lt:
        c["size_max_mb"] = float(m_lt.group(1))
    elif _word_match(norm, "anh nhe") or _word_match(norm, "file nhe"):
        c["size_max_mb"] = 1.0

    if _word_match(norm, "anh ngang") or _word_match(norm, "khung ngang"):
        c["orientation"] = "landscape"
    elif _word_match(norm, "anh doc") or _word_match(norm, "khung doc"):
        c["orientation"] = "portrait"
    elif _word_match(norm, "anh vuong"):
        c["orientation"] = "square"
    elif _word_match(norm, "4k"):
        c["orientation"] = "4k"

    # 8. Media type (video vs image) with negation handling
    neg_video = bool(re.search(r"\b(tru|khong lay|bo|khong phai)\s+video\b", norm))
    has_video = any(_word_match(norm, w) for w in ("video", "clip", "phim")) and not neg_video
    has_image = any(_word_match(norm, w) for w in ("anh", "hinh", "photo", "chi anh", "chi lay anh"))
    if has_video and not has_image:
        c["media_type"] = "video"
    elif has_video and has_image:
        c["media_type"] = None
    elif neg_video or _word_match(norm, "chi anh") or _word_match(norm, "chi lay anh"):
        c["media_type"] = "image"
    elif c["categories"] and "Video" not in c["categories"] and not c["has_sidecar"]:
        c["media_type"] = "image"
    elif c["formats"] and set(c["formats"]).issubset(_IMAGE_ONLY_FORMATS):
        c["media_type"] = "image"
    elif c["formats"] and set(c["formats"]).issubset(_VIDEO_ONLY_FORMATS):
        c["media_type"] = "video"

    # 9. Residual fallback keywords only if NO structured filter matched
    if not _has_structured_criteria(c):
        tokens = [
            tok
            for tok in re.split(r"[\s,.;:!?()\"']+", norm)
            if tok and len(tok) >= 2 and tok not in _STOP_WORDS
        ]
        c["keywords"] = tokens[:5]

    return c


def _has_structured_criteria(c: dict) -> bool:
    return any(
        [
            c.get("categories"),
            c.get("cities"),
            c.get("countries"),
            c.get("gps_mode"),
            c.get("media_type"),
            c.get("exact_date"),
            c.get("day_month"),
            c.get("date_from"),
            c.get("date_to"),
            c.get("month_day_from"),
            c.get("month_day_to"),
            c.get("year"),
            c.get("month"),
            c.get("weekend_only"),
            c.get("no_exif"),
            c.get("relative_days"),
            c.get("device_brands"),
            c.get("device_keywords"),
            c.get("lens_keywords"),
            c.get("formats"),
            c.get("pair_kinds"),
            c.get("has_sidecar"),
            c.get("quality_flags"),
            c.get("exclude_blurry"),
            c.get("dup_only"),
            c.get("review_only"),
            c.get("size_min_mb") is not None,
            c.get("size_max_mb") is not None,
            c.get("orientation"),
        ]
    )


def _match_food_item(it: MediaItem, sub_keywords: list[str]) -> bool:
    hay = _strip_vn(
        f"{it.filename} {it.content_category} {' '.join(it.ai_tags or [])} "
        f"{it.vision_caption or ''} {' '.join(it.vision_tags or [])} {it.vision_ocr or ''}"
    )
    hay_compact = hay.replace("_", " ").replace("-", " ")
    if sub_keywords:
        return any(sp in hay_compact or sp.replace(" ", "") in hay_compact.replace(" ", "") for sp in sub_keywords)
    if it.content_category == "Đồ ăn & Ẩm thực":
        return True
    return any(m in hay_compact or m.replace(" ", "") in hay_compact.replace(" ", "") for m in _FOOD_ITEM_MARKERS)


def match_items_by_criteria(items: list[MediaItem], criteria: dict) -> list[MediaItem]:
    """Filter MediaItems using AND across active criteria dimensions, keeping RAW/Live pairs intact."""
    now = datetime.now()
    MB = 1024 * 1024
    matched: list[MediaItem] = []

    cats = criteria.get("categories") or []
    sub_kws = criteria.get("sub_keywords") or []
    cities = criteria.get("cities") or []
    countries = criteria.get("countries") or []
    gps_mode = criteria.get("gps_mode")
    media_type = criteria.get("media_type")
    exact_date = criteria.get("exact_date")
    day_month = criteria.get("day_month")
    date_from = criteria.get("date_from")
    date_to = criteria.get("date_to")
    md_from = criteria.get("month_day_from")
    md_to = criteria.get("month_day_to")
    year = criteria.get("year")
    month = criteria.get("month")
    weekend_only = bool(criteria.get("weekend_only"))
    no_exif = bool(criteria.get("no_exif"))
    rel_days = criteria.get("relative_days")
    dev_brands = criteria.get("device_brands") or []
    dev_kws = criteria.get("device_keywords") or []
    lens_kws = criteria.get("lens_keywords") or []
    formats = [f.upper() for f in (criteria.get("formats") or [])]
    pair_kinds = criteria.get("pair_kinds") or []
    has_sidecar = bool(criteria.get("has_sidecar"))
    q_flags = criteria.get("quality_flags") or []
    exclude_blurry = bool(criteria.get("exclude_blurry"))
    dup_only = bool(criteria.get("dup_only"))
    review_only = bool(criteria.get("review_only"))
    size_min_mb = criteria.get("size_min_mb")
    size_max_mb = criteria.get("size_max_mb")
    orientation = criteria.get("orientation")
    keywords = criteria.get("keywords") or []

    for it in items:
        if media_type and it.media_type != media_type:
            continue

        if cats:
            cat_ok = False
            for cat in cats:
                if cat == "Đồ ăn & Ẩm thực":
                    if _match_food_item(it, sub_kws):
                        cat_ok = True
                        break
                elif it.content_category == cat:
                    cat_ok = True
                    break
            if not cat_ok:
                continue

        if cities:
            loc_hay = _strip_vn(f"{it.city} {it.location_name} {it.filename}").replace("_", " ").replace("-", " ")
            loc_compact = loc_hay.replace(" ", "")
            city_ok = False
            for target_city in cities:
                if it.city and it.city.lower() == target_city.lower():
                    city_ok = True
                    break
                aliases = _CITY_TO_ALIASES.get(target_city, [_strip_vn(target_city)])
                if any(
                    len(a) >= 4 and (a in loc_hay or a.replace(" ", "") in loc_compact)
                    for a in aliases
                ):
                    city_ok = True
                    break
            if not city_ok:
                continue

        if countries:
            c_l = {x.lower() for x in countries}
            if (it.country or "").lower() not in c_l:
                continue

        if gps_mode == "has_gps" and not (it.city or it.gps_lat is not None):
            continue
        if gps_mode == "no_gps" and (it.city or it.gps_lat is not None):
            continue

        taken_str = str(it.taken_at or "")
        date_part = taken_str[:10]
        md_part = taken_str[5:10]
        if exact_date and date_part != exact_date:
            continue
        if day_month and md_part != day_month:
            continue
        if date_from and date_part < date_from:
            continue
        if date_to and date_part > date_to:
            continue
        if md_from and md_to and not (md_from <= md_part <= md_to):
            continue
        if year is not None and date_part[:4] != f"{int(year):04d}":
            continue
        if month is not None and date_part[5:7] != f"{int(month):02d}":
            continue
        if no_exif and it.date_source != "file_mtime":
            continue
        if weekend_only or rel_days is not None:
            try:
                dt = datetime.fromisoformat(taken_str.replace("Z", "+00:00")).replace(tzinfo=None)
                if weekend_only and dt.weekday() < 5:
                    continue
                if rel_days is not None and (now - dt).total_seconds() > rel_days * 86400:
                    continue
            except Exception:
                continue

        if dev_brands and it.device_brand not in dev_brands:
            continue
        if dev_kws:
            d_hay = _strip_vn(f"{it.device_display} {it.camera_make} {it.camera_model} {it.filename}").replace(" ", "")
            if not any(dk in d_hay for dk in dev_kws):
                continue
        if lens_kws:
            l_hay = _strip_vn(f"{it.lens_model} {it.filename}").lower()
            if not any(lk in l_hay for lk in lens_kws):
                continue
        if formats and it.format_label.upper() not in formats:
            continue
        if pair_kinds and it.pair_kind not in pair_kinds:
            continue
        if has_sidecar and not it.sidecar_path:
            continue

        # Quality / dup / review (OR between blurry/dup if both asked together!)
        if q_flags or dup_only or review_only:
            hit_qr = False
            if q_flags and any(f in (it.quality_flags or []) for f in q_flags):
                hit_qr = True
            if dup_only and bool(it.dup_group_id and not it.dup_keep_best):
                hit_qr = True
            if review_only and bool(it.review_needed):
                hit_qr = True
            if not hit_qr:
                continue

        if exclude_blurry and ("blurry" in (it.quality_flags or [])):
            continue

        if size_min_mb is not None and it.size_bytes < size_min_mb * MB:
            continue
        if size_max_mb is not None and it.size_bytes > size_max_mb * MB:
            continue

        if orientation:
            w, h = it.width or 0, it.height or 0
            if orientation == "landscape" and not (w > h > 0):
                continue
            if orientation == "portrait" and not (h > w > 0):
                continue
            if orientation == "square" and not (w > 0 and h > 0 and abs(w - h) / max(w, h) <= 0.1):
                continue
            if orientation == "4k" and max(w, h) < 3840:
                continue

        if keywords:
            hay = _strip_vn(
                f"{it.filename} {it.city} {it.location_name} {it.content_category} "
                f"{it.format_label} {it.device_display} {it.lens_model} "
                f"{' '.join(it.ai_tags or [])} {it.vision_caption or ''} "
                f"{' '.join(it.vision_tags or [])} {it.vision_ocr or ''}"
            )
            if not all(kw in hay for kw in keywords):
                continue

        matched.append(it)

    # Atomic pair protection: include companion RAW+JPG / Live Photo unless user asked for a single specific format
    narrow_format_only = bool(formats) and len(set(formats)) == 1 and formats[0] not in {"RAW"}
    if not narrow_format_only and matched:
        matched_ids = {it.id for it in matched}
        pair_groups = {it.pair_group_id for it in matched if it.pair_group_id}
        if pair_groups:
            for it in items:
                if it.pair_group_id in pair_groups and it.id not in matched_ids:
                    matched.append(it)
                    matched_ids.add(it.id)

    return matched


def build_criteria_chips(criteria: dict) -> list[NLCriteriaChip]:
    """Build removable human-readable Vietnamese criteria chips."""
    chips: list[NLCriteriaChip] = []
    short_cat = {canon: short for canon, short, _, _ in _CATEGORY_DEFS}

    for cat in criteria.get("categories") or []:
        chips.append(NLCriteriaChip(id=f"cat:{cat}", key="categories", value=cat, label=f"Chủ đề: {short_cat.get(cat, cat)}"))
    for sp in criteria.get("sub_keywords") or []:
        chips.append(NLCriteriaChip(id=f"sub:{sp}", key="sub_keywords", value=sp, label=f"Món/từ: {sp}"))
    for city in criteria.get("cities") or []:
        chips.append(NLCriteriaChip(id=f"city:{city}", key="cities", value=city, label=f"Địa điểm: {city}"))
    for country in criteria.get("countries") or []:
        chips.append(NLCriteriaChip(id=f"country:{country}", key="countries", value=country, label=f"Quốc gia: {country}"))
    if criteria.get("gps_mode") == "has_gps":
        chips.append(NLCriteriaChip(id="gps:has", key="gps_mode", value="has_gps", label="Có GPS"))
    elif criteria.get("gps_mode") == "no_gps":
        chips.append(NLCriteriaChip(id="gps:no", key="gps_mode", value="no_gps", label="Thiếu GPS"))
    if criteria.get("media_type") == "video":
        chips.append(NLCriteriaChip(id="mt:video", key="media_type", value="video", label="Loại: Video"))
    elif criteria.get("media_type") == "image":
        chips.append(NLCriteriaChip(id="mt:image", key="media_type", value="image", label="Loại: Ảnh"))

    if criteria.get("exact_date"):
        p = criteria["exact_date"].split("-")
        chips.append(NLCriteriaChip(id="date:exact", key="exact_date", value=criteria["exact_date"], label=f"Ngày: {p[2]}/{p[1]}/{p[0]}"))
    if criteria.get("day_month"):
        p = criteria["day_month"].split("-")
        chips.append(NLCriteriaChip(id="date:dm", key="day_month", value=criteria["day_month"], label=f"Ngày: {p[1]}/{p[0]}"))
    if criteria.get("date_from") and criteria.get("date_to"):
        chips.append(NLCriteriaChip(id="date:range", key="date_range", value="range", label=f"{criteria['date_from']} → {criteria['date_to']}"))
    if criteria.get("month_day_from") and criteria.get("month_day_to"):
        f_p = criteria["month_day_from"].split("-")
        t_p = criteria["month_day_to"].split("-")
        chips.append(NLCriteriaChip(id="date:mdrange", key="md_range", value="mdrange", label=f"{f_p[1]}/{f_p[0]} → {t_p[1]}/{t_p[0]}"))
    if criteria.get("month") is not None:
        chips.append(NLCriteriaChip(id="date:month", key="month", value=str(criteria["month"]), label=f"Tháng {int(criteria['month'])}"))
    if criteria.get("year") is not None:
        chips.append(NLCriteriaChip(id="date:year", key="year", value=str(criteria["year"]), label=f"Năm {int(criteria['year'])}"))
    if criteria.get("weekend_only"):
        chips.append(NLCriteriaChip(id="date:weekend", key="weekend_only", value="1", label="Cuối tuần"))
    if criteria.get("no_exif"):
        chips.append(NLCriteriaChip(id="date:noexif", key="no_exif", value="1", label="Thiếu EXIF"))
    if criteria.get("relative_days"):
        chips.append(NLCriteriaChip(id="date:rel", key="relative_days", value=str(criteria["relative_days"]), label=f"{criteria['relative_days']} ngày qua"))

    brand_lbl = {"sony": "Sony", "iphone": "iPhone"}
    for b in criteria.get("device_brands") or []:
        chips.append(NLCriteriaChip(id=f"brand:{b}", key="device_brands", value=b, label=f"Máy: {brand_lbl.get(b, b)}"))
    for dk in criteria.get("device_keywords") or []:
        chips.append(NLCriteriaChip(id=f"dk:{dk}", key="device_keywords", value=dk, label=f"Thiết bị: {dk}"))
    for lk in criteria.get("lens_keywords") or []:
        chips.append(NLCriteriaChip(id=f"lk:{lk}", key="lens_keywords", value=lk, label=f"Lens: {lk}"))

    fmts = criteria.get("formats") or []
    if fmts:
        lbl = "RAW" if set(fmts) == {"ARW", "DNG", "CR2", "NEF", "RAW"} else "/".join(fmts[:3])
        chips.append(NLCriteriaChip(id="fmts:all", key="formats", value=",".join(fmts), label=f"Định dạng: {lbl}"))

    for pk in criteria.get("pair_kinds") or []:
        chips.append(NLCriteriaChip(id=f"pk:{pk}", key="pair_kinds", value=pk, label="Live Photo" if pk == "live_photo" else "RAW+JPG"))
    if criteria.get("has_sidecar"):
        chips.append(NLCriteriaChip(id="sc:1", key="has_sidecar", value="1", label="Sidecar XML"))
    for qf in criteria.get("quality_flags") or []:
        chips.append(NLCriteriaChip(id=f"qf:{qf}", key="quality_flags", value=qf, label="Ảnh mờ" if qf == "blurry" else "Thiếu sáng"))
    if criteria.get("exclude_blurry"):
        chips.append(NLCriteriaChip(id="exb:1", key="exclude_blurry", value="1", label="Rõ nét"))
    if criteria.get("dup_only"):
        chips.append(NLCriteriaChip(id="dup:1", key="dup_only", value="1", label="Ảnh trùng/burst"))
    if criteria.get("review_only"):
        chips.append(NLCriteriaChip(id="rev:1", key="review_only", value="1", label="Cần duyệt"))
    if criteria.get("size_min_mb") is not None:
        chips.append(NLCriteriaChip(id="sz:min", key="size_min_mb", value=str(criteria["size_min_mb"]), label=f"≥ {criteria['size_min_mb']:g} MB"))
    if criteria.get("size_max_mb") is not None:
        chips.append(NLCriteriaChip(id="sz:max", key="size_max_mb", value=str(criteria["size_max_mb"]), label=f"≤ {criteria['size_max_mb']:g} MB"))
    if criteria.get("orientation"):
        o_lbl = {"landscape": "Ảnh ngang", "portrait": "Ảnh dọc", "square": "Ảnh vuông", "4k": "≥4K"}
        chips.append(NLCriteriaChip(id="ori:1", key="orientation", value=criteria["orientation"], label=o_lbl.get(criteria["orientation"], criteria["orientation"])))
    for kw in criteria.get("keywords") or []:
        chips.append(NLCriteriaChip(id=f"kw:{kw}", key="keywords", value=kw, label=f"Từ khóa: {kw}"))

    return chips


def _drop_chip_from_criteria(criteria: dict, chip: NLCriteriaChip) -> dict:
    updated = copy.deepcopy(criteria)
    key = chip.key
    if key == "date_range":
        updated["date_from"] = None
        updated["date_to"] = None
    elif key == "md_range":
        updated["month_day_from"] = None
        updated["month_day_to"] = None
    elif key == "formats":
        updated["formats"] = []
    elif isinstance(updated.get(key), list):
        updated[key] = [v for v in updated[key] if str(v) != str(chip.value)]
    elif isinstance(updated.get(key), bool):
        updated[key] = False
    else:
        updated[key] = None
    return updated


def build_nl_folder_name(criteria: dict) -> str:
    """Create a clean, readable Vietnamese destination folder name from parsed criteria."""
    if criteria.get("custom_folder_name"):
        return sanitize_folder_name(criteria["custom_folder_name"])

    date_prefix = ""
    if criteria.get("exact_date"):
        date_prefix = criteria["exact_date"]
    elif criteria.get("day_month"):
        m, d = criteria["day_month"].split("-")
        date_prefix = f"{d}-{m}"
    elif criteria.get("year") and criteria.get("month"):
        date_prefix = f"{int(criteria['year']):04d}-{int(criteria['month']):02d}"
    elif criteria.get("month"):
        date_prefix = f"T{int(criteria['month']):02d}"
    elif criteria.get("year"):
        date_prefix = f"{int(criteria['year']):04d}"

    short_cat = {canon: short for canon, short, _, _ in _CATEGORY_DEFS}
    parts: list[str] = []

    if criteria.get("quality_flags") and criteria.get("dup_only"):
        parts.append("Ảnh mờ & Trùng")
    elif criteria.get("dup_only"):
        parts.append("Ảnh trùng & Burst")
    elif "blurry" in (criteria.get("quality_flags") or []):
        parts.append("Ảnh mờ")
    elif criteria.get("categories"):
        parts.append(short_cat.get(criteria["categories"][0], criteria["categories"][0]))
    elif criteria.get("media_type") == "video":
        parts.append("Video")
    elif criteria.get("device_brands"):
        parts.append("Ảnh " + ("Sony" if "sony" in criteria["device_brands"] else "iPhone"))
    elif criteria.get("formats"):
        parts.append("RAW" if "ARW" in criteria["formats"] and len(criteria["formats"]) >= 4 else criteria["formats"][0])
    elif criteria.get("keywords"):
        parts.append(" ".join(criteria["keywords"][:2]).title())
    else:
        parts.append("Ảnh lọc AI")

    if criteria.get("device_brands") and criteria.get("categories"):
        parts.append("Sony" if "sony" in criteria["device_brands"] else "iPhone")
    if criteria.get("cities"):
        parts.append(criteria["cities"][0])
    elif criteria.get("countries"):
        parts.append(criteria["countries"][0])

    body = " ".join(parts).strip()
    raw_name = f"{date_prefix}_{body}" if date_prefix else body
    return sanitize_folder_name(raw_name)


def run_nl_filter(
    scan_result: ScanResult,
    query: str,
    criteria_override: Optional[dict] = None,
    folder_name_override: Optional[str] = None,
) -> NLFilterResponse:
    """Parse or apply overridden criteria on scan_result and return a proposed destination folder."""
    t0 = time.perf_counter()
    criteria = _empty_criteria()
    if criteria_override is not None:
        criteria.update(criteria_override)
    else:
        criteria = parse_vietnamese_query(query)

    chips = build_criteria_chips(criteria)
    understood = bool(chips)
    matched = match_items_by_criteria(scan_result.items, criteria) if understood else []
    relaxed_hint = ""

    if understood and not matched and len(chips) >= 2:
        best_chip = None
        best_count = 0
        for ch in chips:
            if ch.key == "media_type":
                continue
            alt = _drop_chip_from_criteria(criteria, ch)
            if not build_criteria_chips(alt):
                continue
            alt_cnt = len(match_items_by_criteria(scan_result.items, alt))
            if alt_cnt > best_count:
                best_count = alt_cnt
                best_chip = ch
        if best_chip and best_count > 0:
            relaxed_hint = f"Không có tệp khớp hết mọi điều kiện — bỏ chip '{best_chip.label}' sẽ khớp {best_count} tệp!"

    folder_name = sanitize_folder_name(folder_name_override) if folder_name_override else build_nl_folder_name(criteria)
    proposed_folder: Optional[ProposedFolder] = None
    file_ids = [it.id for it in matched]

    if matched:
        has_raw = any(it.ext.lower() in RAW_EXTS for it in matched)
        has_jpg = any(it.media_type == "image" and it.ext.lower() not in RAW_EXTS for it in matched)
        proposed_folder = ProposedFolder(
            id=f"ai_chat_{uuid.uuid4().hex[:8]}",
            name=folder_name,
            original_name=folder_name,
            reason=f'Theo lệnh AI: "{(query or "").strip()[:60]}" ({len(matched)} tệp)',
            accent_color="#D94E28",
            icon_key="sparkles",
            category_type="ai_chat",
            file_ids=file_ids,
            item_count=len(matched),
            total_size_bytes=sum(it.size_bytes for it in matched),
            preview_thumbs=[it.thumbnail_url for it in matched[:4]],
            enabled=True,
            has_raw_and_jpg=has_raw and has_jpg,
            is_ai_chat=True,
        )
        reply = f"Khớp {len(matched)}/{len(scan_result.items)} tệp → tạo thư mục '{folder_name}'."
    elif understood:
        reply = relaxed_hint or "Không tìm thấy ảnh/video khớp tiêu chí này."
    else:
        reply = "Chưa hiểu tiêu chí lọc — thử: 'đồ ăn ở Sài Gòn tháng 11' hoặc 'ảnh Sony Đà Lạt'."

    elapsed_ms = int(round((time.perf_counter() - t0) * 1000))
    return NLFilterResponse(
        scan_id=scan_result.scan_id,
        query=query,
        understood=understood,
        assistant_reply=reply,
        criteria=criteria,
        criteria_chips=chips,
        matched_count=len(matched),
        file_ids=file_ids,
        proposed_folder=proposed_folder,
        relaxed_hint=relaxed_hint,
        elapsed_ms=elapsed_ms,
    )


_META_STRIP_TOKENS = {
    "sony", "iphone", "apple", "canon", "nikon", "fuji", "fujifilm", "raw", "arw",
    "dng", "cr2", "nef", "jpg", "jpeg", "png", "webp", "gif", "heic", "heif", "mp4",
    "mov", "mkv", "avi", "webm", "live", "photo", "xml", "sidecar", "gps", "exif",
    "thang", "nam", "ngay", "tuan", "cuoi", "qua", "gan", "day", "hom", "nay", "truoc",
    "mo", "toi", "thieu", "sang", "net", "ro", "trung", "burst", "duyet", "can",
    "kiem", "tra", "mb", "kb", "gb", "ngang", "doc", "vuong", "4k", "video", "clip",
    "phim", "chi", "lay", "khong", "bo", "tru", "co", "chup", "quay", "duoc", "o",
    "tai", "tu", "den", "len", "may", "bang", "loai", "va", "voi", "cua", "cac", "nhung",
    "mot", "trong", "file", "tep", "hinh", "anh", "loc", "tim", "gom", "xep", "phan",
    "vao", "thu", "muc", "tao", "dat", "ten", "thanh", "nang", "nhe", "lon", "nho",
    "tren", "duoi", "sau", "hon", "nhat", "bi", "rat", "kha", "hoac", "nhu", "the",
    "n", "t", "sg", "hn", "hcm", "tphcm",
}


def extract_visual_query_parts(query: str, criteria: dict) -> tuple[dict, str, bool]:
    """Split a Vietnamese query into Layer 1 metadata criteria and Layer 2 visual intent."""
    meta_criteria = copy.deepcopy(criteria)
    meta_criteria["categories"] = []
    meta_criteria["sub_keywords"] = []
    meta_criteria["keywords"] = []

    raw = (query or "").strip()
    clean_query = re.sub(
        r'(?:vào|tao|tạo|đặt\s+tên|dat\s+ten|thành|thanh)\s+(?:thư\s+mục|thu\s+muc)\s+["“]?[^"”\n,;.]+["”]?',
        " ",
        raw,
        flags=re.IGNORECASE,
    )
    clean_query = re.sub(
        r'(?:đặt\s+tên|dat\s+ten)\s+["“][^"”]+["”]',
        " ",
        clean_query,
        flags=re.IGNORECASE,
    )
    clean_query = re.sub(r"\s+", " ", clean_query).strip(" ,.;:")

    # Explicit semantic signals always count as visual intent
    has_visual = bool(
        (criteria.get("categories") or [])
        or (criteria.get("sub_keywords") or [])
        or (criteria.get("keywords") or [])
    )

    # Also detect free-form visual phrases like "mặc áo trắng", "con mèo", "ly cà phê trên bàn gỗ"
    if not has_visual and clean_query:
        norm = _strip_vn(clean_query)
        # Remove dates & numbers
        norm = re.sub(r"\b\d{1,4}[/-]\d{1,2}(?:[/-]\d{1,4})?\b", " ", norm)
        norm = re.sub(r"\b\d+(?:\.\d+)?\s*(?:mb|gb|kb)?\b", " ", norm)
        # Remove matched city aliases & country names
        for alias, _city in _SORTED_CITY_ALIASES:
            if len(alias) >= 3:
                norm = re.sub(
                    r"(?:^|[\s,.;:!?()\"'/_-])" + re.escape(alias) + r"(?:$|[\s,.;:!?()\"'/_-])",
                    " ",
                    norm,
                )
        for c_norm, _c_name in _COUNTRIES:
            if len(c_norm) >= 4:
                norm = re.sub(
                    r"(?:^|[\s,.;:!?()\"'/_-])" + re.escape(c_norm) + r"(?:$|[\s,.;:!?()\"'/_-])",
                    " ",
                    norm,
                )
        # Remove matched lens / device keywords
        for lk in (criteria.get("lens_keywords") or []) + (criteria.get("device_keywords") or []):
            if lk:
                norm = norm.replace(_strip_vn(str(lk)), " ")
        leftover = [
            tok
            for tok in re.split(r"[\s,.;:!?()\"'/_-]+", norm)
            if tok and len(tok) >= 2 and tok not in _STOP_WORDS and tok not in _META_STRIP_TOKENS
        ]
        # Exclude trivial prepositions left behind
        if leftover:
            has_visual = True

    visual_prompt = clean_query or raw
    if not visual_prompt and criteria.get("categories"):
        visual_prompt = ", ".join(criteria["categories"])
    return meta_criteria, visual_prompt, has_visual


def build_visual_folder_name(criteria: dict, visual_prompt: str, suggested_name: str = "") -> str:
    """Build a crisp Vietnamese destination folder name for Layer 2 visual results."""
    if criteria.get("custom_folder_name"):
        return sanitize_folder_name(criteria["custom_folder_name"])

    clean_suggested = sanitize_folder_name(suggested_name) if (suggested_name or "").strip() else ""
    if clean_suggested:
        date_prefix = ""
        if criteria.get("exact_date"):
            date_prefix = criteria["exact_date"]
        elif criteria.get("day_month"):
            m, d = criteria["day_month"].split("-")
            date_prefix = f"{d}-{m}"
        elif criteria.get("year") and criteria.get("month"):
            date_prefix = f"{int(criteria['year']):04d}-{int(criteria['month']):02d}"
        elif criteria.get("month"):
            date_prefix = f"T{int(criteria['month']):02d}"
        elif criteria.get("year"):
            date_prefix = f"{int(criteria['year']):04d}"
        city_suffix = ""
        if criteria.get("cities"):
            city_suffix = f" {criteria['cities'][0]}"
        elif criteria.get("countries"):
            city_suffix = f" {criteria['countries'][0]}"
        body = clean_suggested if (city_suffix and _strip_vn(city_suffix.strip()) in _strip_vn(clean_suggested)) else f"{clean_suggested}{city_suffix}"
        raw_name = f"{date_prefix}_{body}" if date_prefix else body
        return sanitize_folder_name(raw_name)

    return build_nl_folder_name(criteria)
