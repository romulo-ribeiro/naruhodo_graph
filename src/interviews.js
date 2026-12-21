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
  total: 83,
  total_duration_sec: 478688,
  total_hours: 133.0,
  avg_minutes: 96.1,
  first_date: "2023-09-11",
  last_date: "2026-12-21",
  by_year: [
    { year: 2023, count: 8, hours: 13.1 },
    { year: 2024, count: 25, hours: 39.3 },
    { year: 2025, count: 24, hours: 41.1 },
    { year: 2026, count: 26, hours: 39.5 },
  ],
  by_field: [
    { field: "saude", label: "Saúde, Medicina & Psicologia", count: 31, hours: 48.7 },
    { field: "vida", label: "Biologia, Ecologia & Vida", count: 15, hours: 23.8 },
    { field: "humanas", label: "Humanas & Ciências Sociais", count: 17, hours: 27.6 },
    { field: "exatas", label: "Exatas, Computação & Engenharia", count: 12, hours: 19.4 },
    { field: "comunicacao", label: "Comunicação, Artes & Educação", count: 8, hours: 13.5 },
  ],
  by_degree: [
    { key: "doutorado", label: "Doutorado / doutoranda", count: 75 },
    { key: "mestrado", label: "Mestrado / mestranda", count: 69 },
    { key: "professor", label: "Professor(a)", count: 56 },
    { key: "comunicacao", label: "Divulgação & comunicação", count: 26 },
    { key: "posdoc", label: "Pós-doutorado", count: 32 },
  ],
  by_institution: [
    { name: "USP", count: 50 },
    { name: "UNIFESP", count: 18 },
    { name: "UNICAMP", count: 11 },
    { name: "UNESP", count: 10 },
    { name: "UFRJ", count: 8 },
    { name: "UFMG", count: 6 },
    { name: "PUC-SP", count: 5 },
    { name: "Fiocruz", count: 4 },
    { name: "UFABC", count: 4 },
    { name: "UFES", count: 4 },
    { name: "UFSC", count: 4 },
    { name: "UT Austin", count: 4 },
    { name: "ESPM", count: 3 },
    { name: "FGV", count: 3 },
    { name: "Harvard", count: 3 },
    { name: "Oxford", count: 3 },
    { name: "Senac", count: 3 },
    { name: "UEL", count: 3 },
    { name: "UEM", count: 3 },
    { name: "UFRGS", count: 3 },
    { name: "UFSCar", count: 3 },
    { name: "UnB", count: 3 },
    { name: "FESPSP", count: 2 },
    { name: "U. of Michigan", count: 2 },
    { name: "UC Berkeley", count: 2 },
    { name: "UFC", count: 2 },
    { name: "UFF", count: 2 },
    { name: "UFPE", count: 2 },
    { name: "UNC", count: 2 },
    { name: "UPenn", count: 2 },
    { name: "UTHealth Houston", count: 2 },
    { name: "Aberystwyth", count: 1 },
    { name: "Anhembi Morumbi", count: 1 },
    { name: "Bowling Green", count: 1 },
    { name: "CEFET-RJ", count: 1 },
    { name: "Carnegie Mellon", count: 1 },
    { name: "Charles University", count: 1 },
    { name: "Columbia", count: 1 },
    { name: "Concordia (CA)", count: 1 },
    { name: "Cornell", count: 1 },
    { name: "Cásper Líbero", count: 1 },
    { name: "EBMSP (Bahiana)", count: 1 },
    { name: "FMJ (Jundiaí)", count: 1 },
    { name: "FURG", count: 1 },
    { name: "Faculdade Paulista de Artes", count: 1 },
    { name: "IFCE", count: 1 },
    { name: "IFRJ", count: 1 },
    { name: "IFSP", count: 1 },
    { name: "INCA", count: 1 },
    { name: "INPE", count: 1 },
    { name: "ITA", count: 1 },
    { name: "Impacta", count: 1 },
    { name: "Imperial College London", count: 1 },
    { name: "Instituto Catalão de Oncologia", count: 1 },
    { name: "Johns Hopkins", count: 1 },
    { name: "King's College London", count: 1 },
    { name: "Kyoto U. of Foreign Studies", count: 1 },
    { name: "Mackenzie", count: 1 },
    { name: "Metodista", count: 1 },
    { name: "NYU", count: 1 },
    { name: "PUC-Campinas", count: 1 },
    { name: "PUC-Goiás", count: 1 },
    { name: "PUC-MG", count: 1 },
    { name: "PUC-RS", count: 1 },
    { name: "PUC-Rio", count: 1 },
    { name: "Queen Mary London", count: 1 },
    { name: "SUNY Buffalo", count: 1 },
    { name: "San Diego State", count: 1 },
    { name: "Santa Casa SP", count: 1 },
    { name: "Santa Úrsula", count: 1 },
    { name: "Shizuoka U.", count: 1 },
    { name: "SickKids Toronto", count: 1 },
    { name: "Sorbonne", count: 1 },
    { name: "São Camilo", count: 1 },
    { name: "São Judas", count: 1 },
    { name: "Temple (Fox Business)", count: 1 },
    { name: "Tuiuti", count: 1 },
    { name: "U. Blaise Pascal", count: 1 },
    { name: "U. Grenoble Alpes", count: 1 },
    { name: "U. Montpellier III", count: 1 },
    { name: "U. N. de Córdoba", count: 1 },
    { name: "U. Paris XIII", count: 1 },
    { name: "U. de Barcelona", count: 1 },
    { name: "U. de Bourgogne", count: 1 },
    { name: "U. de Cantábria", count: 1 },
    { name: "U. de Coimbra", count: 1 },
    { name: "U. de Lisboa", count: 1 },
    { name: "U. de Lorraine", count: 1 },
    { name: "U. de Navarra", count: 1 },
    { name: "U. de Salamanca", count: 1 },
    { name: "U. de Zaragoza", count: 1 },
    { name: "U. of Alabama", count: 1 },
    { name: "U. of Alberta", count: 1 },
    { name: "U. of Birmingham", count: 1 },
    { name: "U. of Bologna", count: 1 },
    { name: "U. of Manchester", count: 1 },
    { name: "U. of Nebraska", count: 1 },
    { name: "U. of North Dakota", count: 1 },
    { name: "U. of Pittsburgh", count: 1 },
    { name: "U. of Trento", count: 1 },
    { name: "U. of Tsukuba", count: 1 },
    { name: "U. of Wrocław", count: 1 },
    { name: "UC Davis", count: 1 },
    { name: "UECE", count: 1 },
    { name: "UERJ", count: 1 },
    { name: "UFBA", count: 1 },
    { name: "UFPA", count: 1 },
    { name: "UFPR", count: 1 },
    { name: "UFPel", count: 1 },
    { name: "UFRN", count: 1 },
    { name: "UFRRJ", count: 1 },
    { name: "UFS", count: 1 },
    { name: "UFT", count: 1 },
    { name: "UFU", count: 1 },
    { name: "UNEB", count: 1 },
    { name: "UNILAB", count: 1 },
    { name: "UNIRIO", count: 1 },
    { name: "UNISINOS", count: 1 },
    { name: "UNISUL", count: 1 },
    { name: "UPE", count: 1 },
    { name: "URCA", count: 1 },
    { name: "UTFPR", count: 1 },
    { name: "UniFMU", count: 1 },
    { name: "Universität Bonn", count: 1 },
    { name: "Wake Forest", count: 1 },
    { name: "Zumbi dos Palmares", count: 1 },
    { name: "École Polytechnique", count: 1 },
  ],
  institutions_recognized: 83,
  institutions_from_transcript_guests: 17,
  bios_missing: 0,
  transcribed: 83,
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
