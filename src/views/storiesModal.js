import { coverImgHtml, getShowCoverUrl, onCoversReady } from "../covers.js";
import {
  DEFAULT_INTERVIEW_SUMMARY,
  INTERVIEW_FIELDS,
  loadInterviewBridges,
  loadInterviews,
} from "../interviews.js";
import { defaultLiveStats, loadLiveStats } from "../liveStats.js";
import { compactEpisodeTitle, escapeHtml } from "../utils.js";

const TOTAL_STORIES = 7;
const LAST_INDEX = TOTAL_STORIES - 1;
const STORY_LABELS = ["Década", "Conceitos", "Vozes", "Rede", "Entrevistas", "Trilha", "Explorar"];
const PT_MONTHS = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];

function formatMonthYearPt(isoDate) {
  const m = String(isoDate || "").match(/^(\d{4})-(\d{2})/);
  if (!m) return "";
  const monthIdx = Number(m[2]) - 1;
  return PT_MONTHS[monthIdx] ? `${PT_MONTHS[monthIdx]}/${m[1]}` : m[1];
}

const STORY_TOPICS = {
  habitos: {
    label: "Hábitos",
    title: "Mudança de hábitos",
    mins: "12 min",
    query: "mudança de hábitos e procrastinação",
    items: [
      { num: "01", title: "Jejum de dopamina funciona?", meta: "#363 · 47:03" },
      { num: "02", title: "Por que procrastinamos?", meta: "#187 · 26:47" },
      { num: "03", title: "Por que amamos vilões?", meta: "#325 · 31:15" },
    ],
  },
  sono: {
    label: "Sono",
    title: "Sono e cronobiologia",
    mins: "14 min",
    query: "sono ritmo circadiano cafeína",
    items: [
      { num: "01", title: "Chá de camomila acalma?", meta: "#1 · 02:15" },
      { num: "02", title: "Precisamos dormir 8 horas?", meta: "#118 · 19:20" },
      { num: "03", title: "Ritmo circadiano e foco", meta: "#389 · 24:10" },
    ],
  },
  ciencia: {
    label: "Ciência",
    title: "Método e 4 causas",
    mins: "18 min",
    query: "quatro causas de aristóteles método científico",
    items: [
      { num: "01", title: "A ciência explica tudo? (P2)", meta: "#160 · 29:27" },
      { num: "02", title: "Causalidade vs. correlação", meta: "#201 · 15:40" },
      { num: "03", title: "Efeito placebo na prática", meta: "#312 · 22:05" },
    ],
  },
  ia: {
    label: "IA",
    title: "IA, mente e linguagem",
    mins: "16 min",
    query: "inteligência artificial cognição linguagem",
    items: [
      { num: "01", title: "IA & Cognição humana", meta: "#450 · 34:10" },
      { num: "02", title: "Máquinas podem pensar?", meta: "#398 · 21:45" },
      { num: "03", title: "Vieses nos algoritmos", meta: "#431 · 27:30" },
    ],
  },
};

export class StoriesModal {
  constructor({ onPlayEpisode, onOpenGraph, onOpenInterviews, onNavigateTab, onLaunchTrail, onClose }) {
    this.overlay = document.getElementById("storiesOverlay");
    this.device = document.getElementById("storyDevice");
    this.prevFloatBtn = document.getElementById("storyPrevFloat");
    this.nextFloatBtn = document.getElementById("storyNextFloat");
    this.onPlayEpisode = onPlayEpisode;
    this.onOpenGraph = onOpenGraph;
    this.onOpenInterviews = onOpenInterviews;
    this.onNavigateTab = onNavigateTab;
    this.onLaunchTrail = onLaunchTrail;
    this.onClose = onClose;

    this.index = 0;
    this.selectedTopic = "habitos";
    this.shareNotice = "";
    this.stats = defaultLiveStats();
    this.interviewData = null;
    this.bridgeData = null;
    this._touchStart = null;
    this._suppressTapUntil = 0;
    this._lastFocused = null;

    this._hydrateData();
    onCoversReady(() => {
      if (this.overlay && !this.overlay.hidden) {
        this._render();
      }
    });
    window.addEventListener("naruhodo:theme-change", () => {
      if (this.overlay && !this.overlay.hidden) {
        this._render();
      }
    });

    this.prevFloatBtn?.addEventListener("click", () => this.prev());
    this.nextFloatBtn?.addEventListener("click", () => this.next());

    this._onKey = (e) => {
      if (!this.overlay || this.overlay.hidden) return;
      if (e.key === "Escape") {
        this.close();
      } else if (e.key === "ArrowRight") {
        this.next();
      } else if (e.key === "ArrowLeft") {
        this.prev();
      } else if (e.key === "Tab") {
        this._trapFocus(e);
      }
    };
    window.addEventListener("keydown", this._onKey);

    this.overlay?.addEventListener("click", (e) => {
      if (e.target === this.overlay || e.target.classList?.contains("story-stage")) {
        this.close();
      }
    });

    this._bindGestures();
  }

