"""FastAPI backend for Naruhodo Research Studio (search, audited graph, atlas, science & study paths)."""

from __future__ import annotations

from collections import OrderedDict
from contextlib import asynccontextmanager
import csv
import json
import os
from pathlib import Path
import re
import threading
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from indexer.catalog import (
    direct_media_url,
    is_interview_title,
    load_graph_nodes,
    resolve_graph_node_id,
)
from search.ai_search import OpenRouterSearchAdvisor
from search.engine import SearchEngine, default_db_path
from search.security import AntiScraperGuard, is_low_signal_harvest_query


ROOT_DIR = Path(__file__).resolve().parent.parent
YEAR_RE = re.compile(r"\b(20\d{2})\b")


def _extract_year(pub_date: str | None) -> int | None:
    if not pub_date:
        return None
    m = YEAR_RE.search(str(pub_date))
    return int(m.group(1)) if m else None


def _resolve_default_db(data_dir: Path) -> Path:
    env_db = os.environ.get("NARUHODO_DB")
    if env_db:
        return Path(env_db)
    return default_db_path(data_dir)


class DataStore:
    """Mtime-cached reader for all static/generated JSON and CSV layers."""

    def __init__(self, data_dir: Path, public_data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.public_data_dir = Path(public_data_dir)
        self._json_cache: dict[Path, tuple[float, Any]] = {}
        self._catalog_mtime: float | None = None
        self._catalog_rows: list[dict] = []
        self._catalog_by_file_id: dict[str, dict] = {}
        self._catalog_by_number: dict[int, dict] = {}
        self._catalog_by_guid: dict[str, dict] = {}

    def load_json(self, filename: str) -> Any | None:
        path = self.data_dir / filename
        if not path.is_file():
            self._json_cache.pop(path, None)
            return None
        mtime = path.stat().st_mtime
        cached = self._json_cache.get(path)
        if cached is not None and cached[0] == mtime:
            return cached[1]
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None
        self._json_cache[path] = (mtime, data)
        return data

    def has_file(self, filename: str) -> bool:
        return (self.data_dir / filename).is_file()

    def _ensure_catalog(self) -> None:
        path = self.data_dir / "catalog_full.json"
        if not path.is_file():
            self._catalog_mtime = None
            self._catalog_rows = []
            self._catalog_by_file_id = {}
            self._catalog_by_number = {}
            self._catalog_by_guid = {}
            return
        mtime = path.stat().st_mtime
        if self._catalog_mtime == mtime:
            return
        try:
            rows = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            rows = []
        self._catalog_rows = rows if isinstance(rows, list) else []
        self._catalog_by_file_id = {}
        self._catalog_by_number = {}
        self._catalog_by_guid = {}
        for row in self._catalog_rows:
            fid = str(row.get("file_id") or "").strip()
            if fid:
                self._catalog_by_file_id[fid] = row
            num = row.get("number")
            if isinstance(num, int):
                self._catalog_by_number[num] = row
            guid = str(row.get("guid") or "").strip()
            if guid:
                self._catalog_by_guid[guid] = row
        self._catalog_mtime = mtime

    def catalog_rows(self) -> list[dict]:
        self._ensure_catalog()
        return self._catalog_rows

    def lookup_catalog(self, file_id: str | int | None) -> dict | None:
        if file_id is None:
            return None
        self._ensure_catalog()
        key = str(file_id).strip()
        if key in self._catalog_by_file_id:
            return self._catalog_by_file_id[key]
        if key.isdigit():
            return self._catalog_by_number.get(int(key))
        return None

    def media_url_for(self, file_id: str | int | None) -> str:
        entry = self.lookup_catalog(file_id)
        if not entry:
            return ""
        return direct_media_url(str(entry.get("enclosure") or ""))

    def title_for(self, file_id: str | int | None) -> str:
        entry = self.lookup_catalog(file_id)
        if not entry:
            return ""
        return str(entry.get("title") or "")

    def load_nodes_csv(self) -> tuple[dict[int, Any], dict[str, int]]:
        nodes_csv = self.public_data_dir / "nodes.csv"
        if not nodes_csv.is_file():
            return {}, {}
        return load_graph_nodes(nodes_csv)

    def load_edges_csv(self) -> list[tuple[int, int]]:
        edges_csv = self.public_data_dir / "edges.csv"
        if not edges_csv.is_file():
            return []
        edges: list[tuple[int, int]] = []
        with edges_csv.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                src = (row.get("ep") or "").strip()
                tgt = (row.get("referencia") or "").strip()
                if src.isdigit() and tgt.isdigit():
                    edges.append((int(src), int(tgt)))
        return edges

    def load_related_episodes(self) -> tuple[str | None, list[dict]]:
        full = self.load_json("related_episodes_full.json")
        if full is not None:
            raw_list = full.get("edges") if isinstance(full, dict) else full
            if raw_list is None and isinstance(full, dict):
                raw_list = full.get("uncited_related_top") or []
            return "full", self._normalize_semantic_bridges(raw_list or [])

        pilot = self.load_json("related_episodes_pilot.json")
        if pilot is not None:
            raw_list = (
                pilot.get("uncited_related_top")
                or pilot.get("edges")
                or []
                if isinstance(pilot, dict)
                else pilot
            )
            return "pilot", self._normalize_semantic_bridges(raw_list or [])

        return None, []

    def _normalize_semantic_bridges(self, raw_edges: list[dict]) -> list[dict]:
        normalized: list[dict] = []
        for item in raw_edges:
            if not isinstance(item, dict):
                continue
            src = item.get("source_node")
            if src is None:
                src = item.get("node_a") if item.get("node_a") is not None else item.get("ep_a")
            tgt = item.get("target_node")
            if tgt is None:
                tgt = item.get("node_b") if item.get("node_b") is not None else item.get("ep_b")
            if src is None or tgt is None:
                continue
            ep_a = item.get("ep_a") if item.get("ep_a") is not None else src
            ep_b = item.get("ep_b") if item.get("ep_b") is not None else tgt
            media_a = direct_media_url(str(item.get("media_url_a") or "")) or self.media_url_for(ep_a)
            media_b = direct_media_url(str(item.get("media_url_b") or "")) or self.media_url_for(ep_b)

            bridges_out: list[dict] = []
            for br in item.get("bridges") or []:
                pa = dict(br.get("passage_a") or {})
                pb = dict(br.get("passage_b") or {})
                if pa and not pa.get("media_url"):
                    pa["media_url"] = media_a
                elif pa.get("media_url"):
                    pa["media_url"] = direct_media_url(pa["media_url"])
                if pb and not pb.get("media_url"):
                    pb["media_url"] = media_b
                elif pb.get("media_url"):
                    pb["media_url"] = direct_media_url(pb["media_url"])
                bridges_out.append({
                    "cosine_sim": br.get("cosine_sim"),
                    "passage_a": pa,
                    "passage_b": pb,
                })

            normalized.append({
                "source_node": int(src),
                "target_node": int(tgt),
                "ep_a": ep_a,
                "ep_b": ep_b,
                "title_a": item.get("title_a") or self.title_for(ep_a) or f"Naruhodo #{ep_a}",
                "title_b": item.get("title_b") or self.title_for(ep_b) or f"Naruhodo #{ep_b}",
                "media_url_a": media_a,
                "media_url_b": media_b,
                "combined_score": item.get("combined_score"),
                "has_citation_edge": bool(item.get("has_citation_edge", False)),
                "bridges": bridges_out,
            })
        return normalized

    def load_works_metadata(self) -> dict[str, dict]:
        payload = self.load_json("works_metadata.json")
        if isinstance(payload, dict) and isinstance(payload.get("works"), dict):
            return payload["works"]
        return {}


def _compute_clip_bounds(
    start_sec: float | None,
    end_sec: float | None,
    duration_sec: float | None,
) -> tuple[float, float]:
    """Compute a 2-3 min (120-180s) study clip window around a retrieved passage."""
    p_start = max(0.0, float(start_sec or 0.0))
    p_end = max(p_start + 15.0, float(end_sec or (p_start + 60.0)))
    span = p_end - p_start

    if span < 120.0:
        lead = min(15.0, p_start)
        clip_start = max(0.0, p_start - lead)
        clip_end = clip_start + 150.0
    elif span > 180.0:
        clip_start = p_start
        clip_end = p_start + 180.0
    else:
        clip_start = max(0.0, p_start - 10.0)
        clip_end = min(clip_start + 180.0, p_end + 20.0)

    if duration_sec and duration_sec > 0:
        clip_end = min(float(duration_sec), clip_end)
        if clip_end <= clip_start:
            clip_end = float(duration_sec)

    return round(clip_start, 1), round(clip_end, 1)


def _stage_label(index: int, total: int) -> str:
    if total <= 1 or index == 0:
        return "Fundamento"
    if index == total - 1:
        return "Síntese"
    if index < max(2, total // 2):
        return "Desenvolvimento"
    return "Aprofundamento"


def create_app(
    engine: SearchEngine | None = None,
    data_dir: Path | None = None,
    public_data_dir: Path | None = None,
    ai_advisor: OpenRouterSearchAdvisor | None = None,
    security_guard: AntiScraperGuard | None = None,
    *,
    public_mode: bool | None = None,
    cors_origins: list[str] | None = None,
) -> FastAPI:
    resolved_data_dir = Path(data_dir) if data_dir is not None else (ROOT_DIR / "data")
    resolved_public_data_dir = (
        Path(public_data_dir) if public_data_dir is not None else (ROOT_DIR / "public" / "data")
    )
    is_public = (
        os.environ.get("NARUHODO_PUBLIC_MODE", "0") == "1"
        if public_mode is None
        else bool(public_mode)
    )
    env_cors_raw = (os.environ.get("NARUHODO_CORS_ORIGINS") or "").strip()
    cors_explicitly_set = cors_origins is not None or bool(env_cors_raw)
    if cors_origins is not None:
        resolved_cors_origins = [o.strip() for o in cors_origins if o.strip()]
    elif env_cors_raw:
        resolved_cors_origins = [o.strip() for o in env_cors_raw.split(",") if o.strip()]
    elif is_public:
        resolved_cors_origins = ["https://naruhodo-10-anos.pages.dev"]
    else:
        resolved_cors_origins = ["*"]

    if engine is not None:
        search_engine = engine
    else:
        search_engine = SearchEngine(
            _resolve_default_db(resolved_data_dir),
            speaker_map_path=resolved_data_dir / "speaker_map.json",
        )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        search_engine.warmup()
        yield

    app = FastAPI(
        title="Naruhodo Research Studio API",
        version="0.2.0",
        lifespan=lifespan,
        docs_url=None if is_public else "/docs",
        redoc_url=None if is_public else "/redoc",
        openapi_url=None if is_public else "/openapi.json",
    )

    public_allowed_paths = {"/api/health", "/api/search", "/api/search/ai", "/api/trilha"}

    # Register HTTP middleware BEFORE CORSMiddleware so CORSMiddleware wraps it outermost
    # and attaches CORS headers even on 404/429/403 responses.
    @app.middleware("http")
    async def add_cdn_cache_headers(request: Request, call_next):
        path = request.url.path
        if is_public and request.method != "OPTIONS" and path not in public_allowed_paths:
            response = JSONResponse({"detail": "Not found"}, status_code=404)
        else:
            response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if request.method == "GET" and response.status_code == 200:
            if path.startswith("/naruhodo_graph/static-api/") or path.startswith("/naruhodo_graph/pagefind/"):
                response.headers.setdefault(
                    "Cache-Control",
                    "public, max-age=86400, s-maxage=604800, stale-while-revalidate=86400",
                )
            elif path in ("/api/search", "/api/search/ai", "/api/trilha", "/api/atlas"):
                response.headers.setdefault(
                    "Cache-Control",
                    "public, max-age=3600, s-maxage=604800, stale-while-revalidate=86400",
                )
            elif path.startswith("/api/"):
                response.headers.setdefault(
                    "Cache-Control",
                    "public, max-age=86400, s-maxage=604800, stale-while-revalidate=86400",
                )
        return response

    if is_public:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=resolved_cors_origins,
            allow_origin_regex=(
                None
                if cors_explicitly_set
                else r"^https://([a-z0-9-]+\.)?naruhodo-10-anos\.pages\.dev$"
            ),
            allow_methods=["GET", "OPTIONS"],
            allow_headers=["Accept", "Content-Type"],
            allow_private_network=False,
        )
    else:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=resolved_cors_origins,
            allow_methods=["GET"],
            allow_headers=["*"],
            allow_private_network=True,
        )

    search_lru: OrderedDict[tuple, dict] = OrderedDict()
    trilha_lru: OrderedDict[tuple, dict] = OrderedDict()
    atlas_q_lru: OrderedDict[str, tuple[list[str], list[int]]] = OrderedDict()
    max_lru_entries = 512
    max_atlas_lru_entries = 256
    max_concurrent_searches = max(1, int(os.environ.get("NARUHODO_MAX_CONCURRENT_SEARCHES", "4")))
    search_sem = threading.BoundedSemaphore(value=max_concurrent_searches)

    def _run_search(*args: Any, **kwargs: Any) -> dict:
        if not search_sem.acquire(timeout=5.0):
            raise HTTPException(
                status_code=503,
                detail="Servidor temporariamente ocupado. Tente novamente em alguns segundos.",
            )
        try:
            return search_engine.search(*args, **kwargs)
        finally:
            search_sem.release()

    # Multi-window anti-scraping shield & per-IP transcript extraction budget
    guard = security_guard if security_guard is not None else AntiScraperGuard()
    advisor = (
        ai_advisor
        if ai_advisor is not None
        else OpenRouterSearchAdvisor(resolved_data_dir / "ai_search_cache.db")
    )

    def _clip_excerpt(text: str | None, max_chars: int = 240) -> str:
        s = str(text or "").strip()
        if len(s) <= max_chars:
            return s
        return s[: max_chars - 1].rstrip() + "…"

    def _lru_get(cache: OrderedDict, key: tuple) -> dict | None:
        val = cache.get(key)
        if val is not None:
            cache.move_to_end(key)
        return val

    def _lru_put(cache: OrderedDict, key: tuple, val: dict) -> None:
        cache[key] = val
        cache.move_to_end(key)
        while len(cache) > max_lru_entries:
            cache.popitem(last=False)

    store = DataStore(resolved_data_dir, resolved_public_data_dir)

    def _enrich_reference(ref: dict, works_map: dict[str, dict]) -> dict:
        out = dict(ref)
        ckey = out.get("canonical_key")
        if ckey and ckey in works_map:
            meta = works_map[ckey]
            out["work_metadata"] = {
                "title": meta.get("title"),
                "publication_year": meta.get("publication_year"),
                "journal": meta.get("journal"),
                "authors": meta.get("authors") or [],
                "disciplines": meta.get("disciplines") or [],
                "cited_by_count": meta.get("cited_by_count"),
                "is_oa": meta.get("is_oa"),
                "evidence_tier": meta.get("evidence_tier"),
                "openalex_id": meta.get("openalex_id"),
                "match_method": meta.get("match_method"),
            }
        return out

    @app.get("/api/health")
    def health() -> dict:
        base = search_engine.health()
        has_related_full = store.has_file("related_episodes_full.json")
        has_related_pilot = store.has_file("related_episodes_pilot.json")
        db_name = search_engine.db_path.name
        db_tier = "full" if db_name == "naruhodo_full.db" else ("pilot" if db_name == "naruhodo.db" else "custom")

        layers = {
            "speaker_map": store.has_file("speaker_map.json"),
            "citations_audited": store.has_file("citations_audited.json"),
            "cocitations": store.has_file("cocitations.json"),
            "works_metadata": store.has_file("works_metadata.json"),
            "science_stats": store.has_file("science_stats.json"),
            "lifelines": store.has_file("concept_lifelines.json"),
            "dynamics": store.has_file("speaker_dynamics.json"),
            "atlas": store.has_file("atlas_episodes.json"),
            "topics_over_time": store.has_file("topics_over_time.json"),
            "related_episodes": has_related_full or has_related_pilot,
            "interviews": store.has_file("interviews.json"),
            "interview_bridges": store.has_file("interview_bridges.json"),
        }
        return {
            **base,
            "db": search_engine.db_path.name,
            "db_tier": db_tier,
            "ai_search_enabled": bool(advisor.api_key),
            "layers": layers,
            "layer_sources": {
                "citations": "audited" if layers["citations_audited"] else "edges_csv",
                "related_episodes": "full" if has_related_full else ("pilot" if has_related_pilot else None),
            },
        }

    @app.get("/api/search")
    def search(
        request: Request,
        q: str = Query(default="", max_length=200, description="Portuguese search query"),
        mode: str = Query(default="hybrid", pattern="^(hybrid|lexical|vector)$"),
        speaker: str | None = Query(default=None, max_length=80, description="Optional case-insensitive speaker substring filter"),
        limit: int = Query(default=10, ge=1, le=10),
    ) -> dict:
        if not search_engine.db_path.is_file():
            raise HTTPException(status_code=503, detail="Search index not built yet.")
        guard.check_search_request(request)
        clean_q = (q or "").strip()
        if not clean_q or is_low_signal_harvest_query(clean_q):
            return {
                "query": clean_q,
                "mode": mode,
                "speaker": (speaker or "").strip() or None,
                "passages": [],
                "references": [],
            }
        norm_q = " ".join(clean_q.lower().split())
        norm_sp = (speaker or "").strip().lower()
        cache_key = (norm_q, mode, norm_sp, limit)
        cached = _lru_get(search_lru, cache_key)
        if cached is not None:
            gated = guard.filter_and_record_passages(request, cached.get("passages") or [])
            return {**cached, "passages": gated}

        result = _run_search(clean_q, mode=mode, limit=limit, speaker=speaker)
        if result.get("passages"):
            clipped_passages = []
            for p in result["passages"]:
                item = {**p, "excerpt": _clip_excerpt(p.get("excerpt"), 240)}
                if item.get("other_moments"):
                    item["other_moments"] = [
                        {**m, "excerpt": _clip_excerpt(m.get("excerpt"), 110)}
                        for m in item["other_moments"][:3]
                    ]
                clipped_passages.append(item)
            result["passages"] = clipped_passages
        works_map = store.load_works_metadata()
        if works_map and result.get("references"):
            result["references"] = [_enrich_reference(r, works_map) for r in result["references"]]
        _lru_put(search_lru, cache_key, result)
        gated = guard.filter_and_record_passages(request, result.get("passages") or [])
        return {**result, "passages": gated}

    @app.get("/api/search/ai")
    def search_ai(
        request: Request,
        q: str = Query(default="", max_length=200, description="Portuguese search query for on-demand AI synthesis"),
        speaker: str | None = Query(default=None, max_length=80, description="Optional speaker filter"),
    ) -> dict:
        if not search_engine.db_path.is_file():
            raise HTTPException(status_code=503, detail="Search index not built yet.")
        clean_q = (q or "").strip()
        if not clean_q or is_low_signal_harvest_query(clean_q):
            return {
                "available": False,
                "reason": "invalid_query",
                "message": "Digite uma pergunta ou termo mais específico para resumir com IA.",
                "cached": False,
            }

        cached = advisor.get_cached(clean_q, speaker)
        if cached is not None:
            guard.check_ai_request(request, is_cached=True)
            return {**cached, "cached": True}

        guard.check_ai_request(request, is_cached=False)
        res = _run_search(clean_q, mode="hybrid", limit=8, speaker=speaker)
        passages = res.get("passages") or []
        if not passages:
            return {
                "available": False,
                "reason": "no_candidates",
                "message": "Nenhum trecho encontrado para esta consulta.",
                "cached": False,
            }

        ai_out = advisor.analyze(clean_q, passages, speaker=speaker)
        if ai_out.get("available") and not ai_out.get("cached"):
            guard.record_uncached_ai_call()
        return ai_out

    @app.get("/api/work")
    def work(key: str = Query(..., min_length=1, description="Canonical work key (doi:, pmid:, url:, etc.)")) -> dict:
        works_map = store.load_works_metadata()
        meta = works_map.get(key)
        if not search_engine.db_path.is_file() and meta is None:
            raise HTTPException(status_code=503, detail="Search index not built yet.")

        res = search_engine.lookup_work(key) if search_engine.db_path.is_file() else {"canonical_key": key, "episodes": []}
        nodes_by_id, nodes_by_norm = store.load_nodes_csv()

        # If pilot DB doesn't contain all episodes citing this work, fill from works_metadata.json
        seen_eps = {ep.get("episode_number") for ep in res["episodes"] if ep.get("episode_number") is not None}
        if meta and isinstance(meta.get("episodes"), list):
            for fid in meta["episodes"]:
                cat = store.lookup_catalog(fid)
                ep_num = cat.get("number") if cat else (int(fid) if str(fid).isdigit() else None)
                if ep_num is not None and ep_num in seen_eps:
                    continue
                title = (cat.get("title") if cat else None) or f"Naruhodo #{fid}"
                gnode = resolve_graph_node_id(ep_num, title, nodes_by_id, nodes_by_norm)
                res["episodes"].append({
                    "evidence_id": None,
                    "display_text": meta.get("title") or key,
                    "raw_note_text": meta.get("title") or key,
                    "source_url": None,
                    "target_url": meta.get("openalex_id"),
                    "doi": key.replace("doi:", "") if key.startswith("doi:") else None,
                    "uncertain": False,
                    "file_id": str(fid),
                    "episode_number": ep_num,
                    "episode_title": title,
                    "graph_node_id": gnode,
                    "pub_date": cat.get("pub_date") if cat else None,
                })
                if ep_num is not None:
                    seen_eps.add(ep_num)

        res["episodes"].sort(key=lambda e: (e.get("episode_number") is None, e.get("episode_number") or 0))
        res["metadata"] = meta
        res["metadata_available"] = meta is not None
        return res

    @app.get("/api/recording/{file_id}")
    def recording_detail(file_id: str) -> dict:
        fid = file_id.strip()
        cat = store.lookup_catalog(fid)
        nodes_by_id, nodes_by_norm = store.load_nodes_csv()

        ep_num: int | None = None
        if cat is not None:
            ep_num = cat.get("number")
            fid = str(cat.get("file_id") or fid)
        elif fid.isdigit():
            ep_num = int(fid)

        db_bundle = search_engine.get_recording_bundle(
            episode_number=ep_num,
            guid=cat.get("guid") if cat else None,
            graph_node_id=ep_num if (cat is None and ep_num in nodes_by_id) else None,
        )

        node_obj = nodes_by_id.get(ep_num) if ep_num is not None else None
        if cat is None and db_bundle is None and node_obj is None:
            raise HTTPException(status_code=404, detail=f"Recording '{file_id}' not found.")

        title = (
            (cat.get("title") if cat else None)
            or (db_bundle.get("title") if db_bundle else None)
            or (f"Naruhodo #{node_obj.node_id} - {node_obj.title}" if node_obj else f"Episódio {fid}")
        )
        if ep_num is None and db_bundle is not None:
            ep_num = db_bundle.get("episode_number")
        graph_node_id = (
            (db_bundle.get("graph_node_id") if db_bundle else None)
            or resolve_graph_node_id(ep_num, title, nodes_by_id, nodes_by_norm)
            or (node_obj.node_id if node_obj else None)
        )
        if graph_node_id in nodes_by_id:
            node_obj = nodes_by_id[graph_node_id]

        raw_enclosure = (
            (cat.get("enclosure") if cat else None)
            or (db_bundle.get("raw_enclosure_url") if db_bundle else None)
            or ""
        )
        media_url = direct_media_url(raw_enclosure)

        # Speakers from Track A speaker_map.json
        speaker_map_doc = store.load_json("speaker_map.json") or {}
        speaker_info = (speaker_map_doc.get("episodes") or {}).get(fid)

        # Dynamics + rhythm strip from Track C speaker_dynamics.json
        dynamics_doc = store.load_json("speaker_dynamics.json") or {}
        episode_dynamics = (dynamics_doc.get("episodes") or {}).get(fid)

        # Audited citations (or fallback edges.csv)
        citations_outgoing: list[dict] = []
        citations_incoming: list[dict] = []
        audited_doc = store.load_json("citations_audited.json")
        if audited_doc and isinstance(audited_doc.get("edges"), list):
            for edge in audited_doc["edges"]:
                src_n = edge.get("source_node")
                tgt_n = edge.get("target_node")
                src_rec = str(edge.get("source_recording") or src_n or "")
                matches_out = (graph_node_id is not None and src_n == graph_node_id) or (src_rec == fid)
                matches_in = graph_node_id is not None and tgt_n == graph_node_id
                if not (matches_out or matches_in):
                    continue
                audio_ev = []
                for ae in edge.get("audio_evidence") or []:
                    ae_fid = str(ae.get("file_id") or src_rec)
                    ae_media = direct_media_url(str(ae.get("media_url") or "")) or store.media_url_for(ae_fid)
                    audio_ev.append({**ae, "media_url": ae_media})
                enriched_edge = {
                    **edge,
                    "source_title": store.title_for(src_n) or (nodes_by_id[src_n].title if src_n in nodes_by_id else f"#{src_n}"),
                    "target_title": store.title_for(tgt_n) or (nodes_by_id[tgt_n].title if tgt_n in nodes_by_id else f"#{tgt_n}"),
                    "audio_evidence": audio_ev,
                }
                if matches_out:
                    citations_outgoing.append(enriched_edge)
                if matches_in:
                    citations_incoming.append(enriched_edge)
        elif graph_node_id is not None:
            for src_n, tgt_n in store.load_edges_csv():
                if src_n == graph_node_id:
                    citations_outgoing.append({
                        "source_node": src_n,
                        "target_node": tgt_n,
                        "source_recording": str(src_n),
                        "status": "edges_csv_only",
                        "in_edges_csv": True,
                        "note_evidence": [],
                        "audio_evidence": [],
                        "source_title": store.title_for(src_n) or (nodes_by_id[src_n].title if src_n in nodes_by_id else f"#{src_n}"),
                        "target_title": store.title_for(tgt_n) or (nodes_by_id[tgt_n].title if tgt_n in nodes_by_id else f"#{tgt_n}"),
                    })
                if tgt_n == graph_node_id:
                    citations_incoming.append({
                        "source_node": src_n,
                        "target_node": tgt_n,
                        "source_recording": str(src_n),
                        "status": "edges_csv_only",
                        "in_edges_csv": True,
                        "note_evidence": [],
                        "audio_evidence": [],
                        "source_title": store.title_for(src_n) or (nodes_by_id[src_n].title if src_n in nodes_by_id else f"#{src_n}"),
                        "target_title": store.title_for(tgt_n) or (nodes_by_id[tgt_n].title if tgt_n in nodes_by_id else f"#{tgt_n}"),
                    })

        # Uncited semantic bridges
        _, all_bridges = store.load_related_episodes()
        uncited_bridges = [
            b
            for b in all_bridges
            if (
                (graph_node_id is not None and (b["source_node"] == graph_node_id or b["target_node"] == graph_node_id))
                or (ep_num is not None and (b["ep_a"] == ep_num or b["ep_b"] == ep_num))
            )
        ]

        # Shared-paper co-citation neighbors
        shared_neighbors: list[dict] = []
        cocit_doc = store.load_json("cocitations.json")
        if cocit_doc and isinstance(cocit_doc.get("edges"), list) and graph_node_id is not None:
            for edge in cocit_doc["edges"]:
                s, t = edge.get("source_node"), edge.get("target_node")
                if s == graph_node_id or t == graph_node_id:
                    other = t if s == graph_node_id else s
                    shared_neighbors.append({
                        "neighbor_node": other,
                        "neighbor_title": store.title_for(other) or (nodes_by_id[other].title if other in nodes_by_id else f"#{other}"),
                        "shared_count": edge.get("shared_count", len(edge.get("shared_works") or [])),
                        "shared_works": edge.get("shared_works") or [],
                    })
            shared_neighbors.sort(key=lambda x: x["shared_count"], reverse=True)

        # Bibliography (from DB, enriched with works_metadata, or fallback from works_metadata)
        works_map = store.load_works_metadata()
        bibliography: list[dict] = []
        if db_bundle and db_bundle.get("references"):
            bibliography = [_enrich_reference(r, works_map) for r in db_bundle["references"]]
        elif works_map:
            for ckey, meta in works_map.items():
                eps = [str(e) for e in (meta.get("episodes") or [])]
                if fid in eps or (ep_num is not None and str(ep_num) in eps):
                    bibliography.append({
                        "evidence_id": None,
                        "display_text": meta.get("title") or ckey,
                        "raw_note_text": meta.get("title") or ckey,
                        "source_url": None,
                        "target_url": meta.get("openalex_id"),
                        "canonical_key": ckey,
                        "doi": ckey.replace("doi:", "") if ckey.startswith("doi:") else None,
                        "uncertain": False,
                        "work_metadata": meta,
                    })

        # Concept lifelines mentions for this recording
        concepts_here: list[dict] = []
        lifelines_doc = store.load_json("concept_lifelines.json")
        if lifelines_doc and isinstance(lifelines_doc.get("concepts"), list):
            for concept in lifelines_doc["concepts"]:
                for m in concept.get("mentions") or []:
                    if str(m.get("file_id")) == fid or (ep_num is not None and m.get("episode_number") == ep_num):
                        concepts_here.append({
                            "concept_id": concept.get("id"),
                            "concept_label": concept.get("label"),
                            "category": concept.get("category"),
                            "start_sec": m.get("start_sec"),
                            "end_sec": m.get("end_sec"),
                            "speaker": m.get("speaker"),
                            "excerpt": m.get("excerpt"),
                            "media_url": direct_media_url(str(m.get("media_url") or "")) or media_url,
                        })

        return {
            "file_id": fid,
            "episode_number": ep_num,
            "graph_node_id": graph_node_id,
            "title": title,
            "pub_date": (cat.get("pub_date") if cat else None) or (db_bundle.get("pub_date") if db_bundle else None),
            "duration_sec": (cat.get("duration_sec") if cat else None) or (db_bundle.get("duration_sec") if db_bundle else None),
            "media_url": media_url,
            "raw_enclosure_url": raw_enclosure,
            "show_note_url": db_bundle.get("show_note_url") if db_bundle else None,
            "youtube_url": node_obj.youtube_url if node_obj else "",
            "youtube_url_part2": node_obj.youtube_url_part2 if node_obj else "",
            "indexed_passages": db_bundle.get("indexed_passages", 0) if db_bundle else 0,
            "speakers": speaker_info,
            "dynamics": episode_dynamics,
            "citations_outgoing": citations_outgoing,
            "citations_incoming": citations_incoming,
            "uncited_bridges": uncited_bridges,
            "shared_paper_neighbors": shared_neighbors,
            "bibliography": bibliography,
            "concepts": concepts_here,
        }

    @app.get("/api/graph/layers")
    def graph_layers() -> dict:
        nodes_by_id, _ = store.load_nodes_csv()
        nodes_out: list[dict] = []
        seen_ids: set[int] = set()

        for node_id in sorted(nodes_by_id.keys()):
            n = nodes_by_id[node_id]
            cat = store.lookup_catalog(node_id)
            pub_date = cat.get("pub_date") if cat else None
            nodes_out.append({
                "id": node_id,
                "file_id": str(cat.get("file_id")) if cat else str(node_id),
                "title": n.title,
                "full_title": (cat.get("title") if cat else None) or f"Naruhodo #{node_id} - {n.title}",
                "pub_date": pub_date,
                "year": _extract_year(pub_date),
                "duration_sec": cat.get("duration_sec") if cat else None,
                "media_url": direct_media_url(str(cat.get("enclosure") or "")) if cat else "",
                "youtube_url": n.youtube_url,
                "youtube_url_part2": n.youtube_url_part2,
                "in_nodes_csv": True,
            })
            seen_ids.add(node_id)

        # Include newer regular episodes from catalog_full.json not yet in nodes.csv (e.g. #480, #481)
        max_csv_id = max(seen_ids) if seen_ids else 0
        for row in store.catalog_rows():
            num = row.get("number")
            title = str(row.get("title") or "")
            if (
                row.get("kind") == "regular"
                and isinstance(num, int)
                and num > max_csv_id
                and num not in seen_ids
                and not is_interview_title(title)
            ):
                short_title = re.sub(r"^Naruhodo\s*#\d+\s*[-–—:]?\s*", "", title, flags=re.IGNORECASE).strip() or title
                pub_date = row.get("pub_date")
                nodes_out.append({
                    "id": num,
                    "file_id": str(row.get("file_id") or num),
                    "title": short_title,
                    "full_title": title,
                    "pub_date": pub_date,
                    "year": _extract_year(pub_date),
                    "duration_sec": row.get("duration_sec"),
                    "media_url": direct_media_url(str(row.get("enclosure") or "")),
                    "youtube_url": "",
                    "youtube_url_part2": "",
                    "in_nodes_csv": False,
                })
                seen_ids.add(num)

        nodes_out.sort(key=lambda x: x["id"])

        # Layer 1: Citations (audited if available, else fallback to edges.csv)
        audited_doc = store.load_json("citations_audited.json")
        citations_out: list[dict] = []
        citations_source = "edges_csv"
        citations_summary: dict | None = None
        if audited_doc and isinstance(audited_doc.get("edges"), list):
            citations_source = "audited"
            citations_summary = audited_doc.get("summary")
            for edge in audited_doc["edges"]:
                src = edge.get("source_node")
                tgt = edge.get("target_node")
                if src is None or tgt is None:
                    continue
                src_rec = str(edge.get("source_recording") or src)
                audio_ev = []
                for ae in edge.get("audio_evidence") or []:
                    ae_fid = str(ae.get("file_id") or src_rec)
                    ae_media = direct_media_url(str(ae.get("media_url") or "")) or store.media_url_for(ae_fid)
                    audio_ev.append({**ae, "media_url": ae_media})
                citations_out.append({
                    "source_node": int(src),
                    "target_node": int(tgt),
                    "source_recording": src_rec,
                    "status": edge.get("status") or "unverified",
                    "in_edges_csv": bool(edge.get("in_edges_csv", True)),
                    "note_evidence": edge.get("note_evidence") or [],
                    "audio_evidence": audio_ev,
                })
        else:
            for src, tgt in store.load_edges_csv():
                citations_out.append({
                    "source_node": src,
                    "target_node": tgt,
                    "source_recording": str(src),
                    "status": "edges_csv_only",
                    "in_edges_csv": True,
                    "note_evidence": [],
                    "audio_evidence": [],
                })
            citations_summary = {"total_edges_csv": len(citations_out)}

        # Layer 2: Uncited semantic bridges
        bridges_source, semantic_bridges = store.load_related_episodes()

        # Layer 3: Co-citations (shared papers)
        cocit_doc = store.load_json("cocitations.json")
        cocitations_out: list[dict] = []
        cocitations_summary: dict | None = None
        if cocit_doc and isinstance(cocit_doc.get("edges"), list):
            cocitations_summary = cocit_doc.get("summary")
            for edge in cocit_doc["edges"]:
                src = edge.get("source_node")
                tgt = edge.get("target_node")
                if src is None or tgt is None:
                    continue
                cocitations_out.append({
                    "source_node": int(src),
                    "target_node": int(tgt),
                    "shared_count": int(edge.get("shared_count", len(edge.get("shared_works") or []))),
                    "shared_works": edge.get("shared_works") or [],
                })

        return {
            "nodes": nodes_out,
            "citations": citations_out,
            "semantic_bridges": semantic_bridges,
            "cocitations": cocitations_out,
            "summary": {
                "nodes": len(nodes_out),
                "citations": len(citations_out),
                "semantic_bridges": len(semantic_bridges),
                "cocitations": len(cocitations_out),
                "citations_audit": citations_summary,
                "cocitations_summary": cocitations_summary,
            },
            "sources": {
                "citations": citations_source,
                "semantic_bridges": bridges_source,
                "cocitations_available": cocit_doc is not None,
            },
        }

    @app.get("/api/atlas")
    def atlas(
        request: Request,
        q: str = Query(default="", max_length=200, description="Optional query to highlight matching episodes"),
    ) -> dict:
        clean_q = (q or "").strip()
        atlas_doc = store.load_json("atlas_episodes.json")
        topics_doc = store.load_json("topics_over_time.json")

        highlighted_file_ids: list[str] = []
        highlighted_node_ids: list[int] = []
        if clean_q:
            guard.check_search_request(request)
            if search_engine.db_path.is_file() and not is_low_signal_harvest_query(clean_q):
                norm_aq = " ".join(clean_q.lower().split())
                cached_aq = atlas_q_lru.get(norm_aq)
                if cached_aq is not None:
                    atlas_q_lru.move_to_end(norm_aq)
                    highlighted_file_ids, highlighted_node_ids = list(cached_aq[0]), list(cached_aq[1])
                else:
                    res = _run_search(clean_q, mode="hybrid", limit=10)
                    seen_fids: set[str] = set()
                    seen_nids: set[int] = set()
                    for hit in (res.get("passages") or []) + (res.get("references") or []):
                        ep_num = hit.get("episode_number")
                        gnode = hit.get("graph_node_id")
                        if ep_num is not None:
                            fid = str(ep_num)
                            if fid not in seen_fids:
                                seen_fids.add(fid)
                                highlighted_file_ids.append(fid)
                        if gnode is not None and int(gnode) not in seen_nids:
                            seen_nids.add(int(gnode))
                            highlighted_node_ids.append(int(gnode))
                    atlas_q_lru[norm_aq] = (highlighted_file_ids, highlighted_node_ids)
                    atlas_q_lru.move_to_end(norm_aq)
                    while len(atlas_q_lru) > max_atlas_lru_entries:
                        atlas_q_lru.popitem(last=False)

        if atlas_doc is None:
            return {
                "available": False,
                "reason": "Atlas semântico (UMAP + HDBSCAN) ainda pendente da execução do pipeline Track D.",
                "points": [],
                "clusters": [],
                "topics_over_time": topics_doc,
                "query": clean_q,
                "highlighted_file_ids": highlighted_file_ids,
                "highlighted_node_ids": highlighted_node_ids,
            }

        raw_points = (
            atlas_doc.get("points")
            or atlas_doc.get("episodes")
            or []
            if isinstance(atlas_doc, dict)
            else atlas_doc
        )
        points: list[dict] = []
        for p in raw_points:
            if not isinstance(p, dict):
                continue
            item = dict(p)
            fid = str(item.get("file_id") or item.get("episode_number") or "")
            if item.get("media_url"):
                item["media_url"] = direct_media_url(str(item["media_url"]))
            elif fid:
                item["media_url"] = store.media_url_for(fid)
            points.append(item)

        clusters = atlas_doc.get("clusters", []) if isinstance(atlas_doc, dict) else []
        return {
            "available": True,
            "points": points,
            "clusters": clusters,
            "topics_over_time": topics_doc,
            "query": clean_q,
            "highlighted_file_ids": highlighted_file_ids,
            "highlighted_node_ids": highlighted_node_ids,
        }

    @app.get("/api/stats/science")
    def stats_science() -> dict:
        doc = store.load_json("science_stats.json")
        if doc is None:
            return {
                "available": False,
                "reason": "Estatísticas bibliométricas (science_stats.json) ainda não geradas.",
                "summary": None,
                "top_journals": [],
                "top_disciplines": [],
                "top_authors": [],
                "recency_histogram": [],
                "evidence_tiers": [],
                "papers_per_year": [],
            }
        return {"available": True, **doc}

    @app.get("/api/stats/dynamics")
    def stats_dynamics() -> dict:
        doc = store.load_json("speaker_dynamics.json")
        if doc is None:
            return {
                "available": False,
                "reason": "Dinâmica de apresentadores (speaker_dynamics.json) ainda não gerada.",
                "summary": None,
                "by_year": [],
                "catchphrases": [],
                "editor_interventions": None,
            }
        catchphrases_out: list[dict] = []
        for cp in doc.get("catchphrases") or []:
            samples_out: list[dict] = []
            for s in cp.get("samples") or []:
                fid = str(s.get("file_id") or "")
                s_media = direct_media_url(str(s.get("media_url") or "")) or store.media_url_for(fid)
                samples_out.append({
                    **s,
                    "episode_title": s.get("episode_title") or store.title_for(fid) or f"Naruhodo #{fid}",
                    "media_url": s_media,
                })
            catchphrases_out.append({**cp, "samples": samples_out})

        editor_raw = doc.get("editor_interventions")
        editor_out = None
        if isinstance(editor_raw, dict):
            speeches_out: list[dict] = []
            for sp in editor_raw.get("speeches") or []:
                fid = str(sp.get("file_id") or "")
                sp_media = direct_media_url(str(sp.get("media_url") or "")) or store.media_url_for(fid)
                speeches_out.append({
                    **sp,
                    "episode_title": sp.get("episode_title") or store.title_for(fid) or f"Naruhodo #{fid}",
                    "media_url": sp_media,
                })
            editor_out = {**editor_raw, "speeches": speeches_out}

        return {
            "available": True,
            "summary": doc.get("summary"),
            "by_year": doc.get("by_year") or [],
            "catchphrases": catchphrases_out,
            "editor_interventions": editor_out,
        }

    @app.get("/api/interviews")
    def interviews() -> dict:
        doc = store.load_json("interviews.json")
        if doc is None:
            return {
                "available": False,
                "reason": "Catálogo de entrevistas (interviews.json) ainda não gerado.",
                "summary": None,
                "interviews": [],
            }
        rows: list[dict] = []
        for row in doc.get("interviews") or []:
            item = dict(row)
            if not item.get("media_url") and item.get("raw_enclosure_url"):
                item["media_url"] = direct_media_url(str(item["raw_enclosure_url"]))
            elif item.get("media_url"):
                item["media_url"] = direct_media_url(str(item["media_url"]))
            rows.append(item)
        return {"available": True, **doc, "interviews": rows}

    @app.get("/api/interview-bridges")
    def interview_bridges() -> dict:
        doc = store.load_json("interview_bridges.json")
        if doc is None:
            return {
                "available": False,
                "reason": "Pontes convidado ↔ tema (interview_bridges.json) ainda não geradas.",
                "relation": "suggested_theme_bridge",
                "is_citation": False,
                "summary": None,
                "concepts": [],
                "guests": [],
            }

        def _media(url: str | None, fid: str | None = None) -> str:
            clean = direct_media_url(str(url or ""))
            if clean:
                return clean
            return store.media_url_for(fid) if fid else ""

        concepts_out: list[dict] = []
        for concept in doc.get("concepts") or []:
            item = dict(concept)
            item["guests"] = [dict(g) for g in concept.get("guests") or []]
            episodes_out: list[dict] = []
            for ep in concept.get("theme_episodes") or []:
                ep_item = dict(ep)
                ep_item["media_url"] = _media(ep.get("media_url"), str(ep.get("file_id") or ""))
                sample = ep.get("sample")
                if isinstance(sample, dict):
                    ep_item["sample"] = {**sample, "media_url": _media(sample.get("media_url"), str(ep.get("file_id") or ""))}
                episodes_out.append(ep_item)
            item["theme_episodes"] = episodes_out
            concepts_out.append(item)

        guests_out: list[dict] = []
        for guest in doc.get("guests") or []:
            item = dict(guest)
            related_out: list[dict] = []
            for rel in guest.get("related_theme_episodes") or []:
                rel_item = dict(rel)
                rel_item["media_url"] = _media(rel.get("media_url"), str(rel.get("file_id") or ""))
                sample = rel.get("sample")
                if isinstance(sample, dict):
                    rel_item["sample"] = {**sample, "media_url": _media(sample.get("media_url"), str(rel.get("file_id") or ""))}
                related_out.append(rel_item)
            item["related_theme_episodes"] = related_out
            guests_out.append(item)

        return {
            **{k: v for k, v in doc.items() if k not in {"concepts", "guests"}},
            "available": True,
            "relation": doc.get("relation") or "suggested_theme_bridge",
            "is_citation": bool(doc.get("is_citation", False)),
            "concepts": concepts_out,
            "guests": guests_out,
        }

    @app.get("/api/lifelines")
    def lifelines() -> dict:
        doc = store.load_json("concept_lifelines.json")
        if doc is None:
            return {
                "available": False,
                "reason": "Linhas do tempo de conceitos (concept_lifelines.json) ainda não geradas.",
                "concepts": [],
            }
        concepts_out: list[dict] = []
        for c in doc.get("concepts") or []:
            mentions_out: list[dict] = []
            for m in c.get("mentions") or []:
                fid = str(m.get("file_id") or m.get("episode_number") or "")
                m_media = direct_media_url(str(m.get("media_url") or "")) or store.media_url_for(fid)
                mentions_out.append({**m, "media_url": m_media})
            concepts_out.append({**c, "mentions": mentions_out})
        return {"available": True, "concepts": concepts_out}

    @app.get("/api/trilha")
    def trilha(
        request: Request,
        q: str = Query(default="", max_length=200, description="Topic or learning goal"),
        max_clips: int = Query(default=6, ge=1, le=12),
    ) -> dict:
        clean_q = (q or "").strip()
        if not clean_q:
            return {
                "query": "",
                "clips": [],
                "reading_list": [],
                "total_clip_duration_sec": 0.0,
                "episode_count": 0,
            }
        if not search_engine.db_path.is_file():
            raise HTTPException(status_code=503, detail="Search index not built yet.")
        guard.check_search_request(request)
        if is_low_signal_harvest_query(clean_q):
            return {
                "query": clean_q,
                "clips": [],
                "reading_list": [],
                "total_clip_duration_sec": 0.0,
                "episode_count": 0,
            }
        trilha_key = (" ".join(clean_q.lower().split()), max_clips)
        cached_trilha = _lru_get(trilha_lru, trilha_key)
        if cached_trilha is not None:
            gated_clips = guard.filter_and_record_passages(request, cached_trilha.get("clips") or [])
            return {
                **cached_trilha,
                "clips": gated_clips,
                "episode_count": len(gated_clips),
                "total_clip_duration_sec": round(
                    sum(float(c.get("clip_duration_sec") or 0.0) for c in gated_clips), 1
                ),
            }

        search_res = _run_search(clean_q, mode="hybrid", limit=18)
        passages = search_res.get("passages") or []
        search_refs = search_res.get("references") or []

        # Pick up to max_clips distinct-episode passages (preserving best RRF per episode)
        chosen: list[dict] = []
        seen_recordings: set[str] = set()
        for hit in passages:
            rec_key = str(hit.get("recording_guid") or hit.get("episode_number") or hit.get("evidence_id"))
            if rec_key in seen_recordings:
                continue
            seen_recordings.add(rec_key)
            chosen.append(hit)
            if len(chosen) >= max_clips:
                break

        # Order chronologically / foundationally (ascending episode_number)
        chosen.sort(
            key=lambda h: (
                h.get("episode_number") is None,
                h.get("episode_number") if h.get("episode_number") is not None else 999999,
                h.get("start_sec") or 0.0,
            )
        )

        clips: list[dict] = []
        total_clip_sec = 0.0
        chosen_guids: list[str] = []
        for idx, hit in enumerate(chosen):
            ep_num = hit.get("episode_number")
            cat = store.lookup_catalog(ep_num) if ep_num is not None else None
            duration_sec = hit.get("duration_sec") or (cat.get("duration_sec") if cat else None)
            clip_start, clip_end = _compute_clip_bounds(
                hit.get("start_sec"),
                hit.get("end_sec"),
                duration_sec,
            )
            clip_dur = max(0.0, round(clip_end - clip_start, 1))
            total_clip_sec += clip_dur
            if hit.get("recording_guid"):
                chosen_guids.append(hit["recording_guid"])

            media_url = hit.get("media_url") or (store.media_url_for(ep_num) if ep_num is not None else "")
            clips.append({
                "step": idx + 1,
                "stage": _stage_label(idx, len(chosen)),
                "file_id": str(ep_num) if ep_num is not None else str(cat.get("file_id") if cat else ""),
                "episode_number": ep_num,
                "episode_title": hit.get("episode_title"),
                "graph_node_id": hit.get("graph_node_id"),
                "pub_date": hit.get("pub_date"),
                "year": _extract_year(hit.get("pub_date")),
                "speaker": hit.get("speaker"),
                "excerpt": _clip_excerpt(hit.get("excerpt")),
                "passage_start_sec": hit.get("start_sec"),
                "passage_end_sec": hit.get("end_sec"),
                "clip_start_sec": clip_start,
                "clip_end_sec": clip_end,
                "clip_duration_sec": clip_dur,
                "media_url": direct_media_url(media_url),
                "provenance": hit.get("provenance"),
                "scores": hit.get("scores"),
            })

        # Deduplicated reading list: prioritize query-matched references, then references from selected episodes
        works_map = store.load_works_metadata()
        ep_refs = search_engine.get_references_for_recordings(chosen_guids)
        dedup_map: dict[str, dict] = {}
        ordered_keys: list[str] = []

        def _add_ref(ref: dict, matched_query: bool) -> None:
            ckey = ref.get("canonical_key") or ref.get("target_url") or (ref.get("raw_note_text") or "")[:120]
            if not ckey:
                return
            ep_entry = {
                "episode_number": ref.get("episode_number"),
                "episode_title": ref.get("episode_title"),
                "graph_node_id": ref.get("graph_node_id"),
            }
            if ckey not in dedup_map:
                enriched = _enrich_reference(ref, works_map)
                dedup_map[ckey] = {
                    "canonical_key": ref.get("canonical_key"),
                    "display_text": ref.get("display_text") or ref.get("excerpt") or ref.get("raw_note_text"),
                    "raw_note_text": ref.get("raw_note_text") or ref.get("excerpt"),
                    "target_url": ref.get("target_url"),
                    "source_url": ref.get("source_url"),
                    "doi": ref.get("doi"),
                    "matched_query": matched_query,
                    "work_metadata": enriched.get("work_metadata"),
                    "episodes": [ep_entry],
                }
                ordered_keys.append(ckey)
            else:
                if matched_query:
                    dedup_map[ckey]["matched_query"] = True
                existing_eps = {e["episode_number"] for e in dedup_map[ckey]["episodes"]}
                if ep_entry["episode_number"] not in existing_eps:
                    dedup_map[ckey]["episodes"].append(ep_entry)

        for r in search_refs:
            _add_ref(r, matched_query=True)
        for r in ep_refs:
            _add_ref(r, matched_query=False)

        reading_list = [dedup_map[k] for k in ordered_keys]
        reading_list.sort(
            key=lambda item: (
                not item["matched_query"],
                item["doi"] is None,
                item["work_metadata"] is None,
            )
        )

        payload = {
            "query": clean_q,
            "clips": clips,
            "reading_list": reading_list[:20],
            "total_clip_duration_sec": round(total_clip_sec, 1),
            "episode_count": len(clips),
        }
        _lru_put(trilha_lru, trilha_key, payload)
        gated_clips = guard.filter_and_record_passages(request, clips)
        return {
            **payload,
            "clips": gated_clips,
            "episode_count": len(gated_clips),
            "total_clip_duration_sec": round(
                sum(float(c.get("clip_duration_sec") or 0.0) for c in gated_clips), 1
            ),
        }

    dist_dir = ROOT_DIR / "dist"
    if not is_public and dist_dir.is_dir():
        app.mount("/naruhodo_graph", StaticFiles(directory=str(dist_dir), html=True), name="static")

        @app.get("/")
        def root_redirect():
            return RedirectResponse(url="/naruhodo_graph/")

    return app


app = create_app()
