import { coverImgHtml, loadCovers } from "../covers.js";
import {
  ICON_EXT,
  ICON_PLAY,
  apiFetch,
  clipExcerpt,
  escapeHtml,
  evidenceTierLabel,
  formatDurationMin,
  formatTime,
} from "../utils.js";

export class TrilhasView {
  constructor({ player, overlays, onNavigateToGraphNode }) {
    this.player = player;
    this.overlays = overlays;
    this.onNavigateToGraphNode = onNavigateToGraphNode;

    this.form = document.getElementById("trilhaForm");
    this.input = document.getElementById("trilhaInput");
    this.maxSelect = document.getElementById("trilhaMaxClips");
    this.statusEl = document.getElementById("trilhaStatus");
    this.resultsEl = document.getElementById("trilhaResults");

    this.currentData = null;
    this.activeQueueClips = [];

    this._bind();
  }

  _bind() {
    this.form?.addEventListener("submit", (e) => {
      e.preventDefault();
      this.buildTrilha(this.input.value, Number(this.maxSelect.value || 6));
    });

    document.querySelectorAll("#view-trilhas .chip[data-topic]").forEach((chip) => {
      chip.addEventListener("click", () => {
        this.input.value = chip.dataset.topic || "";
        this.buildTrilha(this.input.value, Number(this.maxSelect.value || 6));
      });
    });

    this.player.onChange(({ clip }) => {
      this._highlightPlayingStep(clip);
    });
  }

  _highlightPlayingStep(clip) {
    if (!this.resultsEl) return;
    this.resultsEl.querySelectorAll(".trilha-card").forEach((el) => {
      const match =
        clip &&
        el.dataset.ep === String(clip.episodeNumber ?? "") &&
        Math.abs(Number(el.dataset.start || -1) - Number(clip.startSec ?? -99)) < 2;
      el.classList.toggle("is-playing", Boolean(match));
    });
  }

  async buildTrilha(topic, maxClips = 6) {
    const clean = (topic || "").trim();
    if (!clean) {
      this.statusEl.textContent = "Digite um tema ou objetivo de estudo para montar a trilha.";
      this.statusEl.hidden = false;
      return;
    }

    this.statusEl.textContent = `Montando trilha de estudo sobre "${clean}"...`;
    this.statusEl.classList.remove("error");
    this.statusEl.hidden = false;

    try {
      const [data] = await Promise.all([
        apiFetch(`/api/trilha?q=${encodeURIComponent(clean)}&max_clips=${encodeURIComponent(maxClips)}`),
        loadCovers(),
      ]);
      this.currentData = data;
      if (!data.clips || data.clips.length === 0) {
        this.resultsEl.innerHTML = `<div class="empty-state">Nenhum trecho encontrado para montar uma trilha sobre "${escapeHtml(clean)}".</div>`;
        this.statusEl.hidden = true;
        return;
      }

      this.statusEl.hidden = true;
      this._renderTrilha(data);
    } catch {
      this.statusEl.textContent =
        "Não foi possível montar a trilha agora. Tente novamente em instantes ou escolha outro tema.";
      this.statusEl.classList.add("error");
    }
  }

  _toQueueItems(clips) {
    return clips.map((c) => ({
      title: `Passo ${c.step}: ${c.episode_title}`,
      episodeNumber: c.episode_number,
      startSec: c.clip_start_sec,
      endSec: c.clip_end_sec,
      mediaUrl: c.media_url,
      speaker: c.speaker,
      provenance: `Trilha de Estudo · ${c.stage}`,
    }));
  }

