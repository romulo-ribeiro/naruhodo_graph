import { smartApiFetch } from "./staticFallback.js";

export const BASE = import.meta.env.BASE_URL || "/";

export function graphUrl(nodeId) {
  const basePath = `${BASE}grafo.html`;
  return nodeId ? `${basePath}?episodio=${encodeURIComponent(nodeId)}` : basePath;
}

export function directMediaUrl(url) {
  const clean = String(url || "").trim();
  const re = /^https?:\/\/chtbl\.com\/track\/[^/]+\//i;
  if (re.test(clean)) {
    const stripped = clean.replace(re, "");
    return /^https?:\/\//i.test(stripped) ? stripped : `https://${stripped}`;
  }
  return clean;
}

export function formatTime(sec) {
  if (sec === null || sec === undefined || Number.isNaN(Number(sec))) return "";
  const total = Math.max(0, Math.floor(Number(sec)));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const mm = String(m).padStart(2, "0");
  const ss = String(s).padStart(2, "0");
  return h > 0 ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

export function formatDurationMin(sec) {
  if (!sec || Number.isNaN(Number(sec))) return "";
  const mins = Math.round(Number(sec) / 60);
  if (mins < 60) return `${mins} min`;
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  return `${h}h${String(m).padStart(2, "0")}`;
}

export function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

export async function apiFetch(path) {
  return smartApiFetch(path);
}

export const CITATION_STATUS_META = {
  verified_both: { label: "Confirmada no áudio e nas notas", tone: "verified", color: "#1d4ed8" },
  verified_audio_only: { label: "Confirmada no áudio", tone: "verified", color: "#047857" },
  verified_notes_only: { label: "Listada nas notas", tone: "notes", color: "#475569" },
  discovered_missing: { label: "Descoberta no áudio", tone: "discovered", color: "#047857" },
  unverified: { label: "Não confirmada", tone: "muted", color: "#64748b" },
  edges_csv_only: { label: "Citação registrada", tone: "neutral", color: "#64748b" },
};

export function citationStatusInfo(status) {
  return CITATION_STATUS_META[status] || CITATION_STATUS_META.edges_csv_only;
}

export const EVIDENCE_TIER_LABELS = {
  meta_analysis: "Meta-análise",
  systematic_review: "Revisão sistemática",
  rct: "Ensaio clínico randomizado",
  observational: "Estudo observacional",
  review: "Revisão",
  other: "Outro / Artigo",
};

export function evidenceTierLabel(tier) {
  return EVIDENCE_TIER_LABELS[tier] || tier || "Artigo";
}

export function createEl(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== undefined && text !== null) el.textContent = String(text);
  return el;
}

export function clipExcerpt(text, maxChars = 300) {
  const s = String(text || "").replace(/\s+/g, " ").trim();
  if (s.length <= maxChars) return s;
  return `${s.slice(0, maxChars - 1).trimEnd()}…`;
}

const PT_TRAILING_STOPWORDS = new Set([
  "de", "da", "do", "das", "dos", "no", "na", "nos", "nas",
  "a", "o", "as", "os", "à", "às", "ao", "aos", "e", "ou",
  "em", "com", "sem", "por", "para", "pra", "pro", "que", "se",
  "um", "uma", "uns", "umas", "num", "numa", "pelo", "pela", "pelos", "pelas",
  "entre", "sobre", "quando", "como", "mais", "muito", "tão", "só", "apenas", "bem",
  "seu", "sua", "seus", "suas", "nosso", "nossa", "nossos", "nossas",
  "este", "esta", "esse", "essa", "ele", "ela", "eles", "elas", "é", "são", "tem", "ter",
  "faz", "fazer", "pode", "podem", "vai", "vão", "foi", "ser", "não",
]);

const PT_TITLE_SCAFFOLDING = [
  /^o que é e (?=como funciona)/i,
  /^o que é\s+(?:o |a |os |as |um |uma )?/i,
  /^como funciona(?:m)?\s+(?:o |a |os |as |um |uma )?/i,
  /^como você resolveria\s+(?:o |a |este |esta |esse |essa )?/i,
  /^desafio naruhodo[:\-\s]+(?:como resolver\s+(?:o |a )?)?/i,
  /^é possível\s+/i,
  /^por que é tão difícil\s+/i,
  /^quais (?:são )?(?:os |as )?impactos\s+(?:do |da |dos |das |de )?/i,
  /^qual (?:é )?(?:o |a )?efeito\s+(?:do |da |dos |das |de )?/i,
  /^a maior parte dos casos de\s+/i,
  /^por que\s+/i,
];

