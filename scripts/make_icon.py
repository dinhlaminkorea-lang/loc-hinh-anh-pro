#!/usr/bin/env python3
"""Generate multi-resolution Windows .ico matching the Lọc Hình Ảnh Pro SVG emblem."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
OUT_ICON = ROOT / "backend" / "assets" / "app_icon.ico"

SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def render_icon(size: int = 512) -> Image.Image:
    """Render the brand camera-folder aperture icon on a transparent RGBA canvas."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    s = size / 36.0

    # Base rounded body matching SVG: rect x=3 y=8 w=30 h=22 rx=5 fill=#18181B
    draw.rounded_rectangle(
        [3 * s, 8 * s, 33 * s, 30 * s],
        radius=5 * s,
        fill=(24, 24, 27, 255),
    )

    # Folder top tab + upper housing (#2A2A2E)
    draw.rounded_rectangle(
        [3 * s, 7 * s, 16.2 * s, 15.5 * s],
        radius=2.2 * s,
        fill=(42, 42, 46, 255),
    )
    draw.polygon(
        [
            (14.5 * s, 7 * s),
            (17.5 * s, 10 * s),
            (14.5 * s, 12.5 * s),
        ],
        fill=(42, 42, 46, 255),
    )
    draw.rounded_rectangle(
        [3 * s, 10 * s, 33 * s, 29.5 * s],
        radius=5 * s,
        fill=(42, 42, 46, 255),
    )
    # Subtle lower edge shadow strip
    draw.rounded_rectangle(
        [3 * s, 24.5 * s, 33 * s, 30 * s],
        radius=4.5 * s,
        fill=(24, 24, 27, 160),
    )

    # Subtle outer warm rim on top highlight
    draw.line([(5.2 * s, 7.2 * s), (14.2 * s, 7.2 * s)], fill=(80, 78, 74, 180), width=max(1, int(0.4 * s)))

    # Indicator dot matching SVG: cx=27 cy=13.5 r=1.45 fill=#E2DDD3
    dx, dy, dr = 27 * s, 13.5 * s, 1.45 * s
    draw.ellipse([dx - dr, dy - dr, dx + dr, dy + dr], fill=(226, 221, 211, 255))

    # Crisp white outer lens ring: cx=18 cy=19.5 r=7.7
    cx, cy = 18 * s, 19.5 * s
    r_outer = 7.7 * s
    draw.ellipse([cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer], fill=(255, 255, 255, 255))

    # Terracotta aperture core: #D94E28 r=5.2
    r_inner = 5.2 * s
    draw.ellipse([cx - r_inner, cy - r_inner, cx + r_inner, cy + r_inner], fill=(217, 78, 40, 255))

    # White centered triangle matching SVG: M18 14.8 L21 19 H15 Z (slightly larger for small-size legibility)
    draw.polygon(
        [
            (18 * s, 15.0 * s),
            (21.2 * s, 19.3 * s),
            (14.8 * s, 19.3 * s),
        ],
        fill=(255, 255, 255, 232),
    )

    return img


def main() -> None:
    OUT_ICON.parent.mkdir(parents=True, exist_ok=True)
    master = render_icon(512)
    frames = [master.resize(sz, Image.Resampling.LANCZOS) for sz in SIZES]
    frames[-1].save(OUT_ICON, format="ICO", sizes=SIZES, append_images=frames[:-1])
    print(f"Generated {OUT_ICON} ({OUT_ICON.stat().st_size} bytes) with sizes={SIZES}")


if __name__ == "__main__":
    main()
