import { coverImgHtml } from "../covers.js";
import { ICON_PLAY, apiFetch, escapeHtml } from "../utils.js";

// High-contrast luminous dark-canvas palette matching Mapa de Conexões (#0F1115)
const CLUSTER_PALETTE = [
  "#60a5fa", "#34d399", "#fbbf24", "#c084fc", "#f87171",
  "#2dd4bf", "#a3e635", "#fb923c", "#e879f9", "#38bdf8",
  "#facc15", "#818cf8",
];

function clusterColor(clusterId) {
  if (clusterId == null || Number(clusterId) < 0) return "#94a3b8";
  return CLUSTER_PALETTE[Math.abs(Number(clusterId)) % CLUSTER_PALETTE.length];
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
    this.resetZoomBtn = document.getElementById("atlasResetZoomBtn");
    this.refreshBtn = document.getElementById("atlasRefreshBtn");

    this.loaded = false;
    this.data = null;
    this.points = [];
    this.highlightedIds = new Set();
    this.activeCluster = null;
    this.hoveredPoint = null;
    this.selectedPoint = null;

    // Viewport pan/zoom transform
    this.scale = 1;
    this.offsetX = 0;
    this.offsetY = 0;
    this.dragging = false;
    this.dragStart = { x: 0, y: 0 };
    this.canvas = null;
    this.tooltip = null;
    this.detailEl = null;

    this._bind();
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
    this.resetZoomBtn?.addEventListener("click", () => {
      this.scale = 1;
      this.offsetX = 0;
      this.offsetY = 0;
      this._draw();
    });
    this.refreshBtn?.addEventListener("click", () => this.load(this.queryInput?.value?.trim() || ""));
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
        <h3>Mapa de Temas em preparação</h3>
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
            <h3>Mapa de Temas (${this.points.length} episódios)</h3>
            <p>Use a roda do mouse para dar <strong>zoom</strong>, arraste para <strong>mover</strong> e clique em qualquer ponto para ouvir e abrir a ficha do episódio.</p>
            <p class="muted-sm">Digite uma ideia acima para iluminar os episódios mais próximos do assunto.</p>
          </div>
        </aside>
      </div>
      <div id="topicsOverTimeWrap"></div>
    `;

    this.canvas = this.root.querySelector("#atlasCanvas");
    this.tooltip = this.root.querySelector("#atlasTooltip");
    this.detailEl = this.root.querySelector("#atlasDetail");

    // Cluster legend pills
    const legendEl = this.root.querySelector("#atlasLegend");
    const allBtn = document.createElement("button");
    allBtn.type = "button";
    allBtn.className = `chip ${this.activeCluster === null ? "chip-active" : ""}`;
    allBtn.textContent = `Todos (${this.points.length})`;
    allBtn.addEventListener("click", () => {
      this.activeCluster = null;
      this._updateLegendActive(legendEl);
      this._draw();
    });
    legendEl.appendChild(allBtn);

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
      btn.className = "chip";
      btn.dataset.cluster = String(cid);
      btn.innerHTML = `<span class="dot" style="background:${clusterColor(cid)}"></span>${escapeHtml(c.label || `Tema ${cid + 1}`)}`;
      btn.addEventListener("click", () => {
        this.activeCluster = this.activeCluster === cid ? null : cid;
        this._updateLegendActive(legendEl);
        this._draw();
      });
      legendEl.appendChild(btn);
    }

    this._computeBounds();
    this._resizeCanvas();
    this._bindCanvasEvents();
    this._draw();

    if (data.topics_over_time) {
      this._renderTopicsOverTime(data.topics_over_time);
    }
  }

  _updateLegendActive(legendEl) {
    legendEl.querySelectorAll(".chip").forEach((btn) => {
      const cid = btn.dataset.cluster;
      const active = (cid === undefined && this.activeCluster === null) || cid === String(this.activeCluster);
      btn.classList.toggle("chip-active", active);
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
    let bestDist = 11;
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

  _bindCanvasEvents() {
    if (!this.canvas) return;
    window.addEventListener("resize", () => {
      if (this.canvas && this.canvas.offsetParent !== null) {
        this._resizeCanvas();
        this._draw();
      }
    });

    this.canvas.addEventListener("wheel", (e) => {
      e.preventDefault();
      const factor = e.deltaY < 0 ? 1.16 : 0.86;
      this.scale = Math.max(0.6, Math.min(12, this.scale * factor));
      this._draw();
    }, { passive: false });

    this.canvas.addEventListener("mousedown", (e) => {
      this.dragging = true;
      this.dragMoved = false;
      this.dragStart = { x: e.clientX - this.offsetX, y: e.clientY - this.offsetY };
    });

    window.addEventListener("mousemove", (e) => {
      if (!this.dragging) return;
      this.dragMoved = true;
      this.offsetX = e.clientX - this.dragStart.x;
      this.offsetY = e.clientY - this.dragStart.y;
      this._draw();
    });

    window.addEventListener("mouseup", () => {
      this.dragging = false;
    });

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

    ctx.fillStyle = "#0f1115";
    ctx.fillRect(0, 0, this.cssWidth, this.cssHeight);

    // Subtle dark-canvas archival coordinate grid
    ctx.strokeStyle = "rgba(148, 163, 184, 0.08)";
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
      const inCluster = this.activeCluster === null || cid === this.activeCluster;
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
      ctx.fillStyle = clusterColor(cid);
      ctx.fill();

      if (isSelected || isHighlighted) {
        ctx.lineWidth = 2;
        ctx.strokeStyle = isSelected ? "#f6f1e6" : "#d9f99d";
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
      dBtn.textContent = "Ficha completa";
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
    const years = tot.years || [];
    const series = tot.series || tot.topics || [];
    if (!years.length || !series.length) return;

    const width = 820;
    const height = 220;
    const padL = 42;
    const padR = 16;
    const padT = 18;
    const padB = 30;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;

    const maxVal = Math.max(
      1,
      ...series.flatMap((s) => (s.counts || s.values || []).map((v) => Number(v || 0))),
    );

    const linesSvg = series.slice(0, 8).map((s, idx) => {
      const vals = s.counts || s.values || [];
      const pts = vals.map((v, i) => {
        const x = padL + (i / Math.max(1, years.length - 1)) * plotW;
        const y = padT + plotH - (Number(v || 0) / maxVal) * plotH;
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      });
      return `<polyline fill="none" stroke="${clusterColor(idx)}" stroke-width="2.2" points="${pts.join(" ")}" />`;
    }).join("");

    const xLabels = years.map((yr, i) => {
      const x = padL + (i / Math.max(1, years.length - 1)) * plotW;
      return `<text x="${x.toFixed(1)}" y="${height - 8}" text-anchor="middle" font-size="11" fill="#64748b">${yr}</text>`;
    }).join("");

    wrap.innerHTML = `
      <div class="card" style="margin-top:1.25rem">
        <h3 class="card-title">Evolução de Temas ao Longo dos Anos</h3>
        <svg viewBox="0 0 ${width} ${height}" class="chart-svg" role="img" aria-label="Evolução de temas por ano">
          <line x1="${padL}" y1="${padT + plotH}" x2="${width - padR}" y2="${padT + plotH}" stroke="#cbd5e1" />
          ${linesSvg}
          ${xLabels}
        </svg>
        <div class="atlas-legend">
          ${series.slice(0, 8).map((s, i) => `<span class="badge"><span class="dot" style="background:${clusterColor(i)}"></span>${escapeHtml(s.label || s.name || `Tema ${i}`)}</span>`).join("")}
        </div>
      </div>
    `;
  }
}
