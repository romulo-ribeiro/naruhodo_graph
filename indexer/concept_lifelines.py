"""Track timestamped mentions of signature Naruhodo scientific/epistemological frameworks (2016-2026)."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
import json
from pathlib import Path
import re
import unicodedata

from indexer.catalog import (
    GraphNode,
    direct_media_url,
    load_graph_nodes,
    resolve_graph_node_id,
)


YEAR_RE = re.compile(r"\b(20\d{2})\b")
DEFAULT_DEDUP_WINDOW_SEC = 45.0
ASR_HALLUCINATION_RE = re.compile(
    r"podcast\s+naruhodo\s+com\s+ken\s+fujioka\s+e\s+altay\s+de\s+souza|"
    r"ciencia,\s*psicologia,\s*estatistica,\s*metodologia\s+cientifica|"
    r"metodologia\s+cientifica,\s*publico\s+leigo,\s*referencias\s+bibliograficas"
)


def is_asr_hallucination(norm_text: str) -> bool:
    """Detect WhisperX initial_prompt hallucinations emitted over music/silence."""
    return bool(ASR_HALLUCINATION_RE.search(norm_text))


@dataclass(frozen=True)
class ConceptDefinition:
    id: str
    label: str
    category: str
    patterns: tuple[str, ...]

    def compile(self) -> re.Pattern[str]:
        return re.compile("|".join(f"(?:{p})" for p in self.patterns), re.IGNORECASE)


CONCEPT_DEFINITIONS: tuple[ConceptDefinition, ...] = (
    ConceptDefinition(
        id="aristotle_four_causes",
        label="4 Causas de Aristóteles",
        category="epistemologia",
        patterns=(
            r"\b(?:quatro|4)\s+causas(?:\s+de\s+aristoteles)?\b",
            r"\bcausa\s+(?:material|formal|eficiente|final)\b",
            r"\bcausas\s+(?:materiais|formais|eficientes|finais)\b",
            r"\baristoteles\b.{0,50}\bcausa(?:s)?\b",
            r"\bcausa(?:s)?\b.{0,40}\baristoteles\b",
        ),
    ),
    ConceptDefinition(
        id="bradford_hill",
        label="Causalidade de Bradford Hill",
        category="metodologia",
        patterns=(
            r"\b(?:austin\s+)?bradford[\s-]+hill\b",
            r"\bcriterios\s+de\s+(?:bradford[\s-]+)?hill\b",
            r"\bcriterios\s+de\s+causalidade\b",
        ),
    ),
    ConceptDefinition(
        id="tinbergen",
        label="4 Perguntas de Tinbergen",
        category="biologia_evolutiva",
        patterns=(
            r"\btinberg\w*\b",
            r"\btimberg\w*\b",
            r"\b(?:quatro|4)\s+perguntas\s+de\s+tinberg\w*\b",
            r"\bniveis\s+de\s+explicacao\b",
            r"\bcausas?\s+proxima(?:l|is)?\b.{0,45}\bcausas?\s+(?:dista(?:l|is|ntes?)|ultimas?)\b",
            r"\bcausas?\s+proxima(?:l|is)?\s+e\s+(?:dista(?:l|is|ntes?)|ultimas?)\b",
            r"\bcausas?\s+dista(?:l|is)\b",
            r"\bcausa\s+ultima\b",
        ),
    ),
    ConceptDefinition(
        id="bayes",
        label="Teorema de Bayes / Bayesiano",
        category="estatistica",
        patterns=(
            r"\bteorema\s+de\s+bayes\b",
            r"\bbayesian[oa]s?\b",
            r"\binferencia\s+bayesiana\b",
            r"\bestatistica\s+bayesiana\b",
            r"\b(?:thomas\s+)?bayes\b",
            r"\bprobabilidade\s+a\s+priori\b",
        ),
    ),
    ConceptDefinition(
        id="placebo",
        label="Efeito Placebo / Nocebo",
        category="metodologia",
        patterns=(
            r"\befeito\s+placebo\b",
            r"\bplacebos?\b",
            r"\befeito\s+nocebo\b",
            r"\bnocebos?\b",
        ),
    ),
    ConceptDefinition(
        id="survivorship_bias",
        label="Viés de Sobrevivência",
        category="vieses_cognitivos",
        patterns=(
            r"\bvies(?:es)?\s+d[eoa]s?\s+sobreviv\w*\b",
            r"\befeito\s+d[eoa]s?\s+sobreviv\w*\b",
            r"\bsurvivorship\s+bias\b",
            r"\babraham\s+wald\b",
            r"\bvies(?:es)?\b.{0,25}\bsobrevivencia\b",
            r"\bsobrevivencia\b.{0,25}\bvies(?:es)?\b",
        ),
    ),
    ConceptDefinition(
        id="confirmation_bias",
        label="Viés de Confirmação",
        category="vieses_cognitivos",
        patterns=(
            r"\bvies(?:es)?\s+de\s+confirmacao\b",
            r"\bconfirmation\s+bias\b",
        ),
    ),
    ConceptDefinition(
        id="double_blind",
        label="Duplo-cego / Ensaio Clínico Randomizado",
        category="metodologia",
        patterns=(
            r"\bduplo[\s-]+cego\b",
            r"\btriplo[\s-]+cego\b",
            r"\bensaio(?:s)?\s+clinico(?:s)?(?:\s+randomizado(?:s)?)?\b",
            r"\bestudo(?:s)?\s+clinico(?:s)?\s+randomizado(?:s)?\b",
            r"\bestudo(?:s)?\s+randomizado(?:s)?(?:\s+controlado(?:s)?)?\b",
            r"\bensaio(?:s)?\s+randomizado(?:s)?\b",
            r"\brandomizad[oa]s?\s+(?:e\s+)?(?:duplo[\s-]+cego|controlad[oa]s?)\b",
        ),
    ),
    ConceptDefinition(
        id="correlation_causation",
        label="Correlação vs. Causalidade",
        category="estatistica",
        patterns=(
            r"\bcorrelacao\b.{0,50}\bcausalidade\b",
            r"\bcausalidade\b.{0,50}\bcorrelacao\b",
            r"\bcom\s+relacao\s+com\s+causalidade\b",
            r"\bcorrelacao\s+nao\s+(?:implica|e|significa|gera)\s+causa\w*\b",
            r"\bcorrelacao\s+espuria\b",
        ),
    ),
    ConceptDefinition(
        id="evolutionary_psychology",
        label="Psicologia Evolutiva / Seleção Natural",
        category="biologia_evolutiva",
        patterns=(
            r"\bpsicologia\s+evolutiva\b",
            r"\bpsicologia\s+evolucionista\b",
            r"\bselecao\s+natural\b",
            r"\bselecao\s+sexual\b",
        ),
    ),
    ConceptDefinition(
        id="cognitive_biases",
        label="Heurísticas / Kahneman / Tversky / Sistema 1 e 2",
        category="vieses_cognitivos",
        patterns=(
            r"\bheuristicas?\b",
            r"\b(?:daniel\s+)?kahneman\b",
            r"\bkaneman\b",
            r"\btversk\w*\b",
            r"\bsistema\s+(?:1|um)\s+e\s+(?:sistema\s+)?(?:2|dois)\b",
            r"\bvies(?:es)?\s+cognitiv[oa]s?\b",
            r"\brapido\s+e\s+devagar\b",
        ),
    ),
    ConceptDefinition(
        id="neuroplasticity_dopamine",
        label="Dopamina / Sistema de Recompensa",
        category="neurociencia",
        patterns=(
            r"\bdopamina\b",
            r"\bdopaminergic[oa]s?\b",
            r"\bsistema\s+de\s+recompensa\b",
            r"\bneuroplasticidade\b",
            r"\bplasticidade\s+(?:neural|cerebral|sinaptica)\b",
            r"\bnucleo\s+accumbens\b",
        ),
    ),
    ConceptDefinition(
        id="p_value_stats",
        label="P-valor / Significância Estatística / Tamanho de Efeito",
        category="estatistica",
        patterns=(
            r"\bp[\s-]*valor(?:es)?\b",
            r"\bvalor\s+de\s+p\b",
            r"\bsignificancia\s+estatistica\b",
            r"\bestatisticamente\s+signific(?:ante|ativ[oa])\b",
            r"\btamanho\s+(?:de|do)\s+efeito\b",
            r"\bintervalo\s+de\s+confianca\b",
            r"\bp[\s-]*hacking\b",
        ),
    ),
    ConceptDefinition(
        id="epistemology_popper",
        label="Popper / Falseabilidade / Método Científico",
        category="epistemologia",
        patterns=(
            r"\b(?:karl\s+)?popper\b",
            r"\bfalseabilidade\b",
            r"\bfalsificabilidade\b",
            r"\bfalseavel\b",
            r"\bfalsificavel\b",
            r"\bmetodo\s+cientifico\b",
        ),
    ),
    ConceptDefinition(
        id="meta_analysis",
        label="Meta-análise / Revisão Sistemática",
        category="metodologia",
        patterns=(
            r"\bmeta[\s-]*analise(?:s)?\b",
            r"\brevisao\s+sistematica\b",
            r"\brevisoes\s+sistematicas\b",
        ),
    ),
    ConceptDefinition(
        id="dunning_kruger",
        label="Efeito Dunning-Kruger / Metacognição",
        category="vieses_cognitivos",
        patterns=(
            r"\bdunning[\s-]*kruger\b",
            r"\bmetacognicao\b",
            r"\bmetacognitiv[oa]s?\b",
        ),
    ),
)


def strip_accents(text: str) -> str:
    """Lowercase and strip diacritical marks for accent-insensitive regex matching."""
    decomposed = unicodedata.normalize("NFD", (text or "").casefold())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def parse_pub_year(pub_date: str | None) -> int | None:
    """Extract publication year from RFC-2822 or ISO date strings."""
    raw = (pub_date or "").strip()
    if not raw:
        return None
    try:
        return parsedate_to_datetime(raw).year
    except (TypeError, ValueError):
        m = YEAR_RE.search(raw)
        return int(m.group(1)) if m else None


def load_speaker_map(speaker_map_path: Path | None) -> dict[str, dict[str, str]]:
    """Load file_id -> {SPEAKER_xx: Name} mapping if speaker_map.json is available."""
    if not speaker_map_path or not speaker_map_path.is_file():
        return {}
    raw = json.loads(speaker_map_path.read_text(encoding="utf-8"))
    episodes = raw.get("episodes") if isinstance(raw, dict) else None
    if not isinstance(episodes, dict):
        return {}
    result: dict[str, dict[str, str]] = {}
    for file_id, info in episodes.items():
        if isinstance(info, dict) and isinstance(info.get("mapping"), dict):
            result[str(file_id)] = {
                str(k): str(v) for k, v in info["mapping"].items()
            }
    return result


def resolve_speaker_name(raw_speaker: str | None, mapping: dict[str, str] | None) -> str:
    """Map raw SPEAKER_xx to human name when speaker_map is available, else return raw label."""
    if not raw_speaker:
        return "UNKNOWN"
    if mapping and raw_speaker in mapping:
        return mapping[raw_speaker]
    return raw_speaker


def build_verbatim_excerpt(
    segments: list[dict],
    index: int,
    span_next: bool = False,
    max_chars: int = 260,
) -> tuple[float, float, str]:
    """Return (start_sec, end_sec, verbatim_excerpt) centered on the matching segment."""
    seg = segments[index]
    start_sec = float(seg.get("start", 0.0))
    end_sec = float(seg.get("end", start_sec))
    parts = [(seg.get("text") or "").strip()]
    base_speaker = seg.get("speaker")

    if span_next and index + 1 < len(segments):
        nxt = segments[index + 1]
        end_sec = max(end_sec, float(nxt.get("end", end_sec)))
        nxt_txt = (nxt.get("text") or "").strip()
        if nxt_txt:
            parts.append(nxt_txt)
    elif len(parts[0]) < 60 and index + 1 < len(segments):
        nxt = segments[index + 1]
        nxt_start = float(nxt.get("start", end_sec))
        if nxt.get("speaker") == base_speaker and 0.0 <= nxt_start - end_sec <= 2.5:
            nxt_txt = (nxt.get("text") or "").strip()
            if nxt_txt and len(parts[0]) + 1 + len(nxt_txt) <= max_chars:
                parts.append(nxt_txt)
                end_sec = max(end_sec, float(nxt.get("end", end_sec)))

    excerpt = " ".join(p for p in parts if p).strip()
    if len(excerpt) > max_chars:
        excerpt = excerpt[: max_chars - 1].rstrip() + "…"
    return round(start_sec, 2), round(end_sec, 2), excerpt


def deduplicate_mentions(
    mentions: list[dict],
    window_sec: float = DEFAULT_DEDUP_WINDOW_SEC,
) -> list[dict]:
    """Deduplicate mentions within `window_sec` seconds in the same episode."""
    if not mentions:
        return []
    ordered = sorted(mentions, key=lambda m: (str(m.get("file_id", "")), float(m["start_sec"])))
    deduped: list[dict] = []
    for item in ordered:
        if (
            deduped
            and deduped[-1].get("file_id") == item.get("file_id")
            and float(item["start_sec"]) - float(deduped[-1]["start_sec"]) <= window_sec
        ):
            continue
        deduped.append(item)
    return deduped


def extract_concept_mentions_for_episode(
    segments: list[dict],
    episode_meta: dict,
    compiled_concepts: list[tuple[ConceptDefinition, re.Pattern[str]]],
    speaker_mapping: dict[str, str] | None = None,
    dedup_window_sec: float = DEFAULT_DEDUP_WINDOW_SEC,
) -> dict[str, list[dict]]:
    """Scan an episode's segments and return deduplicated mentions per concept id."""
    norm_texts = [strip_accents(seg.get("text", "")) for seg in segments]
    raw_hits: dict[str, list[dict]] = {defn.id: [] for defn, _ in compiled_concepts}

    for i, seg in enumerate(segments):
        t1 = norm_texts[i]
        if not t1 or is_asr_hallucination(t1):
            continue
        has_next = i + 1 < len(segments)
        t2 = norm_texts[i + 1] if has_next else ""
        gap_ok = (
            has_next
            and bool(t2)
            and not is_asr_hallucination(t2)
            and (float(segments[i + 1].get("start", 0.0)) - float(seg.get("end", 0.0))) <= 3.0
        )
        combined = f"{t1} {t2}" if gap_ok else ""

        for defn, pattern in compiled_concepts:
            matched_single = bool(pattern.search(t1))
            matched_boundary = False
            if not matched_single and gap_ok and combined:
                if pattern.search(combined) and not pattern.search(t2):
                    matched_boundary = True

            if not (matched_single or matched_boundary):
                continue

            start_sec, end_sec, excerpt = build_verbatim_excerpt(
                segments, i, span_next=matched_boundary
            )
            raw_hits[defn.id].append(
                {
                    "file_id": episode_meta["file_id"],
                    "episode_number": episode_meta["episode_number"],
                    "graph_node_id": episode_meta["graph_node_id"],
                    "episode_title": episode_meta["episode_title"],
                    "pub_year": episode_meta["pub_year"],
                    "start_sec": start_sec,
                    "end_sec": end_sec,
                    "speaker": resolve_speaker_name(seg.get("speaker"), speaker_mapping),
                    "excerpt": excerpt,
                    "media_url": episode_meta["media_url"],
                }
            )

    return {
        cid: deduplicate_mentions(hits, window_sec=dedup_window_sec)
        for cid, hits in raw_hits.items()
    }


