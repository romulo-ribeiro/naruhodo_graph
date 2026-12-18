import { ICON_PLAY, apiFetch, escapeHtml, evidenceTierLabel, formatTime } from "../utils.js";

function renderHorizontalBars(items, valueKey = "count", labelKey = "name", color = "#14266b") {
  if (!items || items.length === 0) return `<p class="muted-sm">Sem dados disponíveis.</p>`;
  const maxVal = Math.max(1, ...items.map((it) => Number(it[valueKey] || 0)));
  return `
    <div class="hbar-list">
      ${items.slice(0, 10).map((it) => {
        const val = Number(it[valueKey] || 0);
        const pct = Math.max(3, Math.round((val / maxVal) * 100));
        return `
          <div class="hbar-row">
            <div class="hbar-label" title="${escapeHtml(it[labelKey])}">${escapeHtml(it[labelKey])}</div>
            <div class="hbar-track"><div class="hbar-fill" style="width:${pct}%;background:${color}"></div></div>
            <div class="hbar-val">${val}</div>
          </div>
        `;
      }).join("")}
    </div>
  `;
}

function renderVerticalBarSvg(items, labelKey, valueKey, color = "#14266b") {
  if (!items || items.length === 0) return `<p class="muted-sm">Sem dados disponíveis.</p>`;
  const width = 520;
  const height = 190;
  const padL = 36;
  const padR = 12;
  const padT = 18;
  const padB = 34;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;
  const maxVal = Math.max(1, ...items.map((d) => Number(d[valueKey] || 0)));
  const slot = plotW / items.length;
  const barW = Math.max(10, slot * 0.65);

  const bars = items.map((d, i) => {
    const val = Number(d[valueKey] || 0);
    const bh = (val / maxVal) * plotH;
    const x = padL + i * slot + (slot - barW) / 2;
    const y = padT + plotH - bh;
    const lbl = String(d[labelKey] ?? "");
    return `
      <g>
        <rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${bh.toFixed(1)}" rx="2" fill="${color}" />
        <text x="${(x + barW / 2).toFixed(1)}" y="${(y - 4).toFixed(1)}" text-anchor="middle" font-size="10" fill="#141414" font-family="JetBrains Mono, monospace">${val}</text>
        <text x="${(x + barW / 2).toFixed(1)}" y="${height - 10}" text-anchor="middle" font-size="10" fill="#524d46" font-family="JetBrains Mono, monospace">${escapeHtml(lbl)}</text>
      </g>
    `;
  }).join("");

  return `
    <svg viewBox="0 0 ${width} ${height}" class="chart-svg" role="img">
      <line x1="${padL}" y1="${padT + plotH}" x2="${width - padR}" y2="${padT + plotH}" stroke="#cbd5e1" />
      ${bars}
    </svg>
  `;
}

export class ScienceView {
  constructor({ player, overlays }) {
    this.player = player;
    this.overlays = overlays;

    this.scienceRoot = document.getElementById("scienceStatsSection");
    this.dynamicsRoot = document.getElementById("speakerDynamicsSection");
    this.lifelinesRoot = document.getElementById("conceptLifelinesSection");
    this.refreshBtn = document.getElementById("scienceRefreshBtn");

    this.loaded = false;
    this.lifelinesData = null;
    this.activeCategory = "all";

    this.refreshBtn?.addEventListener("click", () => this.load());
  }

  async activate() {
    if (!this.loaded) {
      await this.load();
    }
  }

