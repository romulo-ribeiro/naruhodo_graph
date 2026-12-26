import { BASE, escapeHtml } from "./utils.js";

const DEFAULT_SHOW_COVER =
  "https://image.simplecastcdn.com/images/35e2db64-2d2f-4a5b-8291-d6b12131fb3d/076e15b7-8541-4754-9e2d-952bbd93ff83/300x300/screenshot-2023-06-27-at-09-10-18-overview-simplecast-dashboard.jpg?aid=rss_feed";

let _coversMap = {};
let _showCover = DEFAULT_SHOW_COVER;
let _loaded = false;
let _promise = null;
let _preloadPromise = null;
const _listeners = new Set();
const COVER_IMG_CACHE = new Map();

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

function makeCircleSprite(img, size = 64) {
  try {
    const canvas = document.createElement("canvas");
    canvas.width = size;
    canvas.height = size;
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;
    const iw = img.naturalWidth || img.width;
    const ih = img.naturalHeight || img.height;
    if (!iw || !ih) return null;
    ctx.beginPath();
    ctx.arc(size / 2, size / 2, size / 2, 0, Math.PI * 2);
    ctx.closePath();
    ctx.clip();
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = "high";
    const side = Math.min(iw, ih);
    const sx = (iw - side) / 2;
    const sy = (ih - side) / 2;
    ctx.drawImage(img, sx, sy, side, side, 0, 0, size, size);
    return canvas;
  } catch {
    return null;
  }
}

let _pendingQueue = null;
let _queuedSet = new Set();
let _priorityIds = [];

function notifyListeners(set) {
  for (const fn of set) {
    try {
      fn();
    } catch {
      // ignore listener errors
    }
  }
  set.clear();
}

function loadCoverUrlIntoCache(url, onLoaded, onDone) {
  if (!url) return null;
  const existing = COVER_IMG_CACHE.get(url);
  if (existing) {
    if (existing.status === "ready") return existing;
    if (existing.status === "loading") {
      if (onLoaded) existing.listeners.add(onLoaded);
      if (onDone) existing.doneListeners.add(onDone);
    }
    return null;
  }

  const img = new window.Image();
  img.decoding = "async";
  img.referrerPolicy = "no-referrer";
  const entry = {
    status: "loading",
    img,
    sprite: null,
    retries: 0,
    listeners: new Set(onLoaded ? [onLoaded] : []),
    doneListeners: new Set(onDone ? [onDone] : []),
  };
  COVER_IMG_CACHE.set(url, entry);

  img.onload = () => {
    entry.status = "ready";
    entry.sprite = makeCircleSprite(img, 64);
    notifyListeners(entry.listeners);
    notifyListeners(entry.doneListeners);
  };
  img.onerror = () => {
    if (entry.retries < 1) {
      entry.retries += 1;
      window.setTimeout(() => {
        if (entry.status !== "loading") return;
        img.src = url;
      }, 700);
      return;
    }
    entry.status = "error";
    entry.listeners.clear();
    notifyListeners(entry.doneListeners);
  };
  img.src = url;
  return null;
}

export function getReadyCoverAsset(epOrFileId) {
  const url = getCoverUrl(epOrFileId);
  if (!url) return null;
  const entry = COVER_IMG_CACHE.get(url);
  return entry?.status === "ready" ? { img: entry.img, sprite: entry.sprite } : null;
}

export function requestCoverAsset(epOrFileId, onLoaded) {
  const url = getCoverUrl(epOrFileId);
  const entry = loadCoverUrlIntoCache(url, onLoaded);
  return entry ? { img: entry.img, sprite: entry.sprite } : null;
}

export function requestCoverImage(epOrFileId, onLoaded) {
  const url = getCoverUrl(epOrFileId);
  const entry = loadCoverUrlIntoCache(url, onLoaded);
  return entry ? entry.img : null;
}

export function prioritizeCovers(epIds = []) {
  if (!Array.isArray(epIds) || epIds.length === 0) return;
  _priorityIds = epIds.map((id) => String(id));
  if (!_pendingQueue) return;

  const priorityUrls = [];
  const seen = new Set();
  for (const id of _priorityIds) {
    const url = getCoverUrl(id);
    if (!url || seen.has(url)) continue;
    const entry = COVER_IMG_CACHE.get(url);
    if (entry && (entry.status === "ready" || entry.status === "error")) continue;
    if (_queuedSet.has(url)) {
      seen.add(url);
      priorityUrls.push(url);
    }
  }
  if (priorityUrls.length === 0) return;
  const rest = _pendingQueue.filter((u) => !seen.has(u));
  _pendingQueue = [...priorityUrls, ...rest];
}

export function preloadAllCovers({ concurrency = 10, priorityIds = [], onBatchProgress } = {}) {
  if (priorityIds.length > 0) prioritizeCovers(priorityIds);
  if (_preloadPromise) return _preloadPromise;

  _preloadPromise = loadCovers().then(() => {
    const ordered = [];
    const seen = new Set();
    const pushUrl = (u) => {
      if (u && !seen.has(u)) {
        seen.add(u);
        ordered.push(u);
      }
    };
    for (const id of _priorityIds) pushUrl(getCoverUrl(id));
    pushUrl(getShowCoverUrl());
    for (const u of Object.values(_coversMap)) pushUrl(u);
    if (ordered.length === 0) return;

    _pendingQueue = ordered;
    _queuedSet = seen;
    let completed = 0;
    const workerCount = Math.max(1, Math.min(concurrency, ordered.length));

    const notify = () => {
      if (typeof onBatchProgress !== "function") return;
      try {
        onBatchProgress();
      } catch {
        // ignore callback errors
      }
    };

    const loadOne = (url) =>
      new Promise((resolve) => {
        const existing = COVER_IMG_CACHE.get(url);
        if (existing && (existing.status === "ready" || existing.status === "error")) {
          resolve();
          return;
        }
        loadCoverUrlIntoCache(url, null, resolve);
        const entry = COVER_IMG_CACHE.get(url);
        if (!entry || entry.status !== "loading") {
          resolve();
        }
      });

    const runWorker = async () => {
      while (_pendingQueue && _pendingQueue.length > 0) {
        const url = _pendingQueue.shift();
        _queuedSet.delete(url);
        if (!url) continue;
        await loadOne(url);
        completed += 1;
        if (completed % 12 === 0) notify();
      }
    };

    return Promise.all(Array.from({ length: workerCount }, () => runWorker())).then(() => {
      notify();
    });
  });

  return _preloadPromise;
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
