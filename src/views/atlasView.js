import { coverImgHtml } from "../covers.js";
import { YEARS, isDarkTheme, topicColor, yearColor } from "../palettes.js";
import { ICON_PLAY, apiFetch, escapeHtml } from "../utils.js";

/**
 * Fritsch-Carlson Monotone Cubic Hermite spline SVG path generator.
 * Produces smooth curves without overshooting peaks or dipping below baselineY.
 */
function buildSmoothPath(points, baselineY) {
  const n = points.length;
  if (n === 0) return "";
  if (n === 1) return `M ${points[0].x.toFixed(1)},${points[0].y.toFixed(1)}`;
  if (n === 2) {
    return `M ${points[0].x.toFixed(1)},${points[0].y.toFixed(1)} L ${points[1].x.toFixed(1)},${points[1].y.toFixed(1)}`;
  }

  const d = new Array(n - 1);
  const dx = new Array(n - 1);
  for (let i = 0; i < n - 1; i++) {
    dx[i] = points[i + 1].x - points[i].x;
    d[i] = Math.abs(dx[i]) < 1e-9 ? 0 : (points[i + 1].y - points[i].y) / dx[i];
  }

  const m = new Array(n);
  m[0] = d[0];
  m[n - 1] = d[n - 2];
  for (let i = 1; i < n - 1; i++) {
    m[i] = d[i - 1] * d[i] <= 0 ? 0 : (d[i - 1] + d[i]) / 2;
  }

  for (let i = 0; i < n - 1; i++) {
    if (Math.abs(d[i]) < 1e-9) {
      m[i] = 0;
      m[i + 1] = 0;
    } else {
      const a = m[i] / d[i];
      const b = m[i + 1] / d[i];
      const s = a * a + b * b;
      if (s > 9) {
        const tau = 3 / Math.sqrt(s);
        m[i] = tau * a * d[i];
        m[i + 1] = tau * b * d[i];
      }
    }
  }

  let path = `M ${points[0].x.toFixed(1)},${points[0].y.toFixed(1)}`;
  for (let i = 0; i < n - 1; i++) {
    const p0 = points[i];
    const p1 = points[i + 1];
    const third = dx[i] / 3;
    const cp1x = p0.x + third;
    const cp1y = Math.min(baselineY, p0.y + m[i] * third);
    const cp2x = p1.x - third;
    const cp2y = Math.min(baselineY, p1.y - m[i + 1] * third);
    path += ` C ${cp1x.toFixed(1)},${cp1y.toFixed(1)} ${cp2x.toFixed(1)},${cp2y.toFixed(1)} ${p1.x.toFixed(1)},${p1.y.toFixed(1)}`;
  }
  return path;
}

export class AtlasView {
  constructor({ player, overlays, onNavigateToGraphNode }) {
    this.player = player;
    this.overlays = overlays;
    this.onNavigateToGraphNode = onNavigateToGraphNode;

    this.root = document.getElementById("atlasContent");
    this.queryForm = document.getElementById("atlasQueryForm");
    this.queryInput = document.getElementById("atlasQueryInput");
    this.clearQueryBtn = document.getElementById("atlasClearQueryBtn");
    this.zoomInBtn = document.getElementById("atlasZoomInBtn");
    this.zoomOutBtn = document.getElementById("atlasZoomOutBtn");
    this.resetZoomBtn = document.getElementById("atlasResetZoomBtn");
    this.colorModeEl = document.getElementById("atlasColorMode");
    this.pinchState = null;

    this.loaded = false;
    this.data = null;
    this.points = [];
    this.highlightedIds = new Set();
    this.colorMode = this.colorModeEl?.value || "topic";
    this.activeCluster = null;
    this.activeYear = null;
    this.activeTrendCluster = null;
    this.hoveredTrendCluster = null;
    this.hoveredPoint = null;
    this.selectedPoint = null;

    // Viewport pan/zoom transform
    this.scale = 1;
    this.offsetX = 0;
    this.offsetY = 0;
    this.dragging = false;
    this.touchDragging = false;
    this.dragMoved = false;
    this.dragStart = { x: 0, y: 0 };
    this.touchStart = { x: 0, y: 0 };
    this.canvas = null;
    this.tooltip = null;
    this.detailEl = null;
    this._windowEventsBound = false;

    this._bind();
    this._bindWindowEvents();
    window.addEventListener("naruhodo:theme-change", () => {
      if (this.root) {
        this.root.querySelectorAll(".atlas-legend .chip[data-cluster] .dot").forEach((dot) => {
          const cid = Number(dot.parentElement?.dataset.cluster);
          dot.style.background = topicColor(Number.isFinite(cid) ? cid : -1);
        });
        this.root.querySelectorAll(".atlas-legend .chip[data-year] .dot").forEach((dot) => {
          const yr = Number(dot.parentElement?.dataset.year);
          dot.style.background = yearColor(yr);
        });
      }
      this._draw();
      if (this.data?.topics_over_time) {
        this._renderTopicsOverTime(this.data.topics_over_time);
      }
    });
  }

