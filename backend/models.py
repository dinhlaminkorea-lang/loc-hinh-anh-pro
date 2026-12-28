"""Pydantic v2 data models for Lọc Hình Ảnh Pro v4.0."""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field


MediaType = Literal["image", "video"]
DateSource = Literal["exif", "video_meta", "file_mtime"]
SuggestionMode = Literal["smart", "date", "location", "content", "format"]
DateGranularity = Literal["month", "year", "event"]
OrganizeMode = Literal["move", "copy"]
DeviceBrand = Literal["sony", "iphone", "other"]
PairKind = Literal["raw_jpg", "live_photo"]
DupKind = Literal["exact", "near_dup"]
DupSensitivity = Literal["strict", "balanced", "broad"]
RuleField = Literal["keyword", "lens_contains", "device_contains", "category_equals", "city_equals", "ext_equals"]


class MediaItem(BaseModel):
    id: str
    filename: str
    path: str
    relative_path: str
    ext: str
    media_type: MediaType
    format_label: str
    size_bytes: int
    width: int = 0
    height: int = 0
    duration_seconds: Optional[float] = None
    codec: Optional[str] = None
    taken_at: str
    date_source: DateSource = "file_mtime"
    camera_make: str = ""
    camera_model: str = ""
    lens_model: str = ""
    device_brand: DeviceBrand = "other"
    device_display: str = ""
    gps_lat: Optional[float] = None
    gps_lon: Optional[float] = None
    location_name: str = ""
    city: str = ""
    country: str = ""
    content_category: str = "Đồ họa & Khác"
    content_confidence: float = 0.78
    ai_tags: list[str] = Field(default_factory=list)
    ai_reason: str = ""
    thumbnail_url: str
    media_url: str
    pair_group_id: Optional[str] = None
    pair_kind: Optional[PairKind] = None
    paired_filenames: list[str] = Field(default_factory=list)
    sidecar_path: Optional[str] = None
    review_needed: bool = False
    review_reason: str = ""
    # v2.1 Quality & perceptual dedup
    dhash: str = ""
    sharpness_score: Optional[float] = None
    brightness_mean: Optional[float] = None
    quality_flags: list[str] = Field(default_factory=list)
    dup_group_id: Optional[str] = None
    dup_kind: Optional[DupKind] = None
    dup_count: int = 0
    dup_keep_best: bool = True
    dup_hamming: int = 0
    dup_reason: str = ""
    dup_sha256_verified: bool = False
    matched_rule_label: str = ""
    # v3.2 Layer 2 AI Vision fields
    vision_analyzed: bool = False
    vision_caption: str = ""
    vision_tags: list[str] = Field(default_factory=list)
    vision_ocr: str = ""
    vision_model: str = ""
    vision_match_reason: str = ""
    # v4.0 Self-Learning Memory fields
    learned_target_folder: str = ""
    learned_reason: str = ""


class ScanSummary(BaseModel):
    total_files: int = 0
    image_count: int = 0
    video_count: int = 0
    total_size_bytes: int = 0
    format_counts: dict[str, int] = Field(default_factory=dict)
    location_counts: dict[str, int] = Field(default_factory=dict)
    category_counts: dict[str, int] = Field(default_factory=dict)
    geotagged_count: int = 0
    date_min: Optional[str] = None
    date_max: Optional[str] = None
    scan_duration_ms: int = 0
    cache_hits: int = 0
    sony_count: int = 0
    iphone_count: int = 0
    paired_group_count: int = 0
    review_needed_count: int = 0
    # v2.1 / v3.0 stats
    dup_group_count: int = 0
    dup_extra_count: int = 0
    dup_exact_count: int = 0
    dup_reclaimable_bytes: int = 0
    blurry_count: int = 0
    dark_count: int = 0
    vision_analyzed_count: int = 0
    learned_matched_count: int = 0


class ScanRequest(BaseModel):
    path: str
    recursive: bool = False
    dup_sensitivity: DupSensitivity = "balanced"


class ScanResult(BaseModel):
    scan_id: str
    root_path: str
    recursive: bool = False
    dup_sensitivity: DupSensitivity = "balanced"
    scanned_at: str
    items: list[MediaItem] = Field(default_factory=list)
    summary: ScanSummary = Field(default_factory=ScanSummary)


