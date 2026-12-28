"""FastAPI server and desktop launcher for Lọc Hình Ảnh Pro v4.4."""

from __future__ import annotations

import argparse
import hmac
import os
import platform
import string
import subprocess
import threading
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Callable, Optional

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from backend.ai_classifier import build_audit_report, build_suggestion_plan
from backend.app_paths import configure_utf8_stdio, get_frontend_dir, is_frozen
from backend.desktop_prefs import (
    check_github_update,
    delete_custom_profile,
    get_explorer_context_menu_status,
    get_recent_and_pinned_folders,
    list_workflow_profiles,
    record_recent_folder,
    save_custom_profile,
    set_explorer_context_menu,
    set_update_check_enabled,
    toggle_pin_folder,
)
from backend.dup_cleaner import (
    build_duplicate_groups_payload,
    cleanup_duplicates,
    empty_trash,
    restore_trash_batch,
)
from backend.learning_memory import (
    apply_learned_memory_to_items,
    clear_learning_entries,
    count_learning_entries,
    delete_learning_entry,
    list_learning_entries,
    record_correction,
)
from backend.models import (
    AuditRequest,
    CachePruneRequest,
    CreateRuleRequest,
    DesktopActivateRequest,
    DuplicateCleanupRequest,
    EmptyTrashRequest,
    ExplorerMenuToggleRequest,
    LearnFeedbackRequest,
    NLFilterRequest,
    OrganizeRequest,
    PinFolderRequest,
    RefileRequest,
    RestoreTrashRequest,
    RevealPathRequest,
    ScanRequest,
    SuggestRequest,
    UndoRequest,
    UpdatePrefsRequest,
    VisionCancelRequest,
    VisionChatFilterRequest,
    VisionConfigRequest,
    VisionEstimateRequest,
    VisionIndexRequest,
    WorkflowProfileRequest,
)
from backend.nl_filter import run_nl_filter
from backend.vision_ai import (
    cancel_vision_job,
    check_vision_organize_gate,
    clear_vision_cache_all,
    estimate_vision_index,
    get_vision_status,
    index_scan_vision_stream,
    run_vision_chat_filter_stream,
    save_vision_config,
    test_vision_connection,
)
from backend.organizer import (
    load_history,
    organize_stream,
    refile_single_item,
    undo_job,
    verify_saved_job,
)
from backend.reporter import build_csv_report, build_html_report
from backend.rules_store import add_rule, delete_rule, load_rules, toggle_rule
from backend.sample_generator import DEMO_MEDIA_DIR, ensure_demo_media
from backend.scanner import (
    FILE_INDEX,
    IMAGE_EXTS,
    SCANS,
    THUMB_INDEX,
    VIDEO_EXTS,
    get_cache_stats,
    is_safe_workspace_path,
    prune_thumbnail_cache,
    recompute_scan_summary,
    scan_directory,
    scan_directory_stream,
)

BASE_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = get_frontend_dir()

# Runtime hooks populated by desktop_app.py when running in Single-Instance Desktop mode
DESKTOP_ACTIVATION_HOOK: Optional[Callable[[str], None]] = None
DESKTOP_INSTANCE_TOKEN: str = ""
INITIAL_OPEN_PATH: str = ""


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_demo_media(force_reset=False)
    yield


app = FastAPI(title="Lọc Hình Ảnh Pro", version="4.4.1", lifespan=lifespan)


def _count_direct_media(folder: Path) -> int:
    count = 0
    try:
        for entry in folder.iterdir():
            if entry.is_file() and not entry.name.startswith("."):
                ext = entry.suffix.lower()
                if ext in IMAGE_EXTS or ext in VIDEO_EXTS:
                    count += 1
                    if count >= 999:
                        return count
    except OSError:
        return 0
    return count


