#!/usr/bin/env python3
"""Generate grounded Contextual Retrieval headers and full-archive text manifest for all 487 Naruhodo episodes."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import time

from indexer.catalog import (
    direct_media_url,
    load_graph_nodes,
    normalize_title,
    resolve_graph_node_id,
)
from indexer.notes import parse_references_from_html
from indexer.passages import build_passages


# Grounded Portuguese mechanism/topic expansion map for Contextual Retrieval headers.
# Triggered ONLY when explicit stems appear in the passage or episode title so nothing is hallucinated.
MECHANISM_LEXICON: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "metodologias de mudança de hábitos e comportamento cotidiano",
        re.compile(
            r"\b(?:h[áa]bitos?|rotina|cotidiano|mudar\s+de\s+h[áa]bito|comportamento\s+do\s+dia\s+a\s+dia|recompensa|incentivo|anedonia|dopamina|tiktok|stories|v[íi]cio|gatilho)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "procrastinação, adiamento de tarefas e regulação emocional",
        re.compile(
            r"\b(?:procrastina\w*|adiar|adiamento|deixar\s+para\s+depois|regula[çc][ãa]o\s+emocional|autocontrole)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "monólogo interno, fala interna e pensamento verbal",
        re.compile(
            r"\b(?:mon[óo]logo\s+interno|voz\s+na\s+cabe[çc]a|fala\s+interna|pensamento\s+verbal|conversar\s+consigo|voz\s+interna)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "inteligência artificial, descarga cognitiva e pensamento crítico",
        re.compile(
            r"\b(?:intelig[êe]ncia\s+artificial|chatgpt|llm|offloading|descarga\s+cognitiva|pensamento\s+cr[íi]tico|algoritm\w*)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "eficiência, eficácia, efetividade e evidência clínica",
        re.compile(
            r"\b(?:efici[êe]ncia|efic[áa]cia|efetividade|placebo|duplo[- ]cego|ensaio\s+cl[íi]nico|meta[- ]?an[áa]lise)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "causalidade, correlação e método científico",
        re.compile(
            r"\b(?:quatro\s+causas|4\s+causas|arist[óo]teles|causalidade|correla[çc][ãa]o|bradford\s+hill|falseabilidade|popper|m[ée]todo\s+cient[íi]fico)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "sono, ritmo circadiano, cansaço e cronobiologia",
        re.compile(
            r"\b(?:sono|dormir|ins[ôo]nia|circadiano|melatonina|cafe[íi]na|sonho|pesadelo)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "vieses cognitivos, heurísticas e tomada de decisão",
        re.compile(
            r"\b(?:vi[ée]s|vieses|heur[íi]stica|bayes|probabilidade|decis[ãa]o|racionalidade|fal[áa]cia)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "memória, aprendizagem, atenção e cognição",
        re.compile(
            r"\b(?:mem[óo]ria|lembrar|esquecer|aprendizagem|aten[çc][ãa]o|concentra[çc][ãa]o|foco|neuroci[êe]ncia)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "evolução, seleção natural e comportamento social",
        re.compile(
            r"\b(?:evolu[çc][ãa]o|sele[çc][ãa]o\s+natural|darwin|adapta[çc][ãa]o|coopera[çc][ãa]o|altru[íi]smo|cultura)\b",
            re.IGNORECASE,
        ),
    ),
)

YEAR_RE = re.compile(r"\b(20\d{2})\b")
HALLUCINATION_SEG_RE = re.compile(r"^(?:[\s,.;:!?-]*p[úu]blico\s+leigo[\s,.;:!?-]*)+$", re.IGNORECASE)


def _extract_year(pub_date: str | None) -> str:
    m = YEAR_RE.search(str(pub_date or ""))
    return m.group(1) if m else ""


def _load_rss_by_guid(path: Path) -> dict[str, dict]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        if "episodes" in raw and isinstance(raw["episodes"], list):
            return {str(r.get("guid") or ""): r for r in raw["episodes"] if r.get("guid")}
        return {str(k): v for k, v in raw.items()}
    if isinstance(raw, list):
        return {str(r.get("guid") or ""): r for r in raw if r.get("guid")}
    return {}


def _load_speaker_maps(path: Path) -> dict[str, dict[str, str]]:
    if not path.is_file():
        return {}
    doc = json.loads(path.read_text(encoding="utf-8"))
    eps = doc.get("episodes") if isinstance(doc, dict) else {}
    return {str(fid): dict(entry.get("mapping") or {}) for fid, entry in (eps or {}).items()}


def _load_episode_concepts(path: Path) -> dict[str, list[str]]:
    by_ep: dict[str, list[str]] = defaultdict(list)
    if not path.is_file():
        return by_ep
    doc = json.loads(path.read_text(encoding="utf-8"))
    for concept in doc.get("concepts") or []:
        label = str(concept.get("label") or "").strip()
        if not label:
            continue
        seen_eps = {str(m.get("file_id") or "") for m in concept.get("mentions") or [] if m.get("file_id")}
        for fid in seen_eps:
            if label not in by_ep[fid]:
                by_ep[fid].append(label)
    return by_ep


def _load_episode_disciplines(path: Path) -> dict[str, list[str]]:
    by_ep: dict[str, Counter[str]] = defaultdict(Counter)
    if not path.is_file():
        return {}
    doc = json.loads(path.read_text(encoding="utf-8"))
    works = doc.get("works") if isinstance(doc, dict) else {}
    for w in (works or {}).values():
        discs = [str(d).strip() for d in (w.get("disciplines") or []) if d]
        for fid in w.get("episodes") or []:
            for d in discs:
                by_ep[str(fid)][d] += 1
    return {fid: [d for d, _ in cnt.most_common(4)] for fid, cnt in by_ep.items()}


def _map_segments_speakers(segments: list[dict], mapping: dict[str, str]) -> list[dict]:
    cleaned: list[dict] = []
    for seg in segments:
        txt = str(seg.get("text") or "").strip()
        if not txt or HALLUCINATION_SEG_RE.match(txt):
            continue
        s = dict(seg)
        raw_spk = s.get("speaker")
        if raw_spk and str(raw_spk) in mapping:
            s["speaker"] = mapping[str(raw_spk)]
        cleaned.append(s)
    return cleaned


def _extract_premise(chunks: list) -> str:
    """Pick the first substantial non-boilerplate opening chunk as the episode question/premise."""
    for c in chunks[:5]:
        if not c.is_boilerplate and len(c.display_text) >= 120:
            snippet = c.display_text.strip()
            return snippet[:260].rsplit(" ", 1)[0] + ("..." if len(snippet) > 260 else "")
    if chunks:
        snippet = chunks[0].display_text.strip()
        return snippet[:220]
    return ""


def _detect_mechanisms(text: str, title: str) -> list[str]:
    found: list[str] = []
    combined = f"{title}\n{text}"
    for label, pat in MECHANISM_LEXICON:
        hits = len(pat.findall(combined))
        if hits >= 2 or pat.search(text):
            found.append(label)
    return found[:3]


def enrich_all(
    catalog_path: Path,
    rss_notes_path: Path,
    nodes_csv_path: Path,
    transcripts_dir: Path,
    speaker_map_path: Path,
    concepts_path: Path,
    works_path: Path,
    enriched_dir: Path,
    manifest_jsonl: Path,
) -> dict:
    t0 = time.monotonic()
    enriched_dir.mkdir(parents=True, exist_ok=True)
    manifest_jsonl.parent.mkdir(parents=True, exist_ok=True)

    raw_cat = json.loads(catalog_path.read_text(encoding="utf-8"))
    catalog_rows = raw_cat["episodes"] if isinstance(raw_cat, dict) and "episodes" in raw_cat else raw_cat
    rss_by_guid = _load_rss_by_guid(rss_notes_path)
    nodes_by_id, nodes_by_norm = load_graph_nodes(nodes_csv_path)
    speaker_maps = _load_speaker_maps(speaker_map_path)
    ep_concepts = _load_episode_concepts(concepts_path)
    ep_disciplines = _load_episode_disciplines(works_path)

    total_passages = 0
    total_refs = 0
    total_boilerplate = 0
    episodes_done = 0

    with manifest_jsonl.open("w", encoding="utf-8") as mf:
        for row in catalog_rows:
            fid = str(row["file_id"])
            guid = str(row["guid"])
            title = str(row.get("title") or "").strip()
            ep_num = row.get("number")
            pub_date = str(row.get("pub_date") or "")
            year = _extract_year(pub_date)
            media_url = direct_media_url(str(row.get("enclosure") or ""))
            rss_entry = rss_by_guid.get(guid) or {}
            notes_html = str(
                rss_entry.get("content_encoded_html")
                or rss_entry.get("description_html")
                or rss_entry.get("notes_html")
                or rss_entry.get("description")
                or ""
            )
            show_note_url = str(rss_entry.get("link") or rss_entry.get("show_note_url") or "")
            gnode = resolve_graph_node_id(ep_num, title, nodes_by_id, nodes_by_norm)

            t_path = transcripts_dir / f"{fid}.json"
            if not t_path.is_file():
                continue
            tr = json.loads(t_path.read_text(encoding="utf-8"))
            duration = float(tr.get("duration") or row.get("duration_sec") or 0.0)
            segs = _map_segments_speakers(tr.get("segments") or [], speaker_maps.get(fid, {}))
            chunks = build_passages(segs, duration_sec=duration)

            refs = parse_references_from_html(notes_html)
            ref_titles = [r.display_text[:90] for r in refs[:4] if r.display_text]
            concepts = ep_concepts.get(fid, [])[:4]
            disciplines = ep_disciplines.get(fid, [])[:3]
            premise = _extract_premise(chunks)
            clean_title = re.sub(r"^Naruhodo\s*#?\d+\s*[-–—:]?\s*", "", title, flags=re.IGNORECASE).strip() or title

            ep_enriched_passages = []
            for idx, c in enumerate(chunks):
                if c.is_boilerplate:
                    total_boilerplate += 1
                mechs = [] if c.is_boilerplate else _detect_mechanisms(c.display_text, clean_title)

                # Build compact, high-signal Contextual Retrieval header
                header_parts = [f"Episódio: {title}" + (f" ({year})" if year else "")]
                if c.speaker:
                    header_parts.append(f"Falante: {c.speaker}")
                if mechs:
                    header_parts.append(f"Temas: {'; '.join(mechs)}")
                elif concepts:
                    header_parts.append(f"Conceitos: {', '.join(concepts[:3])}")
                if disciplines:
                    header_parts.append(f"Áreas: {', '.join(disciplines)}")
                if idx == 0 or not mechs:
                    if premise:
                        header_parts.append(f"Contexto: {premise[:160]}")
                elif ref_titles and len(c.display_text) < 900:
                    header_parts.append(f"Referências: {'; '.join(ref_titles[:2])}")

                context_header = " | ".join(header_parts)
                search_text = f"{context_header}\n{c.display_text}"

                item = {
                    "index": c.index,
                    "start_sec": c.start_sec,
                    "end_sec": c.end_sec,
                    "speaker": c.speaker,
                    "is_boilerplate": c.is_boilerplate,
                    "mechanisms": mechs,
                    "context_header": context_header,
                    "display_text": c.display_text,
                    "search_text": search_text,
                }
                ep_enriched_passages.append(item)

                mf.write(
                    json.dumps(
                        {
                            "row_type": "passage",
                            "file_id": fid,
                            "guid": guid,
                            "episode_number": ep_num,
                            "graph_node_id": gnode,
                            "index": c.index,
                            "start_sec": c.start_sec,
                            "end_sec": c.end_sec,
                            "speaker": c.speaker,
                            "is_boilerplate": c.is_boilerplate,
                            "display_text": c.display_text,
                            "search_text": search_text,
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
                total_passages += 1

            for r_idx, ref in enumerate(refs):
                r_search = f"{ref.display_text} {ref.target_url or ''} | Episódio: {title}"
                mf.write(
                    json.dumps(
                        {
                            "row_type": "reference",
                            "file_id": fid,
                            "guid": guid,
                            "episode_number": ep_num,
                            "graph_node_id": gnode,
                            "index": r_idx,
                            "display_text": ref.display_text,
                            "search_text": r_search,
                            "source_url": show_note_url,
                            "target_url": ref.target_url,
                            "canonical_key": ref.canonical_key,
                            "doi": ref.doi,
                            "uncertain": ref.uncertain,
                            "raw_note_text": ref.raw_note_text,
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
                total_refs += 1

            ep_out = {
                "file_id": fid,
                "guid": guid,
                "episode_number": ep_num,
                "graph_node_id": gnode,
                "title": title,
                "normalized_title": normalize_title(title),
                "year": int(year) if year.isdigit() else None,
                "duration_sec": round(duration, 2),
                "media_url": media_url,
                "concepts": concepts,
                "disciplines": disciplines,
                "premise": premise,
                "passages": ep_enriched_passages,
            }
            (enriched_dir / f"{fid}.json").write_text(
                json.dumps(ep_out, ensure_ascii=False),
                encoding="utf-8",
            )
            episodes_done += 1

    return {
        "episodes_enriched": episodes_done,
        "passages_total": total_passages,
        "regex_boilerplate": total_boilerplate,
        "references_total": total_refs,
        "total_texts_to_embed": total_passages + total_refs,
        "elapsed_seconds": round(time.monotonic() - t0, 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=Path("data/catalog_full.json"))
    parser.add_argument("--rss-notes", type=Path, default=Path("data/rss_full_notes.json"))
    parser.add_argument("--nodes", type=Path, default=Path("public/data/nodes.csv"))
    parser.add_argument("--transcripts", type=Path, default=Path("data/transcripts/whisperx-large-v3"))
    parser.add_argument("--speaker-map", type=Path, default=Path("data/speaker_map.json"))
    parser.add_argument("--concepts", type=Path, default=Path("data/concept_lifelines.json"))
    parser.add_argument("--works", type=Path, default=Path("data/works_metadata.json"))
    parser.add_argument("--enriched-dir", type=Path, default=Path("data/enriched"))
    parser.add_argument("--manifest-out", type=Path, default=Path("data/track_d_texts.jsonl"))
    args = parser.parse_args()

    stats = enrich_all(
        args.catalog,
        args.rss_notes,
        args.nodes,
        args.transcripts,
        args.speaker_map,
        args.concepts,
        args.works,
        args.enriched_dir,
        args.manifest_out,
    )
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
