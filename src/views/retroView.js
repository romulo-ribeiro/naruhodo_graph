import { coverImgHtml, getCoverUrl, getShowCoverUrl, onCoversReady } from "../covers.js";
import {
  DEFAULT_INTERVIEW_SUMMARY,
  INSTITUTION_REGIONS,
  INTERVIEW_FIELD_ORDER,
  INTERVIEW_FIELDS,
  getInstitutionRegion,
  loadInterviewBridges,
  loadInterviews,
} from "../interviews.js";
import { defaultLiveStats, loadLiveStats } from "../liveStats.js";
import { edgeColors, isDarkTheme, yearColor } from "../palettes.js";
import { ICON_PLAY, apiFetch, compactEpisodeTitle, escapeHtml, formatDurationMin, formatTime, wrapSvgLines } from "../utils.js";

const RHYTHM_BLOCKS = ["K", "K", "A", "A", "K", "A", "A", "A", "K", "A", "A"];

// Deterministic constellation layout for the "Mapa dos 83" (viewBox 1000×680).
const INTERVIEW_FIELD_LAYOUT = {
  saude: { cx: 330, cy: 235, r: 185, labelY: 30 },
  vida: { cx: 740, cy: 220, r: 125, labelY: 72 },
  humanas: { cx: 180, cy: 520, r: 130, labelY: 668 },
  exatas: { cx: 815, cy: 490, r: 110, labelY: 357 },
  comunicacao: { cx: 530, cy: 480, r: 95, labelY: 362 },
  outros: { cx: 500, cy: 300, r: 55, labelY: 232 },
};

const HERO_MILESTONES = [
  { id: "1", year: "2016", label: "Chá de camomila" },
  { id: "83", year: "2017", label: "O que são sonhos?" },
  { id: "160", year: "2018", label: "A ciência explica tudo?" },
  { id: "187", year: "2019", label: "Por que procrastinamos?" },
  { id: "363", year: "2022", label: "Jejum de dopamina" },
  { id: "481", year: "2026", label: "O que é limerência?" },
];

const STARTER_TRAILS = [
  { kicker: "TRILHA 01 · 12 MIN", title: "Mudança de Hábitos", sub: "#363 → #187 → #350 · 3 trechos encadeados", topic: "mudança de hábitos e procrastinação", eps: ["363", "187", "350"] },
  { kicker: "TRILHA 02 · 18 MIN", title: "As 4 Causas na Prática", sub: "#160 → #201 → #312 → #450 · método em ação", topic: "quatro causas de aristóteles método científico", eps: ["160", "201", "312"] },
  { kicker: "TRILHA 03 · 14 MIN", title: "Sono, Cafeína & Ritmo", sub: "#1 → #118 → #389 · da camomila à cronobiologia", topic: "sono ritmo circadiano cafeína", eps: ["1", "118", "389"] },
];

const PLAY_SVG = '<svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><path d="M3.5 2L12 7L3.5 12V2Z" fill="currentColor"/></svg>';

const fieldColor = (meta) => (isDarkTheme() ? meta.color : meta.paperColor || meta.color);

function buildConstellationSvg(layers, br) {
  const dark = isDarkTheme();
  let seed = 42;
  const rnd = () => {
    seed = (seed * 1664525 + 1013904223) % 4294967296;
    return seed / 4294967296;
  };
  const starAccent = dark ? "#60a5fa" : "#2563eb";
  const starBase = dark ? "#a8b0c0" : "#64748b";
  const starOpacity = dark ? "0.22" : "0.26";
  const stars = [];
  for (let i = 0; i < 110; i++) {
    const a = rnd() * Math.PI * 2;
    const r = Math.sqrt(rnd());
    stars.push([390 + Math.cos(a) * r * 350, 185 + Math.sin(a) * r * 145, 2 + rnd() * 2.5, i % 5 === 0 ? starAccent : starBase]);
  }
  const starMarkup = stars
    .map(([x, y, r, c]) => `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${r.toFixed(1)}" fill="${c}" opacity="${starOpacity}"/>`)
    .join("");

  const idA = br?.nodeA || "83";
  const idB = br?.nodeB || "123";
  const ec = edgeColors();
  const edgeCit = ec.outCitation;
  const edgeAud = ec.discovered;
  const edgeCoc = ec.cocit;
  const edgeBrg = ec.bridge;
  const edges = [
    { key: "cit", from: "363", to: "155", x1: 155, y1: 148, x2: 388, y2: 92, stroke: edgeCit, dash: "" },
    { key: "cit", from: "155", to: "450", x1: 388, y1: 92, x2: 625, y2: 148, stroke: edgeCit, dash: "" },
    { key: "aud", from: "155", to: "467", x1: 388, y1: 92, x2: 404, y2: 212, stroke: edgeAud, dash: "" },
    { key: "coc", from: "363", to: idA, x1: 155, y1: 148, x2: 196, y2: 294, stroke: edgeCoc, dash: 'stroke-dasharray="3 5"' },
    { key: "brg", from: idA, to: idB, x1: 196, y1: 294, x2: 604, y2: 294, stroke: edgeBrg, dash: 'stroke-dasharray="8 6"' },
  ];
  const edgeMarkup = edges
    .filter((e) => layers[e.key])
    .map((e) => `<line data-edge-from="${escapeHtml(e.from)}" data-edge-to="${escapeHtml(e.to)}" x1="${e.x1}" y1="${e.y1}" x2="${e.x2}" y2="${e.y2}" stroke="${e.stroke}" stroke-width="2.5" ${e.dash} opacity="0.92"/>`)
    .join("");

  const lblA = `#${idA} · ${compactEpisodeTitle(br?.titleA || "O que são sonhos?", 30)}`;
  const lblB = `#${idB} · ${compactEpisodeTitle(br?.titleB || "O que é e como funciona o sonho lúcido?", 30)}`;

  const nodeBlue = dark ? "#60a5fa" : "#2563eb";
  const nodeHub = dark ? "#d9f99d" : "#14266b";
  const nodeGreen = dark ? "#34d399" : "#059669";
  const nodePurple = dark ? "#c084fc" : "#7c3aed";
  const nodeStroke = dark ? "#0f1115" : "#f8f7f3";
  const idTextFill = dark ? "#0f1115" : "#ffffff";
  const labelTextFill = dark ? "#f6f1e6" : "#141414";

  const nodes = [
    { id: "363", x: 155, y: 148, r: 24, fill: nodeBlue, lbl: "#363 · Jejum de dopamina funciona?", lx: 155, ly: 108 },
    { id: "155", x: 388, y: 92, r: 28, fill: nodeHub, lbl: "#155 · Tomar decisões cansa o cérebro?", lx: 388, ly: 48 },
    { id: "450", x: 625, y: 148, r: 22, fill: nodeBlue, lbl: "#450 · IA afeta nossa cognição?", lx: 625, ly: 108 },
    { id: "467", x: 404, y: 212, r: 22, fill: nodeGreen, lbl: "#467 · Como tomar decisões sob pressão?", lx: 404, ly: 252 },
    { id: idA, x: 196, y: 294, r: 24, fill: nodePurple, lbl: lblA, lx: 196, ly: 340 },
    { id: idB, x: 604, y: 294, r: 24, fill: nodePurple, lbl: lblB, lx: 604, ly: 340 },
  ];
  const nodeMarkup = nodes
    .map((n) => {
      const coverUrl = getCoverUrl(n.id);
      const innerR = n.r - 2.5;
      const safeId = escapeHtml(n.id);
      const innerMedia = coverUrl
        ? `<clipPath id="const-clip-${safeId}"><circle cx="${n.x}" cy="${n.y}" r="${innerR}"/></clipPath><image href="${escapeHtml(coverUrl)}" x="${(n.x - innerR).toFixed(1)}" y="${(n.y - innerR).toFixed(1)}" width="${(innerR * 2).toFixed(1)}" height="${(innerR * 2).toFixed(1)}" preserveAspectRatio="xMidYMid slice" clip-path="url(#const-clip-${safeId})"/>`
        : `<text x="${n.x}" y="${n.y + 4}" text-anchor="middle" fill="${idTextFill}" font-family="DM Sans, sans-serif" font-size="11" font-weight="700">#${safeId}</text>`;
      return `
      <g class="constellation-node" data-node-id="${safeId}" data-base-x="${n.x}" data-base-y="${n.y}" tabindex="0" role="button" aria-label="Abrir episódio ${escapeHtml(n.lbl)}">
        <title>${escapeHtml(n.lbl)}. Clique para abrir o episódio.</title>
        <circle cx="${n.x}" cy="${n.y}" r="${n.r + 8}" fill="${n.fill}" opacity="0.18"/>
        <circle cx="${n.x}" cy="${n.y}" r="${n.r + 1.5}" fill="${n.fill}" stroke="${nodeStroke}" stroke-width="2"/>
        ${innerMedia}
        <text x="${n.lx}" y="${n.ly}" text-anchor="middle" fill="${labelTextFill}" font-family="DM Sans, sans-serif" font-size="10.5" font-weight="700">${escapeHtml(n.lbl)}</text>
      </g>`;
    })
    .join("");

  return `<svg class="constellation-svg" viewBox="0 0 780 364" role="img" aria-label="Constelação de 487 episódios com 6 nós em destaque">${starMarkup}${edgeMarkup}${nodeMarkup}</svg>`;
}

export class RetroView {
  constructor({ player, overlays, onNavigateTab, onNavigateToGraphNode, onOpenStories, onRunFullSearch, onLaunchTrail }) {
    this.container = document.getElementById("retroContent");
    this.player = player;
    this.overlays = overlays;
    this.onNavigateTab = onNavigateTab;
    this.onNavigateToGraphNode = onNavigateToGraphNode;
    this.onOpenStories = onOpenStories;
    this.onRunFullSearch = onRunFullSearch;
    this.onLaunchTrail = onLaunchTrail;

    this.layers = { cit: true, aud: true, brg: true, coc: true };
    this.activeFilter = "all";
    this.searchQuery = "";
    this.searchResults = null;
    this.liveData = defaultLiveStats();
    this.interviewData = null;
    this.bridgeData = null;
    this.bridgeConcept = null;
    this.interviewYear = "all";
    this.interviewField = "all";
    this.interviewInstitution = "all";
    this.institutionMode = "region";
    this.institutionQuery = "";
    this.selectedInstitution = null;
    this.interviewShowAll = false;
    this.track = (window.location.hash || "").startsWith("#retro-entrevistas") ? "interviews" : "theme";
    this._onHashChange = () => {
      const hash = window.location.hash || "";
      let next = null;
      if (hash.startsWith("#retro-entrevistas")) next = "interviews";
      else if (hash === "#retrospectiva" || hash === "#retro-prologo" || hash.startsWith("#retro-ch")) next = "theme";
      if (next && next !== this.track) {
        this.track = next;
        this._render();
      }
    };
    window.addEventListener("hashchange", this._onHashChange);

    this._render();
    this._hydrateLiveData();
    onCoversReady(() => this._render());
    window.addEventListener("naruhodo:theme-change", () => this._render());
  }

  openInterviews() {
    this._setTrack("interviews", { updateHash: true, scroll: true });
  }

  _setTrack(track, { updateHash = true, scroll = true } = {}) {
    const next = track === "interviews" ? "interviews" : "theme";
    this.track = next;
    if (updateHash) {
      const hash = next === "interviews" ? "#retro-entrevistas" : "#retrospectiva";
      if (window.location.hash !== hash) {
        window.history.replaceState(null, "", `${window.location.pathname}${window.location.search}${hash}`);
      }
    }
    this._render();
    if (scroll) {
      const rect = this.container?.getBoundingClientRect();
      const top = rect ? rect.top + window.scrollY : 0;
      window.scrollTo({ top: Math.max(0, top - 72), behavior: "smooth" });
    }
  }

  _renderSeriesSwitcher() {
    const d = this.liveData;
    const isum = this.interviewData?.summary || DEFAULT_INTERVIEW_SUMMARY;
    const itotal = Number(isum.total ?? 83);
    const ihours = Number(isum.total_hours ?? 133.0);
    const first = this._interviewMonthYear(isum.first_date) || "set/2023";
    const themeActive = this.track !== "interviews";
    const interviewActive = this.track === "interviews";
    return `
      <nav class="series-switcher" aria-label="Séries do Naruhodo">
        <div class="series-switcher-inner">
          <button type="button" class="series-switch-tab ${themeActive ? "is-active" : ""}" data-retro-track="theme" aria-pressed="${themeActive}">
            <span class="series-switch-kicker">SÉRIE PRINCIPAL</span>
            <span class="series-switch-title">Episódios temáticos</span>
            <span class="series-switch-meta">${d.episodes} episódios · ${d.hours}h · 2016–2026</span>
          </button>
          <button type="button" class="series-switch-tab series-switch-tab-interviews ${interviewActive ? "is-active" : ""}" data-retro-track="interviews" aria-pressed="${interviewActive}">
            <span class="series-switch-kicker">SÉRIE PARALELA</span>
            <span class="series-switch-title">Naruhodo Entrevista</span>
            <span class="series-switch-meta">${itotal} convidados · ${ihours}h · desde ${escapeHtml(first)}</span>
          </button>
        </div>
      </nav>`;
  }

