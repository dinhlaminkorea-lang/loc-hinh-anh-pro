"""Native Sony Alpha & Apple iPhone format support: HEIC opener, pure-Python TIFF/ARW/DNG parser, Sony XML sidecar reader, device normalization, and RAW+JPG / Live Photo pair locking."""

from __future__ import annotations

import io
import re
import struct
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Optional

from PIL import Image, ImageOps

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
    HEIF_AVAILABLE = True
except ImportError:
    HEIF_AVAILABLE = False

RAW_EXTS = {".arw", ".dng", ".cr2", ".nef", ".raw"}
STILL_PAIR_EXTS = {".jpg", ".jpeg", ".heic", ".heif"}

SONY_MODEL_MAP = {
    "ILCE-7M4": "Sony A7 IV",
    "ILCE-7M3": "Sony A7 III",
    "ILCE-7M2": "Sony A7 II",
    "ILCE-7M5": "Sony A7 V",
    "ILCE-7CM2": "Sony A7C II",
    "ILCE-7CR": "Sony A7CR",
    "ILCE-7C": "Sony A7C",
    "ILCE-7RM5": "Sony A7R V",
    "ILCE-7RM4": "Sony A7R IV",
    "ILCE-7RM3": "Sony A7R III",
    "ILCE-7SM3": "Sony A7S III",
    "ILCE-1": "Sony A1",
    "ILCE-9M3": "Sony A9 III",
    "ILCE-9M2": "Sony A9 II",
    "ILCE-6700": "Sony A6700",
    "ILCE-6600": "Sony A6600",
    "ILCE-6500": "Sony A6500",
    "ILCE-6400": "Sony A6400",
    "ILCE-6300": "Sony A6300",
    "ILCE-6100": "Sony A6100",
    "ILCE-6000": "Sony A6000",
    "ZV-E10": "Sony ZV-E10",
    "ZV-E10M2": "Sony ZV-E10 II",
    "ZV-E1": "Sony ZV-E1",
    "ZV-1": "Sony ZV-1",
    "ZV-1M2": "Sony ZV-1 II",
    "ILME-FX3": "Sony FX3",
    "ILME-FX30": "Sony FX30",
    "DSC-RX100M7": "Sony RX100 VII",
    "DSC-RX100M6": "Sony RX100 VI",
    "DSC-RX100M5A": "Sony RX100 VA",
}

ISO6709_RE = re.compile(r"([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)")

# TIFF type -> (byte_size, struct_code)
_TIFF_TYPES: dict[int, tuple[int, str]] = {
    1: (1, "B"),  # BYTE
    2: (1, "s"),  # ASCII
    3: (2, "H"),  # SHORT
    4: (4, "I"),  # LONG
    5: (8, "II"),  # RATIONAL
    7: (1, "B"),  # UNDEFINED
    9: (4, "i"),  # SLONG
    10: (8, "ii"),  # SRATIONAL
}