def build_concept_lifelines(
    transcripts_dir: Path,
    catalog_path: Path,
    nodes_csv_path: Path,
    speaker_map_path: Path | None = None,
    concepts: tuple[ConceptDefinition, ...] = CONCEPT_DEFINITIONS,
    dedup_window_sec: float = DEFAULT_DEDUP_WINDOW_SEC,
) -> dict:
    """Build the full `concept_lifelines.json` payload across all available transcripts."""
    catalog_rows = json.loads(catalog_path.read_text(encoding="utf-8"))
    catalog_by_file_id: dict[str, dict] = {
        str(row["file_id"]): row for row in catalog_rows if "file_id" in row
    }
    nodes_by_id: dict[int, GraphNode]
    nodes_by_norm_title: dict[str, int]
    nodes_by_id, nodes_by_norm_title = load_graph_nodes(nodes_csv_path)
    speaker_maps = load_speaker_map(speaker_map_path)

    compiled = [(defn, defn.compile()) for defn in concepts]
    all_mentions: dict[str, list[dict]] = {defn.id: [] for defn in concepts}

    for path in sorted(transcripts_dir.glob("*.json")):
        file_id = path.stem
        cat_row = catalog_by_file_id.get(file_id)
        if not cat_row:
            continue

        transcript = json.loads(path.read_text(encoding="utf-8"))
        segments = transcript.get("segments")
        if not isinstance(segments, list):
            continue

        ep_num = cat_row.get("number")
        ep_num_int = int(ep_num) if ep_num is not None else None
        title = str(cat_row.get("title") or transcript.get("title") or "").strip()
        graph_node_id = resolve_graph_node_id(
            ep_num_int, title, nodes_by_id, nodes_by_norm_title
        )
        pub_year = parse_pub_year(cat_row.get("pub_date"))
        media_url = direct_media_url(
            str(cat_row.get("enclosure") or transcript.get("source") or "")
        )

        episode_meta = {
            "file_id": file_id,
            "episode_number": ep_num_int,
            "graph_node_id": graph_node_id,
            "episode_title": title,
            "pub_year": pub_year,
            "media_url": media_url,
        }

        ep_hits = extract_concept_mentions_for_episode(
            segments=segments,
            episode_meta=episode_meta,
            compiled_concepts=compiled,
            speaker_mapping=speaker_maps.get(file_id),
            dedup_window_sec=dedup_window_sec,
        )
        for cid, hits in ep_hits.items():
            all_mentions[cid].extend(hits)

    concepts_out: list[dict] = []
    for defn in concepts:
        mentions = all_mentions[defn.id]
        mentions.sort(
            key=lambda m: (
                m["pub_year"] if m["pub_year"] is not None else 9999,
                m["episode_number"] if m["episode_number"] is not None else 999999,
                str(m["file_id"]),
                float(m["start_sec"]),
            )
        )
        episodes_count = len({m["file_id"] for m in mentions})
        concepts_out.append(
            {
                "id": defn.id,
                "label": defn.label,
                "category": defn.category,
                "total_mentions": len(mentions),
                "episodes_count": episodes_count,
                "mentions": mentions,
            }
        )

    concepts_out.sort(key=lambda c: (-c["total_mentions"], c["id"]))
    return {"concepts": concepts_out}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build data/concept_lifelines.json from WhisperX transcripts."
    )
    parser.add_argument(
        "--transcripts-dir",
        type=Path,
        default=Path("data/transcripts/whisperx-large-v3"),
    )
    parser.add_argument(
        "--catalog",
        type=Path,
        default=Path("data/catalog_full.json"),
    )
    parser.add_argument(
        "--nodes-csv",
        type=Path,
        default=Path("public/data/nodes.csv"),
    )
    parser.add_argument(
        "--speaker-map",
        type=Path,
        default=Path("data/speaker_map.json"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/concept_lifelines.json"),
    )
    args = parser.parse_args()

    payload = build_concept_lifelines(
        transcripts_dir=args.transcripts_dir,
        catalog_path=args.catalog,
        nodes_csv_path=args.nodes_csv,
        speaker_map_path=args.speaker_map,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    total = sum(c["total_mentions"] for c in payload["concepts"])
    print(
        f"Wrote {args.output} ({len(payload['concepts'])} concepts, {total} deduplicated mentions)"
    )


if __name__ == "__main__":
    main()
