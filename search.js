import { loadCovers, preloadAllCovers } from "./src/covers.js";
import { StudioOverlays } from "./src/drawer.js";
import { StudioPlayer } from "./src/player.js";
import { apiFetch, graphUrl } from "./src/utils.js";
import { AtlasView } from "./src/views/atlasView.js";
import { GraphView } from "./src/views/graphView.js";
import { MethodologyView } from "./src/views/methodologyView.js";
import { RetroView } from "./src/views/retroView.js";
import { ScienceView } from "./src/views/scienceView.js";
import { SearchView } from "./src/views/searchView.js";
import { StoriesModal } from "./src/views/storiesModal.js";
import { TrilhasView } from "./src/views/trilhasView.js";

const VALID_TABS = new Set(["mapa", "retrospectiva", "busca", "grafo", "atlas", "ciencia", "trilhas", "metodologia"]);
const SPEED_STEPS = [1.0, 1.25, 1.5, 2.0];
const THEME_STORAGE_KEY = "naruhodo_theme_v1";

function applyTheme(theme, persist = true) {
  const next = theme === "dark" ? "dark" : "light";
  document.documentElement.dataset.theme = next;
  document.documentElement.style.colorScheme = next;
  window.dispatchEvent(new window.CustomEvent("naruhodo:theme-change", { detail: { theme: next } }));
  const btn = document.getElementById("themeToggleBtn");
  if (btn) {
    const isDark = next === "dark";
    btn.setAttribute("aria-pressed", String(isDark));
    btn.setAttribute("aria-label", isDark ? "Alternar para modo claro" : "Alternar para modo escuro");
  }
  if (persist) {
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, next);
    } catch {
      // ignore storage errors in private browsing
    }
  }
}

applyTheme(document.documentElement.dataset.theme || "light", false);
document.getElementById("themeToggleBtn")?.addEventListener("click", () => {
  const current = document.documentElement.dataset.theme === "dark" ? "dark" : "light";
  applyTheme(current === "dark" ? "light" : "dark", true);
});

// Wire links to standalone Patrick Natan original graph
for (const id of ["graphNavLink", "footerGraphLink", "graphOriginalLink"]) {
  const el = document.getElementById(id);
  if (el) el.href = graphUrl();
}

// Single persistent audio player shared across all views
const player = new StudioPlayer();

// Upgrade audio dock with podcast-standard ±15s skip & playback speed cycling
let speedIdx = 0;
const audioEl = document.getElementById("audioPlayer");
document.getElementById("playerBack15Btn")?.addEventListener("click", () => {
  if (audioEl) audioEl.currentTime = Math.max(0, (audioEl.currentTime || 0) - 15);
});
document.getElementById("playerFwd15Btn")?.addEventListener("click", () => {
  if (audioEl) {
    const dur = Number.isFinite(audioEl.duration) ? audioEl.duration : (audioEl.currentTime || 0) + 15;
    audioEl.currentTime = Math.min(dur, (audioEl.currentTime || 0) + 15);
  }
});
const speedBtn = document.getElementById("playerSpeedBtn");
speedBtn?.addEventListener("click", () => {
  speedIdx = (speedIdx + 1) % SPEED_STEPS.length;
  const rate = SPEED_STEPS[speedIdx];
  if (audioEl) audioEl.playbackRate = rate;
  speedBtn.textContent = `${rate.toFixed(rate % 1 === 0 ? 1 : 2).replace(/0$/, "")}×`;
});

let activeTab = "mapa";
let retroView = null;
let graphView = null;
let searchView = null;
let atlasView = null;
let scienceView = null;
let methodologyView = null;
const mainEl = document.getElementById("studioMain");

function setCienciaSubtab(sub) {
  const showAtlas = sub === "atlas";
  const overviewEl = document.getElementById("cienciaSubOverview");
  const atlasEl = document.getElementById("cienciaSubAtlas");
  if (overviewEl) overviewEl.hidden = showAtlas;
  if (atlasEl) atlasEl.hidden = !showAtlas;
  document.querySelectorAll("[data-ciencia-sub]").forEach((btn) => {
    const active = btn.dataset.cienciaSub === (showAtlas ? "atlas" : "overview");
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", String(active));
  });
  if (showAtlas) atlasView?.activate();
  else scienceView?.activate();
}

