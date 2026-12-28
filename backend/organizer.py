"""Safe file organizer v2.1: SHA-256 fingerprinting, Sony XML sidecar co-move, Smart Rename (pair-safe), 2-level RAW/JPG split, Backup/Merge dedup skip, live verification, single-file refile, and 1-click Undo."""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import unicodedata
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional

from .camera_formats import RAW_EXTS
from .models import (
    HistoryEntry,
    MediaItem,
    MovedFileRecord,
    OrganizeRequest,
    ScanResult,
    VerificationReport,
)
from .app_paths import LEGACY_APP_DATA_DIR, get_persistent_data_dir, migrate_json_if_needed
from .scanner import FILE_INDEX, is_safe_workspace_path

DEFAULT_APP_DATA_DIR = get_persistent_data_dir()
DEFAULT_HISTORY_FILE = DEFAULT_APP_DATA_DIR / "history.json"
LEGACY_HISTORY_FILE = LEGACY_APP_DATA_DIR / "history.json"
APP_DATA_DIR = DEFAULT_APP_DATA_DIR
HISTORY_FILE = DEFAULT_HISTORY_FILE

INVALID_FOLDER_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
CHUNK_SIZE = 65536
FULL_HASH_LIMIT = 262144


def _ensure_app_data() -> None:
    HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)


WINDOWS_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def sanitize_folder_name(raw_name: str) -> str:
    """Clean user-editable folder name so it is safe on Windows, macOS, and Linux."""
    name = INVALID_FOLDER_CHARS.sub(" ", raw_name or "")
    name = name.replace("..", "").strip(" .")
    name = re.sub(r"\s+", " ", name)
    if not name:
        return "Thư mục mới"
    name = name[:120].strip(" .")
    if not name:
        return "Thư mục mới"
    if name.upper() in WINDOWS_RESERVED_NAMES:
        name = f"{name}_folder"
    return name


def _slug_token(text: str) -> str:
    """ASCII-safe compact slug for Smart Rename templates."""
    if not text:
        return ""
    norm = unicodedata.normalize("NFKD", text).replace("đ", "d").replace("Đ", "D")
    ascii_txt = norm.encode("ascii", "ignore").decode("ascii")
    ascii_txt = re.sub(r"[^A-Za-z0-9]+", "", ascii_txt)
    return ascii_txt[:24]


def build_renamed_filename(
    template: str,
    item: MediaItem,
    seq: int,
    orig_filename: str,
) -> str:
    """Apply Smart Rename template while preserving original extension."""
    tpl = (template or "").strip()
    if not tpl:
        return orig_filename

    try:
        dt = datetime.fromisoformat(item.taken_at.replace("Z", "+00:00"))
        date_tok = dt.strftime("%Y-%m-%d")
        ym_tok = dt.strftime("%Y-%m")
        time_tok = dt.strftime("%H%M%S")
    except Exception:
        date_tok = "0000-00-00"
        ym_tok = "0000-00"
        time_tok = "000000"

    loc_tok = _slug_token(item.city or "KhongRo")
    dev_tok = _slug_token(item.device_display or item.camera_model or item.device_brand or "Camera")
    cat_tok = _slug_token(item.content_category.split("&")[0])
    orig_stem = Path(orig_filename).stem
    ext = Path(orig_filename).suffix

    rendered = (
        tpl.replace("{date}", date_tok)
        .replace("{ym}", ym_tok)
        .replace("{time}", time_tok)
        .replace("{location}", loc_tok)
        .replace("{device}", dev_tok)
        .replace("{category}", cat_tok)
        .replace("{orig}", orig_stem)
        .replace("{seq}", f"{seq:03d}")
    )
    rendered = INVALID_FOLDER_CHARS.sub("_", rendered).strip(" ._")
    rendered = re.sub(r"__+", "_", rendered)
    if not rendered:
        return orig_filename
    return f"{rendered[:110]}{ext}"