  _bind() {
    this.queryForm?.addEventListener("submit", (e) => {
      e.preventDefault();
      this.load(this.queryInput.value.trim());
    });
    this.clearQueryBtn?.addEventListener("click", () => {
      this.queryInput.value = "";
      this.highlightedIds.clear();
      this._draw();
    });
    this.zoomInBtn?.addEventListener("click", () => {
      this.scale = Math.min(12, this.scale * 1.35);
      this._draw();
    });
    this.zoomOutBtn?.addEventListener("click", () => {
      this.scale = Math.max(0.6, this.scale / 1.35);
      this._draw();
    });
    this.resetZoomBtn?.addEventListener("click", () => {
      this.scale = 1;
      this.offsetX = 0;
      this.offsetY = 0;
      this._draw();
    });
    this.colorModeEl?.addEventListener("change", () => {
      this.colorMode = this.colorModeEl.value === "year" ? "year" : "topic";
      this.activeCluster = null;
      this.activeYear = null;
      const legendEl = this.root?.querySelector("#atlasLegend");
      if (legendEl && this.data) {
        this._renderAtlasLegend(legendEl, this.data.clusters || []);
      }
      this._draw();
    });
  }

  async activate() {
    if (!this.loaded) {
      await this.load();
    } else if (this.canvas) {
      this._resizeCanvas();
      this._draw();
    }
  }

  async load(q = "") {
    this.root.innerHTML = `<div class="loading-box">Carregando Mapa de Temas...</div>`;
    try {
      const url = q ? `/api/atlas?q=${encodeURIComponent(q)}` : "/api/atlas";
      const data = await apiFetch(url);
      this.data = data;
      this.loaded = true;
      this.highlightedIds = new Set([
        ...(data.highlighted_file_ids || []).map(String),
        ...(data.highlighted_node_ids || []).map(String),
      ]);

      if (!data.available) {
        this._renderUnavailable(data);
        return;
      }
      this._renderAtlas(data);
    } catch {
      this.root.innerHTML = `<div class="empty-state">Não foi possível carregar o Mapa de Temas agora.</div>`;
    }
  }

  _renderUnavailable() {
    this.root.innerHTML = `
      <div class="pending-card">
        <h2>Mapa de Temas em preparação</h2>
        <p>Em breve você poderá explorar todos os 487 episódios agrupados por afinidade de assunto.</p>
        <div class="card-actions" style="justify-content:center;margin-top:1rem">
          <button type="button" class="btn btn-primary btn-sm" id="atlasRetryBtn">Verificar novamente</button>
          <a href="#busca" class="btn btn-secondary btn-sm">Ir para Busca</a>
          <a href="#grafo" class="btn btn-secondary btn-sm">Explorar Mapa de Conexões</a>
        </div>
      </div>
    `;
    this.root.querySelector("#atlasRetryBtn")?.addEventListener("click", () => this.load(this.queryInput?.value || ""));
  }

  _renderAtlas(data) {
    this.points = data.points || [];
    const clusters = data.clusters || [];

    this.root.innerHTML = `
      <div class="atlas-layout">
        <div class="atlas-stage-card">
          <div class="atlas-canvas-wrap">
            <canvas id="atlasCanvas"></canvas>
            <div id="atlasTooltip" class="atlas-tooltip" hidden></div>
          </div>
          <div id="atlasLegend" class="atlas-legend"></div>
        </div>
        <aside id="atlasDetail" class="atlas-detail">
          <div class="inspector-empty">
            <h2>Mapa de Temas (${this.points.length} episódios)</h2>
            <p>Use a roda do mouse para dar <strong>zoom</strong>, arraste para <strong>mover</strong> (no celular, arraste ou faça pinça para dar zoom) e toque em qualquer ponto para ouvir e abrir o episódio.</p>
            <p class="muted-sm">Digite uma ideia acima para iluminar os episódios mais próximos do assunto.</p>
          </div>
        </aside>
      </div>
      <div id="topicsOverTimeWrap"></div>
    `;

    this.canvas = this.root.querySelector("#atlasCanvas");
    this.tooltip = this.root.querySelector("#atlasTooltip");
    this.detailEl = this.root.querySelector("#atlasDetail");

    // Legend pills (por assunto ou por ano — sincronizados com Mapa de Conexões)
    const legendEl = this.root.querySelector("#atlasLegend");
    this._renderAtlasLegend(legendEl, clusters);

    this._computeBounds();
    this._resizeCanvas();
    this._bindCanvasEvents();
    this._draw();

    if (data.topics_over_time) {
      this._renderTopicsOverTime(data.topics_over_time);
    }
  }