function navigateToTab(tabName) {
  const next = VALID_TABS.has(tabName) ? tabName : "mapa";
  activeTab = next;

  const panelName = next === "atlas" ? "ciencia" : (next === "busca" || next === "grafo" ? "mapa" : next);
  document.querySelectorAll(".studio-tab").forEach((el) => {
    const isActive = el.dataset.tab === panelName;
    el.classList.toggle("active", isActive);
    if (isActive) el.setAttribute("aria-current", "page");
    else el.removeAttribute("aria-current");
  });

  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.hidden = panel.dataset.panel !== panelName;
  });

  mainEl?.classList.toggle("is-retro", next === "retrospectiva");
  mainEl?.classList.toggle("is-lens", panelName === "mapa");

  if (next === "retrospectiva") retroView?.activate();
  else retroView?.deactivate();
  if (panelName === "mapa") graphView?.activate();
  else graphView?.deactivate();
  if (next === "atlas") setCienciaSubtab("atlas");
  if (next === "ciencia") setCienciaSubtab("overview");
  if (next === "metodologia") methodologyView?.activate();

  if (typeof window !== "undefined") {
    window.scrollTo({ top: 0, behavior: "instant" });
  }
  updateProgressRail();
}

document.querySelectorAll("[data-ciencia-sub]").forEach((btn) => {
  btn.addEventListener("click", () => {
    const target = btn.dataset.cienciaSub === "atlas" ? "atlas" : "ciencia";
    window.location.hash = `#${target}`;
    navigateToTab(target);
  });
});

function navigateToGraphNode(nodeId) {
  if (window.location.hash !== "#mapa" && window.location.hash !== "#grafo") {
    window.location.hash = "#mapa";
  } else {
    navigateToTab("mapa");
  }
  graphView?.focusNode(nodeId);
}

const overlays = new StudioOverlays({
  player,
  onNavigateToGraphNode: navigateToGraphNode,
});

graphView = new GraphView({
  player,
  overlays,
  onNodeSelected: (nodeId) => searchView?.scrollToNodeResult(nodeId),
  onHighlightsApplied: (stats) => searchView?.applyGraphStats(stats),
});

searchView = new SearchView({
  player,
  overlays,
  onNavigateToGraphNode: navigateToGraphNode,
  onSearchResults: (payload) => graphView?.setSearchHighlights(payload),
  onSearchCleared: () => graphView?.clearSearchHighlights(),
  onHoverGraphNode: (nodeId) => graphView?.hoverNodeFromResult(nodeId),
  onGraphLayoutChanged: () => graphView?.refitHighlights(280),
});
atlasView = new AtlasView({
  player,
  overlays,
  onNavigateToGraphNode: navigateToGraphNode,
});
scienceView = new ScienceView({ player, overlays });
methodologyView = new MethodologyView({
  onNavigateTab: (tab) => {
    window.location.hash = `#${tab}`;
    navigateToTab(tab);
  },
});
new TrilhasView({
  player,
  overlays,
  onNavigateToGraphNode: navigateToGraphNode,
});

function runFullSearch(query) {
  window.location.hash = "#mapa";
  navigateToTab("mapa");
  const input = document.getElementById("searchInput");
  if (input && query) {
    input.value = query;
    document.getElementById("searchForm")?.requestSubmit();
  } else {
    input?.focus();
  }
}

function launchTrail(topic) {
  window.location.hash = "#trilhas";
  navigateToTab("trilhas");
  const input = document.getElementById("trilhaInput");
  if (input && topic) {
    input.value = topic;
    document.getElementById("trilhaForm")?.requestSubmit();
  }
}

const RETRO_SEEN_KEY = "naruhodo_retro_seen_v1";

function hasSeenRetro() {
  try {
    return window.localStorage.getItem(RETRO_SEEN_KEY) === "1";
  } catch {
    return false;
  }
}

function markRetroSeen() {
  try {
    window.localStorage.setItem(RETRO_SEEN_KEY, "1");
  } catch {
    // ignore storage errors in private browsing
  }
}

const storiesModal = new StoriesModal({
  onPlayEpisode: (fileId, startSec) => {
    apiFetch(`/api/recording/${encodeURIComponent(String(fileId))}`)
      .then((rec) => {
        if (rec?.media_url) {
          player.playClip({
            title: rec.title || `Naruhodo #${fileId}`,
            episodeNumber: rec.episode_number,
            mediaUrl: rec.media_url,
            startSec,
            provenance: "Retrospectiva 10 Anos · Naruhodo",
          });
        } else {
          overlays.openEpisode(String(fileId));
        }
      })
      .catch(() => overlays.openEpisode(String(fileId)));
  },
  onOpenGraph: () => {
    window.location.hash = "#mapa";
    navigateToTab("mapa");
  },
  onOpenInterviews: () => {
    window.location.hash = "#retro-entrevistas";
    navigateToTab("retrospectiva");
    retroView?.openInterviews();
  },
  onNavigateTab: (tab) => {
    window.location.hash = `#${tab}`;
    navigateToTab(tab);
  },
  onLaunchTrail: launchTrail,
  onClose: markRetroSeen,
});

