"""Hybrid Portuguese lexical (FTS5) + multilingual vector (sqlite-vec) retrieval with RRF."""

from __future__ import annotations

import json
import math
from pathlib import Path
import re
import sqlite3
import unicodedata

import sqlite_vec

from indexer.catalog import direct_media_url
from indexer.embedder import DEFAULT_EMBED_MODEL, Embedder, FastEmbedMultilingual, pack_f32


ROOT_DIR = Path(__file__).resolve().parent.parent

PT_STOPWORDS = {
    "a", "ao", "aos", "as", "com", "como", "da", "das", "de", "do", "dos",
    "e", "em", "entre", "essa", "esse", "esta", "este", "foi", "ha", "mais",
    "mas", "na", "nas", "no", "nos", "o", "os", "ou", "para", "pela", "pelas",
    "pelo", "pelos", "por", "qual", "quais", "que", "quem", "sao", "se",
    "sem", "ser", "seu", "seus", "sobre", "sua", "suas", "tem", "um", "uma",
    "umas", "uns",
}


def default_db_path(data_dir: Path | None = None) -> Path:
    """Prefer full 487-episode DB when available, otherwise fall back to pilot DB."""
    base = Path(data_dir) if data_dir is not None else (ROOT_DIR / "data")
    full_db = base / "naruhodo_full.db"
    if full_db.is_file():
        return full_db
    return base / "naruhodo.db"


