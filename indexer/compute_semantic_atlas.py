#!/usr/bin/env python3
"""Compute 487x487 uncited semantic bridges (related_episodes_full.json) and 2D UMAP+HDBSCAN Atlas + Theme River."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re
import sqlite3
import time

import numpy as np
from sklearn.cluster import HDBSCAN, KMeans
from sklearn.feature_extraction.text import TfidfVectorizer
import umap

from indexer.catalog import direct_media_url, load_graph_nodes, resolve_graph_node_id


YEAR_RE = re.compile(r"\b(20\d{2})\b")
PT_STOPWORDS = {
    "a", "as", "o", "os", "um", "uma", "uns", "umas", "de", "da", "do", "das", "dos",
    "em", "na", "no", "nas", "nos", "por", "para", "pra", "com", "sem", "sob", "sobre",
    "entre", "que", "se", "nao", "não", "mais", "menos", "muito", "muita", "como", "quando",
    "onde", "quem", "qual", "quais", "porque", "por", "existe", "existem", "pode", "podem",
    "podemos", "ser", "esta", "está", "estao", "estão", "sao", "são", "tem", "têm", "ter",
    "faz", "fazer", "falam", "fala", "naruhodo", "parte", "episodio", "episódio", "extra",
    "pessoas", "coisas", "coisa", "gente", "voce", "você", "nosso", "nossa", "seu", "sua",
    "seus", "suas", "isso", "isto", "esse", "essa", "esses", "essas", "pelo", "pela",
    "pelos", "pelas", "ao", "aos", "ou", "e", "mas", "tambem", "também", "ja", "já",
    "so", "só", "ate", "até", "mesmo", "mesma", "todo", "toda", "todos", "todas",
    "realmente", "verdade", "funciona", "funcionam", "ajuda", "ajudam", "melhor", "pior",
    "bom", "boa", "mal", "mau", "grande", "pequeno", "diferenca", "diferença", "tipo",
    "tipos", "vez", "vezes", "aqui", "ali", "la", "lá", "vai", "vão", "vao", "foi",
    "era", "seria", "deve", "devem", "precisa", "precisamos", "consegue", "conseguem",
    "acontece", "acontecem", "significa", "porque", "quê", "que",
}


def _extract_year(pub_date: str | None) -> int | None:
    m = YEAR_RE.search(str(pub_date or ""))
    return int(m.group(1)) if m else None


def _load_cited_pairs(edges_csv: Path, audited_json: Path) -> set[tuple[int, int]]:
    cited: set[tuple[int, int]] = set()
    if edges_csv.is_file():
        with edges_csv.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                s = (row.get("ep") or "").strip()
                t = (row.get("referencia") or "").strip()
                if s.isdigit() and t.isdigit():
                    a, b = int(s), int(t)
                    cited.add((min(a, b), max(a, b)))
    if audited_json.is_file():
        doc = json.loads(audited_json.read_text(encoding="utf-8"))
        for e in doc.get("edges") or []:
            s, t = e.get("source_node"), e.get("target_node")
            if s is not None and t is not None:
                a, b = int(s), int(t)
                cited.add((min(a, b), max(a, b)))
    return cited


def _load_boilerplate_set(db_path: Path) -> set[str]:
    conn = sqlite3.connect(str(db_path))
    rows = conn.execute(
        "SELECT evidence_id FROM evidence WHERE kind = 'passage' AND is_boilerplate = 1"
    ).fetchall()
    conn.close()
    return {r[0] for r in rows}


CURATED_CLUSTER_LABELS: dict[int, str] = {
    6: "Emoções & Relações",
    1: "Sociedade, Crises & Decisões",
    7: "Comportamento & Evolução",
    0: "Saúde, Alimentação & Hábitos",
    4: "Corpo, Sono & Fisiologia",
    9: "Método Científico & Pseudociência",
    8: "Cérebro, Memória & Mitos",
    2: "Mente, Inteligência & Cultura",
    5: "Desafios, Lógica & Enigmas",
    3: "Especiais Prêmio IgNobel",
}


def apply_curated_cluster_labels(atlas_path: Path, topics_path: Path) -> dict:
    """Replace auto-generated c-TF-IDF labels in place without re-running UMAP/KMeans."""
    atlas_doc = json.loads(atlas_path.read_text(encoding="utf-8"))
    clusters = atlas_doc.get("clusters") or []
    points = atlas_doc.get("points") or []

    updated_clusters = 0
    for c in clusters:
        cid = int(c["id"])
        if cid in CURATED_CLUSTER_LABELS:
            c["label"] = CURATED_CLUSTER_LABELS[cid]
            updated_clusters += 1

    updated_points = 0
    for p in points:
        cid = int(p.get("cluster_id", -1))
        if cid in CURATED_CLUSTER_LABELS:
            p["cluster_label"] = CURATED_CLUSTER_LABELS[cid]
            updated_points += 1

    atlas_path.write_text(json.dumps(atlas_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    years = sorted({int(p["year"]) for p in points if p.get("year") is not None})
    top_clusters = sorted(
        [c for c in clusters if int(c["id"]) >= 0],
        key=lambda c: -int(c.get("count", 0)),
    )
    series = []
    for c in top_clusters:
        cid = int(c["id"])
        yr_counts = Counter(
            int(p["year"]) for p in points if int(p.get("cluster_id", -1)) == cid and p.get("year") is not None
        )
        series.append({
            "id": cid,
            "label": c["label"],
            "counts": [int(yr_counts.get(y, 0)) for y in years],
        })
    topics_doc = {"years": years, "series": series}
    topics_path.write_text(json.dumps(topics_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return {
        "clusters_updated": updated_clusters,
        "points_updated": updated_points,
        "topics_series": len(series),
        "missing_ids": sorted(
            {int(c["id"]) for c in clusters if int(c["id"]) >= 0 and int(c["id"]) not in CURATED_CLUSTER_LABELS}
        ),
    }


def _label_clusters_ctfidf(
    cluster_ids: np.ndarray,
    titles: list[str],
    concepts_by_idx: list[list[str]],
) -> dict[int, dict]:
    docs_by_c: dict[int, list[str]] = defaultdict(list)
    counts_by_c: Counter[int] = Counter()
    for idx, cid in enumerate(cluster_ids):
        c = int(cid)
        counts_by_c[c] += 1
        if c < 0:
            continue
        clean_t = re.sub(r"^Naruhodo\s*#?\d+\s*[-–—:]?\s*", "", titles[idx], flags=re.IGNORECASE)
        extra = " ".join(concepts_by_idx[idx][:2])
        docs_by_c[c].append(f"{clean_t} {clean_t} {extra}")

    valid_cids = sorted(docs_by_c.keys())
    cluster_meta: dict[int, dict] = {}
    if not valid_cids:
        return cluster_meta

    corpus = [" ".join(docs_by_c[c]) for c in valid_cids]
    vec = TfidfVectorizer(
        lowercase=True,
        token_pattern=r"(?u)\b[a-zA-ZáàâãéêíóôõúçÁÀÂÃÉÊÍÓÔÕÚÇ]{3,}\b",
        stop_words=list(PT_STOPWORDS),
        ngram_range=(1, 2),
        max_features=2000,
    )
    tfidf = vec.fit_transform(corpus)
    terms = np.array(vec.get_feature_names_out())

    for row_i, cid in enumerate(valid_cids):
        scores = tfidf[row_i].toarray().ravel()
        top_idx = np.argsort(-scores)[:8]
        kws: list[str] = []
        for ti in top_idx:
            if scores[ti] <= 0:
                continue
            w = str(terms[ti])
            # Avoid redundant unigram if already covered by bigram
            if not any(w in existing or existing in w for existing in kws):
                kws.append(w)
            if len(kws) >= 3:
                break
        label = " · ".join(k.capitalize() for k in kws[:3]) if kws else f"Tema {cid + 1}"
        cluster_meta[cid] = {
            "id": cid,
            "label": label,
            "count": int(counts_by_c[cid]),
            "keywords": kws,
        }

    if -1 in counts_by_c:
        cluster_meta[-1] = {
            "id": -1,
            "label": "Transversais / Diversos",
            "count": int(counts_by_c[-1]),
            "keywords": ["interdisciplinar"],
        }
    return cluster_meta


def compute_all(
    catalog_path: Path,
    nodes_csv_path: Path,
    edges_csv_path: Path,
    audited_json_path: Path,
    manifest_jsonl: Path,
    embeddings_npy: Path,
    db_path: Path,
    enriched_dir: Path,
    related_out: Path,
    atlas_out: Path,
    topics_out: Path,
) -> dict:
    t0 = time.monotonic()
    raw_cat = json.loads(catalog_path.read_text(encoding="utf-8"))
    catalog_rows = raw_cat["episodes"] if isinstance(raw_cat, dict) and "episodes" in raw_cat else raw_cat
    nodes_by_id, nodes_by_norm = load_graph_nodes(nodes_csv_path)
    cited_pairs = _load_cited_pairs(edges_csv_path, audited_json_path)
    bp_ev_ids = _load_boilerplate_set(db_path)

    mat = np.load(embeddings_npy)
    passages_by_fid: dict[str, list[tuple[dict, np.ndarray]]] = defaultdict(list)

    with manifest_jsonl.open(encoding="utf-8") as fh:
        for row_idx, line in enumerate(fh):
            r = json.loads(line)
            if r["row_type"] != "passage":
                continue
            ev_id = f"passage:{r['guid']}:{r['index']}"
            if r.get("is_boilerplate") or ev_id in bp_ev_ids:
                continue
            passages_by_fid[str(r["file_id"])].append((r, mat[row_idx].astype(np.float32)))

    # Build ordered episode metadata & L2-normalized centroids
    ep_list: list[dict] = []
    centroids: list[np.ndarray] = []
    ep_passage_vecs: list[np.ndarray] = []
    ep_passage_meta: list[list[dict]] = []
    concepts_by_idx: list[list[str]] = []

    for rec in catalog_rows:
        fid = str(rec["file_id"])
        p_entries = passages_by_fid.get(fid)
        if not p_entries:
            continue
        p_vecs = np.vstack([v for _, v in p_entries])
        centroid = p_vecs.mean(axis=0)
        norm = float(np.linalg.norm(centroid))
        if norm > 0:
            centroid = centroid / norm

        title = str(rec.get("title") or "").strip()
        ep_num = rec.get("number")
        gnode = resolve_graph_node_id(ep_num, title, nodes_by_id, nodes_by_norm)
        year = _extract_year(rec.get("pub_date"))
        media_url = direct_media_url(str(rec.get("enclosure") or ""))

        enr_path = enriched_dir / f"{fid}.json"
        premise = ""
        concepts: list[str] = []
        if enr_path.is_file():
            enr = json.loads(enr_path.read_text(encoding="utf-8"))
            premise = str(enr.get("premise") or "")
            concepts = list(enr.get("concepts") or [])

        ep_list.append({
            "file_id": fid,
            "episode_number": ep_num,
            "graph_node_id": gnode,
            "title": title,
            "year": year,
            "media_url": media_url,
            "summary": premise,
            "passage_count": len(p_entries),
        })
        centroids.append(centroid)
        ep_passage_vecs.append(p_vecs)
        ep_passage_meta.append([m for m, _ in p_entries])
        concepts_by_idx.append(concepts)

    C_raw = np.vstack(centroids).astype(np.float32)  # (N, 1024)
    n_eps = C_raw.shape[0]
    # All-but-the-Top mean-centering removes E5-large's shared podcast isotropy cone,
    # unlocking crisp topic islands in UMAP+HDBSCAN and high-precision thematic bridges!
    corpus_mean = C_raw.mean(axis=0, keepdims=True)
    C = C_raw - corpus_mean
    C /= np.maximum(1e-8, np.linalg.norm(C, axis=1, keepdims=True))

    sim_matrix = C @ C.T  # centered cosine similarity in [-1, 1]
    np.fill_diagonal(sim_matrix, -1.0)

    # Center passage vectors by the same podcast mean for passage-pair bridge scoring
    centered_passage_vecs: list[np.ndarray] = []
    for p_vecs in ep_passage_vecs:
        cp = p_vecs - corpus_mean
        cp /= np.maximum(1e-8, np.linalg.norm(cp, axis=1, keepdims=True))
        centered_passage_vecs.append(cp)

    # =====================================================================
    # PART A: 487x487 UNCITED SEMANTIC BRIDGES (related_episodes_full.json)
    # =====================================================================
    candidate_pairs: set[tuple[int, int]] = set()
    for i in range(n_eps):
        top_js = np.argsort(-sim_matrix[i])[:10]
        for j in top_js:
            a, b = (i, int(j)) if i < int(j) else (int(j), i)
            if a == b:
                continue
            ga, gb = ep_list[a]["graph_node_id"], ep_list[b]["graph_node_id"]
            if ga is None or gb is None or ga == gb:
                continue
            if (min(ga, gb), max(ga, gb)) in cited_pairs:
                continue
            if float(sim_matrix[a, b]) >= 0.42:
                candidate_pairs.add((a, b))

    scored_bridges: list[dict] = []
    for a, b in candidate_pairs:
        c_sim = float(sim_matrix[a, b])
        pa_mat = centered_passage_vecs[a]
        pb_mat = centered_passage_vecs[b]
        p_sim = pa_mat @ pb_mat.T  # centered cosine similarity (Pa, Pb)
        raw_p_sim = ep_passage_vecs[a] @ ep_passage_vecs[b].T

        # Pick top-3 distinct passage-pair bridges
        flat_idx = np.argsort(-p_sim.ravel())[:18]
        used_a: set[int] = set()
        used_b: set[int] = set()
        bridges = []
        for fi in flat_idx:
            ia, ib = divmod(int(fi), p_sim.shape[1])
            if ia in used_a or ib in used_b:
                continue
            sc_centered = float(p_sim[ia, ib])
            if sc_centered < 0.35:
                break
            used_a.add(ia)
            used_b.add(ib)
            ma = ep_passage_meta[a][ia]
            mb = ep_passage_meta[b][ib]
            bridges.append({
                "cosine_sim": round(float(raw_p_sim[ia, ib]), 4),
                "centered_sim": round(sc_centered, 4),
                "passage_a": {
                    "file_id": ep_list[a]["file_id"],
                    "start_sec": ma["start_sec"],
                    "end_sec": ma["end_sec"],
                    "speaker": ma.get("speaker"),
                    "excerpt": ma["display_text"][:260],
                    "media_url": ep_list[a]["media_url"],
                },
                "passage_b": {
                    "file_id": ep_list[b]["file_id"],
                    "start_sec": mb["start_sec"],
                    "end_sec": mb["end_sec"],
                    "speaker": mb.get("speaker"),
                    "excerpt": mb["display_text"][:260],
                    "media_url": ep_list[b]["media_url"],
                },
            })
            if len(bridges) >= 3:
                break

        if not bridges:
            continue
        top_p_centered = bridges[0]["centered_sim"]
        # Map centered combined similarity cleanly to intuitive [0, 1] display score
        combined = round(0.55 * c_sim + 0.45 * top_p_centered, 4)
        scored_bridges.append({
            "source_node": ep_list[a]["graph_node_id"],
            "target_node": ep_list[b]["graph_node_id"],
            "ep_a": ep_list[a]["episode_number"] or ep_list[a]["file_id"],
            "ep_b": ep_list[b]["episode_number"] or ep_list[b]["file_id"],
            "title_a": ep_list[a]["title"],
            "title_b": ep_list[b]["title"],
            "media_url_a": ep_list[a]["media_url"],
            "media_url_b": ep_list[b]["media_url"],
            "centroid_sim": round(c_sim, 4),
            "combined_score": combined,
            "has_citation_edge": False,
            "bridges": bridges,
        })

    scored_bridges.sort(key=lambda x: -x["combined_score"])
    # Balance degree so no single episode monopolizes all top bridges (max 5 per node, keep top 220)
    selected_bridges: list[dict] = []
    deg: Counter[int] = Counter()
    seen_node_pairs: set[tuple[int, int]] = set()
    for item in scored_bridges:
        na, nb = int(item["source_node"]), int(item["target_node"])
        pair_key = (min(na, nb), max(na, nb))
        if pair_key in seen_node_pairs:
            continue
        if deg[na] >= 5 or deg[nb] >= 5:
            continue
        seen_node_pairs.add(pair_key)
        deg[na] += 1
        deg[nb] += 1
        selected_bridges.append(item)
        if len(selected_bridges) >= 220:
            break

    related_doc = {
        "summary": {
            "episodes_compared": n_eps,
            "explicit_citations_excluded": len(cited_pairs),
            "uncited_bridges_selected": len(selected_bridges),
            "top_combined_score": selected_bridges[0]["combined_score"] if selected_bridges else 0.0,
        },
        "edges": selected_bridges,
    }
    related_out.write_text(json.dumps(related_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    # =====================================================================
    # PART B: 2D UMAP + HDBSCAN SEMANTIC ATLAS & 2016–2026 THEME RIVER
    # =====================================================================
    reducer_2d = umap.UMAP(
        n_components=2,
        n_neighbors=15,
        min_dist=0.14,
        metric="cosine",
        random_state=42,
    )
    coords_2d = reducer_2d.fit_transform(C)

    reducer_cl = umap.UMAP(
        n_components=10,
        n_neighbors=15,
        min_dist=0.0,
        metric="cosine",
        random_state=42,
    )
    coords_cl = reducer_cl.fit_transform(C)

    hdb = HDBSCAN(min_cluster_size=12, min_samples=4)
    labels = hdb.fit_predict(coords_cl)
    n_found = len({int(x) for x in labels if int(x) >= 0})
    cluster_method = "umap+hdbscan"
    if n_found < 6:
        km = KMeans(n_clusters=10, random_state=42, n_init=10)
        labels = km.fit_predict(coords_cl)
        cluster_method = "umap+kmeans10"

    cluster_meta = _label_clusters_ctfidf(labels, [e["title"] for e in ep_list], concepts_by_idx)

    # Normalize 2D coordinates to [-1, 1] for crisp canvas framing
    xs = coords_2d[:, 0]
    ys = coords_2d[:, 1]
    xs_n = 2.0 * (xs - xs.min()) / max(1e-6, xs.max() - xs.min()) - 1.0
    ys_n = 2.0 * (ys - ys.min()) / max(1e-6, ys.max() - ys.min()) - 1.0

    points = []
    for idx, ep in enumerate(ep_list):
        cid = int(labels[idx])
        cinfo = cluster_meta.get(cid, {"label": f"Tema {cid + 1}"})
        points.append({
            "file_id": ep["file_id"],
            "episode_number": ep["episode_number"],
            "graph_node_id": ep["graph_node_id"],
            "title": ep["title"],
            "year": ep["year"],
            "x": round(float(xs_n[idx]), 4),
            "y": round(float(ys_n[idx]), 4),
            "cluster_id": cid,
            "cluster_label": cinfo["label"],
            "summary": ep["summary"],
            "media_url": ep["media_url"],
        })

    ordered_clusters = [cluster_meta[k] for k in sorted(cluster_meta.keys()) if k >= 0]
    if -1 in cluster_meta:
        ordered_clusters.append(cluster_meta[-1])

    atlas_doc = {
        "summary": {
            "episodes": len(points),
            "clusters": len([c for c in ordered_clusters if c["id"] >= 0]),
            "method": cluster_method,
        },
        "clusters": ordered_clusters,
        "points": points,
    }
    atlas_out.write_text(json.dumps(atlas_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    # 2016–2026 Topics Over Time (Theme River)
    years = sorted({p["year"] for p in points if p["year"] is not None})
    top_clusters = sorted(
        [c for c in ordered_clusters if c["id"] >= 0],
        key=lambda c: -c["count"],
    )[:10]
    series = []
    for c in top_clusters:
        yr_counts = Counter(p["year"] for p in points if p["cluster_id"] == c["id"] and p["year"] is not None)
        series.append({
            "id": c["id"],
            "label": CURATED_CLUSTER_LABELS.get(int(c["id"]), c["label"]),
            "counts": [int(yr_counts.get(y, 0)) for y in years],
        })
    topics_doc = {
        "years": years,
        "series": series,
    }
    topics_out.write_text(json.dumps(topics_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "episodes_mapped": len(points),
        "uncited_bridges": len(selected_bridges),
        "top_bridge": (
            f"#{selected_bridges[0]['ep_a']} <-> #{selected_bridges[0]['ep_b']} ({selected_bridges[0]['combined_score']})"
            if selected_bridges
            else None
        ),
        "atlas_method": cluster_method,
        "clusters": len([c for c in ordered_clusters if c["id"] >= 0]),
        "noise_points": cluster_meta.get(-1, {}).get("count", 0),
        "years_span": f"{years[0]}..{years[-1]}" if years else "",
        "elapsed_seconds": round(time.monotonic() - t0, 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=Path("data/catalog_full.json"))
    parser.add_argument("--nodes", type=Path, default=Path("public/data/nodes.csv"))
    parser.add_argument("--edges", type=Path, default=Path("public/data/edges.csv"))
    parser.add_argument("--audited", type=Path, default=Path("data/citations_audited.json"))
    parser.add_argument("--manifest", type=Path, default=Path("data/track_d_texts.jsonl"))
    parser.add_argument("--embeddings", type=Path, default=Path("data/track_d_embeddings_f16.npy"))
    parser.add_argument("--db", type=Path, default=Path("data/naruhodo_full.db"))
    parser.add_argument("--enriched-dir", type=Path, default=Path("data/enriched"))
    parser.add_argument("--related-out", type=Path, default=Path("data/related_episodes_full.json"))
    parser.add_argument("--atlas-out", type=Path, default=Path("data/atlas_episodes.json"))
    parser.add_argument("--topics-out", type=Path, default=Path("data/topics_over_time.json"))
    parser.add_argument(
        "--apply-curated-labels",
        action="store_true",
        help="Update cluster labels in atlas_episodes.json and rebuild topics_over_time.json in place.",
    )
    args = parser.parse_args()

    if args.apply_curated_labels:
        result = apply_curated_cluster_labels(args.atlas_out, args.topics_out)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    stats = compute_all(
        args.catalog,
        args.nodes,
        args.edges,
        args.audited,
        args.manifest,
        args.embeddings,
        args.db,
        args.enriched_dir,
        args.related_out,
        args.atlas_out,
        args.topics_out,
    )
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
