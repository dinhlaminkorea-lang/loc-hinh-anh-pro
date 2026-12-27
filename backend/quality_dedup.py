"""Image quality metrics (sharpness/blur, brightness/dark) and perceptual dHash / SHA-256 duplicate & burst detection."""

from __future__ import annotations

import hashlib
from collections import defaultdict
from pathlib import Path
from typing import Optional

from PIL import Image, ImageFilter, ImageStat

from .camera_formats import RAW_EXTS

SENSITIVITY_MAX_HAMMING = {
    "strict": 0,
    "balanced": 3,
    "broad": 6,
}


def compute_full_sha256(path: Path) -> str:
    """Compute the full SHA-256 hex digest of a file in 64KB chunks."""
    hasher = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            buf = fh.read(65536)
            if not buf:
                break
            hasher.update(buf)
    return hasher.hexdigest()


def compute_dhash(img: Image.Image, hash_size: int = 8) -> str:
    """Compute a 64-bit difference hash (dHash) returned as a 16-char hex string."""
    gray = img.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.BILINEAR)
    pixels = list(gray.get_flattened_data()) if hasattr(gray, "get_flattened_data") else list(gray.getdata())
    bits = 0
    for row in range(hash_size):
        row_start = row * (hash_size + 1)
        for col in range(hash_size):
            bits = (bits << 1) | (1 if pixels[row_start + col] > pixels[row_start + col + 1] else 0)
    return f"{bits:016x}"


def hamming_distance(hex_a: str, hex_b: str) -> int:
    """Fast Hamming distance between two 64-bit hex dHashes."""
    try:
        return (int(hex_a, 16) ^ int(hex_b, 16)).bit_count()
    except Exception:
        return 64


def compute_quality_metrics(img: Image.Image) -> tuple[float, float]:
    """Return (sharpness_score 0..100, brightness_mean 0..255) quickly on a 256px grayscale frame."""
    gray = img.convert("L")
    gray.thumbnail((256, 256), Image.Resampling.BILINEAR)
    brightness = float(ImageStat.Stat(gray).mean[0])

    edges = gray.filter(ImageFilter.FIND_EDGES)
    edge_std = float(ImageStat.Stat(edges).stddev[0])
    # Empirical scaling: blurred photos ~15..45, crisp DSLR/phone photos ~70..100
    sharpness = round(min(100.0, max(0.0, (edge_std / 48.0) * 100.0)), 1)
    return sharpness, round(brightness, 1)


def evaluate_quality_flags(
    media_type: str,
    content_category: str,
    sharpness_score: Optional[float],
    brightness_mean: Optional[float],
    ext: str,
) -> list[str]:
    """Return concise quality warnings (blurry / dark) excluding graphics/screenshots/receipts."""
    if media_type != "image":
        return []
    if ext.lower() == ".gif":
        return []
    if content_category in {"Ảnh chụp màn hình", "Tài liệu & Hóa đơn", "Đồ họa & Khác"}:
        return []

    flags: list[str] = []
    if sharpness_score is not None and sharpness_score < 50.0:
        flags.append("blurry")
    if brightness_mean is not None and brightness_mean < 58.0:
        flags.append("dark")
    return flags


