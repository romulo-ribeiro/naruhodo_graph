#!/usr/bin/env python3
"""Audit Naruhodo citation edges across the full archive (RSS notes + WhisperX transcripts + edges.csv).

Classifies every edge in public/data/edges.csv and every newly discovered citation into:
- verified_both: in edges.csv + confirmed in show notes AND spoken audio (with timestamps)
- verified_notes_only: in edges.csv + confirmed in show notes
- verified_audio_only: in edges.csv + confirmed in spoken audio (with timestamps)
- unverified: in edges.csv, no explicit number match in notes or audio
- discovered_missing: explicitly cited in notes and/or audio, absent from edges.csv

Writes data/citations_audited.json strictly matching docs/CONTRACTS.md.
"""

from __future__ import annotations

import csv
import html
import json
from pathlib import Path
import re
from typing import Any
import unicodedata

from indexer.catalog import GraphNode, load_graph_nodes, resolve_graph_node_id
from indexer.notes import normalize_url


MAX_EPISODE_NUMBER = 481

NOTE_NARUHODO_RE = re.compile(
    r"(?:naruhodo\s*(?:#|n[º°]?\.?\s*)(\d{1,3})\b|naruhodo-(\d{1,3})(?:-|/|\b))",
    re.IGNORECASE,
)
URL_RE = re.compile(r"https?://[^\s<>\"')]+", re.IGNORECASE)

AUDIO_EXPLICIT_NUM_RE = re.compile(
    r"\b(?P<trigger>naruhodo|epis[oó]dio|programa)\s*(?:de\s*)?(?:n[uú]mero\s*)?#?\s*"
    r"(?P<num>\d\s*[-,]\s*\d\s*[-,]\s*\d|\d{1,3})(?!\.\d|\d)\b",
    re.IGNORECASE,
)

# Non-Naruhodo contexts right BEFORE or AFTER generic "episódio N" / "programa N"
NON_NARUHODO_AFTER_RE = re.compile(
    r"^\s*(?:"
    r"d[aeo]s?\s+(?:s[eé]rie|temporada|novela|anime|desenho|document[aá]rio|trilogia|franquia|saga|"
    r"filme|game|jogo|governo|tv|televis[aã]o|r[aá]dio|canal|netflix|hbo|bbc|disney|star\s+wars|"
    r"black\s+mirror|friends|simpsons|seinfeld|lost|chaves|nasa|apollo|espa[çc]o|treinamento|"
    r"reabilita[çc][aã]o|vacina[çc][aã]o|sa[uú]de|estudos?|pesquisa|p[oó]s|mestrado|doutorado|"
    r"interc[aâ]mbio|fidelidade|pontos|milhas|tratamento|preven[çc][aã]o|interven[çc][aã]o|"
    r"educa[çc][aã]o|ensino|bolsa|assist[eê]ncia|computa[çc][aã]o|software|intelig[eê]ncia|"
    r"podcast\s+(?!naruhodo)|miniss[eé]rie|quadro|livro|curso)|"
    r"(?:e|ou|,)\s*\d{1,2}\s+d[aeo]\s+(?:s[eé]rie|temporada|trilogia|star\s+wars)|"
    r"da\s+(?:primeira|segunda|terceira|quarta|quinta|sexta|s[eé]tima|oitava|nona|d[eé]cima)\s+temporada|"
    r"horas?\b|"
    r"(?:por\s+cento|%)\b|"
    r"(?:reais|d[oó]lares|mil|milh[oõ]es|anos|meses|dias|semanas|minutos|segundos)\b"
    r")",
    re.IGNORECASE,
)
NON_NARUHODO_BEFORE_RE = re.compile(
    r"(?:"
    r"\b(?:star\s+wars|black\s+mirror|game\s+of\s+thrones|breaking\s+bad|stranger\s+things|"
    r"friends|simpsons|seinfeld|chaves|lost|westworld|the\s+office|rick\s+and\s+morty|"
    r"s[eé]rie\s+especial|energia\s+que\s+transforma|"
    r"temporada\s+\d+|primeira\s+temporada|segunda\s+temporada|terceira\s+temporada|"
    r"beercast|braincast|mamilos|nerdcast|scicast|xadrez\s+verbal|quatro\s+de\s+15|"
    r"netflix|hbo|disney|bbc|globo|sbt|band|record|mtv|"
    r"filme|novela|anime|desenho|trilogia|franquia|saga|apollo|nasa)\b"
    r")",
    re.IGNORECASE,
)
CLINICAL_EPISODE_RE = re.compile(
    r"\bepis[oó]dio\s+\d+\s+(?:de\s+)?(?:depress[aã]o|ansiedade|p[aâ]nico|mania|psicose|convuls[aã]o|enxaqueca|febre|dor|viol[eê]ncia)\b",
    re.IGNORECASE,
)
INTRO_SERIES_TITLE_RE = re.compile(
    r"\bs[eé]rie\s+especial\b|\benergia\s+que\s+transforma\b|\bapresentam\s+s[eé]rie\b",
    re.IGNORECASE,
)


def strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.casefold()) if not unicodedata.combining(c))


def parse_matched_episode_num(raw_num: str) -> int:
    """Parse normal digits ('159') or WhisperX digit-by-digit ('3-3-8' / '3, 4, 5' -> 338 / 345)."""
    digits = re.sub(r"[^0-9]", "", raw_num)
    return int(digits) if digits else 0


def is_false_positive_audio_match(
    match: re.Match[str],
    seg_text: str,
    window_text: str,
    self_nums: set[int],
    max_source_ep: int | None,
    max_episode_number: int = MAX_EPISODE_NUMBER,
) -> bool:
    """Return True if an explicit number regex match in audio is a false positive."""
    trigger = match.group("trigger").casefold()
    num = parse_matched_episode_num(match.group("num"))

    if num <= 0 or num > max_episode_number:
        return True
    if num in self_nums:
        return True
    # An episode cannot cite a future Naruhodo episode in spoken audio
    # (allow small +2 tolerance for rare out-of-order recording swaps)
    if max_source_ep is not None and num > max_source_ep + 2:
        return True

    before = seg_text[max(0, match.start() - 70) : match.start()]
    after = seg_text[match.end() : match.end() + 70]

    if trigger != "naruhodo":
        if NON_NARUHODO_AFTER_RE.search(after):
            return True
        if NON_NARUHODO_BEFORE_RE.search(before):
            return True
        if CLINICAL_EPISODE_RE.search(seg_text):
            return True
        # Check broader window for series/TV/other-podcast context when trigger is generic
        if INTRO_SERIES_TITLE_RE.search(window_text):
            return True
        if num <= 9 and NON_NARUHODO_BEFORE_RE.search(window_text):
            return True
        # In late multipart episodes (e.g. #393/#394, #437/#438), bare "episódio 1" / "episódio 2"
        # almost always refers to Part 1 / Part 2 of the current multipart episode rather than #1/#2.
        if (
            len(self_nums) >= 2
            and min(self_nums) > 20
            and num in (1, 2)
            and not re.search(r"\b(?:camomila|tamanho\s+do\s+cd|primeiro\s+naruhodo)\b", window_text, re.IGNORECASE)
        ):
            return True
        if num in (1, 2) and re.search(
            r"\b(?:epis[oó]dio\s+duplo|entre\s+o\s+epis[oó]dio\s+1\s+e\s+2|epis[oó]dio\s+1\s+e\s+2)\b",
            window_text,
            re.IGNORECASE,
        ):
            return True
        # "programa 1" / "programa 2" without Naruhodo context is frequently a TV/social/study program
        if trigger == "programa" and num <= 10:
            if not re.search(r"\b(?:naruhodo|a\s+gente\s+fez|gravamos|gravou|falamos|ou[çc]a|confira|tem\s+um\s+programa)\b", window_text, re.IGNORECASE):
                return True
        # "episódio 1, 2, 3" enumeration without Naruhodo mention
        if trigger.startswith("epis") and num <= 6:
            if re.search(r"\b(?:s[eé]rie|temporada|filme|star\s+wars|trilogia|novela|anime|cap[ií]tulo|parte)\b", window_text, re.IGNORECASE):
                return True

    return False