def resolve_non_colliding_path(dst_dir: Path, filename: str) -> tuple[Path, bool]:
    """Never overwrite an existing file: append (1), (2), ... if collision exists."""
    candidate = dst_dir / filename
    if not candidate.exists():
        return candidate, False

    stem = Path(filename).stem
    suffix = Path(filename).suffix
    counter = 1
    while True:
        candidate = dst_dir / f"{stem} ({counter}){suffix}"
        if not candidate.exists():
            return candidate, True
        counter += 1


def compute_fast_fingerprint(path: Path) -> tuple[int, str]:
    """Compute a fast SHA-256 integrity fingerprint (full <=256KB; head+mid+tail 64KB chunks for huge files)."""
    size = path.stat().st_size
    hasher = hashlib.sha256()
    hasher.update(f"{size}:".encode("ascii"))
    with open(path, "rb") as fh:
        if size <= FULL_HASH_LIMIT:
            while True:
                buf = fh.read(CHUNK_SIZE)
                if not buf:
                    break
                hasher.update(buf)
        else:
            hasher.update(fh.read(CHUNK_SIZE))
            mid = max(0, (size // 2) - (CHUNK_SIZE // 2))
            fh.seek(mid)
            hasher.update(fh.read(CHUNK_SIZE))
            fh.seek(max(0, size - CHUNK_SIZE))
            hasher.update(fh.read(CHUNK_SIZE))
    return size, hasher.hexdigest()[:24]


def _index_existing_fingerprints(target_root: Path) -> dict[tuple[int, str], Path]:
    """Build a quick {(size, fingerprint): path} lookup for Backup/Merge duplicate skipping."""
    index: dict[tuple[int, str], Path] = {}
    if not target_root.exists():
        return index
    for dirpath, dirnames, filenames in os.walk(target_root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for fname in filenames:
            if fname.startswith("."):
                continue
            p = Path(dirpath) / fname
            try:
                sz, fp = compute_fast_fingerprint(p)
                index[(sz, fp)] = p
            except OSError:
                continue
    return index


def load_history() -> list[HistoryEntry]:
    if HISTORY_FILE == DEFAULT_HISTORY_FILE:
        migrate_json_if_needed(LEGACY_HISTORY_FILE, HISTORY_FILE)
    _ensure_app_data()
    if not HISTORY_FILE.exists():
        return []
    try:
        raw = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        return [HistoryEntry.model_validate(item) for item in raw]
    except Exception:
        return []


def save_history(entries: list[HistoryEntry]) -> None:
    _ensure_app_data()
    tmp = HISTORY_FILE.with_suffix(".tmp")
    payload = [entry.model_dump(mode="json") for entry in entries[:50]]
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, HISTORY_FILE)


def _verify_single_record(rec: MovedFileRecord) -> tuple[bool, bool, bool, bool, bool, bool, list[str]]:
    """Verify one destination record (existence, size, fast SHA-256 fingerprint, sidecar XML)."""
    if rec.skipped_duplicate:
        return (True, True, False, False, False, False, [])

    is_ok = False
    is_missing = False
    is_mismatch = False
    sc_ok = False
    sc_missing = False
    issues: list[str] = []

    dst = Path(rec.dst)
    if not dst.exists():
        is_missing = True
        issues.append(f"Thiếu tệp đích: {rec.final_filename} ({rec.folder_name})")
    else:
        try:
            actual_size, actual_fp = compute_fast_fingerprint(dst)
            size_ok = rec.size_bytes == 0 or actual_size == rec.size_bytes
            fp_ok = not rec.fingerprint or actual_fp == rec.fingerprint
            if size_ok and fp_ok:
                is_ok = True
            else:
                is_mismatch = True
                issues.append(f"Sai lệch dung lượng/hash: {rec.final_filename}")
        except OSError as exc:
            is_mismatch = True
            issues.append(f"Không thể kiểm chứng {rec.final_filename}: {exc}")

    if rec.sidecar_dst:
        if Path(rec.sidecar_dst).exists():
            sc_ok = True
        else:
            sc_missing = True
            issues.append(f"Thiếu sidecar Sony XML: {Path(rec.sidecar_dst).name}")

    return (False, is_ok, is_missing, is_mismatch, sc_ok, sc_missing, issues)


def verify_records(job_id: str, records: list[MovedFileRecord]) -> VerificationReport:
    """Independently verify destination presence, byte size, SHA-256 fingerprint, sidecars, and pair co-location."""
    verified_ok = 0
    missing_count = 0
    mismatch_count = 0
    sidecar_ok = 0
    sidecar_missing = 0
    skipped_count = 0
    issues: list[str] = []
    pair_folders: dict[str, set[str]] = defaultdict(set)

    if len(records) > 24:
        workers = min(8, max(2, os.cpu_count() or 4))
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(_verify_single_record, records))
    else:
        results = [_verify_single_record(rec) for rec in records]

    for rec, (is_skip, is_ok, is_miss, is_mis, sc_ok, sc_miss, rec_issues) in zip(records, results):
        if is_skip:
            skipped_count += 1
            verified_ok += 1
            continue
        if is_ok:
            verified_ok += 1
        if is_miss:
            missing_count += 1
        if is_mis:
            mismatch_count += 1
        if sc_ok:
            sidecar_ok += 1
        if sc_miss:
            sidecar_missing += 1
        if rec_issues:
            issues.extend(rec_issues)
        if rec.pair_group_id:
            pair_folders[rec.pair_group_id].add(rec.folder_name)

    pairs_total = len(pair_folders)
    pairs_intact = 0
    for pid, fset in pair_folders.items():
        if len(fset) <= 1:
            pairs_intact += 1
        else:
            issues.append(f"Cặp {pid} đang bị tách vào nhiều thư mục: {', '.join(sorted(fset))}")

    all_passed = (
        missing_count == 0
        and mismatch_count == 0
        and sidecar_missing == 0
        and pairs_intact == pairs_total
    )

    return VerificationReport(
        job_id=job_id,
        checked_at=datetime.now(timezone.utc).isoformat(),
        total_records=len(records),
        verified_ok=verified_ok,
        missing_count=missing_count,
        mismatch_count=mismatch_count,
        sidecar_ok=sidecar_ok,
        sidecar_missing=sidecar_missing,
        pairs_total=pairs_total,
        pairs_intact=pairs_intact,
        skipped_count=skipped_count,
        all_passed=all_passed,
        issues=issues,
    )


def verify_saved_job(job_id: str) -> VerificationReport:
    """Re-verify a completed job directly against the live disk."""
    history = load_history()
    target = next((e for e in history if e.job_id == job_id), None)
    if target is None:
        raise ValueError("Không tìm thấy phiên phân loại để kiểm chứng.")
    if target.undone:
        raise ValueError("Phiên phân loại này đã được hoàn tác trước đó.")
    report = verify_records(target.job_id, target.records)
    target.verification = report
    save_history(history)
    return report


def organize_stream(scan_result: ScanResult, req: OrganizeRequest) -> Iterator[str]:
    """Execute move/copy with Sony XML sidecar co-move, pair-safe Smart Rename, 2-level RAW/JPG split, Backup/Merge skip, and SHA-256 verification."""
    source_root = Path(scan_result.root_path).resolve()
    if not source_root.exists() or not is_safe_workspace_path(source_root):
        yield json.dumps({"type": "error", "message": "Thư mục gốc không hợp lệ hoặc bị bảo vệ."}, ensure_ascii=False) + "\n"
        return

    dest_root = source_root
    if req.target_root and req.target_root.strip():
        cand = Path(req.target_root.strip()).expanduser().resolve()
        if not is_safe_workspace_path(cand):
            yield json.dumps({"type": "error", "message": "Thư mục lưu trữ đích không hợp lệ hoặc bị bảo vệ."}, ensure_ascii=False) + "\n"
            return
        cand.mkdir(parents=True, exist_ok=True)
        dest_root = cand

    item_map = {it.id: it for it in scan_result.items}
    tasks: list[tuple[str, str, str]] = []
    seen_files: set[str] = set()
    folder_has_raw_jpg: dict[str, bool] = {}

    for folder_spec in req.folders:
        clean_name = sanitize_folder_name(folder_spec.name)
        f_items = [item_map[fid] for fid in folder_spec.file_ids if fid in item_map]
        has_raw = any(it.ext.lower() in RAW_EXTS for it in f_items)
        has_jpg = any(it.media_type == "image" and it.ext.lower() not in RAW_EXTS for it in f_items)
        folder_has_raw_jpg[folder_spec.id] = has_raw and has_jpg

        for fid in folder_spec.file_ids:
            if fid in item_map and fid not in seen_files:
                seen_files.add(fid)
                tasks.append((folder_spec.id, clean_name, fid))

    # Optional Backup/Merge existing file index on destination root
    existing_fp_index: dict[tuple[int, str], Path] = {}
    if req.skip_existing_in_target and dest_root != source_root:
        existing_fp_index = _index_existing_fingerprints(dest_root)
    elif req.skip_existing_in_target:
        # Check files inside destination subfolders of source_root only
        for sub in source_root.iterdir():
            if sub.is_dir() and not sub.name.startswith("."):
                existing_fp_index.update(_index_existing_fingerprints(sub))

    # Pre-assign pair-safe sequence numbers per folder so RAW+JPG / Live Photo share the exact same stem!
    folder_seq_counter: dict[str, int] = defaultdict(int)
    pair_assigned_stem: dict[str, str] = {}

    job_id = f"job_{uuid.uuid4().hex[:10]}"
    total = len(tasks)
    yield json.dumps(
        {"type": "start", "job_id": job_id, "total": total, "mode": req.mode, "target_root": str(dest_root)},
        ensure_ascii=False,
    ) + "\n"

    records: list[MovedFileRecord] = []
    folders_created: list[str] = []
    folder_paths: dict[str, str] = {}
    renamed_count = 0
    skipped_count = 0
    errors: list[str] = []

    for index, (folder_id, clean_name, fid) in enumerate(tasks, start=1):
        item = item_map[fid]
        src_path = Path(item.path)
        if not src_path.exists():
            msg = f"Không tìm thấy tệp: {item.filename}"
            errors.append(msg)
            yield json.dumps({"type": "error", "file_id": fid, "message": msg}, ensure_ascii=False) + "\n"
            continue

        base_dst_dir = (dest_root / clean_name).resolve()
        if base_dst_dir.parent != dest_root:
            msg = f"Tên thư mục không hợp lệ: {clean_name}"
            errors.append(msg)
            yield json.dumps({"type": "error", "file_id": fid, "message": msg}, ensure_ascii=False) + "\n"
            continue

        subfolder_rel = ""
        if req.split_raw_jpg and folder_has_raw_jpg.get(folder_id):
            if item.ext.lower() in RAW_EXTS:
                subfolder_rel = "RAW"
            elif item.media_type == "video":
                subfolder_rel = "VIDEO"
            else:
                subfolder_rel = "JPG"
            dst_dir = (base_dst_dir / subfolder_rel).resolve()
        else:
            dst_dir = base_dst_dir

        try:
            src_size, src_fp = compute_fast_fingerprint(src_path)
        except OSError as exc:
            msg = f"Không đọc được {item.filename}: {exc}"
            errors.append(msg)
            yield json.dumps({"type": "error", "file_id": fid, "message": msg}, ensure_ascii=False) + "\n"
            continue

        # Backup/Merge skip if exact byte+hash duplicate already exists on target storage
        if req.skip_existing_in_target and (src_size, src_fp) in existing_fp_index:
            existing_match = existing_fp_index[(src_size, src_fp)]
            skipped_count += 1
            rec = MovedFileRecord(
                file_id=fid,
                filename=item.filename,
                final_filename=existing_match.name,
                src=str(src_path),
                dst=str(existing_match),
                folder_name=clean_name,
                folder_id=folder_id,
                subfolder_rel=subfolder_rel,
                renamed=False,
                skipped_duplicate=True,
                size_bytes=src_size,
                fingerprint=src_fp,
                verified=True,
                pair_group_id=item.pair_group_id,
                pair_kind=item.pair_kind,
            )
            records.append(rec)
            folder_paths[folder_id] = str(base_dst_dir)
            yield json.dumps(
                {
                    "type": "item",
                    "index": index,
                    "total": total,
                    "file_id": fid,
                    "filename": item.filename,
                    "final_filename": existing_match.name,
                    "folder_id": folder_id,
                    "folder_name": clean_name,
                    "folder_path": str(base_dst_dir),
                    "dst": str(existing_match),
                    "renamed": False,
                    "skipped_duplicate": True,
                    "verified": True,
                    "mode": req.mode,
                },
                ensure_ascii=False,
            ) + "\n"
            continue

        if not dst_dir.exists():
            dst_dir.mkdir(parents=True, exist_ok=True)
            folders_created.append(str(dst_dir))
        folder_paths[folder_id] = str(base_dst_dir)

        # Smart Rename (pair-safe)
        desired_name = src_path.name
        if req.rename_template and req.rename_template.strip():
            if item.pair_group_id and item.pair_group_id in pair_assigned_stem:
                desired_name = f"{pair_assigned_stem[item.pair_group_id]}{src_path.suffix}"
            else:
                folder_seq_counter[folder_id] += 1
                desired_name = build_renamed_filename(
                    req.rename_template, item, folder_seq_counter[folder_id], src_path.name
                )
                if item.pair_group_id:
                    pair_assigned_stem[item.pair_group_id] = Path(desired_name).stem

        dst_path, collision_renamed = resolve_non_colliding_path(dst_dir, desired_name)
        was_renamed = collision_renamed or (dst_path.name != src_path.name)
        if was_renamed:
            renamed_count += 1

        try:
            if req.mode == "copy":
                shutil.copy2(str(src_path), str(dst_path))
            else:
                shutil.move(str(src_path), str(dst_path))
                FILE_INDEX[fid] = dst_path

            dst_size, dst_fp = compute_fast_fingerprint(dst_path)
            is_verified = (dst_size == src_size and dst_fp == src_fp)
            if req.skip_existing_in_target:
                existing_fp_index[(dst_size, dst_fp)] = dst_path

            # Move/copy companion Sony XML sidecar alongside video (matching renamed stem!)
            sidecar_src_str: Optional[str] = None
            sidecar_dst_str: Optional[str] = None
            if item.sidecar_path:
                sc_src = Path(item.sidecar_path)
                if sc_src.exists() and sc_src.is_file():
                    sc_name = sc_src.name
                    if req.rename_template and req.rename_template.strip():
                        sc_name = f"{dst_path.stem}M01{sc_src.suffix}"
                    sc_dst, _ = resolve_non_colliding_path(dst_dir, sc_name)
                    if req.mode == "copy":
                        shutil.copy2(str(sc_src), str(sc_dst))
                    else:
                        shutil.move(str(sc_src), str(sc_dst))
                    sidecar_src_str = str(sc_src)
                    sidecar_dst_str = str(sc_dst)

            rec = MovedFileRecord(
                file_id=fid,
                filename=item.filename,
                final_filename=dst_path.name,
                src=str(src_path),
                dst=str(dst_path),
                folder_name=clean_name,
                folder_id=folder_id,
                subfolder_rel=subfolder_rel,
                renamed=was_renamed,
                skipped_duplicate=False,
                size_bytes=src_size,
                fingerprint=src_fp,
                verified=is_verified,
                sidecar_src=sidecar_src_str,
                sidecar_dst=sidecar_dst_str,
                pair_group_id=item.pair_group_id,
                pair_kind=item.pair_kind,
            )
            records.append(rec)

            yield json.dumps(
                {
                    "type": "item",
                    "index": index,
                    "total": total,
                    "file_id": fid,
                    "filename": item.filename,
                    "final_filename": dst_path.name,
                    "folder_id": folder_id,
                    "folder_name": clean_name,
                    "folder_path": str(base_dst_dir),
                    "dst": str(dst_path),
                    "renamed": was_renamed,
                    "skipped_duplicate": False,
                    "verified": is_verified,
                    "sidecar_moved": bool(sidecar_dst_str),
                    "mode": req.mode,
                },
                ensure_ascii=False,
            ) + "\n"
        except Exception as exc:
            msg = f"Lỗi xử lý {item.filename}: {exc}"
            errors.append(msg)
            yield json.dumps({"type": "error", "file_id": fid, "message": msg}, ensure_ascii=False) + "\n"

    verification = verify_records(job_id, records) if records else None

    entry = HistoryEntry(
        job_id=job_id,
        created_at=datetime.now(timezone.utc).isoformat(),
        root_path=str(source_root),
        target_root=str(dest_root),
        mode=req.mode,
        suggestion_mode=req.suggestion_mode,
        rename_template=req.rename_template or "",
        split_raw_jpg=req.split_raw_jpg,
        total_files=len(records),
        folder_count=len({r.folder_name for r in records}),
        renamed_count=renamed_count,
        skipped_count=skipped_count,
        folders_created=folders_created,
        folder_paths=folder_paths,
        records=records,
        verification=verification,
        undone=False,
    )

    if records:
        history = load_history()
        history.insert(0, entry)
        save_history(history)

    yield json.dumps(
        {
            "type": "done",
            "job_id": job_id,
            "total_processed": len(records),
            "folder_count": entry.folder_count,
            "renamed_count": renamed_count,
            "skipped_count": skipped_count,
            "errors": errors,
            "folder_paths": folder_paths,
            "verification": verification.model_dump(mode="json") if verification else None,
            "history_entry": entry.model_dump(mode="json"),
        },
        ensure_ascii=False,
    ) + "\n"


def _cleanup_empty_parents(dirs: set[Path], stop_at: Path) -> list[str]:
    removed: list[str] = []
    stop_res = stop_at.resolve()
    candidates: set[Path] = set()
    for d in dirs:
        curr = d.resolve()
        while curr != stop_res and stop_res in curr.parents:
            candidates.add(curr)
            curr = curr.parent
    for d in sorted(candidates, key=lambda p: len(str(p)), reverse=True):
        try:
            if d.exists() and d.is_dir() and not any(d.iterdir()):
                d.rmdir()
                removed.append(d.name)
        except OSError:
            pass
    return removed


def refile_single_item(job_id: str, file_id: str, target_folder_name: str) -> dict:
    """Move a single already-sorted file (and its RAW/Live Photo twin + XML sidecar) to another folder."""
    history = load_history()
    entry = next((e for e in history if e.job_id == job_id), None)
    if entry is None:
        raise ValueError("Không tìm thấy phiên phân loại.")
    if entry.undone:
        raise ValueError("Phiên phân loại này đã hoàn tác.")

    target_rec = next((r for r in entry.records if r.file_id == file_id and not r.skipped_duplicate), None)
    if target_rec is None:
        raise ValueError("Không tìm thấy tệp trong phiên phân loại này.")

    clean_target = sanitize_folder_name(target_folder_name)
    base_root = Path(entry.target_root or entry.root_path).resolve()
    dst_dir = (base_root / clean_target).resolve()
    if dst_dir.parent != base_root:
        raise ValueError("Tên thư mục đích không hợp lệ.")
    dst_dir.mkdir(parents=True, exist_ok=True)

    if target_rec.pair_group_id:
        to_move = [r for r in entry.records if r.pair_group_id == target_rec.pair_group_id and not r.skipped_duplicate]
    else:
        to_move = [target_rec]

    old_dirs: set[Path] = set()
    moved_names: list[str] = []

    for rec in to_move:
        curr = Path(rec.dst)
        if not curr.exists():
            continue
        if curr.parent.resolve() == dst_dir:
            continue
        old_dirs.add(curr.parent)
        new_dst, was_renamed = resolve_non_colliding_path(dst_dir, curr.name)
        shutil.move(str(curr), str(new_dst))
        if entry.mode == "move":
            FILE_INDEX[rec.file_id] = new_dst

        if rec.sidecar_dst:
            sc_curr = Path(rec.sidecar_dst)
            if sc_curr.exists():
                sc_new, _ = resolve_non_colliding_path(dst_dir, sc_curr.name)
                shutil.move(str(sc_curr), str(sc_new))
                rec.sidecar_dst = str(sc_new)

        new_size, new_fp = compute_fast_fingerprint(new_dst)
        rec.dst = str(new_dst)
        rec.final_filename = new_dst.name
        rec.folder_name = clean_target
        rec.subfolder_rel = ""
        rec.renamed = was_renamed
        rec.verified = (new_size == rec.size_bytes and new_fp == rec.fingerprint)
        moved_names.append(rec.filename)

    removed_dirs = _cleanup_empty_parents(old_dirs, base_root)

    entry.folder_count = len({r.folder_name for r in entry.records})
    for r in entry.records:
        if r.skipped_duplicate:
            continue
        top_dir = base_root / r.folder_name
        entry.folder_paths[r.folder_id] = str(top_dir)
    entry.verification = verify_records(entry.job_id, entry.records)
    save_history(history)

    return {
        "job_id": entry.job_id,
        "target_folder_name": clean_target,
        "target_folder_path": str(dst_dir),
        "moved_filenames": moved_names,
        "removed_empty_folders": removed_dirs,
        "verification": entry.verification.model_dump(mode="json"),
        "message": f"Đã chuyển {', '.join(moved_names)} sang \"{clean_target}\".",
    }


def undo_job(job_id: Optional[str] = None) -> dict:
    """Undo a previous organize job (including 2-level RAW/JPG dirs, Smart Rename originals, and Sony XML sidecars)."""
    history = load_history()
    target: Optional[HistoryEntry] = None

    for entry in history:
        if job_id:
            if entry.job_id == job_id:
                target = entry
                break
        elif not entry.undone:
            target = entry
            break

    if target is None:
        raise ValueError("Không tìm thấy phiên phân loại nào để hoàn tác.")
    if target.undone:
        raise ValueError("Phiên phân loại này đã được hoàn tác trước đó.")

    restored = 0
    errors: list[str] = []
    candidate_dirs: set[Path] = set()

    for rec in reversed(target.records):
        if rec.skipped_duplicate:
            continue

        src = Path(rec.src)
        dst = Path(rec.dst)
        candidate_dirs.add(dst.parent)

        if dst.exists():
            try:
                if target.mode == "copy":
                    dst.unlink()
                    restored += 1
                else:
                    src.parent.mkdir(parents=True, exist_ok=True)
                    restore_path, _ = resolve_non_colliding_path(src.parent, src.name)
                    shutil.move(str(dst), str(restore_path))
                    FILE_INDEX[rec.file_id] = restore_path
                    restored += 1
            except Exception as exc:
                errors.append(f"Không thể hoàn tác {rec.final_filename}: {exc}")

        if rec.sidecar_dst:
            sc_dst = Path(rec.sidecar_dst)
            candidate_dirs.add(sc_dst.parent)
            if sc_dst.exists():
                try:
                    if target.mode == "copy":
                        sc_dst.unlink()
                    elif rec.sidecar_src:
                        sc_src = Path(rec.sidecar_src)
                        sc_src.parent.mkdir(parents=True, exist_ok=True)
                        restore_sc, _ = resolve_non_colliding_path(sc_src.parent, sc_src.name)
                        shutil.move(str(sc_dst), str(restore_sc))
                except Exception as exc:
                    errors.append(f"Không thể hoàn tác sidecar {sc_dst.name}: {exc}")

    stop_root = Path(target.target_root or target.root_path).resolve()
    removed_list = _cleanup_empty_parents(candidate_dirs, stop_root)

    target.undone = True
    target.undone_at = datetime.now(timezone.utc).isoformat()
    save_history(history)

    return {
        "job_id": target.job_id,
        "root_path": target.root_path,
        "mode": target.mode,
        "restored_count": restored,
        "removed_folders": len(removed_list),
        "errors": errors,
        "message": (
            f"Đã xóa {restored} bản sao và dọn {len(removed_list)} thư mục rỗng."
            if target.mode == "copy"
            else f"Đã hoàn tác {restored} tệp về vị trí ban đầu và dọn {len(removed_list)} thư mục rỗng."
        ),
    }
