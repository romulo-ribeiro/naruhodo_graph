"""Export read-only API responses & preset searches/trails to public/static-api/
for Static-First CDN hosting (Option B: 0 API calls for 90%+ of traffic + Pagefind fallback).

Usage:
    PYTHONPATH=. .venv/bin/python -u -m indexer.export_static_site
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi.testclient import TestClient

from search.api import ROOT_DIR, create_app

STATIC_API_DIR = ROOT_DIR / "public" / "static-api"

PRESET_SEARCH_QUERIES = [
    "metodologias de mudança de hábitos",
    "por que adiamos tarefas importantes",
    "procrastinação",
    "protocolo galinha",
    "critérios de causalidade de Bradford Hill",
    "diferença entre eficiência e eficácia",
    "depende",
    "vamos deixar na descrição",
    "senso comum",
    "o que a ciência tem a dizer",
    "não é bem assim",
    "Reginaldo Cursino",
]

PRESET_TRILHA_TOPICS = [
    "mudança de hábitos e procrastinação",
    "método científico e causalidade",
    "teorema de bayes e tomada de decisão",
    "eficiência eficácia e produtividade",
    "quatro causas de aristóteles método científico",
    "sono ritmo circadiano cafeína",
    "inteligência artificial cognição linguagem",
]


def work_shard(canonical_key: str) -> str:
    """32-bit FNV-1a mod 128 -> 2-hex shard ('00'..'7f'). Identical to JS implementation."""
    h = 0x811C9DC5
    for b in canonical_key.encode("utf-8"):
        h ^= b
        h = (h * 0x01000193) & 0xFFFFFFFF
    return f"{h % 128:02x}"


def normalize_query_key(q: str) -> str:
    return " ".join((q or "").strip().lower().split())


def _write_json(path: Path, data: Any) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    path.write_bytes(raw)
    return len(raw)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--skip-presets",
        action="store_true",
        help="Skip recomputing preset hybrid searches/trails (avoids loading e5-large when unchanged).",
    )
    args = parser.parse_args()

    t0 = time.perf_counter()
    app = create_app()
    client = TestClient(app)

    total_bytes = 0
    print("[export_static_site] Exporting core read-only endpoints...")
    core_routes = [
        ("/api/health", "health.json"),
        ("/api/stats/science", "science.json"),
        ("/api/stats/dynamics", "dynamics.json"),
        ("/api/lifelines", "lifelines.json"),
        ("/api/graph/layers", "graph_layers.json"),
        ("/api/atlas", "atlas.json"),
        ("/api/interviews", "interviews.json"),
        ("/api/interview-bridges", "interview_bridges.json"),
    ]
    core_payloads: dict[str, Any] = {}
    for route, filename in core_routes:
        resp = client.get(route)
        resp.raise_for_status()
        payload = resp.json()
        core_payloads[filename] = payload
        sz = _write_json(STATIC_API_DIR / filename, payload)
        total_bytes += sz
        print(f"  -> {filename:20s} {sz / 1024:7.1f} KB")

    # Export all episodes (catalog_full.json + graph_layers nodes)
    print("[export_static_site] Exporting per-episode detail drawers...")
    ep_ids: set[str] = set()
    catalog_path = ROOT_DIR / "data" / "catalog_full.json"
    if catalog_path.is_file():
        cat_rows = json.loads(catalog_path.read_text(encoding="utf-8"))
        for row in cat_rows:
            if row.get("file_id"):
                ep_ids.add(str(row["file_id"]))
            if row.get("number") is not None:
                ep_ids.add(str(row["number"]))
    for node in core_payloads["graph_layers.json"].get("nodes", []):
        if node.get("file_id"):
            ep_ids.add(str(node["file_id"]))
        if node.get("id") is not None:
            ep_ids.add(str(node["id"]))

    ep_count = 0
    ep_bytes = 0
    for fid in sorted(ep_ids):
        resp = client.get(f"/api/recording/{quote(fid, safe='')}")
        if resp.status_code != 200:
            continue
        sz = _write_json(STATIC_API_DIR / "episodes" / f"{fid}.json", resp.json())
        ep_bytes += sz
        ep_count += 1
    total_bytes += ep_bytes
    print(f"  -> {ep_count} episode files ({ep_bytes / 1e6:.2f} MB raw)")

    # Export all unique works into 128 compact shards in ONE fast SQL pass (~0.2s!)
    print("[export_static_site] Exporting sharded work reverse-lookups...")
    raw_db = Path(core_payloads["health.json"]["db"])
    db_path = raw_db if raw_db.is_absolute() and raw_db.is_file() else (ROOT_DIR / "data" / raw_db.name)
    works_meta_path = ROOT_DIR / "data" / "works_metadata.json"
    works_map: dict[str, dict] = {}
    if works_meta_path.is_file():
        wm = json.loads(works_meta_path.read_text(encoding="utf-8"))
        if isinstance(wm, dict):
            works_map = wm.get("works") if isinstance(wm.get("works"), dict) else wm

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    db_work_eps: dict[str, list[dict]] = {}
    for row in conn.execute(
        """
        SELECT e.evidence_id, e.canonical_key, e.display_text, e.raw_note_text,
               e.source_url, e.target_url, e.doi, e.uncertain,
               r.episode_number, r.title AS episode_title, r.graph_node_id, r.pub_date
        FROM evidence e
        JOIN recordings r ON r.guid = e.recording_guid
        WHERE e.kind = 'reference' AND e.canonical_key IS NOT NULL AND e.canonical_key != ''
        """
    ):
        ck = row["canonical_key"]
        db_work_eps.setdefault(ck, []).append({
            "evidence_id": row["evidence_id"],
            "display_text": row["display_text"],
            "raw_note_text": row["raw_note_text"],
            "source_url": row["source_url"],
            "target_url": row["target_url"],
            "doi": row["doi"],
            "uncertain": bool(row["uncertain"]),
            "file_id": str(row["episode_number"]) if row["episode_number"] is not None else None,
            "episode_number": row["episode_number"],
            "episode_title": row["episode_title"],
            "graph_node_id": row["graph_node_id"],
            "pub_date": row["pub_date"],
        })
    conn.close()

    work_keys = set(db_work_eps.keys()) | {k for k in works_map.keys() if isinstance(k, str)}
    shards: dict[str, dict[str, Any]] = {}
    for key in sorted(work_keys):
        meta = works_map.get(key)
        eps = list(db_work_eps.get(key, []))
        seen_eps = {e.get("episode_number") for e in eps if e.get("episode_number") is not None}
        if meta and isinstance(meta.get("episodes"), list):
            for fid in meta["episodes"]:
                ep_num = int(fid) if str(fid).isdigit() else None
                if ep_num is not None and ep_num in seen_eps:
                    continue
                eps.append({
                    "evidence_id": None,
                    "display_text": meta.get("title") or key,
                    "raw_note_text": meta.get("title") or key,
                    "source_url": None,
                    "target_url": meta.get("openalex_id"),
                    "doi": key.replace("doi:", "") if key.startswith("doi:") else None,
                    "uncertain": False,
                    "file_id": str(fid),
                    "episode_number": ep_num,
                    "episode_title": f"Naruhodo #{fid}",
                    "graph_node_id": ep_num,
                    "pub_date": None,
                })
                if ep_num is not None:
                    seen_eps.add(ep_num)
        eps.sort(key=lambda e: (e.get("episode_number") is None, e.get("episode_number") or 0))
        sh = work_shard(key)
        shards.setdefault(sh, {})[key] = {
            "canonical_key": key,
            "episodes": eps,
            "metadata": meta,
            "metadata_available": meta is not None,
        }

    work_bytes = 0
    for sh, bucket in shards.items():
        work_bytes += _write_json(STATIC_API_DIR / "works" / f"{sh}.json", bucket)
    total_bytes += work_bytes
    print(f"  -> {len(work_keys)} works across {len(shards)} shards ({work_bytes / 1e6:.2f} MB raw)")

    # Precompute preset searches (example chips & catchphrases) — ZERO API calls!
    preset_searches: dict[str, Any] = {}
    preset_trilhas: dict[str, Any] = {}
    ps_path = STATIC_API_DIR / "preset_searches.json"
    pt_path = STATIC_API_DIR / "preset_trilhas.json"
    if args.skip_presets and ps_path.is_file() and pt_path.is_file():
        print("[export_static_site] --skip-presets set; keeping existing preset searches & trails.")
        preset_searches = json.loads(ps_path.read_text(encoding="utf-8"))
        preset_trilhas = json.loads(pt_path.read_text(encoding="utf-8"))
        total_bytes += ps_path.stat().st_size + pt_path.stat().st_size
    else:
        print("[export_static_site] Precomputing preset hybrid searches & starter trails...")
        for q in PRESET_SEARCH_QUERIES:
            resp = client.get("/api/search", params={"q": q, "mode": "hybrid", "limit": 10})
            if resp.status_code == 200:
                preset_searches[normalize_query_key(q)] = resp.json()
        sz_ps = _write_json(ps_path, preset_searches)
        total_bytes += sz_ps
        print(f"  -> preset_searches.json ({len(preset_searches)} queries, {sz_ps / 1024:.1f} KB)")

        for topic in PRESET_TRILHA_TOPICS:
            resp = client.get("/api/trilha", params={"q": topic, "max_clips": 6})
            if resp.status_code == 200:
                preset_trilhas[normalize_query_key(topic)] = resp.json()
        sz_pt = _write_json(pt_path, preset_trilhas)
        total_bytes += sz_pt
        print(f"  -> preset_trilhas.json ({len(preset_trilhas)} trails, {sz_pt / 1024:.1f} KB)")

    # Copy official episode cover URLs (Simplecast CDN references — zero re-hosting)
    covers_src = ROOT_DIR / "data" / "episode_covers.json"
    if covers_src.is_file():
        covers_payload = json.loads(covers_src.read_text(encoding="utf-8"))
        sz_cov = _write_json(STATIC_API_DIR / "covers.json", covers_payload)
        total_bytes += sz_cov
        print(f"  -> covers.json ({covers_payload.get('count', 0)} covers, {sz_cov / 1024:.1f} KB)")

    # Write Cloudflare Pages / Netlify cache headers
    headers_path = ROOT_DIR / "public" / "_headers"
    headers_path.write_text(
        "/naruhodo_graph/static-api/*\n"
        "  Cache-Control: public, max-age=86400, s-maxage=604800, stale-while-revalidate=86400\n\n"
        "/naruhodo_graph/pagefind/*\n"
        "  Cache-Control: public, max-age=86400, s-maxage=604800, immutable\n\n"
        "/static-api/*\n"
        "  Cache-Control: public, max-age=86400, s-maxage=604800, stale-while-revalidate=86400\n\n"
        "/pagefind/*\n"
        "  Cache-Control: public, max-age=86400, s-maxage=604800, immutable\n",
        encoding="utf-8",
    )

    elapsed = time.perf_counter() - t0
    print(
        json.dumps(
            {
                "static_api_dir": str(STATIC_API_DIR),
                "total_static_mb": round(total_bytes / 1e6, 2),
                "episodes_exported": ep_count,
                "works_exported": len(work_keys),
                "work_shards": len(shards),
                "preset_searches": len(preset_searches),
                "preset_trilhas": len(preset_trilhas),
                "elapsed_seconds": round(elapsed, 2),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
