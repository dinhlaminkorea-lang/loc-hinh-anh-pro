"""Safe duplicate cleanup & _Trash_TrungLap quarantine manager for Lọc Hình Ảnh Pro v3.0."""

from __future__ import annotations

import json
import os
import shutil
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .models import ScanResult
from .app_paths import LEGACY_APP_DATA_DIR, get_persistent_data_dir, migrate_json_if_needed
from .organizer import _cleanup_empty_parents, resolve_non_colliding_path
from .quality_dedup import detect_duplicates_and_bursts
from .scanner import FILE_INDEX, is_safe_workspace_path

TRASH_FOLDER_NAME = "_Trash_TrungLap"
DEFAULT_APP_DATA_DIR = get_persistent_data_dir()
DEFAULT_TRASH_HISTORY_FILE = DEFAULT_APP_DATA_DIR / "trash_history.json"
LEGACY_TRASH_HISTORY_FILE = LEGACY_APP_DATA_DIR / "trash_history.json"
APP_DATA_DIR = DEFAULT_APP_DATA_DIR
TRASH_HISTORY_FILE = DEFAULT_TRASH_HISTORY_FILE
MAX_TRASH_BATCHES = 40


def _ensure_app_data() -> None:
    TRASH_HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)


def _load_trash_history() -> list[dict]:
    if TRASH_HISTORY_FILE == DEFAULT_TRASH_HISTORY_FILE:
        migrate_json_if_needed(LEGACY_TRASH_HISTORY_FILE, TRASH_HISTORY_FILE)
    if not TRASH_HISTORY_FILE.exists():
        return []
    try:
        data = json.loads(TRASH_HISTORY_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_trash_history(batches: list[dict]) -> None:
    _ensure_app_data()
    trimmed = batches[:MAX_TRASH_BATCHES]
    TRASH_HISTORY_FILE.write_text(json.dumps(trimmed, ensure_ascii=False, indent=2), encoding="utf-8")


def _recompute_scan_summary(scan_result: ScanResult) -> None:
    items = scan_result.items
    dup_group_count = detect_duplicates_and_bursts(items, sensitivity=scan_result.dup_sensitivity)
    s = scan_result.summary
    s.total_files = len(items)
    s.image_count = sum(1 for i in items if i.media_type == "image")
    s.video_count = sum(1 for i in items if i.media_type == "video")
    s.total_size_bytes = sum(i.size_bytes for i in items)
    s.format_counts = dict(Counter(i.format_label for i in items).most_common())
    s.location_counts = dict(Counter(i.city for i in items if i.city).most_common())
    s.category_counts = dict(Counter(i.content_category for i in items).most_common())
    s.geotagged_count = sum(1 for i in items if i.city)
    dates = [i.taken_at for i in items]
    s.date_min = min(dates) if dates else None
    s.date_max = max(dates) if dates else None
    s.sony_count = sum(1 for i in items if i.device_brand == "sony")
    s.iphone_count = sum(1 for i in items if i.device_brand == "iphone")
    s.review_needed_count = sum(1 for i in items if i.review_needed)
    s.dup_group_count = dup_group_count
    s.dup_extra_count = sum(1 for i in items if i.dup_group_id and not i.dup_keep_best)
    s.dup_exact_count = sum(1 for i in items if i.dup_group_id and not i.dup_keep_best and i.dup_kind == "exact")
    s.dup_reclaimable_bytes = sum(i.size_bytes for i in items if i.dup_group_id and not i.dup_keep_best)
    s.blurry_count = sum(1 for i in items if "blurry" in i.quality_flags)
    s.dark_count = sum(1 for i in items if "dark" in i.quality_flags)


def get_trash_status(root_path: Optional[str] = None) -> dict:
    """Return current _Trash_TrungLap file count, total size, and restorable batch history."""
    batches = _load_trash_history()
    root_res = Path(root_path).expanduser().resolve() if root_path else None
    active_batches: list[dict] = []
    for b in batches:
        if b.get("restored") or b.get("emptied"):
            continue
        if root_res is not None:
            try:
                if Path(b.get("root_path", "")).resolve() != root_res:
                    continue
            except Exception:
                continue
        active_batches.append(
            {
                "batch_id": b.get("batch_id"),
                "created_at": b.get("created_at"),
                "total_files": b.get("total_files", 0),
                "reclaimed_bytes": b.get("reclaimed_bytes", 0),
                "trash_dir": b.get("trash_dir", ""),
            }
        )

    trash_dir_str = str(root_res / TRASH_FOLDER_NAME) if root_res else ""
    file_count = 0
    total_bytes = 0
    if root_res is not None:
        trash_dir = root_res / TRASH_FOLDER_NAME
        if trash_dir.exists() and trash_dir.is_dir():
            for dirpath, _, filenames in os.walk(trash_dir):
                for fname in filenames:
                    fp = Path(dirpath) / fname
                    try:
                        total_bytes += fp.stat().st_size
                        file_count += 1
                    except OSError:
                        continue
    else:
        file_count = sum(b["total_files"] for b in active_batches)
        total_bytes = sum(b["reclaimed_bytes"] for b in active_batches)

    return {
        "file_count": file_count,
        "total_bytes": total_bytes,
        "active_batches": active_batches,
        "can_restore": len(active_batches) > 0,
        "trash_dir": trash_dir_str,
    }


def build_duplicate_groups_payload(scan_result: ScanResult) -> dict:
    """Build grouped duplicate/burst payload sorted exact-first then largest reclaimable bytes."""
    grouped: dict[str, list] = defaultdict(list)
    for it in scan_result.items:
        if it.dup_group_id:
            grouped[it.dup_group_id].append(it)

    groups: list[dict] = []
    total_extra_count = 0
    total_reclaimable_bytes = 0
    exact_group_count = 0

    for gid, members in grouped.items():
        if len(members) < 2:
            continue
        ordered = sorted(
            members,
            key=lambda m: (0 if m.dup_keep_best else 1, m.dup_hamming, -float(m.sharpness_score or 0.0), m.filename.lower()),
        )
        best = next((m for m in ordered if m.dup_keep_best), ordered[0])
        extras = [m for m in ordered if not m.dup_keep_best]
        reclaim_bytes = sum(m.size_bytes for m in extras)
        dup_kind = best.dup_kind or "near_dup"
        sha_verified = all(m.dup_sha256_verified for m in ordered) if dup_kind == "exact" else any(m.dup_sha256_verified for m in extras)

        if dup_kind == "exact":
            exact_group_count += 1
        total_extra_count += len(extras)
        total_reclaimable_bytes += reclaim_bytes

        groups.append(
            {
                "dup_group_id": gid,
                "dup_kind": dup_kind,
                "sha256_verified": sha_verified,
                "member_count": len(ordered),
                "extra_count": len(extras),
                "reclaimable_bytes": reclaim_bytes,
                "best_item_id": best.id,
                "best_sharpness": best.sharpness_score,
                "members": [m.model_dump(mode="json") for m in ordered],
            }
        )

    groups.sort(key=lambda g: (0 if g["dup_kind"] == "exact" else 1, -g["reclaimable_bytes"], g["dup_group_id"]))

    return {
        "scan_id": scan_result.scan_id,
        "dup_sensitivity": scan_result.dup_sensitivity,
        "group_count": len(groups),
        "exact_group_count": exact_group_count,
        "extra_count": total_extra_count,
        "reclaimable_bytes": total_reclaimable_bytes,
        "groups": groups,
        "trash_status": get_trash_status(scan_result.root_path),
    }


def cleanup_duplicates(
    scan_result: ScanResult,
    file_ids: list[str],
    action: str = "quarantine",
    confirm_permanent: bool = False,
) -> dict:
    """Safely quarantine duplicate files into _Trash_TrungLap or permanently delete after 2-step confirmation."""
    unique_ids = list(dict.fromkeys(fid for fid in file_ids if fid))
    if not unique_ids:
        raise ValueError("Chưa chọn ảnh trùng nào để xử lý.")

    root = Path(scan_result.root_path).expanduser().resolve()
    if not root.exists() or not is_safe_workspace_path(root):
        raise ValueError("Thư mục nguồn không hợp lệ hoặc bị giới hạn an toàn.")

    if action == "permanent" and not confirm_permanent:
        raise ValueError("Cần xác nhận lần 2 để xóa vĩnh viễn tệp.")
    if action not in {"quarantine", "permanent"}:
        raise ValueError("Hành động dọn dẹp không hợp lệ.")

    item_map = {it.id: it for it in scan_result.items}
    selected_set = {fid for fid in unique_ids if fid in item_map}
    if not selected_set:
        raise ValueError("Không tìm thấy các tệp đã chọn trong phiên quét hiện tại.")

    # Guardrail: NEVER allow deleting every single member of a duplicate cluster
    by_group: dict[str, list] = defaultdict(list)
    for it in scan_result.items:
        if it.dup_group_id:
            by_group[it.dup_group_id].append(it)

    for gid, members in by_group.items():
        touched = [m for m in members if m.id in selected_set]
        if touched and len(touched) >= len(members):
            raise ValueError("Phải giữ lại ít nhất 1 ảnh trong mỗi cụm trùng lặp để tránh mất dữ liệu.")

    # Verify all selected paths exist inside root
    targets = []
    for fid in unique_ids:
        it = item_map.get(fid)
        if not it:
            continue
        p = Path(it.path).resolve()
        if root not in p.parents:
            raise ValueError(f"Tệp nằm ngoài thư mục nguồn: {it.filename}")
        if not p.exists():
            continue
        targets.append((it, p))

    if not targets:
        raise ValueError("Các tệp đã chọn không còn tồn tại trên ổ đĩa.")

    batch_id = f"trash_{uuid.uuid4().hex[:10]}"
    trash_dir: Optional[Path] = None
    records: list[dict] = []
    reclaimed_bytes = 0
    processed_ids: set[str] = set()

    if action == "quarantine":
        trash_dir = root / TRASH_FOLDER_NAME / batch_id
        trash_dir.mkdir(parents=True, exist_ok=True)

    for it, src_path in targets:
        size_bytes = src_path.stat().st_size
        sidecar_src_str: Optional[str] = None
        sidecar_dst_str: Optional[str] = None
        dst_str = ""

        if action == "quarantine" and trash_dir is not None:
            dst_path, _ = resolve_non_colliding_path(trash_dir, src_path.name)
            shutil.move(str(src_path), str(dst_path))
            dst_str = str(dst_path)

            if it.sidecar_path:
                sc_p = Path(it.sidecar_path).resolve()
                if sc_p.exists() and root in sc_p.parents:
                    sc_dst, _ = resolve_non_colliding_path(trash_dir, sc_p.name)
                    shutil.move(str(sc_p), str(sc_dst))
                    sidecar_src_str = str(sc_p)
                    sidecar_dst_str = str(sc_dst)
        else:
            src_path.unlink()
            if it.sidecar_path:
                sc_p = Path(it.sidecar_path).resolve()
                if sc_p.exists() and root in sc_p.parents:
                    sc_p.unlink()

        reclaimed_bytes += size_bytes
        processed_ids.add(it.id)
        FILE_INDEX.pop(it.id, None)
        records.append(
            {
                "file_id": it.id,
                "filename": it.filename,
                "src": str(src_path),
                "dst": dst_str,
                "size_bytes": size_bytes,
                "sidecar_src": sidecar_src_str,
                "sidecar_dst": sidecar_dst_str,
            }
        )

    if action == "quarantine" and trash_dir is not None:
        batches = _load_trash_history()
        batches.insert(
            0,
            {
                "batch_id": batch_id,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "root_path": str(root),
                "trash_dir": str(trash_dir),
                "total_files": len(records),
                "reclaimed_bytes": reclaimed_bytes,
                "restored": False,
                "emptied": False,
                "records": records,
            },
        )
        _save_trash_history(batches)

    # Update live scan state & summary
    scan_result.items = [it for it in scan_result.items if it.id not in processed_ids]
    _recompute_scan_summary(scan_result)

    mb_label = f"{reclaimed_bytes / (1024 * 1024):.1f} MB" if reclaimed_bytes >= 1024 * 1024 else f"{max(1, round(reclaimed_bytes / 1024))} KB"
    msg = (
        f"Đã chuyển an toàn {len(records)} ảnh trùng ({mb_label}) vào {TRASH_FOLDER_NAME}/ — có thể khôi phục bất cứ lúc nào."
        if action == "quarantine"
        else f"Đã xóa vĩnh viễn {len(records)} ảnh trùng (giải phóng {mb_label})."
    )

    return {
        "batch_id": batch_id if action == "quarantine" else None,
        "action": action,
        "processed_count": len(records),
        "reclaimed_bytes": reclaimed_bytes,
        "trash_dir": str(trash_dir) if trash_dir else "",
        "can_restore": action == "quarantine",
        "trash_status": get_trash_status(str(root)),
        "message": msg,
    }


def restore_trash_batch(batch_id: Optional[str] = None) -> dict:
    """Restore quarantined duplicate files from _Trash_TrungLap back to their original paths."""
    batches = _load_trash_history()
    target = None
    for b in batches:
        if batch_id:
            if b.get("batch_id") == batch_id:
                target = b
                break
        elif not b.get("restored") and not b.get("emptied"):
            target = b
            break

    if target is None:
        raise ValueError("Không tìm thấy đợt ảnh cách ly nào để khôi phục.")
    if target.get("restored"):
        raise ValueError("Đợt ảnh cách ly này đã được khôi phục rồi.")
    if target.get("emptied"):
        raise ValueError("Thùng rác của đợt này đã bị xóa vĩnh viễn.")

    root = Path(target["root_path"]).resolve()
    restored_count = 0
    restored_bytes = 0
    candidate_dirs: set[Path] = set()

    for rec in reversed(target.get("records", [])):
        dst_s = rec.get("dst")
        src_s = rec.get("src")
        if dst_s and src_s:
            dst_p = Path(dst_s)
            src_p = Path(src_s)
            candidate_dirs.add(dst_p.parent)
            if dst_p.exists():
                src_p.parent.mkdir(parents=True, exist_ok=True)
                restore_p, _ = resolve_non_colliding_path(src_p.parent, src_p.name)
                shutil.move(str(dst_p), str(restore_p))
                FILE_INDEX[rec["file_id"]] = restore_p
                restored_count += 1
                restored_bytes += int(rec.get("size_bytes", 0))

        sc_dst_s = rec.get("sidecar_dst")
        sc_src_s = rec.get("sidecar_src")
        if sc_dst_s and sc_src_s:
            sc_dst_p = Path(sc_dst_s)
            sc_src_p = Path(sc_src_s)
            candidate_dirs.add(sc_dst_p.parent)
            if sc_dst_p.exists():
                sc_src_p.parent.mkdir(parents=True, exist_ok=True)
                restore_sc, _ = resolve_non_colliding_path(sc_src_p.parent, sc_src_p.name)
                shutil.move(str(sc_dst_p), str(restore_sc))

    trash_dir_s = target.get("trash_dir")
    if trash_dir_s:
        candidate_dirs.add(Path(trash_dir_s))
    _cleanup_empty_parents(candidate_dirs, root)

    target["restored"] = True
    target["restored_at"] = datetime.now(timezone.utc).isoformat()
    _save_trash_history(batches)

    return {
        "batch_id": target["batch_id"],
        "restored_count": restored_count,
        "restored_bytes": restored_bytes,
        "root_path": str(root),
        "message": f"Đã khôi phục {restored_count} ảnh trùng về vị trí ban đầu!",
    }


def empty_trash(root_path: str, confirm_permanent: bool = False) -> dict:
    """Permanently delete <root>/_Trash_TrungLap after explicit 2-step confirmation."""
    if not confirm_permanent:
        raise ValueError("Cần xác nhận lần 2 để xóa vĩnh viễn thùng rác ảnh trùng.")

    root = Path(root_path).expanduser().resolve()
    if not root.exists() or not is_safe_workspace_path(root):
        raise ValueError("Đường dẫn thư mục không hợp lệ.")

    trash_root = root / TRASH_FOLDER_NAME
    removed_count = 0
    freed_bytes = 0
    if trash_root.exists() and trash_root.is_dir():
        for dirpath, _, filenames in os.walk(trash_root):
            for fname in filenames:
                fp = Path(dirpath) / fname
                try:
                    freed_bytes += fp.stat().st_size
                    removed_count += 1
                except OSError:
                    continue
        shutil.rmtree(trash_root, ignore_errors=True)

    batches = _load_trash_history()
    changed = False
    now_iso = datetime.now(timezone.utc).isoformat()
    for b in batches:
        if not b.get("restored") and not b.get("emptied"):
            try:
                if Path(b.get("root_path", "")).resolve() == root:
                    b["emptied"] = True
                    b["emptied_at"] = now_iso
                    changed = True
            except Exception:
                continue
    if changed:
        _save_trash_history(batches)

    mb_label = f"{freed_bytes / (1024 * 1024):.1f} MB" if freed_bytes >= 1024 * 1024 else f"{max(0, round(freed_bytes / 1024))} KB"
    return {
        "removed_count": removed_count,
        "freed_bytes": freed_bytes,
        "message": f"Đã dọn sạch thùng rác ảnh trùng ({removed_count} tệp · giải phóng {mb_label}).",
    }