  _pointColor(p) {
    if (this.colorMode === "year") return yearColor(p.year);
    return topicColor(p.cluster_id ?? p.cluster);
  }

  _renderAtlasLegend(legendEl, clusters = []) {
    legendEl.innerHTML = "";
    const allBtn = document.createElement("button");
    allBtn.type = "button";
    const noFilter = this.colorMode === "year" ? this.activeYear === null : this.activeCluster === null;
    allBtn.className = `chip ${noFilter ? "chip-active" : ""}`;
    allBtn.textContent = `Todos (${this.points.length})`;
    allBtn.addEventListener("click", () => {
      this.activeCluster = null;
      this.activeYear = null;
      this._updateLegendActive(legendEl);
      this._draw();
    });
    legendEl.appendChild(allBtn);

    if (this.colorMode === "year") {
      for (const yr of YEARS) {
        const count = this.points.filter((p) => Number(p.year) === yr).length;
        if (count === 0) continue;
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = `chip ${this.activeYear === yr ? "chip-active" : ""}`;
        btn.dataset.year = String(yr);
        btn.innerHTML = `<span class="dot" style="background:${yearColor(yr)}"></span>${yr}`;
        btn.addEventListener("click", () => {
          this.activeYear = this.activeYear === yr ? null : yr;
          this._updateLegendActive(legendEl);
          this._draw();
        });
        legendEl.appendChild(btn);
      }
      return;
    }

    const clusterList = clusters.length
      ? clusters
      : Array.from(new Set(this.points.map((p) => p.cluster_id ?? p.cluster))).map((cid) => ({
          id: cid,
          label: cid === -1 || cid == null ? "Outros temas" : `Tema ${cid + 1}`,
        }));

    for (const c of clusterList) {
      const cid = c.id ?? c.cluster_id;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `chip ${this.activeCluster === cid ? "chip-active" : ""}`;
      btn.dataset.cluster = String(cid);
      btn.innerHTML = `<span class="dot" style="background:${topicColor(cid)}"></span>${escapeHtml(c.label || `Tema ${cid + 1}`)}`;
      btn.addEventListener("click", () => {
        this.activeCluster = this.activeCluster === cid ? null : cid;
        this._updateLegendActive(legendEl);
        this._draw();
      });
      legendEl.appendChild(btn);
    }
  }

  _updateLegendActive(legendEl) {
    legendEl.querySelectorAll(".chip").forEach((btn) => {
      if (this.colorMode === "year") {
        const yr = btn.dataset.year;
        const active = (yr === undefined && this.activeYear === null) || yr === String(this.activeYear);
        btn.classList.toggle("chip-active", active);
      } else {
        const cid = btn.dataset.cluster;
        const active = (cid === undefined && this.activeCluster === null) || cid === String(this.activeCluster);
        btn.classList.toggle("chip-active", active);
      }
    });
  }

  _computeBounds() {
    let minX = Infinity;
    let maxX = -Infinity;
    let minY = Infinity;
    let maxY = -Infinity;
    for (const p of this.points) {
      const x = Number(p.x ?? p.umap_x ?? 0);
      const y = Number(p.y ?? p.umap_y ?? 0);
      if (x < minX) minX = x;
      if (x > maxX) maxX = x;
      if (y < minY) minY = y;
      if (y > maxY) maxY = y;
    }
    this.bounds = {
      minX: Number.isFinite(minX) ? minX : -1,
      maxX: Number.isFinite(maxX) && maxX > minX ? maxX : 1,
      minY: Number.isFinite(minY) ? minY : -1,
      maxY: Number.isFinite(maxY) && maxY > minY ? maxY : 1,
    };
  }

  _resizeCanvas() {
    if (!this.canvas) return;
    const rect = this.canvas.parentElement.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    this.canvas.width = Math.max(320, Math.floor(rect.width * dpr));
    this.canvas.height = Math.max(360, Math.floor(rect.height * dpr));
    this.dpr = dpr;
    this.cssWidth = rect.width;
    this.cssHeight = rect.height;
  }

