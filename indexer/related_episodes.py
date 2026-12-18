#!/usr/bin/env python3
"""Discover semantically related Naruhodo episodes that do NOT explicitly cite each other.

Uses passage embeddings stored in SQLite (sqlite-vec) to compute:
1. Episode-to-episode cosine similarity (mean-pooled passage embeddings + top-k passage bridging).
2. The exact top bridging passage pairs (with timestamps & excerpts) explaining WHY two episodes
   are thematically related even without an explicit citation edge in edges.csv.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
import sqlite3
import struct

import numpy as np
import sqlite_vec


def load_citation_pairs(edges_csv: Path) -> set[tuple[int, int]]:
    pairs: set[tuple[int, int]] = set()
    with edges_csv.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            a = int(row["ep"].strip())
            b = int(row["referencia"].strip())
            pairs.add((a, b))
            pairs.add((b, a))
    return pairs


def unpack_f32(blob: bytes) -> np.ndarray:
    n = len(blob) // 4
    return np.asarray(struct.unpack(f"<{n}f", blob), dtype=np.float32)


def compute_related_episodes(
    db_path: Path,
    edges_csv: Path,
    top_pairs: int = 20,
    top_bridges_per_pair: int = 2,
) -> dict:
    cited_undirected = load_citation_pairs(edges_csv)

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.enable_load_extension(True)
    sqlite_vec.load(conn)
    conn.enable_load_extension(False)

    rows = conn.execute(
        """
        SELECT
            e.rowid, e.evidence_id, e.display_text, e.start_sec, e.end_sec, e.speaker,
            r.episode_number, r.title, r.graph_node_id,
            v.embedding
        FROM evidence e
        JOIN recordings r ON r.guid = e.recording_guid
        JOIN evidence_vec v ON v.evidence_rowid = e.rowid
        WHERE e.kind = 'passage' AND e.is_boilerplate = 0
        ORDER BY r.episode_number, e.start_sec
        """
    ).fetchall()
    conn.close()

    by_ep: dict[int, dict] = {}
    for r in rows:
        ep = int(r["episode_number"])
        entry = by_ep.setdefault(
            ep,
            {
                "episode_number": ep,
                "title": r["title"],
                "graph_node_id": r["graph_node_id"],
                "passages": [],
                "vecs": [],
            },
        )
        vec = unpack_f32(r["embedding"])
        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec = vec / norm
        entry["passages"].append({
            "evidence_id": r["evidence_id"],
            "start_sec": r["start_sec"],
            "end_sec": r["end_sec"],
            "speaker": r["speaker"],
            "excerpt": r["display_text"],
        })
        entry["vecs"].append(vec)

    ep_nums = sorted(by_ep.keys())
    ep_mats: dict[int, np.ndarray] = {}
    ep_means: dict[int, np.ndarray] = {}
    for ep in ep_nums:
        mat = np.vstack(by_ep[ep]["vecs"])
        ep_mats[ep] = mat
        mean = mat.mean(axis=0)
        mnorm = float(np.linalg.norm(mean))
        ep_means[ep] = mean / mnorm if mnorm > 0 else mean

    # Score every unordered pair of distinct episodes (excluding multipart siblings sharing graph_node_id)
    candidates = []
    for i, ep_a in enumerate(ep_nums):
        node_a = by_ep[ep_a]["graph_node_id"]
        for ep_b in ep_nums[i + 1 :]:
            node_b = by_ep[ep_b]["graph_node_id"]
            if node_a is not None and node_a == node_b:
                continue  # Same multipart discussion (e.g. #159 and #160)

            has_citation = (
                (ep_a, ep_b) in cited_undirected
                or (node_a is not None and node_b is not None and (node_a, node_b) in cited_undirected)
            )

            # Passage-to-passage cosine similarity matrix [Na x Nb]
            sim_mat = ep_mats[ep_a] @ ep_mats[ep_b].T
            flat_idx = np.argsort(sim_mat.ravel())[::-1]

            bridges = []
            used_a: set[int] = set()
            used_b: set[int] = set()
            for fidx in flat_idx:
                ia, ib = divmod(int(fidx), sim_mat.shape[1])
                if ia in used_a or ib in used_b:
                    continue
                used_a.add(ia)
                used_b.add(ib)
                bridges.append({
                    "cosine_sim": round(float(sim_mat[ia, ib]), 4),
                    "passage_a": by_ep[ep_a]["passages"][ia],
                    "passage_b": by_ep[ep_b]["passages"][ib],
                })
                if len(bridges) >= top_bridges_per_pair:
                    break

            mean_sim = float(ep_means[ep_a] @ ep_means[ep_b])
            max_bridge_sim = bridges[0]["cosine_sim"] if bridges else 0.0
            # Blend episode-level theme similarity with strongest passage-level bridge
            combined = round(0.5 * mean_sim + 0.5 * max_bridge_sim, 4)

            candidates.append({
                "ep_a": ep_a,
                "title_a": by_ep[ep_a]["title"],
                "node_a": node_a,
                "ep_b": ep_b,
                "title_b": by_ep[ep_b]["title"],
                "node_b": node_b,
                "has_citation_edge": has_citation,
                "combined_score": combined,
                "mean_episode_sim": round(mean_sim, 4),
                "max_bridge_sim": max_bridge_sim,
                "bridges": bridges,
            })

    candidates.sort(key=lambda c: c["combined_score"], reverse=True)
    uncited = [c for c in candidates if not c["has_citation_edge"]]

    return {
        "episodes_analyzed": len(ep_nums),
        "total_pairs": len(candidates),
        "uncited_related_top": uncited[:top_pairs],
        "all_related_top": candidates[:top_pairs],
    }


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    report = compute_related_episodes(root / "data/naruhodo.db", root / "public/data/edges.csv")
    out = root / "data/related_episodes_pilot.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"=== TOP SEMANTICALLY RELATED EPISODE PAIRS WITHOUT CITATION EDGES ({report['episodes_analyzed']} eps) ===")
    for rank, pair in enumerate(report["uncited_related_top"][:10], 1):
        print(
            f"{rank:2d}. #{pair['ep_a']} <-> #{pair['ep_b']} | "
            f"score={pair['combined_score']:.3f} (ep={pair['mean_episode_sim']:.3f}, bridge={pair['max_bridge_sim']:.3f})"
        )
        print(f"    A: {pair['title_a']}")
        print(f"    B: {pair['title_b']}")
        if pair["bridges"]:
            b = pair["bridges"][0]
            ma, sa = divmod(int(b["passage_a"]["start_sec"]), 60)
            mb, sb = divmod(int(b["passage_b"]["start_sec"]), 60)
            print(f"    Bridge [{ma:02d}:{sa:02d}]: {b['passage_a']['excerpt'][:115]}...")
            print(f"       <-> [{mb:02d}:{sb:02d}]: {b['passage_b']['excerpt'][:115]}...")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