def _discover_drives() -> list[dict]:
    drives: list[dict] = []
    demo_path = DEMO_MEDIA_DIR.resolve()
    if demo_path.exists():
        drives.append(
            {
                "label": "Thư mục Demo (Sony & iPhone · 33 tệp)",
                "path": str(demo_path),
                "kind": "demo",
                "is_demo": True,
                "media_count": _count_direct_media(demo_path),
            }
        )

    home = Path.home().resolve()
    if home.exists():
        drives.append(
            {
                "label": f"Thư mục cá nhân ({home.name})",
                "path": str(home),
                "kind": "home",
                "is_demo": False,
                "media_count": _count_direct_media(home),
            }
        )
        for sub_name, vn_label in [
            ("Pictures", "Hình ảnh (Pictures)"),
            ("Downloads", "Tải xuống (Downloads)"),
            ("Desktop", "Màn hình nền (Desktop)"),
            ("Videos", "Video (Videos)"),
            ("Movies", "Phim (Movies)"),
        ]:
            sub = home / sub_name
            if sub.exists() and sub.is_dir():
                drives.append(
                    {
                        "label": vn_label,
                        "path": str(sub),
                        "kind": "shortcut",
                        "is_demo": False,
                        "media_count": _count_direct_media(sub),
                    }
                )

    sys_name = platform.system()
    if sys_name == "Windows":
        for letter in string.ascii_uppercase:
            p = Path(f"{letter}:\\")
            if p.exists():
                drives.append(
                    {
                        "label": f"Ổ đĩa ({letter}:)",
                        "path": str(p),
                        "kind": "drive",
                        "is_demo": False,
                        "media_count": _count_direct_media(p),
                    }
                )
    else:
        for mount_root in (Path("/Volumes"), Path("/media"), Path("/mnt")):
            if mount_root.exists() and mount_root.is_dir():
                try:
                    for entry in sorted(mount_root.iterdir()):
                        if entry.is_dir() and not entry.name.startswith("."):
                            drives.append(
                                {
                                    "label": f"Ổ đĩa {entry.name}",
                                    "path": str(entry),
                                    "kind": "drive",
                                    "is_demo": False,
                                    "media_count": _count_direct_media(entry),
                                }
                            )
                except OSError:
                    pass

    return drives


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "version": "4.4.1",
        "app": "Lọc Hình Ảnh Pro",
        "desktop_mode": os.environ.get("LOC_HINH_ANH_DESKTOP") == "1",
        "frozen": is_frozen(),
        "platform": platform.system(),
        "demo_path": str(DEMO_MEDIA_DIR.resolve()),
        "demo_ready": DEMO_MEDIA_DIR.exists() and any(DEMO_MEDIA_DIR.iterdir()),
    }


@app.get("/api/fs/drives")
def fs_drives() -> dict:
    global INITIAL_OPEN_PATH
    ensure_demo_media(force_reset=False)
    recent_folders, pinned_folders = get_recent_and_pinned_folders()
    init_path = ""
    if INITIAL_OPEN_PATH:
        try:
            cand = Path(INITIAL_OPEN_PATH).expanduser().resolve()
            if cand.exists() and cand.is_dir() and is_safe_workspace_path(cand):
                init_path = str(cand)
        except Exception:
            pass
        INITIAL_OPEN_PATH = ""
    return {
        "drives": _discover_drives(),
        "recent_folders": recent_folders,
        "pinned_folders": pinned_folders,
        "initial_path": init_path,
        "default_path": str(DEMO_MEDIA_DIR.resolve()),
    }


@app.get("/api/fs/list")
def fs_list(path: str = Query(..., description="Đường dẫn thư mục cần duyệt")) -> dict:
    target = Path(path).expanduser().resolve()
    if not target.exists() or not target.is_dir():
        raise HTTPException(status_code=404, detail="Thư mục không tồn tại.")

    parent_path: Optional[str] = None
    if target.parent != target and is_safe_workspace_path(target.parent):
        parent_path = str(target.parent)

    subdirs: list[dict] = []
    try:
        for entry in sorted(target.iterdir(), key=lambda p: p.name.lower()):
            if not entry.is_dir() or entry.name.startswith("."):
                continue
            if not is_safe_workspace_path(entry):
                continue
            subdirs.append(
                {
                    "name": entry.name,
                    "path": str(entry),
                    "media_count": _count_direct_media(entry),
                }
            )
    except PermissionError:
        raise HTTPException(status_code=403, detail="Không có quyền truy cập thư mục này.")

    return {
        "path": str(target),
        "parent": parent_path,
        "media_count": _count_direct_media(target),
        "is_safe": is_safe_workspace_path(target),
        "folders": subdirs,
    }