  _toScreen(p) {
    const pad = 36;
    const w = (this.cssWidth || 600) - pad * 2;
    const h = (this.cssHeight || 420) - pad * 2;
    const nx = (Number(p.x ?? p.umap_x ?? 0) - this.bounds.minX) / (this.bounds.maxX - this.bounds.minX);
    const ny = (Number(p.y ?? p.umap_y ?? 0) - this.bounds.minY) / (this.bounds.maxY - this.bounds.minY);
    const baseX = pad + nx * w;
    const baseY = pad + (1 - ny) * h;
    return {
      x: (baseX - this.cssWidth / 2) * this.scale + this.cssWidth / 2 + this.offsetX,
      y: (baseY - this.cssHeight / 2) * this.scale + this.cssHeight / 2 + this.offsetY,
    };
  }

  _hitTest(mx, my) {
    let best = null;
    let bestDist = window.matchMedia?.("(pointer: coarse)")?.matches ? 16 : 11;
    for (const p of this.points) {
      const s = this._toScreen(p);
      const d = Math.hypot(s.x - mx, s.y - my);
      if (d < bestDist) {
        bestDist = d;
        best = p;
      }
    }
    return best;
  }

  _bindWindowEvents() {
    if (this._windowEventsBound) return;
    this._windowEventsBound = true;

    this._onWindowResize = () => {
      if (this.canvas && this.canvas.offsetParent !== null) {
        this._resizeCanvas();
        this._draw();
      }
    };
    this._onWindowMouseMove = (e) => {
      if (!this.dragging || this.touchDragging) return;
      this.dragMoved = true;
      this.offsetX = e.clientX - this.dragStart.x;
      this.offsetY = e.clientY - this.dragStart.y;
      this._draw();
    };
    this._onWindowMouseUp = () => {
      if (this.touchDragging) return;
      this.dragging = false;
    };

    window.addEventListener("resize", this._onWindowResize);
    window.addEventListener("mousemove", this._onWindowMouseMove);
    window.addEventListener("mouseup", this._onWindowMouseUp);
  }

  _bindCanvasEvents() {
    if (!this.canvas) return;

    this.canvas.addEventListener("wheel", (e) => {
      e.preventDefault();
      const factor = e.deltaY < 0 ? 1.16 : 0.86;
      this.scale = Math.max(0.6, Math.min(12, this.scale * factor));
      this._draw();
    }, { passive: false });

    this.canvas.addEventListener("mousedown", (e) => {
      this.touchDragging = false;
      this.dragging = true;
      this.dragMoved = false;
      this.dragStart = { x: e.clientX - this.offsetX, y: e.clientY - this.offsetY };
    });

    // Single-finger touch pan & two-finger pinch-to-zoom for mobile visitors
    this.canvas.addEventListener("touchstart", (e) => {
      if (e.touches.length === 2) {
        this.touchDragging = false;
        this.dragging = false;
        const [t1, t2] = e.touches;
        const rect = this.canvas.getBoundingClientRect();
        const dist = Math.hypot(t2.clientX - t1.clientX, t2.clientY - t1.clientY);
        const midX = (t1.clientX + t2.clientX) / 2 - rect.left - rect.width / 2;
        const midY = (t1.clientY + t2.clientY) / 2 - rect.top - rect.height / 2;
        this.pinchState = {
          dist: Math.max(1, dist),
          scale: this.scale,
          midX,
          midY,
          offsetX: this.offsetX,
          offsetY: this.offsetY,
        };
        return;
      }
      if (e.touches.length !== 1) return;
      this.pinchState = null;
      const t = e.touches[0];
      this.touchDragging = true;
      this.dragging = true;
      this.dragMoved = false;
      this.touchStart = { x: t.clientX, y: t.clientY };
      this.dragStart = { x: t.clientX - this.offsetX, y: t.clientY - this.offsetY };
    }, { passive: true });

    this.canvas.addEventListener("touchmove", (e) => {
      if (e.touches.length === 2 && this.pinchState) {
        e.preventDefault();
        const [t1, t2] = e.touches;
        const rect = this.canvas.getBoundingClientRect();
        const newDist = Math.hypot(t2.clientX - t1.clientX, t2.clientY - t1.clientY);
        const ratio = newDist / this.pinchState.dist;
        const nextScale = Math.max(0.6, Math.min(12, this.pinchState.scale * ratio));
        const scaleFactor = nextScale / this.pinchState.scale;
        const midX = (t1.clientX + t2.clientX) / 2 - rect.left - rect.width / 2;
        const midY = (t1.clientY + t2.clientY) / 2 - rect.top - rect.height / 2;
        this.scale = nextScale;
        this.offsetX = midX - (this.pinchState.midX - this.pinchState.offsetX) * scaleFactor;
        this.offsetY = midY - (this.pinchState.midY - this.pinchState.offsetY) * scaleFactor;
        this.dragMoved = true;
        this._draw();
        return;
      }
      if (!this.touchDragging || e.touches.length !== 1) return;
      e.preventDefault();
      const t = e.touches[0];
      if (Math.hypot(t.clientX - this.touchStart.x, t.clientY - this.touchStart.y) > 3) {
        this.dragMoved = true;
      }
      this.offsetX = t.clientX - this.dragStart.x;
      this.offsetY = t.clientY - this.dragStart.y;
      this._draw();
    }, { passive: false });

    const endTouchPan = () => {
      this.pinchState = null;
      if (!this.touchDragging) return;
      this.touchDragging = false;
      this.dragging = false;
    };
    this.canvas.addEventListener("touchend", endTouchPan);
    this.canvas.addEventListener("touchcancel", endTouchPan);

    this.canvas.addEventListener("mousemove", (e) => {
      if (this.dragging) return;
      const rect = this.canvas.getBoundingClientRect();
      const mx = e.clientX - rect.left;
      const my = e.clientY - rect.top;
      const hit = this._hitTest(mx, my);
      this.hoveredPoint = hit;
      this.canvas.style.cursor = hit ? "pointer" : "grab";
      if (hit) {
        this.tooltip.hidden = false;
        this.tooltip.style.left = `${Math.min(rect.width - 220, mx + 12)}px`;
        this.tooltip.style.top = `${Math.max(8, my - 12)}px`;
        this.tooltip.innerHTML = `<strong>${escapeHtml(hit.title || `#${hit.episode_number || hit.file_id}`)}</strong><div class="muted-sm">${escapeHtml(hit.cluster_label || "")} ${hit.year ? `· ${hit.year}` : ""}</div>`;
      } else {
        this.tooltip.hidden = true;
      }
      this._draw();
    });

    this.canvas.addEventListener("click", (e) => {
      if (this.dragMoved) return;
      const rect = this.canvas.getBoundingClientRect();
      const hit = this._hitTest(e.clientX - rect.left, e.clientY - rect.top);
      if (hit) {
        this.selectedPoint = hit;
        this._renderPointDetail(hit);
        this._draw();
      }
    });
  }