  async load() {
    this.scienceRoot.innerHTML = `<div class="loading-box">Carregando estudos citados...</div>`;
    this.dynamicsRoot.innerHTML = `<div class="loading-box">Carregando dinâmica Ken & Altay...</div>`;
    this.lifelinesRoot.innerHTML = `<div class="loading-box">Carregando ideias recorrentes...</div>`;

    const [sciRes, dynRes, lifeRes] = await Promise.allSettled([
      apiFetch("/api/stats/science"),
      apiFetch("/api/stats/dynamics"),
      apiFetch("/api/lifelines"),
    ]);

    this.loaded = true;

    if (sciRes.status === "fulfilled") {
      this._renderScience(sciRes.value);
    } else {
      this.scienceRoot.innerHTML = `<div class="empty-state">Não foi possível carregar os estudos citados agora.</div>`;
    }

    if (dynRes.status === "fulfilled") {
      this._renderDynamics(dynRes.value);
    } else {
      this.dynamicsRoot.innerHTML = `<div class="empty-state">Não foi possível carregar os dados da conversa agora.</div>`;
    }

    if (lifeRes.status === "fulfilled") {
      this.lifelinesData = lifeRes.value;
      this._renderLifelines(lifeRes.value);
    } else {
      this.lifelinesRoot.innerHTML = `<div class="empty-state">Não foi possível carregar as ideias recorrentes agora.</div>`;
    }
  }

  _renderScience(data) {
    if (!data?.available) {
      this.scienceRoot.innerHTML = `
        <div class="pending-card compact">
          <h3>Estudos citados ainda em preparação</h3>
          <p class="muted-sm">Volte em breve para conferir os periódicos, áreas e tipos de estudo mais citados no podcast.</p>
        </div>
      `;
      return;
    }

    const s = data.summary || {};
    const tiers = (data.evidence_tiers || []).map((t) => ({
      ...t,
      displayLabel: t.label || evidenceTierLabel(t.tier),
    }));

    this.scienceRoot.innerHTML = `
      <div class="kpi-grid">
        <div class="kpi-card">
          <div class="kpi-val">${(s.total_references ?? 0).toLocaleString("pt-BR")}</div>
          <div class="kpi-lbl">Referências nas notas</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-val">${(s.unique_works ?? 0).toLocaleString("pt-BR")}</div>
          <div class="kpi-lbl">Obras únicas identificadas</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-val">${(s.enriched_papers ?? 0).toLocaleString("pt-BR")}</div>
          <div class="kpi-lbl">Artigos científicos catalogados</div>
        </div>
      </div>

      <div class="two-col-charts">
        <div class="card">
          <h3 class="card-title">Top Periódicos Científicos</h3>
          ${renderHorizontalBars(data.top_journals, "count", "name", "#14266b")}
        </div>
        <div class="card">
          <h3 class="card-title">Principais Disciplinas</h3>
          ${renderHorizontalBars(data.top_disciplines, "count", "name", "#141414")}
        </div>
      </div>

      <div class="two-col-charts" style="margin-top:1rem">
        <div class="card">
          <h3 class="card-title">Níveis de Evidência Científica</h3>
          ${renderHorizontalBars(tiers, "count", "displayLabel", "#047857")}
        </div>
        <div class="card">
          <h3 class="card-title">Recência das Citações (Idade do Artigo)</h3>
          ${renderVerticalBarSvg(data.recency_histogram, "age_bucket", "count", "#9a4506")}
        </div>
      </div>
    `;
  }

