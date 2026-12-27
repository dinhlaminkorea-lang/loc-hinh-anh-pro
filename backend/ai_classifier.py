"""Offline visual + metadata AI classifier, atomic pair locking, and pre-flight anti-mistake audit engine."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Optional

from PIL import Image, ImageFilter, ImageStat

from .camera_formats import RAW_EXTS
from .models import (
    AuditCollisionItem,
    AuditPairCheck,
    AuditReport,
    AuditReviewItem,
    DateGranularity,
    MediaItem,
    OrganizeFolderSpec,
    ProposedFolder,
    ScanResult,
    SuggestionMode,
    SuggestionPlan,
)
from .rules_store import load_rules, match_item_rule

# Studio daylight harmonious palette (no purple clichés)
PALETTE = [
    "#2A6F4E",  # Sage Pine
    "#235789",  # Cobalt Ink
    "#D94E28",  # Shutter Vermilion
    "#B45309",  # Amber Bronze
    "#3D5A80",  # Slate Blue
    "#6B705C",  # Olive Stone
    "#9A3412",  # Burnt Terracotta
    "#0F766E",  # Deep Teal
    "#475569",  # Cool Graphite
    "#7C4D2B",  # Warm Umber
]

INVALID_FOLDER_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

SCREENSHOT_RE = re.compile(
    r"(screenshot|screen[\s_-]?shot|chup[\s_-]?man[\s_-]?hinh|(?:^|[\s_\-.])capture(?:$|[\s_\-.])|(?:^|[\s_\-.])snip(?:$|[\s_\-.])|(?:^|[\s_\-.])scr[\s_-]?\d|zalo[\s_-]?screen)",
    re.IGNORECASE,
)
DOCUMENT_RE = re.compile(
    r"(hoa[\s_-]?don|hoadon|bien[\s_-]?lai|bienlai|phieu[\s_-]?luong|phieuluong|bang[\s_-]?luong|bangluong|bang[\s_-]?ke|bangke|sao[\s_-]?ke|saoke|chung[\s_-]?tu|chungtu|to[\s_-]?khai|tokhai|chuyen[\s_-]?khoan|chuyenkhoan|ho[\s_-]?chieu|hochieu|ho[\s_-]?so|hoso|(?:^|[\s_\-.])payslip(?:$|[\s_\-.])|pay[\s_-]?slip|(?:^|[\s_\-.])salary(?:$|[\s_\-.])|(?:^|[\s_\-.])payroll(?:$|[\s_\-.])|(?:^|[\s_\-.])statement(?:$|[\s_\-.])|(?:^|[\s_\-.])bill(?:$|[\s_\-.])|(?:^|[\s_\-.])invoice(?:$|[\s_\-.])|(?:^|[\s_\-.])receipt(?:$|[\s_\-.])|(?:^|[\s_\-.])scan(?:$|[\s_\-.])|tai[\s_-]?lieu|hop[\s_-]?dong|(?:^|[\s_\-.])cccd(?:$|[\s_\-.])|(?:^|[\s_\-.])cmnd(?:$|[\s_\-.])|(?:^|[\s_\-.])gplx(?:$|[\s_\-.])|(?:^|[\s_\-.])bhxh(?:$|[\s_\-.])|(?:^|[\s_\-.])passport(?:$|[\s_\-.])|giay[\s_-]?to|bao[\s_-]?cao|baocao)",
    re.IGNORECASE,
)
FOOD_RE = re.compile(
    r"((?:^|[\s_\-.])pho(?:bo|ga|[\s_\-.]|$)|phobo|(?:^|[\s_\-.])food(?:$|[\s_\-.])|(?:^|[\s_\-.])coffee(?:$|[\s_\-.])|(?:^|[\s_\-.])cafe(?:sang|sua|den|da|[\s_\-.]|$)|cafesang|caphe|ca[\s_-]?phe|bua[\s_-]?an|mon[\s_-]?an|am[\s_-]?thuc|(?:^|[\s_\-.])latte(?:$|[\s_\-.])|(?:^|[\s_\-.])brunch(?:$|[\s_\-.])|(?:^|[\s_\-.])banh(?:$|[\s_\-.])|tra[\s_-]?sua|com[\s_-]?tam|(?:^|[\s_\-.])lunch(?:$|[\s_\-.])|(?:^|[\s_\-.])dinner(?:$|[\s_\-.]))",
    re.IGNORECASE,
)
PORTRAIT_RE = re.compile(
    r"(portrait|chan[\s_-]?dung|selfie|gia[\s_-]?dinh|ban[\s_-]?be|em[\s_-]?be|anh[\s_-]?cuoi|ky[\s_-]?yeu|autumn[\s_-]?street)",
    re.IGNORECASE,
)
LANDSCAPE_RE = re.compile(
    r"(dalat|da[\s_-]?lat|phuquoc|phu[\s_-]?quoc|danang|da[\s_-]?nang|(?:^|[\s_\-.])beach(?:$|[\s_\-.])|(?:^|[\s_\-.])bien(?:$|[\s_\-.])|mountain|(?:^|[\s_\-.])nui(?:$|[\s_\-.])|sunset|hoang[\s_-]?hon|sunrise|binh[\s_-]?minh|landscape|phong[\s_-]?canh|sapa|halong|doi[\s_-]?thong|cau[\s_-]?rong)",
    re.IGNORECASE,
)
GRAPHIC_RE = re.compile(
    r"((?:^|[\s_\-.])banner(?:$|[\s_\-.])|(?:^|[\s_\-.])poster(?:$|[\s_\-.])|(?:^|[\s_\-.])logo(?:$|[\s_\-.])|(?:^|[\s_\-.])icon(?:$|[\s_\-.])|sticker|animation|(?:^|[\s_\-.])meme(?:$|[\s_\-.])|(?:^|[\s_\-.])design(?:$|[\s_\-.])|(?:^|[\s_\-.])vector(?:$|[\s_\-.])|(?:^|[\s_\-.])graphic(?:$|[\s_\-.]))",
    re.IGNORECASE,
)


def _clean_name_for_check(raw: str) -> str:
    name = INVALID_FOLDER_CHARS.sub(" ", raw or "")
    name = name.replace("..", "").strip(" .")
    name = re.sub(r"\s+", " ", name)
    return name[:120] or "Thư mục mới"


def extract_visual_features(img: Image.Image) -> dict[str, float]:
    """Extract fast pure-Pillow visual statistics on a 96x96 thumbnail."""
    rgb = img.convert("RGB").resize((96, 96), Image.Resampling.BILINEAR)
    hsv = rgb.convert("HSV")
    gray = rgb.convert("L")

    rgb_bytes = rgb.tobytes()
    hsv_bytes = hsv.tobytes()
    gray_bytes = gray.tobytes()
    total = 96 * 96

    white_pixels = 0
    low_sat_pixels = 0
    paper_like_pixels = 0
    center_paper_pixels = 0
    center_paper_total = 0
    lower_paper_pixels = 0
    lower_total = 96 * (96 - 42)
    warm_food_pixels = 0
    skin_pixels = 0
    sky_blue_pixels = 0
    green_pixels = 0
    sunset_pixels = 0
    dark_pixels = 0

    upper_sky = 0
    upper_total = 96 * 42
    upper_center_skin = 0
    upper_center_total = 0

    sat_sum = 0.0
    val_sum = 0.0

    quant_buckets: set[tuple[int, int, int]] = set()
    edge_img = gray.filter(ImageFilter.FIND_EDGES)
    edge_stat = ImageStat.Stat(edge_img)
    edge_mean = float(edge_stat.mean[0])

    flat_h_pairs = 0
    h_pairs_total = 96 * 95
    row_transitions = [0] * 96

    for idx in range(total):
        o = idx * 3
        r, g, b = rgb_bytes[o], rgb_bytes[o + 1], rgb_bytes[o + 2]
        h, s, v = hsv_bytes[o], hsv_bytes[o + 1], hsv_bytes[o + 2]
        y = idx // 96
        x = idx % 96

        sat_sum += s
        val_sum += v

        if v > 208 and s < 38:
            white_pixels += 1
        if s < 42:
            low_sat_pixels += 1
        is_paper_like = v >= 165 and s <= 58
        if is_paper_like:
            paper_like_pixels += 1
            if y >= 42:
                lower_paper_pixels += 1
        if 14 <= x <= 82 and 10 <= y <= 86:
            center_paper_total += 1
            if is_paper_like:
                center_paper_pixels += 1
        if v < 52:
            dark_pixels += 1

        if (h < 36 or h > 235) and s > 65 and 55 < v < 245:
            warm_food_pixels += 1
        if 132 <= h <= 178 and s > 35 and v > 85:
            sky_blue_pixels += 1
            if y < 42:
                upper_sky += 1
        if 6 <= h <= 34 and s > 60 and v > 135 and y < 56:
            sunset_pixels += 1
        if 52 <= h <= 118 and s > 40 and 35 < v < 215:
            green_pixels += 1
        if r > 125 and g > 85 and b > 60 and r > g > b and (r - g) > 12 and (r - b) > 26:
            skin_pixels += 1
            if 22 <= x <= 74 and 14 <= y <= 76:
                upper_center_skin += 1

        if 22 <= x <= 74 and 14 <= y <= 76:
            upper_center_total += 1

        if idx % 4 == 0:
            quant_buckets.add((r >> 4, g >> 4, b >> 4))

        if x < 95:
            if (
                abs(r - rgb_bytes[o + 3])
                + abs(g - rgb_bytes[o + 4])
                + abs(b - rgb_bytes[o + 5])
                <= 6
            ):
                flat_h_pairs += 1
            if abs(gray_bytes[idx] - gray_bytes[idx + 1]) >= 28:
                row_transitions[y] += 1

    gray_std = float(ImageStat.Stat(gray).stddev[0])
    text_rows = sum(1 for cnt in row_transitions if cnt >= 6)

    return {
        "white_ratio": white_pixels / total,
        "low_sat_ratio": low_sat_pixels / total,
        "paper_like_ratio": paper_like_pixels / total,
        "center_paper_ratio": center_paper_pixels / max(1, center_paper_total),
        "lower_paper_ratio": lower_paper_pixels / max(1, lower_total),
        "text_row_ratio": text_rows / 96.0,
        "warm_food_ratio": warm_food_pixels / total,
        "sky_blue_ratio": sky_blue_pixels / total,
        "upper_sky_ratio": upper_sky / max(1, upper_total),
        "green_ratio": green_pixels / total,
        "sunset_ratio": sunset_pixels / max(1, upper_total),
        "dark_ratio": dark_pixels / total,
        "skin_ratio": skin_pixels / total,
        "center_skin_ratio": upper_center_skin / max(1, upper_center_total),
        "mean_sat": sat_sum / total,
        "mean_val": val_sum / total,
        "edge_mean": edge_mean,
        "gray_std": gray_std,
        "flat_h_ratio": flat_h_pairs / h_pairs_total,
        "palette_diversity": len(quant_buckets) / max(1, total / 4),
    }


def _is_screen_aspect(width: int, height: int) -> bool:
    if width <= 0 or height <= 0:
        return False
    ratio = max(width, height) / min(width, height)
    common_ratios = (16 / 9, 16 / 10, 19.5 / 9, 20 / 9, 21 / 9, 3 / 2)
    return any(abs(ratio - r) <= 0.08 for r in common_ratios)


def classify_media_item(
    filename: str,
    ext: str,
    media_type: str,
    width: int,
    height: int,
    has_camera_exif: bool,
    location_name: str,
    city: str,
    features: Optional[dict[str, float]] = None,
) -> tuple[str, float, list[str], str]:
    """Classify a single media item into Vietnamese AI category + tags + explanation."""
    f = features or {}
    ext_l = ext.lower()
    is_portrait = height > width > 0
    is_landscape = width >= height > 0

    if media_type == "video":
        tags = ["Video", ext_l.lstrip(".").upper()]
        if city:
            tags.append(city)
        if f.get("sunset_ratio", 0) > 0.14:
            tags.append("Hoàng hôn")
            reason = f"Video cảnh hoàng hôn sắc ấm{f' tại {city}' if city else ''}"
        elif f.get("green_ratio", 0) > 0.18:
            tags.append("Thiên nhiên")
            reason = f"Video cảnh thiên nhiên xanh mát{f' tại {city}' if city else ''}"
        elif f.get("upper_sky_ratio", 0) > 0.22:
            tags.append("Cảnh đêm / Đô thị" if f.get("dark_ratio", 0) > 0.35 else "Phong cảnh")
            reason = f"Video quay ngoài trời{f' tại {city}' if city else ''}"
        else:
            tags.append("Kỷ niệm")
            reason = f"Đoạn video định dạng {ext_l.lstrip('.').upper()}{f' tại {city}' if city else ''}"
        return ("Video", 0.96, tags[:4], reason)

    # 1. Screenshot detection
    if SCREENSHOT_RE.search(filename):
        tags = ["Chụp màn hình", "Giao diện"]
        if ext_l == ".png":
            tags.append("PNG")
        return (
            "Ảnh chụp màn hình",
            0.96,
            tags,
            "Nhận diện từ tên tệp & cấu trúc ảnh chụp giao diện màn hình",
        )

    if (
        not has_camera_exif
        and ext_l == ".png"
        and _is_screen_aspect(width, height)
        and (f.get("flat_h_ratio", 0) > 0.42 or f.get("palette_diversity", 1) < 0.25)
    ):
        return (
            "Ảnh chụp màn hình",
            0.90,
            ["Chụp màn hình", "UI", "Không EXIF"],
            "Ảnh PNG tỉ lệ màn hình, nhiều mảng màu phẳng và không có EXIF máy ảnh",
        )

    # 2. Animated GIF / Graphic detection (runs before white-paper document heuristic)
    if ext_l == ".gif" or GRAPHIC_RE.search(filename):
        tags = ["Đồ họa", ext_l.lstrip(".").upper()]
        if ext_l == ".gif":
            tags.append("Ảnh động")
        return (
            "Đồ họa & Khác",
            0.91,
            tags,
            f"Tệp đồ họa/ảnh động định dạng {ext_l.lstrip('.').upper()} không có metadata máy ảnh",
        )

    # 3. Document / receipt detection
    if DOCUMENT_RE.search(filename):
        return (
            "Tài liệu & Hóa đơn",
            0.95,
            ["Hóa đơn", "Tài liệu", "Cần lưu trữ"],
            "Nhận diện hóa đơn/chứng từ qua tên tệp và nền giấy độ tương phản cao",
        )

    if (
        f.get("white_ratio", 0) > 0.48
        and f.get("mean_sat", 100) < 38
        and f.get("edge_mean", 0) > 10
    ):
        return (
            "Tài liệu & Hóa đơn",
            0.88,
            ["Tài liệu", "Scan giấy", "Độ tương phản cao"],
            "Phát hiện nền trắng sáng chiếm đa số với mật độ nét chữ sắc nét",
        )

    # Relaxed heuristic for photographed payslips / receipts under indoor lighting
    # or digital tables with colored (e.g. blue) header banners above light rows.
    if (
        f.get("center_paper_ratio", 0) > 0.44
        and f.get("low_sat_ratio", 0) > 0.45
        and f.get("text_row_ratio", 0) > 0.16
        and f.get("edge_mean", 0) > 9
    ):
        return (
            "Tài liệu & Hóa đơn",
            0.84,
            ["Tài liệu", "Giấy tờ", "Văn bản"],
            "Phát hiện vùng giấy sáng/độ bão hòa thấp kèm nhiều dòng chữ ngang (giống phiếu lương, hóa đơn, tài liệu)",
        )

    if (
        f.get("lower_paper_ratio", 0) > 0.50
        and f.get("text_row_ratio", 0) > 0.14
        and f.get("mean_sat", 100) < 62
    ):
        return (
            "Tài liệu & Hóa đơn",
            0.82,
            ["Tài liệu", "Bảng biểu", "Văn bản"],
            "Phát hiện nền sáng dạng bảng biểu/văn bản nhiều dòng chữ ngang (tránh nhầm tiêu đề xanh thành bầu trời)",
        )

    # 4. Food & Drink detection (filename cues)
    if FOOD_RE.search(filename):
        tags = ["Ẩm thực", "Quán xá"]
        if city:
            tags.append(city)
        return (
            "Đồ ăn & Ẩm thực",
            0.93,
            tags[:4],
            f"Nhận diện chủ đề món ăn/đồ uống với sắc ấm tự nhiên{f' tại {city}' if city else ''}",
        )

    # 5. Portrait & People detection
    if PORTRAIT_RE.search(filename):
        tags = ["Chân dung", "Con người"]
        if city:
            tags.append(city)
        return (
            "Chân dung & Con người",
            0.93,
            tags[:4],
            f"Nhận diện ảnh chân dung con người khung dọc{f' tại {city}' if city else ''}",
        )

    if is_portrait and has_camera_exif and f.get("center_skin_ratio", 0) > 0.085:
        tags = ["Chân dung", "Ánh sáng tự nhiên"]
        if city:
            tags.append(city)
        return (
            "Chân dung & Con người",
            0.86,
            tags[:4],
            "Khung hình dọc từ máy ảnh với tông da ấm tập trung vùng trung tâm",
        )

    # 6. Landscape & Travel detection (filename cues before pure warm-color food heuristic)
    if LANDSCAPE_RE.search(filename):
        tags = ["Phong cảnh", "Du lịch"]
        if city:
            tags.append(city)
        if f.get("sunset_ratio", 0) > 0.14:
            tags.append("Hoàng hôn")
        elif f.get("green_ratio", 0) > 0.20:
            tags.append("Thiên nhiên")
        return (
            "Phong cảnh & Du lịch",
            0.94,
            tags[:4],
            f"Nhận diện ảnh phong cảnh du lịch{f' có GPS {city}' if city else ''}",
        )

    # 7. Visual food heuristic (exclude sunsets/sky and neutral paper)
    if (
        f.get("warm_food_ratio", 0) > 0.24
        and f.get("upper_sky_ratio", 0) < 0.08
        and f.get("sunset_ratio", 0) < 0.12
        and f.get("mean_sat", 0) > 62
        and is_landscape
    ):
        tags = ["Ẩm thực", "Tông màu ấm"]
        if city:
            tags.append(city)
        return (
            "Đồ ăn & Ẩm thực",
            0.78,
            tags[:4],
            "Phân tích sắc ấm bão hòa cao ở trung tâm khung hình (đặc trưng món ăn/cà phê) — nên xem nhanh",
        )

    # Guard color-only sky/landscape heuristic against paper/table documents with blue headers
    is_likely_doc_or_table = (
        (f.get("lower_paper_ratio", 0) > 0.42 and f.get("text_row_ratio", 0) > 0.12)
        or (f.get("low_sat_ratio", 0) > 0.55 and f.get("text_row_ratio", 0) > 0.14)
    )
    if not is_likely_doc_or_table and (
        f.get("upper_sky_ratio", 0) > 0.16
        or f.get("green_ratio", 0) > 0.26
        or f.get("sunset_ratio", 0) > 0.20
    ):
        tags = ["Phong cảnh"]
        if f.get("sunset_ratio", 0) > 0.18:
            tags.append("Hoàng hôn")
            reason = f"Đoán theo màu hoàng hôn rực ấm{f' tại {city}' if city else ''} — nên kiểm tra lại (hoặc bật AI Nhìn ảnh)"
        elif f.get("green_ratio", 0) > 0.24:
            tags.append("Thiên nhiên")
            reason = f"Đoán theo mảng xanh thiên nhiên{f' tại {city}' if city else ''} — nên kiểm tra lại (hoặc bật AI Nhìn ảnh)"
        else:
            tags.append("Ngoài trời")
            reason = f"Đoán theo tông xanh vùng trên khung hình{f' tại {city}' if city else ''} — nên kiểm tra lại (hoặc bật AI Nhìn ảnh)"
        if city:
            tags.append(city)
        # Keep confidence < 0.80 so color-only guesses automatically trigger Cần duyệt warning!
        return ("Phong cảnh & Du lịch", 0.76, tags[:4], reason)

    # Low-confidence ambiguous fallback (do NOT blindly force GPS landscape photos into Travel!)
    fallback_tags = ["Cần duyệt", ext_l.lstrip(".").upper()]
    if city:
        fallback_tags.append(city)
        fallback_reason = (
            f"Ảnh {ext_l.lstrip('.').upper()} có GPS {city} nhưng chưa rõ chủ thể — không tự ép vào Phong cảnh để tránh nhầm giấy tờ/phiếu lương"
        )
    else:
        fallback_reason = f"Ảnh {ext_l.lstrip('.').upper()} không rõ chủ thể & thiếu tín hiệu EXIF/GPS — nên kiểm tra lại"
    return (
        "Đồ họa & Khác",
        0.64,
        fallback_tags[:4],
        fallback_reason,
    )


def evaluate_review_flag(
    content_category: str,
    confidence: float,
    date_source: str,
    media_type: str,
    city: str,
) -> tuple[bool, str]:
    """Flag items that deserve human verification before moving files."""
    if confidence < 0.80:
        return (True, "Độ tin cậy AI thấp & thiếu GPS/dấu hiệu rõ ràng — nên kiểm tra lại chủ đề")
    if (
        media_type == "image"
        and date_source == "file_mtime"
        and content_category not in {"Ảnh chụp màn hình", "Tài liệu & Hóa đơn", "Đồ họa & Khác"}
    ):
        return (True, "Thiếu ngày chụp EXIF (đang tạm dùng ngày sửa đổi tệp)")
    if confidence < 0.85 and not city:
        return (True, "Độ tin cậy AI ở mức trung bình — nên xem nhanh trước khi xếp")
    return (False, "")


def _parse_iso(ts: str) -> datetime:
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).replace(tzinfo=None)
    except Exception:
        return datetime(1970, 1, 1)


def _folder_icon_for_key(label: str, cat_type: str) -> str:
    low = label.lower()
    if "ảnh trùng" in low or "burst" in low:
        return "copy"
    if "cần kiểm tra" in low:
        return "alert-triangle"
    if cat_type == "rule":
        return "bookmark"
    if cat_type == "location" or any(k in low for k in ("chuyến đi", "đà lạt", "phú quốc", "đà nẵng", "hà nội")):
        return "map-pin"
    if "màn hình" in low or "screenshot" in low:
        return "monitor"
    if "hóa đơn" in low or "tài liệu" in low:
        return "file-text"
    if "ẩm thực" in low or "đồ ăn" in low or "cafe" in low:
        return "utensils"
    if "chân dung" in low or "người" in low:
        return "user"
    if "video" in low or "mp4" in low or "mov" in low or "webm" in low:
        return "film"
    if "raw" in low or "sony" in low or "heic" in low or "iphone" in low:
        return "camera"
    if "đồ họa" in low or "gif" in low or "webp" in low:
        return "sparkles"
    if "phong cảnh" in low or "thiên nhiên" in low:
        return "mountain"
    if cat_type == "date":
        return "calendar"
    if cat_type == "format":
        return "layers"
    return "folder"


def _build_folder(
    idx: int,
    name: str,
    reason: str,
    cat_type: str,
    items: list[MediaItem],
    accent_override: Optional[str] = None,
) -> ProposedFolder:
    accent = accent_override or PALETTE[idx % len(PALETTE)]
    thumbs = [it.thumbnail_url for it in items[:4]]
    has_raw = any(it.ext.lower() in RAW_EXTS for it in items)
    has_jpg = any(it.media_type == "image" and it.ext.lower() not in RAW_EXTS for it in items)
    return ProposedFolder(
        id=f"fld_{idx + 1}_{abs(hash(name)) % 100000:05d}",
        name=name,
        original_name=name,
        reason=reason,
        accent_color=accent,
        icon_key=_folder_icon_for_key(name, cat_type),
        category_type=cat_type,
        file_ids=[it.id for it in items],
        item_count=len(items),
        total_size_bytes=sum(it.size_bytes for it in items),
        preview_thumbs=thumbs,
        enabled=True,
        has_raw_and_jpg=(has_raw and has_jpg),
    )


def _make_atomic_units(items: list[MediaItem]) -> list[tuple[MediaItem, list[MediaItem]]]:
    """Group paired RAW+JPG and Live Photo items into indivisible (representative, members) units."""
    by_pair: dict[str, list[MediaItem]] = defaultdict(list)
    singles: list[MediaItem] = []

    for it in items:
        if it.pair_group_id:
            by_pair[it.pair_group_id].append(it)
        else:
            singles.append(it)

    units: list[tuple[MediaItem, list[MediaItem]]] = []
    for _, members in by_pair.items():
        # Prefer non-RAW still image as representative, then still image, then first
        rep = (
            next((m for m in members if m.media_type == "image" and m.ext.lower() not in RAW_EXTS), None)
            or next((m for m in members if m.media_type == "image"), None)
            or members[0]
        )
        units.append((rep, members))

    for it in singles:
        units.append((it, [it]))

    # Keep chronological descending order
    units.sort(key=lambda pair: _parse_iso(pair[0].taken_at), reverse=True)
    return units


def _flatten_units(units: list[tuple[MediaItem, list[MediaItem]]]) -> list[MediaItem]:
    out: list[MediaItem] = []
    for _, members in units:
        out.extend(members)
    return out


def _cluster_units_by_date_gap(
    units: list[tuple[MediaItem, list[MediaItem]]], max_gap_days: int = 4
) -> list[list[tuple[MediaItem, list[MediaItem]]]]:
    if not units:
        return []
    ordered = sorted(units, key=lambda u: _parse_iso(u[0].taken_at))
    clusters: list[list[tuple[MediaItem, list[MediaItem]]]] = [[ordered[0]]]
    for unit in ordered[1:]:
        prev_dt = _parse_iso(clusters[-1][-1][0].taken_at)
        curr_dt = _parse_iso(unit[0].taken_at)
        if abs((curr_dt - prev_dt).days) <= max_gap_days:
            clusters[-1].append(unit)
        else:
            clusters.append([unit])
    return clusters


def build_suggestion_plan(
    scan_result: ScanResult,
    mode: SuggestionMode = "smart",
    date_granularity: DateGranularity = "month",
    isolate_duplicates: bool = True,
) -> SuggestionPlan:
    """Build a complete folder suggestion plan with atomic pair locking, user rules, and optional duplicate isolation."""
    items = scan_result.items
    if not items:
        return SuggestionPlan(
            scan_id=scan_result.scan_id,
            mode=mode,
            date_granularity=date_granularity,
            ai_summary="Chưa tìm thấy ảnh hoặc video nào trong thư mục đã chọn.",
            folders=[],
            total_assigned=0,
            unassigned_count=0,
        )

    # Apply persistent user rules ('Nhớ gu sắp xếp') before auto-grouping
    active_rules = [r for r in load_rules() if r.enabled]
    for it in items:
        it.matched_rule_label = ""
    rule_buckets: dict[str, list[MediaItem]] = defaultdict(list)
    remaining_items: list[MediaItem] = []
    applied_rules_count = 0

    if active_rules:
        raw_units = _make_atomic_units(items)
        for rep, members in raw_units:
            matched = match_item_rule(rep, active_rules)
            if not matched:
                for m in members:
                    matched = match_item_rule(m, active_rules)
                    if matched:
                        break
            if matched:
                folder_target = _clean_name_for_check(matched.target_folder)
                rule_buckets[folder_target].extend(members)
                for m in members:
                    m.matched_rule_label = matched.label
                applied_rules_count += len(members)
            else:
                remaining_items.extend(members)
    else:
        remaining_items = list(items)

    units = _make_atomic_units(remaining_items)
    raw_groups: list[tuple[str, str, str, list[MediaItem], Optional[str]]] = []

    for r_folder, r_items in sorted(rule_buckets.items(), key=lambda kv: -len(kv[1])):
        raw_groups.append((
            r_folder,
            f"Theo quy tắc đã nhớ của bạn · {len(r_items)} tệp",
            "rule",
            r_items,
            "#0F766E",
        ))

    # Apply self-learned AI preferences ('AI tự học từ chỉnh sửa trước') after explicit rules
    learned_buckets: dict[str, list[MediaItem]] = defaultdict(list)
    if mode in ("smart", "content"):
        rem_after_learn: list[MediaItem] = []
        for rep, members in units:
            target = (rep.learned_target_folder or "").strip()
            if not target:
                for m in members:
                    if (m.learned_target_folder or "").strip():
                        target = m.learned_target_folder.strip()
                        break
            if target:
                clean_target = _clean_name_for_check(target)
                learned_buckets[clean_target].extend(members)
            else:
                rem_after_learn.extend(members)
        if learned_buckets:
            for l_folder, l_items in sorted(learned_buckets.items(), key=lambda kv: -len(kv[1])):
                raw_groups.append((
                    l_folder,
                    f"AI tự học theo thói quen sắp xếp của bạn ({len(l_items)} tệp)",
                    "learned",
                    l_items,
                    "#2A6F4E",
                ))
            units = _make_atomic_units(rem_after_learn)

    if mode == "smart":
        assigned_units: set[int] = set()

        # 0. Optional Duplicate / Burst quarantine (keep sharpest/best shot in its main album!)
        dup_units = []
        if isolate_duplicates:
            dup_units = [
                (i, u)
                for i, u in enumerate(units)
                if u[0].dup_group_id and not u[0].dup_keep_best
            ]
            if dup_units:
                grp = _flatten_units([u for _, u in dup_units])
                raw_groups.append((
                    "Ảnh trùng & Burst",
                    f"Tách {len(grp)} ảnh trùng/chụp liên thanh kém nét hơn (giữ tấm đẹp nhất ở album chính)",
                    "duplicate",
                    grp,
                    "#6B705C",
                ))
                assigned_units.update(i for i, _ in dup_units)

        # 1. Utility: screenshots
        scr_units = [
            (i, u)
            for i, u in enumerate(units)
            if i not in assigned_units and u[0].content_category == "Ảnh chụp màn hình"
        ]
        if scr_units:
            grp = _flatten_units([u for _, u in scr_units])
            raw_groups.append((
                "Ảnh chụp màn hình",
                f"Tách riêng {len(grp)} ảnh chụp giao diện/màn hình",
                "content",
                grp,
                "#475569",
            ))
            assigned_units.update(i for i, _ in scr_units)

        # 2. Utility: documents & receipts
        doc_units = [
            (i, u)
            for i, u in enumerate(units)
            if i not in assigned_units and u[0].content_category == "Tài liệu & Hóa đơn"
        ]
        if doc_units:
            grp = _flatten_units([u for _, u in doc_units])
            raw_groups.append((
                "Tài liệu & Hóa đơn",
                f"Gom gọn {len(grp)} hóa đơn/chứng từ cần lưu trữ an toàn",
                "content",
                grp,
                "#B45309",
            ))
            assigned_units.update(i for i, _ in doc_units)

        # 3. Safety Quarantine: ambiguous low-confidence items without GPS
        review_units = [
            (i, u)
            for i, u in enumerate(units)
            if i not in assigned_units
            and u[0].content_confidence < 0.80
            and not u[0].city
            and u[0].media_type == "image"
            and u[0].ext.lower() != ".gif"
        ]
        if review_units:
            grp = _flatten_units([u for _, u in review_units])
            raw_groups.append((
                "Cần kiểm tra lại",
                f"{len(grp)} tệp độ tin cậy AI thấp & không có GPS — gom riêng tránh xếp nhầm",
                "review",
                grp,
                "#B45309",
            ))
            assigned_units.update(i for i, _ in review_units)

        # 4. Location + time event clusters (with atomic pairs kept together!)
        by_city: dict[str, list[tuple[int, tuple[MediaItem, list[MediaItem]]]]] = defaultdict(list)
        for i, u in enumerate(units):
            if i not in assigned_units and u[0].city:
                by_city[u[0].city].append((i, u))

        trip_count = 0
        for city, city_entries in sorted(
            by_city.items(),
            key=lambda kv: _parse_iso(kv[1][0][1][0].taken_at),
            reverse=True,
        ):
            idx_lookup = {id(u): i for i, u in city_entries}
            clusters = _cluster_units_by_date_gap([u for _, u in city_entries], max_gap_days=7)
            for cluster in clusters:
                if len(cluster) >= 2:
                    grp = _flatten_units(cluster)
                    dt = _parse_iso(cluster[0][0].taken_at)
                    ym = dt.strftime("%Y-%m")
                    cats = Counter(u[0].content_category for u in cluster)
                    vid_n = sum(1 for m in grp if m.media_type == "video")
                    raw_n = sum(1 for m in grp if m.ext.lower() in RAW_EXTS)
                    live_n = sum(1 for u in cluster if u[0].pair_kind == "live_photo")
                    extras = []
                    if vid_n:
                        extras.append(f"{vid_n} video")
                    if raw_n:
                        extras.append(f"{raw_n} RAW")
                    if live_n:
                        extras.append(f"{live_n} Live")
                    extra_txt = f" ({', '.join(extras)})" if extras else ""

                    if cats.get("Đồ ăn & Ẩm thực", 0) >= max(2, int(len(cluster) * 0.6)):
                        fname = f"{ym}_Ẩm thực & Cafe {city}"
                        reason = f"Cụm {len(grp)} tệp ẩm thực/cà phê tại {city}{extra_txt}"
                        accent = "#9A3412"
                    elif cats.get("Chân dung & Con người", 0) >= max(2, int(len(cluster) * 0.6)):
                        fname = f"{ym}_Kỷ niệm {city}"
                        reason = f"Bộ {len(grp)} tệp chân dung/kỷ niệm tại {city}{extra_txt}"
                        accent = "#7C4D2B"
                    else:
                        fname = f"{ym}_Chuyến đi {city}"
                        reason = f"Cụm GPS tại {city} · {len(grp)} tệp{extra_txt}"
                        accent = None
                    raw_groups.append((fname, reason, "location", grp, accent))
                    assigned_units.update(idx_lookup[id(u)] for u in cluster)
                    trip_count += 1

        # 5. Leftover atomic units grouped by AI content theme
        by_cat: dict[str, list[MediaItem]] = defaultdict(list)
        for i, u in enumerate(units):
            if i in assigned_units:
                continue
            key = "Video Kỷ Niệm" if u[0].media_type == "video" else u[0].content_category
            by_cat[key].extend(u[1])

        cat_accent = {
            "Đồ ăn & Ẩm thực": "#9A3412",
            "Chân dung & Con người": "#7C4D2B",
            "Phong cảnh & Du lịch": "#2A6F4E",
            "Video Kỷ Niệm": "#D94E28",
            "Đồ họa & Khác": "#0F766E",
        }
        for cat_name, cat_items in sorted(by_cat.items(), key=lambda kv: -len(kv[1])):
            raw_groups.append((
                cat_name,
                f"AI gom {len(cat_items)} tệp cùng chủ đề {cat_name.lower()}",
                "content",
                cat_items,
                cat_accent.get(cat_name),
            ))

        parts = []
        if applied_rules_count:
            parts.append(f"{applied_rules_count} tệp theo quy tắc đã nhớ")
        if trip_count:
            parts.append(f"{trip_count} cụm chuyến đi")
        if scr_units:
            parts.append(f"{sum(len(u[1]) for _, u in scr_units)} ảnh màn hình")
        if doc_units:
            parts.append(f"{sum(len(u[1]) for _, u in doc_units)} hóa đơn")
        if dup_units:
            parts.append(f"{sum(len(u[1]) for _, u in dup_units)} ảnh trùng/burst")
        total_review_n = sum(1 for it in items if it.review_needed)
        if total_review_n:
            parts.append(f"{total_review_n} tệp cần duyệt")
        pairs_n = sum(1 for u in _make_atomic_units(items) if u[0].pair_group_id)
        if pairs_n:
            parts.append(f"{pairs_n} cặp RAW/Live đã khóa chung")
        detail = ", ".join(parts) if parts else "nhiều chủ đề ảnh"
        ai_summary = f"AI phát hiện {detail} trong {len(items)} tệp → đề xuất {len(raw_groups)} thư mục an toàn."

    elif mode == "date":
        if date_granularity == "year":
            groups: dict[str, list[MediaItem]] = defaultdict(list)
            for rep, members in units:
                yr = _parse_iso(rep.taken_at).strftime("%Y")
                groups[yr].extend(members)
            for yr in sorted(groups.keys(), reverse=True):
                grp = groups[yr]
                raw_groups.append((f"Năm {yr}", f"{len(grp)} ảnh & video ghi nhận năm {yr}", "date", grp, None))
            ai_summary = f"Phân loại {len(items)} tệp theo năm (giữ nguyên cặp RAW+JPG / Live Photo) thành {len(raw_groups)} thư mục."

        elif date_granularity == "event":
            clusters = _cluster_units_by_date_gap(units, max_gap_days=4)
            for cluster in sorted(clusters, key=lambda c: _parse_iso(c[0][0].taken_at), reverse=True):
                grp = _flatten_units(cluster)
                d1 = _parse_iso(cluster[0][0].taken_at).strftime("%Y-%m-%d")
                d2 = _parse_iso(cluster[-1][0].taken_at).strftime("%Y-%m-%d")
                cities = Counter(u[0].city for u in cluster if u[0].city)
                suffix = f" ({cities.most_common(1)[0][0]})" if cities and cities.most_common(1)[0][1] >= 2 else ""
                fname = f"{d1}{suffix}" if d1 == d2 else f"{d1} đến {d2}{suffix}"
                raw_groups.append((fname, f"Chuỗi sự kiện liên tiếp gồm {len(grp)} tệp", "date", grp, None))
            ai_summary = f"Tự động gom chuỗi ngày liên tiếp (≤ 4 ngày) thành {len(raw_groups)} sự kiện."

        else:
            groups = defaultdict(list)
            for rep, members in units:
                ym = _parse_iso(rep.taken_at).strftime("%Y-%m")
                groups[ym].extend(members)
            for ym in sorted(groups.keys(), reverse=True):
                y, m = ym.split("-")
                grp = groups[ym]
                raw_groups.append((f"{ym} (Tháng {m}-{y})", f"{len(grp)} tệp trong tháng {m}/{y}", "date", grp, None))
            ai_summary = f"Phân loại {len(items)} tệp theo tháng (khóa cặp RAW+JPG / Live Photo) thành {len(raw_groups)} thư mục."

    elif mode == "location":
        groups = defaultdict(list)
        for rep, members in units:
            loc = rep.city if rep.city else "Chưa có GPS"
            groups[loc].extend(members)
        for loc, grp in sorted(groups.items(), key=lambda kv: (kv[0] == "Chưa có GPS", -len(kv[1]))):
            reason = (
                f"{len(grp)} tệp không có GPS (ảnh màn hình, tài liệu hoặc ảnh tải về)"
                if loc == "Chưa có GPS"
                else f"Giải mã GPS tại {grp[0].location_name or loc} · {len(grp)} tệp"
            )
            accent = "#475569" if loc == "Chưa có GPS" else None
            raw_groups.append((loc, reason, "location", grp, accent))
        geo_n = sum(1 for it in items if it.city)
        ai_summary = f"Có {geo_n}/{len(items)} tệp mang GPS, nhóm theo {len([k for k in groups if k != 'Chưa có GPS'])} địa điểm thực tế."

    elif mode == "content":
        groups = defaultdict(list)
        for rep, members in units:
            groups[rep.content_category].extend(members)
        cat_accent = {
            "Phong cảnh & Du lịch": "#2A6F4E",
            "Đồ ăn & Ẩm thực": "#9A3412",
            "Chân dung & Con người": "#7C4D2B",
            "Tài liệu & Hóa đơn": "#B45309",
            "Ảnh chụp màn hình": "#475569",
            "Video": "#D94E28",
            "Đồ họa & Khác": "#0F766E",
        }
        for cat, grp in sorted(groups.items(), key=lambda kv: -len(kv[1])):
            raw_groups.append((cat, f"AI nhận diện {len(grp)} tệp nhóm {cat.lower()}", "content", grp, cat_accent.get(cat)))
        ai_summary = f"Phân tích thị giác AI (khóa cặp RAW+JPG / Live Photo) chia thành {len(raw_groups)} chủ đề."

    else:  # format
        groups = defaultdict(list)
        for it in items:
            ext = it.ext.lower()
            if it.media_type == "video":
                if ext in {".mp4", ".mov", ".m4v"}:
                    key = "Video MP4 & MOV"
                else:
                    key = "Video WebM & Khác"
            elif ext in RAW_EXTS:
                key = "Ảnh RAW (ARW & DNG)"
            elif ext in {".heic", ".heif"}:
                key = "Ảnh iPhone HEIC"
            elif ext in {".jpg", ".jpeg"}:
                key = "Ảnh JPEG"
            elif ext == ".png":
                key = "Ảnh PNG"
            elif ext in {".webp", ".gif"}:
                key = "Ảnh WebP & GIF"
            else:
                key = "Ảnh Khác"
            groups[key].append(it)
        for fmt_name, grp in sorted(groups.items(), key=lambda kv: -len(kv[1])):
            exts = sorted({it.format_label for it in grp})
            raw_groups.append((fmt_name, f"Gồm định dạng: {', '.join(exts)} ({len(grp)} tệp)", "format", grp, None))
        ai_summary = f"Nhóm {len(items)} tệp theo định dạng kỹ thuật (tách riêng RAW & HEIC) thành {len(raw_groups)} thư mục."

    folders = [
        _build_folder(i, name, reason, cat_type, grp, accent)
        for i, (name, reason, cat_type, grp, accent) in enumerate(raw_groups)
    ]
    total_assigned = sum(f.item_count for f in folders)
    return SuggestionPlan(
        scan_id=scan_result.scan_id,
        mode=mode,
        date_granularity=date_granularity,
        ai_summary=ai_summary,
        folders=folders,
        total_assigned=total_assigned,
        unassigned_count=max(0, len(items) - total_assigned),
        applied_rules_count=applied_rules_count,
    )


def build_audit_report(
    scan_result: ScanResult,
    folders: list[OrganizeFolderSpec],
    mode: SuggestionMode = "smart",
) -> AuditReport:
    """Pre-flight anti-mistake audit checking low-confidence items, RAW/Live pairs, collisions, duplicates, blur, and sidecars."""
    item_map = {it.id: it for it in scan_result.items}
    root = Path(scan_result.root_path).resolve()

    file_to_folder: dict[str, tuple[str, str]] = {}
    folder_names = []
    for f in folders:
        clean = _clean_name_for_check(f.name)
        folder_names.append(clean)
        for fid in f.file_ids:
            if fid in item_map:
                file_to_folder[fid] = (f.id, clean)

    review_items: list[AuditReviewItem] = []
    collisions: list[AuditCollisionItem] = []
    sidecar_count = 0
    dup_extra_count = 0
    blurry_count = 0

    for fid, (folder_id, clean_name) in file_to_folder.items():
        it = item_map[fid]
        if it.sidecar_path and Path(it.sidecar_path).exists():
            sidecar_count += 1
        if it.dup_group_id and not it.dup_keep_best:
            dup_extra_count += 1
        if "blurry" in it.quality_flags:
            blurry_count += 1

        # Collision pre-check on disk
        dst_candidate = root / clean_name / it.filename
        if dst_candidate.exists():
            stem = Path(it.filename).stem
            suffix = Path(it.filename).suffix
            n = 1
            while (root / clean_name / f"{stem} ({n}){suffix}").exists():
                n += 1
            collisions.append(
                AuditCollisionItem(
                    file_id=fid,
                    filename=it.filename,
                    folder_name=clean_name,
                    will_rename_to=f"{stem} ({n}){suffix}",
                )
            )

        # Anti-mistake review triggers
        needs_review = False
        reason = ""
        if it.review_needed:
            needs_review = True
            reason = it.review_reason or "AI đánh dấu nên kiểm tra lại"
        elif mode == "date" and it.date_source == "file_mtime" and it.media_type == "image":
            needs_review = True
            reason = "Không có EXIF ngày chụp — đang dùng ngày sửa tệp"
        elif mode == "location" and not it.city and it.content_category not in {"Ảnh chụp màn hình", "Tài liệu & Hóa đơn", "Đồ họa & Khác"}:
            needs_review = True
            reason = "Ảnh thiếu tọa độ GPS nên đang xếp vào Chưa có GPS"
        elif clean_name.lower() == "cần kiểm tra lại":
            needs_review = True
            reason = "Đang tạm cách ly ở thư mục Cần kiểm tra lại — bạn hãy chọn nhóm đích chính xác"

        if needs_review:
            alts = [fn for fn in folder_names if fn != clean_name][:4]
            review_items.append(
                AuditReviewItem(
                    file_id=fid,
                    filename=it.filename,
                    thumbnail_url=it.thumbnail_url,
                    current_folder_id=folder_id,
                    current_folder_name=clean_name,
                    reason=reason,
                    confidence=it.content_confidence,
                    date_source=it.date_source,
                    city=it.city,
                    pair_kind=it.pair_kind,
                    suggested_alternatives=alts,
                )
            )

    pair_members: dict[str, list[MediaItem]] = defaultdict(list)
    for fid in file_to_folder:
        it = item_map[fid]
        if it.pair_group_id:
            pair_members[it.pair_group_id].append(it)

    pair_checks: list[AuditPairCheck] = []
    ok_pairs = 0
    split_pairs = 0
    for pid, members in pair_members.items():
        if len(members) < 2:
            continue
        assigned_fnames = sorted({file_to_folder[m.id][1] for m in members if m.id in file_to_folder})
        status = "ok" if len(assigned_fnames) <= 1 else "split_warning"
        if status == "ok":
            ok_pairs += 1
        else:
            split_pairs += 1
        pair_checks.append(
            AuditPairCheck(
                pair_group_id=pid,
                pair_kind=members[0].pair_kind or "raw_jpg",
                filenames=[m.filename for m in members],
                folder_names=assigned_fnames,
                status=status,
            )
        )

    total_planned = len(file_to_folder)
    return AuditReport(
        total_planned=total_planned,
        confident_count=max(0, total_planned - len(review_items)),
        review_count=len(review_items),
        paired_groups_total=len(pair_checks),
        paired_groups_ok=ok_pairs,
        paired_groups_split=split_pairs,
        collision_count=len(collisions),
        sidecar_count=sidecar_count,
        dup_extra_count=dup_extra_count,
        blurry_count=blurry_count,
        review_items=review_items,
        pair_checks=pair_checks,
        collisions=collisions,
        all_clear=(len(review_items) == 0 and split_pairs == 0 and len(collisions) == 0),
    )
