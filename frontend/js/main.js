/**
 * Main UI controller for Lọc Hình Ảnh Pro v4.0 Studio (AI Tự Học & Vision)
 * Integrates: Always-on Gemini Vision (with 3-frame video storyboards), Self-Learning Memory ('AI tự học'),
 * GPU WAAPI flying animations (perf modes, tangent banking, ripples, mosaic fan),
 * Multi-Facet Filter Drawer & 7 Sort Orders, Side-by-Side Duplicate Cleanup & _Trash_TrungLap Advisor,
 * Dark/Light Lightroom theme, opt-in SoundFX, Grid/Timeline/GPS-Map views, Drag & Drop + Multi-select,
 * Smart Rename, 2-level RAW/JPG split, Backup/Merge SHA-256 skip, User Rules, and CSV/HTML Export.
 */

function escapeHtml(text) {
  return String(text ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function formatBytes(bytes) {
  if (!bytes || bytes <= 0) return "0 KB";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

function formatShortDate(iso) {
  if (!iso) return "--/--";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 10);
  return `${String(d.getDate()).padStart(2, "0")}/${String(d.getMonth() + 1).padStart(2, "0")}/${String(d.getFullYear()).slice(2)}`;
}

function formatFullDateTime(iso) {
  if (!iso) return "Không rõ";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("vi-VN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatDuration(sec) {
  if (sec === null || sec === undefined || Number.isNaN(sec)) return "";
  const s = Math.max(0, Math.round(sec));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

function getShortCategoryLabel(cat) {
  const map = {
    "Ảnh chụp màn hình": "Màn hình",
    "Tài liệu & Hóa đơn": "Hóa đơn",
    "Đồ ăn & Ẩm thực": "Ẩm thực",
    "Chân dung & Con người": "Chân dung",
    "Phong cảnh & Du lịch": "Phong cảnh",
    "Đồ họa & Khác": "Đồ họa",
    Video: "Video",
  };
  return map[cat] || cat;
}

function getFolderIconSvg(iconKey) {
  const icons = {
    copy: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>`,
    bookmark: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/></svg>`,
    "alert-triangle": `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>`,
    "map-pin": `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"/><circle cx="12" cy="10" r="3"/></svg>`,
    monitor: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="3" width="20" height="14" rx="2"/><line x1="8" y1="21" x2="16" y2="21"/><line x1="12" y1="17" x2="12" y2="21"/></svg>`,
    "file-text": `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/></svg>`,
    utensils: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 2v7c0 1.1.9 2 2 2h4a2 2 0 0 0 2-2V2"/><path d="M7 2v20"/><path d="M21 15V2v0a5 5 0 0 0-5 5v6c0 1.1.9 2 2 2h3zm0 0v7"/></svg>`,
    user: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>`,
    film: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="2" width="20" height="20" rx="2.18"/><line x1="7" y1="2" x2="7" y2="22"/><line x1="17" y1="2" x2="17" y2="22"/><line x1="2" y1="12" x2="22" y2="12"/></svg>`,
    camera: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/></svg>`,
    sparkles: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l1.9 5.8a2 2 0 0 0 1.3 1.3L21 12l-5.8 1.9a2 2 0 0 0-1.3 1.3L12 21l-1.9-5.8a2 2 0 0 0-1.3-1.3L3 12l5.8-1.9a2 2 0 0 0 1.3-1.3L12 3z"/></svg>`,
    mountain: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m8 3 4 8 5-5 5 15H2L8 3z"/></svg>`,
    calendar: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg>`,
    layers: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/></svg>`,
  };
  return (
    icons[iconKey] ||
    `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>`
  );
}

const RING_CIRCUMFERENCE = 2 * Math.PI * 82;
const PAGE_SIZE = 80;

const state = {
  currentPath: "",
  recursive: false,
  opMode: "move",
  strategyMode: "smart",
  dateGranularity: "month",
  mediaFilter: "all",
  sortBy: "newest",
  advFiltersOpen: false,
  advFilters: {
    formats: new Set(),
    device: "",
    lens: "",
    city: "",
    sizeBracket: "",
    orientation: "",
    datePreset: "",
    dateFrom: "",
    dateTo: "",
    flags: new Set(),
  },
  viewMode: "grid", // "grid" | "timeline" | "map"
  searchQuery: "",
  scan: null,
  plan: null,
  fileToFolder: {},
  selectedIds: new Set(),
  dragIds: [],
  isScanning: false,
  isSorting: false,
  isSortedDone: false,
  receivedByFolder: {},
  createdFolderPaths: {},
  latestUndoJob: null,
  latestVerification: null,
  inspectedItemId: null,
  renderedCount: 0,
  filteredCache: [],
  rules: [],
  dedupPayload: null,
  dedupSelectedIds: new Set(),
  dedupPermArmed: false,
  emptyTrashArmed: false,
  trashStatus: { file_count: 0, total_bytes: 0, can_restore: false },
  aiChat: {
    active: false,
    query: "",
    criteria: null,
    chips: [],
    matchedIds: null,
    folderId: null,
    onlyThisFolder: true,
    previousPlanSnapshot: null,
    relaxedHint: "",
    assistantReply: "",
    elapsedMs: 0,
    matchReasons: {},
  },
  vision: {
    status: null,
    enabled: false,
    busy: false,
    activeJobId: null,
  },
  learning: {
    count: 0,
    items: [],
  },
  profiles: [],
  updateInfo: null,
  pendingEstimate: null,
  lastMovedFolderByFile: {},
  peekCurrentPath: "",
  desktop: {
    active: false,
    platform: "",
    frozen: false,
    bridgeReady: false,
  },
  proOptions: {
    isolateDuplicates: localStorage.getItem("lhap_isolate_dup") !== "0",
    splitRawJpg: localStorage.getItem("lhap_split_raw") === "1",
    skipExisting: localStorage.getItem("lhap_skip_existing") === "1",
    targetRoot: localStorage.getItem("lhap_target_root") || "",
    renameTemplate: localStorage.getItem("lhap_rename_tpl") || "",
    dupSensitivity: localStorage.getItem("lhap_dup_sens") || "balanced",
    animMode: localStorage.getItem("lhap_anim_mode") || "auto",
  },
};

const els = {
  currentFolderName: document.getElementById("current-folder-name"),
  statTotal: document.getElementById("stat-total"),
  statImages: document.getElementById("stat-images"),
  statVideos: document.getElementById("stat-videos"),
  statSize: document.getElementById("stat-size"),
  btnOpenFolder: document.getElementById("btn-open-folder"),
  btnProOptions: document.getElementById("btn-pro-options"),
  btnSoundToggle: document.getElementById("btn-sound-toggle"),
  soundIcon: document.getElementById("sound-icon"),
  btnThemeToggle: document.getElementById("btn-theme-toggle"),
  themeIcon: document.getElementById("theme-icon"),
  btnRescan: document.getElementById("btn-rescan"),
  btnUndo: document.getElementById("btn-undo"),
  undoBadge: document.getElementById("undo-badge"),
  modeMove: document.getElementById("mode-move"),
  modeCopy: document.getElementById("mode-copy"),
  granularityBar: document.getElementById("date-granularity-bar"),
  proStatusChip: document.getElementById("pro-status-chip"),
  aiSummaryText: document.getElementById("ai-summary-text"),
  btnOpenDedup: document.getElementById("btn-open-dedup"),
  dedupCtaMeta: document.getElementById("dedup-cta-meta"),
  scanSpeedChip: document.getElementById("scan-speed-chip"),
  formatChips: document.getElementById("format-chips"),
  sourceCountBadge: document.getElementById("source-count-badge"),
  selectionCountBadge: document.getElementById("selection-count-badge"),
  folderCountBadge: document.getElementById("folder-count-badge"),
  mediaSort: document.getElementById("media-sort"),
  btnAdvFilter: document.getElementById("btn-adv-filter"),
  advFilterBadge: document.getElementById("adv-filter-badge"),
  activeFiltersBar: document.getElementById("active-filters-bar"),
  activeFiltersChips: document.getElementById("active-filters-chips"),
  btnClearAdvFilters: document.getElementById("btn-clear-adv-filters"),
  advFilterDrawer: document.getElementById("adv-filter-drawer"),
  btnAfReset: document.getElementById("btn-af-reset"),
  afFormatsWrap: document.getElementById("af-formats-wrap"),
  afDevice: document.getElementById("af-device"),
  afLens: document.getElementById("af-lens"),
  afCity: document.getElementById("af-city"),
  afSize: document.getElementById("af-size"),
  afOrient: document.getElementById("af-orient"),
  afDatePreset: document.getElementById("af-date-preset"),
  afDateFrom: document.getElementById("af-date-from"),
  afDateTo: document.getElementById("af-date-to"),
  afFlagsWrap: document.getElementById("af-flags-wrap"),
  filterDup: document.getElementById("filter-dup"),
  dupFilterCount: document.getElementById("dup-filter-count"),
  filterBlur: document.getElementById("filter-blur"),
  qualityFilterCount: document.getElementById("quality-filter-count"),
  filterReview: document.getElementById("filter-review"),
  reviewFilterCount: document.getElementById("review-filter-count"),
  mediaSearch: document.getElementById("media-search"),
  toggleRecursive: document.getElementById("toggle-recursive"),
  sourceBody: document.getElementById("source-body"),
  mediaGrid: document.getElementById("media-grid"),
  mediaTimeline: document.getElementById("media-timeline"),
  mediaMap: document.getElementById("media-map"),
  gridSentinel: document.getElementById("grid-sentinel"),
  sourcePanel: document.querySelector(".source-panel"),
  targetPanel: document.querySelector(".target-panel"),
  foldersList: document.getElementById("folders-list"),
  btnAuditPlan: document.getElementById("btn-audit-plan"),
  auditBadge: document.getElementById("audit-badge"),
  btnToggleAllFolders: document.getElementById("btn-toggle-all-folders"),
  btnStartSort: document.getElementById("btn-start-sort"),
  heroBtnIcon: document.getElementById("hero-btn-icon"),
  heroBtnLabel: document.getElementById("hero-btn-label"),
  heroBtnProgress: document.getElementById("hero-btn-progress"),
  progressRingFill: document.getElementById("progress-ring-fill"),
  hubSummary: document.getElementById("hub-summary"),
  hubOpHint: document.getElementById("hub-op-hint"),
  sortedEmptyState: document.getElementById("sorted-empty-state"),
  doneStampCircle: document.getElementById("done-stamp-circle"),
  sortedTitle: document.getElementById("sorted-title"),
  sortedDesc: document.getElementById("sorted-desc"),
  sortedMetaRow: document.getElementById("sorted-meta-row"),
  sortedVerifyRow: document.getElementById("sorted-verify-row"),
  btnReverify: document.getElementById("btn-reverify"),
  btnExportCsv: document.getElementById("btn-export-csv"),
  btnExportHtml: document.getElementById("btn-export-html"),
  emptyFolderState: document.getElementById("empty-folder-state"),
  btnUndoInline: document.getElementById("btn-undo-inline"),
  btnChooseAnother: document.getElementById("btn-choose-another"),
  btnResetDemoEmpty: document.getElementById("btn-reset-demo-empty"),
  toastContainer: document.getElementById("toast-container"),
  inspectorModal: document.getElementById("inspector-modal"),
  inspectorTitle: document.getElementById("inspector-title"),
  inspectorSubtitle: document.getElementById("inspector-subtitle"),
  inspectorPreviewWrap: document.getElementById("inspector-preview-wrap"),
  inspectorFolderSelect: document.getElementById("inspector-folder-select"),
  inspectorAiCat: document.getElementById("inspector-ai-cat"),
  inspectorAiConf: document.getElementById("inspector-ai-conf"),
  inspectorAiReason: document.getElementById("inspector-ai-reason"),
  inspectorAiTags: document.getElementById("inspector-ai-tags"),
  inspectorExifList: document.getElementById("inspector-exif-list"),
  peekModal: document.getElementById("folder-peek-modal"),
  peekTitle: document.getElementById("peek-title"),
  peekPath: document.getElementById("peek-path"),
  peekGrid: document.getElementById("peek-grid"),
  peekCountText: document.getElementById("peek-count-text"),
  auditModal: document.getElementById("audit-modal"),
  auditStatsGrid: document.getElementById("audit-stats-grid"),
  auditReviewSection: document.getElementById("audit-review-section"),
  auditPairsSection: document.getElementById("audit-pairs-section"),
  auditCollisionsSection: document.getElementById("audit-collisions-section"),
  auditFooterNote: document.getElementById("audit-footer-note"),
  btnAuditProceed: document.getElementById("btn-audit-proceed"),
  proModal: document.getElementById("pro-modal"),
  optIsolateDup: document.getElementById("opt-isolate-dup"),
  optSplitRawJpg: document.getElementById("opt-split-raw-jpg"),
  optSkipExisting: document.getElementById("opt-skip-existing"),
  optTargetRoot: document.getElementById("opt-target-root"),
  optRenamePreset: document.getElementById("opt-rename-preset"),
  optRenameCustom: document.getElementById("opt-rename-custom"),
  optRenamePreview: document.getElementById("opt-rename-preview"),
  optAnimMode: document.getElementById("opt-anim-mode"),
  optDupSensitivity: document.getElementById("opt-dup-sensitivity"),
  cacheStatsText: document.getElementById("cache-stats-text"),
  btnPruneCache: document.getElementById("btn-prune-cache"),
  addRuleForm: document.getElementById("add-rule-form"),
  ruleField: document.getElementById("rule-field"),
  ruleValue: document.getElementById("rule-value"),
  ruleTarget: document.getElementById("rule-target"),
  rulesList: document.getElementById("rules-list"),
  btnProApply: document.getElementById("btn-pro-apply"),
  dedupModal: document.getElementById("dedup-modal"),
  dedupStatsLine: document.getElementById("dedup-stats-line"),
  dedupTrashBar: document.getElementById("dedup-trash-bar"),
  dedupTrashText: document.getElementById("dedup-trash-text"),
  btnDedupRestoreTrash: document.getElementById("btn-dedup-restore-trash"),
  btnDedupEmptyTrash: document.getElementById("btn-dedup-empty-trash"),
  btnDedupSelectSuggested: document.getElementById("btn-dedup-select-suggested"),
  btnDedupSelectExact: document.getElementById("btn-dedup-select-exact"),
  btnDedupClearSel: document.getElementById("btn-dedup-clear-sel"),
  dedupGroupsList: document.getElementById("dedup-groups-list"),
  dedupSelectionSummary: document.getElementById("dedup-selection-summary"),
  btnDedupPerm: document.getElementById("btn-dedup-perm"),
  btnDedupQuarantine: document.getElementById("btn-dedup-quarantine"),
  aiChatBar: document.getElementById("ai-chat-bar"),
  aiInsightBar: document.getElementById("ai-insight-bar"),
  aiChatInput: document.getElementById("ai-chat-input"),
  btnAiChatSubmit: document.getElementById("btn-ai-chat-submit"),
  aiChatResultBar: document.getElementById("ai-chat-result-bar"),
  aiChatReply: document.getElementById("ai-chat-reply"),
  aiChatChips: document.getElementById("ai-chat-chips"),
  btnAiChatScope: document.getElementById("btn-ai-chat-scope"),
  btnAiChatClear: document.getElementById("btn-ai-chat-clear"),
  btnVisionMode: document.getElementById("btn-vision-mode"),
  visionModeLabel: document.getElementById("vision-mode-label"),
  btnVisionIndex: document.getElementById("btn-vision-index"),
  visionIndexMeta: document.getElementById("vision-index-meta"),
  proVisionCard: document.getElementById("pro-vision-card"),
  visionStatusBadge: document.getElementById("vision-status-badge"),
  optVisionApiKey: document.getElementById("opt-vision-api-key"),
  btnVisionSaveKey: document.getElementById("btn-vision-save-key"),
  btnVisionClearKey: document.getElementById("btn-vision-clear-key"),
  btnVisionToggleKey: document.getElementById("btn-vision-toggle-key"),
  btnVisionTestKey: document.getElementById("btn-vision-test-key"),
  visionStorageNote: document.getElementById("vision-storage-note"),
  optVisionModel: document.getElementById("opt-vision-model"),
  optVisionMaxCandidates: document.getElementById("opt-vision-max-candidates"),
  visionCacheText: document.getElementById("vision-cache-text"),
  btnVisionIndexModal: document.getElementById("btn-vision-index-modal"),
  btnVisionClearCache: document.getElementById("btn-vision-clear-cache"),
  aiExamplePills: document.getElementById("ai-example-pills"),
  btnAiChatClearInput: document.getElementById("btn-ai-chat-clear-input"),
  learningStatusPill: document.getElementById("learning-status-pill"),
  optAutoVision: document.getElementById("opt-auto-vision"),
  proLearningCard: document.getElementById("pro-learning-card"),
  learningCountBadge: document.getElementById("learning-count-badge"),
  learningList: document.getElementById("learning-list"),
  btnLearningClear: document.getElementById("btn-learning-clear"),
  btnPickTargetRoot: document.getElementById("btn-pick-target-root"),
  btnVisionGetKey: document.getElementById("btn-vision-get-key"),
  btnPeekOpenExplorer: document.getElementById("btn-peek-open-explorer"),
  btnOpenRootExplorer: document.getElementById("btn-open-root-explorer"),
  workflowPresetSelect: document.getElementById("workflow-preset-select"),
  btnUpdatePill: document.getElementById("btn-update-pill"),
  btnVisionStop: document.getElementById("btn-vision-stop"),
  optVisionSpeed: document.getElementById("opt-vision-speed"),
  workflowPresetsGrid: document.getElementById("workflow-presets-grid"),
  newProfileName: document.getElementById("new-profile-name"),
  btnSaveProfile: document.getElementById("btn-save-profile"),
  btnInspectorPrev: document.getElementById("btn-inspector-prev"),
  btnInspectorNext: document.getElementById("btn-inspector-next"),
  optExplorerContextMenu: document.getElementById("opt-explorer-context-menu"),
  explorerMenuNote: document.getElementById("explorer-menu-note"),
  rowExplorerMenu: document.getElementById("row-explorer-menu"),
  optAutoUpdateCheck: document.getElementById("opt-auto-update-check"),
  updateStatusText: document.getElementById("update-status-text"),
  btnCheckUpdateNow: document.getElementById("btn-check-update-now"),
  estimateModal: document.getElementById("vision-estimate-modal"),
  estUniqueReps: document.getElementById("est-unique-reps"),
  estDedupSaved: document.getElementById("est-dedup-saved"),
  estBatches: document.getElementById("est-batches"),
  estEta: document.getElementById("est-eta"),
  estCostNote: document.getElementById("est-cost-note"),
  estModelLabel: document.getElementById("est-model-label"),
  btnEstimateConfirm: document.getElementById("btn-estimate-confirm"),
};

const choreographer = new FlightChoreographer(
  document.getElementById("flight-stage"),
  document.getElementById("arc-preview-layer")
);

const PEEK_PAGE_SIZE = 120;
const timelineDayGrids = new Map();

const gridObserver = new IntersectionObserver(
  (entries) => {
    if (
      !entries.some((e) => e.isIntersecting) ||
      state.renderedCount >= state.filteredCache.length
    ) {
      return;
    }
    if (state.viewMode === "grid") {
      appendNextMediaChunk();
    } else if (state.viewMode === "timeline") {
      appendNextTimelineChunk();
    }
  },
  { root: els.sourceBody, rootMargin: "220px" }
);

function showToast(message, variant = "default", action = null) {
  const toast = document.createElement("div");
  toast.className = `toast ${variant}`;
  const textSpan = document.createElement("span");
  textSpan.textContent = message;
  toast.appendChild(textSpan);
  const removeToast = () => {
    toast.style.opacity = "0";
    toast.style.transition = "opacity 0.22s ease";
    window.setTimeout(() => toast.remove(), 240);
  };
  if (action && action.label && typeof action.onClick === "function") {
    const actBtn = document.createElement("button");
    actBtn.type = "button";
    actBtn.className = "toast-action-btn";
    actBtn.textContent = action.label;
    actBtn.addEventListener("click", () => {
      try {
        action.onClick();
      } finally {
        removeToast();
      }
    });
    toast.appendChild(actBtn);
  }
  els.toastContainer.appendChild(toast);
  window.setTimeout(removeToast, action ? 6500 : 3800);
}

function getDesktopBridge() {
  return window.pywebview && window.pywebview.api ? window.pywebview.api : null;
}

function getExplorerPickerLabel() {
  const plat = String(state.desktop.platform || "").toLowerCase();
  if (plat.includes("win")) return "Chọn từ Windows Explorer...";
  if (plat.includes("darwin") || plat.includes("mac")) return "Chọn từ Finder...";
  return "Chọn thư mục trên máy...";
}

function getExplorerOpenLabel() {
  const plat = String(state.desktop.platform || "").toLowerCase();
  if (plat.includes("win")) return "Mở trong Explorer";
  if (plat.includes("darwin") || plat.includes("mac")) return "Mở trong Finder";
  return "Mở thư mục";
}

async function pickNativeFolder(initialPath = "") {
  const bridge = getDesktopBridge();
  if (!bridge || typeof bridge.pick_folder !== "function") return "";
  try {
    const res = await bridge.pick_folder(initialPath || "");
    if (res && !res.cancelled && res.path) {
      return res.path;
    }
    if (res && res.error) {
      showToast(res.error, "error");
    }
    return "";
  } catch (err) {
    showToast(err.message || "Không thể mở hộp thoại chọn thư mục.", "error");
    return "";
  }
}

async function openPathInExplorer(path) {
  if (!path) return;
  const bridge = getDesktopBridge();
  try {
    if (bridge && typeof bridge.open_in_explorer === "function") {
      const res = await bridge.open_in_explorer(path);
      if (!res?.ok) {
        showToast(res?.error || "Không thể mở thư mục.", "error");
      }
      return;
    }
    await API.revealInExplorer(path);
  } catch (err) {
    showToast(err.message || "Không thể mở trình quản lý tệp.", "error");
  }
}

async function openExternalUrl(url) {
  const bridge = getDesktopBridge();
  try {
    if (bridge && typeof bridge.open_external_url === "function") {
      const res = await bridge.open_external_url(url);
      if (res?.ok) return;
    }
  } catch (_) {}
  window.open(url, "_blank", "noopener,noreferrer");
}

function syncDesktopModeUI() {
  const bridge = getDesktopBridge();
  state.desktop.bridgeReady = Boolean(bridge);
  if (bridge) state.desktop.active = true;

  const canPickNative = Boolean(bridge && typeof bridge.pick_folder === "function");
  folderPicker.setNativePickerEnabled(canPickNative, getExplorerPickerLabel());
  if (els.btnPickTargetRoot) {
    els.btnPickTargetRoot.hidden = !canPickNative;
  }
  const openLbl = getExplorerOpenLabel();
  if (els.btnPeekOpenExplorer) {
    els.btnPeekOpenExplorer.textContent = openLbl;
  }
  if (els.btnOpenRootExplorer) {
    els.btnOpenRootExplorer.textContent = openLbl;
    els.btnOpenRootExplorer.hidden = !state.isSortedDone;
  }
  if (state.scan && !state.isSorting) {
    renderFoldersList();
  }
}

const folderPicker = new FolderPicker({
  onSelectFolder: (path) => loadAndScan(path),
  onResetDemo: () => handleResetDemo(),
  onToast: showToast,
  onPickNative: async () => {
    const chosen = await pickNativeFolder(state.currentPath);
    if (chosen) {
      folderPicker.close();
      await loadAndScan(chosen);
    }
  },
  onTogglePin: async (path) => {
    try {
      const res = await API.pinFolder(path);
      showToast(res.pinned ? "Đã ghim thư mục yêu thích!" : "Đã bỏ ghim thư mục.");
      return res;
    } catch (err) {
      showToast(err.message || "Không thể ghim thư mục.", "error");
      return null;
    }
  },
});

async function refreshWorkflowProfiles() {
  try {
    const res = await API.getProfiles();
    state.profiles = res.profiles || [];
    renderWorkflowProfilesUI();
  } catch (_) {}
}

function renderWorkflowProfilesUI() {
  if (els.workflowPresetSelect) {
    const cur = els.workflowPresetSelect.value;
    els.workflowPresetSelect.innerHTML = `<option value="">Kịch bản...</option>`;
    for (const p of state.profiles) {
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.textContent = p.name;
      els.workflowPresetSelect.appendChild(opt);
    }
    if (cur && state.profiles.some((p) => p.id === cur)) {
      els.workflowPresetSelect.value = cur;
    }
  }
  if (els.workflowPresetsGrid) {
    els.workflowPresetsGrid.innerHTML = "";
    for (const p of state.profiles) {
      const card = document.createElement("div");
      card.className = "workflow-preset-card";
      card.setAttribute("role", "button");
      card.tabIndex = 0;
      card.innerHTML = `
        <strong>${escapeHtml(p.name)}</strong>
        <small>${escapeHtml(p.description || "")}</small>
        ${!p.builtin ? `<button type="button" class="workflow-preset-del" title="Xóa kịch bản này">×</button>` : ""}
      `;
      card.addEventListener("click", async (e) => {
        if (e.target.closest(".workflow-preset-del")) return;
        await applyWorkflowProfile(p);
      });
      card.addEventListener("keydown", async (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          await applyWorkflowProfile(p);
        }
      });
      const delBtn = card.querySelector(".workflow-preset-del");
      if (delBtn) {
        delBtn.addEventListener("click", async (e) => {
          e.stopPropagation();
          try {
            const resp = await API.deleteProfile(p.id);
            state.profiles = resp.profiles || [];
            renderWorkflowProfilesUI();
            showToast(`Đã xóa kịch bản "${p.name}".`);
          } catch (err) {
            showToast(err.message || "Không xóa được kịch bản.", "error");
          }
        });
      }
      els.workflowPresetsGrid.appendChild(card);
    }
  }
}

async function applyWorkflowProfile(profile) {
  if (!profile || state.isSorting) return;
  const sensChanged = profile.dup_sensitivity && profile.dup_sensitivity !== state.proOptions.dupSensitivity;
  state.opMode = profile.op_mode === "copy" ? "copy" : "move";
  state.strategyMode = profile.strategy_mode || "smart";
  state.proOptions.isolateDuplicates = Boolean(profile.isolate_duplicates);
  state.proOptions.splitRawJpg = Boolean(profile.split_raw_jpg);
  state.proOptions.skipExisting = Boolean(profile.skip_existing);
  state.proOptions.renameTemplate = String(profile.rename_template || "");
  state.proOptions.dupSensitivity = String(profile.dup_sensitivity || "balanced");

  localStorage.setItem("lhap_isolate_dup", state.proOptions.isolateDuplicates ? "1" : "0");
  localStorage.setItem("lhap_split_raw", state.proOptions.splitRawJpg ? "1" : "0");
  localStorage.setItem("lhap_skip_existing", state.proOptions.skipExisting ? "1" : "0");
  localStorage.setItem("lhap_rename_tpl", state.proOptions.renameTemplate);
  localStorage.setItem("lhap_dup_sens", state.proOptions.dupSensitivity);

  // Sync segmented Move/Copy UI & strategy tab buttons
  document.querySelectorAll(".seg-btn[data-op]").forEach((b) => {
    const active = b.dataset.op === state.opMode;
    b.classList.toggle("active", active);
    b.setAttribute("aria-checked", active ? "true" : "false");
  });
  document.querySelectorAll(".strategy-btn").forEach((b) => {
    const active = b.dataset.mode === state.strategyMode;
    b.classList.toggle("active", active);
    b.setAttribute("aria-selected", active ? "true" : "false");
  });
  if (els.optIsolateDup) els.optIsolateDup.checked = state.proOptions.isolateDuplicates;
  if (els.optSplitRawJpg) els.optSplitRawJpg.checked = state.proOptions.splitRawJpg;
  if (els.optSkipExisting) els.optSkipExisting.checked = state.proOptions.skipExisting;
  if (els.optDupSensitivity) els.optDupSensitivity.value = state.proOptions.dupSensitivity;
  if (els.workflowPresetSelect) els.workflowPresetSelect.value = profile.id;
  updateProStatusChip();
  showToast(`Đã áp dụng kịch bản: ${profile.name}`, "success");

  if (sensChanged && state.currentPath) {
    await loadAndScan(state.currentPath);
  } else if (state.scan) {
    await requestPlan(state.strategyMode, state.dateGranularity);
  }
}

async function checkAppUpdates(force = false) {
  try {
    const info = await API.checkUpdate(force);
    state.updateInfo = info;
    if (els.optAutoUpdateCheck && typeof info.enabled === "boolean") {
      els.optAutoUpdateCheck.checked = info.enabled;
    }
    if (els.updateStatusText) {
      els.updateStatusText.textContent = info.message || `Phiên bản hiện tại: v${info.current_version || "4.4.1"}`;
    }
    if (els.btnUpdatePill) {
      if (info.update_available && info.latest_version) {
        els.btnUpdatePill.textContent = `Có bản v${info.latest_version}`;
        els.btnUpdatePill.hidden = false;
      } else {
        els.btnUpdatePill.hidden = true;
      }
    }
    if (force && info.message) {
      showToast(info.message, info.update_available ? "success" : "default");
    }
  } catch (_) {}
}

async function refreshExplorerMenuUI() {
  if (!els.optExplorerContextMenu) return;
  try {
    const st = await API.getExplorerMenuStatus();
    if (!st.supported) {
      els.optExplorerContextMenu.checked = false;
      els.optExplorerContextMenu.disabled = true;
      if (els.explorerMenuNote) {
        els.explorerMenuNote.textContent = "Tính năng menu chuột phải Explorer chỉ hoạt động khi chạy trên máy Windows.";
      }
    } else {
      els.optExplorerContextMenu.disabled = false;
      els.optExplorerContextMenu.checked = Boolean(st.installed);
      if (els.explorerMenuNote) {
        els.explorerMenuNote.textContent = "Nhấp chuột phải bất kỳ thư mục ảnh nào → \"Phân loại bằng Lọc Hình Ảnh Pro\" (không cần quyền Admin).";
      }
    }
  } catch (_) {}
}

function getInspectorSequence() {
  if (Array.isArray(state.filteredCache) && state.filteredCache.length > 0) {
    return state.filteredCache;
  }
  return state.scan?.items || [];
}

function preloadInspectorNeighbors(currentIdx, seq) {
  for (const offset of [-1, 1]) {
    const neighbor = seq[currentIdx + offset];
    if (neighbor && neighbor.media_type !== "video" && neighbor.media_url) {
      const img = new Image();
      img.src = neighbor.media_url;
    }
  }
}

function navigateInspector(delta) {
  if (!state.inspectedItemId) return;
  const seq = getInspectorSequence();
  const idx = seq.findIndex((it) => it.id === state.inspectedItemId);
  if (idx === -1) return;
  const nextIdx = idx + delta;
  if (nextIdx < 0 || nextIdx >= seq.length) return;
  openInspector(seq[nextIdx].id);
}

function applyTheme(theme) {
  const isDark = theme === "dark";
  document.documentElement.setAttribute("data-theme", isDark ? "dark" : "light");
  localStorage.setItem("lhap_theme", isDark ? "dark" : "light");
  els.themeIcon.innerHTML = isDark
    ? `<circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/>`
    : `<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />`;
}

function updateSoundIcon() {
  const on = choreographer.sound.enabled;
  els.btnSoundToggle.classList.toggle("active", on);
  els.soundIcon.innerHTML = on
    ? `<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14"/>`
    : `<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><line x1="23" y1="9" x2="17" y2="15"/><line x1="17" y1="9" x2="23" y2="15"/>`;
}

function updateProStatusChip() {
  const flags = [];
  if (state.proOptions.splitRawJpg) flags.push("RAW/JPG 2 cấp");
  if (state.proOptions.renameTemplate) flags.push("Đổi tên tự động");
  if (state.proOptions.skipExisting) flags.push("Backup/Merge");
  if (state.rules.some((r) => r.enabled)) flags.push(`${state.rules.filter((r) => r.enabled).length} quy tắc`);
  if (flags.length > 0) {
    els.proStatusChip.hidden = false;
    els.proStatusChip.textContent = flags.join(" · ");
  } else {
    els.proStatusChip.hidden = true;
  }
}

function updateSelectionBadge() {
  const n = state.selectedIds.size;
  els.selectionCountBadge.hidden = n === 0;
  els.selectionCountBadge.textContent = `${n} đang chọn`;
}

function setProgressRing(fraction, strokeColor = "var(--accent)") {
  const clamped = Math.max(0, Math.min(1, fraction));
  els.progressRingFill.style.stroke = strokeColor;
  els.progressRingFill.style.strokeDashoffset = String(RING_CIRCUMFERENCE * (1 - clamped));
}

function updateStepper(activePhase) {
  document.querySelectorAll(".step-item").forEach((el) => {
    const n = Number(el.dataset.step);
    el.classList.remove("active", "done", "running");
    if (activePhase === "ready") {
      if (n <= 2) el.classList.add("active");
    } else if (activePhase === "sorting") {
      if (n <= 2) el.classList.add("done");
      else if (n === 3) el.classList.add("running");
    } else if (activePhase === "done") {
      el.classList.add("done");
    }
  });
}

function rebuildFileToFolderMap() {
  const map = {};
  if (state.plan && state.plan.folders) {
    for (const f of state.plan.folders) {
      if (!f.enabled) continue;
      for (const fid of f.file_ids) {
        map[fid] = f;
      }
    }
  }
  state.fileToFolder = map;
}

function getShortFolderLabel(pathStr) {
  if (!pathStr) return "--";
  const parts = pathStr.replace(/\\/g, "/").split("/").filter(Boolean);
  if (parts.length === 0) return pathStr;
  const tail = parts[parts.length - 1];
  if (tail === "demo_media") return "demo_media (Sony & iPhone)";
  return parts.length >= 2 ? `${parts[parts.length - 2]}/${tail}` : tail;
}

async function refreshHistory() {
  try {
    const hist = await API.getHistory();
    state.latestUndoJob = hist.latest_active_job || null;
    const canUndo = Boolean(state.latestUndoJob);
    els.btnUndo.disabled = !canUndo || state.isSorting;
    els.undoBadge.hidden = !canUndo;
    if (canUndo) {
      const verb = state.latestUndoJob.mode === "copy" ? "xóa bản sao" : "trả về chỗ cũ";
      els.btnUndo.title = `Hoàn tác phiên ${state.latestUndoJob.total_files} tệp (${verb})`;
      els.btnExportCsv.href = API.getExportUrl(state.latestUndoJob.job_id, "csv");
      els.btnExportHtml.href = API.getExportUrl(state.latestUndoJob.job_id, "html");
    } else {
      els.btnUndo.title = "Chưa có phiên phân loại nào cần hoàn tác";
    }
  } catch (_) {}
}

function renderVerificationRow(v) {
  if (!v) {
    els.sortedVerifyRow.hidden = true;
    els.btnReverify.hidden = true;
    els.btnExportCsv.hidden = true;
    els.btnExportHtml.hidden = true;
    return;
  }
  els.btnReverify.hidden = false;
  els.btnExportCsv.hidden = false;
  els.btnExportHtml.hidden = false;
  els.sortedVerifyRow.hidden = false;
  els.sortedVerifyRow.classList.toggle("has-issues", !v.all_passed);

  const pairText = v.pairs_total > 0 ? ` · ${v.pairs_intact}/${v.pairs_total} cặp nguyên vẹn` : "";
  const sidecarText = v.sidecar_ok > 0 ? ` · ${v.sidecar_ok} sidecar XML` : "";
  const skipText = v.skipped_count > 0 ? ` · ${v.skipped_count} bỏ qua trùng` : "";
  if (v.all_passed) {
    els.sortedVerifyRow.textContent = `✓ Kiểm chứng SHA-256: ${v.verified_ok}/${v.total_records} khớp tuyệt đối${pairText}${sidecarText}${skipText} · 0 lỗi`;
  } else {
    els.sortedVerifyRow.textContent = `⚠ Phát hiện vấn đề: ${v.missing_count} thiếu, ${v.mismatch_count} lệch hash${pairText}`;
  }
}

async function loadAndScan(path) {
  if (state.isSorting || state.isScanning) return;
  choreographer.reset();
  state.isScanning = true;
  state.isSortedDone = false;
  state.selectedIds.clear();
  updateSelectionBadge();
  state.receivedByFolder = {};
  state.createdFolderPaths = {};
  state.latestVerification = null;
  if (els.btnOpenRootExplorer) els.btnOpenRootExplorer.hidden = true;
  resetAiChatState(false);
  setProgressRing(0);

  els.scanSpeedChip.hidden = true;
  els.aiSummaryText.textContent = "Đang khởi động quét nhanh đa luồng...";
  els.currentFolderName.textContent = getShortFolderLabel(path);
  els.currentFolderName.title = path;

  try {
    let finalScan = null;
    await API.scanStream(
      path,
      state.recursive,
      (evt) => {
        if (evt.type === "discovered") {
          els.aiSummaryText.textContent = `Tìm thấy ${evt.total} tệp — đang đọc nhanh với ${evt.workers} luồng CPU...`;
        } else if (evt.type === "progress") {
          const pct = evt.total ? Math.round((evt.done / evt.total) * 100) : 100;
          const cacheTxt = evt.cache_hits > 0 ? ` · ${evt.cache_hits} từ cache` : "";
          els.aiSummaryText.textContent = `Đang quét ${evt.done}/${evt.total} tệp (${pct}%)${cacheTxt}...`;
        } else if (evt.type === "error") {
          throw new Error(evt.message);
        } else if (evt.type === "result") {
          finalScan = evt.scan;
        }
      },
      state.proOptions.dupSensitivity
    );

    if (!finalScan) throw new Error("Không nhận được kết quả quét.");
    state.currentPath = finalScan.root_path;
    state.scan = finalScan;
    els.currentFolderName.textContent = getShortFolderLabel(finalScan.root_path);
    els.currentFolderName.title = finalScan.root_path;

    populateAdvancedFilterOptions();
    renderHeaderStats();
    updateStepper("ready");
    await requestPlan(state.strategyMode, state.dateGranularity);
    await refreshHistory();
    await refreshTrashStatusSilently();
    syncVisionModeUI();

    // Auto-run Layer 2 AI Vision on newly scanned unanalyzed files when configured
    const st = state.vision.status;
    const totalFiles = finalScan.summary?.total_files || 0;
    const analyzedFiles = finalScan.summary?.vision_analyzed_count || 0;
    if (
      st?.configured &&
      st?.auto_vision_on_scan !== false &&
      totalFiles > 0 &&
      analyzedFiles < totalFiles &&
      !state.vision.busy
    ) {
      const scanIdSnap = finalScan.scan_id;
      const limit = Number(st.auto_vision_limit || 96);
      window.setTimeout(() => {
        if (state.scan?.scan_id === scanIdSnap && !state.isSorting && !state.vision.busy) {
          runVisionIndex(false, limit, true);
        }
      }, 180);
    }
  } catch (err) {
    showToast(err.message || "Không thể quét thư mục.", "error");
    els.aiSummaryText.textContent = err.message || "Có lỗi xảy ra khi quét thư mục.";
  } finally {
    state.isScanning = false;
  }
}

async function refreshTrashStatusSilently() {
  if (!state.scan) return;
  try {
    const payload = await API.getDuplicates(state.scan.scan_id);
    state.trashStatus = payload.trash_status || { file_count: 0, total_bytes: 0, can_restore: false };
    updateDedupCta();
  } catch (_) {}
}

function updateDedupCta() {
  const s = state.scan?.summary;
  const dupExtra = s?.dup_extra_count || 0;
  const reclaimBytes = s?.dup_reclaimable_bytes || 0;
  const trashCount = state.trashStatus?.file_count || 0;

  if (dupExtra > 0) {
    els.btnOpenDedup.hidden = false;
    els.dedupCtaMeta.textContent = `${dupExtra} · ${formatBytes(reclaimBytes)}`;
    els.btnOpenDedup.title = `AI gợi ý xóa ${dupExtra} ảnh trùng (giải phóng ${formatBytes(reclaimBytes)}) — bấm để so sánh song song`;
  } else if (trashCount > 0) {
    els.btnOpenDedup.hidden = false;
    els.dedupCtaMeta.textContent = `Thùng rác: ${trashCount}`;
    els.btnOpenDedup.title = `${trashCount} tệp đang nằm trong _Trash_TrungLap/ — bấm để khôi phục hoặc dọn sạch`;
  } else {
    els.btnOpenDedup.hidden = true;
  }
}

function populateAdvancedFilterOptions() {
  const items = state.scan?.items || [];
  const fmts = new Map();
  const devices = new Set();
  const lenses = new Set();
  const cities = new Set();

  for (const it of items) {
    fmts.set(it.format_label, (fmts.get(it.format_label) || 0) + 1);
    if (it.device_display) devices.add(it.device_display);
    if (it.lens_model) lenses.add(it.lens_model);
    if (it.city) cities.add(it.city);
  }

  // Format multi-select chips
  els.afFormatsWrap.innerHTML = "";
  const sortedFmts = [...fmts.entries()].sort((a, b) => b[1] - a[1]);
  for (const [fmt, cnt] of sortedFmts) {
    if (!state.advFilters.formats.has(fmt) && fmts.size === 0) continue;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `af-chip${state.advFilters.formats.has(fmt) ? " active" : ""}`;
    btn.dataset.fmt = fmt;
    btn.textContent = `${fmt} (${cnt})`;
    btn.addEventListener("click", () => {
      if (state.advFilters.formats.has(fmt)) state.advFilters.formats.delete(fmt);
      else state.advFilters.formats.add(fmt);
      btn.classList.toggle("active", state.advFilters.formats.has(fmt));
      renderCurrentView();
    });
    els.afFormatsWrap.appendChild(btn);
  }

  const refillSelect = (selectEl, defaultLabel, values, currentVal, extraOptions = []) => {
    selectEl.innerHTML = `<option value="">${escapeHtml(defaultLabel)}</option>`;
    for (const [val, label] of extraOptions) {
      const opt = document.createElement("option");
      opt.value = val;
      opt.textContent = label;
      selectEl.appendChild(opt);
    }
    for (const v of [...values].sort((a, b) => a.localeCompare(b, "vi"))) {
      const opt = document.createElement("option");
      opt.value = v;
      opt.textContent = v;
      selectEl.appendChild(opt);
    }
    selectEl.value = currentVal && ([...values].includes(currentVal) || extraOptions.some((o) => o[0] === currentVal)) ? currentVal : "";
  };

  refillSelect(els.afDevice, "Tất cả thiết bị", devices, state.advFilters.device);
  refillSelect(els.afLens, "Tất cả ống kính", lenses, state.advFilters.lens);
  refillSelect(els.afCity, "Tất cả địa điểm", cities, state.advFilters.city, [
    ["__has_gps__", "Có tọa độ GPS"],
    ["__no_gps__", "Không có GPS"],
  ]);
  state.advFilters.device = els.afDevice.value;
  state.advFilters.lens = els.afLens.value;
  state.advFilters.city = els.afCity.value;
}

function getActiveFilterEntries() {
  const af = state.advFilters;
  const entries = [];
  for (const fmt of af.formats) {
    entries.push({ label: `Định dạng: ${fmt}`, remove: () => af.formats.delete(fmt) });
  }
  if (af.device) entries.push({ label: `Máy: ${af.device}`, remove: () => { af.device = ""; els.afDevice.value = ""; } });
  if (af.lens) entries.push({ label: `Lens: ${af.lens}`, remove: () => { af.lens = ""; els.afLens.value = ""; } });
  if (af.city === "__has_gps__") entries.push({ label: "Có GPS", remove: () => { af.city = ""; els.afCity.value = ""; } });
  else if (af.city === "__no_gps__") entries.push({ label: "Thiếu GPS", remove: () => { af.city = ""; els.afCity.value = ""; } });
  else if (af.city) entries.push({ label: `Nơi: ${af.city}`, remove: () => { af.city = ""; els.afCity.value = ""; } });

  const sizeLabels = { lt1: "<1 MB", "1to5": "1–5 MB", "5to20": "5–20 MB", gt20: ">20 MB" };
  if (af.sizeBracket) entries.push({ label: sizeLabels[af.sizeBracket] || af.sizeBracket, remove: () => { af.sizeBracket = ""; els.afSize.value = ""; } });

  const orientLabels = { landscape: "Ảnh ngang", portrait: "Ảnh dọc", square: "Ảnh vuông", "4k": "≥4K" };
  if (af.orientation) entries.push({ label: orientLabels[af.orientation] || af.orientation, remove: () => { af.orientation = ""; els.afOrient.value = ""; } });

  const dateLabels = { "7d": "7 ngày qua", "30d": "30 ngày qua", "2026": "Năm 2026", no_exif: "Thiếu EXIF" };
  if (af.datePreset) entries.push({ label: dateLabels[af.datePreset] || af.datePreset, remove: () => { af.datePreset = ""; els.afDatePreset.value = ""; } });
  if (af.dateFrom) entries.push({ label: `Từ ${af.dateFrom}`, remove: () => { af.dateFrom = ""; els.afDateFrom.value = ""; } });
  if (af.dateTo) entries.push({ label: `Đến ${af.dateTo}`, remove: () => { af.dateTo = ""; els.afDateTo.value = ""; } });

  const flagLabels = {
    raw_jpg: "RAW+JPG",
    live_photo: "Live Photo",
    sidecar: "Sidecar XML",
    exact_dup: "Trùng 100%",
    near_dup: "Burst",
    blurry: "Hơi mờ",
    dark: "Thiếu sáng",
    review: "Cần duyệt",
  };
  for (const fl of af.flags) {
    entries.push({ label: flagLabels[fl] || fl, remove: () => af.flags.delete(fl) });
  }
  return entries;
}

function syncAdvFilterUI() {
  els.afFormatsWrap.querySelectorAll(".af-chip").forEach((btn) => {
    btn.classList.toggle("active", state.advFilters.formats.has(btn.dataset.fmt));
  });
  els.afFlagsWrap.querySelectorAll(".af-chip").forEach((btn) => {
    btn.classList.toggle("active", state.advFilters.flags.has(btn.dataset.flag));
  });

  const active = getActiveFilterEntries();
  els.advFilterBadge.hidden = active.length === 0;
  els.advFilterBadge.textContent = String(active.length);
  els.btnAdvFilter.classList.toggle("has-active", active.length > 0);
  els.btnAdvFilter.classList.toggle("open", state.advFiltersOpen);
  els.advFilterDrawer.hidden = !state.advFiltersOpen;

  els.activeFiltersBar.hidden = active.length === 0;
  els.activeFiltersChips.innerHTML = "";
  for (const ent of active) {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "active-chip";
    chip.innerHTML = `${escapeHtml(ent.label)} <span aria-hidden="true">×</span>`;
    chip.addEventListener("click", () => {
      ent.remove();
      syncAdvFilterUI();
      renderCurrentView();
    });
    els.activeFiltersChips.appendChild(chip);
  }
}

function resetAdvancedFilters() {
  state.advFilters.formats.clear();
  state.advFilters.flags.clear();
  state.advFilters.device = "";
  state.advFilters.lens = "";
  state.advFilters.city = "";
  state.advFilters.sizeBracket = "";
  state.advFilters.orientation = "";
  state.advFilters.datePreset = "";
  state.advFilters.dateFrom = "";
  state.advFilters.dateTo = "";
  els.afDevice.value = "";
  els.afLens.value = "";
  els.afCity.value = "";
  els.afSize.value = "";
  els.afOrient.value = "";
  els.afDatePreset.value = "";
  els.afDateFrom.value = "";
  els.afDateTo.value = "";
  syncAdvFilterUI();
  renderCurrentView();
}

function applyFilterPreset(preset) {
  resetAdvancedFilters();
  state.mediaFilter = "all";
  document.querySelectorAll(".filter-pill").forEach((p) => p.classList.toggle("active", p.dataset.filter === "all"));

  if (preset === "dup_blur") {
    state.advFilters.flags.add("exact_dup");
    state.advFilters.flags.add("near_dup");
    state.advFilters.flags.add("blurry");
  } else if (preset === "sony_raw") {
    ["ARW", "DNG", "CR2", "NEF", "RAW"].forEach((f) => {
      if (state.scan?.summary?.format_counts?.[f]) state.advFilters.formats.add(f);
    });
    state.advFilters.flags.add("sidecar");
  } else if (preset === "heavy") {
    state.advFilters.sizeBracket = "5to20";
    els.afSize.value = "5to20";
    const hasGt20 = (state.scan?.items || []).some((it) => it.size_bytes > 20 * 1024 * 1024);
    if (hasGt20) {
      state.advFilters.sizeBracket = "gt20";
      els.afSize.value = "gt20";
    }
  } else if (preset === "no_gps") {
    state.advFilters.city = "__no_gps__";
    els.afCity.value = "__no_gps__";
  } else if (preset === "pairs") {
    state.advFilters.flags.add("raw_jpg");
    state.advFilters.flags.add("live_photo");
  }
  syncAdvFilterUI();
  renderCurrentView();
}

function syncAiChatBarUI() {
  const active = Boolean(state.aiChat.active);
  els.aiChatResultBar.hidden = !active;
  els.aiInsightBar?.classList.toggle("ai-chat-active", active);
  if (!active) return;

  els.aiChatReply.textContent = state.aiChat.assistantReply;
  els.aiChatReply.classList.toggle("is-empty", !state.aiChat.matchedIds || state.aiChat.matchedIds.size === 0);
  els.aiChatReply.title = state.aiChat.assistantReply;

  els.btnAiChatScope.classList.toggle("active", Boolean(state.aiChat.onlyThisFolder));
  els.btnAiChatScope.disabled = !state.aiChat.folderId;

  els.aiChatChips.innerHTML = "";
  for (const ch of state.aiChat.chips || []) {
    const chipEl = document.createElement("span");
    chipEl.className = "ai-chat-chip";
    chipEl.innerHTML = `<span>${escapeHtml(ch.label)}</span><button type="button" class="ai-chat-chip-x" aria-label="Bỏ điều kiện ${escapeHtml(ch.label)}" title="Bỏ điều kiện này">×</button>`;
    chipEl.querySelector(".ai-chat-chip-x").addEventListener("click", () => dropAiChatChip(ch));
    els.aiChatChips.appendChild(chipEl);
  }
}

function getVisionOrganizeGate() {
  const configured = Boolean(state.vision.status?.configured);
  const busy = Boolean(state.vision.busy);
  const allItems = state.scan?.items || [];
  let targetItems = allItems;
  if (state.plan?.folders?.length) {
    const activeIds = new Set();
    for (const f of state.plan.folders) {
      if (f.enabled) {
        for (const fid of f.file_ids || []) activeIds.add(fid);
      }
    }
    if (activeIds.size > 0) {
      targetItems = allItems.filter((it) => activeIds.has(it.id));
    }
  }
  const total = targetItems.length;
  const analyzed = targetItems.filter((it) => it.vision_analyzed).length;
  const missing = Math.max(0, total - analyzed);

  if (!configured) {
    return {
      ready: false,
      code: "no_key",
      configured: false,
      busy,
      total,
      analyzed,
      missing,
      reason: "Chưa gắn Gemini API Key — bắt buộc bật AI Lớp 2 để lọc và phân loại.",
    };
  }
  if (busy) {
    return {
      ready: false,
      code: "analyzing",
      configured: true,
      busy: true,
      total,
      analyzed,
      missing,
      reason: `AI Lớp 2 đang nhìn nội dung thật (${analyzed}/${total} tệp)...`,
    };
  }
  if (total > 0 && missing > 0) {
    return {
      ready: false,
      code: "incomplete",
      configured: true,
      busy: false,
      total,
      analyzed,
      missing,
      reason: `Còn ${missing}/${total} tệp chưa được AI Lớp 2 nhìn nội dung thật. Hãy bấm "Nhìn tiếp (+${missing})" trước khi phân loại.`,
    };
  }
  return {
    ready: true,
    code: "ready",
    configured: true,
    busy: false,
    total,
    analyzed,
    missing: 0,
    reason: "",
  };
}

function syncVisionModeUI() {
  const status = state.vision.status;
  const configured = Boolean(status?.configured);
  const on = configured;
  state.vision.enabled = on;

  if (els.btnVisionMode) {
    els.btnVisionMode.classList.toggle("vision-on", on);
    els.btnVisionMode.classList.toggle("vision-locked", !on);
    if (els.visionModeLabel) {
      els.visionModeLabel.textContent = on ? "AI Lớp 2 · Bắt buộc" : "AI Lớp 2 · Chưa bật";
    }
    els.btnVisionMode.title = configured
      ? `Bắt buộc AI Lớp 2 (${status.model}) — bấm để xem, kiểm tra hoặc đổi Gemini API Key`
      : "Chưa gắn Gemini API Key — bắt buộc bật AI Lớp 2 để sử dụng tính năng lọc & phân loại";
  }

  if (els.aiChatInput) {
    els.aiChatInput.placeholder = on
      ? "Mô tả vật thể/bối cảnh thật… VD: lọc ảnh có ly cà phê đặt trên bàn gỗ ở Sài Gòn"
      : "Cần gắn Gemini API Key (AI Lớp 2) để lọc ảnh…";
  }

  if (els.btnVisionIndex && els.visionIndexMeta) {
    const analyzed = state.scan?.summary?.vision_analyzed_count || 0;
    const total = state.scan?.summary?.total_files || 0;
    const lblSpan = els.btnVisionIndex.querySelector("span");
    if (total > 0 && analyzed >= total) {
      els.btnVisionIndex.classList.add("all-done");
      if (lblSpan) lblSpan.textContent = `AI đã nhìn ${analyzed}/${total}`;
      els.visionIndexMeta.hidden = true;
    } else if (total > 0 && analyzed > 0) {
      els.btnVisionIndex.classList.remove("all-done");
      if (lblSpan) lblSpan.textContent = `Nhìn tiếp (+${total - analyzed})`;
      els.visionIndexMeta.hidden = false;
      els.visionIndexMeta.textContent = `${analyzed}/${total}`;
    } else {
      els.btnVisionIndex.classList.remove("all-done");
      if (lblSpan) lblSpan.textContent = "Nhìn ảnh AI";
      els.visionIndexMeta.hidden = true;
    }
    els.btnVisionIndex.disabled = Boolean(state.isSorting || state.vision.busy || !state.scan);
  }

  if (els.learningStatusPill) {
    const lc = state.learning.count || 0;
    els.learningStatusPill.hidden = lc === 0;
    els.learningStatusPill.textContent = `Đã học ${lc} gu`;
  }

  if (els.learningCountBadge) {
    const lc = state.learning.count || 0;
    els.learningCountBadge.textContent = `${lc} gu đã học`;
  }

  if (els.visionStatusBadge) {
    if (configured) {
      const srcMap = {
        config: `Đã lưu vĩnh viễn (${status.key_masked})`,
        keyring: `Đã lưu OS Keyring (${status.key_masked})`,
        env: `Đã sẵn sàng (${status.key_masked} · env)`,
      };
      els.visionStatusBadge.className = "vision-status-badge ok";
      els.visionStatusBadge.textContent = srcMap[status.key_source] || `Đã sẵn sàng (${status.key_masked})`;
    } else if (status && !status.sdk_installed) {
      els.visionStatusBadge.className = "vision-status-badge warn";
      els.visionStatusBadge.textContent = "Thiếu google-genai";
    } else {
      els.visionStatusBadge.className = "vision-status-badge warn";
      els.visionStatusBadge.textContent = "Chưa gắn key";
    }
  }
  if (els.optVisionApiKey) {
    els.optVisionApiKey.placeholder = configured
      ? `Đã lưu ${status.key_masked} — chỉ dán vào đây nếu muốn đổi key mới`
      : "Dán Gemini API Key từ Google AI Studio — lưu vĩnh viễn trên máy";
  }
  if (els.visionStorageNote) {
    const cfgPath = status?.config_path || "";
    const krSuffix = status?.keyring_available ? " + OS Keyring / Credential Manager" : "";
    els.visionStorageNote.textContent = cfgPath
      ? `Lưu vĩnh viễn tại: ${cfgPath}${krSuffix} (không mất khi cập nhật hoặc tải lại app)`
      : `Lưu vĩnh viễn ngoài thư mục app${krSuffix} (không mất khi cập nhật hoặc tải lại app).`;
    els.visionStorageNote.title = els.visionStorageNote.textContent;
  }
  if (els.visionCacheText) {
    els.visionCacheText.textContent = `Cache AI: ${status?.cache_rows || 0} ảnh đã nhớ`;
  }
  if (els.optVisionModel && status?.model) {
    els.optVisionModel.value = status.model;
  }
  if (els.optVisionSpeed && status?.speed_profile) {
    els.optVisionSpeed.value = status.speed_profile;
  }
  if (els.btnVisionStop) {
    els.btnVisionStop.hidden = !state.vision.busy;
  }
  if (els.optVisionMaxCandidates && status?.max_candidates) {
    const mcVal = String(status.max_candidates);
    if ([...els.optVisionMaxCandidates.options].some((o) => o.value === mcVal)) {
      els.optVisionMaxCandidates.value = mcVal;
    }
  }
  if (els.optAutoVision) {
    els.optAutoVision.checked = true;
    els.optAutoVision.disabled = true;
  }
  if (els.btnVisionClearKey) {
    els.btnVisionClearKey.disabled = !status?.has_saved_config_key;
  }
  if (els.btnVisionTestKey) {
    els.btnVisionTestKey.disabled = !configured;
  }
  if (state.scan) {
    updateCenterHub();
    if (!state.isSorting) {
      renderFoldersList();
    }
  }
}

async function saveVisionApiKeyFromInput({ runTest = true } = {}) {
  const raw = els.optVisionApiKey?.value || "";
  const apiKey = raw.trim().replace(/^["'`]+|["'`]+$/g, "").trim();
  if (!apiKey) {
    showToast("Hãy dán Gemini API Key từ Google AI Studio trước khi lưu.", "warning");
    els.optVisionApiKey?.focus();
    return false;
  }
  if (apiKey.length < 20 || /\s/.test(apiKey)) {
    showToast("Key quá ngắn hoặc chứa khoảng trắng. Hãy copy đầy đủ khóa từ Google AI Studio.", "warning");
    els.optVisionApiKey?.focus();
    return false;
  }
  if (els.btnVisionSaveKey) els.btnVisionSaveKey.disabled = true;
  const wasConfigured = Boolean(state.vision.status?.configured);
  try {
    const st = await API.saveVisionConfig({
      api_key: apiKey,
      model: els.optVisionModel?.value || null,
      speed_profile: els.optVisionSpeed?.value || null,
      max_candidates: Number(els.optVisionMaxCandidates?.value || 80),
      auto_vision_on_scan: els.optAutoVision ? els.optAutoVision.checked : true,
    });
    state.vision.status = st;
    state.vision.enabled = Boolean(st.configured);
    sessionStorage.setItem("lhap_vision_off", "0");
    if (els.optVisionApiKey) {
      els.optVisionApiKey.value = "";
      els.optVisionApiKey.classList.add("secret-input-masked");
    }
    if (els.btnVisionToggleKey) els.btnVisionToggleKey.textContent = "Hiện";
    syncVisionModeUI();

    let pingOk = true;
    if (runTest) {
      showToast(`Đã lưu vĩnh viễn (${st.key_masked}) — đang kiểm tra kết nối Gemini...`, "default");
      try {
        const ping = await API.testVisionConnection();
        pingOk = Boolean(ping?.ok);
        if (pingOk) {
          showToast(`Đã lưu vĩnh viễn (${st.key_masked}) & kết nối Gemini thành công!`, "success");
        } else {
          showToast(
            `Đã lưu key (${st.key_masked}) nhưng kiểm tra lỗi: ${ping?.message || "Không kết nối được."}`,
            "warning"
          );
        }
      } catch (err) {
        pingOk = false;
        showToast(`Đã lưu key (${st.key_masked}) nhưng kiểm tra lỗi: ${err.message}`, "warning");
      }
    } else {
      showToast(`Đã lưu vĩnh viễn Gemini API Key (${st.key_masked})!`, "success");
    }

    if (!wasConfigured && pingOk) {
      closeModal("pro-modal");
    }

    if (
      pingOk &&
      state.scan &&
      st.auto_vision_on_scan !== false &&
      (state.scan.summary?.vision_analyzed_count || 0) < (state.scan.summary?.total_files || 0) &&
      !state.vision.busy
    ) {
      const limit = Number(st.auto_vision_limit || 96);
      window.setTimeout(() => runVisionIndex(false, limit, true), 150);
    }
    return true;
  } catch (err) {
    showToast(err.message || "Không thể lưu API Key.", "error");
    return false;
  } finally {
    if (els.btnVisionSaveKey) els.btnVisionSaveKey.disabled = false;
  }
}

async function refreshVisionStatus() {
  try {
    const st = await API.getVisionStatus();
    state.vision.status = st;
    state.vision.enabled = Boolean(st.configured);
    syncVisionModeUI();
    return st;
  } catch (_) {
    return null;
  }
}

async function refreshLearningMemory() {
  try {
    const res = await API.getLearningMemory();
    state.learning.count = res.count || 0;
    state.learning.items = res.items || [];
    syncVisionModeUI();
    renderLearningList();
    return res;
  } catch (_) {
    return null;
  }
}

function renderLearningList() {
  if (!els.learningList) return;
  const items = state.learning.items || [];
  if (items.length === 0) {
    els.learningList.innerHTML = `<div class="learning-empty-note">Chưa có gu nào được học. Khi bạn kéo hoặc chuyển ảnh sang thư mục khác, bấm nút <strong>Nhớ gu này</strong> trên thông báo để AI tự rút kinh nghiệm!</div>`;
    return;
  }
  els.learningList.innerHTML = "";
  for (const e of items) {
    const row = document.createElement("div");
    row.className = "learning-row";
    const desc = e.caption_vi || (e.tags_vi || []).join(", ") || e.ocr_text || "Mẫu hình ảnh đã lưu";
    const hitNote = e.hits >= 2 ? ` · ${e.hits}× xác nhận` : "";
    const catNote = e.target_category ? ` · ${e.target_category}` : "";
    row.innerHTML = `
      <div class="learning-row-main">
        <div class="learning-row-title">→ ${escapeHtml(e.target_folder)}</div>
        <div class="learning-row-sub">${escapeHtml(desc)}${escapeHtml(catNote)}${escapeHtml(hitNote)}</div>
      </div>
      <button type="button" class="learning-del-btn" title="Xóa mẫu đã học này" aria-label="Xóa mẫu đã học">×</button>
    `;
    row.querySelector(".learning-del-btn").addEventListener("click", async () => {
      try {
        await API.deleteLearningEntry(e.id);
        await refreshLearningMemory();
        showToast(`Đã quên gu "${e.target_folder}".`);
      } catch (err) {
        showToast(err.message || "Không xóa được mẫu đã học.", "error");
      }
    });
    els.learningList.appendChild(row);
  }
}

async function teachAiFromMove(fileIds, targetFolder, targetCategory = "") {
  if (!state.scan || !fileIds?.length || !targetFolder) return;
  try {
    const res = await API.recordLearningFeedback(
      state.scan.scan_id,
      fileIds,
      targetFolder,
      targetCategory
    );
    if (res.scan) {
      state.scan = res.scan;
      renderHeaderStats();
    }
    await refreshLearningMemory();
    if (!state.aiChat.active) {
      await requestPlan(state.strategyMode, state.dateGranularity);
    } else {
      renderCurrentView();
    }
    showToast(`AI đã nhớ gu → "${targetFolder}" (tổng ${res.total_memory} gu)!`, "success");
  } catch (err) {
    showToast(err.message || "Không thể lưu gu học cho AI.", "error");
  }
}

const DEFAULT_CHAT_PILLS = [
  { label: "Đồ ăn Sài Gòn T11", query: "lọc ảnh đồ ăn ở Sài Gòn tháng 11" },
  { label: "Ly cà phê trên bàn", query: "lọc ảnh có ly cà phê đặt trên bàn gỗ" },
  { label: "Sony Đà Lạt T8", query: "lọc ảnh Sony chụp ở Đà Lạt tháng 8" },
];

function saveRecentChatQuery(query) {
  const clean = String(query || "").trim();
  if (!clean) return;
  try {
    const existing = JSON.parse(localStorage.getItem("lhap_recent_queries") || "[]");
    const list = Array.isArray(existing) ? existing.filter((x) => typeof x === "string" && x.trim()) : [];
    const deduped = [clean, ...list.filter((q) => q.toLowerCase() !== clean.toLowerCase())].slice(0, 3);
    localStorage.setItem("lhap_recent_queries", JSON.stringify(deduped));
  } catch (_) {}
  renderExamplePills();
}

function renderExamplePills() {
  if (!els.aiExamplePills) return;
  let pills = [];
  try {
    const recent = JSON.parse(localStorage.getItem("lhap_recent_queries") || "[]");
    if (Array.isArray(recent)) {
      for (const q of recent.slice(0, 2)) {
        if (typeof q === "string" && q.trim()) {
          const short = q.length > 24 ? `${q.slice(0, 22).trim()}…` : q;
          pills.push({ label: short, query: q, isRecent: true });
        }
      }
    }
  } catch (_) {}
  for (const def of DEFAULT_CHAT_PILLS) {
    if (pills.length >= 3) break;
    if (!pills.some((p) => p.query.toLowerCase() === def.query.toLowerCase())) {
      pills.push(def);
    }
  }
  els.aiExamplePills.innerHTML = "";
  for (const p of pills) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "ai-example-pill";
    btn.dataset.query = p.query;
    btn.title = p.isRecent ? `Lệnh gần đây: ${p.query}` : p.query;
    btn.textContent = p.label;
    btn.addEventListener("click", () => {
      if (state.isSorting) return;
      els.aiChatInput.value = p.query;
      if (els.btnAiChatClearInput) els.btnAiChatClearInput.hidden = false;
      runAiChatFilter(p.query);
    });
    els.aiExamplePills.appendChild(btn);
  }
}

function mergeUpdatedScanItems(updatedItems, summary) {
  if (Array.isArray(updatedItems) && updatedItems.length > 0 && state.scan?.items) {
    const updMap = new Map(updatedItems.map((it) => [it.id, it]));
    state.scan.items = state.scan.items.map((it) => updMap.get(it.id) || it);
  }
  if (summary && state.scan) {
    state.scan.summary = summary;
  }
  syncVisionModeUI();
}

async function runVisionIndex(force = false, limit = null, silentAuto = false, skipEstimate = false) {
  if (!state.scan || state.isSorting || state.vision.busy) return;
  if (!state.vision.status?.configured) {
    if (!silentAuto) {
      showToast("Cần gắn Gemini API Key để chạy AI Nhìn ảnh (Lớp 2).");
      await openProModal(true);
    }
    return;
  }

  // Show quick estimate modal when manually indexing a large folder (>96 unique reps)
  if (!silentAuto && !skipEstimate && els.estimateModal) {
    try {
      const est = await API.estimateVision(
        state.scan.scan_id,
        force,
        limit,
        state.vision.status?.model || null
      );
      if (est && est.unique_reps > 96) {
        state.pendingEstimate = { force, limit };
        if (els.estUniqueReps) els.estUniqueReps.textContent = `${est.unique_reps} tệp`;
        if (els.estDedupSaved) els.estDedupSaved.textContent = `${est.dedup_saved} lượt gửi`;
        if (els.estBatches) els.estBatches.textContent = `${est.batches} lô${est.use_mosaic ? " lưới 4×4" : ""} · ${est.concurrency} luồng`;
        if (els.estEta) els.estEta.textContent = `~${est.estimated_seconds_low}–${est.estimated_seconds_high}s`;
        if (els.estModelLabel) els.estModelLabel.textContent = `${est.model} · ~$${est.estimated_cost_usd}`;
        closeModal("pro-modal");
        els.estimateModal.hidden = false;
        return;
      }
    } catch (_) {
      // Proceed cleanly if estimate endpoint is unreachable
    }
  }

  const jobId = `vis_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 7)}`;
  state.vision.busy = true;
  state.vision.activeJobId = jobId;
  if (els.btnVisionIndex) els.btnVisionIndex.disabled = true;
  if (els.btnVisionIndexModal) els.btnVisionIndexModal.disabled = true;
  if (els.btnVisionStop) {
    els.btnVisionStop.disabled = false;
    els.btnVisionStop.hidden = false;
  }
  if (!silentAuto) closeModal("pro-modal");
  const prevSummary = els.aiSummaryText.textContent;
  els.aiSummaryText.textContent = silentAuto
    ? "AI Vision đang tự nhìn ảnh mới siêu tốc (lưới 4×4 · store=False)..."
    : "Đang khởi động AI Vision Lớp 2 siêu tốc...";
  try {
    let finalDone = null;
    let cancelledEvt = null;
    await API.visionIndexStream(
      state.scan.scan_id,
      force,
      state.vision.status?.model || null,
      (evt) => {
        if (evt.type === "start") {
          const savedTxt = evt.dedup_saved > 0 ? ` · đã gộp ${evt.dedup_saved} trùng/cặp` : "";
          const wTxt = evt.concurrency > 1 ? ` · ${evt.concurrency} luồng` : "";
          const mTxt = evt.mode === "mosaic" ? " · lưới 4×4" : "";
          els.aiSummaryText.textContent = `AI Vision (${evt.model}${mTxt}): đang nhìn ${evt.total_reps} tệp đại diện (${evt.batches} lô${wTxt}${savedTxt})...`;
        } else if (evt.type === "progress") {
          if (evt.phase === "verify") {
            els.aiSummaryText.textContent = `AI Vision (Kiểm tra chi tiết ${evt.verify_done}/${evt.verify_total} ảnh khó/tài liệu)...`;
          } else {
            const spd = evt.items_per_sec ? ` · ${evt.items_per_sec} ảnh/giây` : "";
            const eta = evt.eta_seconds > 0 ? ` · còn ~${evt.eta_seconds}s` : "";
            els.aiSummaryText.textContent = `AI Vision: ${evt.done}/${evt.total} đại diện (cập nhật ${evt.analyzed_members} tệp${spd}${eta})...`;
          }
        } else if (evt.type === "error") {
          throw new Error(evt.message);
        } else if (evt.type === "cancelled") {
          cancelledEvt = evt;
        } else if (evt.type === "done") {
          finalDone = evt;
        }
      },
      limit,
      jobId
    );
    const completed = finalDone || cancelledEvt;
    if (completed?.scan) {
      state.scan = completed.scan;
      renderHeaderStats();
      if (!state.aiChat.active) {
        await requestPlan(state.strategyMode, state.dateGranularity);
      } else {
        renderCurrentView();
        renderFoldersList();
      }
      await refreshVisionStatus();
      const rem = completed.remaining_unanalyzed || 0;
      if (cancelledEvt) {
        const msg = `Đã tạm dừng AI Vision (đã lưu ${cancelledEvt.analyzed_count || 0} tệp vào cache · còn ${rem} chưa nhìn — bấm "Nhìn tiếp" để chạy nối tiếp).`;
        els.aiSummaryText.textContent = msg;
        showToast(msg, "warning");
      } else {
        const remTxt = rem > 0 ? ` · còn ${rem} ảnh chưa nhìn (bấm "Nhìn tiếp" khi cần)` : "";
        const timeTxt = finalDone.elapsed_s ? ` trong ${finalDone.elapsed_s}s` : "";
        const verTxt = finalDone.verified_count > 0 ? ` (đã kiểm tra sâu ${finalDone.verified_count} ảnh)` : "";
        if (finalDone.analyzed_count > 0) {
          showToast(
            `AI Vision đã nhìn xong ${finalDone.analyzed_count} tệp${timeTxt}${verTxt} và lưu cache${remTxt}!`,
            "success"
          );
        } else if (!silentAuto) {
          showToast("Tất cả ảnh/video trong thư mục này đã được AI nhìn và lưu cache rồi!", "success");
        }
      }
    }
  } catch (err) {
    if (silentAuto) {
      els.aiSummaryText.textContent = prevSummary || "Đã quét xong thư mục.";
    } else {
      showToast(err.message || "Lỗi khi chạy AI Vision.", "error");
      els.aiSummaryText.textContent = err.message || "Không hoàn tất được AI Vision.";
    }
  } finally {
    state.vision.busy = false;
    state.vision.activeJobId = null;
    if (els.btnVisionIndex) els.btnVisionIndex.disabled = false;
    if (els.btnVisionIndexModal) els.btnVisionIndexModal.disabled = false;
    if (els.btnVisionStop) {
      els.btnVisionStop.hidden = true;
      els.btnVisionStop.disabled = false;
    }
    syncVisionModeUI();
  }
}

function resetAiChatState(restorePlan = false, clearInput = false) {
  const snapshot = state.aiChat.previousPlanSnapshot;
  state.aiChat.active = false;
  state.aiChat.query = "";
  state.aiChat.criteria = null;
  state.aiChat.chips = [];
  state.aiChat.matchedIds = null;
  state.aiChat.folderId = null;
  state.aiChat.aiFolderObj = null;
  state.aiChat.previousPlanSnapshot = null;
  state.aiChat.relaxedHint = "";
  state.aiChat.assistantReply = "";
  state.aiChat.elapsedMs = 0;
  state.aiChat.matchReasons = {};
  if (clearInput && els.aiChatInput) els.aiChatInput.value = "";
  syncAiChatBarUI();

  if (restorePlan && snapshot) {
    state.plan = JSON.parse(JSON.stringify(snapshot));
    rebuildFileToFolderMap();
    if (els.aiSummaryText) els.aiSummaryText.textContent = state.plan.ai_summary || "";
    renderFoldersList();
    renderCurrentView();
    updateCenterHub();
  }
}

function clearAiChatFilter() {
  resetAiChatState(true, true);
  showToast("Đã thoát lọc AI và khôi phục kế hoạch phân loại gốc.");
}

function dropAiChatChip(chip) {
  if (chip.key === "vision") {
    clearAiChatFilter();
    return;
  }
  if (!state.aiChat.criteria) return;
  const next = JSON.parse(JSON.stringify(state.aiChat.criteria));
  const key = chip.key;
  if (key === "date_range") {
    next.date_from = null;
    next.date_to = null;
  } else if (key === "md_range") {
    next.month_day_from = null;
    next.month_day_to = null;
  } else if (key === "formats") {
    next.formats = [];
  } else if (Array.isArray(next[key])) {
    next[key] = next[key].filter((v) => String(v) !== String(chip.value));
  } else if (typeof next[key] === "boolean") {
    next[key] = false;
  } else {
    next[key] = null;
  }
  runAiChatFilter(state.aiChat.query, next);
}

function rebuildAiChatPlanView() {
  const base = state.aiChat.previousPlanSnapshot;
  if (!base) return;
  const matchedSet = state.aiChat.matchedIds || new Set();
  const baseFolders = (base.folders || [])
    .map((f) => {
      const rem = (f.file_ids || []).filter((fid) => !matchedSet.has(fid));
      return {
        ...JSON.parse(JSON.stringify(f)),
        file_ids: rem,
        item_count: rem.length,
        enabled: state.aiChat.aiFolderObj ? !state.aiChat.onlyThisFolder : false,
      };
    })
    .filter((f) => f.file_ids.length > 0);

  const nextFolders = [];
  if (state.aiChat.aiFolderObj && matchedSet.size > 0) {
    nextFolders.push({
      ...JSON.parse(JSON.stringify(state.aiChat.aiFolderObj)),
      enabled: true,
    });
  }
  nextFolders.push(...baseFolders);

  state.plan = {
    ...JSON.parse(JSON.stringify(base)),
    folders: nextFolders,
    total_assigned: nextFolders.reduce((acc, f) => acc + f.file_ids.length, 0),
  };
  rebuildFileToFolderMap();
  renderFoldersList();
  renderCurrentView();
  updateCenterHub();
}

function applyAiChatResult(res) {
  if (!state.aiChat.previousPlanSnapshot && state.plan) {
    state.aiChat.previousPlanSnapshot = JSON.parse(JSON.stringify(state.plan));
  }
  state.isSortedDone = false;
  state.receivedByFolder = {};
  state.createdFolderPaths = {};
  state.latestVerification = null;

  const matchedIds = new Set(res.file_ids || []);
  state.aiChat.active = true;
  state.aiChat.query = res.query || state.aiChat.query;
  state.aiChat.criteria = res.criteria || {};
  state.aiChat.chips = res.criteria_chips || [];
  state.aiChat.matchedIds = matchedIds;
  state.aiChat.relaxedHint = res.relaxed_hint || "";
  state.aiChat.assistantReply = res.assistant_reply || "";
  state.aiChat.elapsedMs = res.elapsed_ms || 0;
  state.aiChat.aiFolderObj = res.proposed_folder || null;
  state.aiChat.folderId = res.proposed_folder ? res.proposed_folder.id : null;
  state.aiChat.matchReasons = res.match_reasons || {};

  syncAiChatBarUI();
  rebuildAiChatPlanView();

  if (els.foldersList) els.foldersList.scrollTop = 0;
  if (res.proposed_folder) {
    saveRecentChatQuery(state.aiChat.query);
    const modeTag = res.vision_used ? `Lớp 2 (${res.vision_inspected_count} ảnh)` : `${res.elapsed_ms}ms`;
    showToast(`Trợ lý AI: tạo thư mục "${res.proposed_folder.name}" (${res.matched_count} tệp · ${modeTag})`, "success");
  } else if (res.relaxed_hint) {
    showToast(res.relaxed_hint, "warning");
  }
}

async function runAiChatFilter(rawQuery, criteriaOverride = null) {
  if (!state.scan || state.isSorting || state.vision.busy) return;
  const query = String(rawQuery || "").trim();
  if (!query && !criteriaOverride) {
    showToast("Hãy nhập yêu cầu lọc ảnh, ví dụ: lọc ảnh đồ ăn ở Sài Gòn tháng 11");
    els.aiChatInput?.focus();
    return;
  }
  if (criteriaOverride && !Object.keys(criteriaOverride).length) {
    clearAiChatFilter();
    return;
  }
  if (!state.vision.status?.configured) {
    showToast("Bắt buộc gắn Gemini API Key (AI Lớp 2) trước khi lọc ảnh.", "warning");
    await openProModal(true);
    return;
  }
  const useVision = true;
  els.btnAiChatSubmit.disabled = true;
  els.btnAiChatSubmit.textContent = "Đang nhìn...";
  try {
    if (useVision) {
      let finalRes = null;
      let updatedItems = null;
      let finalSummary = null;
      state.vision.busy = true;
      els.aiChatResultBar.hidden = false;
      els.aiInsightBar?.classList.add("ai-chat-active");
      els.aiChatReply.classList.remove("is-empty");
      els.aiChatReply.textContent = "Đang lọc metadata & chuẩn bị ảnh cho AI Vision...";
      await API.chatFilterVisionStream(
        {
          scan_id: state.scan.scan_id,
          query,
          criteria_override: criteriaOverride,
          folder_name_override: null,
          model: state.vision.status?.model || null,
          use_vision: true,
        },
        (evt) => {
          if (evt.type === "stage") {
            const note = evt.truncated_count > 0 ? ` (giới hạn ${evt.to_inspect} đầu)` : "";
            els.aiChatReply.textContent = evt.cache_fast_path
              ? `Trợ lý AI: đang lọc siêu tốc từ cache (${evt.cached_hits} ảnh)${note}...`
              : `AI Vision (${evt.model}): đang nhìn ${evt.to_inspect} ảnh${note}...`;
          } else if (evt.type === "progress") {
            els.aiChatReply.textContent = evt.cache_fast_path
              ? `Đã lọc cache ${evt.done}/${evt.total} tệp · khớp ${evt.matched_so_far}...`
              : `Đã nhìn ${evt.done}/${evt.total} ảnh · khớp ${evt.matched_so_far} tệp...`;
          } else if (evt.type === "error") {
            throw new Error(evt.message);
          } else if (evt.type === "result") {
            finalRes = evt.response;
            updatedItems = evt.updated_items || null;
            finalSummary = evt.summary || null;
          }
        }
      );
      if (updatedItems || finalSummary) {
        mergeUpdatedScanItems(updatedItems, finalSummary);
        renderHeaderStats();
      }
      if (finalRes) {
        if (criteriaOverride && !finalRes.understood) {
          clearAiChatFilter();
          return;
        }
        applyAiChatResult(finalRes);
        refreshVisionStatus();
      }
    } else {
      const res = await API.chatFilter(state.scan.scan_id, query, criteriaOverride, null);
      if (criteriaOverride && !res.understood) {
        clearAiChatFilter();
        return;
      }
      applyAiChatResult(res);
    }
  } catch (err) {
    showToast(err.message || "Lỗi xử lý lệnh lọc AI.", "error");
    syncAiChatBarUI();
  } finally {
    state.vision.busy = false;
    els.btnAiChatSubmit.disabled = state.isSorting;
    els.btnAiChatSubmit.textContent = "Lọc AI";
    syncVisionModeUI();
  }
}

async function requestPlan(mode, dateGranularity = "month") {
  if (!state.scan) return;
  state.strategyMode = mode;
  state.dateGranularity = dateGranularity;
  resetAiChatState(false, false);

  document.querySelectorAll(".strategy-btn").forEach((btn) => {
    const active = btn.dataset.mode === mode;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-selected", String(active));
  });
  els.granularityBar.hidden = mode !== "date";
  document.querySelectorAll(".gran-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.gran === dateGranularity);
  });

  try {
    const plan = await API.suggest(
      state.scan.scan_id,
      mode,
      dateGranularity,
      state.proOptions.isolateDuplicates
    );
    state.plan = plan;
    state.isSortedDone = false;
    state.receivedByFolder = {};
    state.createdFolderPaths = {};
    state.latestVerification = null;
    rebuildFileToFolderMap();
    els.aiSummaryText.textContent = plan.ai_summary;
    renderCurrentView();
    renderFoldersList();
    updateCenterHub();
  } catch (err) {
    showToast(err.message || "Lỗi khi tạo gợi ý AI.", "error");
  }
}

function renderHeaderStats() {
  const s = state.scan?.summary;
  if (!s) return;
  els.statTotal.textContent = s.total_files;
  els.statImages.textContent = s.image_count;
  els.statVideos.textContent = s.video_count;
  els.statSize.textContent = formatBytes(s.total_size_bytes);

  const cachePct = s.total_files > 0 ? Math.round(((s.cache_hits || 0) / s.total_files) * 100) : 0;
  els.scanSpeedChip.hidden = false;
  els.scanSpeedChip.textContent =
    cachePct > 0
      ? `${s.scan_duration_ms}ms · Cache ${cachePct}%`
      : `${s.scan_duration_ms}ms · Đa luồng`;

  const dupExtra = s.dup_extra_count || 0;
  els.filterDup.hidden = dupExtra === 0;
  els.dupFilterCount.textContent = String(dupExtra);

  const qualCount = (s.blurry_count || 0) + (s.dark_count || 0);
  els.filterBlur.hidden = qualCount === 0;
  els.qualityFilterCount.textContent = String(qualCount);

  const revCount = s.review_needed_count || 0;
  els.filterReview.hidden = revCount === 0;
  els.reviewFilterCount.textContent = String(revCount);
  els.auditBadge.hidden = revCount === 0;
  els.auditBadge.textContent = String(revCount);

  if (
    (revCount === 0 && state.mediaFilter === "review") ||
    (dupExtra === 0 && state.mediaFilter === "dup") ||
    (qualCount === 0 && state.mediaFilter === "quality")
  ) {
    state.mediaFilter = "all";
    document.querySelectorAll(".filter-pill").forEach((p) => p.classList.toggle("active", p.dataset.filter === "all"));
  }

  updateDedupCta();
  syncVisionModeUI();

  els.formatChips.innerHTML = "";
  const entries = Object.entries(s.format_counts || {}).slice(0, 6);
  for (const [fmt, count] of entries) {
    const chip = document.createElement("span");
    chip.className = "fmt-mini-chip";
    chip.textContent = `${fmt}: ${count}`;
    els.formatChips.appendChild(chip);
  }
}

function getFilteredItems() {
  const items = state.scan?.items || [];
  const q = state.searchQuery.trim().toLowerCase();
  const af = state.advFilters;
  const nowMs = Date.now();
  const MB = 1024 * 1024;

  const filtered = items.filter((it) => {
    // 0. AI Chat Layer 1 filter
    if (state.aiChat.active && state.aiChat.matchedIds !== null && !state.aiChat.matchedIds.has(it.id)) return false;

    // 1. Quick filter pills
    if (state.mediaFilter === "image" && it.media_type !== "image") return false;
    if (state.mediaFilter === "video" && it.media_type !== "video") return false;
    if (state.mediaFilter === "sony" && it.device_brand !== "sony" && ![".arw", ".dng", ".cr2", ".nef", ".raw"].includes(it.ext)) return false;
    if (state.mediaFilter === "iphone" && it.device_brand !== "iphone") return false;
    if (state.mediaFilter === "dup" && !(it.dup_group_id && !it.dup_keep_best)) return false;
    if (state.mediaFilter === "quality" && !(it.quality_flags && it.quality_flags.length > 0)) return false;
    if (state.mediaFilter === "review" && !it.review_needed) return false;

    // 2. Multi-facet drawer filters
    if (af.formats.size > 0 && !af.formats.has(it.format_label)) return false;
    if (af.device && it.device_display !== af.device) return false;
    if (af.lens && it.lens_model !== af.lens) return false;
    if (af.city === "__has_gps__" && !it.city) return false;
    else if (af.city === "__no_gps__" && it.city) return false;
    else if (af.city && af.city !== "__has_gps__" && af.city !== "__no_gps__" && it.city !== af.city) return false;

    if (af.sizeBracket === "lt1" && it.size_bytes >= MB) return false;
    if (af.sizeBracket === "1to5" && (it.size_bytes < MB || it.size_bytes > 5 * MB)) return false;
    if (af.sizeBracket === "5to20" && (it.size_bytes < 5 * MB || it.size_bytes > 20 * MB)) return false;
    if (af.sizeBracket === "gt20" && it.size_bytes <= 20 * MB) return false;

    if (af.orientation) {
      const w = it.width || 0;
      const h = it.height || 0;
      if (af.orientation === "landscape" && !(w > h && h > 0)) return false;
      if (af.orientation === "portrait" && !(h > w && w > 0)) return false;
      if (af.orientation === "square" && !(w > 0 && h > 0 && Math.abs(w - h) / Math.max(w, h) <= 0.1)) return false;
      if (af.orientation === "4k" && Math.max(w, h) < 3840) return false;
    }

    if (af.datePreset) {
      const tMs = new Date(it.taken_at).getTime();
      if (af.datePreset === "7d" && !(nowMs - tMs <= 7 * 86400 * 1000)) return false;
      if (af.datePreset === "30d" && !(nowMs - tMs <= 30 * 86400 * 1000)) return false;
      if (af.datePreset === "2026" && !String(it.taken_at).startsWith("2026")) return false;
      if (af.datePreset === "no_exif" && it.date_source !== "file_mtime") return false;
    }
    if (af.dateFrom && String(it.taken_at).slice(0, 10) < af.dateFrom) return false;
    if (af.dateTo && String(it.taken_at).slice(0, 10) > af.dateTo) return false;

    if (af.flags.size > 0) {
      // OR across selected status flags so presets like "Trùng & mờ" work naturally
      const matchAny = [...af.flags].some((fl) => {
        if (fl === "raw_jpg") return it.pair_kind === "raw_jpg";
        if (fl === "live_photo") return it.pair_kind === "live_photo";
        if (fl === "sidecar") return Boolean(it.sidecar_path);
        if (fl === "exact_dup") return Boolean(it.dup_group_id && it.dup_kind === "exact");
        if (fl === "near_dup") return Boolean(it.dup_group_id && it.dup_kind === "near_dup");
        if (fl === "blurry") return Boolean(it.quality_flags?.includes("blurry"));
        if (fl === "dark") return Boolean(it.quality_flags?.includes("dark"));
        if (fl === "review") return Boolean(it.review_needed);
        return false;
      });
      if (!matchAny) return false;
    }

    // 3. Free-text search
    if (!q) return true;
    const hay = [
      it.filename,
      it.city,
      it.location_name,
      it.content_category,
      it.format_label,
      it.device_display,
      it.lens_model,
      it.taken_at,
      ...(it.quality_flags || []).map((f) => (f === "blurry" ? "mờ blurry" : "tối dark")),
      it.dup_group_id ? "trùng burst duplicate" : "",
      ...(it.ai_tags || []),
    ]
      .join(" ")
      .toLowerCase();
    return hay.includes(q);
  });

  // 4. Sort comparator
  filtered.sort((a, b) => {
    switch (state.sortBy) {
      case "oldest":
        return String(a.taken_at).localeCompare(String(b.taken_at));
      case "largest":
        return (b.size_bytes || 0) - (a.size_bytes || 0);
      case "smallest":
        return (a.size_bytes || 0) - (b.size_bytes || 0);
      case "sharpest":
        return (b.sharpness_score ?? -1) - (a.sharpness_score ?? -1);
      case "blurriest":
        return (a.sharpness_score ?? 999) - (b.sharpness_score ?? 999);
      case "name":
        return a.filename.localeCompare(b.filename, "vi");
      case "newest":
      default:
        return String(b.taken_at).localeCompare(String(a.taken_at));
    }
  });

  return filtered;
}

function buildMediaCardElement(item) {
  const targetFolder = state.fileToFolder[item.id];
  const card = document.createElement("article");
  card.className = `media-card${state.selectedIds.has(item.id) ? " selected" : ""}`;
  card.dataset.id = item.id;
  card.draggable = !state.isSorting;
  card.setAttribute("role", "listitem");

  const pairDesc = item.pair_kind === "raw_jpg" ? " · Cặp RAW+JPG" : item.pair_kind === "live_photo" ? " · Live Photo" : "";
  const blurDesc = item.quality_flags?.includes("blurry") ? " · Hơi mờ" : "";
  const dupDesc = item.dup_group_id && !item.dup_keep_best ? " · Trùng/Burst" : "";
  const visDesc = item.vision_caption ? `\nAI Vision: ${item.vision_caption}` : "";
  const learnDesc = item.learned_reason ? `\n${item.learned_reason}` : "";
  card.title = `${item.filename}${item.device_display ? " (" + item.device_display + ")" : ""}${pairDesc}${blurDesc}${dupDesc}${visDesc}${learnDesc}\n${targetFolder ? "→ " + targetFolder.name : "Chưa chọn thư mục"}`;

  const durText = item.media_type === "video" && item.duration_seconds ? formatDuration(item.duration_seconds) : "";
  const metaRight = item.city || getShortCategoryLabel(item.content_category);

  const rightBadges = [];
  if (item.media_type === "video") {
    rightBadges.push(
      `<span class="video-badge">
        <svg viewBox="0 0 12 12" fill="currentColor"><polygon points="2,1 11,6 2,11"/></svg>
        ${escapeHtml(durText || "VID")}
      </span>`
    );
  }
  if (item.pair_kind === "raw_jpg") {
    rightBadges.push(`<span class="pair-badge">RAW+JPG</span>`);
  } else if (item.pair_kind === "live_photo") {
    rightBadges.push(`<span class="pair-badge live">LIVE</span>`);
  }
  if (item.dup_group_id && !item.dup_keep_best) {
    rightBadges.push(`<span class="dup-badge">Trùng</span>`);
  } else if (item.quality_flags?.includes("blurry")) {
    rightBadges.push(`<span class="blur-badge">Hơi mờ</span>`);
  } else if (item.review_needed) {
    rightBadges.push(`<span class="review-flag-badge">Duyệt</span>`);
  }

  const visionDot = item.vision_analyzed
    ? `<span class="media-vision-dot" title="Đã phân tích bằng AI Vision Lớp 2">AI</span>`
    : "";
  const learnedDot = item.learned_target_folder
    ? `<span class="media-learned-dot" title="${escapeHtml(item.learned_reason || "Đã học từ chỉnh sửa trước")}">Đã học</span>`
    : "";

  card.innerHTML = `
    <img class="media-thumb" src="${escapeHtml(item.thumbnail_url)}" alt="${escapeHtml(item.filename)}" loading="lazy" draggable="false" />
    <div class="media-top-badges">
      <span class="ext-badge">${escapeHtml(item.format_label)}${visionDot}${learnedDot}</span>
      <div class="media-badge-right">${rightBadges.join("")}</div>
    </div>
    <div class="media-overlay">
      <div class="media-card-meta">
        <span class="media-date">${escapeHtml(formatShortDate(item.taken_at))}</span>
        <span class="media-loc">${escapeHtml(metaRight)}</span>
      </div>
      <div class="media-name">${escapeHtml(item.filename)}</div>
    </div>
    ${
      targetFolder
        ? `<span class="media-folder-dot" style="background:${escapeHtml(targetFolder.accent_color)}" title="Sẽ chuyển vào: ${escapeHtml(targetFolder.name)}"></span>`
        : ""
    }
  `;

  card.addEventListener("mouseenter", () => {
    if (state.isSorting) return;
    const fld = state.fileToFolder[item.id];
    if (!fld) return;
    const fldEl = els.foldersList.querySelector(`.folder-card[data-folder-id="${fld.id}"]`);
    document.querySelectorAll(".folder-card").forEach((el) => {
      el.classList.toggle("highlighted", el.dataset.folderId === fld.id);
    });
    choreographer.clearPreviewArcs();
    if (fldEl) choreographer.drawPreviewArc(card, fldEl, fld.accent_color || "#d94e28");
  });

  card.addEventListener("mouseleave", () => {
    document.querySelectorAll(".folder-card.highlighted").forEach((el) => el.classList.remove("highlighted"));
    choreographer.clearPreviewArcs();
  });

  card.addEventListener("dragstart", (e) => {
    if (state.isSorting) {
      e.preventDefault();
      return;
    }
    const ids = state.selectedIds.has(item.id) ? Array.from(state.selectedIds) : [item.id];
    state.dragIds = ids;
    card.classList.add("dragging");
    e.dataTransfer.effectAllowed = "move";
    e.dataTransfer.setData("text/plain", ids.join(","));
  });

  card.addEventListener("dragend", () => {
    card.classList.remove("dragging");
    state.dragIds = [];
    document.querySelectorAll(".folder-card.drag-over").forEach((f) => f.classList.remove("drag-over"));
  });

  card.addEventListener("click", (e) => {
    if (state.isSorting) return;
    if (e.ctrlKey || e.metaKey || e.shiftKey) {
      e.preventDefault();
      if (state.selectedIds.has(item.id)) state.selectedIds.delete(item.id);
      else state.selectedIds.add(item.id);
      card.classList.toggle("selected", state.selectedIds.has(item.id));
      updateSelectionBadge();
      return;
    }
    openInspector(item.id);
  });

  return card;
}

function appendNextMediaChunk() {
  const start = state.renderedCount;
  const end = Math.min(state.filteredCache.length, start + PAGE_SIZE);
  const frag = document.createDocumentFragment();
  for (let i = start; i < end; i++) {
    frag.appendChild(buildMediaCardElement(state.filteredCache[i]));
  }
  els.mediaGrid.appendChild(frag);
  state.renderedCount = end;
  els.gridSentinel.hidden = state.renderedCount >= state.filteredCache.length;
}

function appendNextTimelineChunk() {
  const start = state.renderedCount;
  const end = Math.min(state.filteredCache.length, start + PAGE_SIZE);
  for (let i = start; i < end; i++) {
    const it = state.filteredCache[i];
    const dayKey = String(it.taken_at || "").slice(0, 10) || "unknown";
    let entry = timelineDayGrids.get(dayKey);
    if (!entry) {
      const sec = document.createElement("div");
      const hdr = document.createElement("div");
      hdr.className = "timeline-group-header";
      const labelSpan = document.createElement("span");
      const countSpan = document.createElement("span");
      countSpan.className = "panel-count";
      hdr.appendChild(labelSpan);
      hdr.appendChild(countSpan);
      const grid = document.createElement("div");
      grid.className = "timeline-group-grid";
      sec.appendChild(hdr);
      sec.appendChild(grid);
      els.mediaTimeline.appendChild(sec);
      entry = { labelSpan, countSpan, grid, count: 0, cities: new Set() };
      timelineDayGrids.set(dayKey, entry);
    }
    entry.count += 1;
    if (it.city) entry.cities.add(it.city);
    const cityList = [...entry.cities];
    entry.labelSpan.textContent = `${formatShortDate(dayKey)}${cityList.length ? " — " + cityList.join(", ") : ""}`;
    entry.countSpan.textContent = `${entry.count} tệp`;
    entry.grid.appendChild(buildMediaCardElement(it));
  }
  state.renderedCount = end;
  els.gridSentinel.hidden = state.renderedCount >= state.filteredCache.length;
}

function renderMapView(items) {
  els.mediaMap.innerHTML = "";
  const geoItems = items.filter((it) => it.gps_lat !== null && it.gps_lon !== null);
  if (geoItems.length === 0) {
    els.mediaMap.innerHTML = `<div class="empty-folder-state"><p>Không có ảnh/video nào chứa tọa độ GPS trong bộ lọc hiện tại.</p></div>`;
    return;
  }

  // Group by city
  const byCity = new Map();
  for (const it of geoItems) {
    const key = it.city || `${it.gps_lat.toFixed(1)}, ${it.gps_lon.toFixed(1)}`;
    if (!byCity.has(key)) byCity.set(key, { name: key, lat: it.gps_lat, lon: it.gps_lon, items: [] });
    byCity.get(key).items.push(it);
  }

  // Offline stylized Vietnam map frame (lon 101.5..110.5, lat 8.0..23.6)
  const projX = (lon) => 60 + ((lon - 101.5) / (110.5 - 101.5)) * 280;
  const projY = (lat) => 24 + ((23.6 - lat) / (23.6 - 8.0)) * 262;
  const inVN = (lat, lon) => lat >= 7.5 && lat <= 24.0 && lon >= 101.0 && lon <= 111.0;

  const pinsSvg = [];
  for (const grp of byCity.values()) {
    if (!inVN(grp.lat, grp.lon)) continue;
    const x = projX(grp.lon);
    const y = projY(grp.lat);
    let tx = x + 12;
    let ty = y + 4;
    let anchor = "start";
    const lower = grp.name.toLowerCase();
    if (lower.includes("hồ chí minh") || lower.includes("sài gòn")) {
      tx = x - 12;
      ty = y - 8;
      anchor = "end";
    } else if (lower.includes("phú quốc")) {
      tx = x;
      ty = y + 22;
      anchor = "middle";
    } else if (lower.includes("đà lạt")) {
      tx = x + 13;
      ty = y - 2;
      anchor = "start";
    }
    pinsSvg.push(`
      <g class="map-pin-group" data-city="${escapeHtml(grp.name)}">
        <circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="15" fill="rgba(217,78,40,0.18)" />
        <circle class="map-pin-dot" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="7.5" fill="#D94E28" stroke="#FFFFFF" stroke-width="2" />
        <text x="${tx.toFixed(1)}" y="${ty.toFixed(1)}" text-anchor="${anchor}" font-size="11" font-weight="700" fill="var(--ink)" stroke="rgba(255,255,255,0.72)" stroke-width="2.5" paint-order="stroke">${escapeHtml(grp.name)} (${grp.items.length})</text>
      </g>
    `);
  }

  const wrap = document.createElement("div");
  wrap.className = "map-canvas-wrap";
  wrap.innerHTML = `
    <svg class="map-svg" viewBox="0 0 420 310" xmlns="http://www.w3.org/2000/svg">
      <rect class="map-svg-bg" width="420" height="310" />
      <!-- Stylized Vietnam landmass silhouette -->
      <path class="map-land" d="M135,28 L175,24 L212,48 L228,72 L202,94 L196,120 L226,144 L256,162 L272,188 L266,220 L248,242 L212,258 L194,274 L172,262 L182,238 L168,218 L196,204 L218,188 L214,160 L182,134 L162,102 L140,74 L124,48 Z" />
      <!-- Phu Quoc -->
      <ellipse class="map-land" cx="136" cy="249" rx="5" ry="9" />
      ${pinsSvg.join("")}
    </svg>
  `;
  els.mediaMap.appendChild(wrap);

  const cityBar = document.createElement("div");
  cityBar.className = "map-city-bar";
  for (const grp of [...byCity.values()].sort((a, b) => b.items.length - a.items.length)) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "map-city-btn";
    btn.textContent = `${grp.name} · ${grp.items.length} tệp`;
    btn.addEventListener("click", () => {
      state.searchQuery = grp.name;
      els.mediaSearch.value = grp.name;
      setViewMode("grid");
    });
    cityBar.appendChild(btn);
  }
  els.mediaMap.appendChild(cityBar);

  wrap.querySelectorAll(".map-pin-group").forEach((g) => {
    g.addEventListener("click", () => {
      const city = g.dataset.city;
      state.searchQuery = city;
      els.mediaSearch.value = city;
      setViewMode("grid");
    });
  });
}

function setViewMode(mode) {
  state.viewMode = mode;
  document.querySelectorAll(".view-btn").forEach((b) => b.classList.toggle("active", b.dataset.view === mode));
  renderCurrentView();
}

function renderCurrentView() {
  const items = getFilteredItems();
  const totalAll = state.scan?.items?.length || 0;
  state.filteredCache = items;
  state.renderedCount = 0;
  els.sourceCountBadge.textContent = items.length < totalAll ? `${items.length} / ${totalAll} tệp` : `${items.length} tệp`;
  gridObserver.disconnect();
  els.mediaGrid.innerHTML = "";
  els.mediaTimeline.innerHTML = "";
  timelineDayGrids.clear();
  els.mediaMap.innerHTML = "";

  if (state.isSortedDone && state.opMode === "move") {
    els.mediaGrid.hidden = true;
    els.mediaTimeline.hidden = true;
    els.mediaMap.hidden = true;
    els.gridSentinel.hidden = true;
    els.emptyFolderState.hidden = true;
    els.sortedEmptyState.hidden = false;
    return;
  }

  els.sortedEmptyState.hidden = true;
  if (items.length === 0) {
    els.mediaGrid.hidden = true;
    els.mediaTimeline.hidden = true;
    els.mediaMap.hidden = true;
    els.gridSentinel.hidden = true;
    const emptyP = els.emptyFolderState.querySelector("p");
    if (emptyP) {
      emptyP.textContent =
        state.aiChat.active && state.aiChat.relaxedHint
          ? state.aiChat.relaxedHint
          : "Không có ảnh hoặc video nào khớp với bộ lọc hiện tại.";
    }
    els.emptyFolderState.hidden = false;
    return;
  }

  els.emptyFolderState.hidden = true;
  els.mediaGrid.hidden = state.viewMode !== "grid";
  els.mediaTimeline.hidden = state.viewMode !== "timeline";
  els.mediaMap.hidden = state.viewMode !== "map";
  els.gridSentinel.hidden = true;

  if (state.viewMode === "grid") {
    appendNextMediaChunk();
    if (state.renderedCount < state.filteredCache.length) {
      gridObserver.observe(els.gridSentinel);
    }
  } else if (state.viewMode === "timeline") {
    appendNextTimelineChunk();
    if (state.renderedCount < state.filteredCache.length) {
      gridObserver.observe(els.gridSentinel);
    }
  } else {
    renderMapView(items);
  }
}

function renderFoldersList() {
  const folders = state.plan?.folders || [];
  const enabledCount = folders.filter((f) => f.enabled).length;
  const gate = getVisionOrganizeGate();

  els.foldersList.innerHTML = "";

  if (!gate.configured && !state.isSortedDone) {
    els.folderCountBadge.textContent = "Đã khóa";
    els.btnToggleAllFolders.textContent = "Chọn tất cả";
    els.btnAuditPlan.disabled = true;

    const card = document.createElement("div");
    card.className = "vision-gate-card";
    const tipHtml = state.desktop.active
      ? `Trong bản Desktop, key được lưu vĩnh viễn vào <strong>Windows Credential Manager + %APPDATA%\\LocHinhAnhPro</strong> (không cần chạy <code>setup_key.bat</code>).`
      : `Khuyên dùng: chạy <strong>setup_key.bat</strong> (Windows) hoặc <strong>./setup_key.sh</strong> (macOS/Linux) để lưu key vĩnh viễn ngoài trình duyệt.`;
    card.innerHTML = `
      <div class="vision-gate-icon" aria-hidden="true">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
          <rect x="3" y="11" width="18" height="11" rx="2" ry="2" />
          <path d="M7 11V7a5 5 0 0 1 10 0v4" />
        </svg>
      </div>
      <h3>Đã tắt phân loại Lớp 1</h3>
      <p>Để tránh xếp nhầm ảnh, ứng dụng <strong>chỉ cho phép phân loại</strong> khi đã bật <strong>AI Lớp 2 (Gemini Vision)</strong> nhìn nội dung ảnh thật.</p>
      <div class="vision-gate-actions">
        <button type="button" class="primary-solid-btn" id="btn-gate-open-key">Gắn Gemini API Key ngay</button>
        <button type="button" class="subtle-action-btn" id="btn-gate-get-key">Lấy API Key miễn phí</button>
      </div>
      <div class="vision-gate-tip">${tipHtml}</div>
    `;
    card.querySelector("#btn-gate-open-key")?.addEventListener("click", () => openProModal(true));
    card.querySelector("#btn-gate-get-key")?.addEventListener("click", () => openExternalUrl("https://aistudio.google.com/apikey"));
    els.foldersList.appendChild(card);
    return;
  }

  els.folderCountBadge.textContent = `${enabledCount} thư mục`;
  els.btnToggleAllFolders.textContent = enabledCount === folders.length && folders.length > 0 ? "Bỏ chọn hết" : "Chọn tất cả";
  els.btnAuditPlan.disabled = folders.length === 0 || state.isSorting || state.isSortedDone;

  if (gate.code === "incomplete" && !state.isSortedDone) {
    const banner = document.createElement("div");
    banner.className = "vision-gate-banner";
    banner.innerHTML = `
      <span>Còn ${gate.missing}/${gate.total} tệp chưa được AI Lớp 2 nhìn thật.</span>
      <button type="button" class="primary-solid-btn" id="btn-gate-scan-missing">Nhìn nốt ${gate.missing} tệp</button>
    `;
    banner.querySelector("#btn-gate-scan-missing")?.addEventListener("click", () => runVisionIndex(false, null, false));
    els.foldersList.appendChild(banner);
  }

  const itemMap = new Map((state.scan?.items || []).map((it) => [it.id, it]));

  for (const folder of folders) {
    const card = document.createElement("article");
    const isSortedFolder = Boolean(state.createdFolderPaths[folder.id]);
    const isAiChatFolder = Boolean(folder.is_ai_chat);
    card.className = `folder-card${isAiChatFolder ? " ai-chat-folder" : ""}${folder.enabled ? "" : " disabled-folder"}${isSortedFolder ? " clickable-peek" : " clickable-preview"}`;
    card.dataset.folderId = folder.id;
    card.style.setProperty("--folder-accent", folder.accent_color || "#235789");
    card.setAttribute("role", "listitem");

    const received = state.receivedByFolder[folder.id] || 0;
    const thumbs = folder.file_ids
      .slice(0, 4)
      .map((fid) => itemMap.get(fid)?.thumbnail_url)
      .filter(Boolean);
    const totalBytes = folder.file_ids.reduce((acc, fid) => acc + (itemMap.get(fid)?.size_bytes || 0), 0);

    const extraChips = [];
    if (isAiChatFolder) {
      extraChips.push(`<span class="folder-tag-chip ai-chat">Trợ lý AI</span>`);
    }
    if (folder.has_raw_and_jpg && state.proOptions.splitRawJpg) {
      extraChips.push(`<span class="folder-tag-chip">RAW/JPG</span>`);
    }
    if (folder.file_ids.length >= 12) {
      extraChips.push(`<span class="folder-tag-chip crowd" title="Thư mục khá đông tệp">Khá nhiều</span>`);
    }

    card.innerHTML = `
      <div class="folder-top-row">
        <input class="folder-check" type="checkbox" ${folder.enabled ? "checked" : ""} ${state.isSorting ? "disabled" : ""} aria-label="Chọn thư mục ${escapeHtml(folder.name)}" />
        <div class="folder-icon-box" aria-hidden="true">${getFolderIconSvg(folder.icon_key)}</div>
        <div class="folder-name-wrap">
          <input class="folder-name-input" type="text" value="${escapeHtml(folder.name)}" ${state.isSorting ? "disabled" : ""} aria-label="Tên thư mục đích" title="Bấm để đổi tên thư mục" />
        </div>
        <div class="folder-stats-col">
          <span class="folder-count-chip">${folder.file_ids.length} tệp</span>
          <span class="folder-size-text">${formatBytes(totalBytes)}${extraChips.join("")}</span>
        </div>
      </div>
      <div class="folder-bottom-row">
        <p class="folder-reason" title="${escapeHtml(folder.reason)}">${escapeHtml(folder.reason)}</p>
        <div class="folder-mosaic">
          ${thumbs.map((url) => `<img class="mosaic-thumb" src="${escapeHtml(url)}" alt="" loading="lazy" />`).join("")}
        </div>
      </div>
      <div class="folder-received-bar" ${received > 0 ? "" : "hidden"}>
        <span>Đã nhận: <strong class="received-num">${received}</strong> / ${folder.file_ids.length} tệp</span>
        <span class="peek-hint">${isSortedFolder ? "Bấm xem / chuyển →" : ""}</span>
      </div>
    `;

    const checkbox = card.querySelector(".folder-check");
    const nameInput = card.querySelector(".folder-name-input");

    checkbox.addEventListener("click", (e) => e.stopPropagation());
    checkbox.addEventListener("change", () => {
      folder.enabled = checkbox.checked;
      rebuildFileToFolderMap();
      card.classList.toggle("disabled-folder", !folder.enabled);
      updateCenterHub();
      renderCurrentView();
      const nowEnabled = (state.plan?.folders || []).filter((f) => f.enabled).length;
      els.folderCountBadge.textContent = `${nowEnabled} thư mục`;
      els.btnToggleAllFolders.textContent = nowEnabled === state.plan.folders.length ? "Bỏ chọn hết" : "Chọn tất cả";
    });

    nameInput.addEventListener("click", (e) => e.stopPropagation());
    nameInput.addEventListener("input", () => {
      folder.name = nameInput.value;
      if (folder.id === state.aiChat.folderId && state.aiChat.aiFolderObj) {
        state.aiChat.aiFolderObj.name = folder.name;
      }
    });
    nameInput.addEventListener("blur", () => {
      if (!nameInput.value.trim()) {
        nameInput.value = folder.original_name;
        folder.name = folder.original_name;
      } else {
        folder.name = nameInput.value.trim();
      }
      if (folder.id === state.aiChat.folderId && state.aiChat.aiFolderObj) {
        state.aiChat.aiFolderObj.name = folder.name;
      }
    });

    // Hover highlights + SVG Arc preview
    card.addEventListener("mouseenter", () => {
      if (state.isSorting || state.isSortedDone) return;
      const set = new Set(folder.file_ids);
      choreographer.clearPreviewArcs();
      let drawn = 0;
      document.querySelectorAll(".media-card").forEach((el) => {
        const hit = set.has(el.dataset.id);
        el.classList.toggle("highlighted", hit);
        el.classList.toggle("dimmed", !hit);
        if (hit && drawn < 3) {
          choreographer.drawPreviewArc(el, card, folder.accent_color || "#235789");
          drawn += 1;
        }
      });
    });

    card.addEventListener("mouseleave", () => {
      document.querySelectorAll(".media-card").forEach((el) => el.classList.remove("highlighted", "dimmed"));
      choreographer.clearPreviewArcs();
    });

    // Drag-and-drop drop zone
    card.addEventListener("dragover", (e) => {
      if (state.isSorting || state.isSortedDone) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = "move";
      card.classList.add("drag-over");
    });

    card.addEventListener("dragleave", () => {
      card.classList.remove("drag-over");
    });

    card.addEventListener("drop", (e) => {
      e.preventDefault();
      card.classList.remove("drag-over");
      if (state.isSorting || state.isSortedDone) return;
      const raw = e.dataTransfer.getData("text/plain") || "";
      const ids = state.dragIds.length > 0 ? state.dragIds : raw.split(",").filter(Boolean);
      if (ids.length > 0) {
        reassignMultipleToFolder(ids, folder.id);
      }
    });

    card.addEventListener("click", () => {
      if (state.isSorting) return;
      const realPath = state.createdFolderPaths[folder.id];
      if (realPath) {
        openFolderPeek(folder.name, realPath);
      } else {
        openPreSortFolderPreview(folder);
      }
    });

    els.foldersList.appendChild(card);
  }
}

function updateCenterHub() {
  const folders = (state.plan?.folders || []).filter((f) => f.enabled && f.file_ids.length > 0);
  const totalFiles = folders.reduce((sum, f) => sum + f.file_ids.length, 0);

  if (state.isSorting) return;

  if (state.isSortedDone) {
    els.btnStartSort.classList.remove("is-sorting");
    els.btnStartSort.classList.add("is-done");
    els.btnStartSort.disabled = true;
    els.heroBtnIcon.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>`;
    els.heroBtnLabel.innerHTML = "Hoàn tất!";
    els.heroBtnProgress.hidden = false;
    els.heroBtnProgress.textContent = `${totalFiles} / ${totalFiles}`;
    setProgressRing(1, "var(--sage)");
    els.hubSummary.textContent = `Đã xếp vào ${folders.length} thư mục`;
    els.hubOpHint.textContent = "Đã kiểm chứng SHA-256 & sẵn sàng Hoàn tác";
    return;
  }

  const gate = getVisionOrganizeGate();
  if (!gate.ready) {
    els.btnStartSort.classList.remove("is-sorting", "is-done");
    els.btnStartSort.classList.add("vision-locked");
    els.btnStartSort.disabled = true;
    els.heroBtnIcon.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>`;
    els.heroBtnProgress.hidden = true;
    setProgressRing(gate.total > 0 ? gate.analyzed / gate.total : 0, "#d97706");
    if (gate.code === "no_key") {
      els.heroBtnLabel.innerHTML = "Cần bật<br />AI Lớp 2";
      els.hubSummary.textContent = "Chưa gắn Gemini API Key";
      els.hubOpHint.textContent = "Bấm nút AI Lớp 2 hoặc chạy setup_key.bat";
    } else if (gate.code === "analyzing") {
      els.heroBtnLabel.innerHTML = "AI đang<br />nhìn ảnh...";
      els.hubSummary.textContent = `Đang phân tích ${gate.analyzed}/${gate.total} tệp`;
      els.hubOpHint.textContent = "Vui lòng đợi AI Lớp 2 xem xong";
    } else {
      els.heroBtnLabel.innerHTML = "Chưa nhìn<br />đủ ảnh AI";
      els.hubSummary.textContent = `Còn ${gate.missing}/${gate.total} tệp chưa nhìn`;
      els.hubOpHint.textContent = `Bấm "Nhìn tiếp (+${gate.missing})" ở thanh trên`;
    }
    return;
  }

  els.btnStartSort.classList.remove("is-sorting", "is-done", "vision-locked");
  els.btnStartSort.disabled = totalFiles === 0;
  els.heroBtnIcon.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><polygon points="5 3 19 12 5 21 5 3" fill="currentColor" stroke="none"/></svg>`;
  els.heroBtnLabel.innerHTML = "Bắt đầu<br />phân loại";
  els.heroBtnProgress.hidden = true;
  setProgressRing(0, "var(--accent)");
  els.hubSummary.textContent = totalFiles > 0 ? `${totalFiles} tệp → ${folders.length} thư mục` : "Chưa có tệp nào được chọn";
  els.hubOpHint.textContent =
    state.opMode === "copy"
      ? `Sao chép · AI Lớp 2 (${gate.analyzed}/${gate.total})`
      : `Di chuyển · AI Lớp 2 (${gate.analyzed}/${gate.total})`;
}

function setControlsLocked(locked) {
  els.btnOpenFolder.disabled = locked;
  els.btnProOptions.disabled = locked;
  els.btnRescan.disabled = locked;
  els.modeMove.disabled = locked;
  els.modeCopy.disabled = locked;
  els.toggleRecursive.disabled = locked;
  els.btnToggleAllFolders.disabled = locked;
  els.btnAuditPlan.disabled = locked || state.isSortedDone;
  document.querySelectorAll(".strategy-btn, .gran-btn, .ai-example-pill").forEach((b) => {
    b.disabled = locked;
  });
  if (els.aiChatInput) els.aiChatInput.disabled = locked;
  if (els.btnAiChatSubmit) els.btnAiChatSubmit.disabled = locked;
  if (els.btnAiChatClear) els.btnAiChatClear.disabled = locked;
  if (els.btnAiChatScope) els.btnAiChatScope.disabled = locked || !state.aiChat.folderId;
  if (els.btnVisionMode) els.btnVisionMode.disabled = locked;
  if (els.btnVisionIndex) els.btnVisionIndex.disabled = locked || state.vision.busy || !state.scan;
  els.btnUndo.disabled = locked || !state.latestUndoJob;
}

function reassignMultipleToFolder(fileIds, newFolderId) {
  if (!fileIds.length || !state.plan?.folders) return;
  const itemMap = new Map((state.scan?.items || []).map((x) => [x.id, x]));
  const moveSet = new Set();

  for (const fid of fileIds) {
    const item = itemMap.get(fid);
    if (!item) continue;
    if (item.pair_group_id) {
      for (const m of state.scan.items) {
        if (m.pair_group_id === item.pair_group_id) moveSet.add(m.id);
      }
    } else {
      moveSet.add(fid);
    }
  }

  for (const f of state.plan.folders) {
    f.file_ids = f.file_ids.filter((id) => !moveSet.has(id));
    if (f.id === newFolderId) {
      for (const mid of moveSet) f.file_ids.push(mid);
      f.enabled = true;
    }
    f.item_count = f.file_ids.length;
  }

  state.selectedIds.clear();
  updateSelectionBadge();
  rebuildFileToFolderMap();
  renderFoldersList();
  renderCurrentView();
  updateCenterHub();

  const targetName = state.plan.folders.find((f) => f.id === newFolderId)?.name || "";
  const movedIds = [...moveSet];
  for (const mid of movedIds) {
    state.lastMovedFolderByFile[mid] = targetName;
  }
  showToast(
    `Đã chuyển ${moveSet.size} tệp sang "${targetName}"`,
    "success",
    targetName
      ? {
          label: "Nhớ gu này",
          onClick: () => teachAiFromMove(movedIds, targetName),
        }
      : null
  );
}

function reassignItemToFolder(fileId, newFolderId) {
  reassignMultipleToFolder([fileId], newFolderId);
}

async function handleStartSort() {
  if (state.isSorting || !state.scan || !state.plan) return;
  const gate = getVisionOrganizeGate();
  if (!gate.ready) {
    showToast(gate.reason, "warning");
    if (gate.code === "no_key") {
      await openProModal(true);
    }
    return;
  }
  closeModal("audit-modal");
  const activeFolders = state.plan.folders.filter((f) => f.enabled && f.file_ids.length > 0);
  if (activeFolders.length === 0) {
    showToast("Hãy chọn ít nhất 1 thư mục đích trước khi phân loại.", "error");
    return;
  }

  state.isSorting = true;
  state.isSortedDone = false;
  state.receivedByFolder = {};
  state.createdFolderPaths = {};
  state.latestVerification = null;
  state.selectedIds.clear();
  updateSelectionBadge();
  setControlsLocked(true);
  updateStepper("sorting");
  choreographer.sound.playShutter();

  const total = activeFolders.reduce((s, f) => s + f.file_ids.length, 0);
  const itemMap = new Map(state.scan.items.map((it) => [it.id, it]));
  const folderById = new Map(activeFolders.map((f) => [f.id, f]));
  const folderElById = new Map();
  els.foldersList.querySelectorAll(".folder-card").forEach((el) => {
    if (el.dataset.folderId) folderElById.set(el.dataset.folderId, el);
  });

  els.btnStartSort.disabled = true;
  els.btnStartSort.classList.add("is-sorting");
  els.heroBtnIcon.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M21 12a9 9 0 1 1-6.219-8.56"/></svg>`;
  els.heroBtnLabel.innerHTML = "Đang bay...";
  els.heroBtnProgress.hidden = false;
  els.heroBtnProgress.textContent = `0 / ${total}`;
  els.hubSummary.textContent = `Đang sắp xếp vào ${activeFolders.length} thư mục`;

  choreographer.configureForTotal(total);

  // Batch paired items into a single Stacked Pair Flight!
  const launchedPairs = new Set();
  const pendingPairEvents = new Map();
  let finalDonePayload = null;
  let errorCount = 0;

  const updateFolderCounterUI = (fldId, landedSoFar, addedWeight) => {
    state.receivedByFolder[fldId] = (state.receivedByFolder[fldId] || 0) + addedWeight;
    setProgressRing(landedSoFar / Math.max(1, total), "var(--accent)");
    els.heroBtnProgress.textContent = `${Math.min(total, landedSoFar)} / ${total}`;
    const fCard = folderElById.get(fldId);
    if (fCard) {
      const bar = fCard.querySelector(".folder-received-bar");
      const num = fCard.querySelector(".received-num");
      if (bar && num) {
        bar.hidden = false;
        num.textContent = String(state.receivedByFolder[fldId]);
      }
    }
  };

  try {
    await API.organizeStream(
      {
        scan_id: state.scan.scan_id,
        mode: state.opMode,
        suggestion_mode: state.strategyMode,
        rename_template: state.proOptions.renameTemplate || "",
        split_raw_jpg: state.proOptions.splitRawJpg,
        skip_existing_in_target: state.proOptions.skipExisting,
        target_root: state.proOptions.targetRoot || null,
        folders: activeFolders.map((f) => ({
          id: f.id,
          name: f.name.trim() || f.original_name,
          file_ids: f.file_ids,
        })),
      },
      (evt) => {
        if (evt.type === "item") {
          state.createdFolderPaths[evt.folder_id] = evt.folder_path;
          const item = itemMap.get(evt.file_id);
          if (!item) return;

          const folderCardEl = folderElById.get(evt.folder_id) || null;
          const sourceCardEl = document.querySelector(`.media-card[data-id="${evt.file_id}"]`);

          const folderObj = folderById.get(evt.folder_id);
          const folderAccent = folderObj?.accent_color || "#d94e28";

          if (item.pair_group_id) {
            if (launchedPairs.has(item.pair_group_id)) return;
            const prev = pendingPairEvents.get(item.pair_group_id);
            if (!prev) {
              pendingPairEvents.set(item.pair_group_id, { item, sourceCardEl, folderId: evt.folder_id, folderCardEl, accentColor: folderAccent });
              return;
            }
            launchedPairs.add(item.pair_group_id);
            pendingPairEvents.delete(item.pair_group_id);
            choreographer.enqueue({
              item: prev.item,
              companionItem: item,
              pairKind: item.pair_kind,
              countWeight: 2,
              folderId: evt.folder_id,
              accentColor: folderAccent,
              sourceCardEls: [prev.sourceCardEl, sourceCardEl],
              folderCardEl,
              sourcePanelEl: els.sourcePanel,
              targetPanelEl: els.targetPanel,
              hubCenterEl: els.btnStartSort,
              onLand: updateFolderCounterUI,
            });
          } else {
            choreographer.enqueue({
              item,
              countWeight: 1,
              folderId: evt.folder_id,
              accentColor: folderAccent,
              sourceCardEls: [sourceCardEl],
              folderCardEl,
              sourcePanelEl: els.sourcePanel,
              targetPanelEl: els.targetPanel,
              hubCenterEl: els.btnStartSort,
              onLand: updateFolderCounterUI,
            });
          }
        } else if (evt.type === "error") {
          errorCount += 1;
          showToast(evt.message, "error");
        } else if (evt.type === "done") {
          finalDonePayload = evt;
          if (evt.folder_paths) state.createdFolderPaths = { ...state.createdFolderPaths, ...evt.folder_paths };
          if (evt.verification) state.latestVerification = evt.verification;
        }
      }
    );

    // Flush any single-sided pair event left waiting
    for (const [_, p] of pendingPairEvents.entries()) {
      choreographer.enqueue({
        item: p.item,
        countWeight: 1,
        folderId: p.folderId,
        accentColor: p.accentColor,
        sourceCardEls: [p.sourceCardEl],
        folderCardEl: p.folderCardEl,
        sourcePanelEl: els.sourcePanel,
        targetPanelEl: els.targetPanel,
        hubCenterEl: els.btnStartSort,
        onLand: updateFolderCounterUI,
      });
    }
    pendingPairEvents.clear();

    await choreographer.waitForAll();
    choreographer.sound.playDone();

    state.isSorting = false;
    state.isSortedDone = true;
    setControlsLocked(false);
    updateStepper("done");
    await refreshHistory();

    const processed = finalDonePayload?.total_processed ?? total;
    const fldCount = finalDonePayload?.folder_count ?? activeFolders.length;
    const renamed = finalDonePayload?.renamed_count ?? 0;
    const skipped = finalDonePayload?.skipped_count ?? 0;

    renderFoldersList();
    updateCenterHub();
    renderVerificationRow(state.latestVerification);
    if (els.btnOpenRootExplorer) {
      els.btnOpenRootExplorer.textContent = getExplorerOpenLabel();
      els.btnOpenRootExplorer.hidden = false;
    }

    if (state.opMode === "move") {
      els.sortedTitle.textContent = "Kho ảnh đã gọn gàng!";
      els.sortedDesc.textContent = `Đã di chuyển an toàn ${processed} tệp vào ${fldCount} thư mục con. Bấm vào từng thư mục để xem hoặc chuyển tệp lẻ.`;
      els.sortedMetaRow.innerHTML = `
        <span class="sorted-stat-pill">${processed} tệp đã xếp</span>
        <span class="sorted-stat-pill">${fldCount} thư mục</span>
        ${renamed > 0 ? `<span class="sorted-stat-pill">${renamed} tệp đổi tên</span>` : `<span class="sorted-stat-pill">0 tệp ghi đè</span>`}
        ${skipped > 0 ? `<span class="sorted-stat-pill">${skipped} bỏ qua trùng</span>` : ""}
      `;
      els.mediaGrid.hidden = true;
      els.mediaTimeline.hidden = true;
      els.mediaMap.hidden = true;
      els.gridSentinel.hidden = true;
      els.sortedEmptyState.hidden = false;
      els.sourceBody.scrollTop = 0;
      if (!choreographer.reducedMotion && typeof els.doneStampCircle.animate === "function") {
        els.doneStampCircle.animate(
          [
            { transform: "scale(0.45) rotate(-14deg)", opacity: 0 },
            { transform: "scale(1.14) rotate(4deg)", opacity: 1, offset: 0.65 },
            { transform: "scale(1) rotate(0deg)", opacity: 1 },
          ],
          { duration: 480, easing: "cubic-bezier(0.22, 1.5, 0.36, 1)" }
        );
      }
      els.sourceCountBadge.textContent = "0 tệp còn lại";
    } else {
      document.querySelectorAll(".media-card").forEach((el) => el.classList.remove("launched", "hop-launching"));
    }

    const msg =
      state.opMode === "copy"
        ? `Hoàn tất! Đã sao chép & kiểm chứng ${processed} tệp vào ${fldCount} thư mục.`
        : `Hoàn tất! Đã xếp & kiểm chứng ${processed} tệp vào ${fldCount} thư mục con.`;
    showToast(errorCount > 0 ? `${msg} (${errorCount} lỗi nhỏ)` : msg, "success");
  } catch (err) {
    choreographer.reset();
    state.isSorting = false;
    setControlsLocked(false);
    updateCenterHub();
    showToast(err.message || "Có lỗi khi phân loại.", "error");
  }
}

async function handleReverifyDisk() {
  if (!state.latestUndoJob) return;
  try {
    const report = await API.verifyJob(state.latestUndoJob.job_id);
    state.latestVerification = report;
    renderVerificationRow(report);
    // Keep completion summary & Undo button pinned at the top of the panel
    els.sourceBody.scrollTop = 0;
    showToast(
      report.all_passed
        ? `Kiểm chứng lại thành công: ${report.verified_ok}/${report.total_records} khớp SHA-256!`
        : `Phát hiện ${report.issues.length} vấn đề khi kiểm chứng ổ đĩa.`,
      report.all_passed ? "success" : "error"
    );
  } catch (err) {
    showToast(err.message || "Không thể kiểm chứng ổ đĩa.", "error");
  }
}

async function handleUndo() {
  if (state.isSorting) return;
  if (!state.latestUndoJob) {
    showToast("Chưa có phiên phân loại nào để hoàn tác.", "error");
    return;
  }
  try {
    // Reverse Flight Undo visual swoosh back toward the source pile
    const folderEls = Array.from(els.foldersList.querySelectorAll(".folder-card"));
    const sampleItems = state.scan?.items || [];
    const reverseAnim = choreographer.playReverseUndo(sampleItems, folderEls, els.sourcePanel, els.btnStartSort);
    const res = await API.undo(state.latestUndoJob.job_id);
    await reverseAnim;
    showToast(res.message || "Đã hoàn tác thành công!", "success");
    await loadAndScan(res.root_path || state.currentPath);
  } catch (err) {
    showToast(err.message || "Không thể hoàn tác.", "error");
  }
}

async function handleResetDemo() {
  if (state.isSorting) return;
  try {
    const res = await API.resetDemo();
    showToast(res.message, "success");
    state.currentPath = res.path;
    state.scan = res.scan;
    state.isSortedDone = false;
    state.selectedIds.clear();
    updateSelectionBadge();
    state.receivedByFolder = {};
    state.createdFolderPaths = {};
    state.latestVerification = null;
    resetAiChatState(false, true);
    els.currentFolderName.textContent = getShortFolderLabel(res.path);
    els.currentFolderName.title = res.path;
    renderHeaderStats();
    updateStepper("ready");
    await requestPlan(state.strategyMode, state.dateGranularity);
    await refreshHistory();
  } catch (err) {
    showToast(err.message || "Không thể khôi phục Demo.", "error");
  }
}

async function openAuditModal() {
  if (!state.scan || !state.plan) return;
  const activeFolders = state.plan.folders.filter((f) => f.enabled && f.file_ids.length > 0);
  if (activeFolders.length === 0) {
    showToast("Chưa có thư mục đích nào được chọn.", "error");
    return;
  }

  try {
    const report = await API.audit(
      state.scan.scan_id,
      state.strategyMode,
      activeFolders.map((f) => ({ id: f.id, name: f.name.trim() || f.original_name, file_ids: f.file_ids }))
    );

    els.auditStatsGrid.innerHTML = `
      <div class="audit-stat-card">
        <div class="audit-stat-val ok">${report.confident_count}</div>
        <div class="audit-stat-label">Khớp chắc chắn</div>
      </div>
      <div class="audit-stat-card">
        <div class="audit-stat-val ${report.review_count > 0 ? "warn" : "ok"}">${report.review_count}</div>
        <div class="audit-stat-label">Cần duyệt nhanh</div>
      </div>
      <div class="audit-stat-card">
        <div class="audit-stat-val ${report.paired_groups_split > 0 ? "warn" : "ok"}">${report.paired_groups_ok}/${report.paired_groups_total}</div>
        <div class="audit-stat-label">Cặp RAW/Live chung</div>
      </div>
      <div class="audit-stat-card">
        <div class="audit-stat-val ${report.dup_extra_count > 0 ? "warn" : ""}">${report.dup_extra_count}</div>
        <div class="audit-stat-label">Ảnh trùng/Burst phụ</div>
      </div>
      <div class="audit-stat-card">
        <div class="audit-stat-val ${report.blurry_count > 0 ? "warn" : ""}">${report.blurry_count}</div>
        <div class="audit-stat-label">Ảnh hơi mờ</div>
      </div>
      <div class="audit-stat-card">
        <div class="audit-stat-val">${report.sidecar_count}</div>
        <div class="audit-stat-label">Sidecar Sony XML</div>
      </div>
    `;

    if (report.review_items.length > 0) {
      els.auditReviewSection.innerHTML = `<h4 class="audit-sec-title">Ảnh/Video nên kiểm tra lại (${report.review_items.length})</h4><div class="audit-list" id="audit-review-list"></div>`;
      const list = els.auditReviewSection.querySelector("#audit-review-list");
      for (const ri of report.review_items) {
        const row = document.createElement("div");
        row.className = "audit-row";
        row.innerHTML = `
          <img class="audit-thumb" src="${escapeHtml(ri.thumbnail_url)}" alt="${escapeHtml(ri.filename)}" />
          <div style="min-width:0">
            <div class="audit-item-name mono">${escapeHtml(ri.filename)}</div>
            <div class="audit-item-reason">${escapeHtml(ri.reason)} (${Math.round(ri.confidence * 100)}%)</div>
          </div>
          <select class="folder-reassign-select">
            ${state.plan.folders
              .map((f) => `<option value="${escapeHtml(f.id)}" ${f.id === ri.current_folder_id ? "selected" : ""}>${escapeHtml(f.name)}</option>`)
              .join("")}
          </select>
        `;
        row.querySelector("select").addEventListener("change", (e) => reassignItemToFolder(ri.file_id, e.target.value));
        list.appendChild(row);
      }
    } else {
      els.auditReviewSection.innerHTML = `<h4 class="audit-sec-title" style="color:var(--sage);margin:0">✓ Tất cả tệp đều có độ tin cậy cao — không có ảnh nghi ngờ!</h4>`;
    }

    if (report.pair_checks.length > 0) {
      els.auditPairsSection.innerHTML = `<h4 class="audit-sec-title">Kiểm tra khóa cặp Sony RAW+JPG &amp; iPhone Live Photo</h4><div class="audit-list" id="audit-pairs-list"></div>`;
      const plist = els.auditPairsSection.querySelector("#audit-pairs-list");
      for (const pc of report.pair_checks) {
        const row = document.createElement("div");
        row.className = "audit-pair-row";
        const kindLabel = pc.pair_kind === "live_photo" ? "Live Photo" : "RAW+JPG";
        row.innerHTML = `
          <span><strong>${kindLabel}:</strong> <span class="mono">${escapeHtml(pc.filenames.join(" + "))}</span></span>
          <span class="audit-pair-status${pc.status === "ok" ? "" : " warn"}">${pc.status === "ok" ? `✓ Chung: ${escapeHtml(pc.folder_names[0] || "")}` : "⚠ Đang bị tách"}</span>
        `;
        plist.appendChild(row);
      }
    } else {
      els.auditPairsSection.innerHTML = "";
    }

    if (report.collisions.length > 0) {
      els.auditCollisionsSection.innerHTML =
        `<h4 class="audit-sec-title">Phát hiện trùng tên (tự động đổi tên an toàn, không ghi đè)</h4>` +
        report.collisions
          .map((c) => `<div class="audit-pair-row"><span class="mono">${escapeHtml(c.filename)} → ${escapeHtml(c.will_rename_to)}</span><span>${escapeHtml(c.folder_name)}</span></div>`)
          .join("");
    } else {
      els.auditCollisionsSection.innerHTML = "";
    }

    const gate = getVisionOrganizeGate();
    els.btnAuditProceed.disabled = !gate.ready;
    els.auditFooterNote.textContent = !gate.ready
      ? gate.reason
      : report.all_clear
        ? "Kế hoạch sạch đẹp 100% (AI Lớp 2), sẵn sàng phân loại!"
        : "Bạn có thể đổi nhóm ngay ở trên rồi bấm Xác nhận an toàn.";
    els.auditModal.hidden = false;
  } catch (err) {
    showToast(err.message || "Không thể chạy kiểm tra chống nhầm.", "error");
  }
}

function updateRenamePreview() {
  const preset = els.optRenamePreset.value;
  els.optRenameCustom.hidden = preset !== "custom";
  const tpl = preset === "custom" ? els.optRenameCustom.value.trim() : preset;
  if (!tpl) {
    els.optRenamePreview.textContent = "Mẫu xem trước: DSC08412_Sony_DaLat.ARW / .JPG (giữ tên gốc)";
    return;
  }
  const ex = tpl
    .replaceAll("{date}", "2026-08-15")
    .replaceAll("{ym}", "2026-08")
    .replaceAll("{time}", "064500")
    .replaceAll("{location}", "DaLat")
    .replaceAll("{device}", "SonyA7IV")
    .replaceAll("{category}", "PhongCanh")
    .replaceAll("{orig}", "DSC08412")
    .replaceAll("{seq}", "001");
  els.optRenamePreview.textContent = `Mẫu xem trước: ${ex}.ARW + ${ex}.JPG`;
}

async function renderRulesList() {
  try {
    const res = await API.getRules();
    state.rules = res.rules || [];
  } catch (_) {}
  updateProStatusChip();
  els.rulesList.innerHTML = "";
  if (state.rules.length === 0) {
    els.rulesList.innerHTML = `<div style="font-size:12px;color:var(--ink-muted)">Chưa có quy tắc nào. Ví dụ: <em>Ống kính chứa "FE 50mm" → "Chân dung 50mm"</em>.</div>`;
    return;
  }
  for (const r of state.rules) {
    const row = document.createElement("div");
    row.className = "rule-row";
    row.innerHTML = `
      <label>
        <input type="checkbox" ${r.enabled ? "checked" : ""} />
        <span>${escapeHtml(r.label)}</span>
      </label>
      <button type="button" class="rule-del-btn" title="Xóa quy tắc">×</button>
    `;
    row.querySelector("input").addEventListener("change", async () => {
      const resp = await API.toggleRule(r.id);
      state.rules = resp.rules || [];
      updateProStatusChip();
    });
    row.querySelector(".rule-del-btn").addEventListener("click", async () => {
      const resp = await API.deleteRule(r.id);
      state.rules = resp.rules || [];
      renderRulesList();
    });
    els.rulesList.appendChild(row);
  }
}

async function refreshCacheStats() {
  try {
    const st = await API.getCacheStats();
    els.cacheStatsText.textContent = `${st.thumb_count} ảnh · ${formatBytes(st.thumb_bytes)} (${st.db_rows} bản ghi)`;
  } catch (_) {
    els.cacheStatsText.textContent = "Không đọc được";
  }
}

async function openProModal(focusVision = false) {
  els.optIsolateDup.checked = state.proOptions.isolateDuplicates;
  els.optSplitRawJpg.checked = state.proOptions.splitRawJpg;
  els.optSkipExisting.checked = state.proOptions.skipExisting;
  els.optTargetRoot.value = state.proOptions.targetRoot;
  els.optAnimMode.value = state.proOptions.animMode;
  els.optDupSensitivity.value = state.proOptions.dupSensitivity;

  const knownPresets = ["", "{date}_{location}_{seq}", "{date}_{location}_{device}_{seq}", "{ym}_{category}_{orig}"];
  if (knownPresets.includes(state.proOptions.renameTemplate)) {
    els.optRenamePreset.value = state.proOptions.renameTemplate;
    els.optRenameCustom.hidden = true;
  } else {
    els.optRenamePreset.value = "custom";
    els.optRenameCustom.value = state.proOptions.renameTemplate;
    els.optRenameCustom.hidden = false;
  }
  updateRenamePreview();
  if (els.optVisionApiKey) {
    els.optVisionApiKey.value = "";
    els.optVisionApiKey.classList.add("secret-input-masked");
  }
  if (els.btnVisionToggleKey) {
    els.btnVisionToggleKey.textContent = "Hiện";
  }
  await Promise.all([
    renderRulesList(),
    refreshCacheStats(),
    refreshVisionStatus(),
    refreshLearningMemory(),
    refreshWorkflowProfiles(),
    refreshExplorerMenuUI(),
  ]);
  if (els.optVisionSpeed) {
    els.optVisionSpeed.value = state.vision.status?.speed_profile || "turbo";
  }
  els.proModal.hidden = false;
  const bodyEl = els.proModal.querySelector(".pro-modal-body");
  if (focusVision === "learning" && els.proLearningCard) {
    requestAnimationFrame(() => {
      if (bodyEl) bodyEl.scrollTop = bodyEl.scrollHeight;
      els.proLearningCard.scrollIntoView({ behavior: "instant", block: "end" });
    });
  } else if (focusVision && els.proVisionCard) {
    requestAnimationFrame(() => {
      els.proVisionCard.scrollIntoView({ behavior: "instant", block: "center" });
      els.optVisionApiKey?.focus();
    });
  } else if (bodyEl) {
    bodyEl.scrollTop = 0;
  }
}

function openInspector(fileId) {
  const item = (state.scan?.items || []).find((x) => x.id === fileId);
  if (!item) return;
  const prevVid = els.inspectorPreviewWrap.querySelector("video");
  if (prevVid) {
    try { prevVid.pause(); } catch (_) {}
  }
  state.inspectedItemId = fileId;

  const seq = getInspectorSequence();
  const idx = seq.findIndex((it) => it.id === fileId);
  const posLabel = idx >= 0 ? ` · ${idx + 1}/${seq.length}` : "";

  els.inspectorTitle.textContent = item.filename;
  els.inspectorSubtitle.textContent = `${item.format_label} · ${formatBytes(item.size_bytes)} · ${item.width}×${item.height} px${posLabel}`;
  if (els.btnInspectorPrev) els.btnInspectorPrev.disabled = idx <= 0;
  if (els.btnInspectorNext) els.btnInspectorNext.disabled = idx < 0 || idx >= seq.length - 1;
  if (idx >= 0) preloadInspectorNeighbors(idx, seq);

  els.inspectorPreviewWrap.innerHTML = "";
  if (item.media_type === "video") {
    const video = document.createElement("video");
    video.src = item.media_url;
    video.controls = true;
    video.autoplay = true;
    video.playsInline = true;
    els.inspectorPreviewWrap.appendChild(video);
  } else {
    const img = document.createElement("img");
    img.src = item.media_url;
    img.alt = item.filename;
    els.inspectorPreviewWrap.appendChild(img);
  }

  const currentFld = state.fileToFolder[fileId];
  els.inspectorFolderSelect.innerHTML = "";
  for (const f of state.plan?.folders || []) {
    const opt = document.createElement("option");
    opt.value = f.id;
    opt.textContent = `${f.name} (${f.file_ids.length} tệp)`;
    if (currentFld && f.id === currentFld.id) opt.selected = true;
    els.inspectorFolderSelect.appendChild(opt);
  }

  const oldLearnBtn = els.inspectorFolderSelect.parentElement?.querySelector(".inspector-learn-btn");
  if (oldLearnBtn) oldLearnBtn.remove();
  if (currentFld && els.inspectorFolderSelect.parentElement) {
    const learnBtn = document.createElement("button");
    learnBtn.type = "button";
    learnBtn.className = "inspector-learn-btn";
    learnBtn.textContent = `Dạy AI nhớ → "${currentFld.name}"`;
    learnBtn.title = "Lưu mẫu hình ảnh (dHash) & từ khóa OCR để lần sau AI tự xếp đúng ngay";
    learnBtn.addEventListener("click", async () => {
      const selFld = (state.plan?.folders || []).find((f) => f.id === els.inspectorFolderSelect.value) || currentFld;
      await teachAiFromMove([fileId], selFld.name);
      openInspector(fileId);
    });
    els.inspectorFolderSelect.insertAdjacentElement("afterend", learnBtn);
  }

  els.inspectorAiCat.textContent = item.content_category;
  els.inspectorAiConf.textContent = `${Math.round((item.content_confidence || 0.8) * 100)}%`;
  const reasonParts = [];
  if (item.learned_reason) {
    reasonParts.push(`★ ${item.learned_reason}`);
  }
  if (item.vision_caption) {
    reasonParts.push(`👁 ${item.vision_caption}`);
  } else {
    reasonParts.push(item.ai_reason);
  }
  if (item.vision_ocr) {
    reasonParts.push(`Chữ đọc được: "${item.vision_ocr}"`);
  }
  if (item.review_needed && item.review_reason) {
    reasonParts.push(`⚠ ${item.review_reason}`);
  }
  els.inspectorAiReason.textContent = reasonParts.join(" · ");

  const oldMatchEl = els.inspectorAiReason.parentElement?.querySelector(".inspector-vision-match");
  if (oldMatchEl) oldMatchEl.remove();
  const matchReason = state.aiChat.matchReasons?.[fileId] || item.vision_match_reason || "";
  if (matchReason && els.inspectorAiReason.parentElement) {
    const matchDiv = document.createElement("p");
    matchDiv.className = "inspector-vision-match";
    matchDiv.textContent = `Khớp lệnh AI: ${matchReason}`;
    els.inspectorAiReason.insertAdjacentElement("afterend", matchDiv);
  }

  els.inspectorAiTags.innerHTML = (item.ai_tags || [])
    .map((t) => `<span class="ai-tag-pill">${escapeHtml(t)}</span>`)
    .join("");

  const exifRows = [
    ["Ngày chụp", formatFullDateTime(item.taken_at)],
    ["Thiết bị", item.device_display || [item.camera_make, item.camera_model].filter(Boolean).join(" ") || "Không rõ"],
  ];
  if (item.lens_model) exifRows.push(["Ống kính", item.lens_model]);
  exifRows.push(["Địa điểm", item.location_name || "Chưa có GPS"]);
  if (item.sharpness_score !== null && item.sharpness_score !== undefined) {
    const qNote = item.quality_flags?.includes("blurry") ? " (Hơi mờ)" : item.quality_flags?.includes("dark") ? " (Thiếu sáng)" : " (Nét tốt)";
    exifRows.push(["Độ nét", `${item.sharpness_score}/100${qNote}`]);
  }
  if (item.duration_seconds) exifRows.push(["Thời lượng", formatDuration(item.duration_seconds)]);
  if (item.paired_filenames && item.paired_filenames.length > 0) {
    const kindTxt = item.pair_kind === "live_photo" ? "Live Photo" : "RAW+JPG";
    exifRows.push(["Cặp khóa chung", `${kindTxt}: ${item.paired_filenames.join(", ")}`]);
  }
  if (item.dup_group_id) {
    exifRows.push(["Trùng / Burst", item.dup_keep_best ? "Tấm nét nhất (Giữ lại)" : `Bản trùng (${item.dup_count} tấm)`]);
  }
  if (item.sidecar_path) {
    exifRows.push(["Sony Sidecar", item.sidecar_path.split(/[\\/]/).pop()]);
  }
  if (item.matched_rule_label) {
    exifRows.push(["Quy tắc nhớ", item.matched_rule_label]);
  }

  els.inspectorExifList.innerHTML = exifRows
    .map(([k, v]) => `<dt>${escapeHtml(k)}</dt><dd>${escapeHtml(v)}</dd>`)
    .join("");

  els.inspectorModal.hidden = false;
}

function _appendPeekLoadMoreButton(remainingCount, onClick) {
  const wrap = document.createElement("div");
  wrap.style.cssText = "grid-column: 1 / -1; display: flex; justify-content: center; padding: 10px 0;";
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "subtle-action-btn";
  const nextBatch = Math.min(PEEK_PAGE_SIZE, remainingCount);
  btn.textContent = `Tải thêm ${nextBatch} tệp (còn ${remainingCount} tệp)`;
  btn.addEventListener("click", () => {
    wrap.remove();
    onClick();
  });
  wrap.appendChild(btn);
  els.peekGrid.appendChild(wrap);
}

function openPreSortFolderPreview(folder) {
  const itemMap = new Map((state.scan?.items || []).map((x) => [x.id, x]));
  const fileIds = folder.file_ids.slice();
  let totalCount = fileIds.length;
  let offset = 0;

  state.peekCurrentPath = "";
  if (els.btnPeekOpenExplorer) els.btnPeekOpenExplorer.hidden = true;
  els.peekTitle.textContent = `Xem trước: ${folder.name}`;
  els.peekPath.textContent = "Chưa di chuyển tệp — bạn có thể đổi nhóm ngay trước khi chạy";
  els.peekCountText.textContent = `${totalCount} tệp dự kiến vào thư mục này`;
  els.peekGrid.innerHTML = "";

  const optionsHtml = state.plan.folders
    .map((f) => `<option value="${escapeHtml(f.id)}" ${f.id === folder.id ? "selected" : ""}>→ ${escapeHtml(f.name)}</option>`)
    .join("");

  const renderChunk = () => {
    const end = Math.min(fileIds.length, offset + PEEK_PAGE_SIZE);
    const frag = document.createDocumentFragment();
    for (let i = offset; i < end; i++) {
      const fid = fileIds[i];
      const it = itemMap.get(fid);
      if (!it) continue;
      const card = document.createElement("div");
      card.className = "peek-card";
      card.innerHTML = `
        <img src="${escapeHtml(it.thumbnail_url)}" alt="${escapeHtml(it.filename)}" loading="lazy" />
        <div class="peek-card-info">
          <div class="peek-card-name" title="${escapeHtml(it.filename)}">${escapeHtml(it.filename)}</div>
          <div class="peek-card-sub">${escapeHtml(it.format_label)} · ${formatBytes(it.size_bytes)}</div>
          <select class="peek-refile-select">${optionsHtml}</select>
        </div>
      `;
      card.querySelector("select").addEventListener("change", (e) => {
        reassignItemToFolder(fid, e.target.value);
        card.remove();
        totalCount = Math.max(0, totalCount - 1);
        els.peekCountText.textContent = `${totalCount} tệp dự kiến vào thư mục này`;
      });
      frag.appendChild(card);
    }
    els.peekGrid.appendChild(frag);
    offset = end;
    if (offset < fileIds.length) {
      _appendPeekLoadMoreButton(fileIds.length - offset, renderChunk);
    }
  };

  renderChunk();
  els.peekModal.hidden = false;
}

async function openFolderPeek(folderName, folderPath) {
  state.peekCurrentPath = folderPath || "";
  if (els.btnPeekOpenExplorer) {
    els.btnPeekOpenExplorer.textContent = getExplorerOpenLabel();
    els.btnPeekOpenExplorer.hidden = !folderPath;
  }
  els.peekTitle.textContent = folderName;
  els.peekPath.textContent = folderPath;
  els.peekGrid.innerHTML = `<p style="color:var(--ink-muted);padding:12px">Đang tải danh sách tệp...</p>`;
  els.peekModal.hidden = false;

  try {
    const data = await API.getFolderContents(folderPath);
    const allFiles = data.files || [];
    let totalCount = allFiles.length;
    let offset = 0;

    els.peekCountText.textContent = `${totalCount} tệp đang nằm trong thư mục con này`;
    els.peekGrid.innerHTML = "";

    const folderOptions = (state.plan?.folders || []).map((f) => f.name.trim() || f.original_name);
    if (!folderOptions.includes(folderName)) folderOptions.unshift(folderName);
    const optionsHtml = folderOptions
      .map((fn) => `<option value="${escapeHtml(fn)}" ${fn === folderName ? "selected" : ""}>${fn === folderName ? "Ở đây" : "→ " + escapeHtml(fn)}</option>`)
      .join("");

    const renderChunk = () => {
      const end = Math.min(allFiles.length, offset + PEEK_PAGE_SIZE);
      const frag = document.createDocumentFragment();
      for (let i = offset; i < end; i++) {
        const f = allFiles[i];
        const card = document.createElement("div");
        card.className = "peek-card";
        const canRefile = Boolean(state.latestUndoJob && f.file_id && state.opMode === "move");
        const subBadge = f.subfolder ? `<span class="peek-subfolder-tag">${escapeHtml(f.subfolder)}</span>` : "";
        card.innerHTML = `
          ${f.thumbnail_url ? `<img src="${escapeHtml(f.thumbnail_url)}" alt="${escapeHtml(f.filename)}" loading="lazy" />` : `<div style="aspect-ratio:4/3;background:var(--bg-subtle);display:grid;place-items:center;font-weight:700">${escapeHtml(f.ext)}</div>`}
          <div class="peek-card-info">
            <div class="peek-card-name" title="${escapeHtml(f.filename)}">${subBadge}${escapeHtml(f.filename)}</div>
            <div class="peek-card-sub">${escapeHtml(f.ext)} · ${formatBytes(f.size_bytes)}</div>
            ${canRefile ? `<select class="peek-refile-select" title="Chuyển tệp này sang thư mục khác">${optionsHtml}</select>` : ""}
          </div>
        `;
        const sel = card.querySelector("select");
        if (sel) {
          sel.addEventListener("change", async (e) => {
            const targetName = e.target.value;
            if (targetName === folderName) return;
            try {
              const res = await API.refile(state.latestUndoJob.job_id, f.file_id, targetName);
              state.latestVerification = res.verification;
              renderVerificationRow(res.verification);
              showToast(res.message, "success");
              card.remove();
              totalCount = Math.max(0, totalCount - 1);
              els.peekCountText.textContent = `${totalCount} tệp đang nằm trong thư mục con này`;
              await refreshHistory();
            } catch (err) {
              showToast(err.message || "Không thể chuyển tệp.", "error");
              sel.value = folderName;
            }
          });
        }
        frag.appendChild(card);
      }
      els.peekGrid.appendChild(frag);
      offset = end;
      if (offset < allFiles.length) {
        _appendPeekLoadMoreButton(allFiles.length - offset, renderChunk);
      }
    };

    renderChunk();
  } catch (err) {
    els.peekGrid.innerHTML = `<p style="color:#b91c1c;padding:12px">${escapeHtml(err.message)}</p>`;
  }
}

function resetDedupArmStates() {
  state.dedupPermArmed = false;
  state.emptyTrashArmed = false;
  els.btnDedupPerm.classList.remove("armed");
  els.btnDedupPerm.textContent = "Xóa vĩnh viễn...";
  els.btnDedupEmptyTrash.classList.remove("armed");
  els.btnDedupEmptyTrash.textContent = "Xóa vĩnh viễn thùng rác";
}

function updateDedupSelectionUI() {
  const payload = state.dedupPayload;
  let totalBytes = 0;
  let count = 0;
  if (payload?.groups) {
    for (const grp of payload.groups) {
      for (const m of grp.members) {
        if (state.dedupSelectedIds.has(m.id)) {
          count += 1;
          totalBytes += m.size_bytes || 0;
        }
      }
    }
  }
  els.dedupSelectionSummary.textContent =
    count > 0
      ? `Đã chọn ${count} ảnh · Giải phóng ${formatBytes(totalBytes)}`
      : "Chưa chọn ảnh nào";
  els.btnDedupQuarantine.disabled = count === 0;
  els.btnDedupPerm.disabled = count === 0;
  if (state.dedupPermArmed) {
    els.btnDedupPerm.textContent = `Xác nhận xóa vĩnh viễn ${count} tệp?`;
  }
}

function renderDedupModal() {
  const payload = state.dedupPayload;
  if (!payload) return;
  resetDedupArmStates();

  document.querySelectorAll(".sens-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.sens === payload.dup_sensitivity);
  });

  state.trashStatus = payload.trash_status || { file_count: 0, total_bytes: 0, can_restore: false };
  updateDedupCta();

  const trash = state.trashStatus;
  if (trash.file_count > 0 || trash.can_restore) {
    els.dedupTrashBar.hidden = false;
    els.dedupTrashText.textContent = `Thùng cách ly _Trash_TrungLap/: ${trash.file_count} tệp (${formatBytes(trash.total_bytes)}) — có thể khôi phục về chỗ cũ bất cứ lúc nào.`;
    els.btnDedupRestoreTrash.hidden = !trash.can_restore;
  } else {
    els.dedupTrashBar.hidden = true;
  }

  if (payload.group_count === 0) {
    els.dedupStatsLine.innerHTML = `<strong>Không phát hiện ảnh trùng</strong> ở chế độ <strong>${escapeHtml(payload.dup_sensitivity === "strict" ? "Chặt (SHA-256)" : payload.dup_sensitivity === "broad" ? "Rộng" : "Cân bằng")}</strong>.`;
    els.dedupGroupsList.innerHTML = `<div class="dedup-empty-state">Kho ảnh của bạn rất sạch! Không có ảnh trùng hoặc burst nào cần dọn ở mức độ nhạy hiện tại.</div>`;
    updateDedupSelectionUI();
    return;
  }

  els.dedupStatsLine.innerHTML = `Phát hiện <strong>${payload.group_count} cụm</strong> (<strong>${payload.exact_group_count}</strong> trùng 100% SHA-256) · Gợi ý xóa <strong>${payload.extra_count} ảnh</strong> · Giải phóng <strong>${formatBytes(payload.reclaimable_bytes)}</strong>`;
  els.dedupGroupsList.innerHTML = "";

  for (const grp of payload.groups) {
    const card = document.createElement("div");
    card.className = "dedup-group-card";
    const kindBadge =
      grp.dup_kind === "exact"
        ? `<span class="dedup-kind-pill exact">Trùng 100% · SHA-256</span>`
        : `<span class="dedup-kind-pill near_dup">Burst / Gần giống</span>`;

    card.innerHTML = `
      <div class="dedup-group-head">
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
          ${kindBadge}
          <span>${grp.member_count} ảnh trong cụm</span>
        </div>
        <span class="mono" style="font-size:11px;color:var(--ink-muted)">Tiết kiệm: ${formatBytes(grp.reclaimable_bytes)}</span>
      </div>
      <div class="dedup-cards-grid"></div>
    `;

    const grid = card.querySelector(".dedup-cards-grid");
    for (const m of grp.members) {
      const isChecked = state.dedupSelectedIds.has(m.id);
      const isBest = Boolean(m.dup_keep_best);
      const tile = document.createElement("div");
      tile.className = `dedup-item-card${isChecked ? " is-marked" : isBest ? " is-best" : ""}`;

      const sharpStr =
        m.sharpness_score !== null && m.sharpness_score !== undefined
          ? `${m.sharpness_score}/100`
          : "--";
      let sharpDeltaHtml = "";
      if (!isBest && grp.best_sharpness !== null && m.sharpness_score !== null) {
        const diff = m.sharpness_score - grp.best_sharpness;
        if (Math.abs(diff) >= 0.5) {
          sharpDeltaHtml =
            diff < 0
              ? ` <span class="dedup-delta-bad">(${diff.toFixed(1)})</span>`
              : ` <span class="dedup-delta-ok">(+${diff.toFixed(1)})</span>`;
        }
      }

      const shaBadge = m.dup_sha256_verified ? `<span class="dedup-sha-tag">SHA-256 ✓</span>` : m.dup_hamming > 0 ? `<span class="dedup-sha-tag">dHash Δ${m.dup_hamming}</span>` : "";

      tile.innerHTML = `
        <div class="dedup-item-top">
          <label class="dedup-check-label">
            <input type="checkbox" class="dedup-chk" data-id="${escapeHtml(m.id)}" ${isChecked ? "checked" : ""} />
            <span>${isChecked ? `<span class="dedup-del-tag">Sẽ dọn bỏ</span>` : isBest ? `<span class="dedup-best-tag">✓ Nên giữ</span>` : "Giữ lại"}</span>
          </label>
          <span class="mono" style="font-size:10px;color:var(--ink-muted)">${escapeHtml(m.format_label)}</span>
        </div>
        <div class="dedup-thumb-wrap">
          <img src="${escapeHtml(m.thumbnail_url)}" alt="${escapeHtml(m.filename)}" loading="lazy" />
          ${shaBadge}
        </div>
        <div class="dedup-item-name mono">${escapeHtml(m.filename)}</div>
        <div class="dedup-metrics">
          <span>Độ nét: <strong>${sharpStr}</strong>${sharpDeltaHtml}</span>
          <span>Dung lượng: <strong>${formatBytes(m.size_bytes)}</strong></span>
          <span>Cỡ: <strong>${m.width}×${m.height}</strong></span>
          <span>EXIF: <strong>${m.date_source === "exif" ? "Có" : "Không"}</strong></span>
        </div>
        <div class="dedup-reason-note">${escapeHtml(m.dup_reason || "")}</div>
      `;

      const chk = tile.querySelector(".dedup-chk");
      chk.addEventListener("change", () => {
        resetDedupArmStates();
        if (chk.checked) {
          // Guardrail: keep at least 1 unchecked member in each group
          const checkedInGrp = grp.members.filter((x) => state.dedupSelectedIds.has(x.id)).length;
          if (checkedInGrp + 1 >= grp.members.length) {
            chk.checked = false;
            showToast("Phải giữ lại ít nhất 1 ảnh trong mỗi cụm để tránh mất dữ liệu!", "error");
            return;
          }
          state.dedupSelectedIds.add(m.id);
        } else {
          state.dedupSelectedIds.delete(m.id);
        }
        renderDedupModal();
      });
      grid.appendChild(tile);
    }
    els.dedupGroupsList.appendChild(card);
  }
  updateDedupSelectionUI();
}

async function openDedupModal() {
  if (!state.scan) return;
  els.dedupModal.hidden = false;
  els.dedupGroupsList.innerHTML = `<div class="dedup-empty-state">Đang phân tích cụm ảnh trùng &amp; xác minh SHA-256...</div>`;
  try {
    const payload = await API.getDuplicates(state.scan.scan_id);
    state.dedupPayload = payload;
    state.dedupSelectedIds = new Set();
    for (const grp of payload.groups || []) {
      for (const m of grp.members) {
        if (!m.dup_keep_best) state.dedupSelectedIds.add(m.id);
      }
    }
    renderDedupModal();
  } catch (err) {
    els.dedupGroupsList.innerHTML = `<div class="dedup-empty-state" style="color:#b91c1c">${escapeHtml(err.message)}</div>`;
  }
}

async function switchDedupSensitivity(newSens) {
  if (!["strict", "balanced", "broad"].includes(newSens)) return;
  state.proOptions.dupSensitivity = newSens;
  localStorage.setItem("lhap_dup_sens", newSens);
  await loadAndScan(state.currentPath);
  if (!els.dedupModal.hidden && state.scan) {
    await openDedupModal();
  }
}

async function handleDedupCleanup(action) {
  if (!state.scan || state.dedupSelectedIds.size === 0) return;
  const ids = [...state.dedupSelectedIds];

  if (action === "permanent" && !state.dedupPermArmed) {
    state.dedupPermArmed = true;
    els.btnDedupPerm.classList.add("armed");
    els.btnDedupPerm.textContent = `Xác nhận xóa vĩnh viễn ${ids.length} tệp?`;
    return;
  }

  try {
    const res = await API.cleanupDuplicates(
      state.scan.scan_id,
      ids,
      action,
      action === "permanent"
    );
    showToast(res.message, "success");
    state.trashStatus = res.trash_status || state.trashStatus;
    state.dedupSelectedIds.clear();
    await loadAndScan(state.currentPath);
    if (!els.dedupModal.hidden && state.scan) {
      await openDedupModal();
    }
  } catch (err) {
    resetDedupArmStates();
    showToast(err.message || "Không thể dọn ảnh trùng.", "error");
  }
}

async function handleRestoreTrash() {
  try {
    const res = await API.restoreTrash();
    showToast(res.message, "success");
    await loadAndScan(res.root_path || state.currentPath);
    if (!els.dedupModal.hidden && state.scan) {
      await openDedupModal();
    }
  } catch (err) {
    showToast(err.message || "Không thể khôi phục thùng rác.", "error");
  }
}

async function handleEmptyTrash() {
  if (!state.currentPath) return;
  if (!state.emptyTrashArmed) {
    state.emptyTrashArmed = true;
    els.btnDedupEmptyTrash.classList.add("armed");
    els.btnDedupEmptyTrash.textContent = "Bấm lần nữa để xóa vĩnh viễn!";
    return;
  }
  try {
    const res = await API.emptyTrash(state.currentPath, true);
    showToast(res.message, "success");
    resetDedupArmStates();
    await refreshTrashStatusSilently();
    if (!els.dedupModal.hidden && state.scan) {
      await openDedupModal();
    }
  } catch (err) {
    resetDedupArmStates();
    showToast(err.message || "Không thể dọn sạch thùng rác.", "error");
  }
}

function closeModal(id) {
  const modal = document.getElementById(id);
  if (!modal) return;
  if (id === "inspector-modal") {
    const vid = modal.querySelector("video");
    if (vid) vid.pause();
  }
  if (id === "dedup-modal") {
    resetDedupArmStates();
  }
  modal.hidden = true;
}

function bindEvents() {
  document.querySelectorAll("[data-close-modal]").forEach((btn) => {
    btn.addEventListener("click", () => closeModal(btn.dataset.closeModal));
  });
  document.querySelectorAll(".modal-backdrop").forEach((bd) => {
    bd.addEventListener("click", (e) => {
      if (e.target === bd) closeModal(bd.id);
    });
  });
  window.addEventListener("keydown", async (e) => {
    const allModals = [
      "vision-estimate-modal",
      "dedup-modal",
      "pro-modal",
      "audit-modal",
      "inspector-modal",
      "folder-peek-modal",
      "folder-modal",
    ];
    if (e.key === "Escape") {
      allModals.forEach(closeModal);
      return;
    }

    const activeTag = document.activeElement?.tagName?.toLowerCase() || "";
    const inField = ["input", "textarea", "select"].includes(activeTag);
    const anyOtherModalOpen = allModals
      .filter((id) => id !== "inspector-modal")
      .some((id) => !document.getElementById(id)?.hidden);

    // Lightroom-style shortcuts while Inspector is open
    if (!els.inspectorModal.hidden && !anyOtherModalOpen && !inField) {
      if (e.key === "ArrowRight") {
        e.preventDefault();
        navigateInspector(1);
        return;
      }
      if (e.key === "ArrowLeft") {
        e.preventDefault();
        navigateInspector(-1);
        return;
      }
      if (e.key === " ") {
        e.preventDefault();
        closeModal("inspector-modal");
        return;
      }
      if (e.key.toLowerCase() === "l" && state.inspectedItemId) {
        e.preventDefault();
        const fld = state.fileToFolder[state.inspectedItemId];
        if (fld) {
          await teachAiFromMove([state.inspectedItemId], fld.name);
          openInspector(state.inspectedItemId);
        }
        return;
      }
      if (/^[1-9]$/.test(e.key) && state.inspectedItemId) {
        const target = state.plan?.folders?.[Number(e.key) - 1];
        if (target) {
          e.preventDefault();
          reassignItemToFolder(state.inspectedItemId, target.id);
          openInspector(state.inspectedItemId);
          showToast(`Đã chuyển → ${target.name} (bấm L để nhớ gu)`);
        }
        return;
      }
    }

    // Space outside modals opens Inspector on selected or first visible item
    const anyModalOpen = allModals.some((id) => !document.getElementById(id)?.hidden);
    if (!anyModalOpen && !inField && activeTag !== "button" && !state.isSorting && e.key === " ") {
      const seq = getInspectorSequence();
      const firstSelected = state.selectedIds.size > 0 ? [...state.selectedIds][0] : null;
      const targetId = firstSelected || seq[0]?.id;
      if (targetId) {
        e.preventDefault();
        openInspector(targetId);
      }
      return;
    }

    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "o") {
      if (anyModalOpen || inField || state.isSorting) return;
      e.preventDefault();
      if (getDesktopBridge()?.pick_folder) {
        const chosen = await pickNativeFolder(state.currentPath);
        if (chosen) await loadAndScan(chosen);
      } else {
        folderPicker.open(state.currentPath);
      }
    }
  });

  if (els.btnInspectorPrev) {
    els.btnInspectorPrev.addEventListener("click", () => navigateInspector(-1));
  }
  if (els.btnInspectorNext) {
    els.btnInspectorNext.addEventListener("click", () => navigateInspector(1));
  }
  if (els.workflowPresetSelect) {
    els.workflowPresetSelect.addEventListener("change", async () => {
      const pid = els.workflowPresetSelect.value;
      if (!pid) return;
      const profile = state.profiles.find((p) => p.id === pid);
      if (profile) await applyWorkflowProfile(profile);
    });
  }
  if (els.btnSaveProfile) {
    els.btnSaveProfile.addEventListener("click", async () => {
      const name = (els.newProfileName?.value || "").trim();
      if (!name) {
        showToast("Hãy nhập tên kịch bản trước khi lưu.", "warning");
        els.newProfileName?.focus();
        return;
      }
      try {
        const res = await API.saveProfile({
          name,
          op_mode: state.opMode,
          strategy_mode: state.strategyMode,
          isolate_duplicates: els.optIsolateDup ? els.optIsolateDup.checked : state.proOptions.isolateDuplicates,
          split_raw_jpg: els.optSplitRawJpg ? els.optSplitRawJpg.checked : state.proOptions.splitRawJpg,
          skip_existing: els.optSkipExisting ? els.optSkipExisting.checked : state.proOptions.skipExisting,
          rename_template:
            els.optRenamePreset?.value === "custom"
              ? (els.optRenameCustom?.value || "").trim()
              : (els.optRenamePreset?.value ?? state.proOptions.renameTemplate),
          dup_sensitivity: els.optDupSensitivity?.value || state.proOptions.dupSensitivity,
        });
        state.profiles = res.profiles || [];
        if (els.newProfileName) els.newProfileName.value = "";
        renderWorkflowProfilesUI();
        showToast(`Đã lưu kịch bản "${name}"!`, "success");
      } catch (err) {
        showToast(err.message || "Không lưu được kịch bản.", "error");
      }
    });
  }
  if (els.btnVisionStop) {
    els.btnVisionStop.addEventListener("click", async () => {
      els.btnVisionStop.disabled = true;
      els.btnVisionStop.textContent = "Đang dừng...";
      try {
        await API.cancelVision(state.vision.activeJobId);
      } catch (_) {}
      window.setTimeout(() => {
        if (els.btnVisionStop) els.btnVisionStop.textContent = "Dừng";
      }, 1500);
    });
  }
  if (els.btnEstimateConfirm) {
    els.btnEstimateConfirm.addEventListener("click", () => {
      const pending = state.pendingEstimate || { force: false, limit: null };
      state.pendingEstimate = null;
      closeModal("vision-estimate-modal");
      runVisionIndex(pending.force, pending.limit, false, true);
    });
  }
  if (els.btnUpdatePill) {
    els.btnUpdatePill.addEventListener("click", () => {
      const url = state.updateInfo?.download_url || state.updateInfo?.release_url;
      if (url) openExternalUrl(url);
    });
  }
  if (els.optExplorerContextMenu) {
    els.optExplorerContextMenu.addEventListener("change", async () => {
      try {
        const res = await API.setExplorerMenu(els.optExplorerContextMenu.checked);
        els.optExplorerContextMenu.checked = Boolean(res.installed);
        showToast(res.message || "Đã cập nhật menu chuột phải Explorer.", res.error ? "error" : "success");
      } catch (err) {
        showToast(err.message || "Không thể cập nhật menu Explorer.", "error");
      }
    });
  }
  if (els.optAutoUpdateCheck) {
    els.optAutoUpdateCheck.addEventListener("change", async () => {
      try {
        await API.saveUpdatePrefs(els.optAutoUpdateCheck.checked);
        showToast(els.optAutoUpdateCheck.checked ? "Đã bật tự kiểm tra cập nhật." : "Đã tắt tự kiểm tra cập nhật.");
      } catch (err) {
        showToast(err.message || "Không lưu được tùy chọn cập nhật.", "error");
      }
    });
  }
  if (els.btnCheckUpdateNow) {
    els.btnCheckUpdateNow.addEventListener("click", () => checkAppUpdates(true));
  }

  window.addEventListener("pywebviewready", () => {
    syncDesktopModeUI();
  });

  els.btnOpenFolder.addEventListener("click", () => folderPicker.open(state.currentPath));
  els.btnChooseAnother.addEventListener("click", () => folderPicker.open(state.currentPath));
  if (els.btnPickTargetRoot) {
    els.btnPickTargetRoot.addEventListener("click", async () => {
      const chosen = await pickNativeFolder(els.optTargetRoot?.value || state.currentPath);
      if (chosen && els.optTargetRoot) {
        els.optTargetRoot.value = chosen;
      }
    });
  }
  if (els.btnPeekOpenExplorer) {
    els.btnPeekOpenExplorer.addEventListener("click", () => openPathInExplorer(state.peekCurrentPath));
  }
  if (els.btnOpenRootExplorer) {
    els.btnOpenRootExplorer.addEventListener("click", () =>
      openPathInExplorer(state.proOptions.targetRoot || state.currentPath)
    );
  }
  const _bindDesktopExport = (anchorEl, ext) => {
    if (!anchorEl) return;
    anchorEl.addEventListener("click", async (e) => {
      const bridge = getDesktopBridge();
      if (!bridge || typeof bridge.save_export !== "function") return;
      const href = anchorEl.getAttribute("href") || "";
      if (!href || !href.startsWith("/api/export/")) return;
      e.preventDefault();
      const jobId = state.latestUndoJob?.job_id || "report";
      const res = await bridge.save_export(href, `loc-hinh-anh-pro-${jobId}.${ext}`);
      if (res?.ok && res.saved_path) {
        showToast(`Đã lưu báo cáo tại: ${res.saved_path}`, "success");
      } else if (res && !res.cancelled && res.error) {
        showToast(res.error, "error");
      }
    });
  };
  _bindDesktopExport(els.btnExportCsv, "csv");
  _bindDesktopExport(els.btnExportHtml, "html");
  if (els.btnVisionGetKey) {
    els.btnVisionGetKey.addEventListener("click", () => openExternalUrl("https://aistudio.google.com/apikey"));
  }
  els.btnProOptions.addEventListener("click", () => openProModal(false));
  els.btnOpenDedup.addEventListener("click", openDedupModal);
  els.btnRescan.addEventListener("click", () => loadAndScan(state.currentPath));
  els.btnUndo.addEventListener("click", handleUndo);
  els.btnUndoInline.addEventListener("click", handleUndo);
  els.btnReverify.addEventListener("click", handleReverifyDisk);
  els.btnResetDemoEmpty.addEventListener("click", handleResetDemo);
  els.btnAuditPlan.addEventListener("click", openAuditModal);
  els.btnAuditProceed.addEventListener("click", handleStartSort);

  // Duplicate Cleanup modal events
  document.querySelectorAll(".sens-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchDedupSensitivity(btn.dataset.sens));
  });
  els.btnDedupSelectSuggested.addEventListener("click", () => {
    state.dedupSelectedIds.clear();
    for (const grp of state.dedupPayload?.groups || []) {
      for (const m of grp.members) {
        if (!m.dup_keep_best) state.dedupSelectedIds.add(m.id);
      }
    }
    renderDedupModal();
  });
  els.btnDedupSelectExact.addEventListener("click", () => {
    state.dedupSelectedIds.clear();
    for (const grp of state.dedupPayload?.groups || []) {
      for (const m of grp.members) {
        if (!m.dup_keep_best && m.dup_sha256_verified) state.dedupSelectedIds.add(m.id);
      }
    }
    renderDedupModal();
  });
  els.btnDedupClearSel.addEventListener("click", () => {
    state.dedupSelectedIds.clear();
    renderDedupModal();
  });
  els.btnDedupQuarantine.addEventListener("click", () => handleDedupCleanup("quarantine"));
  els.btnDedupPerm.addEventListener("click", () => handleDedupCleanup("permanent"));
  els.btnDedupRestoreTrash.addEventListener("click", handleRestoreTrash);
  els.btnDedupEmptyTrash.addEventListener("click", handleEmptyTrash);

  // Multi-facet filter drawer & sort events
  els.mediaSort.addEventListener("change", () => {
    state.sortBy = els.mediaSort.value;
    renderCurrentView();
  });
  els.btnAdvFilter.addEventListener("click", () => {
    state.advFiltersOpen = !state.advFiltersOpen;
    syncAdvFilterUI();
  });
  els.btnClearAdvFilters.addEventListener("click", resetAdvancedFilters);
  els.btnAfReset.addEventListener("click", resetAdvancedFilters);
  document.querySelectorAll(".af-chip.preset").forEach((btn) => {
    btn.addEventListener("click", () => applyFilterPreset(btn.dataset.preset));
  });
  els.afFlagsWrap.querySelectorAll(".af-chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      const fl = btn.dataset.flag;
      if (state.advFilters.flags.has(fl)) state.advFilters.flags.delete(fl);
      else state.advFilters.flags.add(fl);
      syncAdvFilterUI();
      renderCurrentView();
    });
  });
  [
    [els.afDevice, "device"],
    [els.afLens, "lens"],
    [els.afCity, "city"],
    [els.afSize, "sizeBracket"],
    [els.afOrient, "orientation"],
    [els.afDatePreset, "datePreset"],
    [els.afDateFrom, "dateFrom"],
    [els.afDateTo, "dateTo"],
  ].forEach(([el, key]) => {
    el.addEventListener("change", () => {
      state.advFilters[key] = el.value;
      syncAdvFilterUI();
      renderCurrentView();
    });
  });

  els.btnThemeToggle.addEventListener("click", () => {
    const curr = document.documentElement.getAttribute("data-theme") || "light";
    applyTheme(curr === "dark" ? "light" : "dark");
  });

  els.btnSoundToggle.addEventListener("click", () => {
    const on = choreographer.sound.toggle();
    updateSoundIcon();
    showToast(on ? "Đã bật âm thanh màn trập nhẹ" : "Đã tắt âm thanh");
  });

  // Pro options modal events
  els.optRenamePreset.addEventListener("change", updateRenamePreview);
  els.optRenameCustom.addEventListener("input", updateRenamePreview);
  els.btnPruneCache.addEventListener("click", async () => {
    try {
      const res = await API.pruneCache(true);
      showToast(`Đã dọn ${res.removed_thumbs} ảnh cache (${formatBytes(res.freed_bytes)})`, "success");
      await refreshCacheStats();
    } catch (err) {
      showToast(err.message || "Không thể dọn cache.", "error");
    }
  });
  els.btnProApply.addEventListener("click", async () => {
    if ((els.optVisionApiKey?.value || "").trim()) {
      const savedOk = await saveVisionApiKeyFromInput({ runTest: true });
      if (!savedOk) return;
    }
    const preset = els.optRenamePreset.value;
    const tpl = preset === "custom" ? els.optRenameCustom.value.trim() : preset;
    const sensChanged = els.optDupSensitivity.value !== state.proOptions.dupSensitivity;
    state.proOptions.isolateDuplicates = els.optIsolateDup.checked;
    state.proOptions.splitRawJpg = els.optSplitRawJpg.checked;
    state.proOptions.skipExisting = els.optSkipExisting.checked;
    state.proOptions.targetRoot = els.optTargetRoot.value.trim();
    state.proOptions.renameTemplate = tpl;
    state.proOptions.animMode = els.optAnimMode.value;
    state.proOptions.dupSensitivity = els.optDupSensitivity.value;
    localStorage.setItem("lhap_isolate_dup", state.proOptions.isolateDuplicates ? "1" : "0");
    localStorage.setItem("lhap_split_raw", state.proOptions.splitRawJpg ? "1" : "0");
    localStorage.setItem("lhap_skip_existing", state.proOptions.skipExisting ? "1" : "0");
    localStorage.setItem("lhap_target_root", state.proOptions.targetRoot);
    localStorage.setItem("lhap_rename_tpl", state.proOptions.renameTemplate);
    localStorage.setItem("lhap_anim_mode", state.proOptions.animMode);
    localStorage.setItem("lhap_dup_sens", state.proOptions.dupSensitivity);
    choreographer.setPerfMode(state.proOptions.animMode);
    if (els.optVisionModel && els.optVisionMaxCandidates) {
      const nextModel = els.optVisionModel.value;
      const nextMax = Number(els.optVisionMaxCandidates.value || 80);
      const nextAuto = els.optAutoVision ? els.optAutoVision.checked : true;
      const nextSpeed = els.optVisionSpeed ? els.optVisionSpeed.value : (state.vision.status?.speed_profile || "hyper");
      if (
        !state.vision.status ||
        state.vision.status.model !== nextModel ||
        state.vision.status.speed_profile !== nextSpeed ||
        state.vision.status.max_candidates !== nextMax ||
        Boolean(state.vision.status.auto_vision_on_scan) !== nextAuto
      ) {
        try {
          state.vision.status = await API.saveVisionConfig({
            model: nextModel,
            speed_profile: nextSpeed,
            max_candidates: nextMax,
            auto_vision_on_scan: nextAuto,
          });
          syncVisionModeUI();
        } catch (err) {
          showToast(err.message || "Không lưu được cấu hình AI Vision.", "error");
        }
      }
    }
    updateProStatusChip();
    closeModal("pro-modal");
    if (sensChanged && state.currentPath) {
      await loadAndScan(state.currentPath);
    } else if (state.scan) {
      await requestPlan(state.strategyMode, state.dateGranularity);
    }
    showToast("Đã áp dụng Tùy chọn Pro!", "success");
  });

  els.addRuleForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const resp = await API.createRule(els.ruleField.value, els.ruleValue.value, els.ruleTarget.value);
      state.rules = resp.rules || [];
      els.ruleValue.value = "";
      els.ruleTarget.value = "";
      renderRulesList();
      showToast("Đã lưu quy tắc mới!", "success");
    } catch (err) {
      showToast(err.message || "Không thể lưu quy tắc.", "error");
    }
  });

  [els.modeMove, els.modeCopy].forEach((btn) => {
    btn.addEventListener("click", () => {
      state.opMode = btn.dataset.op;
      [els.modeMove, els.modeCopy].forEach((b) => {
        const active = b.dataset.op === state.opMode;
        b.classList.toggle("active", active);
        b.setAttribute("aria-checked", String(active));
      });
      updateCenterHub();
    });
  });

  document.querySelectorAll(".strategy-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (state.isSorting) return;
      requestPlan(btn.dataset.mode, state.dateGranularity);
    });
  });

  document.querySelectorAll(".gran-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (state.isSorting) return;
      requestPlan("date", btn.dataset.gran);
    });
  });

  document.querySelectorAll(".view-btn").forEach((btn) => {
    btn.addEventListener("click", () => setViewMode(btn.dataset.view));
  });

  document.querySelectorAll(".filter-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      state.mediaFilter = pill.dataset.filter;
      document.querySelectorAll(".filter-pill").forEach((p) => p.classList.toggle("active", p === pill));
      renderCurrentView();
    });
  });

  els.mediaSearch.addEventListener("input", () => {
    state.searchQuery = els.mediaSearch.value;
    renderCurrentView();
  });

  els.toggleRecursive.addEventListener("change", () => {
    state.recursive = els.toggleRecursive.checked;
    if (state.currentPath) loadAndScan(state.currentPath);
  });

  els.btnToggleAllFolders.addEventListener("click", () => {
    if (!state.plan?.folders || state.isSorting) return;
    const allChecked = state.plan.folders.every((f) => f.enabled);
    state.plan.folders.forEach((f) => {
      f.enabled = !allChecked;
    });
    rebuildFileToFolderMap();
    renderFoldersList();
    renderCurrentView();
    updateCenterHub();
  });

  els.inspectorFolderSelect.addEventListener("change", () => {
    reassignItemToFolder(state.inspectedItemId, els.inspectorFolderSelect.value);
    const btn = els.inspectorFolderSelect.parentElement?.querySelector(".inspector-learn-btn");
    const selFld = (state.plan?.folders || []).find((f) => f.id === els.inspectorFolderSelect.value);
    if (btn && selFld) btn.textContent = `Dạy AI nhớ → "${selFld.name}"`;
  });

  if (els.aiChatBar) {
    els.aiChatBar.addEventListener("submit", (e) => {
      e.preventDefault();
      runAiChatFilter(els.aiChatInput.value);
    });
  }

  if (els.aiChatInput && els.btnAiChatClearInput) {
    els.aiChatInput.addEventListener("input", () => {
      els.btnAiChatClearInput.hidden = !els.aiChatInput.value.trim();
    });
    els.btnAiChatClearInput.addEventListener("click", () => {
      els.aiChatInput.value = "";
      els.btnAiChatClearInput.hidden = true;
      els.aiChatInput.focus();
    });
  }

  renderExamplePills();

  if (els.btnAiChatScope) {
    els.btnAiChatScope.addEventListener("click", () => {
      if (state.isSorting || !state.aiChat.active || !state.aiChat.folderId) return;
      state.aiChat.onlyThisFolder = !state.aiChat.onlyThisFolder;
      syncAiChatBarUI();
      rebuildAiChatPlanView();
    });
  }

  if (els.btnAiChatClear) {
    els.btnAiChatClear.addEventListener("click", () => {
      if (state.isSorting) return;
      clearAiChatFilter();
      if (els.btnAiChatClearInput) els.btnAiChatClearInput.hidden = true;
    });
  }

  if (els.learningStatusPill) {
    els.learningStatusPill.addEventListener("click", () => openProModal("learning"));
  }

  if (els.btnLearningClear) {
    els.btnLearningClear.addEventListener("click", async () => {
      try {
        const res = await API.clearLearningMemory();
        await refreshLearningMemory();
        if (state.currentPath) await loadAndScan(state.currentPath);
        showToast(`Đã đặt lại trí nhớ AI (${res.removed || 0} mẫu).`);
      } catch (err) {
        showToast(err.message || "Không thể đặt lại trí nhớ AI.", "error");
      }
    });
  }

  if (els.btnVisionMode) {
    els.btnVisionMode.addEventListener("click", async () => {
      if (state.isSorting || state.vision.busy) return;
      if (!state.vision.status?.configured) {
        showToast("Bắt buộc gắn Gemini API Key để bật AI Lớp 2 trước khi lọc hoặc phân loại.", "warning");
      }
      await openProModal(true);
    });
  }

  if (els.btnVisionIndex) {
    els.btnVisionIndex.addEventListener("click", () => runVisionIndex(false));
  }
  if (els.btnVisionIndexModal) {
    els.btnVisionIndexModal.addEventListener("click", () => runVisionIndex(false));
  }

  if (els.btnVisionSaveKey) {
    els.btnVisionSaveKey.addEventListener("click", () => saveVisionApiKeyFromInput({ runTest: true }));
  }

  if (els.optVisionApiKey) {
    els.optVisionApiKey.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        saveVisionApiKeyFromInput({ runTest: true });
      }
    });
  }

  if (els.btnVisionToggleKey && els.optVisionApiKey) {
    els.btnVisionToggleKey.addEventListener("click", () => {
      const masked = els.optVisionApiKey.classList.toggle("secret-input-masked");
      els.btnVisionToggleKey.textContent = masked ? "Hiện" : "Ẩn";
    });
  }

  if (els.btnVisionTestKey) {
    els.btnVisionTestKey.addEventListener("click", async () => {
      els.btnVisionTestKey.disabled = true;
      const origTxt = els.btnVisionTestKey.textContent;
      els.btnVisionTestKey.textContent = "Đang thử...";
      try {
        const res = await API.testVisionConnection();
        if (res?.ok) {
          showToast(`${res.message} (${res.key_masked})`, "success");
        } else {
          showToast(res?.message || "Kiểm tra key thất bại.", "warning");
        }
      } catch (err) {
        showToast(err.message || "Không kiểm tra được key.", "error");
      } finally {
        els.btnVisionTestKey.textContent = origTxt;
        syncVisionModeUI();
      }
    });
  }

  if (els.btnVisionClearKey) {
    els.btnVisionClearKey.addEventListener("click", async () => {
      try {
        const st = await API.saveVisionConfig({ clear_key: true });
        state.vision.status = st;
        state.vision.enabled = Boolean(st.configured);
        sessionStorage.setItem("lhap_vision_off", st.configured ? "0" : "1");
        syncVisionModeUI();
        showToast(
          st.configured
            ? `Đã xóa key lưu trên máy (đang dùng biến môi trường ${st.key_masked}).`
            : "Đã xóa Gemini API Key khỏi máy."
        );
      } catch (err) {
        showToast(err.message || "Không thể xóa API Key.", "error");
      }
    });
  }

  if (els.btnVisionClearCache) {
    els.btnVisionClearCache.addEventListener("click", async () => {
      try {
        const res = await API.clearVisionCache();
        showToast(`Đã xóa ${res.removed_rows} mô tả AI Vision khỏi cache SQLite.`, "success");
        await refreshVisionStatus();
        if (state.currentPath) await loadAndScan(state.currentPath);
      } catch (err) {
        showToast(err.message || "Không thể xóa cache AI.", "error");
      }
    });
  }

  els.btnStartSort.addEventListener("click", handleStartSort);
}

async function init() {
  window.__lhapOpenExternalFolder = (path) => {
    if (path && !state.isSorting) loadAndScan(path);
  };
  applyTheme(localStorage.getItem("lhap_theme") || "light");
  choreographer.setPerfMode(state.proOptions.animMode);
  updateSoundIcon();
  bindEvents();
  syncDesktopModeUI();
  try {
    const health = await API.getHealth();
    state.desktop.active = Boolean(health?.desktop_mode || getDesktopBridge());
    state.desktop.platform = health?.platform || state.desktop.platform || "";
    state.desktop.frozen = Boolean(health?.frozen);
  } catch (_) {}
  syncDesktopModeUI();
  await Promise.all([
    renderRulesList(),
    refreshVisionStatus(),
    refreshLearningMemory(),
    refreshWorkflowProfiles(),
  ]);
  try {
    const drives = await API.getDrives();
    await loadAndScan(drives.initial_path || drives.default_path);
  } catch (err) {
    showToast(err.message || "Không thể khởi động ứng dụng.", "error");
  }
  // Lightweight non-blocking update check (24h cached)
  checkAppUpdates(false);
}

init();
