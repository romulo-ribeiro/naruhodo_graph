#!/usr/bin/env python3
"""Build full 487-episode SQLite (FTS5 + sqlite-vec) DB from Contextual Retrieval manifest + GPU embeddings."""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import time

import numpy as np
import sqlite_vec

from indexer.boilerplate import find_corpus_duplicate_passages
from indexer.catalog import direct_media_url, load_graph_nodes, resolve_graph_node_id
from indexer.embedder import DEFAULT_EMBED_MODEL, pack_f32


SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _load_rss_by_guid(path: Path) -> dict[str, dict]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        if "episodes" in raw and isinstance(raw["episodes"], list):
            return {str(r.get("guid") or ""): r for r in raw["episodes"] if r.get("guid")}
        return {str(k): v for k, v in raw.items()}
    if isinstance(raw, list):
        return {str(r.get("guid") or ""): r for r in raw if r.get("guid")}
    return {}


def build_full_db(
    catalog_path: Path,
    rss_notes_path: Path,
    nodes_csv_path: Path,
    manifest_jsonl: Path,
    embeddings_npy: Path,
    transcript_manifest_path: Path,
    db_path: Path,
    model_name: str = DEFAULT_EMBED_MODEL,
) -> dict:
    t0 = time.monotonic()
    raw_cat = json.loads(catalog_path.read_text(encoding="utf-8"))
    catalog_rows = raw_cat["episodes"] if isinstance(raw_cat, dict) and "episodes" in raw_cat else raw_cat
    rss_by_guid = _load_rss_by_guid(rss_notes_path)
    nodes_by_id, nodes_by_norm = load_graph_nodes(nodes_csv_path)

    tr_meta_by_fid: dict[str, dict] = {}
    if transcript_manifest_path.is_file():
        tm = json.loads(transcript_manifest_path.read_text(encoding="utf-8"))
        for ep in tm.get("episodes") or []:
            tr_meta_by_fid[str(ep["file_id"])] = ep

    rows: list[dict] = []
    with manifest_jsonl.open(encoding="utf-8") as fh:
        for line in fh:
            rows.append(json.loads(line))

    mat = np.load(embeddings_npy)
    if mat.shape[0] != len(rows):
        raise ValueError(f"Row count mismatch: {len(rows)} manifest rows vs {mat.shape[0]} embeddings")
    embed_dim = int(mat.shape[1])
    print(f"[build_full_index] Loaded {len(rows)} items + embeddings {mat.shape} ({mat.dtype})", flush=True)

    # 1. Corpus near-duplicate boilerplate detection across all 487 episodes
    # E5-large has an isotropic baseline ~0.88 (99.9th pct ~0.95), so calibrate to 0.955.
    vectors_by_ep: dict[str, list[tuple[int, np.ndarray]]] = defaultdict(list)
    for row_idx, r in enumerate(rows):
        if r["row_type"] == "passage" and not r.get("is_boilerplate"):
            vectors_by_ep[str(r["file_id"])].append((row_idx, mat[row_idx].astype(np.float32)))

    dup_pairs = find_corpus_duplicate_passages(vectors_by_ep, threshold=0.955, min_episodes=8, batch_size=512)
    dup_row_indices = {int(ridx) for _, ridx in dup_pairs}
    print(f"[build_full_index] Corpus near-duplicate boilerplate passages flagged: {len(dup_row_indices)}", flush=True)

    # 2. Build DB atomically into .tmp then rename
    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_db = db_path.with_suffix(".db.tmp")
    if tmp_db.exists():
        tmp_db.unlink()

    conn = sqlite3.connect(str(tmp_db))
    conn.enable_load_extension(True)
    sqlite_vec.load(conn)
    conn.enable_load_extension(False)
    conn.execute("PRAGMA synchronous = OFF")
    conn.execute("PRAGMA journal_mode = MEMORY")
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    conn.execute(
        f"""
        CREATE VIRTUAL TABLE IF NOT EXISTS evidence_vec USING vec0(
            evidence_rowid INTEGER PRIMARY KEY,
            embedding float[{embed_dim}] distance_metric=cosine
        )
        """
    )
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('embed_model', ?)", (model_name,))
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('embed_dim', ?)", (str(embed_dim),))
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('db_tier', 'full')")

    now = datetime.now(timezone.utc).isoformat()
    rec_count = 0
    for rec in catalog_rows:
        fid = str(rec["file_id"])
        guid = str(rec["guid"])
        title = str(rec.get("title") or "").strip()
        ep_num = rec.get("number")
        gnode = resolve_graph_node_id(ep_num, title, nodes_by_id, nodes_by_norm)
        rss = rss_by_guid.get(guid) or {}
        notes_html = str(
            rss.get("content_encoded_html")
            or rss.get("description_html")
            or rss.get("notes_html")
            or rss.get("description")
            or ""
        )
        show_url = str(rss.get("link") or rss.get("show_note_url") or "")
        media_url = direct_media_url(str(rec.get("enclosure") or ""))
        tm = tr_meta_by_fid.get(fid) or {}

        conn.execute(
            """
            INSERT OR REPLACE INTO recordings (
                guid, episode_number, title, graph_node_id, pub_date, show_note_url,
                media_url, media_sha256, duration_sec, transcript_provenance,
                transcript_hash, notes_hash, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                guid,
                ep_num,
                title,
                gnode,
                str(rec.get("pub_date") or ""),
                show_url,
                media_url,
                tm.get("sha256"),
                float(tm.get("duration_sec") or rec.get("duration_sec") or 0.0),
                "whisperx-large-v3+wav2vec2+pyannote-3.1+contextual-retrieval",
                tm.get("sha256"),
                sha256_text(notes_html),
                now,
            ),
        )
        rec_count += 1

    # Bulk insert evidence + vectors
    passages_count = 0
    refs_count = 0
    bp_regex = 0
    bp_corpus = 0
    media_by_guid = {str(r["guid"]): direct_media_url(str(r.get("enclosure") or "")) for r in catalog_rows}

    with conn:
        for row_idx, r in enumerate(rows):
            emb_bytes = pack_f32(mat[row_idx].astype(np.float32))
            if r["row_type"] == "passage":
                is_bp_reg = bool(r.get("is_boilerplate"))
                is_bp_dup = row_idx in dup_row_indices
                if is_bp_reg:
                    bp_regex += 1
                elif is_bp_dup:
                    bp_corpus += 1
                is_bp = 1 if (is_bp_reg or is_bp_dup) else 0
                ev_id = f"passage:{r['guid']}:{r['index']}"
                cur = conn.execute(
                    """
                    INSERT INTO evidence (
                        evidence_id, recording_guid, kind, display_text, search_text,
                        speaker, start_sec, end_sec, source_url, is_boilerplate
                    ) VALUES (?, ?, 'passage', ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ev_id,
                        r["guid"],
                        r["display_text"],
                        r["search_text"],
                        r.get("speaker"),
                        r.get("start_sec"),
                        r.get("end_sec"),
                        media_by_guid.get(r["guid"], ""),
                        is_bp,
                    ),
                )
                conn.execute(
                    "INSERT INTO evidence_vec(evidence_rowid, embedding) VALUES (?, ?)",
                    (cur.lastrowid, emb_bytes),
                )
                passages_count += 1
            else:
                ck = str(r.get("canonical_key") or "")
                ev_id = f"reference:{r['guid']}:{r['index']}:{sha256_text(ck)[:10]}"
                cur = conn.execute(
                    """
                    INSERT INTO evidence (
                        evidence_id, recording_guid, kind, display_text, search_text,
                        source_url, target_url, canonical_key, doi, uncertain, raw_note_text
                    ) VALUES (?, ?, 'reference', ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ev_id,
                        r["guid"],
                        r["display_text"],
                        r["search_text"],
                        r.get("source_url"),
                        r.get("target_url"),
                        ck,
                        r.get("doi"),
                        1 if r.get("uncertain") else 0,
                        r.get("raw_note_text"),
                    ),
                )
                conn.execute(
                    "INSERT INTO evidence_vec(evidence_rowid, embedding) VALUES (?, ?)",
                    (cur.lastrowid, emb_bytes),
                )
                refs_count += 1

    conn.execute("INSERT INTO evidence_fts(evidence_fts) VALUES('optimize')")
    conn.commit()
    conn.execute("PRAGMA journal_mode = DELETE")
    conn.execute("PRAGMA synchronous = FULL")
    conn.close()

    tmp_db.replace(db_path)
    return {
        "db_path": str(db_path),
        "db_size_mb": round(db_path.stat().st_size / (1024 * 1024), 2),
        "recordings": rec_count,
        "passages_total": passages_count,
        "boilerplate_regex": bp_regex,
        "boilerplate_corpus_dedup": bp_corpus,
        "references_total": refs_count,
        "embed_dim": embed_dim,
        "elapsed_seconds": round(time.monotonic() - t0, 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=Path("data/catalog_full.json"))
    parser.add_argument("--rss-notes", type=Path, default=Path("data/rss_full_notes.json"))
    parser.add_argument("--nodes", type=Path, default=Path("public/data/nodes.csv"))
    parser.add_argument("--manifest", type=Path, default=Path("data/track_d_texts.jsonl"))
    parser.add_argument("--embeddings", type=Path, default=Path("data/track_d_embeddings_f16.npy"))
    parser.add_argument(
        "--transcript-manifest",
        type=Path,
        default=Path("data/transcripts/whisperx-large-v3/manifest_full.json"),
    )
    parser.add_argument("--db", type=Path, default=Path("data/naruhodo_full.db"))
    args = parser.parse_args()

    stats = build_full_db(
        args.catalog,
        args.rss_notes,
        args.nodes,
        args.manifest,
        args.embeddings,
        args.transcript_manifest,
        args.db,
    )
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