  _renderThemeBridge() {
    const isum = this.interviewData?.summary || DEFAULT_INTERVIEW_SUMMARY;
    const total = Number(isum.total ?? 83);
    const hours = Number(isum.total_hours ?? 133.0);
    const first = this._interviewMonthYear(isum.first_date) || "set/2023";
    return `
      <section id="retro-serie-entrevista" class="retro-band retro-band-series-bridge" aria-label="Série paralela Naruhodo Entrevista">
        <div class="retro-inner">
          <article class="series-bridge-card">
            <div>
              <h2 class="series-bridge-title">${total} convidados, ${hours}h: o outro microfone da década</h2>
              <p class="series-bridge-body">
                Desde ${escapeHtml(first)}, o Naruhodo abriu uma segunda bancada para conversas com cientistas brasileiros e brasileiras.
                A série paralela fica fora das métricas dos ${this.liveData.episodes} episódios temáticos — com convidado, área, bio,
                capa oficial, mapa de áreas e áudio direto do feed.
              </p>
            </div>
            <div class="series-bridge-actions">
              <button type="button" class="btn-zine btn-zine-primary" data-retro-track="interviews">Explorar Naruhodo Entrevista →</button>
              <span class="series-bridge-meta">${total} episódios · ${hours}h · desde ${escapeHtml(first)}</span>
            </div>
          </article>
        </div>
      </section>`;
  }

  activate() {
    this._startForceAnimations();
  }

  deactivate() {
    this._stopForceAnimations();
  }

  _cancelForceRaf() {
    if (this._forceRaf) {
      cancelAnimationFrame(this._forceRaf);
      this._forceRaf = null;
    }
  }

  _stopForceAnimations() {
    this._cancelForceRaf();
    if (this._forceObserver) {
      this._forceObserver.disconnect();
      this._forceObserver = null;
    }
  }

  _startForceAnimations() {
    this._stopForceAnimations();
    if (typeof window === "undefined" || !window.requestAnimationFrame) return;
    if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const fieldGuests = this.container?.querySelectorAll(".field-map-svg .field-guest");
    const fieldSvg = fieldGuests?.length ? this.container?.querySelector(".field-map-svg") : null;
    const constellation = !fieldSvg ? this.container?.querySelector(".constellation-svg") : null;
    const targetSvg = fieldSvg || constellation;
    if (!targetSvg) return;

    const run = () => {
      if (this._forceRaf) return;
      if (fieldSvg) {
        this._forceRaf = this._animateFieldMap([...fieldGuests]);
      } else if (constellation) {
        this._forceRaf = this._animateConstellation(constellation);
      }
    };

    if (typeof window.IntersectionObserver === "function") {
      this._forceObserver = new window.IntersectionObserver(
        (entries) => {
          const isVisible = entries.some((entry) => entry.isIntersecting);
          if (isVisible) run();
          else this._cancelForceRaf();
        },
        { threshold: 0.05 },
      );
      this._forceObserver.observe(targetSvg);
    } else {
      run();
    }
  }

  _animateFieldMap(elements) {
    const nodes = elements.map((el, index) => {
      const field = el.dataset.field || "outros";
      const L = INTERVIEW_FIELD_LAYOUT[field] || INTERVIEW_FIELD_LAYOUT.outros;
      const baseX = Number(el.dataset.baseX || 0);
      const baseY = Number(el.dataset.baseY || 0);
      return {
        el,
        baseX,
        baseY,
        x: baseX,
        y: baseY,
        vx: 0,
        vy: 0,
        cx: L.cx,
        cy: L.cy,
        phase: index * 1.618,
      };
    });
    const count = nodes.length;
    const fx = new Float32Array(count);
    const fy = new Float32Array(count);
    let last = 0;
    const tick = (now) => {
      this._forceRaf = requestAnimationFrame(tick);
      if (document.hidden || this.container?.offsetParent === null) {
        last = now;
        return;
      }
      if (!last) last = now;
      const dt = Math.min(2.2, Math.max(0.4, (now - last) / 16.667));
      last = now;
      const t = now * 0.001;
      fx.fill(0);
      fy.fill(0);

      for (let i = 0; i < count; i++) {
        const p = nodes[i];
        // Gentle attraction toward the cluster's base position + small ambient drift.
        fx[i] += (p.baseX - p.x) * 0.006 + Math.sin(t * 0.55 + p.phase) * 0.015;
        fy[i] += (p.baseY - p.y) * 0.006 + Math.cos(t * 0.48 + p.phase * 1.3) * 0.015;
        // A tiny pull toward the cluster center keeps each field cohesive.
        fx[i] += (p.cx - p.x) * 0.00025;
        fy[i] += (p.cy - p.y) * 0.00025;
      }

      const minD = 36;
      const minD2 = minD * minD;
      for (let i = 0; i < count; i++) {
        const a = nodes[i];
        for (let j = i + 1; j < count; j++) {
          const b = nodes[j];
          const dx = b.x - a.x;
          const dy = b.y - a.y;
          const d2 = dx * dx + dy * dy;
          if (d2 > 0.01 && d2 < minD2) {
            const d = Math.sqrt(d2);
            const push = ((minD - d) / minD) * 0.16;
            const ux = dx / d;
            const uy = dy / d;
            fx[i] -= ux * push;
            fy[i] -= uy * push;
            fx[j] += ux * push;
            fy[j] += uy * push;
          }
        }
      }

      const damp = Math.pow(0.88, dt);
      for (let i = 0; i < count; i++) {
        const p = nodes[i];
        p.vx = (p.vx + fx[i] * dt) * damp;
        p.vy = (p.vy + fy[i] * dt) * damp;
        const speed = Math.hypot(p.vx, p.vy);
        if (speed > 0.42) {
          p.vx = (p.vx / speed) * 0.42;
          p.vy = (p.vy / speed) * 0.42;
        }
        p.x += p.vx * dt;
        p.y += p.vy * dt;
        const dx = p.x - p.baseX;
        const dy = p.y - p.baseY;
        const drift = Math.hypot(dx, dy);
        const maxDrift = 10;
        if (drift > maxDrift) {
          const scale = maxDrift / drift;
          p.x = p.baseX + dx * scale;
          p.y = p.baseY + dy * scale;
          p.vx *= 0.6;
          p.vy *= 0.6;
        }
        p.el.setAttribute("transform", `translate(${(p.x - p.baseX).toFixed(2)} ${(p.y - p.baseY).toFixed(2)})`);
      }
    };
    return requestAnimationFrame(tick);
  }

  _animateConstellation(svg) {
    const nodeEls = [...svg.querySelectorAll(".constellation-node")];
    if (!nodeEls.length) return null;
    const nodesById = new Map();
    const nodes = nodeEls.map((el, index) => {
      const circles = el.querySelectorAll("circle");
      const circle = circles[1] || circles[0];
      const baseX = Number(el.dataset.baseX || circle?.getAttribute("cx") || 0);
      const baseY = Number(el.dataset.baseY || circle?.getAttribute("cy") || 0);
      const node = {
        el,
        id: el.dataset.nodeId,
        baseX,
        baseY,
        x: baseX,
        y: baseY,
        vx: 0,
        vy: 0,
        phase: index * 1.73,
      };
      nodesById.set(node.id, node);
      return node;
    });
    const edges = [...svg.querySelectorAll("line[data-edge-from]")]
      .map((el) => ({
        el,
        a: nodesById.get(el.dataset.edgeFrom),
        b: nodesById.get(el.dataset.edgeTo),
      }))
      .filter((e) => e.a && e.b);
    const count = nodes.length;
    const fx = new Float32Array(count);
    const fy = new Float32Array(count);
    let last = 0;
    const tick = (now) => {
      this._forceRaf = requestAnimationFrame(tick);
      if (document.hidden || this.container?.offsetParent === null) {
        last = now;
        return;
      }
      if (!last) last = now;
      const dt = Math.min(2.2, Math.max(0.4, (now - last) / 16.667));
      last = now;
      const t = now * 0.001;
      fx.fill(0);
      fy.fill(0);

      for (let i = 0; i < count; i++) {
        const p = nodes[i];
        fx[i] += (p.baseX - p.x) * 0.009 + Math.sin(t * 0.5 + p.phase) * 0.025;
        fy[i] += (p.baseY - p.y) * 0.009 + Math.cos(t * 0.43 + p.phase * 1.4) * 0.025;
      }
      const minD = 70;
      const minD2 = minD * minD;
      for (let i = 0; i < count; i++) {
        const a = nodes[i];
        for (let j = i + 1; j < count; j++) {
          const b = nodes[j];
          const dx = b.x - a.x;
          const dy = b.y - a.y;
          const d2 = dx * dx + dy * dy;
          if (d2 > 0.01 && d2 < minD2) {
            const d = Math.sqrt(d2);
            const push = ((minD - d) / minD) * 0.18;
            const ux = dx / d;
            const uy = dy / d;
            fx[i] -= ux * push;
            fy[i] -= uy * push;
            fx[j] += ux * push;
            fy[j] += uy * push;
          }
        }
      }
      const damp = Math.pow(0.9, dt);
      for (let i = 0; i < count; i++) {
        const p = nodes[i];
        p.vx = (p.vx + fx[i] * dt) * damp;
        p.vy = (p.vy + fy[i] * dt) * damp;
        const speed = Math.hypot(p.vx, p.vy);
        if (speed > 0.55) {
          p.vx = (p.vx / speed) * 0.55;
          p.vy = (p.vy / speed) * 0.55;
        }
        p.x += p.vx * dt;
        p.y += p.vy * dt;
        const dx = p.x - p.baseX;
        const dy = p.y - p.baseY;
        const drift = Math.hypot(dx, dy);
        const maxDrift = 15;
        if (drift > maxDrift) {
          const scale = maxDrift / drift;
          p.x = p.baseX + dx * scale;
          p.y = p.baseY + dy * scale;
          p.vx *= 0.6;
          p.vy *= 0.6;
        }
        p.el.setAttribute("transform", `translate(${(p.x - p.baseX).toFixed(2)} ${(p.y - p.baseY).toFixed(2)})`);
      }
      for (const edge of edges) {
        edge.el.setAttribute("x1", edge.a.x.toFixed(2));
        edge.el.setAttribute("y1", edge.a.y.toFixed(2));
        edge.el.setAttribute("x2", edge.b.x.toFixed(2));
        edge.el.setAttribute("y2", edge.b.y.toFixed(2));
      }
    };
    return requestAnimationFrame(tick);
  }

  _renderInterviewTrack() {
    return this._renderInterviewsSection();
  }

  async _hydrateLiveData() {
    try {
      const [live, interviews, bridges] = await Promise.all([
        loadLiveStats(),
        loadInterviews(),
        loadInterviewBridges(),
      ]);
      this.liveData = live;
      this.interviewData = interviews;
      this.bridgeData = bridges;
      const bridgeConcepts = Array.isArray(bridges?.concepts) ? bridges.concepts : [];
      if (!this.bridgeConcept && bridgeConcepts.length) {
        this.bridgeConcept = bridgeConcepts[0].id;
      }
      this._render();
    } catch {
      // Keep calibrated archival defaults when API is offline
    }
  }

