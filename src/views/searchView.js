import { coverImgEl, loadCovers } from "../covers.js";
import {
  ICON_EXT,
  ICON_PLAY,
  ICON_SPARKLES,
  apiFetch,
  clipExcerpt,
  escapeHtml,
  evidenceTierLabel,
  formatTime,
  graphUrl,
} from "../utils.js";

export class SearchView {
  constructor({ player, overlays, onNavigateToGraphNode, onSearchResults, onSearchCleared, onHoverGraphNode, onGraphLayoutChanged }) {
    this.player = player;
    this.overlays = overlays;
    this.onNavigateToGraphNode = onNavigateToGraphNode;
    this.onSearchResults = onSearchResults;
    this.onSearchCleared = onSearchCleared;
    this.onHoverGraphNode = onHoverGraphNode;
    this.onGraphLayoutChanged = onGraphLayoutChanged;

    this.shell = document.getElementById("view-mapa");
    this.form = document.getElementById("searchForm");
    this.input = document.getElementById("searchInput");
    this.modeSelect = document.getElementById("modeSelect");
    this.clearBtn = document.getElementById("searchClearBtn");
    this.closeDrawerBtn = document.getElementById("lensCloseDrawerBtn");
    this.expandColsBtn = document.getElementById("lensExpandColsBtn");
    this.expandColsLabel = document.getElementById("lensExpandColsLabel");
    this.sheetHandle = document.getElementById("lensSheetHandle");
    this.fullscreenBtn = document.getElementById("lensMobileFullscreenBtn");
    this.fullscreenLabel = document.getElementById("lensMobileFullscreenLabel");
    this.drawerBody = document.getElementById("lensDrawerBody");
    this.resultsSummary = document.getElementById("lensResultsSummary");
    this.matchBadge = document.getElementById("lensMatchBadge");
    this.matchBadgeText = document.getElementById("lensMatchBadgeText");
    this.highlightLegend = document.getElementById("lensHighlightLegend");
    this.legendPassageCount = document.getElementById("legendPassageCount");
    this.legendRefCount = document.getElementById("legendRefCount");
    this.passagesTabCount = document.getElementById("passagesTabCount");
    this.referencesTabCount = document.getElementById("referencesTabCount");
    this.statusBanner = document.getElementById("statusBanner");
    this.aiAdvisorBox = document.getElementById("aiAdvisorBox");
    this.resultsGrid = document.getElementById("resultsGrid");
    this.passagesList = document.getElementById("passagesList");
    this.referencesList = document.getElementById("referencesList");
    this.passagesCount = document.getElementById("passagesCount");
    this.referencesCount = document.getElementById("referencesCount");
    this.selectedSpeaker = "";
    this.lastSearch = { query: "", speaker: "" };

    this._bind();
  }

