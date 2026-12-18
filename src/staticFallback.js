const BASE = import.meta.env.BASE_URL || "/";
const STATIC_API = `${BASE}static-api`;
const API_BASE = (import.meta.env.VITE_API_BASE || "").replace(/\/$/, "");
const STATIC_ONLY = import.meta.env.VITE_STATIC_ONLY === "1";
const BUILD_ID = typeof __APP_BUILD_ID__ !== "undefined" ? __APP_BUILD_ID__ : "dev";

const jsonCache = new Map();
let pagefindPromise = null;

export function normalizeQueryKey(q) {
  return String(q || "")
    .trim()
    .toLowerCase()
    .replace(/\s+/g, " ");
}

/**
 * 32-bit FNV-1a mod 128 -> 2-hex shard ('00'..'7f').
 * Bit-for-bit identical to indexer/export_static_site.py:work_shard().
 */
export function workShard(canonicalKey) {
  const bytes = new window.TextEncoder().encode(String(canonicalKey || ""));
  let h = 0x811c9dc5;
  for (let i = 0; i < bytes.length; i++) {
    h ^= bytes[i];
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return (h % 128).toString(16).padStart(2, "0");
}

async function fetchCachedJson(url) {
  if (jsonCache.has(url)) return jsonCache.get(url);
  const p = fetch(url).then((res) => {
    if (!res.ok) throw new Error(`Static HTTP ${res.status}`);
    return res.json();
  });
  jsonCache.set(url, p);
  try {
    return await p;
  } catch (err) {
    jsonCache.delete(url);
    throw err;
  }
}

async function fetchLiveApi(path, timeoutMs = 6500) {
  if (STATIC_ONLY) throw new Error("STATIC_ONLY");
  const ctrl = new window.AbortController();
  const timer = window.setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const res = await fetch(`${API_BASE}${path}`, { signal: ctrl.signal });
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const err = await res.json();
        if (err?.detail) detail = err.detail;
      } catch {
        // ignore parse error
      }
      throw new Error(detail);
    }
    return await res.json();
  } finally {
    window.clearTimeout(timer);
  }
}

async function loadPagefind() {
  if (!pagefindPromise) {
    const pfUrl = `${BASE}pagefind/pagefind.js`;
    pagefindPromise = import(/* @vite-ignore */ pfUrl).then(async (pf) => {
      if (pf.options) {
        await pf.options({ basePath: `${BASE}pagefind/` });
      }
      if (pf.init) {
        await pf.init();
      }
      return pf;
    });
  }
  return pagefindPromise;
}

function stageLabel(idx, total) {
  if (total <= 1) return "Essencial";
  if (idx === 0) return "Fundamento";
  if (idx === total - 1) return "Síntese";
  return "Desenvolvimento";
}

function computeClipBounds(startSec, endSec) {
  const s = Math.max(0, Number(startSec || 0));
  const e = Number(endSec || s + 60);
  const clipStart = Math.max(0, Math.round(s - 10));
  const clipEnd = Math.round(Math.max(e + 15, clipStart + 135));
  return [clipStart, clipEnd];
}

