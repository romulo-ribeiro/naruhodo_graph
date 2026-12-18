#!/usr/bin/env python3
"""Extract shared-bibliography (co-citation) edges across all Naruhodo RSS show notes.

Parses all recordings in data/rss_full_notes.json using indexer/notes.py, filters out
internal Naruhodo self-links and recurring promo links, collapses multipart recordings
onto their shared graph_node_id, and writes data/cocitations.json matching docs/CONTRACTS.md.
"""

from __future__ import annotations

from itertools import combinations
import json
from pathlib import Path
import re
from typing import Any

from indexer.catalog import GraphNode, load_graph_nodes, resolve_graph_node_id
from indexer.notes import ParsedReference, normalize_url, parse_references_from_html


INTERNAL_NARUHODO_TEXT_RE = re.compile(r"\bnaruhodo\s*(?:#|n[º°]?\.?\s*)?\d+\b", re.IGNORECASE)
INTERNAL_NARUHODO_URL_RE = re.compile(r"naruhodo[-_/]\d+\b", re.IGNORECASE)
PROMO_TEXT_RE = re.compile(
    r"(?:podcasts?\s+das\s+#?minas|#?mulheres\s*podcasters|#?opodcast[eé]delas|"
    r"apoie\s+o\s+naruhodo|apoia\.se|orelo\.cc|assinante\s+do\s+naruhodo)",
    re.IGNORECASE,
)
PROMO_URL_SUBSTRINGS = (
    "b9.com.br",
    "apoia.se",
    "orelo.cc",
    "picpay.me",
    "padrim.com.br",
    "alura.com.br",
    "insiderstore.com.br",
    "bit.ly/naruhodo",
    "opodcastedelas.com.br",
    "bfsurreais.com.br",
    "fanficast.com.br",
    "chacomrapadura.com",
    "cinemacao.com/category/as-mathildas",
    "hojetempodcast.com",
    "deproposito.net.br",
    "chacomaimpostora",
    "36dlm4ed55rmeqz519pgkz",
    "twitter.com/naruhodo",
    "instagram.com/naruhodo",
    "facebook.com/naruhodo",
    "youtube.com/@naruhodo",
    "youtube.com/c/naruhodo",
)
# Bare root URLs (no specific work/article path) that should not create spurious co-citations
GENERIC_ROOT_KEYS = {
    "url:https://books.google.com.br/books",
    "url:https://books.google.com/books",
    "url:https://scholar.google.com",
    "url:https://scholar.google.com.br",
    "url:https://youtube.com",
    "url:https://en.wikipedia.org",
    "url:https://pt.wikipedia.org",
}


def collect_naruhodo_youtube_urls(nodes_by_id: dict[int, GraphNode]) -> set[str]:
    urls: set[str] = set()
    for node in nodes_by_id.values():
        if node.youtube_url:
            urls.add(normalize_url(node.youtube_url))
        if node.youtube_url_part2:
            urls.add(normalize_url(node.youtube_url_part2))
    return urls


def is_excluded_cocitation_ref(ref: ParsedReference, naruhodo_yt_urls: set[str]) -> bool:
    """Return True if a parsed reference is an internal Naruhodo link, promo, or generic root."""
    url_low = (ref.target_url or "").casefold()
    key_low = ref.canonical_key.casefold()
    display = (ref.display_text or "").strip()

    if key_low in GENERIC_ROOT_KEYS:
        return True
    if any(sub in url_low or sub in key_low for sub in PROMO_URL_SUBSTRINGS):
        return True
    if INTERNAL_NARUHODO_URL_RE.search(url_low):
        return True
    if INTERNAL_NARUHODO_TEXT_RE.search(display):
        return True
    if PROMO_TEXT_RE.search(display):
        return True
    if ref.target_url and normalize_url(ref.target_url) in naruhodo_yt_urls:
        return True
    return False


def _pick_better_work_meta(existing: dict[str, Any] | None, ref: ParsedReference) -> dict[str, Any]:
    candidate = {
        "canonical_key": ref.canonical_key,
        "display_text": ref.display_text,
        "target_url": ref.target_url or "",
    }
    if existing is None:
        return candidate

    ex_txt = existing["display_text"]
    cand_txt = candidate["display_text"]
    ex_is_url = ex_txt.startswith("http")
    cand_is_url = cand_txt.startswith("http")

    if ex_is_url and not cand_is_url:
        best_text = cand_txt
    elif not ex_is_url and cand_is_url:
        best_text = ex_txt
    else:
        best_text = cand_txt if len(cand_txt) > len(ex_txt) else ex_txt

    return {
        "canonical_key": ref.canonical_key,
        "display_text": best_text,
        "target_url": existing["target_url"] or candidate["target_url"],
    }


