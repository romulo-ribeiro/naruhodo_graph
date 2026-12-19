import { coverImgHtml, getShowCoverUrl, onCoversReady } from "../covers.js";
import {
  DEFAULT_INTERVIEW_SUMMARY,
  INTERVIEW_FIELDS,
  loadInterviewBridges,
  loadInterviews,
} from "../interviews.js";
import { defaultLiveStats, loadLiveStats } from "../liveStats.js";
import { escapeHtml } from "../utils.js";

const TOTAL_STORIES = 6;
const LAST_INDEX = TOTAL_STORIES - 1;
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
    title: "Mudança de Hábitos",
    mins: "12 MIN",
    query: "mudança de hábitos e procrastinação",
    items: [
      { num: "01", title: "Jejum de dopamina funciona?", meta: "#363 · 47:03" },
      { num: "02", title: "Por que procrastinamos?", meta: "#187 · 26:47" },
      { num: "03", title: "Por que amamos vilões?", meta: "#325 · 31:15" },
    ],
  },
  sono: {
    label: "Sono",
    title: "Sono & Cronobiologia",
    mins: "14 MIN",
    query: "sono ritmo circadiano cafeína",
    items: [
      { num: "01", title: "Chá de camomila acalma?", meta: "#1 · 02:15" },
      { num: "02", title: "Precisamos dormir 8 horas?", meta: "#118 · 19:20" },
      { num: "03", title: "Ritmo circadiano e foco", meta: "#389 · 24:10" },
    ],
  },
  ciencia: {
    label: "Ciência",
    title: "Método & 4 Causas",
    mins: "18 MIN",
    query: "quatro causas de aristóteles método científico",
    items: [
      { num: "01", title: "A ciência explica tudo? (P2)", meta: "#160 · 29:27" },
      { num: "02", title: "Causalidade vs. correlação", meta: "#201 · 15:40" },
      { num: "03", title: "Efeito placebo na prática", meta: "#312 · 22:05" },
    ],
  },
  ia: {
    label: "IA",
    title: "IA, Mente & Linguagem",
    mins: "16 MIN",
    query: "inteligência artificial cognição linguagem",
    items: [
      { num: "01", title: "IA & Cognição humana", meta: "#450 · 34:10" },
      { num: "02", title: "Máquinas podem pensar?", meta: "#398 · 21:45" },
      { num: "03", title: "Vieses nos algoritmos", meta: "#431 · 27:30" },
    ],
  },
};