  _renderDynamics(data) {
    if (!data?.available) {
      this.dynamicsRoot.innerHTML = `
        <div class="pending-card compact">
          <h3>Dinâmica Ken & Altay em preparação</h3>
          <p class="muted-sm">Os dados de ritmo de fala e duração dos episódios ainda estão sendo preparados.</p>
        </div>
      `;
      return;
    }

    const s = data.summary || {};
    const byYear = data.by_year || [];
    const altPct = Math.round((s.overall_altay_share || 0) * 100);
    const kenPct = Math.round((s.overall_ken_share || 0) * 100);

    // SVG stacked talk-time + avg duration line
    const width = 760;
    const height = 220;
    const padL = 42;
    const padR = 44;
    const padT = 20;
    const padB = 34;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;
    const slot = byYear.length ? plotW / byYear.length : plotW;
    const barW = Math.max(14, slot * 0.56);
    const maxDur = Math.max(30, ...byYear.map((y) => Number(y.avg_duration_min || 0)));

    const barsSvg = byYear.map((y, i) => {
      const x = padL + i * slot + (slot - barW) / 2;
      const altH = Number(y.altay_share || 0) * plotH;
      const kenH = Number(y.ken_share || 0) * plotH;
      const altY = padT + plotH - altH;
      const kenY = altY - kenH;
      return `
        <g>
          <rect x="${x.toFixed(1)}" y="${altY.toFixed(1)}" width="${barW.toFixed(1)}" height="${altH.toFixed(1)}" fill="#14266b" rx="1.5" />
          <rect x="${x.toFixed(1)}" y="${kenY.toFixed(1)}" width="${barW.toFixed(1)}" height="${kenH.toFixed(1)}" fill="#9a4506" rx="1.5" />
          <text x="${(x + barW / 2).toFixed(1)}" y="${height - 10}" text-anchor="middle" font-size="10.5" fill="#524d46" font-family="JetBrains Mono, monospace">${y.year}</text>
        </g>
      `;
    }).join("");

    const durPoints = byYear.map((y, i) => {
      const x = padL + i * slot + slot / 2;
      const cy = padT + plotH - (Number(y.avg_duration_min || 0) / maxDur) * plotH;
      return `${x.toFixed(1)},${cy.toFixed(1)}`;
    }).join(" ");

    const durDots = byYear.map((y, i) => {
      const x = padL + i * slot + slot / 2;
      const cy = padT + plotH - (Number(y.avg_duration_min || 0) / maxDur) * plotH;
      return `
        <circle cx="${x.toFixed(1)}" cy="${cy.toFixed(1)}" r="3.8" fill="#0f172a" stroke="#fff" stroke-width="1.5" />
        <text x="${x.toFixed(1)}" y="${(cy - 8).toFixed(1)}" text-anchor="middle" font-size="9.5" fill="#0f172a">${Math.round(y.avg_duration_min || 0)}m</text>
      `;
    }).join("");

    this.dynamicsRoot.innerHTML = `
      <div class="kpi-grid">
        <div class="kpi-card">
          <div class="kpi-val">${s.episodes_analyzed ?? 0}</div>
          <div class="kpi-lbl">Episódios analisados</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-val" style="color:#14266b">${altPct}%</div>
          <div class="kpi-lbl">Tempo de fala · Altay (${Math.round(s.avg_wpm_altay || 0)} pal/min)</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-val" style="color:#9a4506">${kenPct}%</div>
          <div class="kpi-lbl">Tempo de fala · Ken (${Math.round(s.avg_wpm_ken || 0)} pal/min)</div>
        </div>
      </div>

      <div class="card">
        <div class="col-header">
          <h3 class="card-title">Proporção de Fala (Altay vs. Ken) & Duração Média por Ano</h3>
          <div class="legend-inline">
            <span><i class="dot" style="background:#14266b"></i> Altay</span>
            <span><i class="dot" style="background:#9a4506"></i> Ken</span>
            <span><i class="dot" style="background:#141414"></i> Duração média (min)</span>
          </div>
        </div>
        <svg viewBox="0 0 ${width} ${height}" class="chart-svg" role="img" aria-label="Evolução do tempo de fala e duração">
          <line x1="${padL}" y1="${padT + plotH}" x2="${width - padR}" y2="${padT + plotH}" stroke="#cbd5e1" />
          ${barsSvg}
          ${byYear.length > 1 ? `<polyline fill="none" stroke="#0f172a" stroke-width="2" points="${durPoints}" />` : ""}
          ${durDots}
        </svg>
      </div>

      <div class="card" style="margin-top:1rem">
        <h3 class="card-title">Bordões & Expressões Icônicas (clique para ouvir)</h3>
        <div id="catchphrasesGrid" class="catchphrases-grid"></div>
      </div>
    `;

    const grid = this.dynamicsRoot.querySelector("#catchphrasesGrid");
    const catchphrases = data.catchphrases || [];
    if (!catchphrases.length) {
      grid.innerHTML = `<p class="muted-sm">Nenhum bordão registrado.</p>`;
      return;
    }

    for (const cp of catchphrases) {
      const card = document.createElement("div");
      card.className = "catchphrase-card";
      card.innerHTML = `
        <div class="drawer-item-head">
          <strong>${escapeHtml(cp.label)}</strong>
          <span class="count-pill">${cp.total ?? 0}×</span>
        </div>
      `;
      const samplesWrap = document.createElement("div");
      samplesWrap.className = "catchphrase-samples";
      for (const sm of (cp.samples || []).slice(0, 3)) {
        const row = document.createElement("div");
        row.className = "sample-row";
        row.innerHTML = `<span class="mini-excerpt">“${escapeHtml((sm.excerpt || "").slice(0, 110))}”</span>`;
        if (sm.media_url) {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "btn btn-primary btn-xs";
          btn.innerHTML = `${ICON_PLAY} #${sm.file_id} (${formatTime(sm.start_sec)})`;
          btn.addEventListener("click", () => {
            this.player.playClip({
              title: `${cp.label} — ${sm.episode_title || `#${sm.file_id}`}`,
              episodeNumber: Number(sm.file_id) || null,
              startSec: sm.start_sec,
              endSec: sm.end_sec ?? (Number(sm.start_sec || 0) + 25),
              mediaUrl: sm.media_url,
              provenance: "Bordão / Expressão recorrente",
            });
          });
          row.appendChild(btn);
        }
        samplesWrap.appendChild(row);
      }
      card.appendChild(samplesWrap);
      grid.appendChild(card);
    }
  }

