"""Generate a rich 30-file realistic Vietnamese demo_media library including Sony ARW+JPG, Sony XAVC MP4+XML sidecar, iPhone HEIC Live Photo pair, receipts, screenshots, animated GIF, and 1 ambiguous review photo."""

from __future__ import annotations

import io
import os
import shutil
import struct
from datetime import datetime
from pathlib import Path
from typing import Optional

import av
from PIL import ExifTags, Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont
from PIL.TiffImagePlugin import IFDRational

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
    HEIF_AVAILABLE = True
except ImportError:
    HEIF_AVAILABLE = False

from .app_paths import get_assets_dir, get_demo_media_dir

BASE_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = get_assets_dir()
DEMO_MEDIA_DIR = get_demo_media_dir()


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
        ]
        if bold
        else [
            "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
        ]
    )
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _deg_to_dms_rational(deg_float: float) -> tuple[IFDRational, IFDRational, IFDRational]:
    abs_val = abs(deg_float)
    d = int(abs_val)
    m_full = (abs_val - d) * 60.0
    m = int(m_full)
    s = (m_full - m) * 60.0
    return (IFDRational(d, 1), IFDRational(m, 1), IFDRational(int(round(s * 100)), 100))


def _deg_to_dms_int_pairs(deg_float: float) -> list[tuple[int, int]]:
    abs_val = abs(deg_float)
    d = int(abs_val)
    m_full = (abs_val - d) * 60.0
    m = int(m_full)
    s = (m_full - m) * 60.0
    return [(d, 1), (m, 1), (int(round(s * 100)), 100)]


def _build_exif(
    dt_str: str,
    make: str = "Apple",
    model: str = "iPhone 16 Pro",
    gps: Optional[tuple[float, float]] = None,
    lens_model: str = "",
) -> Image.Exif:
    exif = Image.Exif()
    if make:
        exif[0x010F] = make
    if model:
        exif[0x0110] = model
    exif[0x0132] = dt_str
    exif_ifd = exif.get_ifd(ExifTags.IFD.Exif)
    exif_ifd[0x9003] = dt_str
    exif_ifd[0x9004] = dt_str
    if lens_model:
        exif_ifd[0xA434] = lens_model
    if gps is not None:
        lat, lon = gps
        gps_ifd = exif.get_ifd(ExifTags.IFD.GPSInfo)
        gps_ifd[1] = "N" if lat >= 0 else "S"
        gps_ifd[2] = _deg_to_dms_rational(lat)
        gps_ifd[3] = "E" if lon >= 0 else "W"
        gps_ifd[4] = _deg_to_dms_rational(lon)
    return exif


def _set_mtime(path: Path, dt_str: str) -> None:
    dt = datetime.strptime(dt_str, "%Y:%m:%d %H:%M:%S")
    ts = dt.timestamp()
    os.utime(path, (ts, ts))


def _crop_variant(
    img: Image.Image,
    box_frac: tuple[float, float, float, float],
    bright: float = 1.0,
    color: float = 1.0,
    flip: bool = False,
) -> Image.Image:
    w, h = img.size
    box = (int(w * box_frac[0]), int(h * box_frac[1]), int(w * box_frac[2]), int(h * box_frac[3]))
    out = img.crop(box)
    if flip:
        out = out.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if bright != 1.0:
        out = ImageEnhance.Brightness(out).enhance(bright)
    if color != 1.0:
        out = ImageEnhance.Color(out).enhance(color)
    out.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
    return out


def _save_photo(
    img: Image.Image,
    dst: Path,
    dt_str: str,
    make: str = "Apple",
    model: str = "iPhone 16 Pro",
    gps: Optional[tuple[float, float]] = None,
    fmt: str = "JPEG",
    lens_model: str = "",
) -> None:
    rgb = img.convert("RGB")
    if fmt == "JPEG":
        exif = _build_exif(dt_str, make, model, gps, lens_model=lens_model)
        rgb.save(dst, format="JPEG", quality=88, exif=exif)
    elif fmt == "WEBP":
        exif = _build_exif(dt_str, make, model, gps, lens_model=lens_model)
        rgb.save(dst, format="WEBP", quality=85, exif=exif.tobytes())
    elif fmt == "HEIF" and HEIF_AVAILABLE:
        exif = _build_exif(dt_str, make, model, gps, lens_model=lens_model)
        rgb.save(dst, format="HEIF", quality=82, exif=exif.tobytes())
    else:
        rgb.save(dst, format=fmt if fmt != "HEIF" else "JPEG")
    _set_mtime(dst, dt_str)