export class StoriesModal {
  constructor({ onPlayEpisode, onOpenGraph, onOpenInterviews, onLaunchTrail }) {
    this.overlay = document.getElementById("storiesOverlay");
    this.device = document.getElementById("storyDevice");
    this.onPlayEpisode = onPlayEpisode;
    this.onOpenGraph = onOpenGraph;
    this.onOpenInterviews = onOpenInterviews;
    this.onLaunchTrail = onLaunchTrail;

    this.index = 0;
    this.soundOn = true;
    this.paused = false;
    this.selectedTopic = "habitos";
    this.shareNotice = "";
    this.stats = defaultLiveStats();
    this.interviewData = null;
    this.bridgeData = null;

    this._hydrateData();
    onCoversReady(() => {
      if (this.overlay && !this.overlay.hidden) {
        this._render();
      }
    });

    this._onKey = (e) => {
      if (!this.overlay || this.overlay.hidden) return;
      if (e.key === "Escape") this.close();
      else if (e.key === "ArrowRight") this.next();
      else if (e.key === "ArrowLeft") this.prev();
      else if (e.key === " ") {
        e.preventDefault();
        this.paused = !this.paused;
        this._render();
      }
    };
    window.addEventListener("keydown", this._onKey);
    this.overlay?.addEventListener("click", (e) => {
      if (e.target === this.overlay) this.close();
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
    this.index = Math.max(0, Math.min(LAST_INDEX, startIndex));
    this.overlay.hidden = false;
    document.body.style.overflow = "hidden";
    this._render();
    this._hydrateData();
    onCoversReady(() => {
      if (this.overlay && !this.overlay.hidden) {
        this._render();
      }
    });
  }

  close() {
    if (!this.overlay) return;
    this.overlay.hidden = true;
    document.body.style.overflow = "";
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
    const themes = ["theme-paper", "theme-cobalt", "theme-ink", "theme-ink", "theme-cobalt", "theme-paper"];
    this.device.className = `story-device ${themes[this.index]}`;

    const prog = Array.from({ length: TOTAL_STORIES }, (_, i) => i)
      .map((i) => `<span class="story-prog-seg ${i <= this.index ? "is-done" : ""}"></span>`)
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
        <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:0.75rem">
          <div>
            <p class="retro-kicker kicker-hanko" style="margin-bottom:0.3rem">EDIÇÃO ESPECIAL · 2016–2026</p>
            <h2 style="font-family:var(--font-display);font-weight:800;font-size:2.35rem;line-height:1.02;margin:0;letter-spacing:-0.03em">10 ANOS DE<br>NARUHODO!</h2>
          </div>
          <img class="story-show-cover" src="${escapeHtml(showCover)}" alt="Capa oficial do Naruhodo!" width="78" height="78" decoding="async" referrerpolicy="no-referrer">
        </div>
        <p style="margin:0;color:var(--zine-text-paper-muted);font-size:0.95rem">Uma década ouvindo Ken Fujioka &amp; Altay de Souza desmontarem o senso comum com método científico.</p>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:0.9rem;padding:1.1rem;border-radius:14px;background:var(--zine-paper-card);border:1px solid var(--zine-paper-border)">
          <div><strong style="font-family:var(--font-display);font-size:1.75rem">${d.episodes}</strong><div style="font-size:0.78rem;color:var(--zine-text-paper-muted)">episódios transcritos</div></div>
          <div><strong style="font-family:var(--font-display);font-size:1.75rem">${d.hours}h</strong><div style="font-size:0.78rem;color:var(--zine-text-paper-muted)">de áudio alinhado</div></div>
          <div><strong style="font-family:var(--font-display);font-size:1.75rem">${d.citationsTotal.toLocaleString("pt-BR")}</strong><div style="font-size:0.78rem;color:var(--zine-text-paper-muted)">citações conferidas</div></div>
          <div><strong style="font-family:var(--font-display);font-size:1.75rem">${d.frameworks}</strong><div style="font-size:0.78rem;color:var(--zine-text-paper-muted)">conceitos mapeados</div></div>
        </div>
        <p style="font-family:var(--font-quote);font-style:italic;font-weight:700;color:var(--zine-text-paper-muted);margin:0">“De #1 (7,6 min) a #481 (56 min) — toque para percorrer 10 anos de perguntas.”</p>
        <p style="font-family:var(--font-mono);font-size:0.68rem;font-weight:700;color:var(--zine-text-paper-muted);margin:0">+ ${Number(isum.total ?? 82)} convidados em Naruhodo Entrevista (${escapeHtml(interviewHoursPt)}h · série paralela)</p>`;
      ctaHtml = `<button type="button" class="story-cta-btn" data-story-next>COMEÇAR HISTÓRIA →</button>`;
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
        <p class="retro-kicker kicker-lime" style="margin:0">O CAMPEÃO ABSOLUTO EM 10 ANOS</p>
        <div style="font-family:var(--font-display);font-weight:800;font-size:4.6rem;line-height:0.92;color:var(--zine-lime);letter-spacing:-0.04em">${top.mentions}×</div>
        <h2 style="font-family:var(--font-display);font-weight:800;font-size:1.7rem;line-height:1.12;margin:0">As ${escapeHtml(top.name)}</h2>
        <p style="margin:0;color:#dbe4ff;font-size:0.92rem">Citada em ${top.episodes} de ${d.episodes} episódios (${topPct}% do acervo) — ${ratio}× mais que o segundo colocado.</p>
        <div style="padding:1rem;border-radius:14px;background:var(--zine-cobalt-deep);border:1px solid var(--zine-cobalt-border);display:flex;flex-direction:column;gap:0.75rem">
          <div style="font-family:var(--font-mono);font-size:0.62rem;color:#a8b8e8;font-weight:700">PÓDIO CIENTÍFICO · ESCALA PROPORCIONAL</div>
          <div><div class="concept-bar-top"><span>1. ${escapeHtml(shortName(top.name))}</span><span class="concept-bar-val">${top.mentions}×</span></div><div class="concept-bar-track"><div class="concept-bar-fill" style="width:100%;background:#d9f99d"></div></div></div>
          <div><div class="concept-bar-top"><span>2. ${escapeHtml(shortName(second.name))}</span><span class="concept-bar-val">${second.mentions}×</span></div><div class="concept-bar-track"><div class="concept-bar-fill" style="width:${w2}%;background:#9ddd62"></div></div></div>
          <div><div class="concept-bar-top"><span>3. ${escapeHtml(shortName(third.name))}</span><span class="concept-bar-val">${third.mentions}×</span></div><div class="concept-bar-track"><div class="concept-bar-fill" style="width:${w3}%;background:#73bf50"></div></div></div>
        </div>
        <p style="font-family:var(--font-quote);font-style:italic;font-weight:700;color:var(--zine-lime);margin:0;font-size:0.9rem">“Não basta saber o que acontece — é preciso entender o porquê.”</p>`;
      ctaHtml = `<button type="button" class="story-cta-btn" data-story-play="160" data-story-sec="1767">▶ OUVIR NO #160 · 29:27</button>`;
    } else if (this.index === 2) {
      const remPct = Math.max(0, 100 - d.altayPct - d.kenPct).toFixed(1).replace(".", ",");
      const cp1 = d.catchphrases[0] || { quote: "“Depende”", count: 527 };
      const cp2 = d.catchphrases[1] || { quote: "“Quem faz a pauta é você”", count: 481 };
      const blocks = ["K", "K", "A", "A", "K", "A", "A", "A", "K", "A", "A"]
        .map(
          (w) =>
            `<span style="height:46px;border-radius:4px;background:${w === "A" ? "#60a5fa" : "#fbbf24"};color:#0f1115;display:flex;align-items:center;justify-content:center;font-family:var(--font-mono);font-weight:700;font-size:0.68rem">${w}</span>`
        )
        .join("");
      bodyHtml = `
        <p class="retro-kicker" style="color:var(--zine-ken-ink);margin:0">AS DUAS VOZES DA DÉCADA</p>
        <h2 style="font-family:var(--font-display);font-weight:800;font-size:2rem;line-height:1.08;margin:0">Quem fala mais e mais rápido?</h2>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:0.75rem">
          <div style="padding:0.95rem;border-radius:12px;background:var(--zine-ink-card);border:1px solid rgba(96,165,250,0.45)">
            <div style="font-family:var(--font-mono);font-size:0.68rem;font-weight:700;color:var(--zine-altay-ink)">ALTAY</div>
            <div style="font-family:var(--font-display);font-weight:800;font-size:2rem">${d.altayPct.toFixed(1).replace(".", ",")}%</div>
            <div style="font-family:var(--font-mono);font-size:0.7rem;color:#c5ccd9">${d.altayWpm.toFixed(1).replace(".", ",")} pal/min</div>
          </div>
          <div style="padding:0.95rem;border-radius:12px;background:var(--zine-ink-card);border:1px solid rgba(251,191,36,0.45)">
            <div style="font-family:var(--font-mono);font-size:0.68rem;font-weight:700;color:var(--zine-ken-ink)">KEN</div>
            <div style="font-family:var(--font-display);font-weight:800;font-size:2rem">${d.kenPct.toFixed(1).replace(".", ",")}%</div>
            <div style="font-family:var(--font-mono);font-size:0.7rem;color:#c5ccd9">${d.kenWpm.toFixed(1).replace(".", ",")} pal/min</div>
          </div>
        </div>
        <div style="padding:0.95rem;border-radius:12px;background:var(--zine-ink-card);border:1px solid var(--zine-ink-border)">
          <div style="font-family:var(--font-mono);font-size:0.64rem;color:var(--zine-text-ink-muted);margin-bottom:0.55rem">RITMO VISUAL · EP #363 (54:13)</div>
          <div style="display:grid;grid-template-columns:repeat(11,1fr);gap:4px;margin-bottom:0.65rem">${blocks}</div>
          <div style="font-size:0.78rem;color:#c5ccd9">${remPct}% restantes: vinhetas, pausas e ouvintes. Altay passou de ${d.altayFirstYearPct}% (2016) para ${d.altayLastYearPct}% (2026).</div>
        </div>
        <div style="font-family:var(--font-mono);font-size:0.68rem;color:var(--zine-lime)">Bordão #1: ${escapeHtml(cp1.quote)} (${cp1.count}×) · #2: ${escapeHtml(cp2.quote)} (${cp2.count}×)</div>`;
      ctaHtml = `<button type="button" class="story-cta-btn" data-story-play="363" data-story-sec="2823">▶ OUVIR RITMO NO #363</button>`;
    } else if (this.index === 3) {
      const br = d.topBridge;
      const shortT = (s) => (String(s).length > 18 ? `${String(s).slice(0, 17).trimEnd()}…` : String(s));
      const brCovA = coverImgHtml(br.nodeA, br.titleA, "sm");
      const brCovB = coverImgHtml(br.nodeB, br.titleB, "sm");
      bodyHtml = `
        <p class="retro-kicker kicker-bib-ink" style="margin:0">A REDE DE CITAÇÕES DO PODCAST</p>
        <div style="font-family:var(--font-display);font-weight:800;font-size:4.2rem;line-height:0.92;color:var(--zine-bib-ink);letter-spacing:-0.04em">+${d.citationsAudio}</div>
        <h2 style="font-family:var(--font-display);font-weight:800;font-size:1.55rem;line-height:1.15;margin:0">citações descobertas no áudio</h2>
        <div style="padding:0.85rem;border-radius:12px;background:#141821;border:1px solid var(--zine-ink-border)">
          <svg viewBox="0 0 320 156" style="width:100%;height:142px;display:block" role="img" aria-label="Ligação de áudio #467 para #155 e temas irmãos #${escapeHtml(br.nodeA)} e #${escapeHtml(br.nodeB)}">
            <line x1="76" y1="36" x2="244" y2="36" stroke="#34d399" stroke-width="2.4"/>
            <line x1="76" y1="102" x2="244" y2="102" stroke="#c084fc" stroke-width="2.6" stroke-dasharray="7 5"/>
            <circle cx="76" cy="36" r="18" fill="#34d399"/><text x="76" y="40" text-anchor="middle" fill="#0f1115" font-family="JetBrains Mono" font-size="9.5" font-weight="700">#467</text>
            <text x="76" y="66" text-anchor="middle" fill="#f6f1e6" font-family="JetBrains Mono" font-size="9">Áudio resgatou</text>
            <circle cx="244" cy="36" r="18" fill="#34d399"/><text x="244" y="40" text-anchor="middle" fill="#0f1115" font-family="JetBrains Mono" font-size="9.5" font-weight="700">#155</text>
            <text x="244" y="66" text-anchor="middle" fill="#f6f1e6" font-family="JetBrains Mono" font-size="9">Citação real</text>
            <circle cx="76" cy="102" r="18" fill="#c084fc"/><text x="76" y="106" text-anchor="middle" fill="#0f1115" font-family="JetBrains Mono" font-size="9.5" font-weight="700">#${escapeHtml(br.nodeA)}</text>
            <text x="76" y="132" text-anchor="middle" fill="#f6f1e6" font-family="JetBrains Mono" font-size="9">${escapeHtml(shortT(br.titleA))}</text>
            <circle cx="244" cy="102" r="18" fill="#c084fc"/><text x="244" y="106" text-anchor="middle" fill="#0f1115" font-family="JetBrains Mono" font-size="9.5" font-weight="700">#${escapeHtml(br.nodeB)}</text>
            <text x="244" y="132" text-anchor="middle" fill="#f6f1e6" font-family="JetBrains Mono" font-size="9">${escapeHtml(shortT(br.titleB))}</text>
            <text x="160" y="151" text-anchor="middle" fill="#c084fc" font-family="JetBrains Mono" font-size="9" font-weight="700">${d.bridgesCount} PARES DE TEMAS IRMÃOS · SEM CITAÇÃO</text>
          </svg>
        </div>
        <div style="padding:0.95rem;border-radius:12px;background:var(--zine-ink-card);border:1px solid rgba(192,132,252,0.4)">
          ${brCovA && brCovB ? `<div class="cover-pair" style="margin-bottom:0.55rem">${brCovA}<span class="cover-pair-sep" aria-hidden="true">×</span>${brCovB}</div>` : ""}
          <div style="font-family:var(--font-mono);font-size:0.64rem;font-weight:700;color:var(--zine-bib-ink);margin-bottom:0.35rem">ACHADO #467→#155 · TEMAS IRMÃOS #${escapeHtml(br.nodeA)} × #${escapeHtml(br.nodeB)}</div>
          <p style="margin:0;font-size:0.84rem;color:#c5ccd9">Sobre o mapa de Patrick Natan (${d.verifiedPct}% confirmadas), o áudio resgatou 3 citações reais do #467 e revelou ${d.bridgesCount} pares de temas irmãos — como #${escapeHtml(br.nodeA)} (${escapeHtml(br.titleA)}) e #${escapeHtml(br.nodeB)} (${escapeHtml(br.titleB)}).</p>
        </div>`;
      ctaHtml = `<button type="button" class="story-cta-btn" data-story-graph>EXPLORAR MAPA COMPLETO</button>`;
    } else if (this.index === 4) {
      const total = Number(isum.total ?? 82);
      const avgMin = Math.round(Number(isum.avg_minutes ?? 96));
      const firstMonthYear = formatMonthYearPt(isum.first_date) || "set/2023";
      const fieldsSorted = [...(isum.by_field || [])].sort((a, b) => Number(b.count || 0) - Number(a.count || 0));
      const maxFieldCount = Math.max(1, Number(fieldsSorted[0]?.count || 1));
      const fieldBarsHtml = fieldsSorted
        .map((row) => {
          const meta = INTERVIEW_FIELDS[row.field] || INTERVIEW_FIELDS.outros;
          const pct = Math.min(100, Math.round((Number(row.count || 0) / maxFieldCount) * 1000) / 10);
          const hrsPt = String(row.hours ?? 0).replace(".", ",");
          return `<div><div class="concept-bar-top"><span>${escapeHtml(meta.short || row.label)}</span><span class="concept-bar-val">${Number(row.count || 0)} (${escapeHtml(hrsPt)}h)</span></div><div class="concept-bar-track"><div class="concept-bar-fill" style="width:${pct}%;background:${meta.color}"></div></div></div>`;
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
        ? `<div style="font-family:var(--font-mono);font-size:0.66rem;color:var(--zine-lime)">Pontes sugeridas: ${Number(bsum.concepts_bridged || 0)} conceitos · ${Number(bsum.theme_episodes_linked || 0)} episódios regulares (não é citação)</div>`
        : "";

      bodyHtml = `
        <p class="retro-kicker kicker-lime" style="margin:0">SÉRIE PARALELA · DESDE ${escapeHtml(firstMonthYear.toUpperCase())}</p>
        <div style="font-family:var(--font-display);font-weight:800;font-size:4.2rem;line-height:0.92;color:var(--zine-lime);letter-spacing:-0.04em">${total}</div>
        <h2 style="font-family:var(--font-display);font-weight:800;font-size:1.55rem;line-height:1.12;margin:0">convidados em ${escapeHtml(interviewHoursPt)}h de conversa</h2>
        <p style="margin:0;color:#dbe4ff;font-size:0.88rem">Duração média de ${avgMin} min · fora das métricas dos ${d.episodes} episódios temáticos.</p>
        <div style="padding:0.9rem;border-radius:14px;background:var(--zine-cobalt-deep);border:1px solid var(--zine-cobalt-border);display:flex;flex-direction:column;gap:0.6rem">
          <div style="font-family:var(--font-mono);font-size:0.62rem;color:#a8b8e8;font-weight:700">ÁREAS DE ATUAÇÃO · ESCALA PROPORCIONAL</div>
          ${fieldBarsHtml}
        </div>
        <div style="padding:0.85rem 0.95rem;border-radius:12px;background:var(--zine-cobalt-deep);border:1px solid var(--zine-cobalt-border);display:flex;flex-direction:column;gap:0.35rem">
          <div style="font-family:var(--font-mono);font-size:0.62rem;color:#a8b8e8;font-weight:700">FORMAÇÃO, INSTITUIÇÕES &amp; PONTES</div>
          <div style="font-size:0.82rem;color:#f6f1e6"><strong>${phdCount}</strong> com doutorado · <strong>${profCount}</strong> professores(as)</div>
          ${topInstText ? `<div style="font-size:0.78rem;color:#dbe4ff">${topInstText}</div>` : ""}
          ${bridgeLine}
        </div>`;
      ctaHtml = `<button type="button" class="story-cta-btn" data-story-interviews>EXPLORAR NARUHODO ENTREVISTA →</button>`;
    } else {
      const topic = STORY_TOPICS[this.selectedTopic] || STORY_TOPICS.habitos;
      const chipsHtml = Object.entries(STORY_TOPICS)
        .map(
          ([key, cfg]) =>
            `<button type="button" class="story-topic-chip ${key === this.selectedTopic ? "active" : ""}" data-story-topic="${key}">${key === this.selectedTopic ? "✓ " : ""}${escapeHtml(cfg.label)}</button>`
        )
        .join("");
      const itemsHtml = topic.items
        .map((it) => {
          const epMatch = String(it.meta || "").match(/#(\d+)/);
          const cov = epMatch ? coverImgHtml(epMatch[1], it.title, "xs") : "";
          return `
          <div style="display:flex;align-items:center;gap:0.65rem;padding:0.55rem 0.7rem;border-radius:8px;background:var(--zine-paper);border:1px solid var(--zine-paper-border)">
            ${cov || `<strong style="font-family:var(--font-display);font-size:1.1rem;color:var(--zine-hanko)">${it.num}</strong>`}
            <div>
              <div style="font-weight:700;font-size:0.84rem">${escapeHtml(it.title)}</div>
              <div style="font-family:var(--font-mono);font-size:0.66rem;color:var(--zine-text-paper-muted)">${escapeHtml(it.meta)}</div>
            </div>
          </div>`;
        })
        .join("");

      bodyHtml = `
        <p class="retro-kicker kicker-hanko" style="margin:0">MONTE SUA TRILHA DE 10 ANOS</p>
        <h2 style="font-family:var(--font-display);font-weight:800;font-size:1.65rem;line-height:1.12;margin:0">Qual senso comum você quer desmontar?</h2>
        <div class="story-topic-chips" role="group" aria-label="Escolher tema da trilha">${chipsHtml}</div>
        <div style="padding:1rem 1rem 0.9rem 1.45rem;border-radius:14px;background:var(--zine-paper-card);border:1.4px solid rgba(20,20,20,0.22);display:flex;flex-direction:column;gap:0.6rem;position:relative">
          <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:0.5rem">
            <div>
              <div style="font-family:var(--font-mono);font-size:0.64rem;font-weight:700;color:var(--zine-hanko)">TRILHA · ${escapeHtml(topic.mins)}</div>
              <div style="font-family:var(--font-display);font-weight:800;font-size:1.65rem;line-height:1.08;margin-top:0.2rem">${escapeHtml(topic.title)}</div>
            </div>
            <div class="hanko-seal hanko-sm" aria-hidden="true">
              <span class="hanko-seal-top">10 ANOS</span>
              <span class="hanko-seal-mid">NARUHODO</span>
              <span class="hanko-seal-bot">2016 · 2026</span>
            </div>
          </div>
          ${itemsHtml}
          <div style="font-family:var(--font-mono);font-size:0.62rem;color:var(--zine-text-paper-muted)">NARUHODO! 10 ANOS · 2016–2026 ${this.shareNotice ? `· ${escapeHtml(this.shareNotice)}` : ""}</div>
        </div>`;
      ctaHtml = `
        <div class="story-cta-row">
          <button type="button" class="story-cta-btn" data-story-trail="${escapeHtml(topic.query)}">▶ OUVIR (${escapeHtml(topic.mins)})</button>
          <button type="button" class="story-cta-btn story-cta-secondary" data-story-share>COMPARTILHAR ↗</button>
        </div>`;
    }

    this.device.innerHTML = `
      <div>
        <div class="story-progress" aria-hidden="true">${prog}</div>
        <div class="story-chrome">
          <span class="story-counter">NARUHODO 10Y · 0${this.index + 1}/0${TOTAL_STORIES}</span>
          <div class="story-chrome-btns">
            <button type="button" class="story-ctrl-btn" data-story-sound aria-pressed="${this.soundOn}" aria-label="${this.soundOn ? "Silenciar áudio" : "Ativar áudio"}">${this.soundOn ? "SOM ON" : "MUDO"}</button>
            <button type="button" class="story-ctrl-btn" data-story-pause aria-pressed="${this.paused}" aria-label="${this.paused ? "Retomar" : "Pausar"}">${this.paused ? "▶" : "||"}</button>
            <button type="button" class="story-ctrl-btn" data-story-close aria-label="Fechar Stories">×</button>
          </div>
        </div>
      </div>
      <div class="story-body">${bodyHtml}</div>
      <div class="story-footer">
        <div class="story-nav-row">
          <button type="button" class="story-step-btn" data-story-prev ${this.index === 0 ? "disabled" : ""}>‹ ANTERIOR</button>
          <span>USE ← →</span>
          <button type="button" class="story-step-btn" data-story-next ${this.index === LAST_INDEX ? "disabled" : ""}>PRÓXIMO ›</button>
        </div>
        ${ctaHtml}
      </div>`;

    this.device.querySelector("[data-story-close]")?.addEventListener("click", () => this.close());
    this.device.querySelector("[data-story-sound]")?.addEventListener("click", () => {
      this.soundOn = !this.soundOn;
      this._render();
    });
    this.device.querySelector("[data-story-pause]")?.addEventListener("click", () => {
      this.paused = !this.paused;
      this._render();
    });
    this.device.querySelectorAll("[data-story-prev]").forEach((b) => b.addEventListener("click", () => this.prev()));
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
    this.device.querySelector("[data-story-interviews]")?.addEventListener("click", () => {
      this.close();
      this.onOpenInterviews?.();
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
          this.shareNotice = "LINK COPIADO!";
        } else {
          this.shareNotice = "PRONTO PARA COMPARTILHAR!";
        }
      } catch {
        this.shareNotice = "PRONTO PARA COMPARTILHAR!";
      }
      this._render();
    });
  }
}