  _renderLifelines(data) {
    if (!data?.available) {
      this.lifelinesRoot.innerHTML = `
        <div class="pending-card compact">
          <h3>Ideias recorrentes em preparação</h3>
          <p class="muted-sm">A linha do tempo dos conceitos favoritos do Naruhodo ainda está sendo carregada.</p>
        </div>
      `;
      return;
    }

    const concepts = data.concepts || [];
    const categories = ["all", ...Array.from(new Set(concepts.map((c) => c.category).filter(Boolean)))];

    this.lifelinesRoot.innerHTML = `
      <div class="card">
        <div class="col-header" style="flex-wrap:wrap;gap:0.5rem">
          <div>
            <h3 class="card-title">Linhas do Tempo de Conceitos Recorrentes (2016–2026)</h3>
            <p class="muted-sm" style="margin:0">Clique em qualquer marcador na linha do tempo para ouvir exatamente aquele segundo no episódio.</p>
          </div>
          <div id="lifelineCategoryPills" class="chip-row"></div>
        </div>
        <div id="lifelineSelectedPreview" class="lifeline-preview" hidden></div>
        <div id="lifelinesSwimlanes" class="lifelines-list"></div>
      </div>
    `;

    const catWrap = this.lifelinesRoot.querySelector("#lifelineCategoryPills");
    for (const cat of categories) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `chip ${this.activeCategory === cat ? "chip-active" : ""}`;
      btn.textContent = cat === "all" ? "Todas as categorias" : cat;
      btn.addEventListener("click", () => {
        this.activeCategory = cat;
        catWrap.querySelectorAll(".chip").forEach((b) => b.classList.remove("chip-active"));
        btn.classList.add("chip-active");
        this._renderSwimlanes(concepts);
      });
      catWrap.appendChild(btn);
    }

