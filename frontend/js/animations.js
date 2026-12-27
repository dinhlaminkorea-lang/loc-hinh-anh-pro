/**
 * GPU-accelerated flying-thumbnail animation engine v3.0 for Lọc Hình Ảnh Pro.
 * - Pure Web Animations API (element.animate) compositor keyframes — zero per-card rAF loops & zero forced reflows.
 * - Tangent banking along cubic Bézier flight paths + folder-wave flocking ribbons.
 * - Lightweight landing ripple ring & mini mosaic thumbnail fan (throttled per folder).
 * - Smart LOD / performance modes: "auto" | "high" | "lite" + full prefers-reduced-motion support.
 * - Stacked Pair Flight: RAW+JPG & Live Photo twins fly together as a sticky layered card pair.
 * - Reverse Flight Undo via WAAPI.
 */
class SoundFX {
  constructor() {
    this.enabled = localStorage.getItem("lhap_sound") === "1";
    this.ctx = null;
  }

  _ensureCtx() {
    if (!this.enabled) return null;
    if (!this.ctx && (window.AudioContext || window.webkitAudioContext)) {
      const AC = window.AudioContext || window.webkitAudioContext;
      this.ctx = new AC();
    }
    if (this.ctx && this.ctx.state === "suspended") {
      this.ctx.resume().catch(() => {});
    }
    return this.ctx;
  }

  toggle() {
    this.enabled = !this.enabled;
    localStorage.setItem("lhap_sound", this.enabled ? "1" : "0");
    if (this.enabled) this.playShutter();
    return this.enabled;
  }

  playShutter() {
    const ctx = this._ensureCtx();
    if (!ctx) return;
    const now = ctx.currentTime;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "triangle";
    osc.frequency.setValueAtTime(580, now);
    osc.frequency.exponentialRampToValueAtTime(140, now + 0.055);
    gain.gain.setValueAtTime(0.08, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.06);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(now);
    osc.stop(now + 0.065);
  }

  playLand() {
    const ctx = this._ensureCtx();
    if (!ctx) return;
    const now = ctx.currentTime;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "sine";
    osc.frequency.setValueAtTime(420, now);
    osc.frequency.exponentialRampToValueAtTime(640, now + 0.04);
    gain.gain.setValueAtTime(0.025, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.045);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(now);
    osc.stop(now + 0.05);
  }

  playDone() {
    const ctx = this._ensureCtx();
    if (!ctx) return;
    const now = ctx.currentTime;
    [523.25, 659.25, 783.99].forEach((freq, i) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(freq, now + i * 0.07);
      gain.gain.setValueAtTime(0.001, now + i * 0.07);
      gain.gain.linearRampToValueAtTime(0.065, now + i * 0.07 + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.001, now + i * 0.07 + 0.28);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now + i * 0.07);
      osc.stop(now + i * 0.07 + 0.3);
    });
  }
}

class FlightChoreographer {
  constructor(stageEl, arcLayerEl) {
    this.stageEl = stageEl;
    this.arcLayerEl = arcLayerEl;
    this.queue = [];
    this.activeCount = 0;
    this.activeAnims = new Set();
    this.running = false;
    this.totalScheduled = 0;
    this.landedCount = 0;
    this.visualLaunched = 0;
    this.maxVisualFlights = 42;
    this.maxConcurrent = 14;
    this.resolveIdle = null;
    this.staggerTimer = null;
    this.staggerMs = 58;
    this.wavePauseMs = 90;
    this.flightDurationMs = 680;
    this._lastWaveFolderId = null;
    this._waveIndex = 0;
    this._lastFolderFx = new Map();
    this.sound = new SoundFX();
    this.perfMode = localStorage.getItem("lhap_anim_mode") || "auto";
    this.reducedMotion =
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    this._applyPerfModeSettings();
  }

  setPerfMode(mode) {
    this.perfMode = ["auto", "high", "lite"].includes(mode) ? mode : "auto";
    localStorage.setItem("lhap_anim_mode", this.perfMode);
    this._applyPerfModeSettings();
  }

  _applyPerfModeSettings() {
    if (this.perfMode === "lite") {
      this.maxConcurrent = 6;
      this.wavePauseMs = 45;
    } else {
      this.maxConcurrent = 14;
      this.wavePauseMs = 90;
    }
  }

