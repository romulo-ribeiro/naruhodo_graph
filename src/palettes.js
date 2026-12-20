/**
 * Canonical opaque hex palettes shared across every graph and year chart:
 * - Mapa de Conexões (Sigma v3 WebGL requires opaque #rrggbb hex strings)
 * - Mapa de Temas / Atlas 2D & Evolução de Temas
 * - Home Cap 01 (Duração Média por Ano), Cap 03 (Constelação), Entrevistas (Por ano)
 *
 * Light Mode colors keep >= 5.0:1 contrast against white / paper surfaces (#ffffff / #f8f7f3).
 */

export const isDarkTheme = () => document.documentElement.dataset.theme === "dark";

export const YEARS = [2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023, 2024, 2025, 2026];

export const CLUSTER_PALETTE_LIGHT = [
  "#1d4ed8", "#047857", "#a16207", "#7e22ce", "#b91c1c",
  "#0e7490", "#4d7c0f", "#c2410c", "#be185d", "#4338ca",
];

export const CLUSTER_PALETTE_DARK = [
  "#60a5fa", "#34d399", "#facc15", "#c084fc", "#f87171",
  "#22d3ee", "#a3e635", "#fb923c", "#f472b6", "#818cf8",
];

export const YEAR_PALETTE_LIGHT = {
  2016: "#475569",
  2017: "#0369a1",
  2018: "#1d4ed8",
  2019: "#4338ca",
  2020: "#7e22ce",
  2021: "#be185d",
  2022: "#047857",
  2023: "#0e7490",
  2024: "#a16207",
  2025: "#c2410c",
  2026: "#b91c1c",
};

export const YEAR_PALETTE_DARK = {
  2016: "#94a3b8",
  2017: "#38bdf8",
  2018: "#60a5fa",
  2019: "#818cf8",
  2020: "#c084fc",
  2021: "#f472b6",
  2022: "#34d399",
  2023: "#22d3ee",
  2024: "#facc15",
  2025: "#fb923c",
  2026: "#f87171",
};

export const EDGE_COLORS_DARK = {
  restCitation: "#242e40",
  restDiscovered: "#18473c",
  restBridge: "#5b328a",
  restCocit: "#185954",
  egoSecondary: "#232c3d",
  outCitation: "#60a5fa",
  inCitation: "#fbbf24",
  discovered: "#34d399",
  bridge: "#c084fc",
  cocit: "#2dd4bf",
};

export const EDGE_COLORS_LIGHT = {
  restCitation: "#d6d3cb",
  restDiscovered: "#a7d9c7",
  restBridge: "#c9aee6",
  restCocit: "#9cd4cf",
  egoSecondary: "#dddad2",
  outCitation: "#1d4ed8",
  inCitation: "#b45309",
  discovered: "#047857",
  bridge: "#7e22ce",
  cocit: "#0f766e",
};

export function topicColor(clusterId) {
  if (clusterId == null || Number(clusterId) < 0) return isDarkTheme() ? "#94a3b8" : "#64748b";
  const palette = isDarkTheme() ? CLUSTER_PALETTE_DARK : CLUSTER_PALETTE_LIGHT;
  return palette[Math.abs(Number(clusterId)) % palette.length];
}

export function yearColor(year) {
  const palette = isDarkTheme() ? YEAR_PALETTE_DARK : YEAR_PALETTE_LIGHT;
  return palette[Number(year)] || (isDarkTheme() ? "#94a3b8" : "#64748b");
}

export function edgeColors() {
  return isDarkTheme() ? EDGE_COLORS_DARK : EDGE_COLORS_LIGHT;
}
