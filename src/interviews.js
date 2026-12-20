import { apiFetch } from "./utils.js";

export const INTERVIEW_FIELDS = {
  saude: { label: "Saúde, Medicina & Psicologia", short: "Saúde & Psicologia", color: "#60a5fa", paperColor: "#1d4ed8" },
  vida: { label: "Biologia, Ecologia & Vida", short: "Biologia & Vida", color: "#34d399", paperColor: "#047857" },
  humanas: { label: "Humanas & Ciências Sociais", short: "Humanas & Sociais", color: "#fbbf24", paperColor: "#9a4506" },
  exatas: { label: "Exatas, Computação & Engenharia", short: "Exatas & Tecnologia", color: "#c084fc", paperColor: "#7e22ce" },
  comunicacao: { label: "Comunicação, Artes & Educação", short: "Comunicação & Artes", color: "#f87171", paperColor: "#b91c1c" },
  outros: { label: "Outros", short: "Outros", color: "#94a3b8", paperColor: "#475569" },
};

export const INTERVIEW_FIELD_ORDER = ["saude", "vida", "humanas", "exatas", "comunicacao"];

/**
 * Calibrated summary fallback used when the API/static JSON is unavailable.
 * Full guest list is always loaded from /api/interviews (static-api/interviews.json).
 */
export const DEFAULT_INTERVIEW_SUMMARY = {
  total: 82,
  total_duration_sec: 474253,
  total_hours: 131.7,
  avg_minutes: 96.4,
  first_date: "2023-09-11",
  last_date: "2026-12-07",
  by_year: [
    { year: 2023, count: 8, hours: 13.1 },
    { year: 2024, count: 25, hours: 39.3 },
    { year: 2025, count: 24, hours: 41.1 },
    { year: 2026, count: 25, hours: 38.3 },
  ],
  by_field: [
    { field: "saude", label: "Saúde, Medicina & Psicologia", count: 31, hours: 48.7 },
    { field: "vida", label: "Biologia, Ecologia & Vida", count: 15, hours: 23.8 },
    { field: "humanas", label: "Humanas & Ciências Sociais", count: 16, hours: 26.4 },
    { field: "exatas", label: "Exatas, Computação & Engenharia", count: 12, hours: 19.4 },
    { field: "comunicacao", label: "Comunicação, Artes & Educação", count: 8, hours: 13.5 },
  ],
  by_degree: [
    { key: "doutorado", label: "Doutorado / doutoranda", count: 72 },
    { key: "mestrado", label: "Mestrado / mestranda", count: 63 },
    { key: "professor", label: "Professor(a)", count: 53 },
    { key: "comunicacao", label: "Divulgação & comunicação", count: 23 },
    { key: "posdoc", label: "Pós-doutorado", count: 31 },
  ],
  by_institution: [
    { name: "USP", count: 43 },
    { name: "UNIFESP", count: 14 },
    { name: "UNESP", count: 8 },
    { name: "UFRJ", count: 7 },
    { name: "UNICAMP", count: 7 },
    { name: "UFMG", count: 5 },
    { name: "UFABC", count: 4 },
    { name: "UEL", count: 3 },
    { name: "UFSCar", count: 3 },
    { name: "FGV", count: 2 },
    { name: "UFPE", count: 2 },
    { name: "UFSC", count: 2 },
    { name: "UnB", count: 2 },
    { name: "ITA", count: 1 },
    { name: "UFBA", count: 1 },
    { name: "UFC", count: 1 },
    { name: "UFPA", count: 1 },
    { name: "UFRGS", count: 1 },
    { name: "UPE", count: 1 },
  ],
  institutions_recognized: 66,
  bios_missing: 7,
  transcribed: 82,
  transcription_status: "complete",
};

let cachedPromise = null;

export function loadInterviews() {
  if (cachedPromise) return cachedPromise;
  cachedPromise = apiFetch("/api/interviews")
    .then((data) => {
      if (!data || data.available === false) {
        return {
          available: false,
          summary: DEFAULT_INTERVIEW_SUMMARY,
          interviews: [],
        };
      }
      return data;
    })
    .catch(() => ({
      available: false,
      summary: DEFAULT_INTERVIEW_SUMMARY,
      interviews: [],
    }));
  return cachedPromise;
}

let cachedBridgePromise = null;

/**
 * Suggested "Convidado ↔ tema" bridges (interview ↔ theme episodes).
 * Always labelled as suggested relationships, never citations.
 */
export function loadInterviewBridges() {
  if (cachedBridgePromise) return cachedBridgePromise;
  cachedBridgePromise = apiFetch("/api/interview-bridges")
    .then((data) => {
      if (!data || data.available === false) {
        return { available: false, summary: null, concepts: [], guests: [] };
      }
      return data;
    })
    .catch(() => ({ available: false, summary: null, concepts: [], guests: [] }));
  return cachedBridgePromise;
}