def _write_sony_arw_sample(
    preview_img: Image.Image,
    dst: Path,
    dt_str: str,
    make: str = "SONY",
    model: str = "ILCE-7M4",
    lens_model: str = "FE 24-70mm F2.8 GM II",
    gps: tuple[float, float] = (11.9404, 108.4583),
    sensor_w: int = 7008,
    sensor_h: int = 4672,
) -> None:
    """Create a valid Little-Endian TIFF-structured Sony .ARW sample with EXIF, GPS, LensModel, and embedded JPEG preview in IFD1."""
    buf_jpg = io.BytesIO()
    prev = preview_img.convert("RGB").copy()
    prev.thumbnail((960, 720), Image.Resampling.LANCZOS)
    prev.save(buf_jpg, format="JPEG", quality=86)
    jpeg_bytes = buf_jpg.getvalue()

    # Helper to pack IFD + out-of-line data area cleanly
    def _encode_ascii(s: str) -> bytes:
        return s.encode("ascii") + b"\x00"

    def _encode_rationals(pairs: list[tuple[int, int]]) -> bytes:
        return b"".join(struct.pack("<II", n, d) for n, d in pairs)

    def _build_ifd_bytes(
        entries: list[tuple[int, int, int, bytes]],
        start_offset: int,
        next_ifd_offset: int = 0,
    ) -> tuple[bytes, bytes, int]:
        sorted_entries = sorted(entries, key=lambda e: e[0])
        ifd_size = 2 + len(sorted_entries) * 12 + 4
        data_offset = start_offset + ifd_size
        ifd_out = bytearray(struct.pack("<H", len(sorted_entries)))
        data_out = bytearray()

        for tag, typ, count, raw_val in sorted_entries:
            if len(raw_val) <= 4:
                val_field = raw_val.ljust(4, b"\x00")
            else:
                val_field = struct.pack("<I", data_offset + len(data_out))
                data_out.extend(raw_val)
                if len(raw_val) % 2 == 1:
                    data_out.append(0)
            ifd_out.extend(struct.pack("<HHI", tag, typ, count) + val_field)

        ifd_out.extend(struct.pack("<I", next_ifd_offset))
        return bytes(ifd_out), bytes(data_out), data_offset + len(data_out)

    # First pass to calculate exact byte offsets
    exif_entries = [
        (0x9003, 2, len(_encode_ascii(dt_str)), _encode_ascii(dt_str)),
        (0x9004, 2, len(_encode_ascii(dt_str)), _encode_ascii(dt_str)),
        (0xA434, 2, len(_encode_ascii(lens_model)), _encode_ascii(lens_model)),
    ]
    lat, lon = gps
    lat_ref = _encode_ascii("N" if lat >= 0 else "S")
    lon_ref = _encode_ascii("E" if lon >= 0 else "W")
    gps_entries = [
        (1, 2, len(lat_ref), lat_ref),
        (2, 5, 3, _encode_rationals(_deg_to_dms_int_pairs(lat))),
        (3, 2, len(lon_ref), lon_ref),
        (4, 5, 3, _encode_rationals(_deg_to_dms_int_pairs(lon))),
    ]

    ifd0_base = 8
    placeholder_ptr = struct.pack("<I", 0)
    ifd0_entries_proto = [
        (0x0100, 4, 1, struct.pack("<I", sensor_w)),
        (0x0101, 4, 1, struct.pack("<I", sensor_h)),
        (0x010F, 2, len(_encode_ascii(make)), _encode_ascii(make)),
        (0x0110, 2, len(_encode_ascii(model)), _encode_ascii(model)),
        (0x0112, 3, 1, struct.pack("<H", 1)),
        (0x0132, 2, len(_encode_ascii(dt_str)), _encode_ascii(dt_str)),
        (0x8769, 4, 1, placeholder_ptr),
        (0x8825, 4, 1, placeholder_ptr),
    ]
    _, d0_proto, exif_off = _build_ifd_bytes(ifd0_entries_proto, ifd0_base, 0)
    e_ifd_proto, e_data_proto, gps_off = _build_ifd_bytes(exif_entries, exif_off, 0)
    g_ifd_proto, g_data_proto, ifd1_off = _build_ifd_bytes(gps_entries, gps_off, 0)

    ifd1_entries_proto = [
        (0x0201, 4, 1, struct.pack("<I", 0)),
        (0x0202, 4, 1, struct.pack("<I", len(jpeg_bytes))),
    ]
    _, _, jpeg_off = _build_ifd_bytes(ifd1_entries_proto, ifd1_off, 0)

    # Second pass with real offsets
    ifd0_entries = [
        (0x0100, 4, 1, struct.pack("<I", sensor_w)),
        (0x0101, 4, 1, struct.pack("<I", sensor_h)),
        (0x010F, 2, len(_encode_ascii(make)), _encode_ascii(make)),
        (0x0110, 2, len(_encode_ascii(model)), _encode_ascii(model)),
        (0x0112, 3, 1, struct.pack("<H", 1)),
        (0x0132, 2, len(_encode_ascii(dt_str)), _encode_ascii(dt_str)),
        (0x8769, 4, 1, struct.pack("<I", exif_off)),
        (0x8825, 4, 1, struct.pack("<I", gps_off)),
    ]
    ifd0_b, ifd0_d, _ = _build_ifd_bytes(ifd0_entries, ifd0_base, ifd1_off)
    exif_b, exif_d, _ = _build_ifd_bytes(exif_entries, exif_off, 0)
    gps_b, gps_d, _ = _build_ifd_bytes(gps_entries, gps_off, 0)
    ifd1_entries = [
        (0x0201, 4, 1, struct.pack("<I", jpeg_off)),
        (0x0202, 4, 1, struct.pack("<I", len(jpeg_bytes))),
    ]
    ifd1_b, ifd1_d, _ = _build_ifd_bytes(ifd1_entries, ifd1_off, 0)

    header = b"II" + struct.pack("<HI", 42, ifd0_base)
    blob = header + ifd0_b + ifd0_d + exif_b + exif_d + gps_b + gps_d + ifd1_b + ifd1_d + jpeg_bytes
    dst.write_bytes(blob)
    _set_mtime(dst, dt_str)