retroView = new RetroView({
  player,
  overlays,
  onNavigateTab: (tab) => {
    window.location.hash = `#${tab}`;
    navigateToTab(tab);
  },
  onNavigateToGraphNode: navigateToGraphNode,
  onOpenStories: () => storiesModal.open(0),
  onRunFullSearch: runFullSearch,
  onLaunchTrail: launchTrail,
});

// Wire Retrospectiva modal button & Ctrl/⌘K shortcut
document.getElementById("topbarStoriesBtn")?.addEventListener("click", () => storiesModal.open(0));
document.getElementById("footerStoriesBtn")?.addEventListener("click", () => storiesModal.open(0));

window.addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    runFullSearch("");
  }
});

// Live 3px Reading Progress Rail
const progEl = document.getElementById("readingProgressFill");
function updateProgressRail() {
  if (!progEl) return;
  const maxScroll = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
  const pct = Math.min(100, Math.max(0, (window.scrollY / maxScroll) * 100));
  progEl.style.width = `${pct.toFixed(1)}%`;
}
window.addEventListener("scroll", updateProgressRail, { passive: true });
updateProgressRail();

function syncTabFromHash() {
  const rawHash = (window.location.hash || "").replace(/^#/, "").split("?")[0];
  if (rawHash && rawHash.startsWith("retro-")) {
    navigateToTab("retrospectiva");
    return;
  }
  const params = new window.URLSearchParams(window.location.search);
  if (!rawHash && params.get("q")) {
    navigateToTab("mapa");
    return;
  }
  navigateToTab(VALID_TABS.has(rawHash) ? rawHash : "mapa");
}

// Accessible mobile hamburger navigation menu (<= 860px)
const topbarEl = document.querySelector(".topbar");
const mobileMenuBtn = document.getElementById("mobileNavToggleBtn");
function setMobileMenuOpen(open, { returnFocus = false } = {}) {
  if (!topbarEl || !mobileMenuBtn) return;
  topbarEl.classList.toggle("is-menu-open", open);
  mobileMenuBtn.setAttribute("aria-expanded", String(open));
  mobileMenuBtn.setAttribute("aria-label", open ? "Fechar menu de navegação" : "Abrir menu de navegação");
  if (!open && returnFocus) mobileMenuBtn.focus();
}

mobileMenuBtn?.addEventListener("click", () => {
  setMobileMenuOpen(!topbarEl?.classList.contains("is-menu-open"));
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && topbarEl?.classList.contains("is-menu-open")) {
    setMobileMenuOpen(false, { returnFocus: true });
  }
});
document.addEventListener("click", (e) => {
  if (topbarEl?.classList.contains("is-menu-open") && !topbarEl.contains(e.target)) {
    setMobileMenuOpen(false);
  }
});
window.matchMedia?.("(min-width: 861px)")?.addEventListener("change", (e) => {
  if (e.matches) setMobileMenuOpen(false);
});

window.addEventListener("hashchange", () => {
  setMobileMenuOpen(false);
  syncTabFromHash();
});
document.querySelectorAll(".studio-tab").forEach((link) => {
  link.addEventListener("click", () => {
    setMobileMenuOpen(false);
    const target = link.dataset.tab;
    if (target === activeTab) {
      navigateToTab(target);
    }
  });
});

// Load live corpus summary in topbar (compact to avoid desktop line-wrapping)
async function loadHealthSummary() {
  const el = document.getElementById("corpusSummary");
  if (!el) return;
  try {
    const h = await apiFetch("/api/health");
    if (h.status === "ok" && h.recordings) {
      el.textContent = `${h.recordings} EPISÓDIOS · 2016–2026`;
    }
  } catch {
    // keep default archival subtitle when backend is offline
  }
}

loadCovers();
const startCoverPreload = () => {
  preloadAllCovers({
    concurrency: 8,
    onBatchProgress: () => graphView?._scheduleCoverRedraw?.(),
  });
};
if (typeof window.requestIdleCallback === "function") {
  window.requestIdleCallback(startCoverPreload, { timeout: 600 });
} else {
  window.setTimeout(startCoverPreload, 250);
}
syncTabFromHash();
searchView.restoreFromUrl();
loadHealthSummary();
const bootParams = new window.URLSearchParams(window.location.search);
const bootHash = (window.location.hash || "").replace(/^#/, "").split("?")[0];
const forceStories = bootParams.get("stories") === "1" || bootParams.get("retro") === "1";
const isLandingEntry =
  !bootParams.get("q") && (!bootHash || bootHash === "mapa" || bootHash === "retrospectiva" || bootHash === "retro-prologo");
if (forceStories || (isLandingEntry && !hasSeenRetro())) {
  storiesModal.open(0);
}