@app.post("/api/fs/reveal")
def fs_reveal(req: RevealPathRequest, request: Request) -> dict:
    client_host = request.client.host if request.client else None
    if client_host not in (None, "127.0.0.1", "::1", "localhost", "testclient"):
        raise HTTPException(status_code=403, detail="Chỉ hỗ trợ mở Explorer trên máy cục bộ.")
    raw = (req.path or "").strip()
    if not raw:
        raise HTTPException(status_code=400, detail="Thiếu đường dẫn cần mở.")
    target = Path(raw).expanduser().resolve()
    if not target.exists():
        raise HTTPException(status_code=404, detail="Đường dẫn không tồn tại.")
    if not is_safe_workspace_path(target):
        raise HTTPException(status_code=403, detail="Thư mục hệ thống được bảo vệ.")
    folder = target.parent if target.is_file() else target
    if os.environ.get("LOC_HINH_ANH_NO_OPEN") == "1":
        return {"ok": True, "path": str(folder), "simulated": True}
    try:
        sys_name = platform.system()
        if sys_name == "Windows":
            os.startfile(str(folder))  # type: ignore[attr-defined]
        elif sys_name == "Darwin":
            subprocess.Popen(["open", str(folder)])
        else:
            subprocess.Popen(["xdg-open", str(folder)])
        return {"ok": True, "path": str(folder)}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Không thể mở trình quản lý tệp: {exc}")


@app.post("/api/demo/reset")
def reset_demo() -> dict:
    demo_dir = ensure_demo_media(force_reset=True)
    result = scan_directory(str(demo_dir), recursive=False)
    return {
        "message": f"Đã khôi phục thư mục Demo gồm {result.summary.total_files} tệp (Sony ARW/XML, iPhone HEIC Live Photo, Burst, bản sao SHA-256).",
        "path": str(demo_dir),
        "scan": result.model_dump(mode="json"),
    }


@app.post("/api/scan")
def api_scan(req: ScanRequest) -> dict:
    try:
        result = scan_directory(req.path, recursive=req.recursive, dup_sensitivity=req.dup_sensitivity)
        record_recent_folder(result.root_path, demo_dir=DEMO_MEDIA_DIR)
        return result.model_dump(mode="json")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except PermissionError:
        raise HTTPException(status_code=403, detail="Không có quyền đọc thư mục này.")


