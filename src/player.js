import { getCoverUrl } from "./covers.js";
import { directMediaUrl, formatTime } from "./utils.js";

/**
 * Single persistent sticky audio player shared across all Research Studio tabs.
 * Switching views NEVER unmounts or interrupts playback.
 */
export class StudioPlayer {
  constructor() {
    this.dock = document.getElementById("studioPlayer");
    this.audio = document.getElementById("audioPlayer");
    this.coverSlotEl = document.getElementById("playerCoverSlot");
    this.titleEl = document.getElementById("playerTitle");
    this.windowEl = document.getElementById("playerWindow");
    this.speakerEl = document.getElementById("playerSpeaker");
    this.hintEl = document.getElementById("playerHint");
    this.queueMetaEl = document.getElementById("playerQueueMeta");
    this.prevBtn = document.getElementById("playerPrevBtn");
    this.nextBtn = document.getElementById("playerNextBtn");
    this.autoAdvanceCheck = document.getElementById("playerAutoAdvance");
    this.autoAdvanceWrap = document.getElementById("playerAutoAdvanceWrap");
    this.closeBtn = document.getElementById("closePlayerBtn");

    this.currentClip = null;
    this.queue = [];
    this.queueIndex = -1;
    this.autoStopAtEnd = false;
    this._advancing = false;
    this._listeners = new Set();

    this._bindEvents();
  }

  onChange(fn) {
    this._listeners.add(fn);
    return () => this._listeners.delete(fn);
  }

  _emit() {
    const state = {
      clip: this.currentClip,
      queue: this.queue,
      queueIndex: this.queueIndex,
    };
    for (const fn of this._listeners) {
      try {
        fn(state);
      } catch {
        // ignore listener errors
      }
    }
  }

  _bindEvents() {
    this.closeBtn?.addEventListener("click", () => {
      this.audio.pause();
      this.dock.hidden = true;
      document.body.classList.remove("has-player");
      this.queue = [];
      this.queueIndex = -1;
      this.currentClip = null;
      this._emit();
    });

    this.prevBtn?.addEventListener("click", () => {
      if (this.queue.length > 0 && this.queueIndex > 0) {
        this._playQueueAt(this.queueIndex - 1);
      }
    });

    this.nextBtn?.addEventListener("click", () => {
      if (this.queue.length > 0 && this.queueIndex + 1 < this.queue.length) {
        this._playQueueAt(this.queueIndex + 1);
      }
    });

    this.audio.addEventListener("timeupdate", () => {
      if (this._advancing) return;
      const clip = this.currentClip;
      if (!clip || clip.endSec == null) return;
      const autoOn = this.autoAdvanceCheck?.checked ?? false;
      if (this.queue.length > 1 && autoOn && this.audio.currentTime >= Number(clip.endSec)) {
        if (this.queueIndex + 1 < this.queue.length) {
          this._advancing = true;
          this._playQueueAt(this.queueIndex + 1);
          window.setTimeout(() => {
            this._advancing = false;
          }, 800);
        } else {
          this.audio.pause();
        }
      }
    });

    this.audio.addEventListener("ended", () => {
      const autoOn = this.autoAdvanceCheck?.checked ?? false;
      if (this.queue.length > 1 && autoOn && this.queueIndex + 1 < this.queue.length) {
        this._playQueueAt(this.queueIndex + 1);
      }
    });

    this.audio.addEventListener("error", () => {
      if (this.hintEl) {
        this.hintEl.textContent =
          "Não foi possível carregar o áudio oficial agora. Tente novamente em instantes.";
      }
    });
  }

  playClip(clip, { preserveQueue = false } = {}) {
    const mediaUrl = directMediaUrl(clip?.mediaUrl || clip?.media_url || "");
    if (!mediaUrl) {
      this.dock.hidden = false;
      document.body.classList.add("has-player");
      this.titleEl.textContent = clip?.title || "Áudio indisponível";
      this.windowEl.textContent = "";
      this.speakerEl.hidden = true;
      this.hintEl.textContent = "Áudio indisponível para este episódio.";
      return;
    }

    if (!preserveQueue) {
      this.queue = [];
      this.queueIndex = -1;
    }

    const start = Math.max(0, Number(clip.startSec ?? clip.start_sec ?? 0));
    const end = clip.endSec ?? clip.end_sec ?? null;
    const epNum = clip.episodeNumber ?? clip.episode_number ?? null;
    const title = clip.title || (epNum != null ? `Naruhodo #${epNum}` : "Trecho selecionado");
    const speaker = clip.speaker || "";
    const provenance = clip.provenance || "Áudio do episódio";

    this.currentClip = {
      ...clip,
      title,
      episodeNumber: epNum,
      startSec: start,
      endSec: end != null ? Number(end) : null,
      mediaUrl,
      speaker,
      provenance,
    };

    this.dock.hidden = false;
    document.body.classList.add("has-player");
    this.titleEl.textContent = title;
    if (this.coverSlotEl) {
      const coverUrl = clip.coverUrl || clip.cover_url || getCoverUrl(epNum ?? clip.fileId ?? clip.file_id);
      if (coverUrl) {
        let img = this.coverSlotEl.querySelector("img");
        if (!img) {
          img = document.createElement("img");
          img.className = "player-cover";
          img.width = 42;
          img.height = 42;
          img.referrerPolicy = "no-referrer";
          this.coverSlotEl.appendChild(img);
        }
        img.src = coverUrl;
        img.alt = `Capa: ${title}`;
        this.coverSlotEl.hidden = false;
      } else {
        this.coverSlotEl.hidden = true;
      }
    }
    this.windowEl.textContent =
      end != null ? `${formatTime(start)} – ${formatTime(end)}` : `A partir de ${formatTime(start)}`;

    if (speaker) {
      this.speakerEl.textContent = speaker;
      this.speakerEl.hidden = false;
    } else {
      this.speakerEl.hidden = true;
    }

    const hasQueue = this.queue.length > 1;
    this.queueMetaEl.hidden = !hasQueue;
    this.prevBtn.hidden = !hasQueue;
    this.nextBtn.hidden = !hasQueue;
    this.autoAdvanceWrap.hidden = !hasQueue;
    if (hasQueue) {
      this.queueMetaEl.textContent = `Trilha ${this.queueIndex + 1}/${this.queue.length}`;
      this.prevBtn.disabled = this.queueIndex <= 0;
      this.nextBtn.disabled = this.queueIndex >= this.queue.length - 1;
    }

    this.hintEl.textContent = `Tocando a partir de ${formatTime(start)} · ${provenance}`;

    const seekAndPlay = () => {
      try {
        this.audio.currentTime = start;
      } catch {
        // Some browsers require metadata before seeking
      }
      this.audio.play().catch(() => {});
    };

    if (this.audio.src !== mediaUrl) {
      this.audio.src = mediaUrl;
      this.audio.addEventListener("loadedmetadata", seekAndPlay, { once: true });
      this.audio.load();
    } else {
      seekAndPlay();
    }

    this._emit();
  }

  playQueue(clips, startIndex = 0) {
    if (!Array.isArray(clips) || clips.length === 0) return;
    this.queue = clips;
    this._playQueueAt(Math.max(0, Math.min(startIndex, clips.length - 1)));
  }

  _playQueueAt(idx) {
    this.queueIndex = idx;
    this.playClip(this.queue[idx], { preserveQueue: true });
  }
}