function stripHtmlTags(html) {
  return String(html || "")
    .replace(/<[^>]+>/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

export async function pagefindSearch(query, { speaker = "", limit = 10 } = {}) {
  const clean = String(query || "").trim();
  if (!clean) return { query: "", mode: "static", passages: [], references: [], fallback: "static" };

  const pf = await loadPagefind();
  const speakerLow = String(speaker || "").trim().toLowerCase();

  const [eSearch, rSearch] = await Promise.all([
    pf.search(clean, { filters: { kind: "episode" } }),
    pf.search(clean, { filters: { kind: "reference" } }),
  ]);

  const eData = await Promise.all((eSearch?.results || []).slice(0, Math.max(12, limit)).map((r) => r.data()));
  const rData = await Promise.all((rSearch?.results || []).slice(0, Math.max(10, limit)).map((r) => r.data()));

  const passages = [];
  for (const d of eData) {
    const m = d.meta || {};
    const epNum = m.ep ? Number(m.ep) : null;
    const nodeNum = m.node ? Number(m.node) : epNum;
    const subs = Array.isArray(d.sub_results) && d.sub_results.length > 0 ? d.sub_results : [{ anchor: null, excerpt: d.excerpt }];

    // Prefer a timestamped concept highlight if matched; otherwise episode overview
    const bestSub = subs.find((s) => /^c-\d+-/.test(s?.anchor?.id || "")) || subs[0];
    const aid = bestSub?.anchor?.id || "";
    const match = /^c-\d+-(\d+)-(\d+)-(.+)$/.exec(aid);
    const startSec = match ? Number(match[1]) : 0;
    const endSec = match ? Number(match[2]) : startSec + 60;
    const sp = match ? match[3] : "";
    if (speakerLow && sp && !sp.toLowerCase().includes(speakerLow)) continue;

    const excerptText = stripHtmlTags(bestSub?.excerpt || d.excerpt || m.cluster || "");
    passages.push({
      evidence_id: `${d.url}#${aid}`,
      episode_number: epNum,
      graph_node_id: nodeNum,
      episode_title: m.title || (epNum != null ? `Naruhodo #${epNum}` : "Naruhodo"),
      pub_date: m.year || "",
      speaker: sp,
      start_sec: startSec,
      end_sec: endSec,
      media_url: m.media || "",
      excerpt: excerptText.slice(0, 260),
      text: excerptText.slice(0, 260),
      provenance: "Busca nos metadados e notas do episódio",
      scores: {},
    });
    if (passages.length >= limit) break;
  }

  const references = [];
  for (const d of rData) {
    const m = d.meta || {};
    const epNum = m.ep ? Number(m.ep) : null;
    const nodeNum = m.node ? Number(m.node) : epNum;
    const subs = Array.isArray(d.sub_results) && d.sub_results.length > 0 ? d.sub_results : [{ anchor: null, excerpt: d.excerpt }];

    for (const sub of subs) {
      const aid = sub?.anchor?.id || "";
      if (!aid.startsWith("r-") && subs.length > 1) continue;
      const excerptText = stripHtmlTags(sub.excerpt || sub.title || d.excerpt || "");
      references.push({
        evidence_id: `${d.url}#${aid}`,
        episode_number: epNum,
        graph_node_id: nodeNum,
        episode_title: m.title || (epNum != null ? `Naruhodo #${epNum}` : "Naruhodo"),
        excerpt: excerptText.slice(0, 260),
        raw_note_text: excerptText.slice(0, 260),
        raw_text: excerptText.slice(0, 260),
        target_url: "",
        source_url: "",
        canonical_key: "",
        doi: "",
        uncertain: false,
        related_episodes_count: 1,
      });
      if (references.length >= limit) break;
    }
    if (references.length >= limit) break;
  }

  return {
    query: clean,
    mode: "static",
    fallback: "static",
    passages,
    references,
  };
}

export async function pagefindTrilha(query, maxClips = 6) {
  const res = await pagefindSearch(query, { limit: Math.max(18, maxClips * 3) });
  const seen = new Set();
  const chosen = [];
  for (const hit of res.passages || []) {
    const key = String(hit.episode_number ?? hit.evidence_id);
    if (seen.has(key)) continue;
    seen.add(key);
    chosen.push(hit);
    if (chosen.length >= maxClips) break;
  }

  chosen.sort(
    (a, b) =>
      (a.episode_number == null ? 1 : 0) - (b.episode_number == null ? 1 : 0) ||
      (a.episode_number || 0) - (b.episode_number || 0),
  );

  let totalDur = 0;
  const clips = chosen.map((hit, idx) => {
    const [clipStart, clipEnd] = computeClipBounds(hit.start_sec, hit.end_sec);
    const clipDur = Math.max(0, clipEnd - clipStart);
    totalDur += clipDur;
    return {
      step: idx + 1,
      stage: stageLabel(idx, chosen.length),
      file_id: hit.episode_number != null ? String(hit.episode_number) : "",
      episode_number: hit.episode_number,
      episode_title: hit.episode_title,
      graph_node_id: hit.graph_node_id,
      year: hit.pub_date ? Number(hit.pub_date) || null : null,
      speaker: hit.speaker,
      excerpt: hit.excerpt,
      clip_start_sec: clipStart,
      clip_end_sec: clipEnd,
      clip_duration_sec: clipDur,
      media_url: hit.media_url,
      provenance: "Trilha montada localmente",
    };
  });

  const readingList = (res.references || []).slice(0, 15).map((r) => ({
    canonical_key: r.canonical_key,
    display_text: r.excerpt,
    raw_note_text: r.raw_note_text,
    target_url: r.target_url,
    source_url: r.source_url,
    doi: r.doi,
    matched_query: true,
    episodes: r.episode_number != null ? [{ episode_number: r.episode_number, episode_title: r.episode_title }] : [],
  }));

  return {
    query: String(query || "").trim(),
    fallback: "static",
    clips,
    reading_list: readingList,
    total_clip_duration_sec: totalDur,
    episode_count: clips.length,
  };
}

/**
 * Option B Static-First API Router:
 * - Read-only endpoints hit static CDN JSON first (0 backend calls!).
 * - Preset searches & starter trails hit static JSON first (0 backend calls!).
 * - Custom /api/search & /api/trilha call the edge-cached semantic API and
 *   seamlessly fall back to in-browser Pagefind WASM if the API is unavailable.
 */
export async function smartApiFetch(path) {
  const url = new window.URL(path, window.location.origin);
  const pathname = url.pathname;
  const params = url.searchParams;

  // 1. Core read-only endpoints -> static JSON first
  const staticMap = {
    "/api/health": `${STATIC_API}/health.json`,
    "/api/stats/science": `${STATIC_API}/science.json`,
    "/api/stats/dynamics": `${STATIC_API}/dynamics.json`,
    "/api/lifelines": `${STATIC_API}/lifelines.json`,
    "/api/graph/layers": `${STATIC_API}/graph_layers.json`,
    // Versioned URL so browsers pick up catalog changes (fields, institutions) after a deploy.
    "/api/interviews": `${STATIC_API}/interviews.json?v=${encodeURIComponent(BUILD_ID)}`,
    "/api/interview-bridges": `${STATIC_API}/interview_bridges.json?v=${encodeURIComponent(BUILD_ID)}`,
  };
  if (staticMap[pathname]) {
    try {
      return await fetchCachedJson(staticMap[pathname]);
    } catch {
      return fetchLiveApi(path);
    }
  }

  // 2. Atlas (static base + optional query highlight)
  if (pathname === "/api/atlas") {
    const q = (params.get("q") || "").trim();
    try {
      const base = await fetchCachedJson(`${STATIC_API}/atlas.json`);
      if (!q) return base;
      const searchRes = await smartApiFetch(`/api/search?q=${encodeURIComponent(q)}&mode=hybrid&limit=25`);
      const fids = new Set();
      const nids = new Set();
      for (const hit of [...(searchRes.passages || []), ...(searchRes.references || [])]) {
        if (hit.episode_number != null) fids.add(String(hit.episode_number));
        if (hit.graph_node_id != null) nids.add(Number(hit.graph_node_id));
      }
      return {
        ...base,
        query: q,
        highlighted_file_ids: [...fids],
        highlighted_node_ids: [...nids],
      };
    } catch {
      return fetchLiveApi(path);
    }
  }

  // 3. Per-episode detail drawer -> static JSON first
  if (pathname.startsWith("/api/recording/")) {
    const fid = decodeURIComponent(pathname.slice("/api/recording/".length));
    try {
      return await fetchCachedJson(`${STATIC_API}/episodes/${encodeURIComponent(fid)}.json`);
    } catch {
      return fetchLiveApi(path);
    }
  }

  // 4. Reverse work lookup -> sharded static JSON first
  if (pathname === "/api/work") {
    const key = params.get("key") || "";
    if (key) {
      try {
        const shard = workShard(key);
        const bucket = await fetchCachedJson(`${STATIC_API}/works/${shard}.json`);
        if (bucket && bucket[key]) return bucket[key];
      } catch {
        // fallback to live API below
      }
    }
    return fetchLiveApi(path);
  }

  // 5. Search -> preset cache (0 API) -> edge-cached live semantic API -> Pagefind static fallback
  if (pathname === "/api/search") {
    const q = (params.get("q") || "").trim();
    const mode = params.get("mode") || "hybrid";
    const speaker = (params.get("speaker") || "").trim();
    const limit = Number(params.get("limit") || 10);
    const norm = normalizeQueryKey(q);

    if (norm && !speaker && mode === "hybrid") {
      try {
        const presets = await fetchCachedJson(`${STATIC_API}/preset_searches.json`);
        if (presets && presets[norm]) {
          const hit = presets[norm];
          return {
            ...hit,
            passages: (hit.passages || []).slice(0, limit),
            references: (hit.references || []).slice(0, limit),
          };
        }
      } catch {
        // ignore missing presets
      }
    }

    const memKey = `search:${norm}:${mode}:${speaker}:${limit}`;
    if (jsonCache.has(memKey)) return jsonCache.get(memKey);

    try {
      const live = await fetchLiveApi(path, 6500);
      jsonCache.set(memKey, live);
      return live;
    } catch {
      const staticRes = await pagefindSearch(q, { speaker, limit });
      jsonCache.set(memKey, staticRes);
      return staticRes;
    }
  }

  // 5b. On-demand AI synthesis/rerank -> live API only (45s timeout + memory cache)
  if (pathname === "/api/search/ai") {
    const q = normalizeQueryKey(params.get("q") || "");
    const sp = (params.get("speaker") || "").trim().toLowerCase();
    const memKey = `ai:${q}:${sp}`;
    if (jsonCache.has(memKey)) return jsonCache.get(memKey);
    const live = await fetchLiveApi(path, 45000);
    if (live?.available) jsonCache.set(memKey, live);
    return live;
  }

  // 6. Study trail -> preset cache (0 API) -> edge-cached live semantic API -> Pagefind static fallback
  if (pathname === "/api/trilha") {
    const q = (params.get("q") || "").trim();
    const maxClips = Number(params.get("max_clips") || 6);
    const norm = normalizeQueryKey(q);

    if (norm && maxClips === 6) {
      try {
        const presets = await fetchCachedJson(`${STATIC_API}/preset_trilhas.json`);
        if (presets && presets[norm]) return presets[norm];
      } catch {
        // ignore missing presets
      }
    }

    const memKey = `trilha:${norm}:${maxClips}`;
    if (jsonCache.has(memKey)) return jsonCache.get(memKey);

    try {
      const live = await fetchLiveApi(path, 8000);
      jsonCache.set(memKey, live);
      return live;
    } catch {
      const staticRes = await pagefindTrilha(q, maxClips);
      jsonCache.set(memKey, staticRes);
      return staticRes;
    }
  }

  // Any other route -> live API
  return fetchLiveApi(path);
}
