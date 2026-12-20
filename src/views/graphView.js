import Graph from "graphology";
import Sigma from "sigma";
import { EdgeArrowProgram, EdgeLineProgram } from "sigma/rendering";
import forceAtlas2 from "graphology-layout-forceatlas2";
import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY } from "d3-force";

import { coverImgHtml } from "../covers.js";
import { edgeColors, isDarkTheme, topicColor, yearColor } from "../palettes.js";
import { ICON_DOC, ICON_PLAY, apiFetch, citationStatusInfo, compactEpisodeTitle, escapeHtml, formatTime, graphUrl } from "../utils.js";

const NODE_COLORS_DARK = {
  default: "#60a5fa",
  selected: "#e11d48",
  hovered: "#d9f99d",
  dimmed: "#1b2029",
  nonBackbone: "#1f2633",
  newEpisode: "#fbbf24",
};

const NODE_COLORS_LIGHT = {
  default: "#1d4ed8",
  selected: "#c81e2b",
  hovered: "#14266b",
  dimmed: "#e4e2dc",
  nonBackbone: "#d6d3cb",
  newEpisode: "#b45309",
};

const nodeColors = () => (isDarkTheme() ? NODE_COLORS_DARK : NODE_COLORS_LIGHT);

// Node motion is driven by d3-force: link attraction + many-body repulsion +
// collision, anchored weakly to the existing semantic layout via forceX/forceY.

function shortCanvasLabel(id, rawTitle, maxLen = 36, keepPart = false) {
  return `#${id} · ${compactEpisodeTitle(rawTitle, maxLen, { keepPart })}`;
}

/**
 * Custom theme-aware hover pill renderer for Sigma v3.
 * Ensures crisp high-contrast labels in both Light Mode and Dark Mode.
 */
function drawThemeNodeHover(context, data, settings) {
  const dark = isDarkTheme();
  const fontSize = (settings.labelSize || 11) + 1;
  const font = settings.labelFont || "DM Sans, sans-serif";
  const weight = settings.labelWeight || "600";
  const text = data.hoverLabel || data.label;

  context.save();
  context.font = `${weight} ${fontSize}px ${font}`;

  const padX = 8;
  const padY = 4;
  const radius = Math.max(data.size || 5, fontSize / 2) + 3;

  if (typeof text === "string" && text.length > 0) {
    const textWidth = context.measureText(text).width;
    const boxW = Math.round(textWidth + padX * 2);
    const boxH = Math.round(fontSize + padY * 2);
    const canvasW =
      context.canvas?.clientWidth ||
      (context.canvas?.width || 900) / (window.devicePixelRatio || 1);
    let rx = data.x + radius - 2;
    if (rx + boxW > canvasW - 8) {
      rx = Math.max(8, data.x - radius + 2 - boxW);
    }
    const ry = data.y - boxH / 2;

    context.shadowOffsetX = 0;
    context.shadowOffsetY = 2;
    context.shadowBlur = 10;
    context.shadowColor = dark ? "rgba(0, 0, 0, 0.72)" : "rgba(20, 20, 20, 0.16)";

    context.fillStyle = dark ? "#181c24" : "#ffffff";
    context.strokeStyle = dark ? "#475166" : "#d4d0c7";
    context.lineWidth = 1.2;

    context.beginPath();
    context.roundRect(rx, ry, boxW, boxH, 6);
    context.fill();
    context.shadowBlur = 0;
    context.shadowOffsetY = 0;
    context.stroke();

    // Crisp node halo ring
    context.beginPath();
    context.arc(data.x, data.y, radius, 0, Math.PI * 2);
    context.fillStyle = dark ? "#0f1115" : "#f8f7f3";
    context.fill();
    context.lineWidth = 2;
    context.strokeStyle = dark ? "#f6f1e6" : "#141414";
    context.stroke();

    context.beginPath();
    context.arc(data.x, data.y, Math.max(3, data.size || 5), 0, Math.PI * 2);
    context.fillStyle = data.color || (dark ? "#d9f99d" : "#14266b");
    context.fill();

    // High-contrast label on pill
    context.fillStyle = dark ? "#f6f1e6" : "#141414";
    context.textBaseline = "middle";
    context.fillText(text, rx + padX, data.y + 0.5);
  } else {
    context.beginPath();
    context.arc(data.x, data.y, radius, 0, Math.PI * 2);
    context.fillStyle = data.color || (dark ? "#d9f99d" : "#14266b");
    context.fill();
  }

  context.restore();
}

/**
 * Pure deterministic anti-overlap solver (repulsion only, zero spring pull).
 * Preserves semantic UMAP islands or chronological X-axis without hairball collapse.
 */
function separateOverlaps(posMap, sizeMap, { minPad = 2.0, iterations = 36, lockX = 0 } = {}) {
  const ids = [...posMap.keys()];
  const n = ids.length;
  const xs = new Float64Array(n);
  const ys = new Float64Array(n);
  const rs = new Float64Array(n);
  for (let i = 0; i < n; i++) {
    const p = posMap.get(ids[i]);
    xs[i] = p.x;
    ys[i] = p.y;
    rs[i] = (sizeMap.get(ids[i]) || 3.5) * 0.55 + minPad;
  }

  for (let iter = 0; iter < iterations; iter++) {
    let moved = false;
    for (let i = 0; i < n; i++) {
      for (let j = i + 1; j < n; j++) {
        let dx = xs[j] - xs[i];
        let dy = ys[j] - ys[i];
        const minDist = rs[i] + rs[j];
        let distSq = dx * dx + dy * dy;
        if (distSq >= minDist * minDist) continue;
        if (distSq < 1e-6) {
          dx = ((i * 7 + j * 13) % 11 - 5) * 0.05 || 0.05;
          dy = ((i * 11 + j * 5) % 11 - 5) * 0.05 || 0.05;
          distSq = dx * dx + dy * dy;
        }
        const dist = Math.sqrt(distSq);
        const push = (minDist - dist) * 0.52;
        const ux = dx / dist;
        const uy = dy / dist;
        const pushX = ux * push * (1 - lockX);
        const pushY = uy * push;
        xs[i] -= pushX;
        ys[i] -= pushY;
        xs[j] += pushX;
        ys[j] += pushY;
        moved = true;
      }
    }
    if (!moved) break;
  }

  for (let i = 0; i < n; i++) {
    posMap.set(ids[i], { x: xs[i], y: ys[i] });
  }
}

export class GraphView {
  constructor({ player, overlays }) {
    this.player = player;
    this.overlays = overlays;

    this.container = document.getElementById("auditedGraphCanvas");
    this.statusEl = document.getElementById("graphStatusBanner");
    this.headerStatsEl = document.getElementById("graphHeaderStats");
    this.filtersToggleBtn = document.getElementById("graphFiltersToggle");
    this.filtersDrawerEl = document.getElementById("graphFiltersDrawer");
    this.filtersBadgeEl = document.getElementById("graphFiltersBadge");
    this.colorLegendEl = document.getElementById("graphColorLegend");
    this.inspectorEl = document.getElementById("graphInspector");
    this.searchInput = document.getElementById("graphSearchInput");
    this.searchBtn = document.getElementById("graphSearchBtn");
    this.resetBtn = document.getElementById("graphResetBtn");
    this.auditFilterEl = document.getElementById("graphAuditFilter");
    this.backboneFilterEl = document.getElementById("graphBackboneFilter");
    this.colorModeEl = document.getElementById("graphColorMode");
    this.egoHopsEl = document.getElementById("graphEgoHops");
    this.timelineRulerEl = document.getElementById("graphTimelineRuler");
    this.egoHeadersEl = document.getElementById("graphEgoHeaders");

    this.toggleCitations = document.getElementById("layerToggleCitations");
    this.toggleBridges = document.getElementById("layerToggleBridges");
    this.toggleCocitations = document.getElementById("layerToggleCocitations");
    this.toggleBgEdges = document.getElementById("graphShowBgEdges");

    this.countCitations = document.getElementById("layerCountCitations");
    this.countBridges = document.getElementById("layerCountBridges");
    this.countCocitations = document.getElementById("layerCountCocitations");

    this.loaded = false;
    this.loading = false;
    this.data = null;
    this.summaryStatusText = "";
    this.atlasByNode = new Map();
    this.graph = null;
    this.renderer = null;
    this.nodesById = new Map();
    this.edgeMeta = new Map();

    // Multi-layout coordinate caches
    this.posConstellation = new Map();
    this.posTimeline = new Map();
    this.topHubIds = new Set();
    this.restLabelIds = new Set();
    this.top40Ids = new Set();

    // Interactive state
    this.mode = "constellation"; // constellation | timeline | ego
    this.selectedNode = null;
    this.hoveredNode = null;
    this.selectedEdge = null;
    this.egoVisibleSet = null;
    this.egoLabeledSet = null;
    this.pendingFocusNode = null;
    this.motionSimulation = null;
    this.prefersReducedMotion =
      typeof window !== "undefined" && window.matchMedia
        ? window.matchMedia("(prefers-reduced-motion: reduce)").matches
        : false;

    this._bindControls();
    this._syncHudLegendSwatches();
    window.addEventListener("naruhodo:theme-change", () => this._applyTheme());
  }

