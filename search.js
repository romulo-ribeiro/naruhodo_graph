import { loadCovers } from "./src/covers.js";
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

const VALID_TABS = new Set(["retrospectiva", "busca", "grafo", "atlas", "ciencia", "trilhas", "metodologia"]);
const SPEED_STEPS = [1.0, 1.25, 1.5, 2.0];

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

let activeTab = "retrospectiva";
let retroView = null;
let graphView = null;
let atlasView = null;
let scienceView = null;
let methodologyView = null;
const mainEl = document.getElementById("studioMain");

function navigateToTab(tabName) {
  const next = VALID_TABS.has(tabName) ? tabName : "retrospectiva";
  activeTab = next;

  const navHighlight = next === "atlas" ? "ciencia" : next;
  document.querySelectorAll(".studio-tab").forEach((el) => {
    const isActive = el.dataset.tab === navHighlight;
    el.classList.toggle("active", isActive);
    el.setAttribute("aria-selected", String(isActive));
  });

  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.hidden = panel.dataset.panel !== next;
  });

  mainEl?.classList.toggle("is-retro", next === "retrospectiva");

  if (next === "retrospectiva") retroView?.activate();
  else retroView?.deactivate();
  if (next === "grafo") graphView?.activate();
  else graphView?.deactivate();
  if (next === "atlas") atlasView?.activate();
  if (next === "ciencia") scienceView?.activate();
  if (next === "metodologia") methodologyView?.activate();
}

function navigateToGraphNode(nodeId) {
  if (window.location.hash !== "#grafo") {
    window.location.hash = "#grafo";
  } else {
    navigateToTab("grafo");
  }
  graphView?.focusNode(nodeId);
}

const overlays = new StudioOverlays({
  player,
  onNavigateToGraphNode: navigateToGraphNode,
});

const searchView = new SearchView({
  player,
  overlays,
  onNavigateToGraphNode: navigateToGraphNode,
});

graphView = new GraphView({ player, overlays });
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
  window.location.hash = "#busca";
  navigateToTab("busca");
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
            provenance: "Stories 10 Anos · Naruhodo",
          });
        } else {
          overlays.openEpisode(String(fileId));
        }
      })
      .catch(() => overlays.openEpisode(String(fileId)));
  },
  onOpenGraph: () => {
    window.location.hash = "#grafo";
    navigateToTab("grafo");
  },
  onOpenInterviews: () => {
    window.location.hash = "#retro-entrevistas";
    navigateToTab("retrospectiva");
    retroView?.openInterviews();
  },
  onLaunchTrail: launchTrail,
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

// Wire Stories buttons & ⌘K shortcut
document.getElementById("topbarStoriesBtn")?.addEventListener("click", () => storiesModal.open(0));
document.getElementById("footerStoriesBtn")?.addEventListener("click", () => storiesModal.open(0));
document.getElementById("topbarKbdSearch")?.addEventListener("click", () => runFullSearch(""));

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
    navigateToTab("busca");
    return;
  }
  navigateToTab(VALID_TABS.has(rawHash) ? rawHash : "retrospectiva");
}

window.addEventListener("hashchange", syncTabFromHash);
document.querySelectorAll(".studio-tab").forEach((link) => {
  link.addEventListener("click", () => {
    const target = link.dataset.tab;
    if (target === activeTab) {
      navigateToTab(target);
    }
  });
});

// Load live corpus summary in topbar
async function loadHealthSummary() {
  const el = document.getElementById("corpusSummary");
  if (!el) return;
  try {
    const h = await apiFetch("/api/health");
    if (h.status === "ok") {
      el.textContent = `10 ANOS · ${h.recordings} EPISÓDIOS · ${h.references?.toLocaleString("pt-BR")} REFERÊNCIAS`;
    }
  } catch {
    // keep default archival subtitle when backend is offline
  }
}

loadCovers();
syncTabFromHash();
searchView.restoreFromUrl();
loadHealthSummary();
if (new window.URLSearchParams(window.location.search).get("stories") === "1") {
  storiesModal.open(0);
}
