#!/usr/bin/env python3
"""Compare lexical-only vs hybrid retrieval across eval/queries.json on the pilot DB."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import time

from search.engine import SearchEngine


def check_expected_passage(hits: list[dict], exp: dict) -> int | None:
    for rank, h in enumerate(hits, 1):
        if h["episode_number"] != exp["episode_number"]:
            continue
        lo = exp.get("approx_start_sec")
        hi = exp.get("approx_end_sec")
        if lo is not None and hi is not None:
            if h["end_sec"] >= lo - 60 and h["start_sec"] <= hi + 60:
                return rank
        else:
            return rank
    return None


def check_expected_ref(hits: list[dict], exp: dict) -> int | None:
    for rank, h in enumerate(hits, 1):
        if h["episode_number"] != exp["episode_number"]:
            continue
        sub = exp.get("expected_substring")
        if sub and sub.casefold() not in (h.get("raw_note_text") or h.get("excerpt") or "").casefold():
            continue
        return rank
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("data/naruhodo.db"))
    parser.add_argument("--queries", type=Path, default=Path("eval/queries.json"))
    args = parser.parse_args()

    engine = SearchEngine(args.db)
    print("Health:", json.dumps(engine.health(), ensure_ascii=False))
    suite = json.loads(args.queries.read_text(encoding="utf-8"))["queries"]

    for mode in ("lexical", "hybrid"):
        print(f"\n==================== MODE: {mode.upper()} ====================")
        p_top3_hits = 0
        p_total = 0
        r_top3_hits = 0
        r_total = 0

        for item in suite:
            t0 = time.monotonic()
            res = engine.search(item["query"], mode=mode, limit=10)
            ms = (time.monotonic() - t0) * 1000.0
            print(f"\n[{item['id']}] ({item['category']}) \"{item['query']}\" — {ms:.0f} ms")

            for exp in item.get("expected_passages", []):
                p_total += 1
                rank = check_expected_passage(res["passages"], exp)
                if rank is not None and rank <= 3:
                    p_top3_hits += 1
                print(f"  Expected passage #{exp['episode_number']}: rank={rank}")
            for i, h in enumerate(res["passages"][:3], 1):
                m, s = divmod(int(h["start_sec"] or 0), 60)
                print(f"    P{i}: #{h['episode_number']} [{m:02d}:{s:02d}] (rrf={h['scores']['rrf']}, lex={h['scores']['lexical_rank']}, vec={h['scores']['vector_rank']}, sim={h['scores']['cosine_sim']}) {h['excerpt'][:110]}...")

            for exp in item.get("expected_references", []):
                r_total += 1
                rank = check_expected_ref(res["references"], exp)
                if rank is not None and rank <= 3:
                    r_top3_hits += 1
                print(f"  Expected ref #{exp['episode_number']} ({exp.get('expected_substring','')}): rank={rank}")
            for i, h in enumerate(res["references"][:3], 1):
                print(f"    R{i}: #{h['episode_number']} (node={h['graph_node_id']}, lex={h['scores']['lexical_rank']}, vec={h['scores']['vector_rank']}) {h['excerpt'][:100]}")

        print(f"\nSUMMARY [{mode.upper()}]: passages top-3 = {p_top3_hits}/{p_total} | references top-3 = {r_top3_hits}/{r_total}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