  _syncHudLegendSwatches() {
    const hud = document.getElementById("graphHudLegend");
    if (!hud) return;
    const ec = edgeColors();
    const glyphs = hud.querySelectorAll(".hud-edge-glyph");
    const colors = [ec.outCitation, ec.inCitation, ec.discovered, ec.bridge, ec.cocit];
    glyphs.forEach((glyph, idx) => {
      if (colors[idx]) glyph.style.color = colors[idx];
    });
  }

  _applyTheme() {
    this._syncHudLegendSwatches();
    if (!this.graph || !this.renderer) return;
    const dark = isDarkTheme();
    const ec = edgeColors();
    this._recolorNodes();
    this.graph.forEachEdge((edge, attrs) => {
      if (attrs.layer === "citations") {
        const st = citationStatusInfo(attrs.status);
        this.graph.setEdgeAttribute(edge, "activeColor", attrs.status === "discovered_missing" ? ec.discovered : st.color);
        this.graph.setEdgeAttribute(edge, "color", ec.restCitation);
      } else if (attrs.layer === "semantic_bridges") {
        this.graph.setEdgeAttribute(edge, "activeColor", ec.bridge);
        this.graph.setEdgeAttribute(edge, "color", ec.restBridge);
      } else if (attrs.layer === "cocitations") {
        this.graph.setEdgeAttribute(edge, "activeColor", ec.cocit);
        this.graph.setEdgeAttribute(edge, "color", ec.restCocit);
      }
    });
    this.renderer.setSetting("labelColor", { color: dark ? "#f6f1e6" : "#141414" });
    this._renderColorLegend();
    this.renderer.refresh();
  }

  _stopGraphMotion() {
    if (this.motionSimulation) {
      this.motionSimulation.stop();
      this.motionSimulation = null;
    }
  }

  _showStatus(msg, isError = false) {
    if (!this.statusEl) return;
    this.statusEl.textContent = msg;
    this.statusEl.classList.toggle("error", isError);
    this.statusEl.hidden = false;
  }

  _restoreSummaryStatus() {
    if (!this.statusEl) return;
    this.statusEl.hidden = true;
    this.statusEl.classList.remove("error");
  }

  _updateFiltersBadge() {
    if (!this.filtersBadgeEl) return;
    let count = 0;
    if (this.mode !== "ego" && this.backboneFilterEl && this.backboneFilterEl.value !== "hubs5") count += 1;
    if (this.colorModeEl && this.colorModeEl.value !== "topic") count += 1;
    if (this.auditFilterEl && this.auditFilterEl.value !== "all") count += 1;
    if (
      (this.toggleCitations && !this.toggleCitations.checked) ||
      (this.toggleBridges && !this.toggleBridges.checked) ||
      (this.toggleCocitations && !this.toggleCocitations.checked)
    ) {
      count += 1;
    }
    if (this.toggleBgEdges && this.toggleBgEdges.checked) count += 1;

    if (count > 0) {
      this.filtersBadgeEl.textContent = String(count);
      this.filtersBadgeEl.hidden = false;
    } else {
      this.filtersBadgeEl.hidden = true;
    }
  }

  _renderColorLegend() {
    const el = this.colorLegendEl;
    if (!el) return;
    if (!this.graph || !this.renderer || !this.data || this.graph.order === 0) {
      el.hidden = true;
      el.innerHTML = "";
      return;
    }

    const mode = this.colorModeEl?.value || "topic";
    let items = [];
    if (mode === "year") {
      for (let year = 2016; year <= 2026; year++) {
        items.push(
          `<span role="listitem"><i class="dot" style="background:${yearColor(year)}"></i>${year}</span>`,
        );
      }
    } else {
      const counts = new Map();
      let otherCount = 0;
      for (const node of this.nodesById.values()) {
        const cid = node.cluster_id;
        if (cid == null || Number(cid) < 0) {
          otherCount += 1;
          continue;
        }
        const info = counts.get(cid) || { count: 0, label: "" };
        info.count += 1;
        if (!info.label && node.cluster_label) info.label = node.cluster_label;
        counts.set(cid, info);
      }
      const topics = Array.from(counts.entries())
        .sort((a, b) => b[1].count - a[1].count)
        .slice(0, 10);
      items = topics.map(
        ([cid, info]) =>
          `<span role="listitem"><i class="dot" style="background:${topicColor(cid)}"></i>${escapeHtml(info.label || `Tema ${Number(cid) + 1}`)}</span>`,
      );
      if (otherCount > 0) {
        items.push(
          `<span role="listitem"><i class="dot" style="background:${topicColor(-1)}"></i>Outros temas</span>`,
        );
      }
    }

    if (items.length === 0) {
      el.hidden = true;
      el.innerHTML = "";
      return;
    }
    el.innerHTML = `<div class="legend-inline" role="list" aria-label="${mode === "year" ? "Cores por ano" : "Cores por assunto"}"><span class="graph-legend-prefix">${mode === "year" ? "Anos:" : "Assuntos:"}</span>${items.join("")}</div>`;
    el.hidden = false;
  }

  _startGraphMotion() {
    if (!this.graph || !this.renderer) return;
    if (this.mode !== "constellation") return;
    if (this.prefersReducedMotion) return;
    if (this.motionSimulation) return;

    const graph = this.graph;
    const nodes = [];
    const nodeById = new Map();
    graph.forEachNode((id, attrs) => {
      const base = this.posConstellation.get(id);
      const baseX = base ? base.x : Number(attrs.x || 0);
      const baseY = base ? base.y : Number(attrs.y || 0);
      let x = Number(attrs.x);
      let y = Number(attrs.y);
      if (!Number.isFinite(x) || !Number.isFinite(y)) {
        x = baseX;
        y = baseY;
      }
      const node = {
        id,
        x,
        y,
        baseX,
        baseY,
        size: Number(attrs.size || 4),
      };
      nodeById.set(id, node);
      nodes.push(node);
    });

    const links = [];
    graph.forEachEdge((edgeKey, attrs, source, target) => {
      if (source === target) return;
      links.push({ source, target, layer: attrs.layer });
    });

    const layerVisible = (layer) => {
      if (layer === "citations") return this.toggleCitations ? this.toggleCitations.checked : true;
      if (layer === "semantic_bridges") return this.toggleBridges ? this.toggleBridges.checked : true;
      if (layer === "cocitations") return this.toggleCocitations ? this.toggleCocitations.checked : true;
      return true;
    };

    const simulation = forceSimulation(nodes)
      .alpha(0.18)
      .alphaTarget(0)
      .alphaDecay(0.025)
      .velocityDecay(0.42)
      .force(
        "link",
        forceLink(links)
          .id((d) => d.id)
          .distance((d) => (d.layer === "citations" ? 24 : 30))
          .strength((d) => (layerVisible(d.layer) ? 0.006 : 0)),
      )
      .force("charge", forceManyBody().strength(-7).distanceMax(32).theta(0.9))
      .force(
        "collide",
        forceCollide()
          .radius((d) => d.size * 0.55 + 3.2)
          .strength(1)
          .iterations(2),
      )
      .force("anchorX", forceX((d) => d.baseX).strength(0.65))
      .force("anchorY", forceY((d) => d.baseY).strength(0.65));

    const maxDrift = 9;
    simulation.on("tick", () => {
      if (document.hidden || this.container?.offsetParent === null || this.mode !== "constellation") return;
      for (const n of nodes) {
        const dx = n.x - n.baseX;
        const dy = n.y - n.baseY;
        const drift = Math.hypot(dx, dy);
        if (drift > maxDrift) {
          const scale = maxDrift / drift;
          n.x = n.baseX + dx * scale;
          n.y = n.baseY + dy * scale;
        }
      }
      graph.updateEachNodeAttributes((id, attrs) => {
        const n = nodeById.get(id);
        if (n) {
          attrs.x = n.x;
          attrs.y = n.y;
        }
        return attrs;
      });
    });
    this.motionSimulation = simulation;
  }