  _draw() {
    if (!this.canvas) return;
    const ctx = this.canvas.getContext("2d");
    ctx.save();
    ctx.scale(this.dpr || 1, this.dpr || 1);
    ctx.clearRect(0, 0, this.cssWidth, this.cssHeight);

    const dark = isDarkTheme();
    ctx.fillStyle = dark ? "#0f1115" : "#f8f7f3";
    ctx.fillRect(0, 0, this.cssWidth, this.cssHeight);

    // Subtle archival coordinate grid
    ctx.strokeStyle = dark ? "rgba(148, 163, 184, 0.08)" : "rgba(20, 20, 20, 0.07)";
    ctx.lineWidth = 1;
    for (let x = 40; x < this.cssWidth; x += 64) {
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, this.cssHeight);
      ctx.stroke();
    }
    for (let y = 40; y < this.cssHeight; y += 64) {
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(this.cssWidth, y);
      ctx.stroke();
    }

    const hasHighlight = this.highlightedIds.size > 0;
    for (const p of this.points) {
      const s = this._toScreen(p);
      const cid = p.cluster_id ?? p.cluster;
      const fid = String(p.file_id ?? p.episode_number ?? "");
      const isHighlighted = hasHighlight && (this.highlightedIds.has(fid) || this.highlightedIds.has(String(p.graph_node_id ?? "")));
      const inCluster = this.colorMode === "year"
        ? (this.activeYear === null || Number(p.year) === this.activeYear)
        : (this.activeCluster === null || cid === this.activeCluster);
      const isSelected = this.selectedPoint === p;
      const isHovered = this.hoveredPoint === p;

      let alpha = 0.88;
      let r = 4.2;
      if (!inCluster) alpha = 0.14;
      if (hasHighlight) {
        if (isHighlighted) {
          alpha = 1;
          r = 7.5;
        } else {
          alpha = 0.14;
        }
      }
      if (isHovered || isSelected) {
        r = 8;
        alpha = 1;
      }

      ctx.globalAlpha = alpha;
      ctx.beginPath();
      ctx.arc(s.x, s.y, r, 0, Math.PI * 2);
      ctx.fillStyle = this._pointColor(p);
      ctx.fill();

      if (isSelected || isHighlighted) {
        ctx.lineWidth = 2;
        ctx.strokeStyle = dark
          ? (isSelected ? "#f6f1e6" : "#d9f99d")
          : (isSelected ? "#141414" : "#c81e2b");
        ctx.stroke();
      }
    }
    ctx.restore();
  }

  _renderPointDetail(p) {
    const fid = String(p.file_id ?? p.episode_number ?? "");
    const cov = coverImgHtml(fid, p.title || `Naruhodo #${fid}`, "lg");
    this.detailEl.innerHTML = `
      <div class="inspector-section">
        <div class="ep-entry-row ep-entry-row-compact">
          ${cov}
          <div class="ep-entry-body">
            <div class="card-meta">
              <span class="badge badge-passage">#${escapeHtml(p.episode_number ?? fid)}</span>
              ${p.year ? `<span class="badge">${p.year}</span>` : ""}
              ${p.cluster_label ? `<span class="badge">${escapeHtml(p.cluster_label)}</span>` : ""}
            </div>
            <h3>${escapeHtml(p.title || `Naruhodo #${fid}`)}</h3>
          </div>
        </div>
        ${p.summary ? `<p class="mini-excerpt">${escapeHtml(p.summary)}</p>` : ""}
        <div class="card-actions" id="atlasPointActions"></div>
      </div>
    `;
    const actions = this.detailEl.querySelector("#atlasPointActions");
    if (p.media_url) {
      const playBtn = document.createElement("button");
      playBtn.type = "button";
      playBtn.className = "btn btn-primary btn-sm";
      playBtn.innerHTML = `${ICON_PLAY} Ouvir episódio`;
      playBtn.addEventListener("click", () => {
        this.player.playClip({
          title: p.title,
          episodeNumber: p.episode_number,
          startSec: 0,
          mediaUrl: p.media_url,
        });
      });
      actions.appendChild(playBtn);
    }
    if (fid) {
      const dBtn = document.createElement("button");
      dBtn.type = "button";
      dBtn.className = "btn btn-secondary btn-sm";
      dBtn.textContent = "Abrir episódio";
      dBtn.addEventListener("click", () => this.overlays.openEpisode(fid));
      actions.appendChild(dBtn);
    }
    if (p.graph_node_id != null || p.episode_number != null) {
      const gBtn = document.createElement("button");
      gBtn.type = "button";
      gBtn.className = "btn btn-ghost btn-sm";
      gBtn.textContent = "Ver no Mapa";
      gBtn.addEventListener("click", () => this.onNavigateToGraphNode?.(p.graph_node_id ?? p.episode_number));
      actions.appendChild(gBtn);
    }
  }

  _renderTopicsOverTime(tot) {
    const wrap = this.root.querySelector("#topicsOverTimeWrap");
    if (!wrap) return;
    const years = tot.years || [];
    const series = (tot.series || tot.topics || []).slice(0, 10);
    if (!years.length || !series.length) return;

    const width = 860;
    const height = 260;
    const padL = 44;
    const padR = 20;
    const padT = 24;
    const padB = 34;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;
    const baselineY = padT + plotH;

    const rawMax = Math.max(
      1,
      ...series.flatMap((s) => (s.counts || s.values || []).map((v) => Number(v || 0))),
    );
    const step = rawMax <= 10 ? 2 : rawMax <= 30 ? 5 : 10;
    const maxVal = Math.max(step * 2, Math.ceil(rawMax / step) * step);
    const tickCount = 3;
    const yTicks = Array.from({ length: tickCount + 1 }, (_, idx) =>
      Math.round((maxVal * idx) / tickCount),
    );

    const prepared = series.map((s, idx) => {
      const cid = String(s.id ?? idx);
      const label = s.label || s.name || `Tema ${Number(cid) + 1}`;
      const vals = (s.counts || s.values || []).map((v) => Number(v || 0));
      const total = vals.reduce((acc, v) => acc + v, 0);
      let peakVal = 0;
      let peakYear = years[0];
      const points = years.map((yr, i) => {
        const val = vals[i] || 0;
        if (val > peakVal) {
          peakVal = val;
          peakYear = yr;
        }
        return {
          x: padL + (i / Math.max(1, years.length - 1)) * plotW,
          y: padT + plotH - (val / maxVal) * plotH,
          val,
          year: yr,
        };
      });
      const pathD = buildSmoothPath(points, baselineY);
      const firstPt = points[0];
      const lastPt = points[points.length - 1];
      const areaD = firstPt && lastPt
        ? `${pathD} L ${lastPt.x.toFixed(1)},${baselineY.toFixed(1)} L ${firstPt.x.toFixed(1)},${baselineY.toFixed(1)} Z`
        : "";
      return { cid, label, total, peakVal, peakYear, points, pathD, areaD, color: topicColor(cid) };
    });

    const getFocusId = () => {
      if (this.activeTrendCluster !== null) return String(this.activeTrendCluster);
      if (this.hoveredTrendCluster !== null) return String(this.hoveredTrendCluster);
      return null;
    };

    const renderSvgMarkup = () => {
      const focusId = getFocusId();
      const dark = isDarkTheme();
      const gridLines = yTicks
        .map((tick) => {
          const y = padT + plotH - (tick / maxVal) * plotH;
          const dash = tick === 0 ? "" : ` stroke-dasharray="3 3"`;
          return `
            <line x1="${padL}" y1="${y.toFixed(1)}" x2="${width - padR}" y2="${y.toFixed(1)}" stroke="var(--zine-paper-border)" stroke-width="${tick === 0 ? "1.2" : "1"}"${dash} />
            <text x="${padL - 10}" y="${(y + 4).toFixed(1)}" text-anchor="end" font-size="11" fill="var(--zine-text-paper-muted)">${tick}</text>
          `;
        })
        .join("");

      const xLabels = years
        .map((yr, i) => {
          const x = padL + (i / Math.max(1, years.length - 1)) * plotW;
          return `<text x="${x.toFixed(1)}" y="${height - 10}" text-anchor="middle" font-size="11" fill="var(--zine-text-paper-muted)">${yr}</text>`;
        })
        .join("");

      const ordered = [...prepared].sort((a, b) => {
        const aFocused = focusId !== null && a.cid === focusId ? 1 : 0;
        const bFocused = focusId !== null && b.cid === focusId ? 1 : 0;
        return aFocused - bFocused;
      });

      const curvesSvg = ordered
        .map((item) => {
          const isFocused = focusId !== null && item.cid === focusId;
          const isDimmed = focusId !== null && item.cid !== focusId;
          const opacity = isFocused ? 1 : isDimmed ? 0.14 : 0.86;
          const strokeWidth = isFocused ? 3.2 : isDimmed ? 1.5 : 2.3;
          const areaFill = isFocused && item.areaD
            ? `<path d="${item.areaD}" fill="${item.color}" fill-opacity="${dark ? "0.18" : "0.13"}" pointer-events="none" />`
            : "";
          const dotsAndLabels = isFocused
            ? item.points
                .map((p) => {
                  const label = p.val > 0
                    ? `<text x="${p.x.toFixed(1)}" y="${Math.max(13, p.y - 9).toFixed(1)}" text-anchor="middle" font-size="11" font-weight="700" fill="${item.color}">${p.val}</text>`
                    : "";
                  return `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="3.8" fill="${item.color}" stroke="var(--zine-paper-card)" stroke-width="1.6" pointer-events="none" />${label}`;
                })
                .join("")
            : "";
          return `
            <g class="trend-series-group" data-series-id="${escapeHtml(item.cid)}" style="opacity:${opacity}">
              ${areaFill}
              <path d="${item.pathD}" fill="none" stroke="${item.color}" stroke-width="${strokeWidth}" stroke-linecap="round" stroke-linejoin="round" pointer-events="none" />
              ${dotsAndLabels}
              <path class="trend-hit-path" data-trend-cluster="${escapeHtml(item.cid)}" d="${item.pathD}" fill="none" stroke="transparent" stroke-width="14"><title>${escapeHtml(item.label)} (${item.total} episódios)</title></path>
            </g>
          `;
        })
        .join("");

      return `
        <svg viewBox="0 0 ${width} ${height}" class="chart-svg" role="img" aria-label="Evolução de temas por ano">
          ${gridLines}
          ${curvesSvg}
          ${xLabels}
        </svg>
      `;
    };

    const renderFocusSummaryHtml = () => {
      if (this.activeTrendCluster === null) return "";
      const active = prepared.find((item) => item.cid === String(this.activeTrendCluster));
      if (!active) return "";
      return `
        <span class="trend-focus-summary">
          <span class="dot" style="background:${active.color}"></span>
          <strong>${escapeHtml(active.label)}</strong> · ${active.total} episódios (pico: ${active.peakVal} em ${active.peakYear})
        </span>
        <button type="button" id="trendResetBtn" class="btn btn-secondary btn-xs">Mostrar todos</button>
      `;
    };

    const activeId = this.activeTrendCluster !== null ? String(this.activeTrendCluster) : null;

    wrap.innerHTML = `
      <div class="card" style="margin-top:1.25rem">
        <div class="trend-card-head">
          <div>
            <h3 class="card-title" style="margin:0">Evolução de Temas ao Longo dos Anos</h3>
            <p class="muted-sm" style="margin:0.2rem 0 0">Clique em um tema abaixo ou em uma linha do gráfico para destacá-lo individualmente.</p>
          </div>
          <div id="trendFocusBar" class="trend-focus-bar">${renderFocusSummaryHtml()}</div>
        </div>
        <div id="trendChartSvgWrap" class="trend-chart-wrap">${renderSvgMarkup()}</div>
        <div id="trendLegend" class="trend-legend" role="group" aria-label="Selecionar tema para destacar">
          <button type="button" class="chip trend-topic-chip ${activeId === null ? "chip-active" : ""}" data-trend-select="all" aria-pressed="${activeId === null}">Todos os temas</button>
          ${prepared.map((item) => {
            const isSelected = activeId === item.cid;
            const isDimmed = activeId !== null && !isSelected;
            return `<button type="button" class="chip trend-topic-chip ${isSelected ? "chip-active" : ""} ${isDimmed ? "is-dimmed" : ""}" data-trend-select="${escapeHtml(item.cid)}" aria-pressed="${isSelected}"><span class="dot" style="background:${item.color}"></span><span>${escapeHtml(item.label)}</span><span class="trend-chip-count">${item.total}</span></button>`;
          }).join("")}
        </div>
      </div>
    `;

    const svgWrap = wrap.querySelector("#trendChartSvgWrap");
    const focusBar = wrap.querySelector("#trendFocusBar");
    const legendEl = wrap.querySelector("#trendLegend");

    const bindSvgInteractions = () => {
      svgWrap.querySelectorAll(".trend-hit-path").forEach((pathEl) => {
        const cid = pathEl.dataset.trendCluster;
        pathEl.addEventListener("mouseenter", () => {
          if (this.activeTrendCluster !== null) return;
          if (this.hoveredTrendCluster === cid) return;
          this.hoveredTrendCluster = cid;
          svgWrap.innerHTML = renderSvgMarkup();
          bindSvgInteractions();
        });
        pathEl.addEventListener("mouseleave", () => {
          if (this.activeTrendCluster !== null) return;
          this.hoveredTrendCluster = null;
          svgWrap.innerHTML = renderSvgMarkup();
          bindSvgInteractions();
        });
        pathEl.addEventListener("click", () => {
          selectCluster(cid);
        });
      });
    };

    const syncUiAfterSelect = () => {
      const curActive = this.activeTrendCluster !== null ? String(this.activeTrendCluster) : null;
      focusBar.innerHTML = renderFocusSummaryHtml();
      focusBar.querySelector("#trendResetBtn")?.addEventListener("click", () => selectCluster("all"));
      legendEl.querySelectorAll("[data-trend-select]").forEach((btn) => {
        const val = btn.dataset.trendSelect;
        const selected = (val === "all" && curActive === null) || val === curActive;
        const dimmed = curActive !== null && val !== "all" && !selected;
        btn.classList.toggle("chip-active", selected);
        btn.classList.toggle("is-dimmed", dimmed);
        btn.setAttribute("aria-pressed", String(selected));
      });
      svgWrap.innerHTML = renderSvgMarkup();
      bindSvgInteractions();
    };

    const selectCluster = (rawId) => {
      this.hoveredTrendCluster = null;
      if (rawId === "all") {
        this.activeTrendCluster = null;
      } else {
        this.activeTrendCluster = String(this.activeTrendCluster) === String(rawId) ? null : String(rawId);
      }
      syncUiAfterSelect();
    };

    focusBar.querySelector("#trendResetBtn")?.addEventListener("click", () => selectCluster("all"));

    legendEl.querySelectorAll("[data-trend-select]").forEach((btn) => {
      const val = btn.dataset.trendSelect;
      btn.addEventListener("click", () => selectCluster(val));
      if (val !== "all") {
        btn.addEventListener("mouseenter", () => {
          if (this.activeTrendCluster !== null) return;
          this.hoveredTrendCluster = val;
          svgWrap.innerHTML = renderSvgMarkup();
          bindSvgInteractions();
        });
        btn.addEventListener("mouseleave", () => {
          if (this.activeTrendCluster !== null) return;
          this.hoveredTrendCluster = null;
          svgWrap.innerHTML = renderSvgMarkup();
          bindSvgInteractions();
        });
      }
    });

    bindSvgInteractions();
  }
}