class ProposedFolder(BaseModel):
    id: str
    name: str
    original_name: str
    reason: str
    accent_color: str
    icon_key: str
    category_type: str
    file_ids: list[str] = Field(default_factory=list)
    item_count: int = 0
    total_size_bytes: int = 0
    preview_thumbs: list[str] = Field(default_factory=list)
    enabled: bool = True
    has_raw_and_jpg: bool = False
    is_ai_chat: bool = False


class SuggestRequest(BaseModel):
    scan_id: str
    mode: SuggestionMode = "smart"
    date_granularity: DateGranularity = "month"
    isolate_duplicates: bool = True


class SuggestionPlan(BaseModel):
    scan_id: str
    mode: SuggestionMode
    date_granularity: DateGranularity = "month"
    ai_summary: str
    folders: list[ProposedFolder] = Field(default_factory=list)
    total_assigned: int = 0
    unassigned_count: int = 0
    applied_rules_count: int = 0
    # v4.1 Strict Layer 2 Vision organize gate
    vision_required: bool = True
    vision_ready: bool = False
    vision_analyzed_count: int = 0
    vision_missing_count: int = 0
    vision_block_reason: str = ""


class OrganizeFolderSpec(BaseModel):
    id: str
    name: str
    file_ids: list[str] = Field(default_factory=list)


class OrganizeRequest(BaseModel):
    scan_id: str
    mode: OrganizeMode = "move"
    suggestion_mode: SuggestionMode = "smart"
    folders: list[OrganizeFolderSpec] = Field(default_factory=list)
    rename_template: str = ""
    split_raw_jpg: bool = False
    skip_existing_in_target: bool = False
    target_root: Optional[str] = None


class AuditRequest(BaseModel):
    scan_id: str
    mode: SuggestionMode = "smart"
    folders: list[OrganizeFolderSpec] = Field(default_factory=list)


class AuditReviewItem(BaseModel):
    file_id: str
    filename: str
    thumbnail_url: str
    current_folder_id: str
    current_folder_name: str
    reason: str
    confidence: float
    date_source: str
    city: str = ""
    pair_kind: Optional[str] = None
    suggested_alternatives: list[str] = Field(default_factory=list)


class AuditPairCheck(BaseModel):
    pair_group_id: str
    pair_kind: str
    filenames: list[str] = Field(default_factory=list)
    folder_names: list[str] = Field(default_factory=list)
    status: Literal["ok", "split_warning"] = "ok"


class AuditCollisionItem(BaseModel):
    file_id: str
    filename: str
    folder_name: str
    will_rename_to: str


class AuditReport(BaseModel):
    total_planned: int = 0
    confident_count: int = 0
    review_count: int = 0
    paired_groups_total: int = 0
    paired_groups_ok: int = 0
    paired_groups_split: int = 0
    collision_count: int = 0
    sidecar_count: int = 0
    dup_extra_count: int = 0
    blurry_count: int = 0
    review_items: list[AuditReviewItem] = Field(default_factory=list)
    pair_checks: list[AuditPairCheck] = Field(default_factory=list)
    collisions: list[AuditCollisionItem] = Field(default_factory=list)
    all_clear: bool = True


class VerificationReport(BaseModel):
    job_id: str
    checked_at: str
    total_records: int = 0
    verified_ok: int = 0
    missing_count: int = 0
    mismatch_count: int = 0
    sidecar_ok: int = 0
    sidecar_missing: int = 0
    pairs_total: int = 0
    pairs_intact: int = 0
    skipped_count: int = 0
    all_passed: bool = True
    issues: list[str] = Field(default_factory=list)


class MovedFileRecord(BaseModel):
    file_id: str
    filename: str
    final_filename: str
    src: str
    dst: str
    folder_name: str
    folder_id: str
    subfolder_rel: str = ""
    renamed: bool = False
    skipped_duplicate: bool = False
    size_bytes: int = 0
    fingerprint: str = ""
    verified: bool = False
    sidecar_src: Optional[str] = None
    sidecar_dst: Optional[str] = None
    pair_group_id: Optional[str] = None
    pair_kind: Optional[str] = None