  _bindControls() {
    const closeFiltersDrawer = (returnFocus = false) => {
      if (!this.filtersDrawerEl || !this.filtersToggleBtn) return;
      this.filtersDrawerEl.hidden = true;
      this.filtersToggleBtn.setAttribute("aria-expanded", "false");
      if (returnFocus) this.filtersToggleBtn.focus();
    };

    this.filtersToggleBtn?.addEventListener("click", () => {
      if (!this.filtersDrawerEl) return;
      const nextHidden = !this.filtersDrawerEl.hidden;
      this.filtersDrawerEl.hidden = nextHidden;
      this.filtersToggleBtn.setAttribute("aria-expanded", String(!nextHidden));
    });

    const onFilterKeydown = (e) => {
      if (e.key === "Escape" && this.filtersDrawerEl && !this.filtersDrawerEl.hidden) {
        closeFiltersDrawer(true);
      }
    };
    this.filtersDrawerEl?.addEventListener("keydown", onFilterKeydown);
    this.filtersToggleBtn?.addEventListener("keydown", onFilterKeydown);

    const refresh = () => {
      this._updateFiltersBadge();
      if (this.mode === "ego") this._applyEgoLayout();
      if (this.mode === "constellation" && this.motionSimulation) {
        this._stopGraphMotion();
        this._startGraphMotion();
      }
      if (this.renderer) this.renderer.refresh();
    };
    this.toggleCitations?.addEventListener("change", refresh);
    this.toggleBridges?.addEventListener("change", refresh);
    this.toggleCocitations?.addEventListener("change", refresh);
    this.toggleBgEdges?.addEventListener("change", refresh);
    this.auditFilterEl?.addEventListener("change", refresh);
    this.backboneFilterEl?.addEventListener("change", refresh);
    this.colorModeEl?.addEventListener("change", () => {
      this._updateFiltersBadge();
      this._recolorNodes();
      this._renderColorLegend();
      if (this.renderer) this.renderer.refresh();
    });
    this.egoHopsEl?.addEventListener("change", () => {
      if (this.mode === "ego") {
        this._applyEgoLayout();
        this._resetCameraForMode(240);
        this.renderer?.refresh();
      }
    });

    // 3-Mode Switcher (Constelação / Linha do Tempo / Modo Ego)
    document.querySelectorAll("[data-graph-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.setMode(btn.dataset.graphMode);
      });
    });

    // Floating Camera HUD (+, -, Fit)
    document.getElementById("graphZoomInBtn")?.addEventListener("click", () => {
      this.renderer?.getCamera().animatedZoom({ duration: 220 });
    });
    document.getElementById("graphZoomOutBtn")?.addEventListener("click", () => {
      this.renderer?.getCamera().animatedUnzoom({ duration: 220 });
    });
    document.getElementById("graphFitBtn")?.addEventListener("click", () => {
      this._resetCameraForMode(260);
    });

    this.resetBtn?.addEventListener("click", () => {
      this.selectedNode = null;
      this.hoveredNode = null;
      this.selectedEdge = null;
      if (this.mode === "ego") {
        this.setMode("constellation");
      } else {
        if (this.mode === "constellation") {
          this._stopGraphMotion();
          this._applyPositions(this.posConstellation);
        }
        if (this.renderer) {
          this.renderer.getCamera().animatedReset({ duration: 300 });
          this.renderer.refresh();
        }
        if (this.mode === "constellation") this._startGraphMotion();
      }
      this._updateFiltersBadge();
      this._renderEmptyInspector();
    });

    const doSearch = () => {
      const rawQ = (this.searchInput?.value || "").trim();
      const q = rawQ.toLowerCase();
      if (!q) {
        this._showStatus(
          "Digite um número (ex.: #363) ou uma palavra do título para ir até o episódio.",
          true,
        );
        return;
      }
      if (!this.graph) {
        this._showStatus("O mapa ainda está carregando — tente de novo em instantes.");
        return;
      }
      const numMatch = q.replace(/^#/, "");
      if (this.graph.hasNode(numMatch)) {
        this.selectNode(numMatch, true);
        this._restoreSummaryStatus();
        return;
      }
      let found = null;
      this.graph.forEachNode((node) => {
        const meta = this.nodesById.get(node);
        const full = `${node} ${meta?.title || ""} ${meta?.full_title || ""}`.toLowerCase();
        if (!found && full.includes(q)) {
          found = node;
        }
      });
      if (found) {
        this.selectNode(found, true);
        this._restoreSummaryStatus();
        return;
      }
      this._showStatus(
        `Nenhum episódio encontrado para “${rawQ}” — tente um número (ex.: #363) ou uma palavra do título.`,
        true,
      );
    };

    this.searchBtn?.addEventListener("click", doSearch);
    this.searchInput?.addEventListener("input", () => {
      if (this.statusEl && !this.statusEl.hidden && this.statusEl.classList.contains("error")) {
        this._restoreSummaryStatus();
      }
    });
    this.searchInput?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        doSearch();
      }
    });
  }

  setMode(nextMode) {
    if (!["constellation", "timeline", "ego"].includes(nextMode)) return;
    this.mode = nextMode;

    document.querySelectorAll("[data-graph-mode]").forEach((btn) => {
      const active = btn.dataset.graphMode === nextMode;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", String(active));
    });

    if (this.egoHopsEl) this.egoHopsEl.hidden = nextMode !== "ego";
    if (this.backboneFilterEl) this.backboneFilterEl.hidden = nextMode === "ego";
    if (this.timelineRulerEl) this.timelineRulerEl.hidden = nextMode !== "timeline";
    if (this.egoHeadersEl) this.egoHeadersEl.hidden = nextMode !== "ego";
    this._updateFiltersBadge();

    if (!this.graph) return;
    this._stopGraphMotion();

    if (nextMode === "constellation") {
      this.egoVisibleSet = null;
      this.egoLabeledSet = null;
      this._applyPositions(this.posConstellation);
    } else if (nextMode === "timeline") {
      this.egoVisibleSet = null;
      this.egoLabeledSet = null;
      this._applyPositions(this.posTimeline);
    } else if (nextMode === "ego") {
      if (!this.selectedNode) {
        const fallback = this.graph.hasNode("159") ? "159" : [...this.topHubIds][0];
        if (fallback) {
          this.selectedNode = fallback;
          this._renderNodeInspector(fallback);
        }
      }
      this._applyEgoLayout();
    }

    if (this.renderer) {
      this._resetCameraForMode(280);
      this.renderer.refresh();
    }
    if (nextMode === "constellation") this._startGraphMotion();
  }

  _resetCameraForMode(duration = 280) {
    if (!this.renderer) return;
    if (this.mode === "ego") {
      this.renderer.getCamera().animate({ x: 0.64, y: 0.5, ratio: 1.26 }, { duration });
    } else {
      this.renderer.getCamera().animatedReset({ duration });
    }
  }

  async activate() {
    if (!this.loaded && !this.loading) {
      await this.load();
    } else if (this.renderer) {
      this.renderer.resize();
      this.renderer.refresh();
    }
    if (this.pendingFocusNode != null && this.loaded) {
      const target = String(this.pendingFocusNode);
      this.pendingFocusNode = null;
      this.selectNode(target, true);
    }
    if (this.loaded) this._startGraphMotion();
  }

  deactivate() {
    this._stopGraphMotion();
  }

  focusNode(nodeId) {
    const key = String(nodeId);
    if (this.loaded && this.graph?.hasNode(key)) {
      this.selectNode(key, true);
    } else {
      this.pendingFocusNode = key;
    }
  }

  async load() {
    this.loading = true;
    this._showStatus("Carregando mapa de conexões e grupos de temas...");

    try {
      const [payload, atlas] = await Promise.all([
        apiFetch("/api/graph/layers"),
        apiFetch("/api/atlas").catch(() => null),
      ]);
      this.data = payload;
      this.atlasByNode.clear();
      if (atlas?.available && Array.isArray(atlas.points)) {
        for (const p of atlas.points) {
          const nid = p.graph_node_id ?? p.episode_number;
          if (nid != null) this.atlasByNode.set(String(nid), p);
        }
      }

      this._buildSigma(payload);
      this.loaded = true;

      const fmt = (n) => Number(n || 0).toLocaleString("pt-BR");
      this.summaryStatusText =
        `${fmt(payload.summary.nodes)} episódios · ${fmt(payload.summary.citations)} citações · ` +
        `${fmt(payload.summary.semantic_bridges)} temas irmãos · ${fmt(payload.summary.cocitations)} estudos em comum`;
      if (this.headerStatsEl) this.headerStatsEl.textContent = this.summaryStatusText;
      this._updateFiltersBadge();
      this._restoreSummaryStatus();
    } catch {
      this._showStatus(
        "Não foi possível carregar o mapa de conexões agora. Tente novamente em instantes.",
        true,
      );
      if (this.headerStatsEl) this.headerStatsEl.textContent = "Mapa temporariamente indisponível.";
      if (this.colorLegendEl) {
        this.colorLegendEl.hidden = true;
        this.colorLegendEl.innerHTML = "";
      }
    } finally {
      this.loading = false;
    }
  }

  _buildSigma(payload) {
    this._stopGraphMotion();
    if (this.renderer) {
      this.renderer.kill();
      this.renderer = null;
    }
    if (this.colorLegendEl) {
      this.colorLegendEl.hidden = true;
      this.colorLegendEl.innerHTML = "";
    }

    const graph = new Graph({ multi: true, type: "directed" });
    this.graph = graph;
    this.nodesById.clear();
    this.edgeMeta.clear();
    this.posConstellation.clear();
    this.posTimeline.clear();

    const nodes = payload.nodes || [];
    const n = Math.max(1, nodes.length);
    nodes.forEach((node, idx) => {
      const id = String(node.id);
      const atlasPt = this.atlasByNode.get(id);
      const enriched = {
        ...node,
        cluster_id: atlasPt?.cluster_id ?? null,
        cluster_label: atlasPt?.cluster_label ?? null,
      };
      this.nodesById.set(id, enriched);

      const angle = (2 * Math.PI * idx) / n;
      const radius = 24 + (idx % 9) * 3.2;
      const initX = atlasPt?.x != null ? Number(atlasPt.x) * 60 : Math.cos(angle) * radius;
      const initY = atlasPt?.y != null ? Number(atlasPt.y) * 60 : Math.sin(angle) * radius;

      graph.addNode(id, {
        label: shortCanvasLabel(node.id, node.title, 36, false),
        hoverLabel: shortCanvasLabel(node.id, node.title, 78, true),
        x: initX,
        y: initY,
        size: 3.4,
        color: this._baseNodeColor(enriched),
        year: node.year || 2021,
      });
    });

    // Layer 1: Citations
    let citCount = 0;
    const ec = edgeColors();
    for (const c of payload.citations || []) {
      const src = String(c.source_node);
      const tgt = String(c.target_node);
      if (!graph.hasNode(src) || !graph.hasNode(tgt) || src === tgt) continue;
      const key = `cit:${src}->${tgt}:${citCount++}`;
      const st = citationStatusInfo(c.status);
      graph.addEdgeWithKey(key, src, tgt, {
        layer: "citations",
        status: c.status,
        activeColor: c.status === "discovered_missing" ? ec.discovered : st.color,
        color: ec.restCitation,
        size: 0.75,
        type: "arrow",
      });
      this.edgeMeta.set(key, { layer: "citations", data: c });
    }

    // Layer 2: Uncited semantic bridges
    let brCount = 0;
    for (const b of payload.semantic_bridges || []) {
      const src = String(b.source_node);
      const tgt = String(b.target_node);
      if (!graph.hasNode(src) || !graph.hasNode(tgt) || src === tgt) continue;
      const key = `br:${src}<->${tgt}:${brCount++}`;
      graph.addEdgeWithKey(key, src, tgt, {
        layer: "semantic_bridges",
        activeColor: ec.bridge,
        color: ec.restBridge,
        size: 1.0,
        type: "line",
      });
      this.edgeMeta.set(key, { layer: "semantic_bridges", data: b });
    }

    // Layer 3: Co-citations (shared papers)
    let coCount = 0;
    for (const co of payload.cocitations || []) {
      const src = String(co.source_node);
      const tgt = String(co.target_node);
      if (!graph.hasNode(src) || !graph.hasNode(tgt) || src === tgt) continue;
      const key = `co:${src}<->${tgt}:${coCount++}`;
      graph.addEdgeWithKey(key, src, tgt, {
        layer: "cocitations",
        activeColor: ec.cocit,
        color: ec.restCocit,
        size: 1.0,
        type: "line",
      });
      this.edgeMeta.set(key, { layer: "cocitations", data: co });
    }

    this.countCitations.textContent = String(citCount);
    this.countBridges.textContent = String(brCount);
    this.countCocitations.textContent = String(coCount);

    // Compute degrees + citation-weighted node radii so top-cited pillar hubs clearly pop
    const ranked = [];
    let maxScore = 1;
    graph.forEachNode((id) => {
      const deg = graph.degree(id);
      const inDeg = graph.inDegree(id);
      const score = inDeg * 0.85 + deg * 0.15;
      maxScore = Math.max(maxScore, score);
      ranked.push({ id, deg, inDeg, score });
    });
    ranked.sort((a, b) => b.inDeg - a.inDeg || b.deg - a.deg);
    this.topHubIds = new Set(ranked.slice(0, 14).map((r) => r.id));
    this.top40Ids = new Set(ranked.slice(0, 40).map((r) => r.id));

    // Pick 1 iconic anchor label per topic cluster + top 4 global hubs for clean, spaced rest labels
    const restLabels = new Set(ranked.slice(0, 4).map((r) => r.id));
    const seenClusters = new Set();
    for (const r of ranked) {
      const cid = this.nodesById.get(r.id)?.cluster_id;
      if (cid != null && !seenClusters.has(cid)) {
        seenClusters.add(cid);
        restLabels.add(r.id);
      }
      if (restLabels.size >= 12) break;
    }
    this.restLabelIds = restLabels;

    const sizeMap = new Map();
    for (const { id, deg, inDeg, score } of ranked) {
      const t = Math.max(0, Math.min(1, score / maxScore));
      const sz = 2.2 + Math.pow(t, 1.15) * 11.8;
      graph.setNodeAttribute(id, "size", sz);
      graph.setNodeAttribute(id, "deg", deg);
      graph.setNodeAttribute(id, "inDeg", inDeg);
      sizeMap.set(id, sz);
    }

    // Layout 1: Constellation
    // When UMAP is available, expand cluster centroids outward + run pure anti-overlap repulsion
    // (ZERO spring pull so semantic islands stay crisp and never collapse into a hairball!).
    if (this.atlasByNode.size >= nodes.length * 0.5) {
      const rawPos = new Map();
      const clusterSums = new Map();
      let gx = 0;
      let gy = 0;
      let gCount = 0;

      graph.forEachNode((id, attrs) => {
        const x = Number(attrs.x || 0);
        const y = Number(attrs.y || 0);
        rawPos.set(id, { x, y });
        gx += x;
        gy += y;
        gCount++;
        const cid = this.nodesById.get(id)?.cluster_id ?? -1;
        if (!clusterSums.has(cid)) clusterSums.set(cid, { x: 0, y: 0, n: 0 });
        const acc = clusterSums.get(cid);
        acc.x += x;
        acc.y += y;
        acc.n += 1;
      });
      gx /= Math.max(1, gCount);
      gy /= Math.max(1, gCount);

      const centroids = new Map();
      for (const [cid, acc] of clusterSums.entries()) {
        centroids.set(cid, { x: acc.x / acc.n, y: acc.y / acc.n });
      }

      for (const [id, p] of rawPos.entries()) {
        const cid = this.nodesById.get(id)?.cluster_id ?? -1;
        const c = centroids.get(cid) || { x: gx, y: gy };
        // Pull cluster centers apart (1.55x) while keeping members tidy around each island (0.88x)
        const cx = gx + (c.x - gx) * 1.55;
        const cy = gy + (c.y - gy) * 1.55;
        const nx = cx + (p.x - c.x) * 0.88;
        const ny = cy + (p.y - c.y) * 0.88;
        this.posConstellation.set(id, { x: nx, y: ny });
      }

      separateOverlaps(this.posConstellation, sizeMap, { minPad: 3.0, iterations: 60, lockX: 0 });
      this._applyPositions(this.posConstellation);
    } else {
      // Fallback: High-repulsion ForceAtlas2 without strongGravityMode
      forceAtlas2.assign(graph, {
        iterations: 260,
        settings: {
          barnesHutOptimize: true,
          linLogMode: true,
          adjustSizes: true,
          outboundAttractionDistribution: true,
          strongGravityMode: false,
          gravity: 0.015,
          scalingRatio: 95,
          slowDown: 3,
        },
      });
      graph.forEachNode((id, attrs) => {
        this.posConstellation.set(id, { x: attrs.x, y: attrs.y });
      });
      separateOverlaps(this.posConstellation, sizeMap, { minPad: 3.0, iterations: 52, lockX: 0 });
      this._applyPositions(this.posConstellation);
    }

    // Layout 2: Year-banded timeline (one lane per year, packed into non-overlapping sub-columns)
    const byYear = new Map();
    graph.forEachNode((id) => {
      const year = Number(this.nodesById.get(id)?.year || 2021);
      if (!byYear.has(year)) byYear.set(year, []);
      byYear.get(year).push(id);
    });
    const yearsSorted = [...byYear.keys()].sort((a, b) => a - b);
    const cell = 10;
    const rowsTarget = 20;
    const laneGap = cell * 1.25;
    let cursorX = 0;
    const lanes = [];
    for (const year of yearsSorted) {
      const ids = byYear.get(year).sort((a, b) => Number(a) - Number(b));
      const cols = Math.max(1, Math.ceil(ids.length / rowsTarget));
      const rows = Math.ceil(ids.length / cols);
      lanes.push({ year, ids, cols, rows, startX: cursorX });
      cursorX += cols * cell + laneGap;
    }
    const totalWidth = Math.max(cell, cursorX - laneGap);
    const originX = -totalWidth / 2;
    for (const lane of lanes) {
      lane.ids.forEach((id, i) => {
        const col = Math.floor(i / lane.rows);
        const row = i % lane.rows;
        const xVal = originX + lane.startX + col * cell;
        const yVal = (row - (lane.rows - 1) / 2) * cell;
        this.posTimeline.set(id, { x: xVal, y: yVal });
      });
    }

    if (this.timelineRulerEl) {
      this.timelineRulerEl.innerHTML = Array.from({ length: 11 }, (_, i) => `<span>${2016 + i}</span>`).join("");
    }

    this.renderer = new Sigma(graph, this.container, {
      renderEdgeLabels: false,
      enableEdgeEvents: true,
      allowInvalidContainer: true,
      defaultEdgeType: "arrow",
      edgeProgramClasses: {
        arrow: EdgeArrowProgram,
        line: EdgeLineProgram,
      },
      labelColor: { color: isDarkTheme() ? "#f6f1e6" : "#141414" },
      labelFont: "DM Sans, sans-serif",
      labelSize: 11,
      labelWeight: "600",
      labelRenderedSizeThreshold: 6.2,
      labelDensity: 0.03,
      labelGridCellSize: 175,
      defaultDrawNodeHover: drawThemeNodeHover,
      zIndex: true,
      nodeReducer: (node, data) => this._nodeReducer(node, data),
      edgeReducer: (edge, data) => this._edgeReducer(edge, data),
    });
    this._renderColorLegend();

    // Instant Hover Focus + Context!
    this.renderer.on("enterNode", ({ node }) => {
      this.hoveredNode = node;
      this.container.style.cursor = "pointer";
      this.renderer.refresh();
    });
    this.renderer.on("leaveNode", () => {
      this.hoveredNode = null;
      this.container.style.cursor = "default";
      this.renderer.refresh();
    });
    this.renderer.on("clickNode", ({ node }) => {
      this.selectNode(node, false);
    });
    this.renderer.on("clickEdge", ({ edge }) => {
      this.selectEdge(edge);
    });
    this.renderer.on("clickStage", () => {
      if (this.mode === "ego") return;
      this.selectedNode = null;
      this.selectedEdge = null;
      this.renderer.refresh();
      this._renderEmptyInspector();
    });

    this._startGraphMotion();
    this._renderEmptyInspector();
  }

  _baseNodeColor(node) {
    const mode = this.colorModeEl?.value || "topic";
    if (mode === "year") return yearColor(node.year);
    if (node.cluster_id != null) return topicColor(node.cluster_id);
    return node.in_nodes_csv ? yearColor(node.year) : nodeColors().newEpisode;
  }

  _recolorNodes() {
    if (!this.graph) return;
    this.graph.forEachNode((id) => {
      const node = this.nodesById.get(id);
      if (node) this.graph.setNodeAttribute(id, "color", this._baseNodeColor(node));
    });
  }

  _applyPositions(posMap) {
    if (!this.graph) return;
    this.graph.forEachNode((id) => {
      const p = posMap.get(id);
      if (p) {
        this.graph.setNodeAttribute(id, "x", p.x);
        this.graph.setNodeAttribute(id, "y", p.y);
      }
    });
  }

  _applyEgoLayout() {
    if (!this.graph || !this.selectedNode) return;
    const center = this.selectedNode;
    const maxHops = Number(this.egoHopsEl?.value || 1);

    const outSet = new Set();
    const inSet = new Set();
    const semanticSet = new Set();
    const hop1 = new Set([center]);

    this.graph.forEachEdge(center, (edge, attrs, src, tgt) => {
      if (!this._isEdgeLayerVisible(attrs)) return;
      const other = src === center ? tgt : src;
      hop1.add(other);
      if (attrs.layer === "citations") {
        if (src === center) outSet.add(other);
        else inSet.add(other);
      } else {
        semanticSet.add(other);
      }
    });

    const visible = new Set(hop1);
    const hop2 = new Set();
    if (maxHops >= 2) {
      for (const n1 of hop1) {
        if (n1 === center) continue;
        this.graph.forEachEdge(n1, (edge, attrs, src, tgt) => {
          if (!this._isEdgeLayerVisible(attrs)) return;
          const other = src === n1 ? tgt : src;
          if (!visible.has(other)) {
            visible.add(other);
            hop2.add(other);
          }
        });
      }
    }
    this.egoVisibleSet = visible;

    // Move all hidden nodes to (0, 0) so Sigma's bounding box frames ONLY the Ego subgraph!
    this.graph.forEachNode((id) => {
      if (!visible.has(id)) {
        this.graph.setNodeAttribute(id, "x", 0);
        this.graph.setNodeAttribute(id, "y", 0);
      }
    });

    // Clean 3-column flow layout:
    // Left column (x = -56): Citado por (<-)   |   Center (x = -4): Foco   |   Right column (x = +38): Citou (->)
    // Right-aligned Sigma labels have wide horizontal lanes with ZERO text collisions!
    this.graph.setNodeAttribute(center, "x", -4);
    this.graph.setNodeAttribute(center, "y", 0);

    const sortByYear = (ids) =>
      [...ids].sort((a, b) => {
        const ya = Number(this.nodesById.get(a)?.year || 2021);
        const yb = Number(this.nodesById.get(b)?.year || 2021);
        return ya - yb || Number(a) - Number(b);
      });

    const pureOut = sortByYear(outSet);
    const pureIn = sortByYear([...inSet].filter((id) => !outSet.has(id)));
    const pureSem = sortByYear([...semanticSet].filter((id) => !outSet.has(id) && !inSet.has(id)));

    const placeColumn = (arr, xPos, ySpan = 64) => {
      const count = arr.length;
      if (count === 0) return;
      const step = count === 1 ? 0 : ySpan / (count - 1);
      arr.forEach((id, i) => {
        const y = count === 1 ? 0 : ySpan / 2 - i * step;
        // Slight horizontal curve so edges fan elegantly
        const curve = count > 2 ? Math.sin((i / (count - 1)) * Math.PI) * 3.5 : 0;
        const x = xPos < 0 ? xPos - curve : xPos + curve;
        this.graph.setNodeAttribute(id, "x", x);
        this.graph.setNodeAttribute(id, "y", y);
      });
    };

    placeColumn(pureIn, -58, Math.min(72, Math.max(24, pureIn.length * 5.2)));
    placeColumn(pureOut, 26, Math.min(72, Math.max(24, pureOut.length * 5.2)));

    // Place semantic bridges / co-citations cleanly along bottom row
    if (pureSem.length > 0) {
      const spanX = Math.min(72, Math.max(18, pureSem.length * 16));
      pureSem.forEach((id, i) => {
        const x = pureSem.length === 1 ? -4 : -spanX / 2 + (i / (pureSem.length - 1)) * spanX;
        this.graph.setNodeAttribute(id, "x", x);
        this.graph.setNodeAttribute(id, "y", -44);
      });
    }

    // Place optional 2-hop nodes neatly along outer wings
    const hop2Arr = [...hop2].slice(0, 36);
    const leftHop2 = hop2Arr.filter((_, i) => i % 2 === 0);
    const rightHop2 = hop2Arr.filter((_, i) => i % 2 === 1);
    placeColumn(leftHop2, -90, 82);
    placeColumn(rightHop2, 72, 82);

    // Label budget in Ego mode: center + up to 16 well-spaced 1-hop neighbors so zero text overlaps
    const labeled = new Set([center]);
    const pickSpaced = (arr, maxKeep) => {
      if (arr.length <= maxKeep) {
        arr.forEach((id) => labeled.add(id));
        return;
      }
      const stride = (arr.length - 1) / (maxKeep - 1);
      for (let k = 0; k < maxKeep; k++) {
        labeled.add(arr[Math.round(k * stride)]);
      }
    };
    pickSpaced(pureIn, 11);
    pickSpaced(pureOut, 11);
    pickSpaced(pureSem, 4);
    this.egoLabeledSet = labeled;
  }

  _isNodeInBackbone(nodeId) {
    if (this.mode === "ego") {
      return !this.egoVisibleSet || this.egoVisibleSet.has(nodeId);
    }
    const mode = this.backboneFilterEl?.value || "all";
    if (mode === "all") return true;
    if (nodeId === this.selectedNode || nodeId === this.hoveredNode) return true;
    if (mode === "top40") return this.top40Ids.has(nodeId);
    if (mode === "hubs5") return (this.graph.getNodeAttribute(nodeId, "deg") || 0) >= 5;
    return true;
  }

  _isEdgeLayerVisible(edgeData) {
    if (edgeData.layer === "citations") {
      if (!this.toggleCitations?.checked) return false;
      const filter = this.auditFilterEl?.value || "all";
      if (filter === "verified") {
        return ["verified_both", "verified_audio_only", "verified_notes_only"].includes(edgeData.status);
      }
      if (filter === "discovered") return edgeData.status === "discovered_missing";
      if (filter === "unverified") return edgeData.status === "unverified";
      return true;
    }
    if (edgeData.layer === "semantic_bridges") return Boolean(this.toggleBridges?.checked);
    if (edgeData.layer === "cocitations") return Boolean(this.toggleCocitations?.checked);
    return true;
  }

  _activeFocusNode() {
    return this.hoveredNode || this.selectedNode;
  }

  _nodeReducer(node, data) {
    const nc = nodeColors();
    const res = { ...data };

    // Ego mode hides every non-neighborhood node completely
    if (this.mode === "ego" && this.egoVisibleSet && !this.egoVisibleSet.has(node)) {
      res.hidden = true;
      return res;
    }

    const inBackbone = this._isNodeInBackbone(node);
    const focusNode = this._activeFocusNode();

    if (this.selectedEdge) {
      const [src, tgt] = this.graph.extremities(this.selectedEdge);
      if (node === src || node === tgt) {
        res.color = nc.selected;
        res.size = Math.max(data.size || 5, 9);
        res.zIndex = 3;
        res.forceLabel = true;
      } else {
        res.color = nc.dimmed;
        res.size = 2.0;
        res.label = null;
      }
      return res;
    }

    if (focusNode) {
      if (node === focusNode) {
        res.color = node === this.selectedNode ? nc.selected : nc.hovered;
        res.size = Math.max((data.size || 5) * 1.25, 11.0);
        res.zIndex = 3;
        res.forceLabel = true;
      } else if (this._isVisibleNeighbor(focusNode, node)) {
        res.zIndex = 2;
        res.size = Math.max(data.size || 4, 5.2);
        if (this.mode === "ego") {
          res.forceLabel = Boolean(this.egoLabeledSet?.has(node));
        } else {
          res.forceLabel = this.graph.degree(focusNode) <= 10;
        }
      } else if (this.mode === "ego") {
        res.zIndex = 1;
        res.size = Math.min(data.size || 4, 4.2);
        res.forceLabel = false;
      } else {
        res.color = nc.dimmed;
        res.size = 2.0;
        res.label = null;
      }
      return res;
    }

    if (!inBackbone) {
      res.color = nc.nonBackbone;
      res.size = 1.8;
      res.label = null;
      return res;
    }

    // Keep year columns tidy in Timeline mode while Constellation shows the full hierarchy
    if (this.mode === "timeline") {
      res.size = 2.2 + Math.max(0, (res.size || 2.2) - 2.2) * 0.68;
    }

    // At rest: only curated anchor hubs keep labels so canvas stays ultra-clean
    if (this.restLabelIds.has(node)) {
      res.zIndex = 1;
    } else {
      res.label = null;
    }
    return res;
  }

  _isVisibleNeighbor(a, b) {
    let connected = false;
    this.graph.forEachEdge(a, b, (edge, attrs) => {
      if (!connected && this._isEdgeLayerVisible(attrs)) connected = true;
    });
    return connected;
  }

  _edgeReducer(edge, data) {
    const ec = edgeColors();
    const res = { ...data };
    if (!this._isEdgeLayerVisible(data)) {
      res.hidden = true;
      return res;
    }

    const [src, tgt] = this.graph.extremities(edge);
    if (this.mode === "ego" && this.egoVisibleSet) {
      if (!this.egoVisibleSet.has(src) || !this.egoVisibleSet.has(tgt)) {
        res.hidden = true;
        return res;
      }
    }

    if (this.selectedEdge) {
      if (edge !== this.selectedEdge) {
        res.hidden = true;
      } else {
        res.color = data.activeColor || ec.outCitation;
        res.size = 2.8;
      }
      return res;
    }

    const focusNode = this._activeFocusNode();
    if (focusNode) {
      if (src !== focusNode && tgt !== focusNode) {
        res.hidden = this.mode !== "ego";
        res.color = ec.egoSecondary;
        res.size = 0.55;
      } else {
        if (data.layer === "citations") {
          if (data.status === "discovered_missing") res.color = ec.discovered;
          else res.color = src === focusNode ? ec.outCitation : ec.inCitation;
        } else {
          res.color = data.activeColor;
        }
        res.size = 2.0;
      }
      return res;
    }

    // At rest: hide edges touching non-backbone nodes
    if (!this._isNodeInBackbone(src) || !this._isNodeInBackbone(tgt)) {
      res.hidden = true;
      return res;
    }

    // At rest on Constellation / Timeline: hide dense citation web unless user toggles "Teia em repouso"
    // Semantic bridges (58) and co-citations (15) remain subtly visible in theme-blended hex!
    if (data.layer === "citations") {
      if (!this.toggleBgEdges?.checked) {
        res.hidden = true;
        return res;
      }
      res.color = data.status === "discovered_missing" ? ec.restDiscovered : ec.restCitation;
      res.size = data.status === "discovered_missing" ? 0.8 : 0.55;
    } else if (data.layer === "semantic_bridges") {
      res.color = ec.restBridge;
      res.size = 0.9;
    } else if (data.layer === "cocitations") {
      res.color = ec.restCocit;
      res.size = 1.0;
    }
    return res;
  }

  selectNode(nodeId, panToNode = false) {
    const id = String(nodeId);
    if (!this.graph?.hasNode(id)) return;
    this.selectedNode = id;
    this.selectedEdge = null;
    if (this.mode === "ego") {
      this._applyEgoLayout();
      this._resetCameraForMode(260);
    } else if (panToNode) {
      const pos = this.renderer.getNodeDisplayData(id);
      if (pos) {
        this.renderer.getCamera().animate({ x: pos.x, y: pos.y, ratio: 0.34 }, { duration: 360 });
      }
    }
    this.renderer.refresh();
    this._renderNodeInspector(id);
  }

  selectEdge(edgeKey) {
    const meta = this.edgeMeta.get(edgeKey);
    if (!meta) return;
    this.selectedEdge = edgeKey;
    this.selectedNode = null;
    this.renderer.refresh();
    this._renderEdgeInspector(meta);
  }

  _renderEmptyInspector() {
    const origUrl = graphUrl();
    this.inspectorEl.innerHTML = `
      <div class="inspector-empty">
        <h3>Mapa de Conexões · 3 Modos</h3>
        <p><strong>Passe o mouse</strong> sobre qualquer episódio para iluminar instantaneamente quem ele citou (azul) e quem o citou depois (âmbar).</p>
        <p>Use <strong>Linha do Tempo</strong> para acompanhar 2016–2026 ou <strong>Foco no Episódio</strong> para ver apenas um episódio e suas conexões diretas.</p>
        <div class="legend-list">
          <div class="legend-row"><span class="swatch swatch-solid"></span><span><strong>Citações entre episódios</strong> (citou → azul · citado por ← âmbar)</span></div>
          <div class="legend-row"><span class="swatch swatch-dashed"></span><span><strong>Temas irmãos</strong> (roxo — assuntos parecidos sem citação direta)</span></div>
          <div class="legend-row"><span class="swatch swatch-dotted"></span><span><strong>Mesmo estudo citado</strong> (turquesa — citam a mesma fonte)</span></div>
        </div>
        <div class="card-actions" style="margin-top:0.85rem">
          <button type="button" id="inspFocusClassicBtn" class="btn btn-primary btn-sm">Explorar #159 em foco</button>
          <a href="${origUrl}" class="btn btn-secondary btn-sm">Mapa original ↗</a>
        </div>
      </div>
    `;
    this.inspectorEl.querySelector("#inspFocusClassicBtn")?.addEventListener("click", () => {
      const target = this.graph?.hasNode("159") ? "159" : [...this.topHubIds][0];
      if (target) {
        this.selectedNode = target;
        this.setMode("ego");
        this._renderNodeInspector(target);
      }
    });
  }

  _renderNodeInspector(nodeId) {
    const node = this.nodesById.get(nodeId);
    if (!node) return;

    const citations = [];
    const bridges = [];
    const cocits = [];

    this.graph.forEachEdge(nodeId, (edgeKey) => {
      const meta = this.edgeMeta.get(edgeKey);
      if (!meta) return;
      if (meta.layer === "citations") citations.push(meta.data);
      else if (meta.layer === "semantic_bridges") bridges.push(meta.data);
      else if (meta.layer === "cocitations") cocits.push(meta.data);
    });

    this.inspectorEl.innerHTML = "";
    const head = document.createElement("div");
    head.className = "inspector-head";
    const covHtml = coverImgHtml(node.file_id || node.id, node.title, "md");
    head.innerHTML = `
      <div class="ep-entry-row ep-entry-row-compact">
        ${covHtml}
        <div class="ep-entry-body">
          <div class="card-meta">
            <span class="badge badge-passage">Episódio #${node.id}</span>
            ${node.year ? `<span class="badge">${node.year}</span>` : ""}
            ${node.cluster_label ? `<span class="badge">${escapeHtml(node.cluster_label)}</span>` : ""}
            ${!node.in_nodes_csv ? `<span class="badge badge-status-discovered">Episódio recente</span>` : ""}
          </div>
          <h3>${escapeHtml(node.title)}</h3>
        </div>
      </div>
    `;

    const actions = document.createElement("div");
    actions.className = "card-actions";
    const egoBtn = document.createElement("button");
    egoBtn.type = "button";
    egoBtn.className = "btn btn-primary btn-xs";
    egoBtn.textContent = this.mode === "ego" ? "Ver mapa completo" : "Focar neste episódio";
    egoBtn.addEventListener("click", () => {
      this.setMode(this.mode === "ego" ? "constellation" : "ego");
      this._renderNodeInspector(nodeId);
    });
    actions.appendChild(egoBtn);

    if (node.media_url) {
      const playBtn = document.createElement("button");
      playBtn.type = "button";
      playBtn.className = "btn btn-secondary btn-xs";
      playBtn.innerHTML = `${ICON_PLAY} Ouvir`;
      playBtn.addEventListener("click", () => {
        this.player.playClip({
          title: node.full_title,
          episodeNumber: node.id,
          startSec: 0,
          mediaUrl: node.media_url,
        });
      });
      actions.appendChild(playBtn);
    }

    const drawerBtn = document.createElement("button");
    drawerBtn.type = "button";
    drawerBtn.className = "btn btn-secondary btn-xs";
    drawerBtn.textContent = "Abrir episódio";
    drawerBtn.addEventListener("click", () => this.overlays.openEpisode(node.file_id));
    actions.appendChild(drawerBtn);

    head.appendChild(actions);
    this.inspectorEl.appendChild(head);

    // Citations list
    const citSec = document.createElement("div");
    citSec.className = "inspector-section";
    citSec.innerHTML = `<h4>Citações (${citations.length})</h4>`;
    if (citations.length === 0) {
      citSec.innerHTML += `<p class="muted-sm">Sem citações registradas para este episódio.</p>`;
    } else {
      for (const c of citations.slice(0, 15)) {
        const st = citationStatusInfo(c.status);
        const isOut = String(c.source_node) === nodeId;
        const other = isOut ? c.target_node : c.source_node;
        const otherObj = this.nodesById.get(String(other));
        const row = document.createElement("div");
        row.className = "inspector-item";
        row.innerHTML = `
          <div class="drawer-item-head">
            <button type="button" class="link-btn" data-jump="${other}">${isOut ? "→" : "←"} #${other} ${escapeHtml(otherObj?.title || "")}</button>
            <span class="badge badge-status-${st.tone}">${escapeHtml(st.label)}</span>
          </div>
        `;
        row.querySelector("[data-jump]")?.addEventListener("click", () => this.selectNode(String(other), true));
        if (c.audio_evidence?.length) {
          const ev = c.audio_evidence[0];
          const p = document.createElement("p");
          p.className = "mini-excerpt";
          p.textContent = ev.excerpt || "";
          row.appendChild(p);
          if (ev.media_url) {
            const b = document.createElement("button");
            b.type = "button";
            b.className = "btn btn-primary btn-xs";
            b.innerHTML = `${ICON_PLAY} Ouvir trecho (${formatTime(ev.start_sec)})`;
            b.addEventListener("click", () => {
              this.player.playClip({
                title: `Citação #${c.source_node} → #${c.target_node}`,
                episodeNumber: c.source_node,
                startSec: ev.start_sec,
                endSec: ev.end_sec,
                mediaUrl: ev.media_url,
                speaker: ev.speaker,
                provenance: "Citação no áudio",
              });
            });
            row.appendChild(b);
          }
        }
        citSec.appendChild(row);
      }
    }
    this.inspectorEl.appendChild(citSec);

    // Uncited semantic bridges
    const brSec = document.createElement("div");
    brSec.className = "inspector-section";
    brSec.innerHTML = `<h4>Temas irmãos (sem citação) (${bridges.length})</h4>`;
    if (bridges.length === 0) {
      brSec.innerHTML += `<p class="muted-sm">Nenhum episódio irmão destacado para este episódio.</p>`;
    } else {
      for (const b of bridges.slice(0, 8)) {
        const isA = String(b.source_node) === nodeId;
        const other = isA ? b.target_node : b.source_node;
        const otherTitle = isA ? b.title_b : b.title_a;
        const row = document.createElement("div");
        row.className = "inspector-item bridge-accent";
        row.innerHTML = `
          <div class="drawer-item-head">
            <button type="button" class="link-btn" data-jump="${other}">#${other} ${escapeHtml(otherTitle)}</button>
            <span class="badge badge-bridge">${Math.round(Number(b.combined_score || 0) * 100)}% afinidade</span>
          </div>
        `;
        row.querySelector("[data-jump]")?.addEventListener("click", () => this.selectNode(String(other), true));
        const br0 = b.bridges?.[0];
        if (br0) {
          const cmp = document.createElement("div");
          cmp.className = "bridge-compare";
          cmp.innerHTML = `
            <div class="bridge-side">
              <div class="muted-xs">#${b.ep_a} · ${formatTime(br0.passage_a?.start_sec)}</div>
              <p class="mini-excerpt">${escapeHtml(br0.passage_a?.excerpt || "")}</p>
            </div>
            <div class="bridge-side">
              <div class="muted-xs">#${b.ep_b} · ${formatTime(br0.passage_b?.start_sec)}</div>
              <p class="mini-excerpt">${escapeHtml(br0.passage_b?.excerpt || "")}</p>
            </div>
          `;
          row.appendChild(cmp);
        }
        brSec.appendChild(row);
      }
    }
    this.inspectorEl.appendChild(brSec);

    // Co-citations
    const coSec = document.createElement("div");
    coSec.className = "inspector-section";
    coSec.innerHTML = `<h4>Mesmo estudo citado (${cocits.length})</h4>`;
    if (cocits.length === 0) {
      coSec.innerHTML += `<p class="muted-sm">Nenhum outro episódio cita exatamente a mesma fonte.</p>`;
    } else {
      for (const co of cocits.slice(0, 8)) {
        const other = String(co.source_node) === nodeId ? co.target_node : co.source_node;
        const otherObj = this.nodesById.get(String(other));
        const row = document.createElement("div");
        row.className = "inspector-item cocit-accent";
        row.innerHTML = `
          <div class="drawer-item-head">
            <button type="button" class="link-btn" data-jump="${other}">#${other} ${escapeHtml(otherObj?.title || "")}</button>
            <span class="badge badge-ref">${co.shared_count} artigo(s)</span>
          </div>
        `;
        row.querySelector("[data-jump]")?.addEventListener("click", () => this.selectNode(String(other), true));
        for (const w of (co.shared_works || []).slice(0, 2)) {
          const wBtn = document.createElement("button");
          wBtn.type = "button";
          wBtn.className = "link-btn work-mini-link";
          wBtn.innerHTML = `${ICON_DOC} ${escapeHtml(w.display_text || w.canonical_key)}`;
          wBtn.addEventListener("click", () => this.overlays.openWork(w.canonical_key, w.display_text));
          row.appendChild(wBtn);
        }
        coSec.appendChild(row);
      }
    }
    this.inspectorEl.appendChild(coSec);
  }

  _renderEdgeInspector(meta) {
    this.inspectorEl.innerHTML = "";
    const box = document.createElement("div");
    box.className = "inspector-section";

    if (meta.layer === "citations") {
      const c = meta.data;
      const st = citationStatusInfo(c.status);
      const covA = coverImgHtml(c.source_node, `#${c.source_node}`, "sm");
      const covB = coverImgHtml(c.target_node, `#${c.target_node}`, "sm");
      box.innerHTML = `
        <div class="card-meta">
          <span class="badge badge-status-${st.tone}">${escapeHtml(st.label)}</span>
          <span class="badge">Citação #${c.source_node} → #${c.target_node}</span>
        </div>
        ${covA && covB ? `<div class="cover-pair" style="margin:0.55rem 0">${covA}<span class="cover-pair-sep" aria-hidden="true">→</span>${covB}</div>` : ""}
        <h3>#${c.source_node} citou #${c.target_node}</h3>
      `;
      if (c.audio_evidence?.length) {
        const ev = c.audio_evidence[0];
        box.innerHTML += `<p class="mini-excerpt">“${escapeHtml(ev.excerpt || "")}”</p>`;
        if (ev.media_url) {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "btn btn-primary btn-sm";
          btn.innerHTML = `${ICON_PLAY} Ouvir trecho no áudio (${formatTime(ev.start_sec)})`;
          btn.addEventListener("click", () => {
            this.player.playClip({
              title: `Citação #${c.source_node} → #${c.target_node}`,
              episodeNumber: c.source_node,
              startSec: ev.start_sec,
              endSec: ev.end_sec,
              mediaUrl: ev.media_url,
              speaker: ev.speaker,
              provenance: "Citação no áudio",
            });
          });
          box.appendChild(btn);
        }
      } else if (c.note_evidence?.length) {
        box.innerHTML += `<p class="mini-excerpt">Nota oficial: ${escapeHtml(c.note_evidence[0])}</p>`;
      }
    } else if (meta.layer === "semantic_bridges") {
      const b = meta.data;
      const covA = coverImgHtml(b.ep_a, b.title_a, "sm");
      const covB = coverImgHtml(b.ep_b, b.title_b, "sm");
      box.innerHTML = `
        <div class="card-meta">
          <span class="badge badge-bridge">Temas irmãos · ${Math.round(Number(b.combined_score || 0) * 100)}% afinidade</span>
        </div>
        ${covA && covB ? `<div class="cover-pair" style="margin:0.55rem 0">${covA}<span class="cover-pair-sep" aria-hidden="true">×</span>${covB}</div>` : ""}
        <h3>#${b.ep_a} × #${b.ep_b}</h3>
        <p class="muted-sm">${escapeHtml(b.title_a)} ↔ ${escapeHtml(b.title_b)}</p>
      `;
      for (const br of (b.bridges || []).slice(0, 2)) {
        const cmp = document.createElement("div");
        cmp.className = "bridge-compare";
        cmp.innerHTML = `
          <div class="bridge-side">
            <div class="muted-xs">#${b.ep_a} · ${formatTime(br.passage_a?.start_sec)}</div>
            <p class="mini-excerpt">${escapeHtml(br.passage_a?.excerpt || "")}</p>
          </div>
          <div class="bridge-side">
            <div class="muted-xs">#${b.ep_b} · ${formatTime(br.passage_b?.start_sec)}</div>
            <p class="mini-excerpt">${escapeHtml(br.passage_b?.excerpt || "")}</p>
          </div>
        `;
        box.appendChild(cmp);
      }
    } else if (meta.layer === "cocitations") {
      const co = meta.data;
      const covA = coverImgHtml(co.source_node, `#${co.source_node}`, "sm");
      const covB = coverImgHtml(co.target_node, `#${co.target_node}`, "sm");
      box.innerHTML = `
        <div class="card-meta"><span class="badge badge-ref">Mesmo estudo citado · ${co.shared_count} artigo(s) em comum</span></div>
        ${covA && covB ? `<div class="cover-pair" style="margin:0.55rem 0">${covA}<span class="cover-pair-sep" aria-hidden="true">×</span>${covB}</div>` : ""}
        <h3>#${co.source_node} × #${co.target_node}</h3>
      `;
      for (const w of co.shared_works || []) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "link-btn work-mini-link";
        btn.innerHTML = `${ICON_DOC} ${escapeHtml(w.display_text || w.canonical_key)}`;
        btn.addEventListener("click", () => this.overlays.openWork(w.canonical_key, w.display_text));
        box.appendChild(btn);
      }
    }

    this.inspectorEl.appendChild(box);
  }
}