  drawPreviewArc(fromEl, toEl, color = "#d94e28") {
    if (!this.arcLayerEl || this.reducedMotion || this.perfMode === "lite" || !fromEl || !toEl) return;
    const a = fromEl.getBoundingClientRect();
    const b = toEl.getBoundingClientRect();
    if (a.width === 0 || b.width === 0) return;

    const clampY = (el, y) => {
      const box = el.closest(".folders-list, .source-body");
      if (!box) return y;
      const r = box.getBoundingClientRect();
      if (r.height < 40) return y;
      return Math.max(r.top + 18, Math.min(r.bottom - 18, y));
    };

    const x1 = a.left + a.width * 0.5;
    const y1 = clampY(fromEl, a.top + a.height * 0.5);
    const x2 = b.left + Math.min(b.width * 0.35, 96);
    const rawY2 = b.top + b.height * 0.5;
    const y2 = clampY(toEl, rawY2);
    const isClamped = Math.abs(y2 - rawY2) > 4;
    const cx = (x1 + x2) / 2;
    const cy = Math.max(18, Math.min(y1, y2) - 82);

    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", `M ${x1.toFixed(1)} ${y1.toFixed(1)} Q ${cx.toFixed(1)} ${cy.toFixed(1)} ${x2.toFixed(1)} ${y2.toFixed(1)}`);
    path.setAttribute("fill", "none");
    path.setAttribute("stroke", color);
    path.setAttribute("stroke-width", "2.0");
    path.setAttribute("stroke-dasharray", "6 6");
    path.setAttribute("stroke-linecap", "round");
    path.setAttribute("opacity", isClamped ? "0.52" : "0.66");
    path.classList.add("arc-preview-path");

    const dot = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    dot.setAttribute("cx", x2.toFixed(1));
    dot.setAttribute("cy", y2.toFixed(1));
    dot.setAttribute("r", isClamped ? "4" : "5");
    dot.setAttribute("fill", color);
    dot.setAttribute("opacity", "0.85");

    this.arcLayerEl.appendChild(path);
    this.arcLayerEl.appendChild(dot);
  }

  clearPreviewArcs() {
    if (this.arcLayerEl) {
      this.arcLayerEl.innerHTML = "";
    }
  }

  configureForTotal(totalItems) {
    this._applyPerfModeSettings();
    const isLargeAuto = this.perfMode === "auto" && totalItems > 180;
    const useLite = this.perfMode === "lite" || isLargeAuto;

    if (this.reducedMotion) {
      this.staggerMs = 10;
      this.flightDurationMs = 120;
      this.maxVisualFlights = 0;
    } else if (useLite) {
      this.maxConcurrent = 6;
      this.wavePauseMs = 45;
      this.staggerMs = 40;
      this.flightDurationMs = 500;
      this.maxVisualFlights = Math.min(20, totalItems);
    } else if (this.perfMode === "high") {
      this.staggerMs = totalItems <= 40 ? 48 : 34;
      this.flightDurationMs = totalItems <= 40 ? 700 : 580;
      this.maxVisualFlights = Math.min(48, totalItems);
    } else if (totalItems <= 36) {
      this.staggerMs = 58;
      this.flightDurationMs = 680;
      this.maxVisualFlights = totalItems;
    } else if (totalItems <= 80) {
      this.staggerMs = 42;
      this.flightDurationMs = 590;
      this.maxVisualFlights = 40;
    } else {
      this.staggerMs = 28;
      this.flightDurationMs = 500;
      this.maxVisualFlights = 34;
    }

    this.totalScheduled = totalItems;
    this.landedCount = 0;
    this.visualLaunched = 0;
    this.queue = [];
    this.activeCount = 0;
    this._lastWaveFolderId = null;
    this._waveIndex = 0;
    this._lastFolderFx.clear();
    this.clearPreviewArcs();
  }