  _formatInterviewDate(iso) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ""));
    if (!m) return "";
    const months = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
    const month = months[Number(m[2]) - 1] || "";
    return `${Number(m[3])} ${month} ${m[1]}`.trim();
  }

  _interviewMonthYear(iso) {
    const m = /^(\d{4})-(\d{2})/.exec(String(iso || ""));
    if (!m) return "";
    const months = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
    return `${months[Number(m[2]) - 1] || ""}/${m[1]}`;
  }

  _getInterviews() {
    return Array.isArray(this.interviewData?.interviews) ? this.interviewData.interviews : [];
  }

  _getBridgeConcepts() {
    return Array.isArray(this.bridgeData?.concepts) ? this.bridgeData.concepts : [];
  }

  _getGuestBridge(fileId) {
    const guests = Array.isArray(this.bridgeData?.guests) ? this.bridgeData.guests : [];
    return guests.find((g) => String(g.file_id) === String(fileId)) || null;
  }

  _bridgeConceptById(id) {
    const concepts = this._getBridgeConcepts();
    return concepts.find((c) => c.id === id) || concepts[0] || null;
  }

  _shortEpisodeTitle(title) {
    return String(title || "")
      .replace(/^Naruhodo\s+(?:#\d+|Extra)\s*[-–—:]\s*/i, "")
      .trim();
  }

  _getFilteredInterviews() {
    const all = [...this._getInterviews()].sort((a, b) => Number(b.number || 0) - Number(a.number || 0));
    return all.filter((it) => {
      if (this.interviewYear !== "all" && String(it.pub_date || "").slice(0, 4) !== String(this.interviewYear)) {
        return false;
      }
      if (this.interviewField !== "all" && (it.field || "outros") !== this.interviewField) {
        return false;
      }
      if (
        this.interviewInstitution !== "all" &&
        !(Array.isArray(it.institutions) && it.institutions.includes(this.interviewInstitution))
      ) {
        return false;
      }
      return true;
    });
  }

  _interviewCountText(visibleCount, filteredCount) {
    const field = INTERVIEW_FIELDS[this.interviewField];
    const parts = [];
    if (this.interviewField !== "all") parts.push(field?.short || this.interviewField);
    if (this.interviewInstitution !== "all") parts.push(this.interviewInstitution);
    if (this.interviewYear !== "all") parts.push(String(this.interviewYear));
    const scope = parts.length ? parts.join(" · ") : "convidados";
    return `Mostrando ${visibleCount} de ${filteredCount} ${scope} · mais recentes primeiro`;
  }

  _renderInterviewCardsHtml(list) {
    return list
      .map((it) => {
        const num = String(it.number ?? "").padStart(2, "0");
        const date = this._formatInterviewDate(it.pub_date);
        const dur = formatDurationMin(it.duration_sec || 0);
        const guest = it.guest || "Convidado";
        const role = escapeHtml(it.role || "Convidado(a) do Naruhodo Entrevista");
        const fieldMeta = INTERVIEW_FIELDS[it.field] || null;
        const fieldPill = fieldMeta
          ? `<span class="interview-field-pill"><span class="field-legend-dot" style="background:${fieldColor(fieldMeta)}"></span>${escapeHtml(fieldMeta.short)}</span>`
          : "";
        const cover = it.cover_url
          ? `<img class="interview-cover" src="${escapeHtml(it.cover_url)}" alt="Capa do Naruhodo Entrevista #${num} — ${escapeHtml(guest)}" width="72" height="72" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.hidden=true">`
          : "";
        const bio = it.bio ? `<details class="interview-bio"><summary>Ver bio</summary><p>${escapeHtml(it.bio)}</p></details>` : "";
        const relatedEpisodes = (this._getGuestBridge(it.file_id)?.related_theme_episodes || []).slice(0, 3);
        const relatedHtml = relatedEpisodes.length
          ? `<div class="interview-theme-links"><span class="interview-theme-links-kicker">PONTES SUGERIDAS</span>${relatedEpisodes
              .map((r) => {
                const fid = String(r.file_id || r.episode_number || "");
                const label = r.episode_number != null ? `#${r.episode_number}` : "Extra";
                const short = this._shortEpisodeTitle(r.episode_title);
                return `<button type="button" class="interview-theme-link" data-open-ep="${escapeHtml(fid)}" title="${escapeHtml(r.episode_title || "")} · relação sugerida, não é citação">${escapeHtml(label)} ${escapeHtml(short)}</button>`;
              })
              .join("")}</div>`
          : "";
        return `
          <article class="interview-card">
            <div class="interview-card-top">
              ${cover}
              <div class="interview-body">
                <div class="interview-meta"><span>Entrevista #${num}</span><span>${escapeHtml(date)}</span><span>${escapeHtml(dur)}</span></div>
                <h3 class="interview-guest">${escapeHtml(guest)}</h3>
                <p class="interview-role">${role}</p>
                ${fieldPill}
              </div>
            </div>
            <div class="interview-card-foot">
              ${bio}
              ${relatedHtml}
              <button type="button" class="btn-zine btn-zine-primary interview-play" data-interview-play="${escapeHtml(it.file_id)}" aria-label="Ouvir Naruhodo Entrevista #${num} — ${escapeHtml(guest)}">${ICON_PLAY} Ouvir episódio</button>
            </div>
          </article>`;
      })
      .join("");
  }

  _updateInterviewGrid() {
    const slot = this.container?.querySelector("#retroInterviewGrid");
    if (!slot) return;
    const filtered = this._getFilteredInterviews();
    const noFilters =
      this.interviewYear === "all" &&
      this.interviewField === "all" &&
      this.interviewInstitution === "all";
    const limit = noFilters && !this.interviewShowAll ? 12 : null;
    const visible = limit ? filtered.slice(0, limit) : filtered;
    slot.innerHTML = visible.length
      ? this._renderInterviewCardsHtml(visible)
      : `<div class="interview-empty">Nenhuma entrevista encontrada com esses filtros.</div>`;
    const countEl = this.container.querySelector("#retroInterviewCount");
    if (countEl) {
      countEl.textContent = this._interviewCountText(visible.length, filtered.length);
    }
    const toggle = this.container.querySelector("#retroInterviewToggleAll");
    if (toggle) {
      const showToggle = noFilters && filtered.length > 12;
      toggle.hidden = !showToggle;
      toggle.textContent = this.interviewShowAll ? "Mostrar apenas os 12 mais recentes ↑" : `Mostrar todos os ${filtered.length} convidados ↓`;
    }
    this._updateInterviewActiveFilters();
    this._bindInterviewActions(slot);
    this._bindCardActions(slot);
  }

  _renderInterviewActiveFiltersHtml() {
    const pills = [];
    if (this.interviewField !== "all") {
      const label = INTERVIEW_FIELDS[this.interviewField]?.short || this.interviewField;
      pills.push(`<button type="button" class="retro-chip active" data-clear-interview-field aria-label="Remover filtro de área ${escapeHtml(label)}">Área: ${escapeHtml(label)} ×</button>`);
    }
    if (this.interviewInstitution !== "all") {
      pills.push(`<button type="button" class="retro-chip active" data-clear-interview-inst aria-label="Remover filtro de instituição ${escapeHtml(this.interviewInstitution)}">Instituição: ${escapeHtml(this.interviewInstitution)} ×</button>`);
    }
    if (this.interviewYear !== "all") {
      pills.push(`<button type="button" class="retro-chip active" data-clear-interview-year aria-label="Remover filtro de ano ${escapeHtml(String(this.interviewYear))}">Ano: ${escapeHtml(String(this.interviewYear))} ×</button>`);
    }
    if (!pills.length) return "";
    return `${pills.join("")}<button type="button" class="retro-chip" data-clear-all-interview-filters>Limpar filtros</button>`;
  }

  _updateInterviewActiveFilters() {
    const bar = this.container?.querySelector("#retroInterviewActiveFilters");
    if (!bar) return;
    const html = this._renderInterviewActiveFiltersHtml();
    bar.innerHTML = html;
    bar.hidden = !html;
    bar.querySelector("[data-clear-interview-field]")?.addEventListener("click", () => {
      this.interviewField = "all";
      this._updateFieldMapState();
      this._updateInterviewGrid();
    });
    bar.querySelector("[data-clear-interview-inst]")?.addEventListener("click", () => {
      this.interviewInstitution = "all";
      this._updateInterviewGrid();
    });
    bar.querySelector("[data-clear-interview-year]")?.addEventListener("click", () => {
      this.interviewYear = "all";
      this.container?.querySelectorAll("[data-interview-year]").forEach((b) => {
        const active = b.dataset.interviewYear === "all";
        b.classList.toggle("active", active);
        b.setAttribute("aria-pressed", String(active));
      });
      this._updateFieldMapState();
      this._updateInterviewGrid();
    });
    bar.querySelector("[data-clear-all-interview-filters]")?.addEventListener("click", () => {
      this.interviewField = "all";
      this.interviewInstitution = "all";
      this.interviewYear = "all";
      this.container?.querySelectorAll("[data-interview-year]").forEach((b) => {
        const active = b.dataset.interviewYear === "all";
        b.classList.toggle("active", active);
        b.setAttribute("aria-pressed", String(active));
      });
      this._updateFieldMapState();
      this._updateInterviewGrid();
    });
  }

  _playInterview(fileId) {
    this._playInterviewAt(fileId, 0, { isBridge: false });
  }

  _playInterviewAt(fileId, startSec = 0, { isBridge = false } = {}) {
    const it = this._getInterviews().find((row) => String(row.file_id) === String(fileId));
    if (!it) return;
    const num = String(it.number ?? "").padStart(2, "0");
    this.player.playClip({
      title: `Naruhodo Entrevista #${num} — ${it.guest || "Convidado"}`,
      coverUrl: it.cover_url || "",
      mediaUrl: it.media_url || "",
      startSec,
      speaker: it.guest || "",
      provenance: isBridge
        ? "Naruhodo Entrevista · relação sugerida, não é citação"
        : "Naruhodo Entrevista · áudio oficial do feed",
    });
  }

  _bindInterviewActions(scope) {
    scope.querySelectorAll("[data-interview-play]").forEach((btn) => {
      const activate = () => this._playInterview(btn.dataset.interviewPlay);
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        activate();
      });
      if (btn.tagName.toLowerCase() !== "button") {
        btn.addEventListener("keydown", (e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            activate();
          }
        });
      }
    });
  }

  _updateFieldMapState() {
    if (!this.container) return;
    this.container.querySelectorAll("[data-field-cluster]").forEach((el) => {
      const field = el.dataset.fieldCluster;
      el.classList.toggle("is-active", this.interviewField === field);
      el.classList.toggle("is-dimmed", this.interviewField !== "all" && this.interviewField !== field);
    });
    this.container.querySelectorAll("[data-interview-field]").forEach((btn) => {
      const active = btn.dataset.interviewField === this.interviewField;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", String(active));
    });
    this.container.querySelectorAll(".field-guest").forEach((node) => {
      const year = node.dataset.guestYear;
      node.classList.toggle(
        "is-year-dimmed",
        this.interviewYear !== "all" && year !== String(this.interviewYear),
      );
    });
  }

  _renderFieldMap() {
    const all = this._getInterviews();
    if (!all.length) return "";
    const groups = {};
    for (const it of all) {
      const field = INTERVIEW_FIELDS[it.field] ? it.field : "outros";
      (groups[field] ||= []).push(it);
    }
    const fields = [...INTERVIEW_FIELD_ORDER, "outros"].filter((f) => (groups[f] || []).length > 0);

    const legend = [
      `<button type="button" class="field-legend-btn ${this.interviewField === "all" ? "active" : ""}" data-interview-field="all" aria-pressed="${this.interviewField === "all"}">Todos <span class="field-legend-count">${all.length}</span></button>`,
      ...fields.map((f) => {
        const meta = INTERVIEW_FIELDS[f];
        const color = fieldColor(meta);
        const rows = groups[f];
        const hrs = rows.reduce((sum, r) => sum + Number(r.duration_sec || 0), 0) / 3600;
        const active = this.interviewField === f;
        return `<button type="button" class="field-legend-btn ${active ? "active" : ""}" data-interview-field="${f}" aria-pressed="${active}"><span class="field-legend-dot" style="background:${color}"></span>${escapeHtml(meta.short)} <span class="field-legend-count">${rows.length} · ${hrs.toFixed(1).replace(".", ",")}h</span></button>`;
      }),
    ].join("");

    const clusters = fields
      .map((f) => {
        const meta = INTERVIEW_FIELDS[f];
        const color = fieldColor(meta);
        const L = INTERVIEW_FIELD_LAYOUT[f] || INTERVIEW_FIELD_LAYOUT.outros;
        const nodes = [...groups[f]].sort((a, b) => Number(a.number || 0) - Number(b.number || 0));
        const nodeR = nodes.length > 20 ? 13 : 14;
        const innerR = nodeR - 1.5;
        const nodeMarkup = nodes
          .map((it, i) => {
            const frac = Math.sqrt((i + 0.5) / nodes.length);
            const angle = i * 2.399963229728653;
            const x = Number((L.cx + Math.cos(angle) * frac * L.r).toFixed(2));
            const y = Number((L.cy + Math.sin(angle) * frac * L.r).toFixed(2));
            const num = String(it.number ?? "").padStart(2, "0");
            const guest = it.guest || "Convidado";
            const clip = `clip-${it.file_id}`;
            const media = it.cover_url
              ? `<clipPath id="${clip}"><circle cx="${x}" cy="${y}" r="${innerR}"/></clipPath><image href="${escapeHtml(it.cover_url)}" x="${(x - innerR).toFixed(2)}" y="${(y - innerR).toFixed(2)}" width="${(innerR * 2).toFixed(2)}" height="${(innerR * 2).toFixed(2)}" preserveAspectRatio="xMidYMid slice" clip-path="url(#${clip})"/>`
              : `<text x="${x}" y="${(y + 3.5).toFixed(2)}" text-anchor="middle" fill="${color}" font-size="10">${num}</text>`;
            return `
              <g class="field-guest" data-field="${f}" data-base-x="${x}" data-base-y="${y}" data-interview-play="${escapeHtml(it.file_id)}" data-guest-year="${escapeHtml(String(it.pub_date || "").slice(0, 4))}" tabindex="-1" role="button" aria-label="Ouvir Entrevista #${num} ${escapeHtml(guest)}">
                <title>Entrevista #${num} ${escapeHtml(guest)} — ${escapeHtml(it.role || meta.label)}. Clique para ouvir.</title>
                <circle cx="${x}" cy="${y}" r="${nodeR}" fill="var(--interview-card)" stroke="${color}" stroke-width="1.6"/>
                ${media}
              </g>`;
          })
          .join("");
        return `
          <g class="field-cluster" data-field-cluster="${f}" role="group" aria-label="${escapeHtml(meta.label)}: ${nodes.length} convidados">
            <circle class="field-cluster-bg" cx="${L.cx}" cy="${L.cy}" r="${L.r + 18}" fill="${color}" fill-opacity="0.09" stroke="${color}" stroke-opacity="0.48" stroke-width="1.5" stroke-dasharray="5 5"/>
            <text class="field-cluster-label" x="${L.cx}" y="${L.labelY}" text-anchor="middle" fill="${color}">${escapeHtml(meta.short.toUpperCase())} · ${nodes.length}</text>
            ${nodeMarkup}
          </g>`;
      })
      .join("");

    return `
      <article class="forensic-card interview-map-card">
        <div class="zine-card-head">
          <span class="retro-kicker kicker-lime" style="margin:0">MAPA DOS ${all.length} · ÁREAS DE ATUAÇÃO</span>
          <span class="interview-range-note">clique numa área para filtrar · clique num convidado para ouvir</span>
        </div>
        <div class="interview-field-legend" role="group" aria-label="Filtrar por área de atuação">${legend}</div>
        <div class="interview-field-map" id="retroFieldMap">
          <svg class="field-map-svg" viewBox="0 0 1000 680" role="group" aria-label="Mapa dos ${all.length} convidados por área de atuação">${clusters}</svg>
        </div>
        <p class="interview-map-note">Cada ponto é um convidado e cada área reúne uma grande área do conhecimento; o tamanho acompanha o número de episódios. A classificação por área é uma curadoria editorial sobre a bio oficial do feed.</p>
      </article>`;
  }

  _normalizeText(value) {
    return String(value || "")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase()
      .trim();
  }

  _getAllInstitutions() {
    const summary = this.interviewData?.summary || DEFAULT_INTERVIEW_SUMMARY;
    return Array.isArray(summary.by_institution)
      ? summary.by_institution
      : DEFAULT_INTERVIEW_SUMMARY.by_institution || [];
  }

  _getGuestsByInstitution(name) {
    if (!name) return [];
    return this._getInterviews()
      .filter((it) => Array.isArray(it.institutions) && it.institutions.includes(name))
      .sort((a, b) => Number(b.number || 0) - Number(a.number || 0));
  }

  _renderInstitutionsMuralHtml(allInstitutions) {
    const q = this._normalizeText(this.institutionQuery);
    const filtered = (allInstitutions || [])
      .filter((item) => !q || this._normalizeText(item.name).includes(q))
      .sort((a, b) => String(a.name).localeCompare(String(b.name), "pt-BR"));

    if (!filtered.length) {
      return `<p class="inst-empty">Nenhuma instituição encontrada para “${escapeHtml(this.institutionQuery.trim())}”.</p>`;
    }

    const renderSeal = (item) => {
      const active = this.selectedInstitution === item.name;
      return `<button type="button" class="inst-seal${active ? " active" : ""}" data-inst-seal="${escapeHtml(item.name)}" aria-pressed="${active}">${escapeHtml(item.name)}</button>`;
    };

    if (this.institutionMode === "alpha") {
      return `<div class="inst-seal-wall" role="list" aria-label="Instituições em ordem alfabética">${filtered.map(renderSeal).join("")}</div>`;
    }

    const byRegion = new Map(INSTITUTION_REGIONS.map((r) => [r.key, []]));
    for (const item of filtered) {
      const key = getInstitutionRegion(item.name);
      if (!byRegion.has(key)) byRegion.set(key, []);
      byRegion.get(key).push(item);
    }

    return INSTITUTION_REGIONS.map((region) => {
      const items = byRegion.get(region.key) || [];
      if (!items.length) return "";
      const countLabel = items.length === 1 ? "1 instituição" : `${items.length} instituições`;
      return `
        <section class="inst-region-group" aria-label="${escapeHtml(region.label)}">
          <div class="inst-region-head">
            <span class="inst-region-title">${escapeHtml(region.label)}</span>
            <span class="inst-region-count">${countLabel}</span>
          </div>
          <div class="inst-seal-wall">${items.map(renderSeal).join("")}</div>
        </section>`;
    }).join("");
  }

  _renderInstitutionDetailHtml() {
    const name = this.selectedInstitution;
    if (!name) return "";
    const regionKey = getInstitutionRegion(name);
    const regionLabel = INSTITUTION_REGIONS.find((r) => r.key === regionKey)?.label || "Exterior";
    const guests = this._getGuestsByInstitution(name);
    const summaryItem = this._getAllInstitutions().find((i) => i.name === name);
    const guestCount = guests.length || Number(summaryItem?.count || 0);
    const guestCountText = guestCount === 1 ? "1 convidado" : `${guestCount} convidados`;
    const preview = guests.slice(0, 8);
    const guestsHtml = preview.length
      ? preview
          .map((it) => {
            const num = String(it.number ?? "").padStart(2, "0");
            const roleText = compactEpisodeTitle(it.role || "", 82);
            return `
              <div class="inst-guest-row">
                <div class="inst-guest-meta">
                  <span class="inst-guest-name">#${num} · ${escapeHtml(it.guest || "Convidado")}</span>
                  ${roleText ? `<span class="inst-guest-role">${escapeHtml(roleText)}</span>` : ""}
                </div>
                <button type="button" class="btn-zine btn-zine-primary inst-guest-play" data-interview-play="${escapeHtml(it.file_id)}" aria-label="Ouvir Naruhodo Entrevista #${num} — ${escapeHtml(it.guest || "Convidado")}">${ICON_PLAY} Ouvir</button>
              </div>`;
          })
          .join("")
      : `<p class="inst-empty">Carregando lista de convidados…</p>`;
    const moreBtn =
      guests.length > 8
        ? `<div class="inst-detail-more"><button type="button" class="btn-zine btn-zine-lime-ghost inst-action-btn" data-inst-filter-grid>Ver todos os ${guests.length} convidados na grade ↓</button></div>`
        : "";
    return `
      <div class="inst-detail-head">
        <div class="inst-detail-title-wrap">
          <h4 class="inst-detail-name">${escapeHtml(name)}</h4>
          <span class="inst-detail-badge">${escapeHtml(regionLabel)} · ${guestCountText}</span>
        </div>
        <div class="inst-detail-actions">
          <button type="button" class="btn-zine btn-zine-lime-ghost inst-action-btn" data-inst-filter-grid>Filtrar na grade ↓</button>
          <button type="button" class="inst-close-btn" data-inst-close aria-label="Fechar detalhes de ${escapeHtml(name)}">Fechar ×</button>
        </div>
      </div>
      <div class="inst-detail-guests">${guestsHtml}</div>
      ${moreBtn}`;
  }

  _updateInstitutionsMural() {
    const mural = this.container?.querySelector("#retroInstMural");
    if (!mural) return;
    mural.innerHTML = this._renderInstitutionsMuralHtml(this._getAllInstitutions());
    this._bindInstitutionSeals(mural);
  }

  _updateInstitutionDetail() {
    const tray = this.container?.querySelector("#retroInstDetail");
    if (!tray) return;
    const html = this._renderInstitutionDetailHtml();
    tray.innerHTML = html;
    tray.hidden = !html;
    if (!html) return;
    this._bindInterviewActions(tray);
    tray.querySelector("[data-inst-close]")?.addEventListener("click", () => {
      this.selectedInstitution = null;
      this._updateInstitutionDetail();
      this._syncInstitutionSealStates();
    });
    tray.querySelectorAll("[data-inst-filter-grid]").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (!this.selectedInstitution) return;
        this.interviewInstitution = this.selectedInstitution;
        this._updateInterviewGrid();
        this.container?.querySelector("#retroInterviewGrid")?.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    });
  }

  _syncInstitutionSealStates() {
    this.container?.querySelectorAll("[data-inst-seal]").forEach((btn) => {
      const active = btn.dataset.instSeal === this.selectedInstitution;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", String(active));
    });
  }

  _bindInstitutionSeals(scope) {
    scope.querySelectorAll("[data-inst-seal]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const name = btn.dataset.instSeal;
        this.selectedInstitution = this.selectedInstitution === name ? null : name;
        this._syncInstitutionSealStates();
        this._updateInstitutionDetail();
      });
    });
  }

  _bindInstitutionControls() {
    this.container?.querySelectorAll("[data-inst-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const mode = btn.dataset.instMode === "alpha" ? "alpha" : "region";
        if (this.institutionMode === mode) return;
        this.institutionMode = mode;
        this.container?.querySelectorAll("[data-inst-mode]").forEach((b) => {
          const active = b.dataset.instMode === mode;
          b.classList.toggle("active", active);
          b.setAttribute("aria-pressed", String(active));
        });
        this._updateInstitutionsMural();
      });
    });
    const input = this.container?.querySelector("#retroInstFilterInput");
    input?.addEventListener("input", (e) => {
      this.institutionQuery = e.target.value || "";
      this._updateInstitutionsMural();
    });
    const mural = this.container?.querySelector("#retroInstMural");
    if (mural) this._bindInstitutionSeals(mural);
    if (this.selectedInstitution) this._updateInstitutionDetail();
  }

  _renderOriginsPanel() {
    const summary = this.interviewData?.summary || DEFAULT_INTERVIEW_SUMMARY;
    const byDegree = Array.isArray(summary.by_degree)
      ? summary.by_degree
      : DEFAULT_INTERVIEW_SUMMARY.by_degree || [];
    const allInstitutions = this._getAllInstitutions();
    if (!byDegree.length && !allInstitutions.length) return "";

    const total = Number(summary.total ?? 83);
    const missingBios = Number(summary.bios_missing ?? 0);
    const recognized = Number(summary.institutions_recognized ?? 0);
    const maxDegree = Math.max(1, ...byDegree.map((d) => Number(d.count || 0)));
    const dark = isDarkTheme();
    const degreeColors = dark
      ? {
          doutorado: "#d9f99d",
          mestrado: "#88cf58",
          professor: "#60a5fa",
          comunicacao: "#c084fc",
          posdoc: "#fbbf24",
        }
      : {
          doutorado: "#14266b",
          mestrado: "#1d4ed8",
          professor: "#047857",
          comunicacao: "#7e22ce",
          posdoc: "#b45309",
        };

    const degreeHtml = byDegree
      .map((d) => {
        const count = Number(d.count || 0);
        const width = Math.round((count / maxDegree) * 100);
        const color = degreeColors[d.key] || (dark ? "#9ddd62" : "#14266b");
        return `
          <div class="origin-row">
            <div class="origin-row-head">
              <span class="origin-label"><span class="origin-dot" style="background:${color}"></span>${escapeHtml(d.label)}</span>
              <span class="origin-value">${count} <span>de ${total}</span></span>
            </div>
            <div class="origin-track"><div class="origin-fill" style="width:${width}%;background:${color}"></div></div>
          </div>`;
      })
      .join("");

    const detailHtml = this._renderInstitutionDetailHtml();

    return `
      <article class="forensic-card interview-origins-card">
        <div class="zine-card-head">
          <span class="retro-kicker kicker-lime" style="margin:0">DE ONDE VÊM OS CONVIDADOS</span>
          <span class="interview-range-note">${recognized} de ${total} com instituição mapeada (bios + entrevistas)</span>
        </div>
        <div class="origins-degree-section">
          <div class="origins-block-title">FORMAÇÃO &amp; ATUAÇÃO · CATEGORIAS NÃO EXCLUSIVAS</div>
          <div class="origin-degree-grid">${degreeHtml}</div>
        </div>
        <div class="origins-inst-section">
          <div class="inst-mural-toolbar">
            <div class="origins-block-title" style="margin:0">INSTITUIÇÕES NAS BIOS E ENTREVISTAS · ${allInstitutions.length} MAPEADAS · EXPOSIÇÃO IGUALITÁRIA</div>
            <div class="inst-mural-controls">
              <div class="inst-mode-switch" role="group" aria-label="Ordenação das instituições">
                <button type="button" class="inst-mode-btn${this.institutionMode === "region" ? " active" : ""}" data-inst-mode="region" aria-pressed="${this.institutionMode === "region"}">Por território</button>
                <button type="button" class="inst-mode-btn${this.institutionMode === "alpha" ? " active" : ""}" data-inst-mode="alpha" aria-pressed="${this.institutionMode === "alpha"}">A–Z</button>
              </div>
              <input type="search" id="retroInstFilterInput" class="inst-filter-input" value="${escapeHtml(this.institutionQuery)}" placeholder="Filtrar instituição..." aria-label="Filtrar instituição pelo nome" autocomplete="off">
            </div>
          </div>
          <div id="retroInstDetail" class="inst-detail-tray"${detailHtml ? "" : " hidden"}>${detailHtml}</div>
          <div id="retroInstMural" class="inst-mural">${this._renderInstitutionsMuralHtml(allInstitutions)}</div>
        </div>
        <p class="interview-map-note">Todas as instituições aparecem com o mesmo peso visual, em ordem alfabética, independentemente do número de citações. Clique em qualquer instituição para ver os convidados ligados a ela; a menção vem da bio oficial ou da entrevista e não indica necessariamente vínculo atual.${
          missingBios ? ` ${missingBios} convidados não têm bio detalhada.` : ""
        }</p>
      </article>`;
  }

  _renderBridgePanel() {
    const data = this.bridgeData;
    const concepts = this._getBridgeConcepts();
    if (!concepts.length) return "";
    const summary = data?.summary || {};
    const active = this._bridgeConceptById(this.bridgeConcept);
    const activeId = active?.id;
    const chips = concepts
      .map((c) => {
        const isActive = c.id === activeId;
        return `<button type="button" class="bridge-chip ${isActive ? "active" : ""}" data-bridge-concept="${escapeHtml(c.id)}" aria-pressed="${isActive}">
            <span class="bridge-chip-label">${escapeHtml(c.label)}</span>
            <span class="bridge-chip-count">${Number(c.guest_count || 0)} convidados · ${Number(c.theme_episodes_count || 0)} eps</span>
          </button>`;
      })
      .join("");
    const transcribed = Number(summary.transcripts_found ?? this.interviewData?.summary?.transcribed ?? 0);
    const guestsWithConcepts = Number(summary.guests_with_concepts ?? 0);
    const conceptsCount = Number(summary.concepts_bridged ?? concepts.length);
    return `
      <article class="forensic-card interview-bridge-card" id="retroBridgePanel">
        <div class="zine-card-head">
          <span class="retro-kicker kicker-lime" style="margin:0">PONTES CONVIDADO ↔ TEMA · ${conceptsCount} CONCEITOS</span>
          <span class="interview-bridge-pill">RELAÇÕES SUGERIDAS · NUNCA CITAÇÕES</span>
        </div>
        <p class="interview-map-note bridge-intro">
          Cruzamento das ${transcribed} entrevistas transcritas com os 487 episódios temáticos: ${guestsWithConcepts} convidados falam de conceitos
          acompanhados pelo acervo, e cada convidado também recebe pontes por vocabulário parecido. Escolha um conceito para ver o mapa —
          todas as ligações são <strong>relações sugeridas</strong>, nunca citações nem referências.
        </p>
        <div class="bridge-chips" role="group" aria-label="Escolher conceito para ver as pontes">${chips}</div>
        <div id="retroBridgeDetail">${this._renderBridgeDetailHtml()}</div>
        <p class="interview-map-note">${escapeHtml(
          data?.disclaimer ||
            "Conexões sugeridas por conceitos e vocabulário compartilhado entre as transcrições das entrevistas e os episódios temáticos. Não são citações nem referências bibliográficas.",
        )}</p>
      </article>`;
  }

  _renderBridgeDetailHtml() {
    const concept = this._bridgeConceptById(this.bridgeConcept);
    if (!concept) return "";
    const guests = (concept.guests || []).slice(0, 6);
    const episodes = (concept.theme_episodes || []).slice(0, 8);
    const W = 1040;
    const H = 490;
    const cx = 520;
    const cy = 240;

    const placeArc = (idx, count, dir) => {
      const t = count <= 1 ? 0 : (idx / (count - 1)) * 2 - 1;
      const angle = t * Math.PI * 0.42;
      return {
        x: Number((cx + dir * Math.cos(angle) * 345).toFixed(2)),
        y: Number((cy + Math.sin(angle) * 180).toFixed(2)),
      };
    };

    const renderTspans = (lines, x) =>
      lines
        .map((line, idx) => `<tspan x="${x}" dy="${idx === 0 ? 0 : 11}">${escapeHtml(line)}</tspan>`)
        .join("");

    const centerLines = wrapSvgLines(concept.label, 15, 2);
    const centerSvg = `
      <g class="bridge-center">
        <circle cx="${cx}" cy="${cy}" r="66" fill="var(--interview-card)" stroke="var(--interview-accent)" stroke-width="2"/>
        <text x="${cx}" y="${cy - 10}" text-anchor="middle" class="bridge-center-kicker">CONCEITO</text>
        ${centerLines
          .map(
            (line, idx) =>
              `<text x="${cx}" y="${cy + 8 + idx * 14}" text-anchor="middle" class="bridge-center-label">${escapeHtml(line)}</text>`,
          )
          .join("")}
      </g>`;

    const guestNodes = guests
      .map((g, idx) => {
        const pos = placeArc(idx, guests.length, -1);
        const item = this._getInterviews().find((it) => String(it.file_id) === String(g.file_id));
        const fieldMeta = INTERVIEW_FIELDS[g.field] || INTERVIEW_FIELDS.outros;
        const color = fieldColor(fieldMeta);
        const r = 23;
        const clipId = `bridge-clip-${g.file_id}`;
        const media = item?.cover_url
          ? `<clipPath id="${clipId}"><circle cx="${pos.x}" cy="${pos.y}" r="${r - 1.5}"/></clipPath><image href="${escapeHtml(item.cover_url)}" x="${(pos.x - r + 1.5).toFixed(2)}" y="${(pos.y - r + 1.5).toFixed(2)}" width="${(r - 1.5) * 2}" height="${(r - 1.5) * 2}" preserveAspectRatio="xMidYMid slice" clip-path="url(#${clipId})"/>`
          : `<text x="${pos.x}" y="${(pos.y + 4).toFixed(2)}" text-anchor="middle" class="bridge-node-num">${String(g.number ?? "").padStart(2, "0")}</text>`;
        const sec = Number(g.sample?.start_sec ?? 0);
        const nameLines = wrapSvgLines(g.guest, 18, 2);
        return `
          <g class="bridge-node bridge-node-guest" data-bridge-play="${escapeHtml(g.file_id)}" data-bridge-sec="${sec}" tabindex="0" role="button" aria-label="Ouvir ${escapeHtml(g.guest)} em ${escapeHtml(concept.label)}">
            <title>${escapeHtml(g.guest)} — ${escapeHtml(g.field_label || "")} · ${Number(g.mentions || 0)}× ${escapeHtml(concept.label)}. Clique para ouvir o trecho.</title>
            <path d="M ${cx} ${cy} Q ${(cx + pos.x) / 2} ${cy} ${pos.x} ${pos.y}" class="bridge-edge" stroke="${color}"/>
            <circle cx="${pos.x}" cy="${pos.y}" r="${r + 3}" fill="var(--interview-card)" stroke="${color}" stroke-width="1.6"/>
            ${media}
            <text x="${pos.x}" y="${(pos.y + r + 15).toFixed(2)}" text-anchor="middle" class="bridge-node-label">${renderTspans(nameLines, pos.x)}</text>
          </g>`;
      })
      .join("");

    const episodeNodes = episodes
      .map((ep, idx) => {
        const pos = placeArc(idx, episodes.length, 1);
        const r = 21;
        const num = ep.episode_number != null ? `#${ep.episode_number}` : "EX";
        const sec = Number(ep.sample?.start_sec ?? 0);
        const epLines = wrapSvgLines(compactEpisodeTitle(ep.episode_title, 36), 20, 2);
        const fid = String(ep.file_id || ep.episode_number || "");
        return `
          <g class="bridge-node bridge-node-ep" data-play-ep="${escapeHtml(fid)}" data-play-sec="${sec}" data-play-title="${escapeHtml(ep.episode_title || "")}" data-play-speaker="${escapeHtml(ep.sample?.speaker || "")}" tabindex="0" role="button" aria-label="Ouvir ${escapeHtml(ep.episode_title || num)}">
            <title>${escapeHtml(ep.episode_title || num)} · ${Number(ep.mentions || 0)}× ${escapeHtml(concept.label)}. Clique para ouvir o trecho.</title>
            <path d="M ${cx} ${cy} Q ${(cx + pos.x) / 2} ${cy} ${pos.x} ${pos.y}" class="bridge-edge bridge-edge-ep"/>
            <circle cx="${pos.x}" cy="${pos.y}" r="${r}" fill="var(--interview-card)" stroke="var(--interview-accent)" stroke-width="1.6"/>
            <text x="${pos.x}" y="${(pos.y + 3.5).toFixed(2)}" text-anchor="middle" class="bridge-node-ep-num">${escapeHtml(num)}</text>
            <text x="${pos.x}" y="${(pos.y + r + 14).toFixed(2)}" text-anchor="middle" class="bridge-node-label">${renderTspans(epLines, pos.x)}</text>
          </g>`;
      })
      .join("");

    const guestRows = guests
      .map((g) => {
        const sec = Number(g.sample?.start_sec ?? 0);
        const excerpt = g.sample?.excerpt || "";
        return `
          <li class="bridge-row">
            <div class="bridge-row-head">
              <span class="bridge-row-title">${escapeHtml(g.guest)}</span>
              <span class="bridge-row-meta">#${String(g.number ?? "").padStart(2, "0")} · ${Number(g.mentions || 0)}×</span>
            </div>
            ${excerpt ? `<p class="bridge-row-quote">“${escapeHtml(excerpt)}”</p>` : ""}
            <div class="bridge-row-actions">
              <button type="button" class="btn-zine btn-zine-primary bridge-btn" data-bridge-play="${escapeHtml(g.file_id)}" data-bridge-sec="${sec}">${ICON_PLAY} Ouvir trecho · ${formatTime(sec)}</button>
              <span class="bridge-row-tag">${escapeHtml(INTERVIEW_FIELDS[g.field]?.short || g.field_label || "")}</span>
            </div>
          </li>`;
      })
      .join("");

    const episodeRows = episodes
      .map((ep) => {
        const sec = Number(ep.sample?.start_sec ?? 0);
        const excerpt = ep.sample?.excerpt || "";
        const fid = String(ep.file_id || ep.episode_number || "");
        const numLabel = ep.episode_number != null ? `#${ep.episode_number}` : "Extra";
        return `
          <li class="bridge-row">
            <div class="bridge-row-head">
              <span class="bridge-row-title">${escapeHtml(numLabel)} · ${escapeHtml(this._shortEpisodeTitle(ep.episode_title) || "Episódio temático")}</span>
              <span class="bridge-row-meta">${Number(ep.mentions || 0)}×</span>
            </div>
            ${excerpt ? `<p class="bridge-row-quote">“${escapeHtml(excerpt)}”</p>` : ""}
            <div class="bridge-row-actions">
              <button type="button" class="btn-zine btn-zine-paper bridge-btn" data-play-ep="${escapeHtml(fid)}" data-play-sec="${sec}" data-play-title="${escapeHtml(ep.episode_title || "")}" data-play-speaker="${escapeHtml(ep.sample?.speaker || "")}">${ICON_PLAY} Ouvir trecho · ${formatTime(sec)}</button>
              <button type="button" class="btn-zine btn-zine-lime-ghost bridge-btn" data-open-ep="${escapeHtml(fid)}">Ver episódio</button>
            </div>
          </li>`;
      })
      .join("");

    return `
      <div class="bridge-detail">
        <div class="bridge-detail-head">
          <span class="bridge-detail-tag">${escapeHtml(concept.category || "conceito")}</span>
          <h3 class="bridge-detail-title">${escapeHtml(concept.label)}</h3>
          <p class="bridge-detail-meta">
            ${Number(concept.guest_count || 0)} convidados · ${Number(concept.interview_mentions || 0)} menções nas entrevistas ·
            ${Number(concept.theme_episodes_count || 0)} episódios temáticos · ${Number(concept.theme_mentions || 0)} menções no acervo
          </p>
        </div>
        <div class="bridge-map-wrap">
          <svg class="bridge-map-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Mapa de pontes do conceito ${escapeHtml(concept.label)}: convidados à esquerda, episódios temáticos à direita">
            ${guestNodes}
            ${episodeNodes}
            ${centerSvg}
          </svg>
        </div>
        <div class="bridge-columns">
          <div class="bridge-column">
            <div class="origins-block-title">CONVIDADOS QUE FALAM DO CONCEITO</div>
            <ul class="bridge-list">${guestRows}</ul>
          </div>
          <div class="bridge-column">
            <div class="origins-block-title">EPISÓDIOS TEMÁTICOS COM O CONCEITO</div>
            <ul class="bridge-list">${episodeRows}</ul>
          </div>
        </div>
      </div>`;
  }

  _updateBridgePanel(conceptId) {
    this.bridgeConcept = conceptId;
    const detail = this.container?.querySelector("#retroBridgeDetail");
    if (detail) {
      detail.innerHTML = this._renderBridgeDetailHtml();
      this._bindCardActions(detail);
      this._bindBridgeActions(detail);
    }
    this.container?.querySelectorAll("[data-bridge-concept]").forEach((btn) => {
      const active = btn.dataset.bridgeConcept === conceptId;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", String(active));
    });
  }

  _bindBridgeActions(scope) {
    scope.querySelectorAll("[data-bridge-play]").forEach((btn) => {
      const activate = () => this._playInterviewAt(btn.dataset.bridgePlay, Number(btn.dataset.bridgeSec || 0), { isBridge: true });
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        activate();
      });
      if (btn.tagName.toLowerCase() !== "button") {
        btn.addEventListener("keydown", (e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            activate();
          }
        });
      }
    });
  }

  _renderInterviewsSection() {
    const data = this.interviewData;
    const summary = data?.summary || DEFAULT_INTERVIEW_SUMMARY;
    const total = Number(summary.total ?? 83);
    const totalHours = Number(summary.total_hours ?? 133.0);
    const avgMinutes = Math.round(Number(summary.avg_minutes ?? 96));
    const byYear = Array.isArray(summary.by_year) && summary.by_year.length ? summary.by_year : DEFAULT_INTERVIEW_SUMMARY.by_year;
    const maxYearCount = Math.max(1, ...byYear.map((y) => Number(y.count || 0)));
    const filtered = this._getFilteredInterviews();
    const noFilters = this.interviewYear === "all" && this.interviewField === "all";
    const limit = noFilters && !this.interviewShowAll ? 12 : null;
    const visible = limit ? filtered.slice(0, limit) : filtered;

    const yearBars = byYear
      .map((y) => {
        const count = Number(y.count || 0);
        const hPct = Math.max(14, Math.round((count / maxYearCount) * 100));
        return `
          <div class="interview-year-col" title="${escapeHtml(String(y.year))}: ${count} episódios · ${escapeHtml(String(y.hours ?? ""))}h">
            <span class="interview-year-count">${count}</span>
            <div class="interview-year-bar" style="height:${hPct}%;background:${yearColor(y.year)}"></div>
            <span class="interview-year-label">'${String(y.year).slice(-2)}</span>
          </div>`;
      })
      .join("");

    const yearChips = [
      `<button type="button" class="retro-chip ${this.interviewYear === "all" ? "active" : ""}" data-interview-year="all" aria-pressed="${this.interviewYear === "all"}">Todos (${total})</button>`,
      ...byYear.map((y) => {
        const year = String(y.year);
        const active = this.interviewYear === year;
        return `<button type="button" class="retro-chip ${active ? "active" : ""}" data-interview-year="${year}" aria-pressed="${active}">${year} (${y.count})</button>`;
      }),
    ].join("");

    const showToggle = noFilters && filtered.length > 12;
    const firstMonthYear = this._interviewMonthYear(summary.first_date) || "set/2023";
    const lastYear = String(summary.last_date || "").slice(0, 4) || "2026";
    const transcribed = Number(summary.transcribed ?? 0);
    const transcriptionPill =
      transcribed > 0
        ? `TRANSCRIÇÕES ${transcribed}/${total} · PONTES SUGERIDAS`
        : "METADADOS OFICIAIS · SEM TRANSCRIÇÃO";

    return `
      <!-- TRACK · NARUHODO ENTREVISTA (SÉRIE PARALELA) -->
      <section id="retro-entrevistas" class="retro-band retro-band-entrevistas">
        <div class="retro-inner">
          <h2 class="retro-h2">${total} convidados, ${totalHours}h: o microfone aberto da década</h2>
          <p class="retro-lead">
            Desde setembro de 2023 o Naruhodo abriu uma segunda bancada para conversas com cientistas brasileiros e brasileiras.
            São ${total} episódios e ${totalHours}h de conversa fora das métricas dos 487 episódios temáticos — aqui com convidado,
            área de atuação, bio, capa oficial e áudio direto do feed.
          </p>

          <div class="interview-overview">
            <article class="forensic-card">
              <div class="zine-card-head">
                <span class="retro-kicker kicker-bib-ink" style="margin:0">A SÉRIE EM NÚMEROS</span>
                <span class="interview-status-pill">${transcriptionPill}</span>
              </div>
              <div class="interview-stat-grid">
                <div class="interview-stat"><strong>${total}</strong><span>convidados</span></div>
                <div class="interview-stat"><strong>${totalHours}h</strong><span>de conversa publicada</span></div>
                <div class="interview-stat"><strong>${avgMinutes} min</strong><span>duração média</span></div>
                <div class="interview-stat"><strong>${escapeHtml(firstMonthYear)}</strong><span>início da série</span></div>
              </div>
            </article>
            <article class="forensic-card">
              <div class="zine-card-head">
                <span class="retro-kicker kicker-lime" style="margin:0">EPISÓDIOS POR ANO</span>
                <span class="interview-range-note">${escapeHtml(firstMonthYear)} → ${escapeHtml(lastYear)}</span>
              </div>
              <div class="interview-timeline" role="img" aria-label="Entrevistas por ano: ${byYear.map((y) => `${y.year}: ${y.count}`).join(", ")}">${yearBars}</div>
            </article>
          </div>

          ${this._renderFieldMap()}
          ${this._renderOriginsPanel()}
          ${this._renderBridgePanel()}

          <div class="interview-filter-row">
            <div class="retro-chip-group" role="group" aria-label="Filtrar entrevistas por ano">${yearChips}</div>
            <span class="interview-count" id="retroInterviewCount">${escapeHtml(this._interviewCountText(visible.length, filtered.length))}</span>
          </div>
          <div id="retroInterviewActiveFilters" class="interview-active-filters" ${this.interviewField === "all" && this.interviewYear === "all" ? "hidden" : ""}>${this._renderInterviewActiveFiltersHtml()}</div>

          <div id="retroInterviewGrid" class="interview-grid">
            ${visible.length ? this._renderInterviewCardsHtml(visible) : `<div class="interview-empty">Nenhuma entrevista encontrada com esses filtros.</div>`}
          </div>

          <div class="interview-footer-row">
            <button type="button" class="btn-zine btn-zine-lime-ghost" id="retroInterviewToggleAll" ${showToggle ? "" : "hidden"}>${this.interviewShowAll ? "Mostrar apenas os 12 mais recentes ↑" : `Mostrar todos os ${filtered.length} convidados ↓`}</button>
            <p class="interview-note">
              Séries paralelas ficam fora das métricas de vozes, citações, conceitos e busca dos 487 episódios temáticos.
              ${
                transcribed > 0
                  ? `${transcribed} entrevistas transcritas alimentam uma camada separada de pontes convidado ↔ tema — sempre relações sugeridas, nunca citações.`
                  : "As transcrições estão planejadas para uma camada separada e não alteram esta retrospectiva."
              }
            </p>
          </div>

          <div class="series-crosslink-row">
            <button type="button" class="btn-zine btn-zine-paper" data-retro-track="theme">← Voltar para os ${this.liveData.episodes} episódios temáticos</button>
          </div>
        </div>
      </section>`;
  }

  _playEpisodeTimestamp(fileId, title, startSec, speaker = "") {
    apiFetch(`/api/recording/${encodeURIComponent(String(fileId))}`)
      .then((rec) => {
        if (rec?.media_url) {
          this.player.playClip({
            title: rec.title || title,
            episodeNumber: rec.episode_number,
            mediaUrl: rec.media_url,
            startSec,
            speaker,
            provenance: "Retrospectiva 10 Anos · Naruhodo",
          });
        } else {
          this.overlays.openEpisode(String(fileId));
        }
      })
      .catch(() => {
        this.overlays.openEpisode(String(fileId));
      });
  }

  async _runInlineSearch(query) {
    const q = (query || "").trim();
    this.searchQuery = q;
    if (!q) {
      this.searchResults = null;
      this._renderSearchSection();
      return;
    }
    try {
      const data = await apiFetch(`/api/search?q=${encodeURIComponent(q)}&mode=hybrid&limit=6`);
      this.searchResults = data;
    } catch {
      this.searchResults = { offline: true, passages: [], references: [] };
    }
    this._renderSearchSection();
  }

  _renderSearchSection() {
    const slot = this.container?.querySelector("#retroSearchResultsSlot");
    if (!slot) return;

    // Default curated showcase when no custom query was executed yet
    if (!this.searchResults) {
      const cov363 = coverImgHtml("363", "Naruhodo #363 — Jejum de dopamina funciona?", "md");
      const cov187 = coverImgHtml("187", "Naruhodo #187 — Por que procrastinamos?", "md");
      slot.innerHTML = `
        <div class="retro-result-grid">
          <article class="retro-res-card">
            <div class="ep-entry-row">
              ${cov363 ? `<button type="button" class="ep-cover-btn" data-open-ep="363" aria-label="Abrir ficha do episódio #363">${cov363}</button>` : ""}
              <div class="ep-entry-body">
                <div class="retro-res-badges">
                  <span class="retro-res-badge retro-res-badge-audio">TRECHO DE ÁUDIO · ALTAY</span>
                  <span class="retro-res-badge retro-res-badge-time">47:03 – 48:10</span>
                </div>
                <h3 class="retro-res-title">Naruhodo #363 — Jejum de dopamina funciona?</h3>
                <p class="retro-res-quote">“...quando a gente fala em mudança de hábitos sustentável, não existe botão de reset — o que funciona é redesenho de contexto e gatilhos ambientais...”</p>
              </div>
            </div>
            <div class="retro-cta-row">
              <button type="button" class="btn-zine btn-zine-primary" data-play-ep="363" data-play-sec="2823" data-play-title="Naruhodo #363 — Jejum de dopamina funciona?" data-play-speaker="Altay">${ICON_PLAY} Ouvir a partir de 47:03</button>
              <button type="button" class="btn-zine btn-zine-paper" data-open-ep="363">Abrir episódio</button>
            </div>
          </article>
          <article class="retro-res-card">
            <div class="ep-entry-row">
              ${cov187 ? `<button type="button" class="ep-cover-btn" data-open-ep="187" aria-label="Abrir episódio #187">${cov187}</button>` : ""}
              <div class="ep-entry-body">
                <div class="retro-res-badges">
                  <span class="retro-res-badge retro-res-badge-audio">TRECHO DO ÁUDIO · MUDANÇA DE HÁBITOS</span>
                  <span class="retro-res-badge retro-res-badge-time">26:47</span>
                </div>
                <h3 class="retro-res-title">Naruhodo #187 — Por que procrastinamos?</h3>
                <p class="retro-res-body">Conversa sobre formação de hábitos, autocontrole, atrito ambiental e regulação emocional — um dos episódios mais citados do acervo.</p>
              </div>
            </div>
            <div class="retro-cta-row">
              <button type="button" class="btn-zine btn-zine-primary" data-play-ep="187" data-play-sec="1607" data-play-title="Naruhodo #187 — Por que procrastinamos?" data-play-speaker="Altay">${ICON_PLAY} Ouvir a partir de 26:47</button>
              <button type="button" class="btn-zine btn-zine-paper" data-open-ep="187">Abrir episódio</button>
            </div>
          </article>
        </div>
        <div class="retro-pagination-bar">
          <span>2 destaques de exemplo · Ideia + palavra exata</span>
          <button type="button" class="retro-pag-link" data-open-full-search="${escapeHtml(this.searchQuery)}">Abrir busca completa →</button>
        </div>`;
      this._bindCardActions(slot);
      return;
    }

    const passages = this.activeFilter === "refs" ? [] : (this.searchResults.passages || []);
    const refs = this.activeFilter === "passages" ? [] : (this.searchResults.references || []);
    const total = passages.length + refs.length;

    if (total === 0) {
      slot.innerHTML = `
        <div class="retro-pagination-bar">
          <span>Nenhum trecho encontrado para “${escapeHtml(this.searchQuery)}”. Tente descrever a pergunta com outras palavras ou abra a busca completa.</span>
          <button type="button" class="retro-pag-link" data-open-full-search="${escapeHtml(this.searchQuery)}">Abrir busca completa →</button>
        </div>`;
      this._bindCardActions(slot);
      return;
    }

    const cards = [];
    if (passages[0]) {
      const p = passages[0];
      const epKey = p.file_id || p.episode_number;
      const cov = coverImgHtml(epKey, p.episode_title || `Naruhodo #${p.episode_number}`, "md");
      cards.push(`
        <article class="retro-res-card">
          <div class="ep-entry-row">
            ${cov ? `<button type="button" class="ep-cover-btn" data-open-ep="${escapeHtml(String(epKey))}" aria-label="Abrir ficha do episódio">${cov}</button>` : ""}
            <div class="ep-entry-body">
              <div class="retro-res-badges">
                <span class="retro-res-badge retro-res-badge-audio">TRECHO DE ÁUDIO${p.speaker ? ` · ${escapeHtml(p.speaker.toUpperCase())}` : ""}</span>
                <span class="retro-res-badge retro-res-badge-time">${formatTime(p.start_sec)} – ${formatTime(p.end_sec)}</span>
              </div>
              <h3 class="retro-res-title">${escapeHtml(p.episode_title || `Naruhodo #${p.episode_number}`)}</h3>
              <p class="retro-res-quote">“${escapeHtml((p.text || p.excerpt || "").slice(0, 210))}...”</p>
            </div>
          </div>
          <div class="retro-cta-row">
            <button type="button" class="btn-zine btn-zine-primary" data-play-ep="${escapeHtml(String(epKey))}" data-play-sec="${Math.floor(p.start_sec || 0)}" data-play-title="${escapeHtml(p.episode_title || "")}" data-play-speaker="${escapeHtml(p.speaker || "")}">${ICON_PLAY} Ouvir a partir de ${formatTime(p.start_sec)}</button>
            <button type="button" class="btn-zine btn-zine-paper" data-open-ep="${escapeHtml(String(epKey))}">Abrir episódio</button>
          </div>
        </article>`);
    }
    if (refs[0]) {
      const r = refs[0];
      const epKey = r.file_id || r.episode_number;
      const cov = coverImgHtml(epKey, r.episode_title || `Naruhodo #${r.episode_number}`, "md");
      cards.push(`
        <article class="retro-res-card">
          <div class="ep-entry-row">
            ${cov ? `<button type="button" class="ep-cover-btn" data-open-ep="${escapeHtml(String(epKey))}" aria-label="Abrir ficha do episódio">${cov}</button>` : ""}
            <div class="ep-entry-body">
              <div class="retro-res-badges">
                <span class="retro-res-badge retro-res-badge-bib">REFERÊNCIA NAS NOTAS</span>
                <span class="retro-res-badge retro-res-badge-time">#${escapeHtml(String(r.episode_number || ""))}</span>
              </div>
              <h3 class="retro-res-title">${escapeHtml(r.episode_title || r.title || "Referência citada")}</h3>
              <p class="retro-res-body">${escapeHtml((r.raw_note_text || r.raw_text || r.excerpt || r.title || "").slice(0, 210))}</p>
            </div>
          </div>
          <div class="retro-cta-row">
            <button type="button" class="btn-zine btn-zine-bib" data-open-ep="${escapeHtml(String(epKey))}">Abrir episódio</button>
          </div>
        </article>`);
    }

    slot.innerHTML = `
      <div class="retro-result-grid">${cards.join("")}</div>
      <div class="retro-pagination-bar">
        <span>Mostrando ${cards.length} de ${total} trechos encontrados para “${escapeHtml(this.searchQuery)}”</span>
        <button type="button" class="retro-pag-link" data-open-full-search="${escapeHtml(this.searchQuery)}">Ver todos na busca completa →</button>
      </div>`;
    this._bindCardActions(slot);
  }

  _bindCardActions(scope) {
    scope.querySelectorAll("[data-play-ep]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._playEpisodeTimestamp(
          btn.dataset.playEp,
          btn.dataset.playTitle,
          Number(btn.dataset.playSec || 0),
          btn.dataset.playSpeaker || ""
        );
      });
    });
    scope.querySelectorAll("[data-open-ep]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.overlays.openEpisode(btn.dataset.openEp);
      });
    });
    scope.querySelectorAll("[data-open-full-search]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.onRunFullSearch(btn.dataset.openFullSearch || this.searchQuery);
      });
    });
  }

  _render() {
    if (!this.container) return;
    this._stopForceAnimations();
    const d = this.liveData;
    const remPct = Math.max(0, 100 - d.altayPct - d.kenPct).toFixed(1).replace(".", ",");
    const topConcept = d.topConcept;
    const arisPct = Math.round((topConcept.episodes / Math.max(1, d.episodes)) * 100);
    const maxConcept = Math.max(140, ...d.concepts.map((c) => c.mentions));
    const topRatio = (topConcept.mentions / Math.max(1, d.concepts[0]?.mentions || 156)).toFixed(1).replace(".", ",");
    const br = d.topBridge;

    const yearBars = d.years
      .slice(-11)
      .map((item, idx) => {
        const hPct = Math.min(100, Math.round((item.avgMin / 60) * 100));
        const showVal = idx === 0 || idx === 4 || idx === d.years.slice(-11).length - 1;
        return `
          <div class="duration-col" title="${item.year}: ${item.avgMin.toFixed(1)} min">
            ${showVal ? `<span class="duration-val">${Math.round(item.avgMin)}m</span>` : ""}
            <div class="duration-bar" style="height:${hPct}%;background:${yearColor(item.year)}"></div>
            <span class="duration-yr">'${String(item.year).slice(-2)}</span>
          </div>`;
      })
      .join("");

    const rhythmHtml = RHYTHM_BLOCKS.map((who, idx) => {
      const startSec = idx * 300;
      const isHead = idx === 9;
      return `<button type="button" class="rhythm-block ${who === "A" ? "rhythm-block-a" : "rhythm-block-k"} ${isHead ? "is-playhead" : ""}" data-rhythm-sec="${startSec}" title="Ir para ${formatTime(startSec)} (${who === "A" ? "Altay" : "Ken"})" aria-label="Bloco ${idx + 1}, ${who === "A" ? "Altay" : "Ken"}, ${formatTime(startSec)}">${who}</button>`;
    }).join("");

    const conceptsHtml = d.concepts
      .map(
        (c) => `
        <div>
          <div class="concept-bar-top">
            <span class="concept-bar-name">${escapeHtml(c.name)}</span>
            <span class="concept-bar-val">${c.mentions}× · ${c.episodes} eps</span>
          </div>
          <div class="concept-bar-track">
            <div class="concept-bar-fill" style="width:${Math.round((c.mentions / maxConcept) * 100)}%;background:${c.color}"></div>
          </div>
        </div>`
      )
      .join("");

    const catchHtml = d.catchphrases.map(
      (c) => `
      <article class="catchphrase-card">
        <div>
          <div class="catch-num">${c.count}×</div>
          <div class="catch-quote">${escapeHtml(c.quote)}</div>
          <div class="catch-desc">${escapeHtml(c.desc)}</div>
        </div>
        <button type="button" class="circle-play-btn" data-open-full-search="${escapeHtml(c.query)}" aria-label="Buscar ocorrências de ${escapeHtml(c.quote)}">${PLAY_SVG}</button>
      </article>`
    ).join("");

    const trailsHtml = STARTER_TRAILS.map((t) => {
      const miniCovers = (t.eps || [])
        .map((eid) => coverImgHtml(eid, `Episódio #${eid}`, "xs", "trail-stack-img"))
        .filter(Boolean)
        .join("");
      return `
      <article class="trail-preview-card">
        <div class="trail-preview-main">
          ${miniCovers ? `<div class="trail-cover-stack" aria-hidden="true">${miniCovers}</div>` : ""}
          <div>
            <div class="retro-kicker kicker-hanko" style="margin-bottom:0.15rem">${escapeHtml(t.kicker)}</div>
            <div class="trail-preview-title">${escapeHtml(t.title)}</div>
            <div class="trail-preview-sub">${escapeHtml(t.sub)}</div>
          </div>
        </div>
        <button type="button" class="circle-play-btn circle-play-dark" data-launch-trail="${escapeHtml(t.topic)}" aria-label="Montar e ouvir trilha ${escapeHtml(t.title)}">${PLAY_SVG}</button>
      </article>`;
    }).join("");

    const showCoverUrl = getShowCoverUrl();
    const milestoneTiles = HERO_MILESTONES.map((m) => {
      const url = getCoverUrl(m.id);
      if (!url) return "";
      return `
        <button type="button" class="hero-cover-tile" data-open-ep="${escapeHtml(m.id)}" title="Naruhodo #${escapeHtml(m.id)} — ${escapeHtml(m.label)} (${m.year})">
          <img src="${escapeHtml(url)}" alt="Capa Naruhodo #${escapeHtml(m.id)} — ${escapeHtml(m.label)}" width="112" height="112" loading="lazy" decoding="async" referrerpolicy="no-referrer">
          <span class="hero-cover-cap">#${escapeHtml(m.id)} · ${m.year}</span>
        </button>`;
    })
      .filter(Boolean)
      .join("");

    const bridgeCovA = coverImgHtml(br.nodeA, `#${br.nodeA} ${br.titleA}`, "sm");
    const bridgeCovB = coverImgHtml(br.nodeB, `#${br.nodeB} ${br.titleB}`, "sm");
    const cov467 = coverImgHtml("467", "Naruhodo #467", "sm");
    const cov160 = coverImgHtml("160", "Naruhodo #160 — A ciência consegue explicar tudo?", "sm");

    const ei = d.editorInterventions;
    const eiSpeeches = ei?.speeches || [];
    const firstSpeech = eiSpeeches[0] || {
      file_id: "112",
      episode_number: 112,
      episode_title: "Naruhodo #112 - Por que as pessoas têm medo de avião?",
      start_sec: 199,
    };
    const lastSpeech = eiSpeeches[eiSpeeches.length - 1] || { file_id: "441", episode_number: 441 };
    const firstEp = firstSpeech.episode_number ?? firstSpeech.file_id ?? "112";
    const lastEp = lastSpeech.episode_number ?? lastSpeech.file_id ?? "441";
    const firstSec = Number(firstSpeech.start_sec || 199);
    const editorSpotlightHtml = ei?.totalSpeeches > 0 ? `
      <article class="editor-spotlight-card">
        <div class="editor-spotlight-copy">
          <p class="retro-kicker" style="color:var(--zine-hanko-text);margin-bottom:0.3rem">BASTIDORES NO MICROFONE · O TERCEIRO ELEMENTO INVISÍVEL</p>
          <h3 class="editor-spotlight-title">Reginaldo Cursino: ${ei.totalSpeeches} aparições faladas do editor</h3>
          <p class="editor-spotlight-body">
            Editor de áudio e sonoplasta do Naruhodo!, Reginaldo raramente larga a mesa de som — mas em ${ei.episodesCount} episódios (do #${escapeHtml(String(firstEp))} ao #${escapeHtml(String(lastEp))}, ~${ei.totalDurationMin} min ao todo) ele entrou no ar para mandar perguntas, contar causos ou responder ao Ken e ao Altay.
          </p>
        </div>
        <div class="editor-spotlight-actions">
          <button type="button" class="btn-zine btn-zine-primary" data-play-ep="${escapeHtml(String(firstSpeech.file_id))}" data-play-sec="${Math.floor(firstSec)}" data-play-title="${escapeHtml(firstSpeech.episode_title || `Naruhodo #${firstEp}`)}" data-play-speaker="Reginaldo Cursino">${ICON_PLAY} Ouvir #${escapeHtml(String(firstEp))} · ${formatTime(firstSec)}</button>
          <button type="button" class="btn-zine btn-zine-paper" data-nav-tab="ciencia" data-nav-target="editorSpeechesCard">Ver todas as ${ei.totalSpeeches} falas →</button>
        </div>
      </article>
    ` : "";

    const themeTrackHtml = `
      <!-- PRÓLOGO · HERO -->
      <section id="retro-prologo" class="retro-band retro-band-ink retro-hero-band">
        <div class="retro-inner">
          <div class="retro-hero-grid">
            <div>
              <h1 class="retro-h1">10 anos perguntando “por quê?”</h1>
              <p class="retro-lead">
                De #1 (7,6 min) sobre chá de camomila a #481 (56 min) sobre limerência: uma década de Ken Fujioka &amp; Altay de Souza
                (2016–2026), com ${d.citationsTotal.toLocaleString("pt-BR")} citações conferidas e pontes invisíveis entre ideias.
              </p>
              <div class="retro-cta-row">
                <button type="button" class="btn-zine btn-zine-primary" data-play-ep="1" data-play-sec="0" data-play-title="Naruhodo #1 — Chá de camomila acalma?" data-play-speaker="Ken">${ICON_PLAY} Ouvir episódio #1</button>
                <button type="button" class="btn-zine btn-zine-ink" data-nav-tab="busca">Buscar no acervo</button>
              </div>
            </div>

            <div class="zine-poster" aria-label="Capa comemorativa de 10 anos do Naruhodo">
              <span class="poster-crop poster-crop-tl" aria-hidden="true">+</span>
              <span class="poster-crop poster-crop-tr" aria-hidden="true">+</span>
              <span class="poster-crop poster-crop-bl" aria-hidden="true">+</span>
              <span class="poster-crop poster-crop-br" aria-hidden="true">+</span>
              <p class="poster-kicker"><span class="b9-slash" aria-hidden="true"></span>ACERVO DE 10 ANOS · B9 / NARUHODO!</p>
              <div class="poster-top-row">
                <img class="poster-show-cover" src="${escapeHtml(showCoverUrl)}" alt="Arte oficial do podcast Naruhodo!" width="124" height="124" decoding="async" referrerpolicy="no-referrer">
                <div class="hanko-seal" aria-hidden="true">
                  <span class="hanko-seal-top">10 ANOS</span>
                  <span class="hanko-seal-mid">NARUHODO</span>
                  <span class="hanko-seal-bot">2016 · 2026</span>
                </div>
              </div>
              <div class="poster-title">10 ANOS DE CIÊNCIA EM VOZ ALTA</div>
              <p class="poster-quote">“O podcast pra quem tem fome de aprender.”</p>
              <div class="poster-foot">${d.episodes} EPISÓDIOS · KEN FUJIOKA &amp; ALTAY DE SOUZA</div>
            </div>
          </div>

          ${
            milestoneTiles
              ? `<div class="hero-cover-strip" aria-label="Capas marcantes da década (clique para abrir)">
                  <div class="hero-cover-strip-head">
                    <span><span class="b9-slash" aria-hidden="true"></span>CAPAS DA DÉCADA · #1 (2016) → #481 (2026)</span>
                    <span class="hero-cover-credit">Ilustrações oficiais de Felipe Cruz / B9 · Clique para abrir o episódio</span>
                  </div>
                  <div class="hero-cover-row">${milestoneTiles}</div>
                </div>`
              : ""
          }

          <div class="archival-ledger" aria-label="Números da década">
            <div class="ledger-cell">
              <div class="ledger-num">${d.episodes}</div>
              <div class="ledger-label">EPISÓDIOS TRANSCRITOS</div>
              <div class="ledger-sub">Regulares #1–#481 + 6 extras</div>
            </div>
            <div class="ledger-cell">
              <div class="ledger-num">${d.hours}h</div>
              <div class="ledger-label">DE ÁUDIO ALINHADO</div>
              <div class="ledger-sub">Busca exata por palavra e segundo</div>
            </div>
            <div class="ledger-cell">
              <div class="ledger-num">${d.citationsTotal.toLocaleString("pt-BR")}</div>
              <div class="ledger-label">CITAÇÕES CONFERIDAS</div>
              <div class="ledger-sub">${d.citationsVerified.toLocaleString("pt-BR")} confirmadas + ${d.citationsAudio} no áudio</div>
            </div>
            <div class="ledger-cell">
              <div class="ledger-num">${d.frameworks}</div>
              <div class="ledger-label">CONCEITOS MAPEADOS</div>
              <div class="ledger-sub">${d.frameworkMentions.toLocaleString("pt-BR")} menções em 10 anos</div>
            </div>
          </div>
        </div>
      </section>

      <!-- CAPÍTULO 01 · A EVOLUÇÃO & AS VOZES -->
      <section id="retro-ch1" class="retro-band retro-band-paper">
        <div class="retro-inner">
          <h2 class="retro-h2">De pílulas de 12 minutos a aulas de 1 hora</h2>
          <p class="retro-lead">
            A duração média cresceu 4,6× entre 2016 e 2026 — e a participação de Altay subiu de ${d.altayFirstYearPct}% para ${d.altayLastYearPct}% à medida que o programa ganhou profundidade científica.
          </p>

          <div class="retro-two-col">
            <article class="zine-card">
              <div class="zine-card-head">
                <span class="zine-card-kicker">DURAÇÃO MÉDIA POR ANO (MIN)</span>
                <span class="zine-card-meta-altay">ALTAY: ${d.altayFirstYearPct}% ('16) → ${d.altayLastYearPct}% ('26)</span>
              </div>
              <div class="duration-chart-wrap">
                <div class="duration-y-axis" aria-hidden="true"><span>60m</span><span>30m</span><span>0m</span></div>
                <div class="duration-bars">${yearBars}</div>
              </div>
              <p class="zine-caption">Mais curto: #1 Chá de camomila (7,6 min) · Mais longo regular: #450 IA &amp; Cognição (59,0 min) · Escala calibrada a partir de zero.</p>
            </article>

            <article class="zine-card">
              <span class="zine-card-kicker">ALTAY DE SOUZA × KEN FUJIOKA · DIVISÃO DE FALA</span>
              <div class="hosts-split">
                <div class="host-tile host-tile-altay">
                  <div class="host-name">ALTAY DE SOUZA</div>
                  <div class="host-pct">${d.altayPct.toFixed(1).replace(".", ",")}%</div>
                  <div class="host-wpm">${d.altayWpm.toFixed(1).replace(".", ",")} palavras/min · Síntese científica</div>
                </div>
                <div class="host-tile host-tile-ken">
                  <div class="host-name">KEN FUJIOKA</div>
                  <div class="host-pct">${d.kenPct.toFixed(1).replace(".", ",")}%</div>
                  <div class="host-wpm">${d.kenWpm.toFixed(1).replace(".", ",")} palavras/min · Curiosidade &amp; ponte</div>
                </div>
              </div>
              <p class="remainder-note">Restante ${remPct}%: vinhetas, pausas e falas de ouvintes/convidados (soma = 100%).</p>
              <div>
                <div class="rhythm-head">
                  <span>RITMO DO EP #363 (54:13) · BLOCOS DE 5 MIN</span>
                  <span>A Altay · K Ken · <span class="playhead-key">┃</span> Em 47:03</span>
                </div>
                <div class="rhythm-blocks">${rhythmHtml}</div>
                <div class="rhythm-ticks"><span>00:00</span><span>15:00</span><span>30:00</span><span>45:00</span><span>54:13</span></div>
              </div>
              <p class="zine-caption">Clique em qualquer bloco de 5 min (A = Altay · K = Ken) para saltar direto para esse momento no áudio.</p>
            </article>
          </div>
          ${editorSpotlightHtml}
        </div>
      </section>

      <!-- CAPÍTULO 02 · O DNA CIENTÍFICO -->
      <section id="retro-ch2" class="retro-band retro-band-cobalt">
        <div class="retro-inner">
          <div class="cobalt-grid">
            <article class="cobalt-card cobalt-card-peak">
              <div class="aristotle-num">${topConcept.mentions}×</div>
              <h2 class="aristotle-title">${escapeHtml(topConcept.name)}</h2>
              <p class="aristotle-body">
                Citada em ${topConcept.episodes} de ${d.episodes} episódios (${arisPct}% do acervo) — a lente central com que Altay separa causa material, formal, eficiente e final.
              </p>
              <p class="aristotle-quote">“Antes de perguntar ‘o quê’, pergunte ‘por que existe assim’.”</p>
              <div class="retro-cta-row" style="align-items:center">
                ${cov160 ? `<button type="button" class="ep-cover-btn" data-open-ep="160" aria-label="Abrir ficha do episódio #160">${cov160}</button>` : ""}
                <button type="button" class="btn-zine btn-zine-primary" data-play-ep="160" data-play-sec="1767" data-play-title="Naruhodo #160 — A ciência consegue explicar tudo? (Parte 2)" data-play-speaker="Altay">${ICON_PLAY} Ouvir no #160 · 29:27</button>
                <button type="button" class="btn-zine btn-zine-ink" data-nav-tab="ciencia">Ver todos os conceitos</button>
              </div>
            </article>

            <article class="cobalt-card">
              <div>
                <p class="retro-kicker" style="color:#dbe4ff;margin-bottom:0.35rem">OUTROS 6 CONCEITOS MAIS CITADOS · ESCALA ZERO → ${maxConcept}×</p>
                <p style="font-size:0.84rem;color:#a8b8e8;margin:0 0 1.15rem">Aristóteles (${topConcept.mentions}×) é ${topRatio}× maior que o 2º colocado; barras abaixo calibradas proporcionalmente a partir de zero.</p>
                <div class="concept-bar-list">${conceptsHtml}</div>
              </div>
            </article>
          </div>

          <div class="catchphrase-divider"></div>
          <p class="retro-kicker kicker-lime">BORDÕES DA DÉCADA (ORDEM DECRESCENTE) · CLIQUE PARA EXPLORAR</p>
          <div class="catchphrase-grid">${catchHtml}</div>
        </div>
      </section>

      <!-- CAPÍTULO 03 · A REDE SECRETA -->
      <section id="retro-ch3" class="retro-band retro-band-ink">
        <div class="retro-inner">
          <h2 class="retro-h2">${d.verifiedPct}% das citações confirmadas — e +${d.citationsAudio} novas descobertas</h2>
          <p class="retro-lead">
            Partindo do mapa original de Patrick Natan, cruzamos todas as ${d.episodes} transcrições e notas para conferir citações, revelar episódios com temas irmãos nunca citados e unir programas que usam os mesmos estudos.
          </p>

          <div class="layer-filter-bar" role="group" aria-label="Filtrar camadas da constelação">
            <button type="button" class="layer-pill-btn layer-pill-cit" data-layer="cit" aria-pressed="${this.layers.cit}">${this.layers.cit ? "✓ " : ""}━━ Citações confirmadas (${d.citationsVerified.toLocaleString("pt-BR")})</button>
            <button type="button" class="layer-pill-btn layer-pill-aud" data-layer="aud" aria-pressed="${this.layers.aud}">${this.layers.aud ? "✓ " : ""}+ Descobertas no áudio (+${d.citationsAudio})</button>
            <button type="button" class="layer-pill-btn layer-pill-brg" data-layer="brg" aria-pressed="${this.layers.brg}">${this.layers.brg ? "✓ " : ""}┅┅ Temas irmãos (${d.bridgesCount})</button>
            <button type="button" class="layer-pill-btn layer-pill-coc" data-layer="coc" aria-pressed="${this.layers.coc}">${this.layers.coc ? "✓ " : ""}··· Mesmo estudo citado (${d.cocitationWorks})</button>
          </div>

          <div class="network-grid">
            <div class="constellation-card">
              <div class="constellation-top">
                <span class="zine-card-kicker" style="color:var(--viz-hud-muted)">UNIVERSO DE ${d.episodes} EPISÓDIOS · 6 DESTAQUES (CLIQUE PARA ABRIR)</span>
                <button type="button" class="btn-zine btn-zine-ink" style="min-height:34px;padding:0.25rem 0.75rem" data-nav-tab="grafo">Explorar mapa completo ↗</button>
              </div>
              <div id="retroConstellationSlot">${buildConstellationSvg(this.layers, br)}</div>
            </div>

            <div class="forensic-stack">
              <article class="forensic-card forensic-card-bridge">
                <p class="retro-kicker" style="color:var(--stage-bridge);margin:0">TEMAS IRMÃOS SEM CITAÇÃO · ${d.bridgesCount} PARES NO ACERVO</p>
                ${
                  bridgeCovA && bridgeCovB
                    ? `<div class="cover-pair">
                        <button type="button" class="ep-cover-btn" data-open-ep="${escapeHtml(br.nodeA)}" aria-label="Abrir #${escapeHtml(br.nodeA)}">${bridgeCovA}</button>
                        <span class="cover-pair-sep" aria-hidden="true">×</span>
                        <button type="button" class="ep-cover-btn" data-open-ep="${escapeHtml(br.nodeB)}" aria-label="Abrir #${escapeHtml(br.nodeB)}">${bridgeCovB}</button>
                      </div>`
                    : ""
                }
                <h3 class="forensic-title">#${escapeHtml(br.nodeA)} ${escapeHtml(br.titleA)} × #${escapeHtml(br.nodeB)} ${escapeHtml(br.titleB)}</h3>
                <p class="forensic-body">Nunca se citaram diretamente nas notas ou no áudio, mas exploram a mesma base científica e se complementam como continuação natural.</p>
                <div>
                  <button type="button" class="btn-zine btn-zine-bridge" data-focus-node="${escapeHtml(br.nodeA)}">Ver no mapa →</button>
                </div>
              </article>

              <article class="forensic-card forensic-card-audit">
                <div class="zine-card-head">
                  <span class="retro-kicker kicker-bib-ink" style="margin:0">ACHADO NO ÁUDIO · EPISÓDIO #467</span>
                  <span class="hanko-audit-stamp">CONFERIDO NO ÁUDIO</span>
                </div>
                <div class="ep-entry-row">
                  ${cov467 ? `<button type="button" class="ep-cover-btn" data-open-ep="467" aria-label="Abrir episódio #467">${cov467}</button>` : ""}
                  <div class="ep-entry-body">
                    <h3 class="forensic-title">Áudio corrigiu notas duplicadas na descrição</h3>
                    <p class="forensic-body">As notas oficiais do #467 repetiram por engano as referências do #466 — ouvindo as falas, recuperamos as 3 citações reais (#133, #155, #377).</p>
                  </div>
                </div>
                <p class="forensic-credit">Baseado no mapa original de Patrick Natan · +${d.citationsAudio} conexões inéditas.</p>
              </article>
            </div>
          </div>
        </div>
      </section>

      <!-- CAPÍTULO 04 · ARQUIVO VIVO, BUSCA & TRILHAS -->
      <section id="retro-ch4" class="retro-band retro-band-paper">
        <div class="retro-inner">
          <h2 class="retro-h2">Pergunte em português natural. Ouça no segundo exato.</h2>

          <form id="retroSearchForm" class="retro-search-bar" role="search">
            <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true"><circle cx="9" cy="9" r="6" stroke="var(--zine-text-paper-muted)" stroke-width="1.8"/><path d="M13.8 13.8L18 18" stroke="var(--zine-text-paper-muted)" stroke-width="1.8" stroke-linecap="round"/></svg>
            <label for="retroSearchInput" class="sr-only">Buscar trechos e referências do Naruhodo</label>
            <input id="retroSearchInput" type="search" value="${escapeHtml(this.searchQuery)}" placeholder="Ex.: mudança de hábitos, sono, efeito placebo..." autocomplete="off">
            <button type="button" id="retroClearSearchBtn" class="retro-chip">✕ Limpar</button>
            <button type="submit" class="btn-zine btn-zine-primary" style="min-height:40px">Buscar</button>
          </form>

          <div class="retro-filter-row">
            <div class="retro-chip-group" role="group" aria-label="Filtrar tipo de resultado">
              <button type="button" class="retro-chip ${this.activeFilter === "all" ? "active" : ""}" data-rfilter="all">Todos</button>
              <button type="button" class="retro-chip ${this.activeFilter === "passages" ? "active" : ""}" data-rfilter="passages">Trechos de áudio</button>
              <button type="button" class="retro-chip ${this.activeFilter === "refs" ? "active" : ""}" data-rfilter="refs">Artigos &amp; livros</button>
            </div>
            <span class="zine-card-kicker">Ideia + palavra exata · Atalho Ctrl/⌘+K</span>
          </div>

          <div id="retroSearchResultsSlot"></div>

          <p class="retro-kicker" style="color:var(--zine-text-paper-muted);margin-top:0.5rem">TRILHAS DE ESTUDO PRONTAS · ÁUDIO EM SEQUÊNCIA</p>
          <div class="trails-preview-grid">${trailsHtml}</div>
        </div>
      </section>

      ${this._renderThemeBridge()}
    `;

    const trackHtml = this.track === "interviews" ? this._renderInterviewTrack() : themeTrackHtml;

    this.container.innerHTML = `${this._renderSeriesSwitcher()}${trackHtml}`;

    this._bindEvents();
    this._renderSearchSection();
    this._startForceAnimations();
  }

  _bindEvents() {
    if (!this.container) return;

    this.container.querySelector("#retroOpenStoriesBtn")?.addEventListener("click", () => {
      this.onOpenStories?.();
    });

    this.container.querySelectorAll("[data-retro-track]").forEach((btn) => {
      btn.addEventListener("click", () => this._setTrack(btn.dataset.retroTrack));
    });

    this.container.querySelectorAll("[data-nav-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const targetId = btn.dataset.navTarget;
        this.onNavigateTab?.(btn.dataset.navTab);
        if (targetId) {
          setTimeout(() => {
            document.getElementById(targetId)?.scrollIntoView({ behavior: "smooth", block: "start" });
          }, 280);
        }
      });
    });

    this.container.querySelectorAll("[data-focus-node]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.onNavigateToGraphNode?.(btn.dataset.focusNode);
      });
    });

    this.container.querySelectorAll("[data-launch-trail]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.onLaunchTrail?.(btn.dataset.launchTrail);
      });
    });

    this.container.querySelectorAll("[data-rhythm-sec]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._playEpisodeTimestamp("363", "Naruhodo #363 — Jejum de dopamina funciona?", Number(btn.dataset.rhythmSec || 0), "Altay & Ken");
      });
    });

    this.container.querySelectorAll("[data-layer]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.dataset.layer;
        this.layers[key] = !this.layers[key];
        btn.setAttribute("aria-pressed", String(this.layers[key]));
        const raw = btn.textContent.replace(/^✓\s*/, "");
        btn.textContent = this.layers[key] ? `✓ ${raw}` : raw;
        const slot = this.container.querySelector("#retroConstellationSlot");
        if (slot) {
          slot.innerHTML = buildConstellationSvg(this.layers, this.liveData.topBridge);
          this._bindConstellationNodes(slot);
          this._startForceAnimations();
        }
      });
    });

    this._bindConstellationNodes(this.container);
    this._bindCardActions(this.container);

    this.container.querySelectorAll("[data-interview-year]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.interviewYear = btn.dataset.interviewYear || "all";
        this.container.querySelectorAll("[data-interview-year]").forEach((b) => {
          const active = b === btn;
          b.classList.toggle("active", active);
          b.setAttribute("aria-pressed", String(active));
        });
        this._updateFieldMapState();
        this._updateInterviewGrid();
      });
    });

    this.container.querySelectorAll("[data-interview-field]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const field = btn.dataset.interviewField || "all";
        this.interviewField = this.interviewField === field ? "all" : field;
        this._updateFieldMapState();
        this._updateInterviewGrid();
      });
    });

    this.container.querySelectorAll("[data-field-cluster]").forEach((cluster) => {
      cluster.addEventListener("click", () => {
        const field = cluster.dataset.fieldCluster || "all";
        if (!INTERVIEW_FIELDS[field]) return;
        this.interviewField = this.interviewField === field ? "all" : field;
        this._updateFieldMapState();
        this._updateInterviewGrid();
      });
    });

    this.container.querySelector("#retroInterviewToggleAll")?.addEventListener("click", () => {
      this.interviewShowAll = !this.interviewShowAll;
      this._updateInterviewGrid();
    });
    const interviewGrid = this.container.querySelector("#retroInterviewGrid");
    if (interviewGrid) this._bindInterviewActions(interviewGrid);
    const fieldMapEl = this.container.querySelector("#retroFieldMap");
    if (fieldMapEl) this._bindInterviewActions(fieldMapEl);
    this._bindInstitutionControls();
    this._updateFieldMapState();
    this._updateInterviewActiveFilters();

    this.container.querySelectorAll("[data-bridge-concept]").forEach((btn) => {
      btn.addEventListener("click", () => this._updateBridgePanel(btn.dataset.bridgeConcept));
    });
    const bridgeDetail = this.container.querySelector("#retroBridgeDetail");
    if (bridgeDetail) this._bindBridgeActions(bridgeDetail);

    const form = this.container.querySelector("#retroSearchForm");
    const input = this.container.querySelector("#retroSearchInput");
    form?.addEventListener("submit", (e) => {
      e.preventDefault();
      this._runInlineSearch(input?.value || "");
    });
    this.container.querySelector("#retroClearSearchBtn")?.addEventListener("click", () => {
      if (input) input.value = "";
      this.searchQuery = "";
      this.searchResults = null;
      this._renderSearchSection();
      input?.focus();
    });
    this.container.querySelectorAll("[data-rfilter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.activeFilter = btn.dataset.rfilter;
        this.container.querySelectorAll("[data-rfilter]").forEach((b) => b.classList.toggle("active", b === btn));
        this._renderSearchSection();
      });
    });
  }

  _bindConstellationNodes(scope) {
    scope.querySelectorAll(".constellation-node").forEach((node) => {
      const open = () => this.overlays.openEpisode(node.dataset.nodeId);
      node.addEventListener("click", open);
      node.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          open();
        }
      });
    });
  }
}