@app.post("/api/scan/stream")
def api_scan_stream(req: ScanRequest) -> StreamingResponse:
    def _gen():
        for chunk in scan_directory_stream(req.path, recursive=req.recursive, dup_sensitivity=req.dup_sensitivity):
            if '"type": "result"' in chunk:
                record_recent_folder(req.path, demo_dir=DEMO_MEDIA_DIR)
            yield chunk

    return StreamingResponse(
        _gen(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/thumbnail/{file_id}")
def get_thumbnail(file_id: str) -> FileResponse:
    thumb = THUMB_INDEX.get(file_id)
    if not thumb or not thumb.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy ảnh thu nhỏ.")
    return FileResponse(thumb, media_type="image/jpeg")


@app.get("/api/media/{file_id}")
def get_media(file_id: str) -> FileResponse:
    path = FILE_INDEX.get(file_id)
    if not path or not path.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp media.")
    ext = path.suffix.lower()
    if ext in {".arw", ".dng", ".cr2", ".nef", ".raw", ".heic", ".heif"}:
        thumb = THUMB_INDEX.get(file_id)
        if thumb and thumb.exists():
            return FileResponse(thumb, media_type="image/jpeg")
    mime_map = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".gif": "image/gif",
        ".bmp": "image/bmp",
        ".svg": "image/svg+xml",
        ".mp4": "video/mp4",
        ".m4v": "video/mp4",
        ".mov": "video/quicktime",
        ".webm": "video/webm",
        ".mkv": "video/x-matroska",
        ".avi": "video/x-msvideo",
    }
    return FileResponse(path, media_type=mime_map.get(ext, "application/octet-stream"))


@app.post("/api/suggest")
def api_suggest(req: SuggestRequest) -> dict:
    scan_result = SCANS.get(req.scan_id)
    if not scan_result:
        raise HTTPException(status_code=404, detail="Phiên quét không tồn tại hoặc đã hết hạn.")
    plan = build_suggestion_plan(
        scan_result,
        mode=req.mode,
        date_granularity=req.date_granularity,
        isolate_duplicates=req.isolate_duplicates,
    )
    ok, reason, analyzed_n, missing_n = check_vision_organize_gate(scan_result)
    plan.vision_required = True
    plan.vision_ready = ok
    plan.vision_analyzed_count = analyzed_n
    plan.vision_missing_count = missing_n
    plan.vision_block_reason = reason
    return plan.model_dump(mode="json")


@app.post("/api/chat-filter")
def api_chat_filter(req: NLFilterRequest) -> dict:
    scan_result = SCANS.get(req.scan_id)
    if not scan_result:
        raise HTTPException(status_code=404, detail="Phiên quét không tồn tại hoặc đã hết hạn.")
    if not get_vision_status()["configured"]:
        raise HTTPException(
            status_code=400,
            detail="Chỉ cho phép lọc ảnh khi đã bật AI Lớp 2 (Gemini Vision). Hãy gắn Gemini API Key trước.",
        )
    resp = run_nl_filter(
        scan_result,
        query=req.query,
        criteria_override=req.criteria_override,
        folder_name_override=req.folder_name_override,
    )
    return resp.model_dump(mode="json")


@app.get("/api/vision/status")
def api_vision_status() -> dict:
    return get_vision_status()


@app.post("/api/vision/config")
def api_vision_config(req: VisionConfigRequest) -> dict:
    try:
        return save_vision_config(
            api_key=req.api_key,
            model=req.model,
            speed_profile=req.speed_profile,
            batch_size=req.batch_size,
            concurrency=req.concurrency,
            max_candidates=req.max_candidates,
            auto_vision_on_scan=req.auto_vision_on_scan,
            auto_vision_limit=req.auto_vision_limit,
            clear_key=req.clear_key,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/vision/test")
def api_vision_test() -> dict:
    return test_vision_connection()


@app.post("/api/vision/cache/clear")
def api_vision_cache_clear() -> dict:
    return clear_vision_cache_all()


@app.post("/api/vision/estimate")
def api_vision_estimate(req: VisionEstimateRequest) -> dict:
    scan_result = SCANS.get(req.scan_id)
    if not scan_result:
        raise HTTPException(status_code=404, detail="Phiên quét không tồn tại hoặc đã hết hạn.")
    return estimate_vision_index(scan_result, force=req.force, limit=req.limit, model_override=req.model)


@app.post("/api/vision/cancel")
def api_vision_cancel(req: VisionCancelRequest) -> dict:
    return cancel_vision_job(req.job_id)


@app.post("/api/vision/index/stream")
def api_vision_index_stream(req: VisionIndexRequest) -> StreamingResponse:
    scan_result = SCANS.get(req.scan_id)
    if not scan_result:
        raise HTTPException(status_code=404, detail="Phiên quét không tồn tại hoặc đã hết hạn.")
    return StreamingResponse(
        index_scan_vision_stream(
            scan_result,
            force=req.force,
            model_override=req.model,
            limit=req.limit,
            job_id=req.job_id,
        ),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/api/fs/pin")
def api_fs_pin(req: PinFolderRequest) -> dict:
    target = Path((req.path or "").strip()).expanduser().resolve()
    if not is_safe_workspace_path(target):
        raise HTTPException(status_code=403, detail="Thư mục hệ thống được bảo vệ.")
    try:
        return toggle_pin_folder(str(target))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/profiles")
def api_profiles_list() -> dict:
    return {"profiles": list_workflow_profiles()}


@app.post("/api/profiles")
def api_profiles_create(req: WorkflowProfileRequest) -> dict:
    try:
        profile = save_custom_profile(req.name, req.model_dump())
        return {"profile": profile, "profiles": list_workflow_profiles()}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.delete("/api/profiles/{profile_id}")
def api_profiles_delete(profile_id: str) -> dict:
    ok = delete_custom_profile(profile_id)
    return {"deleted": ok, "profiles": list_workflow_profiles()}


@app.get("/api/update/check")
def api_update_check(force: bool = Query(default=False)) -> dict:
    return check_github_update(force=force)


@app.post("/api/update/prefs")
def api_update_prefs(req: UpdatePrefsRequest) -> dict:
    return set_update_check_enabled(req.enabled)


@app.get("/api/desktop/explorer-menu")
def api_explorer_menu_status() -> dict:
    return get_explorer_context_menu_status()


@app.post("/api/desktop/explorer-menu")
def api_explorer_menu_toggle(req: ExplorerMenuToggleRequest, request: Request) -> dict:
    client_host = request.client.host if request.client else None
    if client_host not in (None, "127.0.0.1", "::1", "localhost", "testclient"):
        raise HTTPException(status_code=403, detail="Chỉ hỗ trợ trên máy cục bộ.")
    return set_explorer_context_menu(req.enabled)


@app.post("/api/desktop/activate")
def api_desktop_activate(req: DesktopActivateRequest, request: Request) -> dict:
    client_host = request.client.host if request.client else None
    if client_host not in (None, "127.0.0.1", "::1", "localhost", "testclient"):
        raise HTTPException(status_code=403, detail="Chỉ nhận yêu cầu từ máy cục bộ.")
    if not DESKTOP_INSTANCE_TOKEN or not hmac.compare_digest(req.token or "", DESKTOP_INSTANCE_TOKEN):
        raise HTTPException(status_code=403, detail="Token phiên Desktop không hợp lệ.")
    open_path = (req.open_path or "").strip()
    if DESKTOP_ACTIVATION_HOOK is not None:
        try:
            DESKTOP_ACTIVATION_HOOK(open_path)
        except Exception:
            pass
    return {"ok": True, "open_path": open_path}


@app.get("/api/learning/memory")
def api_learning_memory() -> dict:
    return {"count": count_learning_entries(), "items": list_learning_entries()}


@app.post("/api/learning/feedback")
def api_learning_feedback(req: LearnFeedbackRequest) -> dict:
    scan_result = SCANS.get(req.scan_id)
    if not scan_result:
        raise HTTPException(status_code=404, detail="Phiên quét không tồn tại hoặc đã hết hạn.")
    wanted = set(req.file_ids or [])
    matched_items = [it for it in scan_result.items if it.id in wanted]
    if not matched_items:
        raise HTTPException(status_code=400, detail="Không tìm thấy ảnh/video nào để dạy AI.")
    try:
        learned = 0
        for it in matched_items:
            record_correction(it, req.target_folder, req.target_category)
            learned += 1
        apply_learned_memory_to_items(scan_result.items)
        recompute_scan_summary(scan_result)
        return {
            "learned_count": learned,
            "total_memory": count_learning_entries(),
            "scan": scan_result.model_dump(mode="json"),
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.delete("/api/learning/memory/{entry_id}")
def api_learning_delete(entry_id: str) -> dict:
    ok = delete_learning_entry(entry_id)
    return {"deleted": ok, "count": count_learning_entries()}


@app.post("/api/learning/memory/clear")
def api_learning_clear() -> dict:
    removed = clear_learning_entries()
    return {"removed": removed, "count": 0}


@app.post("/api/chat-filter/vision/stream")
def api_chat_filter_vision_stream(req: VisionChatFilterRequest) -> StreamingResponse:
    scan_result = SCANS.get(req.scan_id)
    if not scan_result:
        raise HTTPException(status_code=404, detail="Phiên quét không tồn tại hoặc đã hết hạn.")
    if not get_vision_status()["configured"]:
        import json as _json

        def _blocked_stream():
            yield _json.dumps(
                {
                    "type": "error",
                    "code": "vision_required",
                    "message": "Chưa bật AI Lớp 2 (chưa gắn Gemini API Key). Hãy gắn khóa trước khi lọc ảnh.",
                },
                ensure_ascii=False,
            ) + "\n"

        return StreamingResponse(
            _blocked_stream(),
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    return StreamingResponse(
        run_vision_chat_filter_stream(
            scan_result,
            query=req.query,
            criteria_override=req.criteria_override,
            folder_name_override=req.folder_name_override,
            model_override=req.model,
            use_vision=True,
        ),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/api/audit")
def api_audit(req: AuditRequest) -> dict:
    scan_result = SCANS.get(req.scan_id)
    if not scan_result:
        raise HTTPException(status_code=404, detail="Phiên quét không tồn tại.")
    report = build_audit_report(scan_result, req.folders, mode=req.mode)
    return report.model_dump(mode="json")


@app.post("/api/organize/stream")
def api_organize_stream(req: OrganizeRequest) -> StreamingResponse:
    scan_result = SCANS.get(req.scan_id)
    if not scan_result:
        raise HTTPException(status_code=404, detail="Phiên quét không tồn tại.")
    if not req.folders:
        raise HTTPException(status_code=400, detail="Chưa có thư mục đích nào được chọn.")
    ok, reason, _an, _mn = check_vision_organize_gate(scan_result, req.folders)
    if not ok:
        raise HTTPException(status_code=400, detail=reason)
    return StreamingResponse(
        organize_stream(scan_result, req),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/verify/{job_id}")
def api_verify(job_id: str) -> dict:
    try:
        report = verify_saved_job(job_id)
        return report.model_dump(mode="json")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/refile")
def api_refile(req: RefileRequest) -> dict:
    try:
        return refile_single_item(req.job_id, req.file_id, req.target_folder_name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/export/{job_id}")
def api_export(job_id: str, format: str = Query("csv", pattern="^(csv|html)$")) -> Response:
    history = load_history()
    entry = next((e for e in history if e.job_id == job_id), None)
    if entry is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên phân loại để xuất báo cáo.")
    if format == "html":
        html_doc = build_html_report(entry)
        return HTMLResponse(
            content=html_doc,
            headers={"Content-Disposition": f'attachment; filename="nhat-ky-{job_id}.html"'},
        )
    csv_bytes = build_csv_report(entry)
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="nhat-ky-{job_id}.csv"'},
    )


@app.get("/api/rules")
def api_get_rules() -> dict:
    return {"rules": [r.model_dump(mode="json") for r in load_rules()]}


@app.post("/api/rules")
def api_create_rule(req: CreateRuleRequest) -> dict:
    try:
        rule = add_rule(req.field, req.value, req.target_folder, req.label)
        return {"rule": rule.model_dump(mode="json"), "rules": [r.model_dump(mode="json") for r in load_rules()]}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/rules/toggle/{rule_id}")
def api_toggle_rule(rule_id: str) -> dict:
    rule = toggle_rule(rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy quy tắc.")
    return {"rule": rule.model_dump(mode="json"), "rules": [r.model_dump(mode="json") for r in load_rules()]}


@app.delete("/api/rules/{rule_id}")
def api_delete_rule(rule_id: str) -> dict:
    deleted = delete_rule(rule_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Không tìm thấy quy tắc.")
    return {"deleted": True, "rules": [r.model_dump(mode="json") for r in load_rules()]}


@app.get("/api/duplicates/{scan_id}")
def api_get_duplicates(scan_id: str) -> dict:
    scan_result = SCANS.get(scan_id)
    if not scan_result:
        raise HTTPException(status_code=404, detail="Phiên quét không tồn tại hoặc đã hết hạn.")
    return build_duplicate_groups_payload(scan_result)


@app.post("/api/duplicates/cleanup")
def api_cleanup_duplicates(req: DuplicateCleanupRequest) -> dict:
    scan_result = SCANS.get(req.scan_id)
    if not scan_result:
        raise HTTPException(status_code=404, detail="Phiên quét không tồn tại hoặc đã hết hạn.")
    try:
        return cleanup_duplicates(
            scan_result,
            req.file_ids,
            action=req.action,
            confirm_permanent=req.confirm_permanent,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/duplicates/restore")
def api_restore_trash(req: RestoreTrashRequest) -> dict:
    try:
        return restore_trash_batch(req.batch_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/duplicates/empty-trash")
def api_empty_trash(req: EmptyTrashRequest) -> dict:
    try:
        return empty_trash(req.root_path, confirm_permanent=req.confirm_permanent)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/cache/stats")
def api_cache_stats() -> dict:
    return get_cache_stats()


@app.post("/api/cache/prune")
def api_cache_prune(req: CachePruneRequest) -> dict:
    max_bytes = max(10, req.max_mb) * 1024 * 1024
    res = prune_thumbnail_cache(max_bytes=max_bytes, clear_all=req.clear_all)
    res["stats"] = get_cache_stats()
    return res


@app.get("/api/history")
def api_history() -> dict:
    entries = load_history()
    active_job = next((e for e in entries if not e.undone), None)
    return {
        "entries": [e.model_dump(mode="json") for e in entries],
        "can_undo": active_job is not None,
        "latest_active_job": active_job.model_dump(mode="json") if active_job else None,
    }


@app.post("/api/undo")
def api_undo(req: UndoRequest) -> dict:
    try:
        return undo_job(req.job_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/folder-contents")
def api_folder_contents(path: str = Query(..., description="Đường dẫn thư mục con")) -> dict:
    folder = Path(path).expanduser().resolve()
    if not folder.exists() or not folder.is_dir():
        raise HTTPException(status_code=404, detail="Thư mục đích không tồn tại.")
    if not is_safe_workspace_path(folder):
        raise HTTPException(status_code=403, detail="Đường dẫn bị giới hạn.")

    files: list[dict] = []
    reverse_index = {str(p.resolve()): fid for fid, p in FILE_INDEX.items()}
    # Walk inside folder so 2-level RAW/JPG/VIDEO subfolders are shown cleanly too
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames[:] = [d for d in sorted(dirnames) if not d.startswith(".")]
        for fname in sorted(filenames, key=lambda n: n.lower()):
            if fname.startswith("."):
                continue
            entry = Path(dirpath) / fname
            ext = entry.suffix.lower()
            if ext not in IMAGE_EXTS and ext not in VIDEO_EXTS:
                continue
            stat = entry.stat()
            fid = reverse_index.get(str(entry.resolve()))
            try:
                rel = str(entry.relative_to(folder))
            except ValueError:
                rel = entry.name
            sub_label = str(Path(rel).parent) if str(Path(rel).parent) != "." else ""
            files.append(
                {
                    "file_id": fid,
                    "filename": entry.name,
                    "relative_name": rel,
                    "subfolder": sub_label,
                    "path": str(entry),
                    "ext": ext.lstrip(".").upper(),
                    "media_type": "video" if ext in VIDEO_EXTS else "image",
                    "size_bytes": stat.st_size,
                    "thumbnail_url": f"/api/thumbnail/{fid}" if fid else None,
                    "media_url": f"/api/media/{fid}" if fid else None,
                }
            )

    return {
        "path": str(folder),
        "name": folder.name,
        "count": len(files),
        "files": files,
    }


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(
        FRONTEND_DIR / "index.html",
        media_type="text/html",
        headers={"Cache-Control": "no-store"},
    )


app.mount("/css", StaticFiles(directory=str(FRONTEND_DIR / "css")), name="css")
app.mount("/js", StaticFiles(directory=str(FRONTEND_DIR / "js")), name="js")


def main() -> None:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Lọc Hình Ảnh Pro")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open-browser", action="store_true")
    args = parser.parse_args()

    ensure_demo_media(force_reset=False)

    if args.open_browser:
        url = f"http://127.0.0.1:{args.port}"
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()

    import uvicorn

    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