  _renderTrilha(data) {
    const clips = data.clips || [];
    const reading = data.reading_list || [];
    this.activeQueueClips = this._toQueueItems(clips);

    this.resultsEl.innerHTML = `
      <div class="trilha-summary-bar">
        <div>
          <h2>Trilha: “${escapeHtml(data.query)}”</h2>
          <div class="muted-sm">${clips.length} trechos em episódios diferentes · duração estimada ${formatDurationMin(data.total_clip_duration_sec)} · ${reading.length} leituras recomendadas</div>
        </div>
        <button type="button" id="playFullTrilhaBtn" class="btn btn-primary">${ICON_PLAY} Ouvir trilha completa em sequência</button>
      </div>

      <div class="trilha-grid">
        <div class="trilha-col">
          <div class="col-header">
            <h3>Sequência de áudio</h3>
            <span class="count-pill">${clips.length}</span>
          </div>
          <div id="trilhaClipsList" class="cards"></div>
        </div>

        <div class="trilha-col">
          <div class="col-header">
            <h3>Lista de leitura</h3>
            <span class="count-pill">${reading.length}</span>
          </div>
          <div id="trilhaReadingList" class="cards"></div>
        </div>
      </div>
    `;

    this.resultsEl.querySelector("#playFullTrilhaBtn")?.addEventListener("click", () => {
      this.player.playQueue(this.activeQueueClips, 0);
    });

    const clipsList = this.resultsEl.querySelector("#trilhaClipsList");
    clips.forEach((c, idx) => {
      const card = document.createElement("article");
      card.className = "card trilha-card";
      card.dataset.ep = String(c.episode_number ?? "");
      card.dataset.start = String(c.clip_start_sec ?? "");

      const metaParts = [
        `<span class="entry-meta-accent">PASSO ${String(c.step).padStart(2, "0")}</span>`,
        `<span>${escapeHtml(c.stage)}</span>`,
        `<span>#${c.episode_number ?? "?"}</span>`,
      ];
      if (c.year) metaParts.push(`<span>${c.year}</span>`);
      metaParts.push(`<span>${formatTime(c.clip_start_sec)} – ${formatTime(c.clip_end_sec)}</span>`);
      if (c.speaker) metaParts.push(`<span class="entry-meta-speaker">${escapeHtml(c.speaker)}</span>`);

      const epKey = c.file_id || c.episode_number;
      const cov = coverImgHtml(epKey, c.episode_title, "md");
      card.innerHTML = `
        <div class="ep-entry-row">
          ${cov ? `<button type="button" class="ep-cover-btn" data-open-ep-cover="${escapeHtml(String(epKey))}" aria-label="Abrir episódio">${cov}</button>` : ""}
          <div class="ep-entry-body">
            <div class="entry-meta">${metaParts.join('<span class="entry-meta-sep">·</span>')}</div>
            <h4 class="card-title">${escapeHtml(c.episode_title)}</h4>
            <p class="excerpt">${escapeHtml(clipExcerpt(c.excerpt || "", 240))}</p>
            <div class="card-actions"></div>
          </div>
        </div>
      `;
      card.querySelector("[data-open-ep-cover]")?.addEventListener("click", () => {
        if (epKey) this.overlays.openEpisode(String(epKey));
      });

      const actions = card.querySelector(".card-actions");
      if (c.media_url) {
        const playBtn = document.createElement("button");
        playBtn.type = "button";
        playBtn.className = "btn btn-primary btn-sm";
        playBtn.innerHTML = `${ICON_PLAY} Ouvir passo ${c.step} (${formatTime(c.clip_start_sec)})`;
        playBtn.addEventListener("click", () => {
          this.player.playQueue(this.activeQueueClips, idx);
        });
        actions.appendChild(playBtn);
      }
      if (c.file_id) {
        const dBtn = document.createElement("button");
        dBtn.type = "button";
        dBtn.className = "btn btn-secondary btn-sm";
        dBtn.textContent = "Abrir episódio";
        dBtn.addEventListener("click", () => this.overlays.openEpisode(c.file_id));
        actions.appendChild(dBtn);
      }
      if (c.graph_node_id != null) {
        const gBtn = document.createElement("button");
        gBtn.type = "button";
        gBtn.className = "btn btn-ghost btn-sm";
        gBtn.textContent = `Mapa (#${c.graph_node_id})`;
        gBtn.addEventListener("click", () => this.onNavigateToGraphNode?.(c.graph_node_id));
        actions.appendChild(gBtn);
      }
      clipsList.appendChild(card);
    });

    const readingList = this.resultsEl.querySelector("#trilhaReadingList");
    if (reading.length === 0) {
      readingList.innerHTML = `<div class="empty-state">Nenhuma referência bibliográfica associada a estes episódios.</div>`;
    } else {
      for (const ref of reading) {
        const wm = ref.work_metadata;
        const card = document.createElement("article");
        card.className = "card";
        const epsText = (ref.episodes || []).map((e) => `#${e.episode_number}`).join(", ");
        const rMeta = [];
        if (epsText) rMeta.push(`<span class="entry-meta-bib">${escapeHtml(epsText)}</span>`);
        if (wm?.publication_year) rMeta.push(`<span>${wm.publication_year}</span>`);
        if (wm?.journal) rMeta.push(`<span>${escapeHtml(wm.journal)}</span>`);
        if (wm?.evidence_tier) rMeta.push(`<span>${escapeHtml(evidenceTierLabel(wm.evidence_tier))}</span>`);
        card.innerHTML = `
          ${rMeta.length ? `<div class="entry-meta">${rMeta.join('<span class="entry-meta-sep">·</span>')}</div>` : ""}
          <div class="raw-note">${escapeHtml(clipExcerpt(ref.raw_note_text || ref.display_text || "", 240))}</div>
          <div class="card-actions"></div>
        `;
        const actions = card.querySelector(".card-actions");
        if (ref.target_url) {
          const a = document.createElement("a");
          a.href = ref.target_url;
          a.target = "_blank";
          a.rel = "noopener noreferrer";
          a.className = "btn btn-primary btn-xs";
          a.innerHTML = `Abrir obra ${ICON_EXT}`;
          actions.appendChild(a);
        }
        if (ref.canonical_key) {
          const b = document.createElement("button");
          b.type = "button";
          b.className = "btn btn-secondary btn-xs";
          b.textContent = "Ver episódios com esta fonte";
          b.addEventListener("click", () => this.overlays.openWork(ref.canonical_key, ref.display_text || ref.canonical_key));
          actions.appendChild(b);
        }
        readingList.appendChild(card);
      }
    }
  }
}