  enqueue(flightSpec) {
    const countWeight = flightSpec.countWeight || 1;
    if (this.reducedMotion || this.maxVisualFlights === 0) {
      this.landedCount += countWeight;
      if (flightSpec.sourceCardEls) {
        flightSpec.sourceCardEls.forEach((el) => el && el.classList.add("launched"));
      }
      if (typeof flightSpec.onLand === "function") {
        flightSpec.onLand(flightSpec.folderId, this.landedCount, countWeight);
      }
      return;
    }

    const sampleStride =
      this.totalScheduled > this.maxVisualFlights
        ? Math.ceil(this.totalScheduled / this.maxVisualFlights)
        : 1;
    const isVisual =
      this.visualLaunched < this.maxVisualFlights &&
      (this.landedCount + this.queue.length) % sampleStride === 0;

    if (!isVisual && this.totalScheduled > this.maxVisualFlights) {
      this.landedCount += countWeight;
      if (flightSpec.sourceCardEls) {
        flightSpec.sourceCardEls.forEach((el) => el && el.classList.add("launched"));
      }
      if (typeof flightSpec.onLand === "function") {
        flightSpec.onLand(flightSpec.folderId, this.landedCount, countWeight);
      }
      return;
    }

    this.visualLaunched += 1;
    this.queue.push(flightSpec);
    if (!this.running) {
      this.running = true;
      this._pump();
    }
  }

  _pump() {
    if (this.queue.length === 0) {
      this.running = false;
      this._checkIdle();
      return;
    }
    if (this.activeCount >= this.maxConcurrent) {
      this.staggerTimer = window.setTimeout(() => this._pump(), 45);
      return;
    }

    const spec = this.queue.shift();
    let delay = this.staggerMs;
    if (this._lastWaveFolderId !== null && spec.folderId !== this._lastWaveFolderId) {
      this._waveIndex += 1;
      delay += this.wavePauseMs;
    }
    this._lastWaveFolderId = spec.folderId;

    this._launchSingle(spec);
    this.staggerTimer = window.setTimeout(() => this._pump(), delay);
  }

  _checkIdle() {
    if (!this.running && this.queue.length === 0 && this.activeCount === 0 && this.resolveIdle) {
      const done = this.resolveIdle;
      this.resolveIdle = null;
      done();
    }
  }

  waitForAll() {
    if (!this.running && this.queue.length === 0 && this.activeCount === 0) {
      return Promise.resolve();
    }
    return new Promise((resolve) => {
      this.resolveIdle = resolve;
    });
  }

  _getStartRect(sourceCardEl, sourcePanelEl) {
    const panelRect = sourcePanelEl
      ? sourcePanelEl.getBoundingClientRect()
      : { left: 80, right: 420, top: 240, bottom: 620, width: 340, height: 380 };

    if (sourceCardEl) {
      const r = sourceCardEl.getBoundingClientRect();
      const visible = r.bottom > panelRect.top - 10 && r.top < panelRect.bottom + 10 && r.width > 0;
      if (visible) {
        return {
          x: r.left + r.width / 2,
          y: r.top + r.height / 2,
          w: Math.min(112, Math.max(82, r.width)),
          h: Math.min(90, Math.max(66, r.height)),
        };
      }
    }

    const jitterY = (Math.random() - 0.5) * Math.min(180, panelRect.height * 0.45);
    return {
      x: panelRect.left + panelRect.width * 0.58,
      y: panelRect.top + panelRect.height * 0.5 + jitterY,
      w: 92,
      h: 72,
    };
  }

  _getEndRect(folderCardEl, targetPanelEl) {
    if (folderCardEl) {
      const r = folderCardEl.getBoundingClientRect();
      const panelRect = targetPanelEl ? targetPanelEl.getBoundingClientRect() : null;
      const clampedY = panelRect
        ? Math.max(panelRect.top + 36, Math.min(panelRect.bottom - 36, r.top + r.height / 2))
        : r.top + r.height / 2;
      return {
        x: r.left + r.width * 0.5,
        y: clampedY,
      };
    }
    const fallback = targetPanelEl
      ? targetPanelEl.getBoundingClientRect()
      : { left: window.innerWidth - 260, top: 300, width: 220, height: 220 };
    return {
      x: fallback.left + fallback.width / 2,
      y: fallback.top + fallback.height / 2,
    };
  }