def normalize_pt(text: str | None) -> str:
    decomposed = unicodedata.normalize("NFD", (text or "").casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def tokenize_pt(query: str) -> list[str]:
    stripped = normalize_pt(query)
    tokens = re.findall(r"[a-z0-9]{2,}", stripped)
    content = [t for t in tokens if t not in PT_STOPWORDS]
    return content if content else tokens


def build_fts_queries(tokens: list[str]) -> list[tuple[str, str]]:
    """Return tiered (tier_name, fts_query) tuples from highest to lowest precision."""
    if not tokens:
        return []
    # Use prefix matching for Portuguese inflections (habito* matches habito/habitos)
    terms = [f"{t}*" if len(t) >= 4 else t for t in tokens]
    queries: list[tuple[str, str]] = []
    if 2 <= len(terms) <= 6:
        queries.append(("phrase", f"NEAR({' '.join(terms)}, 4)"))
    if len(terms) > 1:
        queries.append(("all", " AND ".join(terms)))
    queries.append(("any", " OR ".join(terms)))
    return queries


def _is_internal_naruhodo_ref(item: dict) -> bool:
    """Detect show-note links pointing to another Naruhodo episode (rather than an external paper/book)."""
    if item.get("doi"):
        return False
    raw = (item.get("raw_note_text") or item.get("excerpt") or "").strip().lower()
    url = (item.get("target_url") or "").strip().lower()
    if raw.startswith("naruhodo #") or raw.startswith("naruhodo#"):
        return True
    if "b9.com.br/shows/naruhodo" in url and ("naruhodo" in raw[:40]):
        return True
    return False


def _token_overlap_ratio(tokens: list[str], text: str | None) -> float:
    if not tokens or not text:
        return 0.0
    norm = normalize_pt(text)
    matched = sum(1 for t in tokens if (t in norm))
    return matched / len(tokens)


def passages_overlap(a: dict, b: dict, margin_sec: float = 15.0) -> bool:
    if a["recording_guid"] != b["recording_guid"]:
        return False
    a0, a1 = a.get("start_sec"), a.get("end_sec")
    b0, b1 = b.get("start_sec"), b.get("end_sec")
    if a0 is None or a1 is None or b0 is None or b1 is None:
        return False
    return (a0 - margin_sec) <= b1 and (b0 - margin_sec) <= a1


def _resolve_speaker_label(raw_speaker: str | None, mapping: dict[str, str] | None) -> str | None:
    if not raw_speaker:
        return None
    if not mapping:
        return raw_speaker
    parts = [p.strip() for p in raw_speaker.split("/")]
    resolved: list[str] = []
    seen: set[str] = set()
    for part in parts:
        label = mapping.get(part, part)
        if label not in seen:
            seen.add(label)
            resolved.append(label)
    return " / ".join(resolved)


class SearchEngine:
    def __init__(
        self,
        db_path: Path | None = None,
        embedder: Embedder | None = None,
        speaker_map_path: Path | None = None,
    ) -> None:
        self.db_path = Path(db_path) if db_path is not None else default_db_path()
        self._embedder = embedder
        self._speaker_map_path = (
            Path(speaker_map_path)
            if speaker_map_path is not None
            else (self.db_path.parent / "speaker_map.json")
        )
        self._speaker_map_mtime: float | None = None
        self._speaker_map_episodes: dict[str, dict[str, str]] = {}
        self._citations_path = self.db_path.parent / "citations_audited.json"
        self._citations_mtime: float | None = None
        self._cited_by_nodes: dict[int, set[int]] = {}

    def _get_cited_by_nodes(self) -> dict[int, set[int]]:
        """Map target graph_node_id -> set of citing source graph_node_ids (non-unverified edges)."""
        path = self._citations_path
        if not path.is_file():
            self._citations_mtime = None
            self._cited_by_nodes = {}
            return self._cited_by_nodes
        mtime = path.stat().st_mtime
        if self._citations_mtime == mtime:
            return self._cited_by_nodes
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            mapping: dict[int, set[int]] = {}
            for edge in payload.get("edges") or []:
                if edge.get("status") == "unverified":
                    continue
                src = edge.get("source_node")
                tgt = edge.get("target_node")
                if isinstance(src, int) and isinstance(tgt, int) and src != tgt:
                    mapping.setdefault(tgt, set()).add(src)
            self._cited_by_nodes = mapping
            self._citations_mtime = mtime
        except Exception:
            self._cited_by_nodes = {}
        return self._cited_by_nodes

    def _get_speaker_mappings(self) -> dict[str, dict[str, str]]:
        path = self._speaker_map_path
        if not path.is_file():
            self._speaker_map_mtime = None
            self._speaker_map_episodes = {}
            return self._speaker_map_episodes
        mtime = path.stat().st_mtime
        if self._speaker_map_mtime == mtime:
            return self._speaker_map_episodes
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            episodes = payload.get("episodes", {})
            parsed: dict[str, dict[str, str]] = {}
            for fid, info in episodes.items():
                if isinstance(info, dict) and isinstance(info.get("mapping"), dict):
                    parsed[str(fid)] = {str(k): str(v) for k, v in info["mapping"].items()}
            self._speaker_map_episodes = parsed
            self._speaker_map_mtime = mtime
        except Exception:
            self._speaker_map_episodes = {}
        return self._speaker_map_episodes

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.enable_load_extension(True)
        sqlite_vec.load(conn)
        conn.enable_load_extension(False)
        return conn

    def _get_embedder(self, conn: sqlite3.Connection) -> Embedder:
        if self._embedder is None:
            row = conn.execute("SELECT value FROM meta WHERE key = 'embed_model'").fetchone()
            model_name = row["value"] if row else DEFAULT_EMBED_MODEL
            self._embedder = FastEmbedMultilingual(model_name)
        return self._embedder

    def warmup(self) -> bool:
        """Load the embedding model eagerly so the first search does not pay cold-start latency."""
        if self._embedder is not None or not self.db_path.is_file():
            return False
        try:
            with self._connect() as conn:
                embedder = self._get_embedder(conn)
            embedder.embed_query("aquecimento")
            return True
        except Exception:
            return False

    def health(self) -> dict:
        if not self.db_path.is_file():
            return {"status": "missing_db", "db": str(self.db_path)}
        with self._connect() as conn:
            rec_count = conn.execute("SELECT COUNT(*) FROM recordings").fetchone()[0]
            pas_count = conn.execute("SELECT COUNT(*) FROM evidence WHERE kind='passage' AND is_boilerplate=0").fetchone()[0]
            ref_count = conn.execute("SELECT COUNT(*) FROM evidence WHERE kind='reference'").fetchone()[0]
            model_row = conn.execute("SELECT value FROM meta WHERE key = 'embed_model'").fetchone()
            return {
                "status": "ok",
                "db": str(self.db_path),
                "recordings": rec_count,
                "passages": pas_count,
                "references": ref_count,
                "embed_model": model_row["value"] if model_row else None,
            }

    def _lexical_candidates(
        self,
        conn: sqlite3.Connection,
        tokens: list[str],
        kind: str,
        limit: int = 160,
    ) -> tuple[list[int], set[int], set[int]]:
        fts_queries = build_fts_queries(tokens)
        if not fts_queries:
            return [], set(), set()
        ordered: list[int] = []
        seen: set[int] = set()
        phrase_ids: set[int] = set()
        all_ids: set[int] = set()
        for tier, fts_q in fts_queries:
            try:
                rows = conn.execute(
                    """
                    SELECT e.rowid
                    FROM evidence_fts
                    JOIN evidence e ON e.rowid = evidence_fts.rowid
                    WHERE evidence_fts MATCH ?
                      AND e.kind = ?
                      AND e.is_boilerplate = 0
                    ORDER BY bm25(evidence_fts, 1.0, 0.8)
                    LIMIT ?
                    """,
                    (fts_q, kind, limit),
                ).fetchall()
            except sqlite3.OperationalError:
                continue
            for r in rows:
                rid = int(r[0])
                if tier == "phrase":
                    phrase_ids.add(rid)
                    all_ids.add(rid)
                elif tier == "all":
                    all_ids.add(rid)
                if rid not in seen:
                    seen.add(rid)
                    ordered.append(rid)
        return ordered[:limit], phrase_ids, all_ids

    def _vector_candidates(
        self,
        conn: sqlite3.Connection,
        query_blob: bytes,
        kind: str,
        limit: int = 80,
    ) -> list[tuple[int, float]]:
        # Fetch a wider k across both kinds, then filter to the requested evidence kind
        total_k = min(600, max(limit * 3, 120))
        rows = conn.execute(
            """
            SELECT v.evidence_rowid, v.distance, e.kind, e.is_boilerplate
            FROM evidence_vec v
            JOIN evidence e ON e.rowid = v.evidence_rowid
            WHERE v.embedding MATCH ?
              AND k = ?
            ORDER BY v.distance
            """,
            (query_blob, total_k),
        ).fetchall()
        out: list[tuple[int, float]] = []
        for r in rows:
            if r["kind"] == kind and r["is_boilerplate"] == 0:
                out.append((int(r["evidence_rowid"]), float(r["distance"])))
                if len(out) >= limit:
                    break
        return out

    def _fetch_hits(self, conn: sqlite3.Connection, rowids: list[int]) -> dict[int, dict]:
        if not rowids:
            return {}
        placeholders = ",".join("?" for _ in rowids)
        rows = conn.execute(
            f"""
            SELECT
                e.rowid, e.evidence_id, e.recording_guid, e.kind,
                e.display_text, e.speaker, e.start_sec, e.end_sec,
                e.source_url, e.target_url, e.canonical_key, e.doi,
                e.uncertain, e.raw_note_text,
                r.episode_number, r.title AS episode_title, r.graph_node_id,
                r.media_url, r.show_note_url, r.pub_date, r.duration_sec,
                r.transcript_provenance
            FROM evidence e
            JOIN recordings r ON r.guid = e.recording_guid
            WHERE e.rowid IN ({placeholders})
            """,
            rowids,
        ).fetchall()

        # Count how many episodes cite each canonical_key for reverse lookup hints
        keys = sorted({r["canonical_key"] for r in rows if r["canonical_key"]})
        work_counts: dict[str, int] = {}
        if keys:
            k_ph = ",".join("?" for _ in keys)
            for cr in conn.execute(
                f"""
                SELECT canonical_key, COUNT(DISTINCT recording_guid) AS cnt
                FROM evidence
                WHERE kind = 'reference' AND canonical_key IN ({k_ph})
                GROUP BY canonical_key
                """,
                keys,
            ).fetchall():
                work_counts[cr["canonical_key"]] = int(cr["cnt"])

        speaker_maps = self._get_speaker_mappings()
        result: dict[int, dict] = {}
        for r in rows:
            ckey = r["canonical_key"]
            ep_num = r["episode_number"]
            raw_speaker = r["speaker"]
            ep_map = speaker_maps.get(str(ep_num)) if ep_num is not None else None
            resolved_speaker = _resolve_speaker_label(raw_speaker, ep_map) if r["kind"] == "passage" else raw_speaker
            raw_media = r["media_url"]
            media_url = direct_media_url(raw_media) if (r["kind"] == "passage" and raw_media) else None
            result[int(r["rowid"])] = {
                "evidence_id": r["evidence_id"],
                "recording_guid": r["recording_guid"],
                "evidence_kind": r["kind"],
                "episode_number": ep_num,
                "episode_title": r["episode_title"],
                "graph_node_id": r["graph_node_id"],
                "pub_date": r["pub_date"],
                "duration_sec": r["duration_sec"],
                "excerpt": r["display_text"],
                "raw_note_text": r["raw_note_text"],
                "speaker": resolved_speaker,
                "raw_speaker": raw_speaker,
                "start_sec": r["start_sec"],
                "end_sec": r["end_sec"],
                "media_url": media_url,
                "source_url": r["source_url"],
                "target_url": r["target_url"],
                "canonical_key": ckey,
                "doi": r["doi"],
                "uncertain": bool(r["uncertain"]),
                "provenance": r["transcript_provenance"] if r["kind"] == "passage" else "Publisher RSS show notes",
                "related_episodes_count": work_counts.get(ckey, 0) if ckey else 0,
            }
        return result

    def _speaker_matches(self, item: dict, speaker_filter: str) -> bool:
        needle = speaker_filter.casefold()
        resolved = (item.get("speaker") or "").casefold()
        raw = (item.get("raw_speaker") or "").casefold()
        return needle in resolved or needle in raw

    def _search_kind(
        self,
        conn: sqlite3.Connection,
        tokens: list[str],
        query_blob: bytes | None,
        kind: str,
        mode: str,
        limit: int,
        speaker: str | None = None,
        clean_query: str = "",
    ) -> list[dict]:
        active_speaker = (speaker or "").strip() if kind == "passage" else ""
        pool_limit = max(200, limit * 16) if kind == "passage" else max(120, limit * 10)

        if mode in ("hybrid", "lexical"):
            lex_ids, phrase_ids, all_ids = self._lexical_candidates(conn, tokens, kind, limit=pool_limit)
        else:
            lex_ids, phrase_ids, all_ids = [], set(), set()

        vec_pairs = (
            self._vector_candidates(conn, query_blob, kind, limit=pool_limit)
            if (mode in ("hybrid", "vector") and query_blob is not None)
            else []
        )

        rrf_k = 40.0
        w_lex = 1.0 if kind == "passage" else 1.15
        w_vec = 1.2 if kind == "passage" else 1.0

        scores: dict[int, float] = {}
        lex_rank_map: dict[int, int] = {}
        vec_rank_map: dict[int, int] = {}
        vec_sim_map: dict[int, float] = {}

        for rank, rid in enumerate(lex_ids, 1):
            lex_rank_map[rid] = rank
            scores[rid] = scores.get(rid, 0.0) + (w_lex / (rrf_k + rank))

        for rank, (rid, dist) in enumerate(vec_pairs, 1):
            vec_rank_map[rid] = rank
            vec_sim_map[rid] = round(1.0 - dist, 4)
            scores[rid] = scores.get(rid, 0.0) + (w_vec / (rrf_k + rank))

        # Precision tier boosts for multi-word exact phrase / proximity / all-terms matches
        if len(tokens) >= 2:
            for rid in list(scores.keys()):
                if rid in phrase_ids:
                    scores[rid] += 0.022
                elif rid in all_ids:
                    scores[rid] += 0.008

        ranked_ids = sorted(scores.keys(), key=lambda rid: scores[rid], reverse=True)
        if not ranked_ids:
            return []

        fetch_cap = min(len(ranked_ids), max(220, limit * 18))
        hit_map = self._fetch_hits(conn, ranked_ids[:fetch_cap])
        norm_clean_q = normalize_pt(clean_query)

        # Apply title-match & reference-quality rerank adjustments
        for rid, item in hit_map.items():
            title_ratio = _token_overlap_ratio(tokens, item.get("episode_title"))
            if title_ratio > 0:
                scores[rid] += 0.014 * title_ratio
            if kind == "passage" and len(tokens) >= 2 and norm_clean_q:
                norm_ex = normalize_pt(item.get("excerpt"))
                if norm_clean_q in norm_ex and rid not in phrase_ids:
                    scores[rid] += 0.018
            if kind == "reference" and _is_internal_naruhodo_ref(item):
                scores[rid] -= 0.018

        ranked_ids = [rid for rid in ranked_ids if rid in hit_map]
        ranked_ids.sort(key=lambda rid: scores[rid], reverse=True)

        if kind == "reference":
            selected_refs: list[dict] = []
            seen_ref_keys: set[str] = set()
            for rid in ranked_ids:
                item = hit_map[rid]
                dedup_key = (
                    (item.get("canonical_key") or "").strip().lower()
                    or normalize_pt((item.get("raw_note_text") or item.get("excerpt") or "")[:100]).strip()
                )
                if dedup_key and dedup_key in seen_ref_keys:
                    continue
                if dedup_key:
                    seen_ref_keys.add(dedup_key)
                item.pop("raw_speaker", None)
                item["scores"] = {
                    "rrf": round(scores[rid], 5),
                    "lexical_rank": lex_rank_map.get(rid),
                    "vector_rank": vec_rank_map.get(rid),
                    "cosine_sim": vec_sim_map.get(rid),
                }
                selected_refs.append(item)
                if len(selected_refs) >= limit:
                    break
            return selected_refs

        # Passage mode: group non-overlapping matching moments by episode so
        # (a) episodes with deep topical coverage rank above passing mentions, and
        # (b) the same episode never floods results as confusing duplicate cards.
        groups: dict[str, list[tuple[int, dict, float]]] = {}
        for rid in ranked_ids:
            item = hit_map[rid]
            if active_speaker and not self._speaker_matches(item, active_speaker):
                continue
            guid = str(item.get("recording_guid") or item.get("episode_number") or rid)
            bucket = groups.setdefault(guid, [])
            if any(passages_overlap(item, prev_item, margin_sec=25.0) for _, prev_item, _ in bucket):
                continue
            bucket.append((rid, item, scores[rid]))

        ranked_groups: list[tuple[float, str, list[tuple[int, dict, float]]]] = []
        for guid, entries in groups.items():
            entries.sort(key=lambda x: x[2], reverse=True)
            best_score = entries[0][2]
            # Check whether all query tokens are covered across this episode's matched passages
            if len(tokens) >= 2:
                combined_ep_text = normalize_pt(
                    (entries[0][1].get("episode_title") or "")
                    + " "
                    + " ".join(e[1].get("excerpt") or "" for e in entries[:10])
                )
                ep_covers_all = all(t in combined_ep_text for t in tokens)
            else:
                ep_covers_all = True

            # Count additional strong distinct moments in the same episode (topical depth)
            strong_extras = [
                e for e in entries[1:]
                if e[2] >= best_score * 0.45
                or (vec_rank_map.get(e[0]) is not None and vec_rank_map[e[0]] <= 80)
                or e[0] in all_ids
            ]
            # Reward episodes that cover ALL query terms and discuss the topic across multiple moments
            depth_weight = 0.0165 if ep_covers_all else 0.0055
            ep_all_bonus = 0.008 if (len(tokens) >= 2 and ep_covers_all and len(strong_extras) >= 2) else 0.0
            ep_score = best_score + ep_all_bonus + (depth_weight * math.log1p(len(strong_extras)))
            ranked_groups.append((ep_score, guid, entries))

        ranked_groups.sort(key=lambda g: g[0], reverse=True)

        # Citation-Aware Origin Boost: when >=2 OTHER top-matching episodes explicitly cite
        # a candidate episode in our audited citation graph (matching by graph_node_id so
        # two-part episodes like #346/#347 or #159/#160 share origin authority), boost the
        # foundational episode where the concept is originally presented/explained.
        cited_by_map = self._get_cited_by_nodes()
        group_citers: dict[str, list[int]] = {}
        if cited_by_map and len(ranked_groups) > 1:
            top_nodes: set[int] = set()
            for _sc, _g, ents in ranked_groups[:16]:
                it0 = ents[0][1]
                nid = it0.get("graph_node_id") if it0.get("graph_node_id") is not None else it0.get("episode_number")
                if isinstance(nid, int):
                    top_nodes.add(nid)
            boosted_groups: list[tuple[float, str, list[tuple[int, dict, float]]]] = []
            for ep_score, guid, ents in ranked_groups:
                it0 = ents[0][1]
                nid = it0.get("graph_node_id") if it0.get("graph_node_id") is not None else it0.get("episode_number")
                citers = sorted(
                    s for s in top_nodes
                    if isinstance(nid, int) and s != nid and s in cited_by_map.get(nid, ())
                )
                if len(citers) >= 2:
                    ep_score += 0.0175 * math.log1p(len(citers))
                    group_citers[guid] = citers
                boosted_groups.append((ep_score, guid, ents))
            ranked_groups = boosted_groups
            ranked_groups.sort(key=lambda g: g[0], reverse=True)

        selected: list[dict] = []
        for ep_score, guid, entries in ranked_groups[:limit]:
            best_rid, best_item, best_score = entries[0]
            # If an earlier moment in this episode is nearly as strong (within 15%) and starts
            # earlier, prefer it as primary so listeners start where the topic is introduced!
            primary_idx = 0
            if len(entries) > 1:
                near_top = [
                    (idx, e)
                    for idx, e in enumerate(entries[:6])
                    if e[2] >= best_score * 0.85 and e[1].get("start_sec") is not None
                ]
                if len(near_top) > 1:
                    near_top.sort(key=lambda pair: float(pair[1][1].get("start_sec") or 0.0))
                    primary_idx = near_top[0][0]

            p_rid, primary, _p_score = entries[primary_idx]
            # Pick the top 5 highest-scoring additional moments, then present them chronologically
            top_others = [e[1] for idx, e in enumerate(entries) if idx != primary_idx][:5]
            top_others.sort(key=lambda m: float(m.get("start_sec") or 0.0))
            other_moments = [
                {
                    "start_sec": m.get("start_sec"),
                    "end_sec": m.get("end_sec"),
                    "speaker": m.get("speaker"),
                    "excerpt": m.get("excerpt"),
                }
                for m in top_others
            ]

            primary.pop("raw_speaker", None)
            primary["matching_moments_count"] = len(entries)
            primary["other_moments"] = other_moments
            if guid in group_citers:
                primary["cited_by_matching_episodes"] = group_citers[guid][:6]
                primary["cited_by_matching_count"] = len(group_citers[guid])
            primary["scores"] = {
                "rrf": round(ep_score, 5),
                "passage_rrf": round(scores[p_rid], 5),
                "lexical_rank": lex_rank_map.get(p_rid),
                "vector_rank": vec_rank_map.get(p_rid),
                "cosine_sim": vec_sim_map.get(p_rid),
                "episode_moments": len(entries),
            }
            selected.append(primary)
        return selected

    def search(
        self,
        query: str,
        mode: str = "hybrid",
        limit: int = 10,
        speaker: str | None = None,
    ) -> dict:
        clean_q = (query or "").strip()
        clean_speaker = (speaker or "").strip() or None
        if mode not in ("hybrid", "lexical", "vector"):
            raise ValueError(f"Unsupported mode: {mode}")
        if not clean_q:
            return {
                "query": "",
                "mode": mode,
                "speaker": clean_speaker,
                "passages": [],
                "references": [],
            }

        tokens = tokenize_pt(clean_q)
        with self._connect() as conn:
            query_blob: bytes | None = None
            if mode in ("hybrid", "vector"):
                embedder = self._get_embedder(conn)
                query_blob = pack_f32(embedder.embed_query(clean_q))

            passages = self._search_kind(
                conn, tokens, query_blob, "passage", mode, limit, speaker=clean_speaker, clean_query=clean_q
            )
            references = self._search_kind(
                conn, tokens, query_blob, "reference", mode, limit, speaker=None, clean_query=clean_q
            )

        return {
            "query": clean_q,
            "mode": mode,
            "speaker": clean_speaker,
            "passages": passages,
            "references": references,
        }

    def lookup_work(self, canonical_key: str) -> dict:
        key = (canonical_key or "").strip()
        if not key:
            return {"canonical_key": "", "episodes": []}
        if not self.db_path.is_file():
            return {"canonical_key": key, "episodes": []}
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    e.evidence_id, e.display_text, e.raw_note_text, e.source_url,
                    e.target_url, e.doi, e.uncertain,
                    r.episode_number, r.title AS episode_title, r.graph_node_id, r.pub_date
                FROM evidence e
                JOIN recordings r ON r.guid = e.recording_guid
                WHERE e.kind = 'reference' AND e.canonical_key = ?
                ORDER BY r.episode_number ASC
                """,
                (key,),
            ).fetchall()
        return {
            "canonical_key": key,
            "episodes": [dict(r) for r in rows],
        }

    def get_recording_bundle(
        self,
        *,
        episode_number: int | None = None,
        guid: str | None = None,
        graph_node_id: int | None = None,
    ) -> dict | None:
        """Fetch recording row and its references from SQLite if indexed."""
        if not self.db_path.is_file():
            return None
        with self._connect() as conn:
            row = None
            if guid:
                row = conn.execute("SELECT * FROM recordings WHERE guid = ?", (guid,)).fetchone()
            if row is None and episode_number is not None:
                row = conn.execute(
                    "SELECT * FROM recordings WHERE episode_number = ? LIMIT 1",
                    (episode_number,),
                ).fetchone()
            if row is None and graph_node_id is not None:
                row = conn.execute(
                    "SELECT * FROM recordings WHERE graph_node_id = ? ORDER BY episode_number ASC LIMIT 1",
                    (graph_node_id,),
                ).fetchone()
            if row is None:
                return None

            rec = dict(row)
            rec["raw_enclosure_url"] = rec.get("media_url") or ""
            rec["media_url"] = direct_media_url(rec.get("media_url") or "")

            refs = conn.execute(
                """
                SELECT evidence_id, display_text, raw_note_text, source_url,
                       target_url, canonical_key, doi, uncertain
                FROM evidence
                WHERE recording_guid = ? AND kind = 'reference'
                ORDER BY rowid ASC
                """,
                (rec["guid"],),
            ).fetchall()
            passage_count = conn.execute(
                "SELECT COUNT(*) FROM evidence WHERE recording_guid = ? AND kind = 'passage' AND is_boilerplate = 0",
                (rec["guid"],),
            ).fetchone()[0]
            rec["references"] = [
                {**dict(r), "uncertain": bool(r["uncertain"])} for r in refs
            ]
            rec["indexed_passages"] = int(passage_count)
            return rec

    def get_references_for_recordings(self, guids: list[str]) -> list[dict]:
        """Fetch all show-note references across a set of recording GUIDs."""
        clean_guids = [g for g in guids if g]
        if not clean_guids or not self.db_path.is_file():
            return []
        placeholders = ",".join("?" for _ in clean_guids)
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT
                    e.evidence_id, e.display_text, e.raw_note_text, e.source_url,
                    e.target_url, e.canonical_key, e.doi, e.uncertain,
                    r.episode_number, r.title AS episode_title, r.graph_node_id
                FROM evidence e
                JOIN recordings r ON r.guid = e.recording_guid
                WHERE e.kind = 'reference' AND e.recording_guid IN ({placeholders})
                ORDER BY r.episode_number ASC, e.rowid ASC
                """,
                clean_guids,
            ).fetchall()
        return [{**dict(r), "uncertain": bool(r["uncertain"])} for r in rows]