  _bind() {
    this.form?.addEventListener("submit", (e) => {
      e.preventDefault();
      this.runSearch(this.input.value, this.modeSelect.value, this.selectedSpeaker);
    });

    this.input?.addEventListener("input", () => {
      if (this.clearBtn) this.clearBtn.hidden = !this.input.value.trim();
    });

    this.clearBtn?.addEventListener("click", () => this.clearSearch());
    this.closeDrawerBtn?.addEventListener("click", () => this.clearSearch());

    document.querySelectorAll("#view-mapa .chip[data-q], #view-busca .chip[data-q]").forEach((chip) => {
      chip.addEventListener("click", () => {
        this.input.value = chip.dataset.q || "";
        if (this.clearBtn) this.clearBtn.hidden = !this.input.value.trim();
        this.runSearch(this.input.value, this.modeSelect.value, this.selectedSpeaker);
      });
    });

    document.querySelectorAll("[data-drawer-tab]").forEach((tab) => {
      tab.addEventListener("click", () => this.setActiveDrawerTab(tab.dataset.drawerTab));
    });

    this.expandColsBtn?.addEventListener("click", () => {
      if (!this.shell) return;
      const expanded = this.shell.dataset.drawerMode !== "expanded";
      this.shell.dataset.drawerMode = expanded ? "expanded" : "drawer";
      this.expandColsBtn.setAttribute("aria-pressed", String(expanded));
      if (this.expandColsLabel) {
        this.expandColsLabel.textContent = expanded ? "Voltar ao mapa" : "Ver em 2 colunas";
      }
      if (!expanded) this.onGraphLayoutChanged?.();
    });

    this.sheetHandle?.addEventListener("click", () => {
      if (!this.shell || this.shell.dataset.state !== "results") return;
      const cur = this.shell.dataset.mobileSheet || "half";
      const next = cur === "half" ? "full" : cur === "full" ? "peek" : "half";
      this._setMobileSheet(next);
    });

    this.fullscreenBtn?.addEventListener("click", () => {
      if (!this.shell) return;
      const isPeek = this.shell.dataset.mobileSheet === "peek";
      this._setMobileSheet(isPeek ? "half" : "peek");
    });

    document.querySelectorAll("#speakerPills .pill-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const val = btn.dataset.speaker || "";
        this.selectedSpeaker = val;
        this._syncSpeakerPills(val);
        this._syncSpeakerUrl(val);
        if (this.input.value.trim()) {
          this.runSearch(this.input.value, this.modeSelect.value, val);
        }
      });
    });
  }

  _setMobileSheet(state) {
    if (!this.shell) return;
    this.shell.dataset.mobileSheet = state;
    const isPeek = state === "peek";
    if (this.fullscreenBtn) this.fullscreenBtn.setAttribute("aria-pressed", String(isPeek));
    if (this.fullscreenLabel) this.fullscreenLabel.textContent = isPeek ? "Ver lista" : "Expandir mapa";
    if (state !== "full") this.onGraphLayoutChanged?.();
  }

  setActiveDrawerTab(col) {
    const next = col === "references" ? "references" : "passages";
    if (this.shell) this.shell.dataset.activeCol = next;
    document.querySelectorAll("[data-drawer-tab]").forEach((tab) => {
      const active = tab.dataset.drawerTab === next;
      tab.classList.toggle("active", active);
      tab.setAttribute("aria-selected", String(active));
    });
    if (this.drawerBody) this.drawerBody.scrollTop = 0;
  }

  clearSearch() {
    if (this.input) this.input.value = "";
    if (this.clearBtn) this.clearBtn.hidden = true;
    this.lastSearch = { query: "", speaker: this.selectedSpeaker };
    this.resultsGrid.hidden = true;
    if (this.aiAdvisorBox) this.aiAdvisorBox.hidden = true;
    if (this.matchBadge) this.matchBadge.hidden = true;
    if (this.highlightLegend) this.highlightLegend.hidden = true;
    this.hideStatus();
    if (this.shell) {
      this.shell.dataset.state = "landing";
      this.shell.dataset.drawerMode = "drawer";
      this._setMobileSheet("half");
    }
    if (this.expandColsBtn) this.expandColsBtn.setAttribute("aria-pressed", "false");
    if (this.expandColsLabel) this.expandColsLabel.textContent = "Ver em 2 colunas";
    const params = new window.URLSearchParams(window.location.search);
    params.delete("q");
    params.delete("mode");
    const qs = params.toString();
    window.history.replaceState(null, "", `${qs ? `?${qs}` : window.location.pathname}#mapa`);
    this.onSearchCleared?.();
  }

  scrollToNodeResult(nodeId) {
    if (!this.shell || this.shell.dataset.state !== "results") return;
    const id = String(nodeId);
    const passageCard = this.passagesList?.querySelector(`[data-graph-node-id="${id}"]`);
    const refCard = this.referencesList?.querySelector(`[data-graph-node-id="${id}"]`);
    const target = passageCard || refCard;
    if (!target) return;
    if (this.shell.dataset.drawerMode !== "expanded") {
      this.setActiveDrawerTab(passageCard ? "passages" : "references");
    }
    if (window.innerWidth <= 900 && this.shell.dataset.mobileSheet === "peek") {
      this._setMobileSheet("half");
    }
    window.requestAnimationFrame(() => {
      target.scrollIntoView({ behavior: "smooth", block: "nearest" });
      target.classList.add("is-graph-synced");
      window.setTimeout(() => target.classList.remove("is-graph-synced"), 1600);
    });
  }

  _bindCardGraphSync(card, nodeId) {
    if (nodeId == null) return;
    card.dataset.graphNodeId = String(nodeId);
    card.addEventListener("mouseenter", () => this.onHoverGraphNode?.(nodeId));
    card.addEventListener("mouseleave", () => this.onHoverGraphNode?.(null));
  }

  _syncSpeakerUrl(val) {
    const params = new window.URLSearchParams(window.location.search);
    if (val) params.set("speaker", val);
    else params.delete("speaker");
    const hash = window.location.hash || "#mapa";
    window.history.replaceState(null, "", `?${params.toString()}${hash}`);
  }

  _syncSpeakerPills(val) {
    document.querySelectorAll("#speakerPills .pill-btn").forEach((btn) => {
      const active = (btn.dataset.speaker || "") === (val || "");
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", String(active));
    });
  }

  showStatus(msg, isError = false) {
    this.statusBanner.textContent = msg;
    this.statusBanner.classList.toggle("error", isError);
    this.statusBanner.hidden = false;
  }

  hideStatus() {
    this.statusBanner.hidden = true;
  }

  renderPassageCard(hit) {
    const card = document.createElement("article");
    card.className = "card";
    this._bindCardGraphSync(card, hit.graph_node_id ?? hit.episode_number);

    const otherMoments = Array.isArray(hit.other_moments) ? hit.other_moments : [];
    const totalMoments = Number(hit.matching_moments_count || (1 + otherMoments.length));
    const citedCount = Number(hit.cited_by_matching_count || 0);

    const meta = document.createElement("div");
    meta.className = "entry-meta";
    meta.innerHTML = `
      <span class="entry-meta-accent">#${hit.episode_number ?? "?"}</span>
      <span class="entry-meta-sep">·</span>
      <span class="entry-meta-time">${formatTime(hit.start_sec)} – ${formatTime(hit.end_sec)}</span>
      ${hit.speaker ? `<span class="entry-meta-sep">·</span><span class="entry-meta-speaker">${escapeHtml(hit.speaker)}</span>` : ""}
      ${totalMoments > 1 ? `<span class="entry-meta-sep">·</span><span class="entry-meta-moments">${totalMoments} momentos</span>` : ""}
      ${citedCount >= 2 ? `<span class="entry-meta-sep">·</span><span class="entry-meta-origin">Episódio base (citado por ${citedCount} resultados)</span>` : ""}
    `;

    const title = document.createElement("h3");
    title.className = "card-title";
    title.textContent = hit.episode_title;

    const excerpt = document.createElement("p");
    excerpt.className = "excerpt";
    excerpt.textContent = clipExcerpt(hit.excerpt, 240);

    const actions = document.createElement("div");
    actions.className = "card-actions";

    if (hit.media_url) {
      const playBtn = document.createElement("button");
      playBtn.type = "button";
      playBtn.className = "btn btn-primary btn-sm";
      playBtn.innerHTML = `${ICON_PLAY} Ouvir em ${formatTime(hit.start_sec)}`;
      playBtn.addEventListener("click", () => {
        this.player.playClip({
          title: hit.episode_title,
          episodeNumber: hit.episode_number,
          startSec: hit.start_sec,
          endSec: hit.end_sec,
          mediaUrl: hit.media_url,
          speaker: hit.speaker,
          provenance: hit.provenance,
        });
      });
      actions.appendChild(playBtn);
    }

    const fid = hit.episode_number != null ? String(hit.episode_number) : null;
    if (fid) {
      const detailBtn = document.createElement("button");
      detailBtn.type = "button";
      detailBtn.className = "btn btn-secondary btn-sm";
      detailBtn.textContent = "Abrir episódio";
      detailBtn.addEventListener("click", () => this.overlays.openEpisode(fid));
      actions.appendChild(detailBtn);
    }

    if (hit.graph_node_id != null) {
      const graphBtn = document.createElement("button");
      graphBtn.type = "button";
      graphBtn.className = "btn btn-secondary btn-sm";
      const suffix = hit.graph_node_id !== hit.episode_number ? ` (#${hit.graph_node_id})` : "";
      graphBtn.textContent = `Ver no mapa${suffix}`;
      graphBtn.addEventListener("click", () => this.onNavigateToGraphNode?.(hit.graph_node_id));
      actions.appendChild(graphBtn);
    }

    // Additional matching timestamps grouped cleanly inside the same episode card
    let momentsBox = null;
    if (otherMoments.length > 0) {
      momentsBox = document.createElement("div");
      momentsBox.className = "other-moments";
      const mLabel = document.createElement("div");
      mLabel.className = "other-moments-label";
      const extraCount = Math.max(0, totalMoments - 1 - otherMoments.length);
      mLabel.textContent =
        extraCount > 0
          ? `Outros trechos relevantes neste episódio (+${extraCount} no áudio):`
          : "Outros trechos relevantes neste episódio:";
      momentsBox.appendChild(mLabel);

      const list = document.createElement("div");
      list.className = "other-moments-list";
      for (const m of otherMoments) {
        const mBtn = document.createElement("button");
        mBtn.type = "button";
        mBtn.className = "moment-jump-btn";
        const snip = clipExcerpt(m.excerpt || "", 115);
        mBtn.innerHTML = `
          <span class="moment-jump-time">${ICON_PLAY} ${formatTime(m.start_sec)}</span>
          <span class="moment-jump-snip">${escapeHtml(snip)}</span>
        `;
        if (hit.media_url) {
          mBtn.addEventListener("click", () => {
            this.player.playClip({
              title: hit.episode_title,
              episodeNumber: hit.episode_number,
              startSec: m.start_sec,
              endSec: m.end_sec,
              mediaUrl: hit.media_url,
              speaker: m.speaker || hit.speaker,
              provenance: hit.provenance,
            });
          });
        } else if (fid) {
          mBtn.addEventListener("click", () => this.overlays.openEpisode(fid));
        }
        list.appendChild(mBtn);
      }
      momentsBox.appendChild(list);
    }

    const epKey = hit.file_id ?? hit.episode_number;
    const coverImg = coverImgEl(epKey, hit.episode_title, "md");
    const children = [meta, title, excerpt, actions];
    if (momentsBox) children.push(momentsBox);

    if (coverImg) {
      const row = document.createElement("div");
      row.className = "ep-entry-row";
      const coverBtn = document.createElement("button");
      coverBtn.type = "button";
      coverBtn.className = "ep-cover-btn";
      coverBtn.setAttribute("aria-label", `Abrir episódio: ${hit.episode_title || `#${epKey}`}`);
      coverBtn.appendChild(coverImg);
      if (fid) coverBtn.addEventListener("click", () => this.overlays.openEpisode(fid));
      const body = document.createElement("div");
      body.className = "ep-entry-body";
      body.append(...children);
      row.append(coverBtn, body);
      card.appendChild(row);
    } else {
      card.append(...children);
    }
    return card;
  }

  _extractWorkTitle(hit) {
    if (hit.work_metadata?.title) return hit.work_metadata.title;
    const raw = String(hit.raw_note_text || hit.excerpt || "").trim();
    const firstLine = raw.split(/\r?\n/)[0].replace(/https?:\/\/\S+/g, "").replace(/[–—-]\s*$/, "").trim();
    return clipExcerpt(firstLine || hit.episode_title || "Referência citada", 130);
  }

  renderReferenceCard(hit) {
    const card = document.createElement("article");
    card.className = "card";
    this._bindCardGraphSync(card, hit.graph_node_id ?? hit.episode_number);

    const wm = hit.work_metadata;
    const meta = document.createElement("div");
    meta.className = "entry-meta";
    const metaParts = [`<span class="entry-meta-bib">#${hit.episode_number ?? "?"}</span>`];
    if (wm?.publication_year) metaParts.push(`<span>${wm.publication_year}</span>`);
    if (wm?.journal) metaParts.push(`<span>${escapeHtml(wm.journal)}</span>`);
    if (wm?.evidence_tier) metaParts.push(`<span>${escapeHtml(evidenceTierLabel(wm.evidence_tier))}</span>`);
    else if (hit.doi) metaParts.push(`<span>Artigo científico</span>`);
    if (hit.uncertain) metaParts.push(`<span>Sem link nas notas</span>`);
    meta.innerHTML = metaParts.join('<span class="entry-meta-sep">·</span>');

    const title = document.createElement("h3");
    title.className = "card-title";
    title.textContent = this._extractWorkTitle(hit);

    const epSub = document.createElement("div");
    epSub.className = "ref-episode-sub";
    epSub.textContent = `Citada em ${hit.episode_title || `Naruhodo #${hit.episode_number}`}`;

    const noteBox = document.createElement("div");
    noteBox.className = "raw-note";
    noteBox.textContent = clipExcerpt(hit.raw_note_text || hit.excerpt, 240);

    const actions = document.createElement("div");
    actions.className = "card-actions";

    if (hit.target_url) {
      const targetLink = document.createElement("a");
      targetLink.href = hit.target_url;
      targetLink.target = "_blank";
      targetLink.rel = "noopener noreferrer";
      targetLink.className = "btn btn-primary btn-sm";
      targetLink.innerHTML = `Abrir obra ${ICON_EXT}`;
      actions.appendChild(targetLink);
    }

    if (hit.source_url) {
      const srcLink = document.createElement("a");
      srcLink.href = hit.source_url;
      srcLink.target = "_blank";
      srcLink.rel = "noopener noreferrer";
      srcLink.className = "btn btn-secondary btn-sm";
      srcLink.innerHTML = `Notas ${ICON_EXT}`;
      actions.appendChild(srcLink);
    }

    if (hit.canonical_key) {
      const reverseBtn = document.createElement("button");
      reverseBtn.type = "button";
      reverseBtn.className = "btn btn-secondary btn-sm";
      const n = hit.related_episodes_count || 1;
      reverseBtn.textContent = `Episódios com esta fonte (${n})`;
      reverseBtn.addEventListener("click", () => this.overlays.openWork(hit.canonical_key, hit.excerpt));
      actions.appendChild(reverseBtn);
    }

    if (hit.graph_node_id != null) {
      const graphLink = document.createElement("a");
      graphLink.href = graphUrl(hit.graph_node_id);
      graphLink.className = "btn btn-ghost btn-sm";
      graphLink.textContent = "Mapa original ↗";
      actions.appendChild(graphLink);
    }

    const epKey = hit.file_id ?? hit.episode_number;
    const coverImg = coverImgEl(epKey, hit.episode_title, "md");
    if (coverImg) {
      const row = document.createElement("div");
      row.className = "ep-entry-row";
      const coverBtn = document.createElement("button");
      coverBtn.type = "button";
      coverBtn.className = "ep-cover-btn";
      coverBtn.setAttribute("aria-label", `Abrir episódio: ${hit.episode_title || `#${epKey}`}`);
      coverBtn.appendChild(coverImg);
      if (epKey != null) coverBtn.addEventListener("click", () => this.overlays.openEpisode(String(epKey)));
      const body = document.createElement("div");
      body.className = "ep-entry-body";
      body.append(meta, title, epSub, noteBox, actions);
      row.append(coverBtn, body);
      card.appendChild(row);
    } else {
      card.append(meta, title, epSub, noteBox, actions);
    }
    return card;
  }

  _renderAiPromptBar(query, speaker) {
    if (!this.aiAdvisorBox) return;
    this.lastSearch = { query, speaker };
    this.aiAdvisorBox.hidden = false;
    this.aiAdvisorBox.innerHTML = `
      <div class="ai-advisor-bar">
        <div class="ai-advisor-copy">
          <strong>Quer um resumo apontando em que minuto o assunto é explicado?</strong>
          <span>É só pedir: a gente lê as falas encontradas e destaca os melhores momentos, sem inventar tempos.</span>
        </div>
        <button type="button" id="runAiSummaryBtn" class="btn btn-secondary btn-sm ai-summary-btn">${ICON_SPARKLES}<span>Montar resumo do que foi dito</span></button>
      </div>
    `;
    this.aiAdvisorBox.querySelector("#runAiSummaryBtn")?.addEventListener("click", () => {
      this.runAiAdvisor(query, speaker);
    });
  }

  async runAiAdvisor(query, speaker = "") {
    if (!this.aiAdvisorBox || !query) return;
    this.aiAdvisorBox.hidden = false;
    this.aiAdvisorBox.setAttribute("aria-busy", "true");
    this.aiAdvisorBox.innerHTML = `
      <div class="ai-advisor-bar ai-advisor-bar-loading">
        <div class="ai-advisor-copy">
          <strong>Lendo as falas encontradas para montar o resumo…</strong>
          <span>A gente confere os minutos exatos no acervo — pode levar alguns segundos.</span>
        </div>
        <button type="button" id="runAiSummaryBtn" class="btn btn-secondary btn-sm ai-summary-btn ai-summary-btn-loading" disabled aria-busy="true" aria-label="Montando resumo">
          ${ICON_SPARKLES}
          <span class="ai-summary-spinner" aria-hidden="true"></span>
          <span>Montando resumo…</span>
        </button>
      </div>
    `;
    try {
      const apiParams = new window.URLSearchParams({ q: query });
      if (speaker) apiParams.set("speaker", speaker);
      const data = await apiFetch(`/api/search/ai?${apiParams.toString()}`);

      if (!data?.available) {
        this.aiAdvisorBox.removeAttribute("aria-busy");
        this.aiAdvisorBox.innerHTML = `
          <div class="ai-advisor-bar">
            <div class="ai-advisor-copy">
              <strong>Resumo indisponível no momento</strong>
              <span>O resumo automático não está disponível agora, mas os resultados da busca continuam logo abaixo.</span>
            </div>
            <button type="button" id="retryAiSummaryBtn" class="btn btn-ghost btn-sm ai-summary-btn">${ICON_SPARKLES}<span>Tentar novamente</span></button>
          </div>
        `;
        this.aiAdvisorBox.querySelector("#retryAiSummaryBtn")?.addEventListener("click", () => {
          this.runAiAdvisor(query, speaker);
        });
        return;
      }

      const recs = Array.isArray(data.recommended) ? data.recommended : [];
      const card = document.createElement("div");
      card.className = "ai-summary-card";
      card.innerHTML = `
        <div class="ai-summary-head">
          <strong>Resumo baseado nas falas encontradas</strong>
          <span class="ai-summary-meta">${data.cached ? "Aproveitado de uma consulta anterior" : "Feito agora"} · com os minutos conferidos no áudio</span>
        </div>
        <p class="ai-summary-text">${escapeHtml(data.summary_pt || "")}</p>
        <div class="ai-rec-list"></div>
      `;

      const list = card.querySelector(".ai-rec-list");
      for (const r of recs) {
        const row = document.createElement("div");
        row.className = "ai-rec-row";
        const cov = coverImgEl(r.episode_number, r.episode_title, "xs");
        if (cov) row.appendChild(cov);

        const info = document.createElement("div");
        info.className = "ai-rec-info";
        info.innerHTML = `
          <div class="ai-rec-title">
            <span class="entry-meta-accent">#${escapeHtml(String(r.episode_number ?? "?"))}</span>
            <span>${escapeHtml(r.episode_title || "")}</span>
          </div>
          ${r.reason_pt ? `<div class="ai-rec-reason">${escapeHtml(r.reason_pt)}</div>` : ""}
        `;
        row.appendChild(info);

        if (r.media_url) {
          const playBtn = document.createElement("button");
          playBtn.type = "button";
          playBtn.className = "btn btn-primary btn-xs";
          playBtn.innerHTML = `${ICON_PLAY} ${escapeHtml(r.time || formatTime(r.start_sec))}`;
          playBtn.addEventListener("click", () => {
            this.player.playClip({
              title: r.episode_title,
              episodeNumber: r.episode_number,
              startSec: r.start_sec,
              endSec: r.end_sec,
              mediaUrl: r.media_url,
              speaker: r.speaker,
              provenance: "Sugestão do resumo",
            });
          });
          row.appendChild(playBtn);
        }
        list.appendChild(row);
      }

      this.aiAdvisorBox.removeAttribute("aria-busy");
      this.aiAdvisorBox.innerHTML = "";
      this.aiAdvisorBox.appendChild(card);
    } catch (err) {
      this.aiAdvisorBox.removeAttribute("aria-busy");
      const errMsg = err?.name === "AbortError"
        ? "O resumo demorou mais do que o esperado por aqui. Quer tentar de novo?"
        : "Não conseguimos montar o resumo agora. A busca abaixo continua funcionando normalmente.";
      this.aiAdvisorBox.innerHTML = `
        <div class="ai-advisor-bar">
          <div class="ai-advisor-copy">
            <strong>Não foi possível montar o resumo agora</strong>
            <span>${escapeHtml(errMsg)}</span>
          </div>
          <button type="button" id="retryAiSummaryBtn" class="btn btn-ghost btn-sm ai-summary-btn">${ICON_SPARKLES}<span>Tentar novamente</span></button>
        </div>
      `;
      this.aiAdvisorBox.querySelector("#retryAiSummaryBtn")?.addEventListener("click", () => {
        this.runAiAdvisor(query, speaker);
      });
    }
  }

  async runSearch(query, mode = "hybrid", speaker = "") {
    const clean = (query || "").trim();
    const cleanSpeaker = (speaker || "").trim();
    this.selectedSpeaker = cleanSpeaker;
    this._syncSpeakerPills(cleanSpeaker);
    if (this.aiAdvisorBox) this.aiAdvisorBox.hidden = true;
    if (this.clearBtn) this.clearBtn.hidden = !clean;
    if (!clean) {
      this.resultsGrid.hidden = true;
      this.showStatus("Digite uma ideia, tema ou referência para pesquisar.");
      return;
    }

    if (this.shell) {
      this.shell.dataset.state = "results";
      this._setMobileSheet("half");
    }
    this.setActiveDrawerTab("passages");

    const params = new window.URLSearchParams({ q: clean, mode });
    if (cleanSpeaker) params.set("speaker", cleanSpeaker);
    const hash = window.location.hash && window.location.hash !== "#retrospectiva" ? window.location.hash : "#mapa";
    window.history.replaceState(null, "", `?${params.toString()}${hash}`);

    const spLabel = cleanSpeaker ? ` (filtro: ${cleanSpeaker})` : "";
    this.showStatus(`Pesquisando "${clean}"${spLabel}...`);

    try {
      const apiParams = new window.URLSearchParams({ q: clean, mode, limit: "10" });
      if (cleanSpeaker) apiParams.set("speaker", cleanSpeaker);
      const [data] = await Promise.all([apiFetch(`/api/search?${apiParams.toString()}`), loadCovers()]);

      const passages = data.passages || [];
      const references = data.references || [];

      this.passagesList.innerHTML = "";
      this.referencesList.innerHTML = "";
      this.passagesCount.textContent = String(passages.length);
      this.referencesCount.textContent = String(references.length);
      if (this.passagesTabCount) this.passagesTabCount.textContent = String(passages.length);
      if (this.referencesTabCount) this.referencesTabCount.textContent = String(references.length);
      if (this.resultsSummary) {
        this.resultsSummary.textContent = `${passages.length} trechos · ${references.length} referências`;
      }

      if (passages.length === 0) {
        this.passagesList.innerHTML =
          '<div class="empty-state">Nenhum trecho de episódio encontrado para esta consulta' +
          (cleanSpeaker ? ` com o filtro de locutor "${escapeHtml(cleanSpeaker)}".` : ".") +
          "</div>";
      } else {
        passages.forEach((h) => this.passagesList.appendChild(this.renderPassageCard(h)));
      }

      if (references.length === 0) {
        this.referencesList.innerHTML =
          '<div class="empty-state">Nenhuma referência nas notas encontrada para esta consulta.</div>';
      } else {
        references.forEach((h) => this.referencesList.appendChild(this.renderReferenceCard(h)));
      }

      const graphStats = this.onSearchResults?.({ query: clean, passages, references });
      this.applyGraphStats(graphStats);

      this.resultsGrid.hidden = false;
      if (passages.length > 0) {
        this._renderAiPromptBar(clean, cleanSpeaker);
      }
      if (passages.length === 0 && references.length === 0) {
        this.showStatus(`Nenhum resultado para "${clean}". Tente outros termos ou remova o filtro de locutor.`);
      } else {
        this.hideStatus();
      }
    } catch (err) {
      this.resultsGrid.hidden = true;
      if (this.aiAdvisorBox) this.aiAdvisorBox.hidden = true;
      const rateLimited = /limite|muitas buscas/i.test(String(err?.message || ""));
      const msg = rateLimited
        ? "Muitas buscas seguidas por aqui. Espere um pouquinho e tente de novo, ou explore o mapa de conexões."
        : "A busca não respondeu agora. Tente novamente em instantes ou explore o mapa de conexões.";
      this.showStatus(msg, true);
    }
  }

  applyGraphStats(stats) {
    this._updateGraphBadges(stats);
    this._decorateResultRelations(stats?.nodeRelations || null);
  }

  _formatRelGroup(ids, { cls, symbol, label, title }) {
    const shown = ids.slice(0, 3);
    const extra = ids.length - shown.length;
    const btns = shown
      .map((id) => `<button type="button" class="rel-ep-btn" data-rel-node="${escapeHtml(id)}">#${escapeHtml(id)}</button>`)
      .join(", ");
    const tail = extra > 0 ? ` <span class="rel-more">+${extra}</span>` : "";
    return `<span class="rel-tag ${cls}" title="${escapeHtml(title)}"><span class="rel-glyph" aria-hidden="true">${symbol}</span>${escapeHtml(label)} ${btns}${tail}</span>`;
  }

  _decorateResultRelations(nodeRelations) {
    const containers = [
      { el: this.passagesList, kind: "passage" },
      { el: this.referencesList, kind: "reference" },
    ];
    for (const { el, kind } of containers) {
      if (!el) continue;
      el.querySelectorAll(".card[data-graph-node-id]").forEach((card) => {
        card.querySelector(".card-graph-relations")?.remove();
        const nodeId = card.dataset.graphNodeId;
        const rel = nodeRelations?.[nodeId];
        const parts = [];

        if (rel?.inPassages && rel?.inReferences) {
          parts.push('<span class="rel-tag rel-tag-role-passage"><span class="rel-dot rel-dot-passage" aria-hidden="true"></span><span class="rel-dot rel-dot-ref" aria-hidden="true"></span>Trecho e nota no mapa</span>');
        } else if (kind === "passage") {
          parts.push('<span class="rel-tag rel-tag-role-passage"><span class="rel-dot rel-dot-passage" aria-hidden="true"></span>Trecho no mapa</span>');
        } else {
          parts.push('<span class="rel-tag rel-tag-role-ref"><span class="rel-dot rel-dot-ref" aria-hidden="true"></span>Nota no mapa</span>');
        }

        if (rel?.outMatches?.length) {
          parts.push(this._formatRelGroup(rel.outMatches, {
            cls: "rel-tag-out",
            symbol: "→",
            label: "Citou",
            title: "Este episódio citou estes outros resultados",
          }));
        }
        if (rel?.inMatches?.length) {
          parts.push(this._formatRelGroup(rel.inMatches, {
            cls: "rel-tag-in",
            symbol: "←",
            label: "Citado por",
            title: "Este episódio foi citado por estes outros resultados",
          }));
        }
        if (rel?.bridges?.length) {
          parts.push(this._formatRelGroup(rel.bridges, {
            cls: "rel-tag-bridge",
            symbol: "⋯",
            label: "Tema irmão",
            title: "Relação semântica sugerida — não é citação direta",
          }));
        }
        if (rel?.cocits?.length) {
          parts.push(this._formatRelGroup(rel.cocits, {
            cls: "rel-tag-cocit",
            symbol: "⋯",
            label: "Mesmo estudo",
            title: "Episódios que citam a mesma referência bibliográfica",
          }));
        }

        const strip = document.createElement("div");
        strip.className = "card-graph-relations";
        strip.innerHTML = parts.join("");
        strip.querySelectorAll("[data-rel-node]").forEach((btn) => {
          btn.addEventListener("click", (e) => {
            e.stopPropagation();
            this.onNavigateToGraphNode?.(btn.dataset.relNode);
          });
        });

        const anchor = card.querySelector(".card-actions");
        if (anchor && anchor.parentElement) {
          anchor.parentElement.insertBefore(strip, anchor);
        } else {
          card.appendChild(strip);
        }
      });
    }
  }

  _updateGraphBadges(stats) {
    if (stats && stats.matchedCount > 0) {
      if (this.matchBadge) this.matchBadge.hidden = false;
      if (this.matchBadgeText) {
        const edgeSuffix = stats.internalEdges > 0 ? ` · ${stats.internalEdges} citações` : "";
        this.matchBadgeText.textContent = `${stats.matchedCount} nós iluminados${edgeSuffix}`;
      }
      if (this.highlightLegend) this.highlightLegend.hidden = false;
      if (this.legendPassageCount) this.legendPassageCount.textContent = String(stats.passageCount);
      if (this.legendRefCount) this.legendRefCount.textContent = String(stats.refOnlyCount ?? stats.referenceCount);
    } else {
      if (this.matchBadge) this.matchBadge.hidden = true;
      if (this.highlightLegend) this.highlightLegend.hidden = true;
    }
  }

  restoreFromUrl() {
    const params = new window.URLSearchParams(window.location.search);
    const q = params.get("q");
    const mode = params.get("mode");
    const speaker = params.get("speaker") || "";
    if (mode && ["hybrid", "lexical", "vector"].includes(mode)) {
      this.modeSelect.value = mode;
    }
    if (speaker) {
      this.selectedSpeaker = speaker;
      this._syncSpeakerPills(speaker);
    } else {
      this.selectedSpeaker = "";
      this._syncSpeakerPills("");
    }
    if (q) {
      this.input.value = q;
      this.runSearch(q, this.modeSelect.value, speaker);
    }
  }
}
