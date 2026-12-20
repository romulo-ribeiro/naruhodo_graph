import { apiFetch } from "./utils.js";

const DEFAULT_YEARS = [
  { year: 2016, avgMin: 12.1, altayShare: 0.584 },
  { year: 2017, avgMin: 17.8, altayShare: 0.61 },
  { year: 2018, avgMin: 22.4, altayShare: 0.63 },
  { year: 2019, avgMin: 28.5, altayShare: 0.65 },
  { year: 2020, avgMin: 36.2, altayShare: 0.68 },
  { year: 2021, avgMin: 41.0, altayShare: 0.70 },
  { year: 2022, avgMin: 45.8, altayShare: 0.72 },
  { year: 2023, avgMin: 48.2, altayShare: 0.74 },
  { year: 2024, avgMin: 51.6, altayShare: 0.76 },
  { year: 2025, avgMin: 54.1, altayShare: 0.77 },
  { year: 2026, avgMin: 55.7, altayShare: 0.783 },
];

const CONCEPT_PALETTE = [
  "#d9f99d",
  "#c5f284",
  "#b1e870",
  "#9ddd62",
  "#88cf58",
  "#73bf50",
];

function stripTitlePrefix(t) {
  return String(t || "")
    .replace(/^Naruhodo\s*#?\d+\s*[-–—:]\s*/i, "")
    .trim();
}

export function defaultLiveStats() {
  return {
    episodes: 487,
    hours: 332,
    hoursPrecise: "332,4",
    passagesClean: 17171,
    references: 6181,
    uniqueWorks: 4444,
    enrichedPapers: 1311,
    citationsCsvTotal: 1400,
    citationsVerified: 1348,
    citationsAudio: 243,
    citationsUnverified: 52,
    citationsTotal: 1591,
    verifiedPct: "96,3",
    bridgesCount: 58,
    cocitationWorks: 36,
    cocitationPairs: 15,
    topBridge: {
      nodeA: "83",
      nodeB: "123",
      titleA: "O que são sonhos?",
      titleB: "O que é e como funciona o sono?",
      scorePct: 62,
    },
    frameworks: 16,
    frameworkMentions: 1573,
    topConcept: {
      name: "4 Causas de Aristóteles",
      mentions: 728,
      episodes: 229,
    },
    concepts: [
      { name: "Popper / Falseabilidade / Método Científico", mentions: 156, episodes: 69, color: "#d9f99d" },
      { name: "Psicologia Evolutiva / Seleção Natural", mentions: 143, episodes: 91, color: "#c5f284" },
      { name: "Efeito Placebo / Nocebo", mentions: 105, episodes: 48, color: "#b1e870" },
      { name: "Dopamina / Sistema de Recompensa", mentions: 104, episodes: 40, color: "#9ddd62" },
      { name: "P-valor / Significância Estatística", mentions: 72, episodes: 41, color: "#88cf58" },
      { name: "Meta-análise / Revisão Sistemática", mentions: 58, episodes: 41, color: "#73bf50" },
    ],
    altayPct: 64.5,
    altayWpm: 193.2,
    kenPct: 31.3,
    kenWpm: 163.8,
    altayFirstYearPct: 58,
    altayLastYearPct: 78,
    years: DEFAULT_YEARS,
    catchphrases: [
      { count: 527, quote: "“Depende!”", desc: "A resposta mais científica do podcast · 1º lugar", query: "depende" },
      { count: 481, quote: "“Aqui no Naruhodo quem faz a pauta é você”", desc: "Marca clássica dos episódios · 2º lugar", query: "quem faz a pauta" },
      { count: 274, quote: "“Ilustríssimo ouvinte”", desc: "A saudação clássica do Ken · 3º lugar", query: "Ilustríssimo ouvinte" },
    ],
    editorInterventions: {
      editorName: "Reginaldo Cursino",
      totalSpeeches: 20,
      episodesCount: 20,
      totalDurationMin: 22,
      speeches: [],
    },
  };
}

let cachedPromise = null;

/**
 * Single shared live-data loader for Retrospectiva (10 Anos), Stories (9:16), and Metodologia.
 * Guarantees 100% identical numbers across every surface.
 */
export function loadLiveStats() {
  if (cachedPromise) return cachedPromise;

  cachedPromise = (async () => {
    const out = defaultLiveStats();

    const [healthRes, dynRes, lifeRes, graphRes, sciRes] = await Promise.allSettled([
      apiFetch("/api/health"),
      apiFetch("/api/stats/dynamics"),
      apiFetch("/api/lifelines"),
      apiFetch("/api/graph/layers"),
      apiFetch("/api/stats/science"),
    ]);

    if (healthRes.status === "fulfilled" && healthRes.value?.status === "ok") {
      const h = healthRes.value;
      if (h.recordings) out.episodes = Number(h.recordings);
      if (h.passages) out.passagesClean = Number(h.passages);
      if (h.references) out.references = Number(h.references);
    }

    if (dynRes.status === "fulfilled" && dynRes.value?.available !== false) {
      const d = dynRes.value;
      const sum = d.summary || {};
      if (sum.episodes_analyzed) out.episodes = Number(sum.episodes_analyzed);
      if (sum.overall_altay_share != null) out.altayPct = Number((sum.overall_altay_share * 100).toFixed(1));
      if (sum.overall_ken_share != null) out.kenPct = Number((sum.overall_ken_share * 100).toFixed(1));
      if (sum.avg_wpm_altay != null) out.altayWpm = Number(sum.avg_wpm_altay);
      if (sum.avg_wpm_ken != null) out.kenWpm = Number(sum.avg_wpm_ken);

      if (Array.isArray(d.by_year) && d.by_year.length >= 6) {
        out.years = d.by_year.map((y) => ({
          year: Number(y.year),
          avgMin: Number(y.avg_duration_min ?? y.avg_min ?? 30),
          altayShare: Number(y.altay_share ?? 0.65),
        }));
        const first = out.years[0];
        const last = out.years[out.years.length - 1];
        if (first?.altayShare) out.altayFirstYearPct = Math.round(first.altayShare * 100);
        if (last?.altayShare) out.altayLastYearPct = Math.round(last.altayShare * 100);
      }

      if (Array.isArray(d.catchphrases) && d.catchphrases.length > 0) {
        const sortedCp = [...d.catchphrases].sort((a, b) => Number(b.total || 0) - Number(a.total || 0));
        const rankDescs = [
          "A expressão campeã em 10 anos · 1º lugar",
          "Marca clássica dos episódios · 2º lugar",
          "Presença marcante no acervo · 3º lugar",
        ];
        out.catchphrases = sortedCp.slice(0, 3).map((cp, idx) => ({
          count: Number(cp.total || 0),
          quote: `“${cp.label}”`,
          desc: rankDescs[idx] || `${idx + 1}º lugar`,
          query: cp.label,
        }));
      }

      if (d.editor_interventions && typeof d.editor_interventions === "object") {
        const ei = d.editor_interventions;
        const speeches = Array.isArray(ei.speeches) ? ei.speeches : [];
        out.editorInterventions = {
          editorName: ei.editor_name || "Reginaldo Cursino",
          totalSpeeches: Number(ei.total_speeches ?? speeches.length),
          episodesCount: Number(ei.episodes_count ?? speeches.length),
          totalDurationMin: Math.max(1, Math.round(Number(ei.total_duration_sec || 0) / 60)),
          speeches,
        };
      }
    }

    if (lifeRes.status === "fulfilled" && lifeRes.value?.available !== false && Array.isArray(lifeRes.value.concepts)) {
      const sorted = [...lifeRes.value.concepts].sort(
        (a, b) => Number(b.total_mentions || 0) - Number(a.total_mentions || 0),
      );
      if (sorted.length > 0) {
        out.frameworks = sorted.length;
        out.frameworkMentions = sorted.reduce((acc, c) => acc + Number(c.total_mentions || 0), 0);
        const top = sorted[0];
        out.topConcept = {
          name: top.label || top.name || "4 Causas de Aristóteles",
          mentions: Number(top.total_mentions || 0),
          episodes: Number(top.episodes_count ?? top.episode_count ?? 0),
        };
        out.concepts = sorted.slice(1, 7).map((c, idx) => ({
          name: c.label || c.name,
          mentions: Number(c.total_mentions || 0),
          episodes: Number(c.episodes_count ?? c.episode_count ?? 0),
          color: CONCEPT_PALETTE[idx % CONCEPT_PALETTE.length],
        }));
      }
    }

    if (graphRes.status === "fulfilled" && graphRes.value?.summary) {
      const s = graphRes.value.summary;
      const audit = s.citations_audit || {};
      if (audit.total_edges_csv) out.citationsCsvTotal = Number(audit.total_edges_csv);
      const verified =
        Number(audit.verified_both || 0) +
        Number(audit.verified_notes_only || 0) +
        Number(audit.verified_audio_only || 0);
      if (verified > 0) out.citationsVerified = verified;
      if (audit.discovered_missing != null) out.citationsAudio = Number(audit.discovered_missing);
      if (audit.unverified != null) out.citationsUnverified = Number(audit.unverified);
      out.citationsTotal = out.citationsVerified + out.citationsAudio;
      out.verifiedPct = ((out.citationsVerified / Math.max(1, out.citationsCsvTotal)) * 100)
        .toFixed(1)
        .replace(".", ",");

      if (s.semantic_bridges != null) out.bridgesCount = Number(s.semantic_bridges);
      if (s.cocitations_summary?.shared_works) out.cocitationWorks = Number(s.cocitations_summary.shared_works);
      if (s.cocitations_summary?.episode_pairs) out.cocitationPairs = Number(s.cocitations_summary.episode_pairs);

      // Pick top non-IgNobel bridge for editorial spotlight
      const bridges = graphRes.value.semantic_bridges || [];
      const spotlight =
        bridges.find(
          (b) => !/ig\s*nobel/i.test(String(b.title_a || "")) && !/ig\s*nobel/i.test(String(b.title_b || "")),
        ) || bridges[0];
      if (spotlight) {
        out.topBridge = {
          nodeA: String(spotlight.source_node),
          nodeB: String(spotlight.target_node),
          titleA: stripTitlePrefix(spotlight.title_a),
          titleB: stripTitlePrefix(spotlight.title_b),
          scorePct: Math.round(Number(spotlight.combined_score || 0) * 100),
        };
      }
    }

    if (sciRes.status === "fulfilled" && sciRes.value?.available && sciRes.value.summary) {
      const ss = sciRes.value.summary;
      if (ss.unique_works) out.uniqueWorks = Number(ss.unique_works);
      if (ss.enriched_papers) out.enrichedPapers = Number(ss.enriched_papers);
    }

    return out;
  })();

  return cachedPromise;
}
