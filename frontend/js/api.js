/**
 * API Client for Lọc Hình Ảnh Pro v2.1
 */
const API = {
  async request(url, options = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    if (!res.ok) {
      let detail = `Lỗi máy chủ (${res.status})`;
      try {
        const body = await res.json();
        detail = body.detail || body.message || detail;
      } catch (_) {}
      throw new Error(detail);
    }
    return res.json();
  },

  async _readNdjson(url, payload, onEvent, errorPrefix) {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      let detail = `${errorPrefix} (${res.status})`;
      try {
        const body = await res.json();
        detail = body.detail || detail;
      } catch (_) {}
      throw new Error(detail);
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() || "";
      for (const line of lines) {
        const trimmed = line.trim();
        if (!trimmed) continue;
        try {
          onEvent(JSON.parse(trimmed));
        } catch (err) {
          console.warn("Malformed NDJSON line:", trimmed, err);
        }
      }
    }

    const tail = buffer.trim();
    if (tail) {
      try {
        onEvent(JSON.parse(tail));
      } catch (_) {}
    }
  },

  getHealth() {
    return this.request("/api/health");
  },

  getDrives() {
    return this.request("/api/fs/drives");
  },

  listDirectory(path) {
    return this.request(`/api/fs/list?path=${encodeURIComponent(path)}`);
  },

  revealInExplorer(path) {
    return this.request("/api/fs/reveal", {
      method: "POST",
      body: JSON.stringify({ path }),
    });
  },

  resetDemo() {
    return this.request("/api/demo/reset", { method: "POST" });
  },

  scanStream(path, recursive, onEvent, dupSensitivity = "balanced") {
    return this._readNdjson(
      "/api/scan/stream",
      { path, recursive, dup_sensitivity: dupSensitivity },
      onEvent,
      "Lỗi quét thư mục"
    );
  },

  suggest(scanId, mode, dateGranularity = "month", isolateDuplicates = true) {
    return this.request("/api/suggest", {
      method: "POST",
      body: JSON.stringify({
        scan_id: scanId,
        mode,
        date_granularity: dateGranularity,
        isolate_duplicates: isolateDuplicates,
      }),
    });
  },

  chatFilter(scanId, query, criteriaOverride = null, folderNameOverride = null) {
    return this.request("/api/chat-filter", {
      method: "POST",
      body: JSON.stringify({
        scan_id: scanId,
        query,
        criteria_override: criteriaOverride,
        folder_name_override: folderNameOverride,
      }),
    });
  },

  getVisionStatus() {
    return this.request("/api/vision/status");
  },

  saveVisionConfig(payload) {
    return this.request("/api/vision/config", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  testVisionConnection() {
    return this.request("/api/vision/test", { method: "POST" });
  },

  clearVisionCache() {
    return this.request("/api/vision/cache/clear", { method: "POST" });
  },

  estimateVision(scanId, force = false, limit = null, model = null) {
    return this.request("/api/vision/estimate", {
      method: "POST",
      body: JSON.stringify({ scan_id: scanId, force, limit, model: model || null }),
    });
  },

  cancelVision(jobId = null) {
    return this.request("/api/vision/cancel", {
      method: "POST",
      body: JSON.stringify({ job_id: jobId || null }),
    });
  },

  pinFolder(path) {
    return this.request("/api/fs/pin", {
      method: "POST",
      body: JSON.stringify({ path }),
    });
  },

  getProfiles() {
    return this.request("/api/profiles");
  },

  saveProfile(payload) {
    return this.request("/api/profiles", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  deleteProfile(profileId) {
    return this.request(`/api/profiles/${encodeURIComponent(profileId)}`, {
      method: "DELETE",
    });
  },

  checkUpdate(force = false) {
    return this.request(`/api/update/check?force=${force ? "true" : "false"}`);
  },

  saveUpdatePrefs(enabled) {
    return this.request("/api/update/prefs", {
      method: "POST",
      body: JSON.stringify({ enabled: Boolean(enabled) }),
    });
  },

  getExplorerMenuStatus() {
    return this.request("/api/desktop/explorer-menu");
  },

  setExplorerMenu(enabled) {
    return this.request("/api/desktop/explorer-menu", {
      method: "POST",
      body: JSON.stringify({ enabled: Boolean(enabled) }),
    });
  },

  visionIndexStream(scanId, force, model, onEvent, limit = null, jobId = null) {
    return this._readNdjson(
      "/api/vision/index/stream",
      { scan_id: scanId, force, model: model || null, limit, job_id: jobId || null },
      onEvent,
      "Lỗi quét AI nhìn ảnh"
    );
  },

  chatFilterVisionStream(payload, onEvent) {
    return this._readNdjson(
      "/api/chat-filter/vision/stream",
      payload,
      onEvent,
      "Lỗi lọc AI nhìn ảnh"
    );
  },

  getLearningMemory() {
    return this.request("/api/learning/memory");
  },

  recordLearningFeedback(scanId, fileIds, targetFolder, targetCategory = "") {
    return this.request("/api/learning/feedback", {
      method: "POST",
      body: JSON.stringify({
        scan_id: scanId,
        file_ids: fileIds,
        target_folder: targetFolder,
        target_category: targetCategory,
      }),
    });
  },

  deleteLearningEntry(entryId) {
    return this.request(`/api/learning/memory/${encodeURIComponent(entryId)}`, {
      method: "DELETE",
    });
  },

  clearLearningMemory() {
    return this.request("/api/learning/memory/clear", { method: "POST" });
  },

  audit(scanId, mode, folders) {
    return this.request("/api/audit", {
      method: "POST",
      body: JSON.stringify({
        scan_id: scanId,
        mode,
        folders,
      }),
    });
  },

  getDuplicates(scanId) {
    return this.request(`/api/duplicates/${encodeURIComponent(scanId)}`);
  },

  cleanupDuplicates(scanId, fileIds, action = "quarantine", confirmPermanent = false) {
    return this.request("/api/duplicates/cleanup", {
      method: "POST",
      body: JSON.stringify({
        scan_id: scanId,
        file_ids: fileIds,
        action,
        confirm_permanent: confirmPermanent,
      }),
    });
  },

  restoreTrash(batchId = null) {
    return this.request("/api/duplicates/restore", {
      method: "POST",
      body: JSON.stringify({ batch_id: batchId }),
    });
  },

  emptyTrash(rootPath, confirmPermanent = true) {
    return this.request("/api/duplicates/empty-trash", {
      method: "POST",
      body: JSON.stringify({
        root_path: rootPath,
        confirm_permanent: confirmPermanent,
      }),
    });
  },

  getCacheStats() {
    return this.request("/api/cache/stats");
  },

  pruneCache(clearAll = true) {
    return this.request("/api/cache/prune", {
      method: "POST",
      body: JSON.stringify({ clear_all: clearAll, max_mb: 400 }),
    });
  },

  verifyJob(jobId) {
    return this.request(`/api/verify/${encodeURIComponent(jobId)}`);
  },

  refile(jobId, fileId, targetFolderName) {
    return this.request("/api/refile", {
      method: "POST",
      body: JSON.stringify({
        job_id: jobId,
        file_id: fileId,
        target_folder_name: targetFolderName,
      }),
    });
  },

  getRules() {
    return this.request("/api/rules");
  },

  createRule(field, value, targetFolder, label = "") {
    return this.request("/api/rules", {
      method: "POST",
      body: JSON.stringify({ field, value, target_folder: targetFolder, label }),
    });
  },

  toggleRule(ruleId) {
    return this.request(`/api/rules/toggle/${encodeURIComponent(ruleId)}`, {
      method: "POST",
    });
  },

  deleteRule(ruleId) {
    return this.request(`/api/rules/${encodeURIComponent(ruleId)}`, {
      method: "DELETE",
    });
  },

  getExportUrl(jobId, format = "csv") {
    return `/api/export/${encodeURIComponent(jobId)}?format=${encodeURIComponent(format)}`;
  },

  getHistory() {
    return this.request("/api/history");
  },

  undo(jobId = null) {
    return this.request("/api/undo", {
      method: "POST",
      body: JSON.stringify({ job_id: jobId }),
    });
  },

  getFolderContents(path) {
    return this.request(`/api/folder-contents?path=${encodeURIComponent(path)}`);
  },

  organizeStream(payload, onEvent) {
    return this._readNdjson(
      "/api/organize/stream",
      payload,
      onEvent,
      "Lỗi phân loại"
    );
  },
};