def _parse_exif_dt(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    s = str(text).strip("\x00 ").strip()
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y:%m:%d %H:%M"):
        try:
            return datetime.strptime(s[:19], fmt).isoformat()
        except ValueError:
            continue
    return None


def _parse_iso_dt(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    s = str(text).strip()
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt.replace(tzinfo=None).isoformat()
    except ValueError:
        return None


def _dms_to_decimal(dms: object, ref: object) -> Optional[float]:
    if not isinstance(dms, (list, tuple)) or len(dms) != 3:
        return None
    try:
        d, m, s = float(dms[0]), float(dms[1]), float(dms[2])
    except Exception:
        return None
    dec = d + m / 60.0 + s / 3600.0
    ref_s = str(ref or "").strip("\x00 ").upper()
    if ref_s in {"S", "W"}:
        dec = -abs(dec)
    return round(dec, 6)


def _read_tiff_value(buf: bytes, endian: str, typ: int, count: int, val_field: bytes) -> object:
    meta = _TIFF_TYPES.get(typ)
    if not meta or count <= 0:
        return None
    unit_size, code = meta
    total_size = unit_size * count

    if total_size <= 4:
        raw = val_field[:total_size]
    else:
        offset = struct.unpack(endian + "I", val_field)[0]
        if offset + total_size > len(buf):
            return None
        raw = buf[offset : offset + total_size]

    if typ == 2:  # ASCII
        return raw.decode("utf-8", "ignore").strip("\x00 ").strip()
    if typ in (5, 10):  # RATIONAL / SRATIONAL
        vals = []
        sub_fmt = endian + code
        for i in range(count):
            num, den = struct.unpack_from(sub_fmt, raw, i * 8)
            vals.append(num / den if den != 0 else 0.0)
        return vals[0] if count == 1 else tuple(vals)
    if typ in (3, 4, 9):
        fmt = f"{endian}{count}{code}"
        try:
            vals = struct.unpack(fmt, raw)
            return vals[0] if count == 1 else vals
        except struct.error:
            return None
    return raw


def _parse_ifd(buf: bytes, endian: str, offset: int) -> tuple[dict[int, object], int]:
    """Parse one TIFF IFD and return ({tag_id: value}, next_ifd_offset)."""
    tags: dict[int, object] = {}
    if offset <= 0 or offset + 2 > len(buf):
        return tags, 0
    num_entries = struct.unpack_from(endian + "H", buf, offset)[0]
    if num_entries > 400:
        return tags, 0
    pos = offset + 2
    for _ in range(num_entries):
        if pos + 12 > len(buf):
            break
        tag, typ, count = struct.unpack_from(endian + "HHI", buf, pos)
        val_field = buf[pos + 8 : pos + 12]
        val = _read_tiff_value(buf, endian, typ, count, val_field)
        if val is not None:
            tags[tag] = val
        pos += 12
    next_ifd = 0
    if pos + 4 <= len(buf):
        next_ifd = struct.unpack_from(endian + "I", buf, pos)[0]
    return tags, next_ifd


def _apply_orientation(img: Image.Image, orientation: int) -> Image.Image:
    if orientation == 2:
        return img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if orientation == 3:
        return img.transpose(Image.Transpose.ROTATE_180)
    if orientation == 4:
        return img.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    if orientation == 5:
        return img.transpose(Image.Transpose.TRANSPOSE)
    if orientation == 6:
        return img.transpose(Image.Transpose.ROTATE_270)
    if orientation == 7:
        return img.transpose(Image.Transpose.TRANSVERSE)
    if orientation == 8:
        return img.transpose(Image.Transpose.ROTATE_90)
    return img


def _extract_jpeg_from_bytes(file_path: Path, offset: int, length: int) -> Optional[Image.Image]:
    if offset <= 0 or length < 1024 or length > 25 * 1024 * 1024:
        return None
    try:
        with open(file_path, "rb") as fh:
            fh.seek(offset)
            data = fh.read(length)
        if data[:2] != b"\xff\xd8":
            return None
        img = Image.open(io.BytesIO(data))
        img.load()
        return img
    except Exception:
        return None


def _scan_largest_embedded_jpeg(data: bytes) -> Optional[Image.Image]:
    """Fallback scan inside first bytes of a RAW file for the largest embedded JPEG preview."""
    best_img: Optional[Image.Image] = None
    best_area = 0
    start = 0
    limit = len(data)
    while start < limit:
        soi = data.find(b"\xff\xd8\xff", start)
        if soi < 0:
            break
        eoi = data.find(b"\xff\xd9", soi + 2048)
        if eoi < 0:
            break
        chunk = data[soi : eoi + 2]
        if len(chunk) >= 8192:
            try:
                im = Image.open(io.BytesIO(chunk))
                im.load()
                area = im.width * im.height
                if area > best_area:
                    best_area = area
                    best_img = im
            except Exception:
                pass
        start = eoi + 2
    return best_img


def extract_raw_exif_and_preview(file_path: Path) -> tuple[dict, Optional[Image.Image]]:
    """Fast pure-Python TIFF/IFD parser for Sony .ARW, Apple ProRAW .DNG, .CR2, .NEF, .RAW."""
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
    preview: Optional[Image.Image] = None

    try:
        file_size = file_path.stat().st_size
        read_len = min(file_size, 6 * 1024 * 1024)
        with open(file_path, "rb") as fh:
            buf = fh.read(read_len)
    except OSError:
        return info, None

    if len(buf) < 8:
        return info, None

    order = buf[:2]
    if order == b"II":
        endian = "<"
    elif order == b"MM":
        endian = ">"
    else:
        return info, _scan_largest_embedded_jpeg(buf)

    magic, ifd0_offset = struct.unpack_from(endian + "HI", buf, 2)
    if magic not in (42, 43):  # standard TIFF (42) / minor variant
        return info, _scan_largest_embedded_jpeg(buf)

    ifd0, ifd1_offset = _parse_ifd(buf, endian, ifd0_offset)
    ifd_candidates: list[dict[int, object]] = [ifd0]

    # Collect IFD1 (thumbnail IFD) and SubIFDs
    if ifd1_offset > 0:
        ifd1, _ = _parse_ifd(buf, endian, ifd1_offset)
        if ifd1:
            ifd_candidates.append(ifd1)

    sub_ifds = ifd0.get(0x014A)
    if sub_ifds is not None:
        sub_list = sub_ifds if isinstance(sub_ifds, (tuple, list)) else (sub_ifds,)
        for sub_off in sub_list[:6]:
            if isinstance(sub_off, int) and sub_off > 0:
                sub_tags, _ = _parse_ifd(buf, endian, sub_off)
                if sub_tags:
                    ifd_candidates.append(sub_tags)

    make = str(ifd0.get(0x010F) or "").strip()
    model = str(ifd0.get(0x0110) or "").strip()
    orientation = int(ifd0.get(0x0112) or 1) if isinstance(ifd0.get(0x0112), int) else 1
    info["camera_make"] = make
    info["camera_model"] = model

    if isinstance(ifd0.get(0x0100), int) and isinstance(ifd0.get(0x0101), int):
        info["width"] = int(ifd0[0x0100])
        info["height"] = int(ifd0[0x0101])

    dt_str = _parse_exif_dt(str(ifd0.get(0x0132) or ""))

    exif_off = ifd0.get(0x8769)
    if isinstance(exif_off, int) and exif_off > 0:
        exif_tags, _ = _parse_ifd(buf, endian, exif_off)
        dt_exif = _parse_exif_dt(str(exif_tags.get(0x9003) or "")) or _parse_exif_dt(
            str(exif_tags.get(0x9004) or "")
        )
        if dt_exif:
            dt_str = dt_exif
        lens = str(exif_tags.get(0xA434) or "").strip()
        if lens:
            info["lens_model"] = lens
        if info["width"] == 0 and isinstance(exif_tags.get(0xA002), int):
            info["width"] = int(exif_tags[0xA002])
        if info["height"] == 0 and isinstance(exif_tags.get(0xA003), int):
            info["height"] = int(exif_tags[0xA003])

    if dt_str:
        info["taken_at"] = dt_str
        info["date_source"] = "exif"

    gps_off = ifd0.get(0x8825)
    if isinstance(gps_off, int) and gps_off > 0:
        gps_tags, _ = _parse_ifd(buf, endian, gps_off)
        lat = _dms_to_decimal(gps_tags.get(2), gps_tags.get(1))
        lon = _dms_to_decimal(gps_tags.get(4), gps_tags.get(3))
        if lat is not None and lon is not None:
            info["gps_lat"] = lat
            info["gps_lon"] = lon

    # Look for largest embedded JPEG preview referenced via 0x0201 / 0x0202
    best_jpeg_spec: tuple[int, int] = (0, 0)
    for d in ifd_candidates:
        joff = d.get(0x0201)
        jlen = d.get(0x0202)
        if isinstance(joff, int) and isinstance(jlen, int) and jlen > best_jpeg_spec[1]:
            best_jpeg_spec = (joff, jlen)

    if best_jpeg_spec[1] > 0:
        preview = _extract_jpeg_from_bytes(file_path, best_jpeg_spec[0], best_jpeg_spec[1])

    if preview is None:
        preview = _scan_largest_embedded_jpeg(buf)

    if preview is not None:
        if orientation in (2, 3, 4, 5, 6, 7, 8):
            preview = _apply_orientation(preview, orientation)
        if info["width"] == 0 or info["height"] == 0:
            info["width"], info["height"] = preview.size
    elif orientation in (5, 6, 7, 8) and info["width"] and info["height"]:
        info["width"], info["height"] = info["height"], info["width"]

    return info, preview


def read_sony_xml_sidecar(video_path: Path) -> tuple[dict, Optional[Path]]:
    """Find and parse Sony XAVC XML sidecar (<stem>M01.XML or <stem>.XML)."""
    parent = video_path.parent
    stem = video_path.stem
    candidates = [
        parent / f"{stem}M01.XML",
        parent / f"{stem}M01.xml",
        parent / f"{stem}.XML",
        parent / f"{stem}.xml",
    ]
    sidecar = next((c for c in candidates if c.exists() and c.is_file()), None)
    if sidecar is None:
        return {}, None

    parsed: dict = {}
    try:
        tree = ET.parse(sidecar)
        root = tree.getroot()
        for elem in root.iter():
            tag = elem.tag.split("}")[-1]
            if tag == "CreationDate":
                dt = _parse_iso_dt(elem.attrib.get("value"))
                if dt:
                    parsed["taken_at"] = dt
                    parsed["date_source"] = "video_meta"
            elif tag == "Device":
                manu = elem.attrib.get("manufacturer", "").strip()
                mname = elem.attrib.get("modelName", "").strip()
                if manu:
                    parsed["camera_make"] = manu
                if mname:
                    parsed["camera_model"] = mname
            elif tag == "Lens":
                lmodel = elem.attrib.get("modelName", "").strip()
                if lmodel:
                    parsed["lens_model"] = lmodel
            elif tag == "Item":
                name = elem.attrib.get("name", "").lower()
                val = elem.attrib.get("value", "").strip()
                if name in {"latitude", "gpslatitude"}:
                    try:
                        parsed["gps_lat"] = round(float(val), 6)
                    except ValueError:
                        pass
                elif name in {"longitude", "gpslongitude"}:
                    try:
                        parsed["gps_lon"] = round(float(val), 6)
                    except ValueError:
                        pass
                elif name in {"location", "gpslocation"}:
                    m = ISO6709_RE.search(val)
                    if m:
                        parsed["gps_lat"] = round(float(m.group(1)), 6)
                        parsed["gps_lon"] = round(float(m.group(2)), 6)
    except Exception:
        pass

    return parsed, sidecar


def normalize_device_info(make: str, model: str, ext: str = "") -> tuple[str, str]:
    """Normalize camera brand & friendly display name for Sony Alpha and Apple iPhone."""
    mk = (make or "").strip()
    md = (model or "").strip()
    ext_l = (ext or "").lower()
    mk_u = mk.upper()
    md_u = md.upper()

    if "SONY" in mk_u or md_u in SONY_MODEL_MAP or md_u.startswith(("ILCE-", "ILME-", "ZV-E", "DSC-")) or ext_l == ".arw":
        friendly = SONY_MODEL_MAP.get(md_u)
        if not friendly:
            if md:
                friendly = md if md_u.startswith("SONY") else f"Sony {md}"
            else:
                friendly = "Sony Alpha"
        return ("sony", friendly)

    if "APPLE" in mk_u or "IPHONE" in md_u or "IPAD" in md_u or ext_l in {".heic", ".heif"}:
        friendly = md if md else "Apple iPhone"
        return ("iphone", friendly)

    display = " ".join(part for part in (mk, md) if part).strip()
    return ("other", display)


def detect_shot_pairs(items: list) -> int:
    """Detect Sony RAW+JPG and iPhone Live Photo pairs and sync metadata so pairs never split."""
    groups: dict[tuple[str, str], list] = defaultdict(list)
    for it in items:
        parent = str(Path(it.path).parent)
        stem_l = Path(it.path).stem.lower()
        groups[(parent, stem_l)].append(it)

    pair_count = 0
    for (parent, stem_l), members in groups.items():
        if len(members) < 2:
            continue

        raw_members = [m for m in members if m.ext.lower() in RAW_EXTS]
        still_members = [m for m in members if m.ext.lower() in STILL_PAIR_EXTS]
        short_movs = [
            m
            for m in members
            if m.ext.lower() == ".mov"
            and m.duration_seconds is not None
            and m.duration_seconds <= 4.5
        ]

        pair_kind: Optional[str] = None
        paired: list = []
        primary = None

        if raw_members and still_members:
            pair_kind = "raw_jpg"
            paired = raw_members + still_members
            # Prefer JPEG/HEIC as visual primary if it has GPS/date; otherwise RAW
            primary = next((m for m in still_members if m.gps_lat is not None), None) or still_members[0]
        elif still_members and short_movs:
            pair_kind = "live_photo"
            paired = still_members + short_movs
            primary = still_members[0]

        if not pair_kind or len(paired) < 2 or primary is None:
            continue

        pair_count += 1
        pair_id = f"pair_{pair_count:04d}_{stem_l[:18]}"
        all_names = [m.filename for m in paired]

        # Best available GPS / camera / date / category across the pair
        donor_gps = next((m for m in paired if m.gps_lat is not None and m.gps_lon is not None), None)
        donor_exif_dt = next((m for m in paired if m.date_source == "exif"), None) or primary
        donor_cam = next((m for m in paired if m.device_brand in {"sony", "iphone"} and m.device_display), None)

        for m in paired:
            m.pair_group_id = pair_id
            m.pair_kind = pair_kind
            m.paired_filenames = [name for name in all_names if name != m.filename]

            if m.gps_lat is None and donor_gps is not None:
                m.gps_lat = donor_gps.gps_lat
                m.gps_lon = donor_gps.gps_lon
                m.location_name = donor_gps.location_name
                m.city = donor_gps.city
                m.country = donor_gps.country

            if m.date_source == "file_mtime" and donor_exif_dt is not None and donor_exif_dt.date_source != "file_mtime":
                m.taken_at = donor_exif_dt.taken_at
                m.date_source = donor_exif_dt.date_source

            if not m.device_display and donor_cam is not None:
                m.device_brand = donor_cam.device_brand
                m.device_display = donor_cam.device_display
                if not m.camera_make:
                    m.camera_make = donor_cam.camera_make
                if not m.camera_model:
                    m.camera_model = donor_cam.camera_model
                if not m.lens_model and donor_cam.lens_model:
                    m.lens_model = donor_cam.lens_model

            # Keep Live Photo companion video and RAW twin aligned to the primary photo's review/scene status
            if pair_kind == "live_photo" and m.ext.lower() == ".mov":
                m.content_category = primary.content_category
                m.content_confidence = primary.content_confidence
                m.review_needed = primary.review_needed
                m.review_reason = primary.review_reason
                if "Live Photo" not in m.ai_tags:
                    m.ai_tags = ["Live Photo", *m.ai_tags][:4]
            elif pair_kind == "raw_jpg" and m.ext.lower() in RAW_EXTS:
                m.content_category = primary.content_category
                m.content_confidence = max(m.content_confidence, primary.content_confidence)
                m.review_needed = primary.review_needed
                m.review_reason = primary.review_reason
                if "RAW+JPG" not in m.ai_tags:
                    m.ai_tags = ["RAW+JPG", *m.ai_tags][:4]
            elif pair_kind == "raw_jpg" and "RAW+JPG" not in m.ai_tags:
                m.ai_tags = ["RAW+JPG", *m.ai_tags][:4]
            elif pair_kind == "live_photo" and "Live Photo" not in m.ai_tags:
                m.ai_tags = ["Live Photo", *m.ai_tags][:4]

    return pair_count
