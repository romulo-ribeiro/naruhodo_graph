import { coverImgHtml, loadCovers } from "./covers.js";
import {
  ICON_PLAY,
  apiFetch,
  citationStatusInfo,
  escapeHtml,
  evidenceTierLabel,
  formatDurationMin,
  formatTime,
  graphUrl,
} from "./utils.js";

/**
 * Shared Episode Detail Drawer & Reverse Work Lookup Modal.
 */
export class StudioOverlays {
  constructor({ player, onNavigateToGraphNode }) {
    this.player = player;
    this.onNavigateToGraphNode = onNavigateToGraphNode;

    this.drawer = document.getElementById("episodeDrawer");
    this.drawerBackdrop = document.getElementById("drawerBackdrop");
    this.drawerTitle = document.getElementById("drawerTitle");
    this.drawerBody = document.getElementById("drawerBody");
    this.closeDrawerBtn = document.getElementById("closeDrawerBtn");

    this.workModal = document.getElementById("workModal");
    this.workBackdrop = document.getElementById("workBackdrop");
    this.workPanelTitle = document.getElementById("workPanelTitle");
    this.workMetaBox = document.getElementById("workMetaBox");
    this.workEpisodesList = document.getElementById("workEpisodesList");
    this.closeWorkBtn = document.getElementById("closeWorkBtn");

    this._drawerTrigger = null;
    this._workTrigger = null;

    this._ensureWorkModalOnTop();
    this._bind();
  }