  _buildFlyingElement(item, companionItem, start, pairKind) {
    if (companionItem) {
      const wrap = document.createElement("div");
      wrap.className = "flying-stack";
      wrap.style.width = `${start.w}px`;
      wrap.style.height = `${start.h}px`;

      const back = document.createElement("div");
      back.className = "flying-card flying-stack-back";
      back.style.width = `${start.w}px`;
      back.style.height = `${start.h}px`;
      const bImg = document.createElement("img");
      bImg.src = companionItem.thumbnail_url;
      bImg.alt = "";
      back.appendChild(bImg);

      const front = document.createElement("div");
      front.className = "flying-card flying-stack-front";
      front.style.width = `${start.w}px`;
      front.style.height = `${start.h}px`;
      const fImg = document.createElement("img");
      fImg.src = item.thumbnail_url;
      fImg.alt = "";
      front.appendChild(fImg);

      const badge = document.createElement("span");
      badge.className = `fly-badge ${pairKind === "live_photo" ? "live" : "pair"}`;
      badge.textContent = pairKind === "live_photo" ? "LIVE" : "RAW+JPG";
      front.appendChild(badge);

      wrap.appendChild(back);
      wrap.appendChild(front);
      return wrap;
    }

    const el = document.createElement("div");
    el.className = "flying-card";
    el.style.width = `${start.w}px`;
    el.style.height = `${start.h}px`;

    const img = document.createElement("img");
    img.src = item.thumbnail_url;
    img.alt = "";
    el.appendChild(img);

    const badge = document.createElement("span");
    badge.className = `fly-badge${item.media_type === "video" ? " video" : ""}`;
    badge.textContent = item.media_type === "video" ? "VIDEO" : item.format_label;
    el.appendChild(badge);
    return el;
  }

  _buildBezierKeyframes(p0, p1, p2, p3, w, h, options = {}) {
    const {
      steps = 12,
      reverse = false,
      bankFactor = 0.28,
      maxBank = 16,
    } = options;

    const cubic = (a, b, c, d, t) => {
      const mt = 1 - t;
      return mt * mt * mt * a + 3 * mt * mt * t * b + 3 * mt * t * t * c + t * t * t * d;
    };
    const cubicDeriv = (a, b, c, d, t) => {
      const mt = 1 - t;
      return 3 * mt * mt * (b - a) + 6 * mt * t * (c - b) + 3 * t * t * (d - c);
    };
    const easeInOut = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
    const easeOut = (t) => 1 - Math.pow(1 - t, 3);

    const keyframes = [];
    for (let i = 0; i <= steps; i++) {
      const rawT = i / steps;
      const t = reverse ? easeOut(rawT) : easeInOut(rawT);
      const x = cubic(p0.x, p1.x, p2.x, p3.x, t);
      const y = cubic(p0.y, p1.y, p2.y, p3.y, t);
      const dx = cubicDeriv(p0.x, p1.x, p2.x, p3.x, t);
      const dy = cubicDeriv(p0.y, p1.y, p2.y, p3.y, t);

      const rawAngle = (Math.atan2(dy, Math.abs(dx) + 20) * 180) / Math.PI;
      const bank = Math.max(-maxBank, Math.min(maxBank, rawAngle * bankFactor * (reverse ? -1 : 1)));

      let scale = 1.0;
      let opacity = 1.0;
      if (reverse) {
        scale = 0.72 + t * 0.28 - (rawT > 0.8 ? (rawT - 0.8) * 1.4 : 0);
        opacity = rawT > 0.76 ? Math.max(0, 1 - (rawT - 0.76) / 0.24) : 1;
      } else if (rawT < 0.2) {
        scale = 1.0 + (rawT / 0.2) * 0.14;
      } else if (rawT > 0.72) {
        const lt = (rawT - 0.72) / 0.28;
        scale = 1.14 - lt * 0.84;
        opacity = Math.max(0, 1 - lt * 0.92);
      } else {
        scale = 1.14 - ((rawT - 0.2) / 0.52) * 0.08;
      }

      keyframes.push({
        offset: rawT,
        transform: `translate3d(${(x - w / 2).toFixed(1)}px, ${(y - h / 2).toFixed(1)}px, 0) scale(${scale.toFixed(3)}) rotate(${bank.toFixed(2)}deg)`,
        opacity: Number(opacity.toFixed(3)),
      });
    }
    return keyframes;
  }