class HistoryEntry(BaseModel):
    job_id: str
    created_at: str
    root_path: str
    target_root: Optional[str] = None
    mode: OrganizeMode
    suggestion_mode: str
    rename_template: str = ""
    split_raw_jpg: bool = False
    total_files: int
    folder_count: int
    renamed_count: int = 0
    skipped_count: int = 0
    folders_created: list[str] = Field(default_factory=list)
    folder_paths: dict[str, str] = Field(default_factory=dict)
    records: list[MovedFileRecord] = Field(default_factory=list)
    verification: Optional[VerificationReport] = None
    undone: bool = False
    undone_at: Optional[str] = None


class UndoRequest(BaseModel):
    job_id: Optional[str] = None


class RefileRequest(BaseModel):
    job_id: str
    file_id: str
    target_folder_name: str


class UserRule(BaseModel):
    id: str
    field: RuleField
    value: str
    target_folder: str
    label: str = ""
    enabled: bool = True
    created_at: str = ""


class CreateRuleRequest(BaseModel):
    field: RuleField
    value: str
    target_folder: str
    label: str = ""


class DuplicateCleanupRequest(BaseModel):
    scan_id: str
    file_ids: list[str] = Field(default_factory=list)
    action: Literal["quarantine", "permanent"] = "quarantine"
    confirm_permanent: bool = False


class RestoreTrashRequest(BaseModel):
    batch_id: Optional[str] = None


class EmptyTrashRequest(BaseModel):
    root_path: str
    confirm_permanent: bool = False


class CachePruneRequest(BaseModel):
    clear_all: bool = False
    max_mb: int = 400


class NLFilterRequest(BaseModel):
    scan_id: str
    query: str = ""
    criteria_override: Optional[dict] = None
    folder_name_override: Optional[str] = None


class NLCriteriaChip(BaseModel):
    id: str
    key: str
    value: str
    label: str


class NLFilterResponse(BaseModel):
    scan_id: str
    query: str
    understood: bool
    assistant_reply: str
    criteria: dict = Field(default_factory=dict)
    criteria_chips: list[NLCriteriaChip] = Field(default_factory=list)
    matched_count: int = 0
    file_ids: list[str] = Field(default_factory=list)
    proposed_folder: Optional[ProposedFolder] = None
    relaxed_hint: str = ""
    elapsed_ms: int = 0
    vision_used: bool = False
    vision_model: str = ""
    vision_inspected_count: int = 0
    vision_cached_hits: int = 0
    vision_truncated_count: int = 0
    match_reasons: dict[str, str] = Field(default_factory=dict)


class VisionConfigRequest(BaseModel):
    api_key: Optional[str] = None
    model: Optional[str] = None
    speed_profile: Optional[str] = None
    batch_size: Optional[int] = None
    concurrency: Optional[int] = None
    max_candidates: Optional[int] = None
    auto_vision_on_scan: Optional[bool] = None
    auto_vision_limit: Optional[int] = None
    clear_key: bool = False


class VisionIndexRequest(BaseModel):
    scan_id: str
    force: bool = False
    model: Optional[str] = None
    limit: Optional[int] = None
    job_id: Optional[str] = None


class VisionEstimateRequest(BaseModel):
    scan_id: str
    force: bool = False
    limit: Optional[int] = None
    model: Optional[str] = None


class VisionCancelRequest(BaseModel):
    job_id: Optional[str] = None


class VisionChatFilterRequest(BaseModel):
    scan_id: str
    query: str = ""
    criteria_override: Optional[dict] = None
    folder_name_override: Optional[str] = None
    model: Optional[str] = None
    use_vision: bool = True


class LearnFeedbackRequest(BaseModel):
    scan_id: str
    file_ids: list[str] = Field(default_factory=list)
    target_folder: str
    target_category: str = ""


class RevealPathRequest(BaseModel):
    path: str


class PinFolderRequest(BaseModel):
    path: str


class WorkflowProfileRequest(BaseModel):
    name: str
    op_mode: str = "move"
    strategy_mode: str = "smart"
    isolate_duplicates: bool = True
    split_raw_jpg: bool = False
    skip_existing: bool = False
    rename_template: str = ""
    dup_sensitivity: str = "balanced"


class ExplorerMenuToggleRequest(BaseModel):
    enabled: bool


class UpdatePrefsRequest(BaseModel):
    enabled: bool


class DesktopActivateRequest(BaseModel):
    token: str
    open_path: str = ""