  _trapFocus(e) {
    if (!this.overlay) return;
    const focusables = [...this.overlay.querySelectorAll("button:not(:disabled), a[href], [tabindex]:not([tabindex='-1'])")]
      .filter((el) => el.offsetParent !== null);
    if (!focusables.length) return;
    const first = focusables[0];
    const last = focusables[focusables.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  }

  _bindGestures() {
    if (!this.device) return;
    const isInteractive = (el) => Boolean(el?.closest?.("button, a, input, select, [role='button']"));
    const isMobileLike = () =>
      Boolean(window.matchMedia?.("(max-width: 767px), (hover: none) and (pointer: coarse)").matches);

    this.device.addEventListener(
      "touchstart",
      (e) => {
        if (!e.touches || e.touches.length !== 1 || isInteractive(e.target)) {
          this._touchStart = null;
          return;
        }
        const t = e.touches[0];
        const body = this.device.querySelector(".story-body");
        this._touchStart = {
          x: t.clientX,
          y: t.clientY,
          scrollTop: body ? body.scrollTop : 0,
        };
      },
      { passive: true },
    );

    this.device.addEventListener(
      "touchend",
      (e) => {
        const start = this._touchStart;
        this._touchStart = null;
        if (!start || !e.changedTouches || e.changedTouches.length !== 1) return;
        const t = e.changedTouches[0];
        const dx = t.clientX - start.x;
        const dy = t.clientY - start.y;

        if (Math.abs(dx) > 44 && Math.abs(dx) > Math.abs(dy) * 1.2) {
          this._suppressTapUntil = Date.now() + 300;
          if (dx < 0) this.next();
          else this.prev();
        } else if (dy > 85 && Math.abs(dy) > Math.abs(dx) * 1.4 && start.scrollTop <= 2) {
          this._suppressTapUntil = Date.now() + 300;
          this.close();
        }
      },
      { passive: true },
    );

    this.device.addEventListener("click", (e) => {
      if (!isMobileLike()) return;
      if (Date.now() < this._suppressTapUntil) return;
      if (isInteractive(e.target)) return;
      const selection = window.getSelection?.();
      if (selection && String(selection).trim()) return;
      const rect = this.device.getBoundingClientRect();
      if (!rect.width) return;
      const relX = (e.clientX - rect.left) / rect.width;
      if (relX < 0.32) this.prev();
      else this.next();
    });
  }

  _hydrateData() {
    const rerenderIfOpen = () => {
      if (this.overlay && !this.overlay.hidden) {
        this._render();
      }
    };
    loadLiveStats().then((live) => {
      this.stats = live;
      rerenderIfOpen();
    });
    loadInterviews().then((data) => {
      this.interviewData = data;
      rerenderIfOpen();
    });
    loadInterviewBridges().then((data) => {
      this.bridgeData = data;
      rerenderIfOpen();
    });
  }

  open(startIndex = 0) {
    if (!this.overlay) return;
    this._lastFocused = document.activeElement;
    this.index = Math.max(0, Math.min(LAST_INDEX, startIndex));
    this.overlay.hidden = false;
    document.body.style.overflow = "hidden";
    this._render();
    this.device?.querySelector("[data-story-close]")?.focus();
    this._hydrateData();
  }

  close() {
    if (!this.overlay || this.overlay.hidden) return;
    this.overlay.hidden = true;
    document.body.style.overflow = "";
    const restore = this._lastFocused;
    this._lastFocused = null;
    if (restore && typeof restore.focus === "function") {
      restore.focus();
    }
    this.onClose?.();
  }

  goTo(targetIndex) {
    const clamped = Math.max(0, Math.min(LAST_INDEX, Number(targetIndex)));
    if (clamped !== this.index) {
      this.index = clamped;
      this._render();
    }
  }

  next() {
    if (this.index < LAST_INDEX) {
      this.index += 1;
      this._render();
    }
  }

  prev() {
    if (this.index > 0) {
      this.index -= 1;
      this._render();
    }
  }

  _render() {
    if (!this.device) return;
    const dark = document.documentElement.dataset.theme === "dark";
    const themes = ["theme-paper", "theme-cobalt", "theme-ink", "theme-ink", "theme-interview", "theme-paper", "theme-ink"];
    this.device.className = `story-device ${themes[this.index]}`;

    if (this.prevFloatBtn) this.prevFloatBtn.disabled = this.index === 0;
    if (this.nextFloatBtn) this.nextFloatBtn.disabled = this.index === LAST_INDEX;

    const prog = Array.from({ length: TOTAL_STORIES }, (_, i) => i)
      .map(
        (i) => `
        <button type="button" class="story-prog-btn ${i <= this.index ? "is-done" : ""} ${i === this.index ? "is-current" : ""}" data-story-goto="${i}" aria-label="Ir para slide ${i + 1}: ${escapeHtml(STORY_LABELS[i])}" aria-current="${i === this.index ? "step" : "false"}">
          <span class="story-prog-seg"></span>
          <span class="story-prog-label">0${i + 1} ${escapeHtml(STORY_LABELS[i])}</span>
        </button>`,
      )
      .join("");

    let bodyHtml = "";
    let ctaHtml = "";
    const d = this.stats || defaultLiveStats();
    const isum = this.interviewData?.summary || DEFAULT_INTERVIEW_SUMMARY;
    const bsum = this.bridgeData?.summary || null;
    const interviewHoursPt = String(isum.total_hours ?? 131.7).replace(".", ",");

    if (this.index === 0) {
      const showCover = getShowCoverUrl();
      bodyHtml = `
        <div class="story-split">
          <div class="story-col-narrative">
            <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:0.75rem">
              <div>
                <p class="retro-kicker kicker-hanko" style="margin-bottom:0.3rem">Edição de 10 anos · 2016–2026</p>
                <h2 style="font-family:var(--font-display);font-weight:800;font-size:clamp(1.75rem, 6.5vw, 2.35rem);line-height:1.02;margin:0;letter-spacing:-0.03em">10 anos de<br>Naruhodo!</h2>
              </div>
              <img class="story-show-cover" src="${escapeHtml(showCover)}" alt="Capa oficial do Naruhodo!" width="78" height="78" decoding="async" referrerpolicy="no-referrer">
            </div>
            <p style="margin:0;color:var(--zine-text-paper-muted);font-size:0.95rem">Ilustríssimo(a) ouvinte: uma década de Ken Fujioka e Altay de Souza testando o senso comum com ciência, boa conversa e muitas perguntas.</p>
            <p style="font-family:var(--font-quote);font-style:italic;font-weight:700;color:var(--zine-text-paper-muted);margin:0">“O podcast para quem tem fome de aprender.”</p>
            <p style="font-family:var(--font-body);font-variant-numeric:tabular-nums;font-size:0.78rem;font-weight:700;color:var(--zine-text-paper-muted);margin:0">+ ${Number(isum.total ?? 83)} convidados no Naruhodo Entrevista (${escapeHtml(interviewHoursPt)}h · série paralela)</p>
          </div>
          <div class="story-col-visual">
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:1rem;padding:1.25rem;border-radius:14px;background:var(--zine-paper-card);border:1px solid var(--zine-paper-border);font-variant-numeric:tabular-nums">
              <div><strong style="font-family:var(--font-display);font-size:1.95rem">${d.episodes}</strong><div style="font-size:0.8rem;color:var(--zine-text-paper-muted)">episódios transcritos</div></div>
              <div><strong style="font-family:var(--font-display);font-size:1.95rem">${d.hours}h</strong><div style="font-size:0.8rem;color:var(--zine-text-paper-muted)">de áudio alinhado</div></div>
              <div><strong style="font-family:var(--font-display);font-size:1.95rem">${d.citationsTotal.toLocaleString("pt-BR")}</strong><div style="font-size:0.8rem;color:var(--zine-text-paper-muted)">citações conferidas</div></div>
              <div><strong style="font-family:var(--font-display);font-size:1.95rem">${d.frameworks}</strong><div style="font-size:0.8rem;color:var(--zine-text-paper-muted)">conceitos mapeados</div></div>
            </div>
          </div>
        </div>`;
      ctaHtml = `<button type="button" class="story-cta-btn" data-story-next>Começar retrospectiva →</button>`;
    } else if (this.index === 1) {
      const top = d.topConcept;
      const topPct = Math.round((top.episodes / Math.max(1, d.episodes)) * 100);
      const second = d.concepts[0] || { name: "Método Científico", mentions: 156 };
      const third = d.concepts[1] || { name: "Seleção Natural", mentions: 143 };
      const ratio = (top.mentions / Math.max(1, second.mentions)).toFixed(1).replace(".", ",");
      const w2 = Math.min(100, Math.round((second.mentions / Math.max(1, top.mentions)) * 1000) / 10);
      const w3 = Math.min(100, Math.round((third.mentions / Math.max(1, top.mentions)) * 1000) / 10);
      const shortName = (s) => (String(s).length > 28 ? `${String(s).slice(0, 27).trimEnd()}…` : String(s));

      bodyHtml = `
        <div class="story-split">
          <div class="story-col-narrative">
            <p class="retro-kicker kicker-lime" style="margin:0">O conceito que mais voltou</p>
            <div style="font-family:var(--font-display);font-weight:800;font-size:clamp(2.9rem, 11vw, 4.6rem);line-height:0.92;color:var(--zine-lime);letter-spacing:-0.04em;font-variant-numeric:tabular-nums">${top.mentions}×</div>
            <h2 style="font-family:var(--font-display);font-weight:800;font-size:1.7rem;line-height:1.12;margin:0">${escapeHtml(top.name)}</h2>
            <p style="margin:0;color:#dbe4ff;font-size:0.92rem">Aparece em ${top.episodes} de ${d.episodes} episódios (${topPct}% do acervo) — ${ratio}× mais vezes que o segundo colocado.</p>
            <p style="font-family:var(--font-quote);font-style:italic;font-weight:700;color:var(--zine-lime);margin:0;font-size:0.9rem">“Antes de perguntar ‘o quê’, pergunte ‘por que existe assim’.”</p>
          </div>
          <div class="story-col-visual">
            <div style="padding:1.15rem;border-radius:14px;background:var(--zine-cobalt-deep);border:1px solid var(--zine-cobalt-border);display:flex;flex-direction:column;gap:0.85rem">
              <div style="font-family:var(--font-body);font-size:0.74rem;color:#c7d5ff;font-weight:700">Pódio científico (escala a partir de zero)</div>
              <div><div class="concept-bar-top"><span>1. ${escapeHtml(shortName(top.name))}</span><span class="concept-bar-val">${top.mentions}×</span></div><div class="concept-bar-track"><div class="concept-bar-fill" style="width:100%;background:#d9f99d"></div></div></div>
              <div><div class="concept-bar-top"><span>2. ${escapeHtml(shortName(second.name))}</span><span class="concept-bar-val">${second.mentions}×</span></div><div class="concept-bar-track"><div class="concept-bar-fill" style="width:${w2}%;background:#9ddd62"></div></div></div>
              <div><div class="concept-bar-top"><span>3. ${escapeHtml(shortName(third.name))}</span><span class="concept-bar-val">${third.mentions}×</span></div><div class="concept-bar-track"><div class="concept-bar-fill" style="width:${w3}%;background:#73bf50"></div></div></div>
            </div>
          </div>
        </div>`;
      ctaHtml = `<button type="button" class="story-cta-btn" data-story-play="160" data-story-sec="1767">▶ Ouvir no #160 · 29:27</button>`;
    } else if (this.index === 2) {
      const remPct = Math.max(0, 100 - d.altayPct - d.kenPct).toFixed(1).replace(".", ",");
      const cp1 = d.catchphrases[0] || { quote: "“Depende”", count: 526 };
      const cp2 = d.catchphrases[1] || { quote: "“Vamos deixar na descrição”", count: 304 };
      const blockText = dark ? "#0f1115" : "#ffffff";
      const blocks = ["K", "K", "A", "A", "K", "A", "A", "A", "K", "A", "A"]
        .map(
          (w) =>
            `<span style="height:48px;border-radius:4px;background:${w === "A" ? "var(--stage-altay)" : "var(--stage-ken)"};color:${blockText};display:flex;align-items:center;justify-content:center;font-family:var(--font-body);font-weight:700;font-size:0.75rem">${w}</span>`,
        )
        .join("");
      bodyHtml = `
        <div class="story-split">
          <div class="story-col-narrative">
            <p class="retro-kicker" style="color:var(--stage-ken);margin:0">As duas vozes da década</p>
            <h2 style="font-family:var(--font-display);font-weight:800;font-size:2rem;line-height:1.08;margin:0">Quem pergunta e quem destrincha?</h2>
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:0.75rem;font-variant-numeric:tabular-nums">
              <div style="padding:0.95rem;border-radius:12px;background:var(--stage-card);border:1px solid var(--stage-altay)">
                <div style="font-family:var(--font-body);font-size:0.74rem;font-weight:700;color:var(--stage-altay)">Altay de Souza</div>
                <div style="font-family:var(--font-display);font-weight:800;font-size:2rem">${d.altayPct.toFixed(1).replace(".", ",")}%</div>
                <div style="font-size:0.76rem;color:var(--stage-text-soft)">${d.altayWpm.toFixed(1).replace(".", ",")} pal/min</div>
              </div>
              <div style="padding:0.95rem;border-radius:12px;background:var(--stage-card);border:1px solid var(--stage-ken)">
                <div style="font-family:var(--font-body);font-size:0.74rem;font-weight:700;color:var(--stage-ken)">Ken Fujioka</div>
                <div style="font-family:var(--font-display);font-weight:800;font-size:2rem">${d.kenPct.toFixed(1).replace(".", ",")}%</div>
                <div style="font-size:0.76rem;color:var(--stage-text-soft)">${d.kenWpm.toFixed(1).replace(".", ",")} pal/min</div>
              </div>
            </div>
            <div style="font-size:0.82rem;color:var(--stage-accent-alt);font-weight:600;font-variant-numeric:tabular-nums">Bordão #1: ${escapeHtml(cp1.quote)} (${cp1.count}×) · #2: ${escapeHtml(cp2.quote)} (${cp2.count}×)</div>
          </div>
          <div class="story-col-visual">
            <div style="padding:1.15rem;border-radius:12px;background:var(--stage-card);border:1px solid var(--stage-border)">
              <div style="font-size:0.74rem;font-weight:700;color:var(--stage-text-muted);margin-bottom:0.6rem;font-variant-numeric:tabular-nums">Ritmo do episódio #363 (54:13)</div>
              <div style="display:grid;grid-template-columns:repeat(11,1fr);gap:4px;margin-bottom:0.75rem">${blocks}</div>
              <div style="font-size:0.8rem;color:var(--stage-text-soft)">${remPct}% restantes: vinhetas, pausas e ouvintes. Altay foi de ${d.altayFirstYearPct}% (2016) para ${d.altayLastYearPct}% (2026).</div>
            </div>
          </div>
        </div>`;
      ctaHtml = `<button type="button" class="story-cta-btn" data-story-play="363" data-story-sec="2823">▶ Ouvir ritmo no #363</button>`;
    } else if (this.index === 3) {
      const br = d.topBridge;
      const lblA = compactEpisodeTitle(br.titleA, 24);
      const lblB = compactEpisodeTitle(br.titleB, 24);
      const brCovA = coverImgHtml(br.nodeA, br.titleA, "sm");
      const brCovB = coverImgHtml(br.nodeB, br.titleB, "sm");
      const audCol = dark ? "#34d399" : "#047857";
      const brgCol = dark ? "#c084fc" : "#7e22ce";
      const idText = dark ? "#0f1115" : "#ffffff";
      const lblText = dark ? "#f6f1e6" : "#141414";
      bodyHtml = `
        <div class="story-split">
          <div class="story-col-narrative">
            <p class="retro-kicker kicker-bib-ink" style="margin:0">As conexões entre episódios</p>
            <div style="font-family:var(--font-display);font-weight:800;font-size:clamp(2.7rem, 10vw, 4.2rem);line-height:0.92;color:var(--stage-bib);letter-spacing:-0.04em;font-variant-numeric:tabular-nums">+${d.citationsAudio}</div>
            <h2 style="font-family:var(--font-display);font-weight:800;font-size:1.55rem;line-height:1.15;margin:0">citações descobertas no áudio</h2>
            <div style="padding:0.95rem;border-radius:12px;background:var(--stage-card);border:1px solid var(--stage-bridge)">
              ${brCovA && brCovB ? `<div class="cover-pair" style="margin-bottom:0.55rem">${brCovA}<span class="cover-pair-sep" aria-hidden="true">×</span>${brCovB}</div>` : ""}
              <div style="font-size:0.74rem;font-weight:700;color:var(--stage-bib);margin-bottom:0.35rem;font-variant-numeric:tabular-nums">Achado #467 → #155 · Temas irmãos #${escapeHtml(br.nodeA)} × #${escapeHtml(br.nodeB)}</div>
              <p style="margin:0;font-size:0.84rem;color:var(--stage-text-soft)">Sobre o mapa de Patrick Natan (${d.verifiedPct}% confirmadas), o áudio resgatou 3 citações reais do #467 e revelou ${d.bridgesCount} pares de temas irmãos — como #${escapeHtml(br.nodeA)} (${escapeHtml(br.titleA)}) e #${escapeHtml(br.nodeB)} (${escapeHtml(br.titleB)}).</p>
            </div>
          </div>
          <div class="story-col-visual">
            <div style="padding:1rem;border-radius:12px;background:var(--viz-bg);border:1px solid var(--viz-border)">
              <svg viewBox="0 0 320 156" style="width:100%;height:auto;max-height:210px;display:block" role="img" aria-label="Ligação de áudio #467 para #155 e temas irmãos #${escapeHtml(br.nodeA)} e #${escapeHtml(br.nodeB)}">
                <line x1="76" y1="36" x2="244" y2="36" stroke="${audCol}" stroke-width="2.4"/>
                <line x1="76" y1="102" x2="244" y2="102" stroke="${brgCol}" stroke-width="2.6" stroke-dasharray="7 5"/>
                <circle cx="76" cy="36" r="18" fill="${audCol}"/><text x="76" y="40" text-anchor="middle" fill="${idText}" font-family="DM Sans, sans-serif" font-size="9.5" font-weight="700">#467</text>
                <text x="76" y="66" text-anchor="middle" fill="${lblText}" font-family="DM Sans, sans-serif" font-size="9">Decisões sob pressão</text>
                <circle cx="244" cy="36" r="18" fill="${audCol}"/><text x="244" y="40" text-anchor="middle" fill="${idText}" font-family="DM Sans, sans-serif" font-size="9.5" font-weight="700">#155</text>
                <text x="244" y="66" text-anchor="middle" fill="${lblText}" font-family="DM Sans, sans-serif" font-size="9">Decisões cansam?</text>
                <circle cx="76" cy="102" r="18" fill="${brgCol}"/><text x="76" y="106" text-anchor="middle" fill="${idText}" font-family="DM Sans, sans-serif" font-size="9.5" font-weight="700">#${escapeHtml(br.nodeA)}</text>
                <text x="76" y="132" text-anchor="middle" fill="${lblText}" font-family="DM Sans, sans-serif" font-size="9">${escapeHtml(lblA)}</text>
                <circle cx="244" cy="102" r="18" fill="${brgCol}"/><text x="244" y="106" text-anchor="middle" fill="${idText}" font-family="DM Sans, sans-serif" font-size="9.5" font-weight="700">#${escapeHtml(br.nodeB)}</text>
                <text x="244" y="132" text-anchor="middle" fill="${lblText}" font-family="DM Sans, sans-serif" font-size="9">${escapeHtml(lblB)}</text>
                <text x="160" y="151" text-anchor="middle" fill="${brgCol}" font-family="DM Sans, sans-serif" font-size="9" font-weight="700">${d.bridgesCount} pares de temas irmãos · sem citação</text>
              </svg>
            </div>
          </div>
        </div>`;
      ctaHtml = `<button type="button" class="story-cta-btn" data-story-graph>Explorar mapa completo</button>`;
    } else if (this.index === 4) {
      const total = Number(isum.total ?? 83);
      const avgMin = Math.round(Number(isum.avg_minutes ?? 96));
      const firstMonthYear = formatMonthYearPt(isum.first_date) || "set/2023";
      const fieldsSorted = [...(isum.by_field || [])].sort((a, b) => Number(b.count || 0) - Number(a.count || 0));
      const maxFieldCount = Math.max(1, Number(fieldsSorted[0]?.count || 1));
      const fieldBarsHtml = fieldsSorted
        .map((row) => {
          const meta = INTERVIEW_FIELDS[row.field] || INTERVIEW_FIELDS.outros;
          const barColor = dark ? meta.color : meta.paperColor || meta.color;
          const pct = Math.min(100, Math.round((Number(row.count || 0) / maxFieldCount) * 1000) / 10);
          const hrsPt = String(row.hours ?? 0).replace(".", ",");
          return `<div><div class="concept-bar-top"><span>${escapeHtml(meta.short || row.label)}</span><span class="concept-bar-val">${Number(row.count || 0)} (${escapeHtml(hrsPt)}h)</span></div><div class="concept-bar-track"><div class="concept-bar-fill" style="width:${pct}%;background:${barColor}"></div></div></div>`;
        })
        .join("");

      const degMap = new Map((isum.by_degree || []).map((r) => [r.key, Number(r.count || 0)]));
      const phdCount = degMap.get("doutorado") ?? 0;
      const profCount = degMap.get("professor") ?? 0;
      const topInstText = (isum.by_institution || [])
        .slice(0, 3)
        .map((i) => `${escapeHtml(i.name)} (${Number(i.count || 0)})`)
        .join(" · ");
      const bridgeLine = bsum
        ? `<div style="font-size:0.78rem;color:var(--interview-accent);font-weight:600;font-variant-numeric:tabular-nums">Pontes sugeridas: ${Number(bsum.concepts_bridged || 0)} conceitos · ${Number(bsum.theme_episodes_linked || 0)} episódios regulares (não é citação)</div>`
        : "";

      bodyHtml = `
        <div class="story-split">
          <div class="story-col-narrative">
            <p class="retro-kicker kicker-lime" style="margin:0">Série paralela · desde ${escapeHtml(firstMonthYear)}</p>
            <div style="font-family:var(--font-display);font-weight:800;font-size:clamp(2.7rem, 10vw, 4.2rem);line-height:0.92;color:var(--interview-accent);letter-spacing:-0.04em;font-variant-numeric:tabular-nums">${total}</div>
            <h2 style="font-family:var(--font-display);font-weight:800;font-size:1.55rem;line-height:1.12;margin:0">convidados em ${escapeHtml(interviewHoursPt)}h de conversa</h2>
            <p style="margin:0;color:var(--interview-text-muted);font-size:0.88rem">Duração média de ${avgMin} min — fora das contas dos ${d.episodes} episódios temáticos.</p>
            <div style="padding:0.85rem 0.95rem;border-radius:12px;background:var(--interview-card);border:1px solid var(--interview-border);display:flex;flex-direction:column;gap:0.35rem">
              <div style="font-size:0.74rem;color:var(--interview-text-muted);font-weight:700">Formação, instituições e pontes</div>
              <div style="font-size:0.82rem;color:var(--interview-text)"><strong>${phdCount}</strong> com doutorado · <strong>${profCount}</strong> professores(as)</div>
              ${topInstText ? `<div style="font-size:0.78rem;color:var(--interview-text-muted)">${topInstText}</div>` : ""}
              ${bridgeLine}
            </div>
          </div>
          <div class="story-col-visual">
            <div style="padding:1.05rem;border-radius:14px;background:var(--interview-card);border:1px solid var(--interview-border);display:flex;flex-direction:column;gap:0.7rem">
              <div style="font-size:0.74rem;color:var(--interview-text-muted);font-weight:700">Áreas de atuação (escala a partir de zero)</div>
              ${fieldBarsHtml}
            </div>
          </div>
        </div>`;
      ctaHtml = `<button type="button" class="story-cta-btn" data-story-interviews>Explorar Naruhodo Entrevista →</button>`;
    } else if (this.index === 5) {
      const topic = STORY_TOPICS[this.selectedTopic] || STORY_TOPICS.habitos;
      const chipsHtml = Object.entries(STORY_TOPICS)
        .map(
          ([key, cfg]) =>
            `<button type="button" class="story-topic-chip ${key === this.selectedTopic ? "active" : ""}" data-story-topic="${key}">${key === this.selectedTopic ? "✓ " : ""}${escapeHtml(cfg.label)}</button>`,
        )
        .join("");
      const itemsHtml = topic.items
        .map((it) => {
          const epMatch = String(it.meta || "").match(/#(\d+)/);
          const cov = epMatch ? coverImgHtml(epMatch[1], it.title, "xs") : "";
          return `
          <div style="display:flex;align-items:center;gap:0.65rem;padding:0.55rem 0.7rem;border-radius:8px;background:var(--zine-paper);border:1px solid var(--zine-paper-border)">
            ${cov || `<strong style="font-family:var(--font-display);font-size:1.1rem;color:var(--zine-hanko-text)">${it.num}</strong>`}
            <div>
              <div style="font-weight:700;font-size:0.84rem">${escapeHtml(it.title)}</div>
              <div style="font-size:0.74rem;color:var(--zine-text-paper-muted);font-variant-numeric:tabular-nums">${escapeHtml(it.meta)}</div>
            </div>
          </div>`;
        })
        .join("");

      bodyHtml = `
        <div class="story-split">
          <div class="story-col-narrative">
            <p class="retro-kicker kicker-hanko" style="margin:0">Sua trilha de 10 anos</p>
            <h2 style="font-family:var(--font-display);font-weight:800;font-size:1.85rem;line-height:1.1;margin:0">Qual senso comum você quer testar hoje?</h2>
            <div class="story-topic-chips" role="group" aria-label="Escolher tema da trilha">${chipsHtml}</div>
          </div>
          <div class="story-col-visual">
            <div style="padding:1.05rem 1.05rem 0.95rem 1.45rem;border-radius:14px;background:var(--zine-paper-card);border:1.4px solid var(--zine-paper-border);display:flex;flex-direction:column;gap:0.6rem;position:relative">
              <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:0.5rem;min-width:0">
                <div style="min-width:0;flex:1">
                  <div style="font-size:0.74rem;font-weight:700;color:var(--zine-hanko-text);font-variant-numeric:tabular-nums">Trilha · ${escapeHtml(topic.mins)}</div>
                  <div style="font-family:var(--font-display);font-weight:800;font-size:1.45rem;line-height:1.1;margin-top:0.2rem;overflow-wrap:break-word">${escapeHtml(topic.title)}</div>
                </div>
                <div class="hanko-seal hanko-sm" aria-hidden="true">
                  <span class="hanko-seal-top">10 ANOS</span>
                  <span class="hanko-seal-mid">NARUHODO</span>
                  <span class="hanko-seal-bot">2016 · 2026</span>
                </div>
              </div>
              ${itemsHtml}
              <div style="font-size:0.72rem;color:var(--zine-text-paper-muted)">Naruhodo! 10 Anos · 2016–2026 ${this.shareNotice ? `· ${escapeHtml(this.shareNotice)}` : ""}</div>
            </div>
          </div>
        </div>`;
      ctaHtml = `
        <div class="story-cta-row">
          <button type="button" class="story-cta-btn" data-story-trail="${escapeHtml(topic.query)}">▶ Ouvir (${escapeHtml(topic.mins)})</button>
          <button type="button" class="story-cta-btn story-cta-secondary" data-story-share>Compartilhar ↗</button>
        </div>`;
    } else {
      bodyHtml = `
        <div class="story-split">
          <div class="story-col-narrative">
            <p class="retro-kicker kicker-lime" style="margin:0">Quem faz a pauta é você</p>
            <h2 style="font-family:var(--font-display);font-weight:800;font-size:clamp(1.6rem, 5.8vw, 2.05rem);line-height:1.06;margin:0">Agora o arquivo inteiro é seu</h2>
            <p style="margin:0;color:var(--stage-text-soft);font-size:0.93rem;line-height:1.5">Busque qualquer ideia no áudio e veja os achados no mapa, percorra a linha do tempo de 10 anos e os ${Number(isum.total ?? 83)} convidados do Entrevista, explore a ciência citada, monte trilhas e confira a metodologia aberta.</p>
            <p style="margin:0;font-size:0.8rem;color:var(--stage-text-muted)">Quer rever depois? É só clicar em “Retrospectiva” no topo da página.</p>
          </div>
          <div class="story-col-visual">
            <div class="story-explore-grid">
              <button type="button" class="story-explore-card story-explore-card-featured" data-story-tab="mapa">
                <strong>Mapa &amp; Busca</strong>
                <span>Busque trechos no áudio e explore ${d.episodes} episódios conectados</span>
              </button>
              <button type="button" class="story-explore-card" data-story-tab="retrospectiva">
                <strong>10 Anos</strong>
                <span>A década em dados e ${Number(isum.total ?? 83)} entrevistas (${escapeHtml(interviewHoursPt)}h)</span>
              </button>
              <button type="button" class="story-explore-card" data-story-tab="ciencia">
                <strong>Ciência &amp; Temas</strong>
                <span>${d.citationsTotal.toLocaleString("pt-BR")} citações, conceitos e atlas temático</span>
              </button>
              <button type="button" class="story-explore-card" data-story-tab="trilhas">
                <strong>Trilhas</strong>
                <span>Roteiros prontos e sob medida por assunto</span>
              </button>
              <button type="button" class="story-explore-card" data-story-tab="metodologia">
                <strong>Metodologia</strong>
                <span>Auditoria das citações, fontes e créditos</span>
              </button>
            </div>
          </div>
        </div>`;
      ctaHtml = `<button type="button" class="story-cta-btn" data-story-explore>Explorar o site completo →</button>`;
    }

    this.device.innerHTML = `
      <div>
        <div class="story-progress" role="navigation" aria-label="Slides da Retrospectiva">${prog}</div>
        <div class="story-chrome">
          <span class="story-counter">Retrospectiva · 0${this.index + 1}/0${TOTAL_STORIES}</span>
          <div class="story-chrome-btns">
            <button type="button" class="story-ctrl-btn" data-story-close aria-label="Fechar Retrospectiva">×</button>
          </div>
        </div>
      </div>
      <div class="story-body">${bodyHtml}</div>
      <div class="story-footer">${ctaHtml}</div>`;

    this.device.querySelector("[data-story-close]")?.addEventListener("click", () => this.close());
    this.device.querySelectorAll("[data-story-goto]").forEach((b) => {
      b.addEventListener("click", () => this.goTo(b.dataset.storyGoto));
    });
    this.device.querySelectorAll("[data-story-next]").forEach((b) => b.addEventListener("click", () => this.next()));
    this.device.querySelectorAll("[data-story-topic]").forEach((b) => {
      b.addEventListener("click", () => {
        this.selectedTopic = b.dataset.storyTopic;
        this.shareNotice = "";
        this._render();
      });
    });
    this.device.querySelector("[data-story-play]")?.addEventListener("click", (e) => {
      const btn = e.currentTarget;
      this.close();
      this.onPlayEpisode?.(btn.dataset.storyPlay, Number(btn.dataset.storySec || 0));
    });
    this.device.querySelector("[data-story-graph]")?.addEventListener("click", () => {
      this.close();
      this.onOpenGraph?.();
    });
    this.device.querySelectorAll("[data-story-interviews]").forEach((b) => {
      b.addEventListener("click", () => {
        this.close();
        this.onOpenInterviews?.();
      });
    });
    this.device.querySelectorAll("[data-story-tab]").forEach((b) => {
      b.addEventListener("click", () => {
        const tab = b.dataset.storyTab;
        this.close();
        this.onNavigateTab?.(tab);
      });
    });
    this.device.querySelector("[data-story-explore]")?.addEventListener("click", () => {
      this.close();
    });
    this.device.querySelector("[data-story-trail]")?.addEventListener("click", (e) => {
      const topic = e.currentTarget.dataset.storyTrail;
      this.close();
      this.onLaunchTrail?.(topic);
    });
    this.device.querySelector("[data-story-share]")?.addEventListener("click", async () => {
      const topic = STORY_TOPICS[this.selectedTopic] || STORY_TOPICS.habitos;
      const text = `Minha Trilha Naruhodo! 10 Anos: ${topic.title} (${topic.mins}) — ${window.location.href}`;
      try {
        if (window.navigator?.clipboard?.writeText) {
          await window.navigator.clipboard.writeText(text);
          this.shareNotice = "Link copiado!";
        } else {
          this.shareNotice = "Pronto para compartilhar!";
        }
      } catch {
        this.shareNotice = "Pronto para compartilhar!";
      }
      this._render();
    });
  }
}