    this._renderSwimlanes(concepts);
  }

  _renderSwimlanes(allConcepts) {
    const container = this.lifelinesRoot.querySelector("#lifelinesSwimlanes");
    const preview = this.lifelinesRoot.querySelector("#lifelineSelectedPreview");
    container.innerHTML = "";

    const filtered = this.activeCategory === "all"
      ? allConcepts
      : allConcepts.filter((c) => c.category === this.activeCategory);

    const minYear = 2016;
    const maxYear = 2026;

    for (const concept of filtered) {
      const lane = document.createElement("div");
      lane.className = "lifeline-row";

      const meta = document.createElement("div");
      meta.className = "lifeline-meta";
      meta.innerHTML = `
        <strong>${escapeHtml(concept.label)}</strong>
        <div class="muted-sm">${escapeHtml(concept.category || "")} · ${concept.total_mentions ?? 0} menções em ${concept.episodes_count ?? 0} eps</div>
      `;

      const track = document.createElement("div");
      track.className = "lifeline-track";
      track.innerHTML = `
        <div class="lifeline-axis">
          <span>2016</span><span>2019</span><span>2022</span><span>2026</span>
        </div>
      `;

      const rail = document.createElement("div");
      rail.className = "lifeline-rail";

      const mentions = concept.mentions || [];
      for (const m of mentions) {
        const yr = Number(m.pub_year || 2020);
        const epOffset = ((Number(m.episode_number || 0) % 45) / 45) * 0.7;
        const pct = Math.max(2, Math.min(98, ((yr + epOffset - minYear) / (maxYear - minYear)) * 100));
        const dot = document.createElement("button");
        dot.type = "button";
        dot.className = "lifeline-dot";
        dot.style.left = `${pct.toFixed(1)}%`;
        dot.title = `#${m.episode_number ?? m.file_id} (${yr}) · ${formatTime(m.start_sec)} — ${(m.excerpt || "").slice(0, 80)}`;
        dot.addEventListener("click", () => {
          preview.hidden = false;
          preview.innerHTML = `
            <div class="drawer-item-head">
              <strong>${escapeHtml(concept.label)} — ${escapeHtml(m.episode_title || `Naruhodo #${m.episode_number || m.file_id}`)}</strong>
              <span class="badge">${formatTime(m.start_sec)} – ${formatTime(m.end_sec)}</span>
            </div>
            <p class="mini-excerpt">${escapeHtml(m.excerpt || "")}</p>
            <div class="card-actions" id="lifelinePreviewActions"></div>
          `;
          const act = preview.querySelector("#lifelinePreviewActions");
          if (m.media_url) {
            const pBtn = document.createElement("button");
            pBtn.type = "button";
            pBtn.className = "btn btn-primary btn-xs";
            pBtn.innerHTML = `${ICON_PLAY} Ouvir (${formatTime(m.start_sec)})`;
            pBtn.addEventListener("click", () => {
              this.player.playClip({
                title: `${concept.label} · ${m.episode_title || `#${m.episode_number}`}`,
                episodeNumber: m.episode_number,
                startSec: m.start_sec,
                endSec: m.end_sec,
                mediaUrl: m.media_url,
                speaker: m.speaker,
                provenance: "Linha do tempo de conceitos",
              });
            });
            act.appendChild(pBtn);
          }
          if (m.file_id) {
            const dBtn = document.createElement("button");
            dBtn.type = "button";
            dBtn.className = "btn btn-secondary btn-xs";
            dBtn.textContent = "Ficha do episódio";
            dBtn.addEventListener("click", () => this.overlays.openEpisode(String(m.file_id)));
            act.appendChild(dBtn);
          }

          // Immediately play that exact second of audio!
          if (m.media_url) {
            this.player.playClip({
              title: `${concept.label} · ${m.episode_title || `#${m.episode_number}`}`,
              episodeNumber: m.episode_number,
              startSec: m.start_sec,
              endSec: m.end_sec,
              mediaUrl: m.media_url,
              speaker: m.speaker,
              provenance: "Linha do tempo de conceitos",
            });
          }
        });
        rail.appendChild(dot);
      }

      track.appendChild(rail);
      lane.append(meta, track);
      container.appendChild(lane);
    }
  }
}