def build_youtube_to_node_map(nodes_by_id: dict[int, GraphNode]) -> dict[str, int]:
    yt_map: dict[str, int] = {}
    for node_id, node in nodes_by_id.items():
        if node.youtube_url:
            yt_map[normalize_url(node.youtube_url)] = node_id
        if node.youtube_url_part2:
            yt_map[normalize_url(node.youtube_url_part2)] = node_id
    return yt_map


def extract_note_citations(
    notes_html: str,
    self_nums: set[int],
    yt_to_node: dict[str, int] | None = None,
    max_episode_number: int = MAX_EPISODE_NUMBER,
) -> dict[int, list[str]]:
    """Extract cited Naruhodo episode numbers from RSS show-notes HTML."""
    if not notes_html:
        return {}
    # Preserve anchor hrefs alongside their inner text so YouTube & b9 links are visible
    def _repl_anchor(m: re.Match[str]) -> str:
        href = html.unescape(m.group(1)).strip()
        inner = html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
        if href and href not in inner:
            return f"{inner} {href}".strip()
        return inner or href

    expanded = re.sub(
        r'<a\s+[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
        _repl_anchor,
        notes_html,
        flags=re.IGNORECASE | re.DOTALL,
    )
    text = html.unescape(re.sub(r"<br\s*/?>|</p>|</li>|</div>", "\n", expanded, flags=re.IGNORECASE))
    text = re.sub(r"<[^>]+>", " ", text)

    found: dict[int, list[str]] = {}
    yt_lookup = yt_to_node or {}

    for raw_line in text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip()
        if not line:
            continue

        matched_nums: set[int] = set()
        for m in NOTE_NARUHODO_RE.finditer(line):
            num = int(m.group(1) or m.group(2))
            if 1 <= num <= max_episode_number and num not in self_nums:
                matched_nums.add(num)

        if yt_lookup:
            for u in URL_RE.findall(line):
                norm_u = normalize_url(u)
                if norm_u in yt_lookup:
                    nid = yt_lookup[norm_u]
                    if nid not in self_nums:
                        matched_nums.add(nid)

        for num in matched_nums:
            bucket = found.setdefault(num, [])
            excerpt = line[:240]
            if excerpt not in bucket:
                bucket.append(excerpt)

    return found


def extract_audio_citations(
    transcript_path: Path,
    file_id: str,
    self_nums: set[int],
    max_source_ep: int | None,
    speaker_mapping: dict[str, str] | None = None,
    max_episode_number: int = MAX_EPISODE_NUMBER,
) -> dict[int, list[dict[str, Any]]]:
    """Extract explicit Naruhodo episode citations from WhisperX transcript with timestamps."""
    if not transcript_path.is_file():
        return {}
    data = json.loads(transcript_path.read_text(encoding="utf-8"))
    segs = data.get("segments")
    if not isinstance(segs, list):
        return {}

    spk_map = speaker_mapping or {}
    explicit: dict[int, list[dict[str, Any]]] = {}

    for idx, seg in enumerate(segs):
        text = str(seg.get("text") or "").strip()
        if not text:
            continue
        window_segs = segs[max(0, idx - 1) : min(len(segs), idx + 2)]
        window_text = " ".join(str(s.get("text") or "").strip() for s in window_segs).strip()

        for m in AUDIO_EXPLICIT_NUM_RE.finditer(text):
            if is_false_positive_audio_match(
                m,
                seg_text=text,
                window_text=window_text,
                self_nums=self_nums,
                max_source_ep=max_source_ep,
                max_episode_number=max_episode_number,
            ):
                continue
            num = parse_matched_episode_num(m.group("num"))
            raw_spk = seg.get("speaker")
            mapped_spk = spk_map.get(str(raw_spk), str(raw_spk)) if raw_spk else None
            explicit.setdefault(num, []).append(
                {
                    "file_id": file_id,
                    "start_sec": round(float(seg.get("start") or 0.0), 3),
                    "end_sec": round(float(seg.get("end") or 0.0), 3),
                    "speaker": mapped_spk,
                    "excerpt": window_text[:300],
                }
            )

    return explicit