def _write_sony_xml_sidecar(dst: Path, iso_dt: str, lat: float, lon: float, model: str = "ILCE-7M4") -> None:
    xml_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<NonRealTimeMeta xmlns="urn:schemas-professionalDisc:nonRealTimeMeta:ver.2.20">
  <CreationDate value="{iso_dt}"/>
  <Device manufacturer="Sony" modelName="{model}"/>
  <Lens modelName="FE 24-70mm F2.8 GM II"/>
  <AcquisitionRecord>
    <Group name="ExifGPS">
      <Item name="Latitude" value="{lat:.4f}"/>
      <Item name="Longitude" value="{lon:.4f}"/>
    </Group>
  </AcquisitionRecord>
</NonRealTimeMeta>
"""
    dst.write_text(xml_content, encoding="utf-8")


def _create_receipt(dst: Path, dt_str: str, title: str, store: str, lines: list[tuple[str, str]], total: str, fmt: str = "JPEG") -> None:
    w, h = 900, 1200
    img = Image.new("RGB", (w, h), (250, 249, 246))
    draw = ImageDraw.Draw(img)

    draw.rectangle((48, 40, w - 48, h - 40), fill=(255, 255, 255), outline=(218, 214, 206), width=3)
    f_title = _load_font(38, bold=True)
    f_sub = _load_font(26, bold=True)
    f_body = _load_font(24)
    f_small = _load_font(20)
    f_total = _load_font(32, bold=True)

    draw.text((92, 92), store, fill=(24, 24, 27), font=f_title)
    draw.text((92, 148), title, fill=(92, 90, 84), font=f_sub)
    draw.text((92, 194), f"Ngày lập: {dt_str.replace(':', '-', 2)}", fill=(110, 108, 102), font=f_small)
    draw.line((92, 240, w - 92, 240), fill=(35, 35, 38), width=3)

    draw.text((92, 265), "NỘI DUNG", fill=(85, 85, 88), font=f_small)
    draw.text((w - 280, 265), "THÀNH TIỀN", fill=(85, 85, 88), font=f_small)
    draw.line((92, 302, w - 92, 302), fill=(200, 198, 192), width=2)

    y = 338
    for label, amount in lines:
        draw.text((92, y), label, fill=(32, 32, 36), font=f_body)
        draw.text((w - 280, y), amount, fill=(32, 32, 36), font=f_body)
        y += 66
        draw.line((92, y - 16, w - 92, y - 16), fill=(235, 232, 226), width=1)

    draw.line((92, y + 20, w - 92, y + 20), fill=(24, 24, 27), width=3)
    draw.text((92, y + 48), "TỔNG THANH TOÁN", fill=(24, 24, 27), font=f_total)
    draw.text((w - 310, y + 48), total, fill=(217, 78, 40), font=f_total)

    bx = 160
    by = y + 180
    for i in range(52):
        bw = 5 if i % 3 == 0 else (2 if i % 2 == 0 else 8)
        draw.rectangle((bx, by, bx + bw, by + 110), fill=(28, 28, 30))
        bx += bw + 4
    draw.text((290, by + 124), "Mã tra cứu: VN-2026-8492-HD", fill=(100, 98, 92), font=f_small)
    draw.text((92, h - 108), "Cảm ơn quý khách — Lưu giữ hóa đơn để đối chiếu", fill=(120, 118, 112), font=f_small)

    img.save(dst, format=fmt, quality=90)
    _set_mtime(dst, dt_str)


def _create_screenshot(dst: Path, dt_str: str, app_title: str, mode: str) -> None:
    w, h = 1280, 720
    img = Image.new("RGB", (w, h), (242, 244, 247))
    draw = ImageDraw.Draw(img)

    f_title = _load_font(24, bold=True)
    f_body = _load_font(19)
    f_small = _load_font(15)

    draw.rectangle((0, 0, w, 54), fill=(255, 255, 255))
    draw.line((0, 54, w, 54), fill=(218, 222, 228), width=2)
    for idx, col in enumerate(((239, 98, 86), (245, 190, 79), (86, 196, 106))):
        draw.ellipse((24 + idx * 24, 20, 38 + idx * 24, 34), fill=col)
    draw.text((120, 14), app_title, fill=(30, 41, 59), font=f_title)

    draw.rectangle((0, 55, 240, h), fill=(248, 250, 252))
    draw.line((240, 55, 240, h), fill=(224, 228, 234), width=2)
    nav_items = ["Tổng quan", "Kế hoạch tuần", "Báo cáo KPI", "Ghi chú họp", "Tài nguyên"]
    for i, nav in enumerate(nav_items):
        ny = 92 + i * 54
        if i == 0:
            draw.rounded_rectangle((18, ny - 8, 222, ny + 34), radius=8, fill=(226, 236, 248))
        draw.text((38, ny), nav, fill=(35, 87, 137) if i == 0 else (71, 85, 105), font=f_body)

    if mode == "report":
        cards = [("Doanh thu Q4", "428.5 tr", (42, 111, 78)), ("Đơn hàng mới", "1,284", (35, 87, 137)), ("Tỷ lệ hoàn tất", "96.4%", (217, 78, 40))]
        for i, (lbl, val, col) in enumerate(cards):
            cx = 280 + i * 320
            draw.rounded_rectangle((cx, 88, cx + 292, 212), radius=12, fill=(255, 255, 255), outline=(224, 228, 234), width=2)
            draw.text((cx + 24, 110), lbl, fill=(100, 116, 139), font=f_small)
            draw.text((cx + 24, 146), val, fill=col, font=_load_font(34, bold=True))

        draw.rounded_rectangle((280, 248, 1240, 668), radius=12, fill=(255, 255, 255), outline=(224, 228, 234), width=2)
        draw.text((314, 276), "Tiến độ tăng trưởng theo tháng — 2026", fill=(30, 41, 59), font=f_title)
        bars = [120, 170, 145, 210, 260, 230, 295, 318]
        months = ["T5", "T6", "T7", "T8", "T9", "T10", "T11", "T12"]
        for i, bh in enumerate(bars):
            bx = 340 + i * 108
            by = 606 - bh
            col = (217, 78, 40) if i == 7 else (35, 87, 137)
            draw.rounded_rectangle((bx, by, bx + 62, 606), radius=6, fill=col)
            draw.text((bx + 16, 618), months[i], fill=(100, 116, 139), font=f_small)

    elif mode == "calendar":
        draw.rounded_rectangle((280, 88, 1240, 668), radius=12, fill=(255, 255, 255), outline=(224, 228, 234), width=2)
        draw.text((314, 112), "Lịch họp nhóm sản phẩm — Tuần 47/2026", fill=(30, 41, 59), font=f_title)
        days = ["Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6"]
        for i, d in enumerate(days):
            dx = 314 + i * 180
            draw.text((dx + 12, 168), d, fill=(71, 85, 105), font=f_body)
            draw.line((dx, 200, dx, 636), fill=(235, 239, 244), width=2)
        events = [
            (0, 220, 120, "Họp đầu tuần\n09:00 - 10:00", (226, 238, 249), (35, 87, 137)),
            (1, 310, 140, "Review UI/UX\n14:00 - 15:30", (254, 235, 226), (217, 78, 40)),
            (2, 240, 110, "Chốt API v2\n10:00 - 11:00", (228, 243, 235), (42, 111, 78)),
            (3, 390, 140, "Demo nội bộ\n15:00 - 16:30", (254, 243, 199), (180, 83, 9)),
            (4, 260, 120, "Tổng kết Sprint\n10:30 - 12:00", (226, 238, 249), (35, 87, 137)),
        ]
        for col_i, ey, eh, text, bg, fg in events:
            ex = 320 + col_i * 180
            draw.rounded_rectangle((ex, ey, ex + 166, ey + eh), radius=10, fill=bg, outline=fg, width=2)
            draw.text((ex + 12, ey + 18), text, fill=fg, font=f_small)

    else:
        draw.rounded_rectangle((280, 88, 1240, 668), radius=12, fill=(255, 255, 255), outline=(224, 228, 234), width=2)
        draw.text((314, 114), "Bản phác thảo giao diện — Lọc Hình Ảnh Pro", fill=(30, 41, 59), font=f_title)
        draw.rounded_rectangle((314, 172, 690, 622), radius=10, fill=(246, 244, 239), outline=(218, 214, 206), width=2)
        for r in range(3):
            for c in range(2):
                tx, ty = 338 + c * 172, 204 + r * 130
                draw.rounded_rectangle((tx, ty, tx + 150, ty + 110), radius=8, fill=(230, 226, 218))
        draw.ellipse((712, 344, 816, 448), fill=(217, 78, 40))
        draw.text((734, 386), "Bắt đầu", fill=(255, 255, 255), font=f_small)
        draw.rounded_rectangle((838, 172, 1206, 622), radius=10, fill=(246, 244, 239), outline=(218, 214, 206), width=2)
        for r in range(4):
            fy = 204 + r * 100
            draw.rounded_rectangle((864, fy, 1180, fy + 80), radius=10, fill=(255, 255, 255), outline=(218, 214, 206), width=2)
            draw.rectangle((882, fy + 24, 926, fy + 56), fill=(42, 111, 78) if r % 2 == 0 else (35, 87, 137))

    img.save(dst, format="PNG")
    _set_mtime(dst, dt_str)


def _create_animated_gif(dst: Path, dt_str: str) -> None:
    frames: list[Image.Image] = []
    colors = [(217, 78, 40), (42, 111, 78), (35, 87, 137), (180, 83, 9)]
    for i in range(8):
        im = Image.new("RGB", (480, 360), (246, 244, 239))
        draw = ImageDraw.Draw(im)
        cx, cy = 240, 180
        r = 72 + (i % 4) * 14
        col = colors[i % len(colors)]
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=col)
        draw.ellipse((cx - 42, cy - 42, cx + 42, cy + 42), fill=(255, 255, 255))
        draw.text((155, 304), "Animation Icon 2026", fill=(40, 40, 44), font=_load_font(18, bold=True))
        frames.append(im)
    frames[0].save(dst, format="GIF", save_all=True, append_images=frames[1:], duration=160, loop=0)
    _set_mtime(dst, dt_str)


def _create_ken_burns_video(
    src_img: Image.Image,
    dst: Path,
    dt_str: str,
    gps_iso6709: str,
    fmt: str = "mp4",
    codec_name: str = "libx264",
    fps: int = 12,
    seconds: float = 2.5,
    make: str = "",
    model: str = "",
) -> None:
    base = src_img.convert("RGB")
    bw, bh = base.size
    out_w, out_h = 640, 360
    total_frames = int(fps * seconds)

    dt = datetime.strptime(dt_str, "%Y:%m:%d %H:%M:%S")
    iso_ct = dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    open_format = "mov" if fmt == "mov" else ("webm" if fmt == "webm" else "mp4")
    with av.open(str(dst), mode="w", format=open_format) as container:
        container.metadata["creation_time"] = iso_ct
        if gps_iso6709 and open_format in {"mp4", "mov"}:
            container.metadata["location"] = gps_iso6709
            container.metadata["com.apple.quicktime.location.ISO6709"] = gps_iso6709
        if make and open_format in {"mp4", "mov"}:
            container.metadata["com.apple.quicktime.make"] = make
        if model and open_format in {"mp4", "mov"}:
            container.metadata["com.apple.quicktime.model"] = model

        stream = container.add_stream(codec_name, rate=fps)
        stream.width = out_w
        stream.height = out_h
        stream.pix_fmt = "yuv420p"
        if codec_name == "libx264":
            stream.options = {"crf": "26", "preset": "veryfast"}
        elif codec_name == "libvpx":
            stream.bit_rate = 600_000

        for idx in range(total_frames):
            t = idx / max(1, total_frames - 1)
            zoom = 1.0 + 0.14 * t
            crop_w = int(bw / zoom)
            crop_h = int(crop_w * (out_h / out_w))
            if crop_h > bh:
                crop_h = int(bh / zoom)
                crop_w = int(crop_h * (out_w / out_h))
            max_x = max(0, bw - crop_w)
            max_y = max(0, bh - crop_h)
            x0 = int(max_x * t * 0.85)
            y0 = int(max_y * (0.2 + 0.5 * t))
            frame_pil = base.crop((x0, y0, x0 + crop_w, y0 + crop_h)).resize(
                (out_w, out_h), Image.Resampling.BILINEAR
            )
            vf = av.VideoFrame.from_image(frame_pil)
            for pkt in stream.encode(vf):
                container.mux(pkt)
        for pkt in stream.encode():
            container.mux(pkt)

    _set_mtime(dst, dt_str)


def _create_ambiguous_photo(dst: Path, dt_str: str) -> None:
    """Create an intentionally ambiguous low-contrast no-EXIF photo so Anti-Mistake Review triggers realistically."""
    im = Image.new("RGB", (800, 600), (146, 138, 128))
    draw = ImageDraw.Draw(im)
    draw.rectangle((0, 310, 800, 600), fill=(122, 114, 106))
    draw.ellipse((270, 180, 520, 410), fill=(166, 158, 148))
    draw.rectangle((140, 260, 250, 460), fill=(112, 110, 108))
    im = im.filter(ImageFilter.GaussianBlur(radius=3))
    im.save(dst, format="JPEG", quality=85)  # intentionally NO EXIF & NO GPS
    _set_mtime(dst, dt_str)


def ensure_demo_media(force_reset: bool = False) -> Path:
    """Create or reset the 33-file v3.0 Pro demo_media showcase (28 images + 5 videos + Sony XML sidecar)."""
    if force_reset and DEMO_MEDIA_DIR.exists():
        shutil.rmtree(DEMO_MEDIA_DIR, ignore_errors=True)

    DEMO_MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    if not force_reset and any(DEMO_MEDIA_DIR.iterdir()):
        return DEMO_MEDIA_DIR

    dalat = Image.open(ASSETS_DIR / "sample_dalat_landscape.jpg")
    phuquoc = Image.open(ASSETS_DIR / "sample_phuquoc_beach.jpg")
    food = Image.open(ASSETS_DIR / "sample_vietnamese_food.jpg")
    hanoi = Image.open(ASSETS_DIR / "sample_hanoi_portrait.jpg")
    danang = Image.open(ASSETS_DIR / "sample_danang_city.jpg")
    coffee = Image.open(ASSETS_DIR / "sample_coffee_workspace.jpg")

    # 1. Đà Lạt trip (Aug 14–16, 2026) — 3 JPG/JPEG + 1 MP4 + Sony ARW+JPG pair + Sony XAVC MP4+XML sidecar
    dl_gps = (11.9404, 108.4583)
    _save_photo(_crop_variant(dalat, (0.0, 0.0, 1.0, 1.0)), DEMO_MEDIA_DIR / "IMG_20260814_DaLat_BinhMinh.jpg", "2026:08:14 06:18:10", "Apple", "iPhone 16 Pro", dl_gps)
    _save_photo(_crop_variant(dalat, (0.14, 0.12, 0.96, 0.92), bright=1.06, color=1.08), DEMO_MEDIA_DIR / "IMG_20260815_DaLat_DoiThong.jpeg", "2026:08:15 07:42:05", "SONY", "ILCE-7M4", dl_gps, lens_model="FE 24-70mm F2.8 GM II")
    burst_blur = _crop_variant(dalat, (0.14, 0.12, 0.96, 0.92), bright=1.04, color=1.06).filter(ImageFilter.GaussianBlur(radius=4.5))
    _save_photo(burst_blur, DEMO_MEDIA_DIR / "IMG_20260815_DaLat_DoiThong_Burst.jpg", "2026:08:15 07:42:06", "SONY", "ILCE-7M4", dl_gps, lens_model="FE 24-70mm F2.8 GM II")
    _save_photo(_crop_variant(dalat, (0.02, 0.25, 0.78, 1.0), bright=0.96, color=1.12, flip=True), DEMO_MEDIA_DIR / "IMG_20260816_DaLat_LoiGo.jpg", "2026:08:16 08:10:22", "Fujifilm", "X-T5", dl_gps)
    _create_ken_burns_video(dalat, DEMO_MEDIA_DIR / "VID_20260815_DaLat_DoiThong.mp4", "2026:08:15 08:05:00", "+11.9404+108.4583/", fmt="mp4", codec_name="libx264", make="Apple", model="iPhone 16 Pro")

    # Sony Alpha RAW + JPG Atomic Pair
    sony_pair_img = _crop_variant(dalat, (0.06, 0.06, 0.94, 0.94), bright=1.03, color=1.05)
    _write_sony_arw_sample(sony_pair_img, DEMO_MEDIA_DIR / "DSC08412_Sony_DaLat.ARW", "2026:08:15 06:45:00", gps=dl_gps)
    _save_photo(sony_pair_img, DEMO_MEDIA_DIR / "DSC08412_Sony_DaLat.JPG", "2026:08:15 06:45:00", "SONY", "ILCE-7M4", dl_gps, lens_model="FE 24-70mm F2.8 GM II")

    # Sony XAVC Video + XML Sidecar
    _create_ken_burns_video(dalat, DEMO_MEDIA_DIR / "C0012.MP4", "2026:08:15 09:20:00", "", fmt="mp4", codec_name="libx264", seconds=2.0, make="Sony", model="ILCE-7M4")
    _write_sony_xml_sidecar(DEMO_MEDIA_DIR / "C0012M01.XML", "2026-08-15T09:20:00+07:00", dl_gps[0], dl_gps[1], model="ILCE-7M4")

    # 2. Phú Quốc trip (May 20–22, 2026) — 3 photos + 1 exact SHA-256 copy + 1 MOV video
    pq_gps = (10.2899, 103.9840)
    _save_photo(_crop_variant(phuquoc, (0.0, 0.0, 1.0, 1.0)), DEMO_MEDIA_DIR / "IMG_20260520_PhuQuoc_BienChieu.jpg", "2026:05:20 17:45:12", "Apple", "iPhone 16 Pro", pq_gps)
    shutil.copy2(
        DEMO_MEDIA_DIR / "IMG_20260520_PhuQuoc_BienChieu.jpg",
        DEMO_MEDIA_DIR / "IMG_20260520_PhuQuoc_BienChieu_Copy.jpg",
    )
    _save_photo(_crop_variant(phuquoc, (0.20, 0.08, 1.0, 0.95), bright=1.05, color=1.10), DEMO_MEDIA_DIR / "IMG_20260521_PhuQuoc_HoangHon.jpg", "2026:05:21 18:02:44", "Canon", "EOS R8", pq_gps)
    _save_photo(_crop_variant(phuquoc, (0.0, 0.16, 0.80, 1.0), bright=1.02, flip=True), DEMO_MEDIA_DIR / "IMG_20260522_PhuQuoc_BaiCat.jpg", "2026:05:22 17:20:30", "Apple", "iPhone 16 Pro", pq_gps)
    _create_ken_burns_video(phuquoc, DEMO_MEDIA_DIR / "MOV_20260521_HoangHonPhuQuoc.mov", "2026:05:21 18:10:00", "+10.2899+103.9840/", fmt="mov", codec_name="libx264", make="Apple", model="iPhone 16 Pro")

    # 3. Hà Nội autumn (Oct 11–12, 2026) — 3 portrait photos + iPhone HEIC Live Photo Atomic Pair (.heic + .mov)
    hn_gps = (21.0285, 105.8542)
    _save_photo(_crop_variant(hanoi, (0.0, 0.0, 1.0, 1.0)), DEMO_MEDIA_DIR / "IMG_20261011_HaNoi_MuaThu.jpg", "2026:10:11 16:05:18", "SONY", "ILCE-7CM2", hn_gps, lens_model="FE 50mm F1.4 GM")
    _save_photo(_crop_variant(hanoi, (0.08, 0.08, 0.92, 0.88), bright=1.04, color=1.06), DEMO_MEDIA_DIR / "IMG_20261011_HaNoi_ChanDung.jpg", "2026:10:11 16:22:09", "SONY", "ILCE-7CM2", hn_gps, lens_model="FE 50mm F1.4 GM")
    _save_photo(_crop_variant(hanoi, (0.04, 0.15, 0.88, 0.98), bright=0.98, flip=True), DEMO_MEDIA_DIR / "IMG_20261012_HaNoi_HoaCuc.jpg", "2026:10:12 09:40:11", "Fujifilm", "X100VI", hn_gps)

    live_img = _crop_variant(hanoi, (0.05, 0.04, 0.95, 0.95), bright=1.02)
    heic_ext = ".heic" if HEIF_AVAILABLE else ".jpg"
    heic_fmt = "HEIF" if HEIF_AVAILABLE else "JPEG"
    _save_photo(live_img, DEMO_MEDIA_DIR / f"IMG_20261012_iPhone_Live{heic_ext}", "2026:10:12 16:30:00", "Apple", "iPhone 16 Pro", hn_gps, fmt=heic_fmt)
    _create_ken_burns_video(live_img, DEMO_MEDIA_DIR / "IMG_20261012_iPhone_Live.mov", "2026:10:12 16:30:00", "+21.0285+105.8542/", fmt="mov", codec_name="libx264", seconds=2.0, make="Apple", model="iPhone 16 Pro")

    # 4. Đà Nẵng city dusk (Mar 08, 2026) — 2 photos + 1 WebM video
    dn_gps = (16.0544, 108.2022)
    _save_photo(_crop_variant(danang, (0.0, 0.0, 1.0, 1.0)), DEMO_MEDIA_DIR / "IMG_20260308_DaNang_CauRong.jpg", "2026:03:08 19:15:30", "Samsung", "S25 Ultra", dn_gps)
    _save_photo(_crop_variant(danang, (0.18, 0.12, 0.95, 0.95), bright=1.08, color=1.12), DEMO_MEDIA_DIR / "IMG_20260308_DaNang_SongHan.jpg", "2026:03:08 19:38:04", "Samsung", "S25 Ultra", dn_gps)
    _create_ken_burns_video(danang, DEMO_MEDIA_DIR / "CLIP_20260308_CauRongDaNang.webm", "2026:03:08 19:45:00", "+16.0544+108.2022/", fmt="webm", codec_name="libvpx", seconds=2.0)

    # 5. Ẩm thực & Cafe TP.HCM (Nov 02–05, 2026) — 3 photos (.jpg & .webp)
    sg_gps = (10.7769, 106.7009)
    _save_photo(_crop_variant(food, (0.0, 0.0, 1.0, 1.0)), DEMO_MEDIA_DIR / "IMG_20261102_PhoBo_SaiGon.jpg", "2026:11:02 12:14:22", "Apple", "iPhone 16 Pro", sg_gps)
    _save_photo(_crop_variant(food, (0.12, 0.06, 0.88, 0.92), bright=1.05, color=1.08), DEMO_MEDIA_DIR / "IMG_20261103_CaPheSuaDa.webp", "2026:11:03 08:50:15", "Apple", "iPhone 16 Pro", sg_gps, fmt="WEBP")
    _save_photo(_crop_variant(coffee, (0.0, 0.0, 1.0, 1.0)), DEMO_MEDIA_DIR / "IMG_20261105_CafeSang_TPHCM.jpg", "2026:11:05 09:20:40", "Fujifilm", "X-T5", sg_gps)

    # 6. Tài liệu & Hóa đơn — 3 receipts
    _create_receipt(DEMO_MEDIA_DIR / "HoaDon_Highlands_202611.jpg", "2026:11:10 14:22:00", "HÓA ĐƠN BÁN LẺ", "HIGHLANDS COFFEE", [("Phindi Hạnh Nhân (L)", "55.000 đ"), ("Bánh Mì Que Pate", "25.000 đ"), ("Trà Sen Vàng (M)", "45.000 đ")], "125.000 đ", fmt="JPEG")
    _create_receipt(DEMO_MEDIA_DIR / "BienLai_DienLuc_202610.png", "2026:10:28 10:05:00", "BIÊN LAI THANH TOÁN TIỀN ĐIỆN", "EVN — ĐIỆN LỰC VIỆT NAM", [("Kỳ hóa đơn: Tháng 10/2026", "320 kWh"), ("Thuế GTGT (8%)", "62.400 đ"), ("Phí dịch vụ trực tuyến", "0 đ")], "842.400 đ", fmt="PNG")
    _create_receipt(DEMO_MEDIA_DIR / "HoaDon_SieuThi_202609.jpg", "2026:09:19 19:18:00", "PHIẾU THANH TOÁN SIÊU THỊ", "SIÊU THỊ GIA ĐÌNH MART", [("Gạo ST25 túi 5kg", "185.000 đ"), ("Sữa tươi không đường (2 lốc)", "76.000 đ"), ("Rau củ hữu cơ & trái cây", "149.000 đ")], "410.000 đ", fmt="JPEG")

    # 7. Ảnh chụp màn hình — 3 crisp PNGs
    _create_screenshot(DEMO_MEDIA_DIR / "Screenshot_2026-11-18_BaoCao.png", "2026:11:18 15:40:00", "Bảng Báo Cáo KPI Q4 — Workspace", "report")
    _create_screenshot(DEMO_MEDIA_DIR / "Screenshot_2026-11-20_LichHop.png", "2026:11:20 09:12:00", "Lịch Họp Nhóm — Calendar Pro", "calendar")
    _create_screenshot(DEMO_MEDIA_DIR / "Capture_ThietKeUI_202612.png", "2026:12:04 11:30:00", "Wireframe — Lọc Hình Ảnh Pro", "design")

    # 8. Đồ họa / GIF động + 1 ambiguous photo needing human review
    banner = Image.new("RGB", (960, 540), (35, 87, 137))
    bd = ImageDraw.Draw(banner)
    bd.rounded_rectangle((48, 48, 912, 492), radius=24, fill=(246, 244, 239))
    bd.ellipse((680, 120, 880, 320), fill=(217, 78, 40))
    bd.ellipse((610, 260, 760, 410), fill=(42, 111, 78))
    bd.text((96, 156), "LỌC HÌNH ẢNH PRO", fill=(24, 24, 27), font=_load_font(48, bold=True))
    bd.text((96, 236), "Sự kiện ra mắt bộ công cụ sắp xếp media 2026", fill=(88, 86, 80), font=_load_font(26))
    bd.rounded_rectangle((96, 316, 340, 384), radius=12, fill=(217, 78, 40))
    bd.text((134, 336), "Tự động phân loại", fill=(255, 255, 255), font=_load_font(22, bold=True))
    banner.save(DEMO_MEDIA_DIR / "Banner_SuKien_2026.webp", format="WEBP", quality=88)
    _set_mtime(DEMO_MEDIA_DIR / "Banner_SuKien_2026.webp", "2026:12:01 10:00:00")

    _create_animated_gif(DEMO_MEDIA_DIR / "Animation_Icon_2026.gif", "2026:12:02 14:15:00")
    _create_ambiguous_photo(DEMO_MEDIA_DIR / "Photo_ChuaRo_0912.jpg", "2026:12:05 16:40:00")

    return DEMO_MEDIA_DIR
