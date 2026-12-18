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
  verified_audio_only: { label: "Confirmada no áudio", tone: "verified", color: "#2563eb" },
  verified_notes_only: { label: "Listada nas notas", tone: "notes", color: "#0284c7" },
  discovered_missing: { label: "Descoberta no áudio", tone: "discovered", color: "#d97706" },
  unverified: { label: "Não confirmada", tone: "muted", color: "#94a3b8" },
  edges_csv_only: { label: "Citação registrada", tone: "neutral", color: "#64748b" },
};

export function citationStatusInfo(status) {
  return CITATION_STATUS_META[status] || CITATION_STATUS_META.edges_csv_only;
}

export const EVIDENCE_TIER_LABELS = {
  meta_analysis: "Meta-análise",
  systematic_review: "Revisão sistemática",
  rct: "Ensaio clínico (ECR)",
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

export const ICON_PLAY =
  '<svg class="ui-ico" width="12" height="12" viewBox="0 0 12 12" fill="none" aria-hidden="true"><path d="M3 2L10 6L3 10V2Z" fill="currentColor"/></svg>';

export const ICON_EXT =
  '<svg class="ui-ico" width="12" height="12" viewBox="0 0 12 12" fill="none" aria-hidden="true"><path d="M4.5 2.5H9.5V7.5M9.2 2.8L2.8 9.2" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>';

export const ICON_DOC =
  '<svg class="ui-ico" width="13" height="13" viewBox="0 0 14 14" fill="none" aria-hidden="true"><path d="M3.5 1.75H8.25L11 4.5V12.25H3.5V1.75Z" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/><path d="M8 1.75V4.75H11" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/></svg>';

export const ICON_SPARKLES =
  '<svg class="ui-ico ui-sparkle-ico" width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path class="ui-sparkle-main" d="M6.9 1.4c.45 3.05 1.72 4.32 4.77 4.77-3.05.45-4.32 1.72-4.77 4.77-.45-3.05-1.72-4.32-4.77-4.77C5.18 5.72 6.45 4.45 6.9 1.4Z" fill="currentColor"/><path class="ui-sparkle-small" d="M12.35 8.7c.28 1.55.88 2.15 2.43 2.43-1.55.28-2.15.88-2.43 2.43-.28-1.55-.88-2.15-2.43-2.43 1.55-.28 2.15-.88 2.43-2.43Z" fill="currentColor"/></svg>';
