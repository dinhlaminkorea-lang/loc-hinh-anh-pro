/**
 * Drive & Folder Picker Modal controller for Lọc Hình Ảnh Pro.
 */
class FolderPicker {
  constructor({ onSelectFolder, onResetDemo, onToast, onPickNative = null, onTogglePin = null }) {
    this.onSelectFolder = onSelectFolder;
    this.onResetDemo = onResetDemo;
    this.onToast = onToast;
    this.onPickNative = onPickNative;
    this.onTogglePin = onTogglePin;

    this.modal = document.getElementById("folder-modal");
    this.drivesList = document.getElementById("drives-list");
    this.recentSection = document.getElementById("recent-folders-section");
    this.recentList = document.getElementById("recent-folders-list");
    this.pathForm = document.getElementById("picker-path-form");
    this.pathInput = document.getElementById("picker-path-input");
    this.btnUp = document.getElementById("btn-picker-up");
    this.currentMeta = document.getElementById("picker-current-meta");
    this.foldersGrid = document.getElementById("picker-folders-grid");
    this.selectedPreview = document.getElementById("picker-selected-preview");
    this.btnConfirm = document.getElementById("btn-confirm-folder");
    this.btnResetDemo = document.getElementById("btn-reset-demo-modal");
    this.btnNativePick = document.getElementById("btn-native-explorer-pick");

    this.currentPath = "";
    this.parentPath = null;
    this.drives = [];
    this.recentFolders = [];
    this.pinnedFolders = [];

    this._bindEvents();
  }

  setNativePickerEnabled(enabled, label = "Chọn từ Windows Explorer...") {
    if (!this.btnNativePick) return;
    this.btnNativePick.hidden = !enabled;
    const span = this.btnNativePick.querySelector("span");
    if (span) span.textContent = label;
    else this.btnNativePick.textContent = label;
  }

  _bindEvents() {
    this.pathForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const target = this.pathInput.value.trim();
      if (target) this.browse(target);
    });

    this.btnUp.addEventListener("click", () => {
      if (this.parentPath) this.browse(this.parentPath);
    });

    this.btnConfirm.addEventListener("click", () => {
      if (!this.currentPath) return;
      this.close();
      this.onSelectFolder(this.currentPath);
    });

    this.btnResetDemo.addEventListener("click", async () => {
      this.close();
      await this.onResetDemo();
    });

    if (this.btnNativePick) {
      this.btnNativePick.addEventListener("click", async () => {
        if (typeof this.onPickNative === "function") {
          await this.onPickNative();
        }
      });
    }
  }

  async open(initialPath = "") {
    this.modal.hidden = false;
    try {
      const data = await API.getDrives();
      this.drives = data.drives || [];
      this.recentFolders = data.recent_folders || [];
      this.pinnedFolders = data.pinned_folders || [];
      this._renderRecentAndPinned(initialPath || data.default_path);
      this._renderDrives(initialPath || data.default_path);
      await this.browse(initialPath || data.default_path);
    } catch (err) {
      this.onToast(err.message || "Không thể đọc danh sách ổ đĩa.", "error");
    }
  }

  close() {
    this.modal.hidden = true;
  }

  _renderRecentAndPinned(activePath) {
    if (!this.recentSection || !this.recentList) return;
    const merged = [];
    const seen = new Set();
    for (const item of [...this.pinnedFolders, ...this.recentFolders]) {
      if (!item?.path || seen.has(item.path)) continue;
      seen.add(item.path);
      merged.push(item);
    }
    this.recentSection.hidden = merged.length === 0;
    this.recentList.innerHTML = "";
    for (const entry of merged) {
      const row = document.createElement("div");
      row.className = "recent-folder-row";
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `drive-item-btn recent-item-btn${entry.path === activePath ? " active" : ""}`;
      btn.title = entry.path;
      btn.innerHTML = `<span class="recent-item-name">${escapeHtml(entry.name || entry.path)}</span>`;
      btn.addEventListener("click", () => this.browse(entry.path));

      const pinBtn = document.createElement("button");
      pinBtn.type = "button";
      pinBtn.className = `recent-pin-btn${entry.pinned ? " pinned" : ""}`;
      pinBtn.title = entry.pinned ? "Bỏ ghim thư mục này" : "Ghim thư mục yêu thích";
      pinBtn.setAttribute("aria-label", pinBtn.title);
      pinBtn.textContent = entry.pinned ? "★" : "☆";
      pinBtn.addEventListener("click", async (e) => {
        e.stopPropagation();
        if (typeof this.onTogglePin === "function") {
          const res = await this.onTogglePin(entry.path);
          if (res && Array.isArray(res.pinned_folders)) {
            this.pinnedFolders = res.pinned_folders;
            const pinnedSet = new Set(this.pinnedFolders.map((p) => p.path));
            this.recentFolders = this.recentFolders.map((r) => ({ ...r, pinned: pinnedSet.has(r.path) }));
            this._renderRecentAndPinned(this.currentPath || activePath);
          }
        }
      });

      row.appendChild(btn);
      row.appendChild(pinBtn);
      this.recentList.appendChild(row);
    }
  }

  _renderDrives(activePath) {
    this.drivesList.innerHTML = "";
    for (const d of this.drives) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `drive-item-btn${d.is_demo ? " is-demo" : ""}${d.path === activePath ? " active" : ""}`;
      btn.innerHTML = `
        <span>${escapeHtml(d.label)}</span>
        <span class="drive-count">${d.media_count}</span>
      `;
      btn.addEventListener("click", () => {
        this.browse(d.path);
      });
      this.drivesList.appendChild(btn);
    }
  }

  async browse(path) {
    try {
      const listing = await API.listDirectory(path);
      this.currentPath = listing.path;
      this.parentPath = listing.parent;
      this.pathInput.value = listing.path;
      this.selectedPreview.textContent = listing.path;
      this.btnUp.disabled = !listing.parent;
      this.btnConfirm.disabled = !listing.is_safe;

      this.currentMeta.textContent = listing.is_safe
        ? `Chứa ${listing.media_count} tệp ảnh/video trực tiếp · ${listing.folders.length} thư mục con`
        : "Thư mục hệ thống được bảo vệ — hãy chọn thư mục con bên dưới.";

      this._renderDrives(listing.path);

      this.foldersGrid.innerHTML = "";
      if (listing.folders.length === 0) {
        const note = document.createElement("div");
        note.style.color = "var(--ink-muted)";
        note.style.fontSize = "12px";
        note.style.padding = "12px 4px";
        note.textContent = "Không có thư mục con nào ở đây.";
        this.foldersGrid.appendChild(note);
        return;
      }

      for (const f of listing.folders) {
        const tile = document.createElement("button");
        tile.type = "button";
        tile.className = "picker-folder-tile";
        tile.innerHTML = `
          <svg class="icon-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"></path>
          </svg>
          <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1">${escapeHtml(f.name)}</span>
          ${f.media_count > 0 ? `<span class="drive-count">${f.media_count}</span>` : ""}
        `;
        tile.addEventListener("click", () => this.browse(f.path));
        this.foldersGrid.appendChild(tile);
      }
    } catch (err) {
      this.onToast(err.message || "Không thể mở thư mục này.", "error");
    }
  }
}

window.FolderPicker = FolderPicker;
