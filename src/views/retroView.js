import { coverImgHtml, getCoverUrl, getShowCoverUrl, onCoversReady } from "../covers.js";
import { defaultLiveStats, loadLiveStats } from "../liveStats.js";
import { ICON_PLAY, apiFetch, escapeHtml, formatTime } from "../utils.js";

const YEAR_RAMP = [
  "#94a3b8", "#7b8fb2", "#647ca8", "#4e6aa0", "#3b5998",
  "#2e4da0", "#2548b0", "#1f44be", "#1d46cc", "#1d4ed8", "#14266b",
];

const RHYTHM_BLOCKS = ["K", "K", "A", "A", "K", "A", "A", "A", "K", "A", "A"];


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

function buildConstellationSvg(layers, br) {
  let seed = 42;
  const rnd = () => {
    seed = (seed * 1664525 + 1013904223) % 4294967296;
    return seed / 4294967296;
  };
  const stars = [];
  for (let i = 0; i < 110; i++) {
    const a = rnd() * Math.PI * 2;
    const r = Math.sqrt(rnd());
    stars.push([390 + Math.cos(a) * r * 350, 185 + Math.sin(a) * r * 145, 2 + rnd() * 2.5, i % 5 === 0 ? "#60a5fa" : "#a8b0c0"]);
  }
  const starMarkup = stars
    .map(([x, y, r, c]) => `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${r.toFixed(1)}" fill="${c}" opacity="0.22"/>`)
    .join("");

  const edges = [
    { key: "cit", x1: 145, y1: 148, x2: 382, y2: 96, stroke: "#60a5fa", dash: "" },
    { key: "cit", x1: 382, y1: 96, x2: 632, y2: 148, stroke: "#60a5fa", dash: "" },
    { key: "aud", x1: 382, y1: 96, x2: 404, y2: 222, stroke: "#34d399", dash: "" },
    { key: "coc", x1: 145, y1: 148, x2: 196, y2: 288, stroke: "#fbbf24", dash: 'stroke-dasharray="3 5"' },
    { key: "brg", x1: 196, y1: 288, x2: 608, y2: 288, stroke: "#c084fc", dash: 'stroke-dasharray="8 6"' },
  ];
  const edgeMarkup = edges
    .filter((e) => layers[e.key])
    .map((e) => `<line x1="${e.x1}" y1="${e.y1}" x2="${e.x2}" y2="${e.y2}" stroke="${e.stroke}" stroke-width="2.5" ${e.dash} opacity="0.92"/>`)
    .join("");

  const clip = (s) => (String(s || "").length > 24 ? `${String(s).slice(0, 23).trimEnd()}…` : String(s || ""));
  const idA = br?.nodeA || "83";
  const idB = br?.nodeB || "123";
  const lblA = `#${idA} · ${clip(br?.titleA || "O que são sonhos?")}`;
  const lblB = `#${idB} · ${clip(br?.titleB || "Como funciona o sono?")}`;

  const nodes = [
    { id: "363", x: 145, y: 148, r: 21, fill: "#60a5fa", lbl: "#363 · Jejum de dopamina", lx: 145, ly: 112 },
    { id: "155", x: 382, y: 96, r: 25, fill: "#d9f99d", lbl: "#155 · Resgatado no áudio (#467)", lx: 382, ly: 56 },
    { id: "450", x: 632, y: 148, r: 19, fill: "#60a5fa", lbl: "#450 · IA & Cognição", lx: 632, ly: 114 },
    { id: "467", x: 404, y: 222, r: 19, fill: "#34d399", lbl: "#467 · Áudio resgatou +3", lx: 520, ly: 226 },
    { id: idA, x: 196, y: 288, r: 21, fill: "#c084fc", lbl: lblA, lx: 196, ly: 332 },
    { id: idB, x: 608, y: 288, r: 21, fill: "#c084fc", lbl: lblB, lx: 608, ly: 332 },
  ];
  const nodeMarkup = nodes
    .map(
      (n) => `
      <g class="constellation-node" data-node-id="${n.id}" tabindex="0" role="button" aria-label="Abrir episódio ${escapeHtml(n.lbl)}">
        <circle cx="${n.x}" cy="${n.y}" r="${n.r + 8}" fill="${n.fill}" opacity="0.16"/>
        <circle cx="${n.x}" cy="${n.y}" r="${n.r}" fill="${n.fill}" stroke="#0f1115" stroke-width="2"/>
        <text x="${n.x}" y="${n.y + 4}" text-anchor="middle" fill="#0f1115" font-family="JetBrains Mono, monospace" font-size="11" font-weight="700">#${n.id}</text>
        <text x="${n.lx}" y="${n.ly}" text-anchor="middle" fill="#f6f1e6" font-family="JetBrains Mono, monospace" font-size="10.5" font-weight="700">${escapeHtml(n.lbl)}</text>
      </g>`
    )
    .join("");

  return `<svg class="constellation-svg" viewBox="0 0 780 360" role="img" aria-label="Constelação de 487 episódios com 6 nós em destaque">${starMarkup}${edgeMarkup}${nodeMarkup}</svg>`;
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
    this.searchQuery = "metodologias de mudança de hábitos";
    this.searchResults = null;
    this.liveData = defaultLiveStats();

    this._render();
    this._hydrateLiveData();
    onCoversReady(() => this._render());
  }

  async _hydrateLiveData() {
    try {
      this.liveData = await loadLiveStats();
      this._render();
    } catch {
      // Keep calibrated archival defaults when API is offline
    }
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
              <button type="button" class="btn-zine btn-zine-paper" data-open-ep="363">Ver episódio</button>
            </div>
          </article>
          <article class="retro-res-card">
            <div class="ep-entry-row">
              ${cov187 ? `<button type="button" class="ep-cover-btn" data-open-ep="187" aria-label="Abrir ficha do episódio #187">${cov187}</button>` : ""}
              <div class="ep-entry-body">
                <div class="retro-res-badges">
                  <span class="retro-res-badge retro-res-badge-bib">ARTIGO CITADO · MUDANÇA DE HÁBITOS</span>
                  <span class="retro-res-badge retro-res-badge-time">26:47</span>
                </div>
                <h3 class="retro-res-title">Naruhodo #187 — Por que procrastinamos?</h3>
                <p class="retro-res-body">Revisão sobre formação de hábitos, autocontrole, fricção ambiental e regulação emocional — um dos episódios mais conectados do acervo.</p>
              </div>
            </div>
            <div class="retro-cta-row">
              <button type="button" class="btn-zine btn-zine-bib" data-play-ep="187" data-play-sec="1607" data-play-title="Naruhodo #187 — Por que procrastinamos?" data-play-speaker="Altay">${ICON_PLAY} Ouvir trecho · 26:47</button>
              <button type="button" class="btn-zine btn-zine-paper" data-open-ep="187">Ver episódio</button>
            </div>
          </article>
        </div>
        <div class="retro-pagination-bar">
          <span>Mostrando 2 destaques para “${escapeHtml(this.searchQuery)}” · Busca por ideia + palavra exata</span>
          <button type="button" class="retro-pag-link" data-open-full-search="${escapeHtml(this.searchQuery)}">VER TODOS OS RESULTADOS NA BUSCA COMPLETA →</button>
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
          <button type="button" class="retro-pag-link" data-open-full-search="${escapeHtml(this.searchQuery)}">ABRIR BUSCA COMPLETA →</button>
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
            <button type="button" class="btn-zine btn-zine-paper" data-open-ep="${escapeHtml(String(epKey))}">Ver episódio</button>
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
            <button type="button" class="btn-zine btn-zine-bib" data-open-ep="${escapeHtml(String(epKey))}">VER REFERÊNCIA NO EPISÓDIO</button>
          </div>
        </article>`);
    }

    slot.innerHTML = `
      <div class="retro-result-grid">${cards.join("")}</div>
      <div class="retro-pagination-bar">
        <span>Mostrando ${cards.length} de ${total} resultados carregados para “${escapeHtml(this.searchQuery)}” · Busca por ideia + palavra exata</span>
        <button type="button" class="retro-pag-link" data-open-full-search="${escapeHtml(this.searchQuery)}">VER TODOS NA BUSCA COMPLETA →</button>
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
            <div class="duration-bar" style="height:${hPct}%;background:${YEAR_RAMP[idx % YEAR_RAMP.length]}"></div>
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

    this.container.innerHTML = `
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
                <a href="#retro-ch1" class="btn-zine btn-zine-ink">Ler retrospectiva ↓</a>
                <button type="button" class="btn-zine btn-zine-lime-ghost" id="retroOpenStoriesBtn">Abrir Stories (9:16)</button>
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
              <div class="poster-title">ANOS DE CIÊNCIA EM VOZ ALTA</div>
              <p class="poster-quote">“O podcast pra quem tem fome de aprender.”</p>
              <div class="poster-foot">${d.episodes} EPISÓDIOS · KEN FUJIOKA &amp; ALTAY DE SOUZA</div>
            </div>
          </div>

          ${
            milestoneTiles
              ? `<div class="hero-cover-strip" aria-label="Capas marcantes da década (clique para abrir)">
                  <div class="hero-cover-strip-head">
                    <span><span class="b9-slash" aria-hidden="true"></span>CAPAS DA DÉCADA · #1 (2016) → #481 (2026)</span>
                    <span class="hero-cover-credit">Ilustrações oficiais de Felipe Cruz / B9 · Clique para ouvir</span>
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
        </div>
      </section>

      <!-- CAPÍTULO 02 · O DNA CIENTÍFICO -->
      <section id="retro-ch2" class="retro-band retro-band-cobalt">
        <div class="retro-inner">
          <div class="cobalt-grid">
            <article class="cobalt-card cobalt-card-peak">
              <div class="aristotle-num">${topConcept.mentions}×</div>
              <h2 class="aristotle-title">As ${escapeHtml(topConcept.name)}</h2>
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
                <span class="zine-card-kicker" style="color:var(--zine-text-ink-muted)">UNIVERSO DE ${d.episodes} EPISÓDIOS · 6 DESTAQUES (CLIQUE PARA ABRIR)</span>
                <button type="button" class="btn-zine btn-zine-ink" style="min-height:34px;padding:0.25rem 0.75rem" data-nav-tab="grafo">EXPLORAR MAPA COMPLETO ↗</button>
              </div>
              <div id="retroConstellationSlot">${buildConstellationSvg(this.layers, br)}</div>
            </div>

            <div class="forensic-stack">
              <article class="forensic-card forensic-card-bridge">
                <p class="retro-kicker" style="color:var(--zine-bridge-ink);margin:0">TEMAS IRMÃOS SEM CITAÇÃO · ${d.bridgesCount} PARES NO ACERVO</p>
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
                  <button type="button" class="btn-zine btn-zine-bridge" data-focus-node="${escapeHtml(br.nodeA)}">VER NO MAPA →</button>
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
            <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true"><circle cx="9" cy="9" r="6" stroke="#524d46" stroke-width="1.8"/><path d="M13.8 13.8L18 18" stroke="#524d46" stroke-width="1.8" stroke-linecap="round"/></svg>
            <label for="retroSearchInput" class="sr-only">Buscar trechos e referências do Naruhodo</label>
            <input id="retroSearchInput" type="search" value="${escapeHtml(this.searchQuery)}" placeholder="Descreva uma ideia ou pergunta..." autocomplete="off">
            <button type="button" id="retroClearSearchBtn" class="retro-chip">✕ Limpar</button>
            <button type="submit" class="btn-zine btn-zine-primary" style="min-height:40px">BUSCAR</button>
          </form>

          <div class="retro-filter-row">
            <div class="retro-chip-group" role="group" aria-label="Filtrar tipo de resultado">
              <button type="button" class="retro-chip ${this.activeFilter === "all" ? "active" : ""}" data-rfilter="all">Todos</button>
              <button type="button" class="retro-chip ${this.activeFilter === "passages" ? "active" : ""}" data-rfilter="passages">Trechos de áudio</button>
              <button type="button" class="retro-chip ${this.activeFilter === "refs" ? "active" : ""}" data-rfilter="refs">Artigos &amp; livros</button>
            </div>
            <span class="zine-card-kicker">Busca por ideia + palavra exata · Atalho ⌘K</span>
          </div>

          <div id="retroSearchResultsSlot"></div>

          <p class="retro-kicker" style="color:var(--zine-text-paper-muted);margin-top:0.5rem">TRILHAS DE ESTUDO PRONTAS · ÁUDIO EM SEQUÊNCIA</p>
          <div class="trails-preview-grid">${trailsHtml}</div>
        </div>
      </section>
    `;

    this._bindEvents();
    this._renderSearchSection();
  }

  _bindEvents() {
    if (!this.container) return;

    this.container.querySelector("#retroOpenStoriesBtn")?.addEventListener("click", () => {
      this.onOpenStories?.();
    });

    this.container.querySelectorAll("[data-nav-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.onNavigateTab?.(btn.dataset.navTab);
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
        }
      });
    });

    this._bindConstellationNodes(this.container);
    this._bindCardActions(this.container);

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