  _bind() {
    this.closeDrawerBtn?.addEventListener("click", () => this.closeDrawer());
    this.drawerBackdrop?.addEventListener("click", () => this.closeDrawer());
    this.closeWorkBtn?.addEventListener("click", () => this.closeWorkModal());
    this.workBackdrop?.addEventListener("click", () => this.closeWorkModal());
    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      if (this.workModal && !this.workModal.hidden) {
        this.closeWorkModal();
        return;
      }
      if (this.drawer && !this.drawer.hidden) {
        this.closeDrawer();
      }
    });
  }

  _ensureWorkModalOnTop() {
    if (this.workBackdrop) {
      Object.assign(this.workBackdrop.style, {
        position: "fixed",
        inset: "0",
        zIndex: "60",
        background: "rgba(15, 23, 42, 0.45)",
      });
    }
    if (this.workModal) {
      Object.assign(this.workModal.style, {
        position: "fixed",
        top: "50%",
        left: "50%",
        transform: "translate(-50%, -50%)",
        zIndex: "61",
        width: "min(560px, 94vw)",
        maxHeight: "82vh",
        overflowY: "auto",
        margin: "0",
        boxShadow: "0 20px 60px rgba(15, 23, 42, 0.28)",
      });
    }
  }

  closeWorkModal({ restoreFocus = true } = {}) {
    if (this.workModal) this.workModal.hidden = true;
    if (this.workBackdrop) this.workBackdrop.hidden = true;
    if (restoreFocus && this._workTrigger && this._workTrigger.isConnected) {
      this._workTrigger.focus({ preventScroll: true });
    }
    this._workTrigger = null;
  }

  closeDrawer({ restoreFocus = true } = {}) {
    if (this.drawer) this.drawer.hidden = true;
    if (this.drawerBackdrop) this.drawerBackdrop.hidden = true;
    if (restoreFocus && this._drawerTrigger && this._drawerTrigger.isConnected) {
      this._drawerTrigger.focus({ preventScroll: true });
    }
    this._drawerTrigger = null;
  }

  async openEpisode(fileId) {
    if (!fileId) return;
    const wasOpen = this.drawer && !this.drawer.hidden;
    if (!wasOpen) {
      const active = document.activeElement;
      this._drawerTrigger =
        active &&
        active !== document.body &&
        typeof active.focus === "function" &&
        !this.workModal?.contains(active) &&
        active !== this.workModal
          ? active
          : null;
    }
    this.drawer.hidden = false;
    this.drawerBackdrop.hidden = false;
    if (!wasOpen) {
      this.drawer.setAttribute("tabindex", "-1");
      this.drawer.focus({ preventScroll: true });
    }
    this.drawerTitle.textContent = `Carregando episódio #${fileId}...`;
    this.drawerBody.innerHTML = `<div class="loading-box">Carregando ficha do episódio, citações e referências...</div>`;

    try {
      const [data] = await Promise.all([apiFetch(`/api/recording/${encodeURIComponent(fileId)}`), loadCovers()]);
      this._renderEpisodeDrawer(data);
    } catch {
      this.drawerTitle.textContent = `Episódio #${fileId}`;
      this.drawerBody.innerHTML = `<div class="empty-state">Não foi possível carregar os detalhes deste episódio agora. Tente novamente em instantes.</div>`;
    }
  }

  _renderEpisodeDrawer(ep) {
    this.drawerTitle.textContent = ep.title || `Naruhodo #${ep.file_id}`;
    this.drawerBody.innerHTML = "";

    // Header meta & quick actions with official episode cover
    const topMeta = document.createElement("div");
    topMeta.className = "drawer-section";
    const badges = [];
    if (ep.episode_number != null) badges.push(`<span class="badge badge-passage">#${ep.episode_number}</span>`);
    if (ep.duration_sec) badges.push(`<span class="badge">${formatDurationMin(ep.duration_sec)}</span>`);
    if (ep.pub_date) badges.push(`<span class="badge">${escapeHtml(ep.pub_date.slice(0, 16))}</span>`);
    const covHtml = coverImgHtml(ep.file_id || ep.episode_number, ep.title, "lg");
    topMeta.innerHTML = `
      <div class="ep-entry-row ep-entry-row-lg">
        ${covHtml}
        <div class="ep-entry-body">
          <div class="card-meta">${badges.join("")}</div>
          <div class="drawer-actions-slot"></div>
        </div>
      </div>`;

    const actions = document.createElement("div");
    actions.className = "card-actions";
    if (ep.media_url) {
      const playBtn = document.createElement("button");
      playBtn.type = "button";
      playBtn.className = "btn btn-primary btn-sm";
      playBtn.innerHTML = `${ICON_PLAY} Ouvir episódio do início`;
      playBtn.addEventListener("click", () => {
        this.player.playClip({
          title: ep.title,
          episodeNumber: ep.episode_number,
          startSec: 0,
          endSec: null,
          mediaUrl: ep.media_url,
          provenance: "Áudio do episódio",
        });
      });
      actions.appendChild(playBtn);
    }
    if (ep.graph_node_id != null) {
      const focusBtn = document.createElement("button");
      focusBtn.type = "button";
      focusBtn.className = "btn btn-secondary btn-sm";
      focusBtn.textContent = `Ver no mapa (#${ep.graph_node_id})`;
      focusBtn.addEventListener("click", () => {
        this.closeDrawer({ restoreFocus: false });
        this.onNavigateToGraphNode?.(ep.graph_node_id);
      });
      actions.appendChild(focusBtn);

      const origLink = document.createElement("a");
      origLink.href = graphUrl(ep.graph_node_id);
      origLink.className = "btn btn-ghost btn-sm";
      origLink.textContent = "Mapa original ↗";
      actions.appendChild(origLink);
    }
    if (ep.youtube_url) {
      const ytLink = document.createElement("a");
      ytLink.href = ep.youtube_url;
      ytLink.target = "_blank";
      ytLink.rel = "noopener noreferrer";
      ytLink.className = "btn btn-ghost btn-sm";
      ytLink.textContent = "YouTube ↗";
      actions.appendChild(ytLink);
    }
    topMeta.querySelector(".drawer-actions-slot")?.appendChild(actions);
    this.drawerBody.appendChild(topMeta);

    // Speaker rhythm strip
    if (ep.dynamics) {
      const dyn = ep.dynamics;
      const sec = document.createElement("div");
      sec.className = "drawer-section";
      const altPct = Math.round((dyn.altay_share || 0) * 100);
      const kenPct = Math.round((dyn.ken_share || 0) * 100);
      sec.innerHTML = `
        <h4>Ritmo de fala (Altay ${altPct}% · Ken ${kenPct}%)</h4>
        <div class="mini-stats-row">
          <span>Altay: ${Math.round(dyn.wpm_altay || 0)} pal/min</span>
          <span>Ken: ${Math.round(dyn.wpm_ken || 0)} pal/min</span>
          <span>${dyn.turn_count || 0} trocas de fala</span>
        </div>
      `;
      if (Array.isArray(dyn.rhythm_strip) && dyn.rhythm_strip.length > 0) {
        const strip = document.createElement("div");
        strip.className = "rhythm-strip";
        strip.title = "Clique em qualquer segmento para ouvir aquele minuto do episódio";
        for (const bin of dyn.rhythm_strip) {
          const seg = document.createElement("button");
          seg.type = "button";
          const sp = String(bin.speaker || "").toLowerCase();
          seg.className = `rhythm-bin ${sp.includes("altay") ? "bin-altay" : sp.includes("ken") ? "bin-ken" : "bin-other"}`;
          seg.title = `${bin.speaker || "Outro"} · ${formatTime(bin.start_sec)} – ${formatTime(bin.end_sec)}`;
          seg.setAttribute(
            "aria-label",
            `Ouvir ${bin.speaker || "trecho"} em ${formatTime(bin.start_sec)}`,
          );
          seg.addEventListener("click", () => {
            if (!ep.media_url) return;
            this.player.playClip({
              title: ep.title,
              episodeNumber: ep.episode_number,
              startSec: bin.start_sec,
              endSec: bin.end_sec,
              mediaUrl: ep.media_url,
              speaker: bin.speaker,
              provenance: "Ritmo de fala",
            });
          });
          strip.appendChild(seg);
        }
        sec.appendChild(strip);
      }
      this.drawerBody.appendChild(sec);
    }

    // Citations outgoing & incoming
    const renderCitations = (title, list, direction) => {
      if (!list || list.length === 0) return;
      const sec = document.createElement("div");
      sec.className = "drawer-section";
      sec.innerHTML = `<h4>${title} (${list.length})</h4>`;
      const ul = document.createElement("div");
      ul.className = "drawer-list";
      for (const c of list.slice(0, 20)) {
        const st = citationStatusInfo(c.status);
        const otherId = direction === "out" ? c.target_node : c.source_node;
        const otherTitle = direction === "out" ? c.target_title : c.source_title;
        const item = document.createElement("div");
        item.className = "drawer-item";
        item.innerHTML = `
          <div class="drawer-item-head">
            <button type="button" class="link-btn" data-open-ep="${otherId}">#${otherId} — ${escapeHtml(otherTitle)}</button>
            <span class="badge badge-status-${st.tone}">${escapeHtml(st.label)}</span>
          </div>
        `;
        item.querySelector("[data-open-ep]")?.addEventListener("click", () => this.openEpisode(String(otherId)));

        if (Array.isArray(c.audio_evidence) && c.audio_evidence.length > 0) {
          const ev = c.audio_evidence[0];
          const p = document.createElement("p");
          p.className = "mini-excerpt";
          p.textContent = ev.excerpt || "";
          item.appendChild(p);
          if (ev.media_url) {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "btn btn-primary btn-xs";
            btn.innerHTML = `${ICON_PLAY} Ouvir trecho (${formatTime(ev.start_sec)})`;
            btn.addEventListener("click", () => {
              this.player.playClip({
                title: `Citação: #${c.source_node} → #${c.target_node}`,
                episodeNumber: c.source_node,
                startSec: ev.start_sec,
                endSec: ev.end_sec,
                mediaUrl: ev.media_url,
                speaker: ev.speaker,
                provenance: "Citação no áudio",
              });
            });
            item.appendChild(btn);
          }
        }
        ul.appendChild(item);
      }
      sec.appendChild(ul);
      this.drawerBody.appendChild(sec);
    };

    renderCitations("Citações feitas neste episódio", ep.citations_outgoing, "out");
    renderCitations("Citado por outros episódios", ep.citations_incoming, "in");

    // Uncited semantic bridges
    if (ep.uncited_bridges?.length) {
      const sec = document.createElement("div");
      sec.className = "drawer-section";
      sec.innerHTML = `<h4>Temas irmãos (sem citação) (${ep.uncited_bridges.length})</h4>`;
      for (const br of ep.uncited_bridges.slice(0, 6)) {
        const isA = br.source_node === ep.graph_node_id || br.ep_a === ep.episode_number;
        const otherId = isA ? br.target_node : br.source_node;
        const otherTitle = isA ? br.title_b : br.title_a;
        const item = document.createElement("div");
        item.className = "drawer-item bridge-accent";
        const simPct = br.combined_score ? `${Math.round(br.combined_score * 100)}%` : "";
        item.innerHTML = `
          <div class="drawer-item-head">
            <button type="button" class="link-btn" data-open-ep="${otherId}">#${otherId} — ${escapeHtml(otherTitle)}</button>
            ${simPct ? `<span class="badge badge-purple">Similaridade ${simPct}</span>` : ""}
          </div>
        `;
        item.querySelector("[data-open-ep]")?.addEventListener("click", () => this.openEpisode(String(otherId)));
        const firstBridge = br.bridges?.[0];
        if (firstBridge) {
          const pa = firstBridge.passage_a;
          const pb = firstBridge.passage_b;
          const pair = document.createElement("div");
          pair.className = "bridge-pair-mini";
          for (const [sideLabel, sidePass, sideTitle, sideNum] of [
            [`#${br.ep_a}`, pa, br.title_a, br.ep_a],
            [`#${br.ep_b}`, pb, br.title_b, br.ep_b],
          ]) {
            if (!sidePass) continue;
            const box = document.createElement("div");
            box.className = "bridge-quote";
            box.innerHTML = `<div class="bridge-quote-meta"><strong>${sideLabel}</strong> · ${formatTime(sidePass.start_sec)}</div><p>${escapeHtml((sidePass.excerpt || "").slice(0, 220))}...</p>`;
            if (sidePass.media_url) {
              const b = document.createElement("button");
              b.type = "button";
              b.className = "btn btn-secondary btn-xs";
              b.innerHTML = `${ICON_PLAY} Ouvir ${sideLabel} (${formatTime(sidePass.start_sec)})`;
              b.addEventListener("click", () => {
                this.player.playClip({
                  title: sideTitle,
                  episodeNumber: sideNum,
                  startSec: sidePass.start_sec,
                  endSec: sidePass.end_sec,
                  mediaUrl: sidePass.media_url,
                  speaker: sidePass.speaker,
                  provenance: "Episódio com tema parecido",
                });
              });
              box.appendChild(b);
            }
            pair.appendChild(box);
          }
          item.appendChild(pair);
        }
        sec.appendChild(item);
      }
      this.drawerBody.appendChild(sec);
    }

    // Shared papers (co-citations)
    if (ep.shared_paper_neighbors?.length) {
      const sec = document.createElement("div");
      sec.className = "drawer-section";
      sec.innerHTML = `<h4>Mesmo estudo citado (${ep.shared_paper_neighbors.length})</h4>`;
      for (const nb of ep.shared_paper_neighbors.slice(0, 8)) {
        const item = document.createElement("div");
        item.className = "drawer-item cocit-accent";
        item.innerHTML = `
          <div class="drawer-item-head">
            <button type="button" class="link-btn" data-open-ep="${nb.neighbor_node}">#${nb.neighbor_node} — ${escapeHtml(nb.neighbor_title)}</button>
            <span class="badge badge-reference">${nb.shared_count} obra(s) em comum</span>
          </div>
        `;
        item.querySelector("[data-open-ep]")?.addEventListener("click", () => this.openEpisode(String(nb.neighbor_node)));
        for (const w of (nb.shared_works || []).slice(0, 3)) {
          const wRow = document.createElement("div");
          wRow.className = "mini-work-row";
          wRow.textContent = w.display_text || w.canonical_key;
          if (w.canonical_key) {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "btn btn-ghost btn-xs";
            btn.textContent = "Ver obra";
            btn.addEventListener("click", () => this.openWork(w.canonical_key, w.display_text || w.canonical_key));
            wRow.appendChild(btn);
          }
          item.appendChild(wRow);
        }
        sec.appendChild(item);
      }
      this.drawerBody.appendChild(sec);
    }

    // Concept mentions
    if (ep.concepts?.length) {
      const sec = document.createElement("div");
      sec.className = "drawer-section";
      sec.innerHTML = `<h4>Conceitos recorrentes mencionados (${ep.concepts.length})</h4>`;
      const row = document.createElement("div");
      row.className = "chip-row";
      for (const c of ep.concepts) {
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = "chip";
        chip.innerHTML = `${ICON_PLAY} ${escapeHtml(c.concept_label)} (${formatTime(c.start_sec)})`;
        chip.addEventListener("click", () => {
          this.player.playClip({
            title: `${ep.title} — ${c.concept_label}`,
            episodeNumber: ep.episode_number,
            startSec: c.start_sec,
            endSec: c.end_sec,
            mediaUrl: c.media_url || ep.media_url,
            speaker: c.speaker,
            provenance: "Conceito recorrente",
          });
        });
        row.appendChild(chip);
      }
      sec.appendChild(row);
      this.drawerBody.appendChild(sec);
    }

    // Bibliography
    if (ep.bibliography?.length) {
      const sec = document.createElement("div");
      sec.className = "drawer-section";
      sec.innerHTML = `<h4>Bibliografia nas notas (${ep.bibliography.length})</h4>`;
      for (const ref of ep.bibliography.slice(0, 25)) {
        const item = document.createElement("div");
        item.className = "drawer-item";
        const meta = ref.work_metadata;
        const metaBadges = [];
        if (meta?.journal) metaBadges.push(`<span class="badge">${escapeHtml(meta.journal)}</span>`);
        if (meta?.publication_year) metaBadges.push(`<span class="badge">${meta.publication_year}</span>`);
        if (meta?.evidence_tier) metaBadges.push(`<span class="badge badge-reference">${escapeHtml(evidenceTierLabel(meta.evidence_tier))}</span>`);
        if (meta?.is_oa) metaBadges.push(`<span class="badge">Acesso aberto</span>`);

        item.innerHTML = `
          ${metaBadges.length ? `<div class="card-meta">${metaBadges.join("")}</div>` : ""}
          <div class="mini-excerpt">${escapeHtml(ref.raw_note_text || ref.display_text || "")}</div>
        `;
        const refActions = document.createElement("div");
        refActions.className = "card-actions";
        if (ref.target_url) {
          const a = document.createElement("a");
          a.href = ref.target_url;
          a.target = "_blank";
          a.rel = "noopener noreferrer";
          a.className = "btn btn-secondary btn-xs";
          a.textContent = "Abrir obra ↗";
          refActions.appendChild(a);
        }
        if (ref.canonical_key) {
          const b = document.createElement("button");
          b.type = "button";
          b.className = "btn btn-ghost btn-xs";
          b.textContent = "Episódios com esta fonte";
          b.addEventListener("click", () => this.openWork(ref.canonical_key, ref.display_text || ref.canonical_key));
          refActions.appendChild(b);
        }
        if (refActions.children.length) item.appendChild(refActions);
        sec.appendChild(item);
      }
      this.drawerBody.appendChild(sec);
    }
  }

  async openWork(canonicalKey, label) {
    if (!this.workModal || this.workModal.hidden) {
      const active = document.activeElement;
      this._workTrigger =
        active && active !== document.body && typeof active.focus === "function" ? active : null;
    }
    this.workModal.hidden = false;
    if (this.workBackdrop) this.workBackdrop.hidden = false;
    this.workModal.setAttribute("tabindex", "-1");
    this.workModal.focus({ preventScroll: true });
    this.workPanelTitle.textContent = `Obra referenciada: ${label || canonicalKey}`;
    this.workMetaBox.innerHTML = "";
    this.workEpisodesList.innerHTML = "<li>Carregando...</li>";

    try {
      const data = await apiFetch(`/api/work?key=${encodeURIComponent(canonicalKey)}`);
      const meta = data.metadata;
      if (meta) {
        const authors = (meta.authors || []).slice(0, 5).join(", ");
        this.workMetaBox.innerHTML = `
          <div class="work-meta-card">
            <div class="card-meta">
              ${meta.journal ? `<span class="badge">${escapeHtml(meta.journal)}</span>` : ""}
              ${meta.publication_year ? `<span class="badge">${meta.publication_year}</span>` : ""}
              ${meta.evidence_tier ? `<span class="badge badge-reference">${escapeHtml(evidenceTierLabel(meta.evidence_tier))}</span>` : ""}
              ${meta.cited_by_count != null ? `<span class="badge">${meta.cited_by_count} citações</span>` : ""}
              ${meta.is_oa ? `<span class="badge badge-passage">Acesso aberto</span>` : ""}
            </div>
            ${meta.title ? `<div><strong>${escapeHtml(meta.title)}</strong></div>` : ""}
            ${authors ? `<div class="muted-sm">${escapeHtml(authors)}</div>` : ""}
            ${meta.openalex_id ? `<a href="${escapeHtml(meta.openalex_id)}" target="_blank" rel="noopener noreferrer" class="btn btn-secondary btn-xs" style="margin-top:0.4rem">Ver ficha acadêmica ↗</a>` : ""}
          </div>
        `;
      }

      this.workEpisodesList.innerHTML = "";
      if (!data.episodes || data.episodes.length === 0) {
        this.workEpisodesList.innerHTML = "<li>Nenhum episódio encontrado.</li>";
        return;
      }
      for (const ep of data.episodes) {
        const li = document.createElement("li");
        const strong = document.createElement("strong");
        strong.textContent = ep.episode_title || `Naruhodo #${ep.episode_number}`;
        li.appendChild(strong);
        const fid = ep.file_id || (ep.episode_number != null ? String(ep.episode_number) : null);
        if (fid) {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "btn btn-ghost btn-xs";
          btn.style.marginLeft = "0.5rem";
          btn.textContent = "Abrir episódio";
          btn.addEventListener("click", () => {
            this.closeWorkModal({ restoreFocus: false });
            this.openEpisode(fid);
          });
          li.appendChild(btn);
        }
        if (ep.graph_node_id != null) {
          const gbtn = document.createElement("button");
          gbtn.type = "button";
          gbtn.className = "btn btn-ghost btn-xs";
          gbtn.textContent = `Mapa (#${ep.graph_node_id})`;
          gbtn.addEventListener("click", () => {
            this.closeWorkModal({ restoreFocus: false });
            this.onNavigateToGraphNode?.(ep.graph_node_id);
          });
          li.appendChild(gbtn);
        }
        this.workEpisodesList.appendChild(li);
      }
      this.workModal.scrollIntoView({ behavior: "smooth", block: "nearest" });
    } catch {
      this.workEpisodesList.innerHTML = "<li>Não foi possível consultar os episódios desta referência.</li>";
    }
  }
}