function stripTrailingJunkAndStopwords(str) {
  let clean = str.replace(/[\s,;:\-–—("“'?]+$/g, "");
  const words = clean.split(/\s+/).filter(Boolean);
  while (words.length > 1) {
    const tail = words[words.length - 1].toLowerCase().replace(/^["“'(]+|[,;:\-–—)"”'?]+$/g, "");
    if (!PT_TRAILING_STOPWORDS.has(tail)) break;
    words.pop();
  }
  return words.join(" ").replace(/[\s,;:\-–—("“'?]+$/g, "");
}

export function compactEpisodeTitle(rawTitle, maxLen = 36, { keepPart = false } = {}) {
  let s = String(rawTitle || "").normalize("NFC");
  s = s.replace(/^Naruhodo\s*#?\d*\s*(?:Extra\s*)?[-–—:]\s*/i, "");
  if (keepPart) {
    s = s.replace(/\s*[-–—]\s*Parte\s+(\d+)\s+de\s+\d+\s*$/i, " (P$1)");
  } else {
    s = s.replace(/\s*[-–—]\s*Parte\s+\d+\s+de\s+\d+\s*$/i, "");
  }
  s = s.replace(/\s+/g, " ").trim();
  if (s.length <= maxLen) return s;

  let core = s;
  for (const pat of PT_TITLE_SCAFFOLDING) {
    if (core.length <= maxLen) break;
    const m = core.match(pat);
    if (m) {
      const cand = core.slice(m[0].length).trim();
      if (cand.length >= 10) {
        core = cand.charAt(0).toUpperCase() + cand.slice(1);
        // Only apply one primary scaffold strip unless it started with "O que é e como funciona"
        if (!/^o que é e /i.test(m[0])) break;
      }
    }
  }
  if (core.length <= maxLen) return core;

  let cut = core.slice(0, maxLen);
  const lastSpace = cut.lastIndexOf(" ");
  if (lastSpace > 0) cut = cut.slice(0, lastSpace);
  const trimmed = stripTrailingJunkAndStopwords(cut);
  return `${trimmed || cut.trim()}…`;
}

export function wrapSvgLines(text, maxChars = 20, maxLines = 2) {
  const words = String(text || "").normalize("NFC").trim().split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  const lines = [];
  let current = "";
  let i = 0;

  while (i < words.length) {
    const word = words[i];
    if (!current) {
      current = word;
      i += 1;
    } else if (`${current} ${word}`.length <= maxChars) {
      current = `${current} ${word}`;
      i += 1;
    } else if (lines.length + 1 < maxLines) {
      lines.push(current);
      current = word;
      i += 1;
    } else {
      break;
    }
  }
  if (current) lines.push(current);

  if (i < words.length && lines.length > 0) {
    const lastIdx = lines.length - 1;
    let last = lines[lastIdx];
    if (last.length > maxChars - 1) {
      const sp = last.lastIndexOf(" ");
      if (sp > 0) last = last.slice(0, sp);
    }
    const clean = stripTrailingJunkAndStopwords(last);
    lines[lastIdx] = `${clean || last.replace(/[\s,;:\-–—("“'?]+$/g, "")}…`;
  }
  return lines.slice(0, maxLines);
}

export const ICON_PLAY =
  '<svg class="ui-ico" width="12" height="12" viewBox="0 0 12 12" fill="none" aria-hidden="true"><path d="M3 2L10 6L3 10V2Z" fill="currentColor"/></svg>';

export const ICON_EXT =
  '<svg class="ui-ico" width="12" height="12" viewBox="0 0 12 12" fill="none" aria-hidden="true"><path d="M4.5 2.5H9.5V7.5M9.2 2.8L2.8 9.2" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>';

export const ICON_DOC =
  '<svg class="ui-ico" width="13" height="13" viewBox="0 0 14 14" fill="none" aria-hidden="true"><path d="M3.5 1.75H8.25L11 4.5V12.25H3.5V1.75Z" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/><path d="M8 1.75V4.75H11" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/></svg>';

export const ICON_SPARKLES =
  '<svg class="ui-ico ui-sparkle-ico" width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path class="ui-sparkle-main" d="M6.9 1.4c.45 3.05 1.72 4.32 4.77 4.77-3.05.45-4.32 1.72-4.77 4.77-.45-3.05-1.72-4.32-4.77-4.77C5.18 5.72 6.45 4.45 6.9 1.4Z" fill="currentColor"/><path class="ui-sparkle-small" d="M12.35 8.7c.28 1.55.88 2.15 2.43 2.43-1.55.28-2.15.88-2.43 2.43-.28-1.55-.88-2.15-2.43-2.43 1.55-.28 2.15-.88 2.43-2.43Z" fill="currentColor"/></svg>';
