import { BASE, escapeHtml } from "./utils.js";

const DEFAULT_SHOW_COVER =
  "https://image.simplecastcdn.com/images/35e2db64-2d2f-4a5b-8291-d6b12131fb3d/076e15b7-8541-4754-9e2d-952bbd93ff83/300x300/screenshot-2023-06-27-at-09-10-18-overview-simplecast-dashboard.jpg?aid=rss_feed";

let _coversMap = {};
let _showCover = DEFAULT_SHOW_COVER;
let _loaded = false;
let _promise = null;
const _listeners = new Set();

function normalizeKey(epOrFileId) {
  if (epOrFileId === null || epOrFileId === undefined) return "";
  const raw = String(epOrFileId).trim().toLowerCase();
  if (!raw) return "";
  if (raw.startsWith("extra")) return raw;
  const digits = raw.replace(/^#/, "").replace(/^0+/, "");
  return digits || raw;
}

export function loadCovers() {
  if (_loaded) return Promise.resolve({ show: _showCover, by_ep: _coversMap });
  if (_promise) return _promise;

  _promise = fetch(`${BASE}static-api/covers.json`)
    .then((r) => (r.ok ? r.json() : null))
    .then((data) => {
      if (data && typeof data === "object") {
        if (data.show) _showCover = data.show;
        if (data.by_ep && typeof data.by_ep === "object") {
          _coversMap = data.by_ep;
        }
      }
      _loaded = true;
      for (const cb of _listeners) {
        try {
          cb();
        } catch {
          // ignore listener errors
        }
      }
      return { show: _showCover, by_ep: _coversMap };
    })
    .catch(() => {
      _loaded = true;
      return { show: _showCover, by_ep: _coversMap };
    });

  return _promise;
}

export function onCoversReady(cb) {
  if (_loaded) {
    cb();
    return () => {};
  }
  _listeners.add(cb);
  return () => _listeners.delete(cb);
}

export function getShowCoverUrl() {
  return _showCover || DEFAULT_SHOW_COVER;
}

export function getCoverUrl(epOrFileId) {
  const key = normalizeKey(epOrFileId);
  if (!key) return "";
  return _coversMap[key] || "";
}

const SIZE_PX = {
  xs: 36,
  sm: 52,
  md: 68,
  lg: 84,
  strip: 112,
};

export function coverImgHtml(epOrFileId, title = "", size = "md", extraClass = "") {
  const url = getCoverUrl(epOrFileId);
  if (!url) return "";
  const px = SIZE_PX[size] || 68;
  const label = title ? `Capa: ${title}` : `Capa do Naruhodo #${epOrFileId}`;
  const cls = `ep-cover ep-cover-${size}${extraClass ? ` ${extraClass}` : ""}`;
  return `<img class="${cls}" src="${escapeHtml(url)}" alt="${escapeHtml(label)}" width="${px}" height="${px}" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.hidden=true">`;
}

export function coverImgEl(epOrFileId, title = "", size = "md") {
  const url = getCoverUrl(epOrFileId);
  if (!url) return null;
  const px = SIZE_PX[size] || 68;
  const img = document.createElement("img");
  img.className = `ep-cover ep-cover-${size}`;
  img.src = url;
  img.alt = title ? `Capa: ${title}` : `Capa do Naruhodo #${epOrFileId}`;
  img.width = px;
  img.height = px;
  img.loading = "lazy";
  img.decoding = "async";
  img.referrerPolicy = "no-referrer";
  img.addEventListener("error", () => {
    img.hidden = true;
  });
  return img;
}