def _load_speaker_map(speaker_map_path: Path | None) -> dict[str, dict[str, str]]:
    if not speaker_map_path or not speaker_map_path.is_file():
        return {}
    raw = json.loads(speaker_map_path.read_text(encoding="utf-8"))
    episodes = raw.get("episodes") or {}
    return {
        str(fid): dict(entry.get("mapping") or {})
        for fid, entry in episodes.items()
        if isinstance(entry, dict)
    }


def run_audit(
    root: Path,
    catalog_path: Path | None = None,
    rss_notes_path: Path | None = None,
    transcripts_dir: Path | None = None,
    nodes_csv: Path | None = None,
    edges_csv: Path | None = None,
    speaker_map_path: Path | None = None,
) -> dict[str, Any]:
    """Run full-archive citation audit matching docs/CONTRACTS.md."""
    catalog_path = catalog_path or (root / "data/catalog_full.json")
    rss_notes_path = rss_notes_path or (root / "data/rss_full_notes.json")
    transcripts_dir = transcripts_dir or (root / "data/transcripts/whisperx-large-v3")
    nodes_csv = nodes_csv or (root / "public/data/nodes.csv")
    edges_csv = edges_csv or (root / "public/data/edges.csv")
    speaker_map_path = speaker_map_path or (root / "data/speaker_map.json")

    nodes_by_id, nodes_by_norm = load_graph_nodes(nodes_csv)
    yt_to_node = build_youtube_to_node_map(nodes_by_id)
    speaker_maps = _load_speaker_map(speaker_map_path)

    catalog_rows = json.loads(catalog_path.read_text(encoding="utf-8"))
    rss_by_file_id: dict[str, dict[str, Any]] = {}
    if rss_notes_path.is_file():
        for item in json.loads(rss_notes_path.read_text(encoding="utf-8")):
            rss_by_file_id[str(item["file_id"])] = item

    # Map every recording to its canonical graph node (or episode number for #480/#481)
    ep_num_to_node: dict[int, int] = {}
    recs_by_node: dict[int, list[dict[str, Any]]] = {}
    for row in catalog_rows:
        file_id = str(row["file_id"])
        ep_num = row.get("number")
        title = str(row.get("title") or "")
        node_id = resolve_graph_node_id(ep_num, title, nodes_by_id, nodes_by_norm)
        if node_id is None and ep_num is not None:
            node_id = int(ep_num)
        if ep_num is not None and node_id is not None:
            ep_num_to_node[int(ep_num)] = node_id
        if node_id is not None:
            rss_item = rss_by_file_id.get(file_id, {})
            notes_html = str(
                rss_item.get("content_encoded_html")
                or rss_item.get("description_html")
                or ""
            )
            recs_by_node.setdefault(node_id, []).append(
                {
                    "file_id": file_id,
                    "episode_number": int(ep_num) if ep_num is not None else None,
                    "title": title,
                    "notes_html": notes_html,
                }
            )

    # Load edges.csv (deduplicating exact duplicate rows while preserving order)
    csv_edges_by_source: dict[int, list[int]] = {}
    seen_csv_pairs: set[tuple[int, int]] = set()
    with edges_csv.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            s = int(row["ep"].strip())
            t = int(row["referencia"].strip())
            if (s, t) in seen_csv_pairs:
                continue
            seen_csv_pairs.add((s, t))
            csv_edges_by_source.setdefault(s, []).append(t)

    summary = {
        "total_edges_csv": len(seen_csv_pairs),
        "verified_both": 0,
        "verified_notes_only": 0,
        "verified_audio_only": 0,
        "unverified": 0,
        "discovered_missing": 0,
    }
    audited_edges: list[dict[str, Any]] = []

    all_source_nodes = sorted(set(recs_by_node.keys()) | set(csv_edges_by_source.keys()))

    for source_node in all_source_nodes:
        group = recs_by_node.get(source_node, [])
        self_nums: set[int] = {source_node} | {
            r["episode_number"] for r in group if r["episode_number"] is not None
        }
        max_source_ep = max(self_nums) if self_nums else None

        # Aggregate evidence keyed by canonical target_node (resolving Part-2 numbers -> Part-1 node)
        note_by_target: dict[int, list[str]] = {}
        audio_by_target: dict[int, list[dict[str, Any]]] = {}
        # Also keep raw-number evidence so edges.csv targets that used a Part-2 number still match cleanly
        note_by_raw: dict[int, list[str]] = {}
        audio_by_raw: dict[int, list[dict[str, Any]]] = {}
        source_rec_by_target: dict[int, str] = {}

        for rec in group:
            fid = rec["file_id"]
            nc = extract_note_citations(rec["notes_html"], self_nums, yt_to_node=yt_to_node)
            for raw_t, lines in nc.items():
                canon_t = ep_num_to_node.get(raw_t, raw_t)
                if canon_t in self_nums:
                    continue
                for ln in lines:
                    if ln not in note_by_raw.setdefault(raw_t, []):
                        note_by_raw[raw_t].append(ln)
                    if ln not in note_by_target.setdefault(canon_t, []):
                        note_by_target[canon_t].append(ln)
                source_rec_by_target.setdefault(canon_t, fid)

            ac = extract_audio_citations(
                transcript_path=transcripts_dir / f"{fid}.json",
                file_id=fid,
                self_nums=self_nums,
                max_source_ep=max_source_ep,
                speaker_mapping=speaker_maps.get(fid),
            )
            for raw_t, hits in ac.items():
                canon_t = ep_num_to_node.get(raw_t, raw_t)
                if canon_t in self_nums:
                    continue
                audio_by_raw.setdefault(raw_t, []).extend(hits)
                audio_by_target.setdefault(canon_t, []).extend(hits)
                source_rec_by_target[canon_t] = fid  # prefer recording with direct audio proof

        default_rec = group[0]["file_id"] if group else str(source_node)
        csv_targets = sorted(csv_edges_by_source.get(source_node, []))
        covered_canon_targets: set[int] = set()

        for target in csv_targets:
            canon_t = ep_num_to_node.get(target, target)
            covered_canon_targets.add(canon_t)
            covered_canon_targets.add(target)

            n_ev = note_by_raw.get(target) or note_by_target.get(canon_t) or []
            a_ev = audio_by_raw.get(target) or audio_by_target.get(canon_t) or []

            if n_ev and a_ev:
                status = "verified_both"
            elif n_ev:
                status = "verified_notes_only"
            elif a_ev:
                status = "verified_audio_only"
            else:
                status = "unverified"

            summary[status] += 1
            src_rec = a_ev[0]["file_id"] if a_ev else source_rec_by_target.get(canon_t, default_rec)
            audited_edges.append(
                {
                    "source_node": source_node,
                    "target_node": target,
                    "source_recording": src_rec,
                    "status": status,
                    "in_edges_csv": True,
                    "note_evidence": n_ev[:3],
                    "audio_evidence": a_ev[:3],
                }
            )

        # Newly discovered citations absent from edges.csv
        discovered_targets = sorted(
            (set(note_by_target.keys()) | set(audio_by_target.keys()))
            - covered_canon_targets
            - self_nums
        )
        for target in discovered_targets:
            n_ev = note_by_target.get(target, [])
            a_ev = audio_by_target.get(target, [])
            summary["discovered_missing"] += 1
            src_rec = a_ev[0]["file_id"] if a_ev else source_rec_by_target.get(target, default_rec)
            audited_edges.append(
                {
                    "source_node": source_node,
                    "target_node": target,
                    "source_recording": src_rec,
                    "status": "discovered_missing",
                    "in_edges_csv": False,
                    "note_evidence": n_ev[:3],
                    "audio_evidence": a_ev[:3],
                }
            )

    return {
        "summary": summary,
        "edges": audited_edges,
    }


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    report = run_audit(root)
    out = root / "data/citations_audited.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=== FULL-ARCHIVE CITATION AUDIT ===")
    print(json.dumps(report["summary"], indent=2))
    disc_audio = [
        e for e in report["edges"]
        if e["status"] == "discovered_missing" and e["audio_evidence"] and not e["note_evidence"]
    ]
    print(f"\nSample discovered_missing (audio-only: {len(disc_audio)} total):")
    for e in disc_audio[:15]:
        ev = e["audio_evidence"][0]
        print(f"  #{e['source_node']} (rec {ev['file_id']} @{ev['start_sec']:.0f}s {ev['speaker']}) -> #{e['target_node']}: {ev['excerpt'][:110]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
