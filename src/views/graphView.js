import Graph from "graphology";
import Sigma from "sigma";
import { EdgeArrowProgram, EdgeLineProgram } from "sigma/rendering";
import forceAtlas2 from "graphology-layout-forceatlas2";
import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY } from "d3-force";

import { coverImgHtml } from "../covers.js";
import { ICON_DOC, ICON_PLAY, apiFetch, citationStatusInfo, escapeHtml, formatTime, graphUrl } from "../utils.js";

// Accessible high-contrast dark-canvas palette (Zine Sumi Ink #0F1115)
// IMPORTANT: Sigma v3 WebGL shaders require opaque hex colors pre-blended onto #0F1115
// (rgba() alpha values render bright/opaque in default EdgeArrow/NodeCircle shaders).
const CLUSTER_PALETTE = [
  "#60a5fa", "#34d399", "#fbbf24", "#c084fc", "#f87171",
  "#2dd4bf", "#a3e635", "#fb923c", "#e879f9", "#38bdf8",
  "#facc15", "#818cf8",
];

const YEAR_PALETTE = {
  2016: "#94a3b8",
  2017: "#7dd3fc",
  2018: "#60a5fa",
  2019: "#818cf8",
  2020: "#a78bfa",
  2021: "#c084fc",
  2022: "#34d399",
  2023: "#2dd4bf",
  2024: "#facc15",
  2025: "#fb923c",
  2026: "#f87171",
};

const NODE_COLORS = {
  default: "#60a5fa",
  selected: "#e11d48",
  hovered: "#d9f99d",
  dimmed: "#1b2029",
  nonBackbone: "#1f2633",
  newEpisode: "#fbbf24",
};

const EDGE_COLORS = {
  restCitation: "#242e40",
  restDiscovered: "#18473c",
  restBridge: "#5b328a",
  restCocit: "#185954",
  egoSecondary: "#232c3d",
  outCitation: "#60a5fa",
  inCitation: "#fbbf24",
  discovered: "#34d399",
  bridge: "#c084fc",
  cocit: "#2dd4bf",
};

// Node motion is driven by d3-force: link attraction + many-body repulsion +
// collision, anchored weakly to the existing semantic layout via forceX/forceY.

function topicColor(clusterId) {
  if (clusterId == null || Number(clusterId) < 0) return "#94a3b8";
  return CLUSTER_PALETTE[Math.abs(Number(clusterId)) % CLUSTER_PALETTE.length];
}

function yearColor(year) {
  return YEAR_PALETTE[Number(year)] || "#94a3b8";
}