  _triggerFolderArrivalFX(folderId, folderCardEl, end, accentColor) {
    if (!folderCardEl) return;
    const now = performance.now();
    const last = this._lastFolderFx.get(folderId) || 0;
    if (now - last < 220) return;
    this._lastFolderFx.set(folderId, now);

    // Zero-reflow WAAPI bounce
    if (typeof folderCardEl.animate === "function") {
      folderCardEl.animate(
        [
          { transform: "scale(1)" },
          { transform: "scale(1.036)" },
          { transform: "scale(1)" },
        ],
        { duration: 280, easing: "cubic-bezier(0.22, 1.35, 0.42, 1)" }
      );
    }

    if (this.perfMode === "lite" || this.reducedMotion) return;

    // Gentle fan on up to 3 mosaic thumbnails
    const thumbs = folderCardEl.querySelectorAll(".mosaic-thumb");
    const angles = [-7, 0, 7];
    for (let i = 0; i < Math.min(3, thumbs.length); i++) {
      const th = thumbs[i];
      if (typeof th.animate === "function") {
        th.animate(
          [
            { transform: "translateY(0) rotate(0deg)" },
            { transform: `translateY(-2.5px) rotate(${angles[i]}deg)` },
            { transform: "translateY(0) rotate(0deg)" },
          ],
          { duration: 320, easing: "cubic-bezier(0.22, 1.3, 0.36, 1)" }
        );
      }
    }

    // Lightweight GPU landing ripple ring tinted with folder accent color
    const ripple = document.createElement("div");
    ripple.className = "land-ripple";
    ripple.style.left = `${(end.x - 18).toFixed(1)}px`;
    ripple.style.top = `${(end.y - 18).toFixed(1)}px`;
    ripple.style.borderColor = accentColor || "#d94e28";
    this.stageEl.appendChild(ripple);
    if (typeof ripple.animate === "function") {
      const rAnim = ripple.animate(
        [
          { transform: "scale(0.35)", opacity: 0.62 },
          { transform: "scale(2.1)", opacity: 0 },
        ],
        { duration: 400, easing: "cubic-bezier(0.16, 1, 0.3, 1)", fill: "forwards" }
      );
      rAnim.onfinish = () => ripple.remove();
      rAnim.oncancel = () => ripple.remove();
    } else {
      window.setTimeout(() => ripple.remove(), 410);
    }
  }

  _launchSingle(spec) {
    this.activeCount += 1;
    const {
      item,
      companionItem,
      pairKind,
      countWeight = 1,
      folderId,
      accentColor,
      sourceCardEls = [],
      folderCardEl,
      sourcePanelEl,
      targetPanelEl,
      hubCenterEl,
      onLand,
    } = spec;

    const primaryCardEl = sourceCardEls.find(Boolean) || null;
    const start = this._getStartRect(primaryCardEl, sourcePanelEl);
    const end = this._getEndRect(folderCardEl, targetPanelEl);

    sourceCardEls.forEach((sc) => {
      if (!sc) return;
      sc.classList.add("hop-launching");
      window.setTimeout(() => {
        sc.classList.remove("hop-launching");
        sc.classList.add("launched");
      }, 115);
    });

    const el = this._buildFlyingElement(item, companionItem, start, pairKind);
    this.stageEl.appendChild(el);

    const hubRect = hubCenterEl ? hubCenterEl.getBoundingClientRect() : null;
    const waveLift = (this._waveIndex % 3) * 18;
    const apexBaseY = hubRect
      ? Math.min(start.y, end.y, hubRect.top + hubRect.height * 0.35) - (42 + waveLift + Math.random() * 28)
      : Math.min(start.y, end.y) - 86;
    const midX = hubRect ? hubRect.left + hubRect.width / 2 : (start.x + end.x) / 2;

    const p0 = { x: start.x, y: start.y };
    const p1 = { x: start.x + (midX - start.x) * 0.65, y: apexBaseY - 12 };
    const p2 = { x: midX + (end.x - midX) * 0.45, y: apexBaseY + 12 };
    const p3 = { x: end.x, y: end.y };

    const duration = this.flightDurationMs + (Math.random() * 70 - 35);
    const keyframes = this._buildBezierKeyframes(p0, p1, p2, p3, start.w, start.h, {
      steps: 12,
      reverse: false,
      bankFactor: 0.28,
      maxBank: 16,
    });

    let finished = false;
    const finish = () => {
      if (finished) return;
      finished = true;
      el.remove();
      this.activeCount = Math.max(0, this.activeCount - 1);
      this.landedCount += countWeight;

      if (this.activeCount % 3 === 0) this.sound.playLand();
      this._triggerFolderArrivalFX(folderId, folderCardEl, end, accentColor);
      if (typeof onLand === "function") {
        onLand(folderId, this.landedCount, countWeight);
      }
      this._checkIdle();
    };

    if (typeof el.animate === "function") {
      const anim = el.animate(keyframes, {
        duration,
        easing: "linear",
        fill: "forwards",
      });
      this.activeAnims.add(anim);
      anim.onfinish = () => {
        this.activeAnims.delete(anim);
        finish();
      };
      anim.oncancel = () => {
        this.activeAnims.delete(anim);
        el.remove();
      };
    } else {
      window.setTimeout(finish, duration);
    }
  }