def _recover_truncated_key(ref: ParsedReference, notes_html: str) -> str:
    """Fix URL_RE truncation on Elsevier/Cell/Lancet URLs containing parentheses like S0960-9822(09)01129-4."""
    key = ref.canonical_key
    if not (key.startswith("url:") and key.count("(") > key.count(")")):
        return key
    raw_url = ref.target_url or ""
    if not raw_url:
        return key
    idx = notes_html.find(raw_url)
    if idx == -1:
        return key
    tail = notes_html[idx : idx + len(raw_url) + 120]
    m = re.match(r"https?://[^\s<>\"']+", tail)
    if not m:
        return key
    full_url = m.group(0).rstrip(".,;:")
    # Normalize Elsevier PII like S0960-9822(09)01129-4 or PIIS0140-6736(13)60436-5
    pii_m = re.search(r"(?:PII)?(S\d{4}-\d{4}\(\d{2}\)[0-9A-Z-]+)", full_url, re.IGNORECASE)
    if pii_m:
        compact = re.sub(r"[^A-Z0-9]", "", pii_m.group(1).upper())
        return f"pii:{compact}"
    return f"url:{normalize_url(full_url)}"


def build_cocitations(
    rss_notes_path: Path,
    nodes_csv_path: Path,
) -> dict[str, Any]:
    """Build shared-bibliography co-citation graph across distinct graph nodes."""
    nodes_by_id, nodes_by_norm = load_graph_nodes(nodes_csv_path)
    naruhodo_yt_urls = collect_naruhodo_youtube_urls(nodes_by_id)
    rss_items = json.loads(rss_notes_path.read_text(encoding="utf-8"))

    # canonical_key -> set of distinct graph_node_ids
    key_to_nodes: dict[str, set[int]] = {}
    key_to_meta: dict[str, dict[str, Any]] = {}

    for item in rss_items:
        node_id = resolve_graph_node_id(
            item.get("number"),
            str(item.get("title") or ""),
            nodes_by_id,
            nodes_by_norm,
        )
        if node_id is None:
            continue

        notes_html = str(item.get("content_encoded_html") or item.get("description_html") or "")
        if not notes_html:
            continue

        for ref in parse_references_from_html(notes_html):
            if is_excluded_cocitation_ref(ref, naruhodo_yt_urls):
                continue
            canon_key = _recover_truncated_key(ref, notes_html)
            if canon_key != ref.canonical_key:
                ref = ParsedReference(
                    display_text=ref.display_text,
                    raw_note_text=ref.raw_note_text,
                    target_url=ref.target_url,
                    canonical_key=canon_key,
                    doi=ref.doi,
                    uncertain=ref.uncertain,
                )
            key_to_nodes.setdefault(canon_key, set()).add(node_id)
            key_to_meta[canon_key] = _pick_better_work_meta(
                key_to_meta.get(canon_key), ref
            )

    # Only works shared by >= 2 distinct graph nodes (multipart siblings already share one node_id)
    shared_keys = {k: sorted(ns) for k, ns in key_to_nodes.items() if len(ns) >= 2}

    pair_to_keys: dict[tuple[int, int], list[str]] = {}
    for key, node_list in shared_keys.items():
        for u, v in combinations(node_list, 2):
            pair_to_keys.setdefault((u, v), []).append(key)

    edges: list[dict[str, Any]] = []
    for (u, v), keys in pair_to_keys.items():
        works = [key_to_meta[k] for k in sorted(keys)]
        edges.append(
            {
                "source_node": u,
                "target_node": v,
                "shared_count": len(works),
                "shared_works": works,
            }
        )

    edges.sort(key=lambda e: (-e["shared_count"], e["source_node"], e["target_node"]))

    return {
        "summary": {
            "shared_works": len(shared_keys),
            "episode_pairs": len(edges),
        },
        "edges": edges,
    }


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    result = build_cocitations(
        rss_notes_path=root / "data/rss_full_notes.json",
        nodes_csv_path=root / "public/data/nodes.csv",
    )
    out_path = root / "data/cocitations.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=== SHARED-BIBLIOGRAPHY CO-CITATIONS ===")
    print(json.dumps(result["summary"], indent=2))
    print("\n--- Top 15 co-cited episode pairs ---")
    for e in result["edges"][:15]:
        sample_title = e["shared_works"][0]["display_text"][:70]
        print(f"  #{e['source_node']} <-> #{e['target_node']} ({e['shared_count']} works): {sample_title}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