function shortCanvasLabel(id, rawTitle, maxLen = 24) {
  const clean = String(rawTitle || "")
    .replace(/^Naruhodo\s*#?\d+\s*[-–—:]\s*/i, "")
    .replace(/\s+/g, " ")
    .trim();
  const clipped = clean.length > maxLen ? `${clean.slice(0, maxLen - 1).trimEnd()}…` : clean;
  return `#${id} · ${clipped}`;
}

/**
 * Custom dark-canvas hover pill renderer for Sigma v3.
 * Replaces Sigma's default white (#FFF) hover box so light cream labels always have high contrast.
 */
function drawDarkNodeHover(context, data, settings) {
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
    const rx = data.x + radius - 2;
    const ry = data.y - boxH / 2;

    context.shadowOffsetX = 0;
    context.shadowOffsetY = 2;
    context.shadowBlur = 10;
    context.shadowColor = "rgba(0, 0, 0, 0.72)";

    context.fillStyle = "#181c24";
    context.strokeStyle = "#475166";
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
    context.fillStyle = "#0f1115";
    context.fill();
    context.lineWidth = 2;
    context.strokeStyle = "#f6f1e6";
    context.stroke();

    context.beginPath();
    context.arc(data.x, data.y, Math.max(3, data.size || 5), 0, Math.PI * 2);
    context.fillStyle = data.color || "#d9f99d";
    context.fill();

    // High-contrast light label on dark pill
    context.fillStyle = "#f6f1e6";
    context.textBaseline = "middle";
    context.fillText(text, rx + padX, data.y + 0.5);
  } else {
    context.beginPath();
    context.arc(data.x, data.y, radius, 0, Math.PI * 2);
    context.fillStyle = data.color || "#d9f99d";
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
    rs[i] = (sizeMap.get(ids[i]) || 3.5) * 0.42 + minPad;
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
  }

  _stopGraphMotion() {
    if (this.motionSimulation) {
      this.motionSimulation.stop();
      this.motionSimulation = null;
    }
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
          .radius((d) => d.size * 0.42 + 3.2)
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
    const refresh = () => {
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
      this._recolorNodes();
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
      this._renderEmptyInspector();
    });

    const doSearch = () => {
      const q = (this.searchInput?.value || "").trim().toLowerCase();
      if (!q || !this.graph) return;
      const numMatch = q.replace(/^#/, "");
      if (this.graph.hasNode(numMatch)) {
        this.selectNode(numMatch, true);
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
      }
    };

    this.searchBtn?.addEventListener("click", doSearch);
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
    this.statusEl.textContent = "Carregando mapa de conexões e grupos de temas...";
    this.statusEl.hidden = false;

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

      this.statusEl.textContent =
        `${payload.summary.nodes} episódios · ${payload.summary.citations} citações entre episódios · ` +
        `${payload.summary.semantic_bridges} conexões por afinidade · ` +
        `${payload.summary.cocitations} pares com o mesmo estudo. Passe o mouse para iluminar conexões ou alterne entre Constelação, Linha do Tempo e Foco no Episódio.`;
    } catch (err) {
      this.statusEl.textContent = `Não foi possível carregar o mapa de conexões (${err.message}).`;
      this.statusEl.classList.add("error");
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
        label: shortCanvasLabel(node.id, node.title, 24),
        hoverLabel: shortCanvasLabel(node.id, node.title, 48),
        x: initX,
        y: initY,
        size: 3.4,
        color: this._baseNodeColor(enriched),
        year: node.year || 2021,
      });
    });

    // Layer 1: Citations
    let citCount = 0;
    for (const c of payload.citations || []) {
      const src = String(c.source_node);
      const tgt = String(c.target_node);
      if (!graph.hasNode(src) || !graph.hasNode(tgt) || src === tgt) continue;
      const key = `cit:${src}->${tgt}:${citCount++}`;
      const st = citationStatusInfo(c.status);
      graph.addEdgeWithKey(key, src, tgt, {
        layer: "citations",
        status: c.status,
        activeColor: c.status === "discovered_missing" ? EDGE_COLORS.discovered : st.color,
        color: EDGE_COLORS.restCitation,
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
        activeColor: EDGE_COLORS.bridge,
        color: EDGE_COLORS.restBridge,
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
        activeColor: EDGE_COLORS.cocit,
        color: EDGE_COLORS.restCocit,
        size: 1.0,
        type: "line",
      });
      this.edgeMeta.set(key, { layer: "cocitations", data: co });
    }

    this.countCitations.textContent = String(citCount);
    this.countBridges.textContent = String(brCount);
    this.countCocitations.textContent = String(coCount);

    // Compute degrees + top hubs + sleeker node radii (half the old size for breathing room!)
    const ranked = [];
    let maxDeg = 1;
    graph.forEachNode((id) => {
      const deg = graph.degree(id);
      const inDeg = graph.inDegree(id);
      maxDeg = Math.max(maxDeg, deg);
      ranked.push({ id, deg, inDeg });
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
    for (const { id, deg } of ranked) {
      const sz = 2.4 + Math.sqrt(deg / maxDeg) * 5.6;
      graph.setNodeAttribute(id, "size", sz);
      graph.setNodeAttribute(id, "deg", deg);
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

      separateOverlaps(this.posConstellation, sizeMap, { minPad: 2.8, iterations: 52, lockX: 0 });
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
      separateOverlaps(this.posConstellation, sizeMap, { minPad: 2.8, iterations: 44, lockX: 0 });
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
      labelColor: { color: "#f6f1e6" },
      labelFont: "DM Sans, sans-serif",
      labelSize: 11,
      labelWeight: "600",
      labelRenderedSizeThreshold: 6.2,
      labelDensity: 0.03,
      labelGridCellSize: 155,
      defaultDrawNodeHover: drawDarkNodeHover,
      zIndex: true,
      nodeReducer: (node, data) => this._nodeReducer(node, data),
      edgeReducer: (edge, data) => this._edgeReducer(edge, data),
    });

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
    return node.in_nodes_csv ? yearColor(node.year) : NODE_COLORS.newEpisode;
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
        res.color = NODE_COLORS.selected;
        res.size = Math.max(data.size || 5, 9);
        res.zIndex = 3;
        res.forceLabel = true;
      } else {
        res.color = NODE_COLORS.dimmed;
        res.size = 2.0;
        res.label = null;
      }
      return res;
    }

    if (focusNode) {
      if (node === focusNode) {
        res.color = node === this.selectedNode ? NODE_COLORS.selected : NODE_COLORS.hovered;
        res.size = Math.max((data.size || 5) * 1.45, 10.5);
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
        res.color = NODE_COLORS.dimmed;
        res.size = 2.0;
        res.label = null;
      }
      return res;
    }

    if (!inBackbone) {
      res.color = NODE_COLORS.nonBackbone;
      res.size = 1.8;
      res.label = null;
      return res;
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
        res.color = data.activeColor || EDGE_COLORS.outCitation;
        res.size = 2.8;
      }
      return res;
    }

    const focusNode = this._activeFocusNode();
    if (focusNode) {
      if (src !== focusNode && tgt !== focusNode) {
        res.hidden = this.mode !== "ego";
        res.color = EDGE_COLORS.egoSecondary;
        res.size = 0.55;
      } else {
        if (data.layer === "citations") {
          if (data.status === "discovered_missing") res.color = EDGE_COLORS.discovered;
          else res.color = src === focusNode ? EDGE_COLORS.outCitation : EDGE_COLORS.inCitation;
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
    // Semantic bridges (58) and co-citations (15) remain subtly visible in dark-blended hex!
    if (data.layer === "citations") {
      if (!this.toggleBgEdges?.checked) {
        res.hidden = true;
        return res;
      }
      res.color = data.status === "discovered_missing" ? EDGE_COLORS.restDiscovered : EDGE_COLORS.restCitation;
      res.size = data.status === "discovered_missing" ? 0.8 : 0.55;
    } else if (data.layer === "semantic_bridges") {
      res.color = EDGE_COLORS.restBridge;
      res.size = 0.9;
    } else if (data.layer === "cocitations") {
      res.color = EDGE_COLORS.restCocit;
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
          <div class="legend-row"><span class="swatch swatch-solid"></span> <strong>Citações entre episódios</strong> (citou → azul · citado por ← âmbar)</div>
          <div class="legend-row"><span class="swatch swatch-dashed"></span> <strong>Temas irmãos</strong> (roxo — assuntos parecidos sem citação direta)</div>
          <div class="legend-row"><span class="swatch swatch-dotted"></span> <strong>Mesmo estudo</strong> (turquesa — citam a mesma fonte)</div>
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
    drawerBtn.textContent = "Ficha completa";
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
    brSec.innerHTML = `<h4>Temas irmãos sem citação direta (${bridges.length})</h4>`;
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
    coSec.innerHTML = `<h4>Mesma referência científica (${cocits.length})</h4>`;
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
        <div class="card-meta"><span class="badge badge-ref">${co.shared_count} artigo(s) em comum</span></div>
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
