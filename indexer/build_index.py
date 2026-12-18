#!/usr/bin/env python3
"""Idempotent SQLite (FTS5 + sqlite-vec) indexer for Naruhodo passages and show-note references."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import time

import sqlite_vec

from indexer.catalog import CatalogRecording, load_pilot_catalog
from indexer.embedder import DEFAULT_EMBED_MODEL, Embedder, FastEmbedMultilingual, pack_f32
from indexer.notes import parse_references_from_html
from indexer.passages import build_passages


SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def open_db(db_path: Path, embed_dim: int | None = None) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.enable_load_extension(True)
    sqlite_vec.load(conn)
    conn.enable_load_extension(False)
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    if embed_dim is not None:
        conn.execute(
            f"""
            CREATE VIRTUAL TABLE IF NOT EXISTS evidence_vec USING vec0(
                evidence_rowid INTEGER PRIMARY KEY,
                embedding float[{embed_dim}] distance_metric=cosine
            )
            """
        )
    conn.commit()
    return conn


def _delete_evidence_for_kind(conn: sqlite3.Connection, guid: str, kind: str) -> None:
    rowids = [
        r[0]
        for r in conn.execute(
            "SELECT rowid FROM evidence WHERE recording_guid = ? AND kind = ?",
            (guid, kind),
        ).fetchall()
    ]
    if rowids:
        placeholders = ",".join("?" for _ in rowids)
        conn.execute(f"DELETE FROM evidence_vec WHERE evidence_rowid IN ({placeholders})", rowids)
        conn.execute("DELETE FROM evidence WHERE recording_guid = ? AND kind = ?", (guid, kind))


def index_corpus(
    db_path: Path,
    recordings: list[CatalogRecording],
    transcripts_dir: Path | None,
    embedder: Embedder,
) -> dict:
    t0 = time.monotonic()
    conn = open_db(db_path, embed_dim=embedder.dim)

    # Verify embedder model/dim consistency
    existing_model = conn.execute("SELECT value FROM meta WHERE key = 'embed_model'").fetchone()
    if existing_model and existing_model["value"] != embedder.model_name:
        raise ValueError(
            f"Index {db_path} was built with embed_model={existing_model['value']!r}, "
            f"cannot mix with {embedder.model_name!r}. Rebuild into a new DB."
        )
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('embed_model', ?)", (embedder.model_name,))
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('embed_dim', ?)", (str(embedder.dim),))

    stats = {
        "recordings": len(recordings),
        "passages_rebuilt": 0,
        "passages_skipped": 0,
        "references_rebuilt": 0,
        "references_skipped": 0,
        "passages_total": 0,
        "references_total": 0,
    }

    now = datetime.now(timezone.utc).isoformat()

    for rec in recordings:
        prev = conn.execute(
            "SELECT transcript_hash, notes_hash FROM recordings WHERE guid = ?",
            (rec.guid,),
        ).fetchone()
        prev_t_hash = prev["transcript_hash"] if prev else None
        prev_n_hash = prev["notes_hash"] if prev else None

        # Locate optional WhisperX transcript JSON
        transcript_data = None
        transcript_hash = None
        if transcripts_dir and rec.episode_number is not None:
            cand = transcripts_dir / f"{rec.episode_number}.json"
            if cand.is_file():
                raw_tr = cand.read_text(encoding="utf-8")
                transcript_data = json.loads(raw_tr)
                if transcript_data.get("guid") == rec.guid:
                    transcript_hash = sha256_text(raw_tr)
                else:
                    transcript_data = None

        notes_hash = sha256_text(rec.notes_html or "")

        conn.execute(
            """
            INSERT INTO recordings (
                guid, episode_number, title, graph_node_id, pub_date, show_note_url,
                media_url, media_sha256, duration_sec, transcript_provenance,
                transcript_hash, notes_hash, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(guid) DO UPDATE SET
                episode_number = excluded.episode_number,
                title = excluded.title,
                graph_node_id = excluded.graph_node_id,
                pub_date = excluded.pub_date,
                show_note_url = excluded.show_note_url,
                media_url = excluded.media_url,
                media_sha256 = COALESCE(excluded.media_sha256, recordings.media_sha256),
                duration_sec = COALESCE(excluded.duration_sec, recordings.duration_sec),
                transcript_provenance = COALESCE(excluded.transcript_provenance, recordings.transcript_provenance),
                transcript_hash = excluded.transcript_hash,
                notes_hash = excluded.notes_hash,
                updated_at = excluded.updated_at
            """,
            (
                rec.guid,
                rec.episode_number,
                rec.title,
                rec.graph_node_id,
                rec.pub_date,
                rec.show_note_url,
                rec.media_url,
                transcript_data.get("sha256") if transcript_data else None,
                transcript_data.get("duration") if transcript_data else None,
                transcript_data.get("provenance") if transcript_data else None,
                transcript_hash,
                notes_hash,
                now,
            ),
        )

        # 1. Passages (rebuild only if transcript changed)
        if transcript_hash != prev_t_hash:
            _delete_evidence_for_kind(conn, rec.guid, "passage")
            if transcript_data:
                chunks = build_passages(
                    transcript_data.get("segments", []),
                    duration_sec=float(transcript_data.get("duration") or 0.0),
                )
                search_texts = [f"{rec.title}. {c.display_text}" for c in chunks]
                embeddings = embedder.embed_passages(search_texts) if chunks else []
                for chunk, stext, emb in zip(chunks, search_texts, embeddings):
                    ev_id = f"passage:{rec.guid}:{chunk.index}"
                    cur = conn.execute(
                        """
                        INSERT INTO evidence (
                            evidence_id, recording_guid, kind, display_text, search_text,
                            speaker, start_sec, end_sec, source_url, is_boilerplate
                        ) VALUES (?, ?, 'passage', ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            ev_id,
                            rec.guid,
                            chunk.display_text,
                            stext,
                            chunk.speaker,
                            chunk.start_sec,
                            chunk.end_sec,
                            rec.media_url,
                            1 if chunk.is_boilerplate else 0,
                        ),
                    )
                    conn.execute(
                        "INSERT INTO evidence_vec(evidence_rowid, embedding) VALUES (?, ?)",
                        (cur.lastrowid, pack_f32(emb)),
                    )
                stats["passages_rebuilt"] += len(chunks)
        else:
            stats["passages_skipped"] += 1

        # 2. References from show notes (rebuild only if notes changed)
        if notes_hash != prev_n_hash:
            _delete_evidence_for_kind(conn, rec.guid, "reference")
            refs = parse_references_from_html(rec.notes_html)
            search_texts = [f"{r.display_text} {r.target_url or ''} ({rec.title})" for r in refs]
            embeddings = embedder.embed_passages(search_texts) if refs else []
            for idx, (ref, stext, emb) in enumerate(zip(refs, search_texts, embeddings)):
                ev_id = f"reference:{rec.guid}:{idx}:{sha256_text(ref.canonical_key)[:10]}"
                cur = conn.execute(
                    """
                    INSERT INTO evidence (
                        evidence_id, recording_guid, kind, display_text, search_text,
                        source_url, target_url, canonical_key, doi, uncertain, raw_note_text
                    ) VALUES (?, ?, 'reference', ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ev_id,
                        rec.guid,
                        ref.display_text,
                        stext,
                        rec.show_note_url,
                        ref.target_url,
                        ref.canonical_key,
                        ref.doi,
                        1 if ref.uncertain else 0,
                        ref.raw_note_text,
                    ),
                )
                conn.execute(
                    "INSERT INTO evidence_vec(evidence_rowid, embedding) VALUES (?, ?)",
                    (cur.lastrowid, pack_f32(emb)),
                )
            stats["references_rebuilt"] += len(refs)
        else:
            stats["references_skipped"] += 1

        conn.commit()

    stats["passages_total"] = conn.execute("SELECT COUNT(*) FROM evidence WHERE kind='passage'").fetchone()[0]
    stats["references_total"] = conn.execute("SELECT COUNT(*) FROM evidence WHERE kind='reference'").fetchone()[0]
    stats["elapsed_seconds"] = round(time.monotonic() - t0, 2)
    conn.close()
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=Path("pilot/catalog.json"))
    parser.add_argument("--nodes", type=Path, default=Path("public/data/nodes.csv"))
    parser.add_argument("--rss-notes", type=Path, default=Path("pilot/rss_pilot_notes.json"))
    parser.add_argument("--transcripts", type=Path, default=Path("pilot/naruhodo-whisperx-large-v3"))
    parser.add_argument("--db", type=Path, default=Path("data/naruhodo.db"))
    parser.add_argument("--model", default=DEFAULT_EMBED_MODEL)
    args = parser.parse_args()

    recordings = load_pilot_catalog(args.catalog, args.nodes, args.rss_notes)
    print(f"Reconciled {len(recordings)} recordings; loading embedder {args.model}...", flush=True)
    embedder = FastEmbedMultilingual(args.model)
    stats = index_corpus(args.db, recordings, args.transcripts, embedder)
    print(json.dumps(stats, indent=2, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