def detect_duplicates_and_bursts(
    items: list,
    max_hamming: Optional[int] = None,
    sensitivity: str = "balanced",
) -> int:
    """Detect exact & near-duplicate/burst photos while ignoring paired RAW+JPG / Live Photo twins."""
    # Reset prior dedup annotations so warm-cache re-scans with another sensitivity stay clean
    for it in items:
        it.dup_group_id = None
        it.dup_kind = None
        it.dup_count = 0
        it.dup_keep_best = True
        it.dup_hamming = 0
        it.dup_reason = ""
        it.dup_sha256_verified = False
        if it.ai_tags and "Trùng/Burst" in it.ai_tags:
            it.ai_tags = [t for t in it.ai_tags if t != "Trùng/Burst"]

    sens = sensitivity if sensitivity in SENSITIVITY_MAX_HAMMING else "balanced"
    threshold = SENSITIVITY_MAX_HAMMING[sens] if max_hamming is None else max_hamming

    candidates = [
        it
        for it in items
        if it.media_type == "image" and it.dhash and it.ext.lower() != ".gif"
    ]
    n = len(candidates)
    if n < 2:
        return 0

    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    sha_memo: dict[str, str] = {}

    def get_sha256(it) -> str:
        cached = sha_memo.get(it.id)
        if cached is not None:
            return cached
        try:
            digest = compute_full_sha256(Path(it.path))
        except OSError:
            digest = ""
        sha_memo[it.id] = digest
        return digest

    # Pre-extract flat metadata lists once so inner loops make zero Path() calls
    hashes = [int(it.dhash, 16) for it in candidates]
    parents = [str(Path(it.path).parent) for it in candidates]
    stems = [Path(it.path).stem.lower() for it in candidates]
    is_raws = [it.ext.lower() in RAW_EXTS for it in candidates]
    is_doc_scrs = [
        it.content_category in {"Tài liệu & Hóa đơn", "Ảnh chụp màn hình"}
        for it in candidates
    ]
    sizes = [it.size_bytes for it in candidates]
    pair_ids = [it.pair_group_id for it in candidates]
    is_strict_mode = sens == "strict" and max_hamming is None

    def _try_link(i: int, j: int) -> None:
        if find(i) == find(j):
            return
        # Never mark Sony RAW+JPG or Live Photo twins as duplicates
        if pair_ids[i] and pair_ids[i] == pair_ids[j]:
            return
        # Ignore identical stem in same folder if one is RAW
        if parents[i] == parents[j] and stems[i] == stems[j] and (is_raws[i] or is_raws[j]):
            return
        # Distinct receipts/invoices and screenshots often share identical white layouts
        if (is_doc_scrs[i] or is_doc_scrs[j]) and sizes[i] != sizes[j]:
            return

        dist = (hashes[i] ^ hashes[j]).bit_count()
        if is_strict_mode:
            if sizes[i] != sizes[j] or dist != 0:
                return
            ha, hb = get_sha256(candidates[i]), get_sha256(candidates[j])
            if not ha or ha != hb:
                return
            union(i, j)
        elif dist <= threshold:
            union(i, j)

    # Lossless Pigeonhole Multi-Index Band Hashing
    if threshold == 0:
        buckets: dict = defaultdict(list)
        if is_strict_mode:
            for i in range(n):
                buckets[(sizes[i], hashes[i])].append(i)
        else:
            for i in range(n):
                buckets[hashes[i]].append(i)
        for members in buckets.values():
            mlen = len(members)
            if mlen < 2:
                continue
            for a in range(mlen):
                ia = members[a]
                for b in range(a + 1, mlen):
                    _try_link(ia, members[b])
    elif threshold <= 3:
        # 4 non-overlapping 16-bit bands cover all 64 bits; Hamming <= 3 guarantees >= 1 matching band
        for shift in (0, 16, 32, 48):
            buckets = defaultdict(list)
            for i in range(n):
                buckets[(hashes[i] >> shift) & 0xFFFF].append(i)
            for members in buckets.values():
                mlen = len(members)
                if mlen < 2:
                    continue
                for a in range(mlen):
                    ia = members[a]
                    for b in range(a + 1, mlen):
                        _try_link(ia, members[b])
    elif threshold <= 6:
        # 7 bands covering all 64 bits (6x9-bit + 1x10-bit); Hamming <= 6 guarantees >= 1 matching band
        for shift, mask in (
            (0, 0x1FF),
            (9, 0x1FF),
            (18, 0x1FF),
            (27, 0x1FF),
            (36, 0x1FF),
            (45, 0x1FF),
            (54, 0x3FF),
        ):
            buckets = defaultdict(list)
            for i in range(n):
                buckets[(hashes[i] >> shift) & mask].append(i)
            for members in buckets.values():
                mlen = len(members)
                if mlen < 2:
                    continue
                for a in range(mlen):
                    ia = members[a]
                    for b in range(a + 1, mlen):
                        _try_link(ia, members[b])
    else:
        for i in range(n):
            for j in range(i + 1, n):
                _try_link(i, j)

    clusters: dict[int, list] = defaultdict(list)
    for i, it in enumerate(candidates):
        clusters[find(i)].append(it)

    group_idx = 0
    for _, members in clusters.items():
        if len(members) < 2:
            continue

        # Rank best shot to keep: RAW+JPG pair > EXIF > sharpness > RAW > resolution > size > non-copy name > shorter name
        def _rank_score(m) -> tuple:
            has_pair = 1 if m.pair_group_id else 0
            has_exif = 1 if m.date_source == "exif" else 0
            is_raw = 1 if m.ext.lower() in RAW_EXTS else 0
            sharp = float(m.sharpness_score or 0.0)
            pixels = int(m.width or 0) * int(m.height or 0)
            fname_l = m.filename.lower()
            is_copy_name = any(tok in fname_l for tok in ("_copy", " copy", "_dup", "_burst", " (1)", " (2)", " (3)"))
            return (has_pair, has_exif, round(sharp, 1), is_raw, pixels, m.size_bytes, 0 if is_copy_name else 1, -len(m.filename))

        ordered = sorted(members, key=_rank_score, reverse=True)
        best = ordered[0]
        best_pair_id = best.pair_group_id
        best_hash = int(best.dhash, 16)
        best_pixels = int(best.width or 0) * int(best.height or 0)
        best_sha = ""
        sha_matches: dict[str, bool] = {}

        for m in ordered[1:]:
            dist_to_best = (int(m.dhash, 16) ^ best_hash).bit_count()
            if dist_to_best == 0 and m.size_bytes == best.size_bytes:
                if not best_sha:
                    best_sha = get_sha256(best)
                m_sha = get_sha256(m)
                sha_matches[m.id] = bool(best_sha and m_sha and best_sha == m_sha)
            else:
                sha_matches[m.id] = False

        exact_all = all(sha_matches.get(m.id, False) for m in ordered[1:])
        dup_kind = "exact" if exact_all else "near_dup"

        group_idx += 1
        gid = f"dup_{group_idx:03d}"
        for m in ordered:
            is_keep = (m.id == best.id) or (bool(best_pair_id) and m.pair_group_id == best_pair_id)
            dist_to_best = (int(m.dhash, 16) ^ best_hash).bit_count()
            is_sha_verified = exact_all if is_keep else sha_matches.get(m.id, False)

            m.dup_group_id = gid
            m.dup_kind = dup_kind
            m.dup_count = len(ordered)
            m.dup_keep_best = is_keep
            m.dup_hamming = dist_to_best
            m.dup_sha256_verified = is_sha_verified

            if is_keep:
                m.dup_reason = (
                    "Bản gốc đầu tiên — nên giữ lại"
                    if dup_kind == "exact"
                    else "Bản đẹp nhất trong cụm — nên giữ lại"
                )
            elif is_sha_verified:
                m.dup_reason = "Trùng 100% từng byte (đã xác minh SHA-256)"
            elif (
                best.sharpness_score is not None
                and m.sharpness_score is not None
                and (best.sharpness_score - m.sharpness_score) >= 5.0
            ):
                diff = best.sharpness_score - m.sharpness_score
                m.dup_reason = f"Chụp liên thanh — kém nét hơn bản giữ (-{diff:.1f} điểm nét)"
            elif best_pixels > (int(m.width or 0) * int(m.height or 0)):
                m.dup_reason = "Ảnh gần giống — độ phân giải thấp hơn bản giữ"
            else:
                m.dup_reason = "Ảnh trùng/chụp liên thanh — dung lượng/chất lượng thấp hơn bản giữ"

            if not is_keep and "Trùng/Burst" not in m.ai_tags:
                m.ai_tags = ["Trùng/Burst", *m.ai_tags][:4]

    return group_idx