  /**
   * Reverse Flight Undo via GPU WAAPI: representative cards swoosh backwards from folders → center hub → source pile!
   */
  async playReverseUndo(items, folderCardEls, sourcePanelEl, hubCenterEl) {
    if (this.reducedMotion || !items.length || !folderCardEls.length) return;
    const cap = this.perfMode === "lite" ? 5 : 10;
    const sample = items.slice(0, Math.min(cap, items.length));
    const targetRect = sourcePanelEl
      ? sourcePanelEl.getBoundingClientRect()
      : { left: 100, top: 260, width: 320, height: 300 };
    const hubRect = hubCenterEl ? hubCenterEl.getBoundingClientRect() : null;

    this.sound.playShutter();
    const promises = sample.map((item, idx) => {
      return new Promise((resolve) => {
        window.setTimeout(() => {
          const fld = folderCardEls[idx % folderCardEls.length];
          const fr = fld.getBoundingClientRect();
          const p0 = { x: fr.left + fr.width * 0.45, y: fr.top + fr.height * 0.5 };
          const p3 = {
            x: targetRect.left + targetRect.width * (0.3 + Math.random() * 0.42),
            y: targetRect.top + targetRect.height * (0.28 + Math.random() * 0.45),
          };
          const apexY = hubRect
            ? Math.min(p0.y, p3.y, hubRect.top + 30) - (36 + Math.random() * 34)
            : Math.min(p0.y, p3.y) - 65;
          const midX = hubRect ? hubRect.left + hubRect.width / 2 : (p0.x + p3.x) / 2;
          const p1 = { x: p0.x + (midX - p0.x) * 0.5, y: apexY };
          const p2 = { x: midX, y: apexY + 8 };

          const el = document.createElement("div");
          el.className = "flying-card";
          el.style.width = "82px";
          el.style.height = "64px";
          const img = document.createElement("img");
          img.src = item.thumbnail_url;
          img.alt = "";
          el.appendChild(img);
          this.stageEl.appendChild(el);

          const keyframes = this._buildBezierKeyframes(p0, p1, p2, p3, 82, 64, {
            steps: 10,
            reverse: true,
            bankFactor: 0.25,
            maxBank: 14,
          });

          if (typeof el.animate === "function") {
            const anim = el.animate(keyframes, {
              duration: 500,
              easing: "linear",
              fill: "forwards",
            });
            anim.onfinish = () => {
              el.remove();
              resolve();
            };
            anim.oncancel = () => {
              el.remove();
              resolve();
            };
          } else {
            window.setTimeout(() => {
              el.remove();
              resolve();
            }, 500);
          }
        }, idx * 42);
      });
    });

    await Promise.all(promises);
  }

  reset() {
    if (this.staggerTimer) {
      window.clearTimeout(this.staggerTimer);
      this.staggerTimer = null;
    }
    this.activeAnims.forEach((a) => {
      try {
        a.cancel();
      } catch (_) {}
    });
    this.activeAnims.clear();
    this.queue = [];
    this.activeCount = 0;
    this.running = false;
    this.visualLaunched = 0;
    this._lastWaveFolderId = null;
    this._waveIndex = 0;
    this._lastFolderFx.clear();
    this.stageEl.innerHTML = "";
    this.clearPreviewArcs();
    if (this.resolveIdle) {
      const done = this.resolveIdle;
      this.resolveIdle = null;
      done();
    }
  }
}
