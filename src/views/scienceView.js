import { coverImgHtml } from "../covers.js";
import { ICON_PLAY, apiFetch, compactEpisodeTitle, escapeHtml, evidenceTierLabel, formatTime } from "../utils.js";

function renderHorizontalBars(items, valueKey = "count", labelKey = "name", color = "var(--zine-altay-paper)") {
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

function renderVerticalBarSvg(items, labelKey, valueKey, color = "var(--zine-altay-paper)", ariaLabel = "Gráfico de barras") {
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
        <text x="${(x + barW / 2).toFixed(1)}" y="${(y - 4).toFixed(1)}" text-anchor="middle" font-size="10" fill="var(--zine-text-paper)" font-family="DM Sans, sans-serif">${val}</text>
        <text x="${(x + barW / 2).toFixed(1)}" y="${height - 10}" text-anchor="middle" font-size="10" fill="var(--zine-text-paper-muted)" font-family="DM Sans, sans-serif">${escapeHtml(lbl)}</text>
      </g>
    `;
  }).join("");

  return `
    <svg viewBox="0 0 ${width} ${height}" class="chart-svg" role="img" aria-label="${escapeHtml(ariaLabel)}">
      <line x1="${padL}" y1="${padT + plotH}" x2="${width - padR}" y2="${padT + plotH}" stroke="var(--zine-paper-border)" />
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

    this.loaded = false;
    this.lifelinesData = null;
    this.activeCategory = "all";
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
          <h4>Estudos citados ainda em preparação</h4>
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
          <h4 class="card-title">Top Periódicos Científicos</h4>
          ${renderHorizontalBars(data.top_journals, "count", "name", "var(--zine-altay-paper)")}
        </div>
        <div class="card">
          <h4 class="card-title">Principais Disciplinas</h4>
          ${renderHorizontalBars(data.top_disciplines, "count", "name", "var(--zine-text-paper)")}
        </div>
      </div>

      <div class="two-col-charts" style="margin-top:1rem">
        <div class="card">
          <h4 class="card-title">Níveis de Evidência Científica</h4>
          ${renderHorizontalBars(tiers, "count", "displayLabel", "var(--zine-bib-paper)")}
        </div>
        <div class="card">
          <h4 class="card-title">Recência das Citações (Idade do Artigo)</h4>
          ${renderVerticalBarSvg(data.recency_histogram, "age_bucket", "count", "var(--zine-ken-paper)", "Recência das citações por idade do artigo")}
        </div>
      </div>
    `;
  }

  _renderDynamics(data) {
    if (!data?.available) {
      this.dynamicsRoot.innerHTML = `
        <div class="pending-card compact">
          <h4>Dinâmica Ken & Altay em preparação</h4>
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
          <rect x="${x.toFixed(1)}" y="${altY.toFixed(1)}" width="${barW.toFixed(1)}" height="${altH.toFixed(1)}" fill="var(--zine-altay-paper)" rx="1.5" />
          <rect x="${x.toFixed(1)}" y="${kenY.toFixed(1)}" width="${barW.toFixed(1)}" height="${kenH.toFixed(1)}" fill="var(--zine-ken-paper)" rx="1.5" />
          <text x="${(x + barW / 2).toFixed(1)}" y="${height - 10}" text-anchor="middle" font-size="10.5" fill="var(--zine-text-paper-muted)" font-family="DM Sans, sans-serif">${y.year}</text>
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
        <circle cx="${x.toFixed(1)}" cy="${cy.toFixed(1)}" r="3.8" fill="var(--zine-text-paper)" stroke="var(--zine-paper-card)" stroke-width="1.5" />
        <text x="${x.toFixed(1)}" y="${(cy - 8).toFixed(1)}" text-anchor="middle" font-size="9.5" fill="var(--zine-text-paper)">${Math.round(y.avg_duration_min || 0)}m</text>
      `;
    }).join("");

    this.dynamicsRoot.innerHTML = `
      <div class="kpi-grid">
        <div class="kpi-card">
          <div class="kpi-val">${s.episodes_analyzed ?? 0}</div>
          <div class="kpi-lbl">Episódios analisados</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-val" style="color:var(--zine-altay-paper)">${altPct}%</div>
          <div class="kpi-lbl">Tempo de fala · Altay (${Math.round(s.avg_wpm_altay || 0)} pal/min)</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-val" style="color:var(--zine-ken-paper)">${kenPct}%</div>
          <div class="kpi-lbl">Tempo de fala · Ken (${Math.round(s.avg_wpm_ken || 0)} pal/min)</div>
        </div>
      </div>

      <div class="card">
        <div class="col-header">
          <h4 class="card-title">Proporção de Fala (Altay vs. Ken) & Duração Média por Ano</h4>
          <div class="legend-inline">
            <span><i class="dot" style="background:var(--zine-altay-paper)"></i> Altay</span>
            <span><i class="dot" style="background:var(--zine-ken-paper)"></i> Ken</span>
            <span><i class="dot" style="background:var(--zine-text-paper)"></i> Duração média (min)</span>
          </div>
        </div>
        <svg viewBox="0 0 ${width} ${height}" class="chart-svg" role="img" aria-label="Evolução do tempo de fala e duração">
          <line x1="${padL}" y1="${padT + plotH}" x2="${width - padR}" y2="${padT + plotH}" stroke="var(--zine-paper-border)" />
          ${barsSvg}
          ${byYear.length > 1 ? `<polyline fill="none" stroke="var(--zine-text-paper)" stroke-width="2" points="${durPoints}" />` : ""}
          ${durDots}
        </svg>
      </div>

      <div class="card" style="margin-top:1rem">
        <h4 class="card-title">Bordões & Expressões Icônicas (clique para ouvir)</h4>
        <div id="catchphrasesGrid" class="catchphrases-grid"></div>
      </div>

      <div id="editorSpeechesHost"></div>
    `;

    const grid = this.dynamicsRoot.querySelector("#catchphrasesGrid");
    const catchphrases = data.catchphrases || [];
    if (!catchphrases.length) {
      grid.innerHTML = `<p class="muted-sm">Nenhum bordão registrado.</p>`;
    } else {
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

    this._renderEditorSpeeches(data.editor_interventions);
  }

  _renderEditorSpeeches(editorData) {
    const host = this.dynamicsRoot.querySelector("#editorSpeechesHost");
    if (!host) return;
    const speeches = editorData?.speeches || [];
    if (!speeches.length) {
      host.innerHTML = "";
      return;
    }
    const totalMin = Math.max(1, Math.round(Number(editorData.total_duration_sec || 0) / 60));
    const totalSpeeches = Number(editorData.total_speeches ?? speeches.length);
    const INITIAL_LIMIT = 6;
    let expanded = false;

    const fmtDur = (sec) => {
      const s = Math.max(1, Math.round(Number(sec || 0)));
      if (s < 60) return `${s}s`;
      const m = Math.floor(s / 60);
      const rem = s % 60;
      return rem ? `${m}m ${rem}s` : `${m}m`;
    };

    host.innerHTML = `
      <div id="editorSpeechesCard" class="card editor-speeches-card" style="margin-top:1rem">
        <div class="editor-speeches-head">
          <div>
            <h4 class="card-title" style="margin-bottom:0.2rem">A voz do editor: ${escapeHtml(editorData.editor_name || "Reginaldo Cursino")}</h4>
            <p class="muted-sm" style="margin:0">Editor e sonoplasta do Naruhodo! — os momentos raros em que o “terceiro elemento invisível” saiu dos bastidores para falar direto no microfone.</p>
          </div>
          <span class="count-pill">${totalSpeeches} aparições · ~${totalMin} min no microfone</span>
        </div>
        <div id="editorSpeechesGrid" class="editor-speeches-grid"></div>
        ${speeches.length > INITIAL_LIMIT ? `<div class="editor-speeches-toggle-wrap"><button type="button" id="editorSpeechesToggleBtn" class="btn btn-secondary btn-sm">Mostrar todas as ${speeches.length} aparições</button></div>` : ""}
      </div>
    `;

    const grid = host.querySelector("#editorSpeechesGrid");
    const toggleBtn = host.querySelector("#editorSpeechesToggleBtn");

    const draw = () => {
      grid.innerHTML = "";
      const list = expanded ? speeches : speeches.slice(0, INITIAL_LIMIT);
      for (const sp of list) {
        const fid = String(sp.file_id || "");
        const epNum = sp.episode_number ?? fid;
        const cover = coverImgHtml(fid, sp.episode_title || `Naruhodo #${epNum}`, "xs", "editor-speech-cover");
        const card = document.createElement("article");
        card.className = "editor-speech-card";
        card.innerHTML = `
          <div class="editor-speech-top">
            ${cover}
            <div class="editor-speech-meta">
              <div class="editor-speech-badges">
                <span class="badge badge-step">#${escapeHtml(String(epNum))}</span>
                ${sp.pub_year ? `<span class="badge">${escapeHtml(String(sp.pub_year))}</span>` : ""}
                <span class="badge">${fmtDur(sp.duration_sec)}</span>
              </div>
              <strong class="editor-speech-title">${escapeHtml(compactEpisodeTitle(sp.episode_title || `Naruhodo #${epNum}`, 56))}</strong>
            </div>
          </div>
          <p class="mini-excerpt">“${escapeHtml(sp.excerpt || "")}”</p>
          <div class="editor-speech-actions"></div>
        `;
        const actions = card.querySelector(".editor-speech-actions");
        if (sp.media_url) {
          const playBtn = document.createElement("button");
          playBtn.type = "button";
          playBtn.className = "btn btn-primary btn-xs";
          playBtn.innerHTML = `${ICON_PLAY} Ouvir (${formatTime(sp.start_sec)})`;
          playBtn.addEventListener("click", () => {
            this.player.playClip({
              title: `${editorData.editor_name || "Reginaldo Cursino"} — ${sp.episode_title || `#${epNum}`}`,
              episodeNumber: Number(sp.episode_number || fid) || null,
              startSec: sp.start_sec,
              endSec: sp.end_sec ?? (Number(sp.start_sec || 0) + 45),
              mediaUrl: sp.media_url,
              provenance: `Participação do editor · ${editorData.editor_name || "Reginaldo Cursino"}`,
            });
          });
          actions.appendChild(playBtn);
        }
        const epBtn = document.createElement("button");
        epBtn.type = "button";
        epBtn.className = "btn btn-secondary btn-xs";
        epBtn.textContent = "Ver episódio";
        epBtn.addEventListener("click", () => this.overlays.openEpisode(fid));
        actions.appendChild(epBtn);
        grid.appendChild(card);
      }
      if (toggleBtn) {
        toggleBtn.textContent = expanded
          ? "Mostrar menos"
          : `Mostrar todas as ${speeches.length} aparições`;
      }
    };

    toggleBtn?.addEventListener("click", () => {
      expanded = !expanded;
      draw();
    });
    draw();
  }

  _renderLifelines(data) {
    if (!data?.available) {
      this.lifelinesRoot.innerHTML = `
        <div class="pending-card compact">
          <h4>Ideias recorrentes em preparação</h4>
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
            <h4 class="card-title">Linhas do Tempo de Conceitos Recorrentes (2016–2026)</h4>
            <p class="muted-sm" style="margin:0">Clique em qualquer marcador na linha do tempo para ver o trecho e escolher ouvir naquele segundo.</p>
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
        dot.setAttribute(
          "aria-label",
          `Ver menção no episódio #${m.episode_number ?? m.file_id} em ${formatTime(m.start_sec)}`,
        );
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
            pBtn.innerHTML = `${ICON_PLAY} Ouvir em ${formatTime(m.start_sec)}`;
            pBtn.setAttribute("aria-label", `Ouvir em ${formatTime(m.start_sec)}`);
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
            dBtn.textContent = "Abrir episódio";
            dBtn.addEventListener("click", () => this.overlays.openEpisode(String(m.file_id)));
            act.appendChild(dBtn);
          }

          const rect = preview.getBoundingClientRect();
          if (rect.top < 0 || rect.bottom > (window.innerHeight || document.documentElement.clientHeight)) {
            preview.scrollIntoView({ behavior: "smooth", block: "nearest" });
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
