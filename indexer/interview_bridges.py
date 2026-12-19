"""Build suggested "Convidado <-> tema" bridges between Naruhodo Entrevista and the
regular theme episodes (#1–#481, excluding extras).

Two deterministic signals are used, both labelled as *suggested relationships*
(never citations):

1. Curated concepts — the 16 concept patterns from ``indexer.concept_lifelines``
   are matched against the interview transcripts and cross-referenced with the
   theme-episode mentions already materialised in ``data/concept_lifelines.json``.
2. Keyword / TF-IDF fallback — for topics outside the curated concept set, guest
   speech is matched against theme-episode passages (``data/naruhodo_full.db``)
   with a deterministic TF-IDF cosine similarity.

Output: ``data/interview_bridges.json`` (consumed by ``/api/interview-bridges``
and the Retrospectiva "Naruhodo Entrevista" chapter).

Usage:
    PYTHONPATH=. .venv/bin/python -m indexer.interview_bridges
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import unicodedata

from indexer.concept_lifelines import (
    CONCEPT_DEFINITIONS,
    ConceptDefinition,
    extract_concept_mentions_for_episode,
    parse_pub_year,
)


DEFAULT_INTERVIEWS = Path("data/interviews.json")
DEFAULT_TRANSCRIPTS_DIR = Path("data/transcripts/whisperx-large-v3-entrevistas")
DEFAULT_CONCEPT_LIFELINES = Path("data/concept_lifelines.json")
DEFAULT_THEME_DB = Path("data/naruhodo_full.db")
DEFAULT_OUTPUT = Path("data/interview_bridges.json")

EXCERPT_MAX_CHARS = 240
MAX_GUESTS_PER_CONCEPT = 12
MAX_THEME_EPISODES_PER_CONCEPT = 10
MAX_KEYWORD_EPISODES_PER_GUEST = 6
MAX_CONCEPT_EPISODES_PER_GUEST = 3
MAX_MATCHED_TERMS = 4
MAX_GUEST_THEME_TERMS = 6

RELATION_LABEL = "suggested_theme_bridge"
DISCLAIMER = (
    "Conexões sugeridas por conceitos e vocabulário compartilhado entre as transcrições "
    "das entrevistas e os episódios temáticos. Não são citações nem referências bibliográficas."
)
METHODOLOGY = (
    "Conceitos curados (padrões determinísticos de indexer/concept_lifelines.py) aplicados "
    "ao texto transcrito das entrevistas e cruzados com as menções nos episódios temáticos regulares "
    "(#1–#481, excluindo extras); para temas fora desse conjunto, similaridade TF-IDF entre a fala "
    "do convidado e as passagens dos episódios temáticos regulares. Tudo é relação sugerida, nunca "
    "evidência de citação."
)

EXTRA_TITLE_RE = re.compile(r"^\s*Naruhodo\s+Extra\b", re.IGNORECASE)


def _is_extra_episode(
    episode_number: object,
    file_id: str | None = None,
    title: str | None = None,
) -> bool:
    if episode_number is None:
        return True
    if str(file_id or "").strip().lower().startswith("extra"):
        return True
    if EXTRA_TITLE_RE.match(str(title or "")):
        return True
    return False

PORTUGUESE_STOPWORDS = frozenset(
    """
    a ao aos aquela aquelas aquele aqueles aquilo as até com como da das de dela delas dele
    deles depois do dos e ela elas ele eles em entre era eram essa essas esse esses esta
    estas este estes eu foi fomos for foram fosse fossem há isso isto já lhe lhes mais mas
    me mesmo meu meus minha minhas muito na nas não nem no nos nós nossa nossas nosso nossos
    num numa o os ou para pela pelas pelo pelos por qual quando que quem se sem seu seus
    sua suas são só também te tem tenho ter teu teus tua tuas um uma umas uns você vocês
    vou cada coisa coisas falar fala pra pro porque aí tipo assim então bem bom gente
    agora hoje ainda sobre muito pouco todo toda todos todas outro outra outros outras
    mesmo mesma ser estar foi ser ter fazer dizer poder dar ver saber querer chegar
    passar deixar ficar achar parecer ficar vai vão ia iam tem tinha tinham né olha olhar
    sim não talvez quase sempre nunca tal como onde qualquer alguns algumas algum alguma
    nós vocês isso aquilo disso disto nisso nisto daquele daquela deste desta desse dessa
    """.split()
)

TOKEN_RE = re.compile(r"[a-zA-ZÀ-ÿ]{4,}")


def _norm_token(token: str) -> str:
    decomposed = unicodedata.normalize("NFD", token.casefold())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _trim_excerpt(text: str, max_chars: int = EXCERPT_MAX_CHARS) -> str:
    clean = " ".join((text or "").split())
    if len(clean) <= max_chars:
        return clean
    return clean[: max_chars - 1].rstrip() + "…"


def _load_json(path: Path) -> dict | list | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _load_transcript(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def interview_guest_meta(interview: dict) -> dict:
    return {
        "file_id": str(interview.get("file_id") or ""),
        "episode_number": None,
        "graph_node_id": None,
        "episode_title": interview.get("title") or "",
        "pub_year": int(str(interview.get("pub_date") or "")[:4] or 0) or None,
        "media_url": interview.get("media_url") or "",
    }


def collect_interview_concepts(
    segments: list[dict],
    interview: dict,
    compiled_concepts: list[tuple[ConceptDefinition, re.Pattern[str]]],
) -> dict[str, list[dict]]:
    """Return concept id -> mentions found in one interview transcript."""
    meta = interview_guest_meta(interview)
    raw = extract_concept_mentions_for_episode(segments, meta, compiled_concepts)
    for mentions in raw.values():
        for mention in mentions:
            mention["excerpt"] = _trim_excerpt(mention.get("excerpt") or "")
    return raw


def _sample_from_mentions(mentions: list[dict]) -> dict:
    first = sorted(mentions, key=lambda m: float(m.get("start_sec") or 0.0))[0]
    return {
        "start_sec": first.get("start_sec"),
        "end_sec": first.get("end_sec"),
        "speaker": first.get("speaker"),
        "excerpt": _trim_excerpt(first.get("excerpt") or ""),
    }


def aggregate_theme_side(concept_lifelines: dict | None) -> dict[str, dict]:
    """Group theme-episode mentions from concept_lifelines.json per concept."""
    theme: dict[str, dict] = {}
    if not concept_lifelines:
        return theme
    for concept in concept_lifelines.get("concepts") or []:
        cid = concept.get("id")
        if not cid:
            continue
        episodes: dict[str, dict] = {}
        for mention in concept.get("mentions") or []:
            fid = str(mention.get("file_id") or mention.get("episode_number") or "")
            if not fid:
                continue
            if _is_extra_episode(
                mention.get("episode_number"),
                fid,
                mention.get("episode_title"),
            ):
                continue
            slot = episodes.setdefault(
                fid,
                {
                    "file_id": fid,
                    "episode_number": mention.get("episode_number"),
                    "graph_node_id": mention.get("graph_node_id"),
                    "episode_title": mention.get("episode_title") or "",
                    "pub_year": mention.get("pub_year"),
                    "media_url": mention.get("media_url") or "",
                    "mentions": 0,
                    "_samples": [],
                },
            )
            slot["mentions"] += 1
            slot["_samples"].append(mention)
        ranked = sorted(
            episodes.values(),
            key=lambda e: (-e["mentions"], e.get("episode_number") or 10**6),
        )
        top = []
        for ep in ranked[:MAX_THEME_EPISODES_PER_CONCEPT]:
            sample = _sample_from_mentions(ep["_samples"]) if ep["_samples"] else None
            top.append(
                {
                    "file_id": ep["file_id"],
                    "episode_number": ep["episode_number"],
                    "graph_node_id": ep["graph_node_id"],
                    "episode_title": ep["episode_title"],
                    "pub_year": ep["pub_year"],
                    "media_url": ep["media_url"],
                    "mentions": ep["mentions"],
                    "sample": sample,
                }
            )
        theme[cid] = {
            "label": concept.get("label") or cid,
            "category": concept.get("category") or "",
            "episodes_count": len(episodes),
            "mentions_count": sum(ep["mentions"] for ep in episodes.values()),
            "top_episodes": top,
        }
    return theme


def load_theme_corpus(db_path: Path) -> dict[str, dict]:
    """Load theme-episode passages (boilerplate suppressed) keyed by file_id."""
    if not db_path.is_file():
        return {}
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT e.recording_guid AS guid, e.search_text AS text,
               r.episode_number, r.graph_node_id, r.title, r.pub_date, r.media_url
        FROM evidence e
        JOIN recordings r ON r.guid = e.recording_guid
        WHERE e.kind = 'passage'
          AND COALESCE(e.is_boilerplate, 0) = 0
          AND r.episode_number IS NOT NULL
        """
    ).fetchall()
    conn.close()

    corpus: dict[str, dict] = {}
    for row in rows:
        fid = str(row["episode_number"])
        if _is_extra_episode(row["episode_number"], fid, row["title"]):
            continue
        doc = corpus.setdefault(
            fid,
            {
                "file_id": fid,
                "episode_number": row["episode_number"],
                "graph_node_id": row["graph_node_id"],
                "episode_title": row["title"] or "",
                "pub_year": parse_pub_year(row["pub_date"]),
                "media_url": row["media_url"] or "",
                "text": [],
            },
        )
        text = (row["text"] or "").strip()
        if text:
            doc["text"].append(text)
    for doc in corpus.values():
        doc["text"] = " ".join(doc["text"])
    return corpus


def transcript_text(segments: list[dict]) -> str:
    parts = []
    for seg in segments:
        text = (seg.get("text") or "").strip()
        if text:
            parts.append(text)
    return " ".join(parts)


def compute_keyword_bridges(
    guest_docs: dict[str, str],
    theme_corpus: dict[str, dict],
) -> tuple[dict[str, list[dict]], dict[str, list[dict]]]:
    """TF-IDF cosine bridge between guest speech and theme-episode passages."""
    if not guest_docs or not theme_corpus:
        return {}, {}
    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.metrics.pairwise import linear_kernel
    except Exception:  # pragma: no cover - optional dependency
        return {}, {}

    theme_ids = sorted(theme_corpus.keys())
    theme_texts = [theme_corpus[fid]["text"] for fid in theme_ids]
    guest_ids = sorted(guest_docs.keys())
    guest_texts = [guest_docs[gid] for gid in guest_ids]

    vectorizer = TfidfVectorizer(
        lowercase=True,
        strip_accents="unicode",
        token_pattern=r"(?u)\b[^\W\d_]{4,}\b",
        ngram_range=(1, 2),
        min_df=2,
        max_df=0.6,
        max_features=80000,
        sublinear_tf=True,
        stop_words=sorted({_norm_token(w) for w in PORTUGUESE_STOPWORDS}),
    )
    try:
        theme_matrix = vectorizer.fit_transform(theme_texts)
    except ValueError:
        return {}, {}
    guest_matrix = vectorizer.transform(guest_texts)
    feature_names = vectorizer.get_feature_names_out()
    similarities = linear_kernel(guest_matrix, theme_matrix)

    bridges: dict[str, list[dict]] = {}
    guest_terms: dict[str, list[dict]] = {}
    for row_idx, gid in enumerate(guest_ids):
        row_vec = guest_matrix[row_idx]
        row_terms = sorted(
            ((float(val), feature_names[col]) for col, val in zip(row_vec.indices, row_vec.data)),
            key=lambda item: -item[0],
        )[:MAX_GUEST_THEME_TERMS]
        guest_terms[gid] = [
            {"term": term, "score": round(score, 4)} for score, term in row_terms
        ]

        scores = similarities[row_idx]
        ranked = sorted(
            ((float(scores[j]), j) for j in range(len(theme_ids)) if scores[j] > 0.0),
            key=lambda item: -item[0],
        )[:MAX_KEYWORD_EPISODES_PER_GUEST]
        if not ranked:
            bridges[gid] = []
            continue
        best_score = ranked[0][0]
        entries = []
        for score, j in ranked:
            if score < max(0.04, best_score * 0.55):
                continue
            theme_doc = theme_corpus[theme_ids[j]]
            shared = row_vec.multiply(theme_matrix[j]).tocoo()
            terms = sorted(
                ((float(val), feature_names[col]) for col, val in zip(shared.col, shared.data)),
                key=lambda item: -item[0],
            )
            matched_terms = [term for _, term in terms[:MAX_MATCHED_TERMS]]
            entries.append(
                {
                    "file_id": theme_doc["file_id"],
                    "episode_number": theme_doc["episode_number"],
                    "graph_node_id": theme_doc["graph_node_id"],
                    "episode_title": theme_doc["episode_title"],
                    "pub_year": theme_doc["pub_year"],
                    "media_url": theme_doc["media_url"],
                    "score": round(score, 4),
                    "matched_terms": matched_terms,
                }
            )
        bridges[gid] = entries
    return bridges, guest_terms


def build_interview_bridges(
    interviews_path: Path = DEFAULT_INTERVIEWS,
    transcripts_dir: Path = DEFAULT_TRANSCRIPTS_DIR,
    concept_lifelines_path: Path = DEFAULT_CONCEPT_LIFELINES,
    theme_db_path: Path = DEFAULT_THEME_DB,
    concepts: tuple[ConceptDefinition, ...] = CONCEPT_DEFINITIONS,
) -> dict:
    interviews_doc = _load_json(interviews_path) or {}
    interviews = list(interviews_doc.get("interviews") or [])
    concept_lifelines = _load_json(concept_lifelines_path)
    theme_side = aggregate_theme_side(concept_lifelines if isinstance(concept_lifelines, dict) else None)

    compiled = [(defn, defn.compile()) for defn in concepts]
    concept_defs = {defn.id: defn for defn in concepts}

    guest_concepts: dict[str, dict[str, list[dict]]] = {}
    guest_docs: dict[str, str] = {}
    transcripts_found = 0

    for interview in interviews:
        fid = str(interview.get("file_id") or "")
        if not fid:
            continue
        transcript = _load_transcript(transcripts_dir / f"{fid}.json")
        if not transcript:
            continue
        transcripts_found += 1
        segments = transcript.get("segments") or []
        guest_concepts[fid] = collect_interview_concepts(segments, interview, compiled)
        guest_docs[fid] = transcript_text(segments)

    theme_corpus = load_theme_corpus(theme_db_path)
    keyword_bridges, guest_terms = compute_keyword_bridges(guest_docs, theme_corpus)

    # Per-concept bridge rows
    concept_rows: dict[str, dict] = {}
    for cid, defn in concept_defs.items():
        guest_rows = []
        total_mentions = 0
        for interview in interviews:
            fid = str(interview.get("file_id") or "")
            mentions = (guest_concepts.get(fid) or {}).get(cid) or []
            if not mentions:
                continue
            total_mentions += len(mentions)
            guest_rows.append(
                {
                    "number": interview.get("number"),
                    "file_id": fid,
                    "guest": interview.get("guest") or "Convidado",
                    "field": interview.get("field") or "outros",
                    "field_label": interview.get("field_label") or "",
                    "mentions": len(mentions),
                    "sample": _sample_from_mentions(mentions),
                }
            )
        if not guest_rows:
            continue
        guest_rows.sort(key=lambda g: (-g["mentions"], g.get("number") or 10**6))
        theme_info = theme_side.get(cid) or {
            "episodes_count": 0,
            "mentions_count": 0,
            "top_episodes": [],
        }
        concept_rows[cid] = {
            "id": cid,
            "label": defn.label,
            "category": defn.category,
            "guest_count": len(guest_rows),
            "interview_mentions": total_mentions,
            "theme_episodes_count": theme_info.get("episodes_count", 0),
            "theme_mentions": theme_info.get("mentions_count", 0),
            "relation": RELATION_LABEL,
            "is_citation": False,
            "guests": guest_rows[:MAX_GUESTS_PER_CONCEPT],
            "theme_episodes": theme_info.get("top_episodes", []),
        }

    concepts_out = sorted(
        concept_rows.values(),
        key=lambda c: (-c["guest_count"], -c["interview_mentions"], c["id"]),
    )

    # Per-guest bridge rows (concepts + keyword themes)
    guests_out: list[dict] = []
    guests_with_concepts = 0
    guests_with_keyword = 0
    linked_theme_episodes: set[str] = set()
    for interview in interviews:
        fid = str(interview.get("file_id") or "")
        mentions_by_concept = guest_concepts.get(fid) or {}
        concept_entries = []
        for cid, mentions in mentions_by_concept.items():
            if not mentions:
                continue
            defn = concept_defs[cid]
            theme_info = theme_side.get(cid) or {}
            concept_entries.append(
                {
                    "id": cid,
                    "label": defn.label,
                    "category": defn.category,
                    "mentions": len(mentions),
                    "theme_episodes_count": theme_info.get("episodes_count", 0),
                    "sample": _sample_from_mentions(mentions),
                }
            )
        concept_entries.sort(key=lambda c: (-c["mentions"], c["id"]))

        keyword_entries = keyword_bridges.get(fid) or []
        related: dict[str, dict] = {}
        for concept in concept_entries:
            theme_info = theme_side.get(concept["id"]) or {}
            for ep in (theme_info.get("top_episodes") or [])[:MAX_CONCEPT_EPISODES_PER_GUEST]:
                key = str(ep.get("file_id") or ep.get("episode_number"))
                existing = related.setdefault(
                    key,
                    {
                        "file_id": ep.get("file_id"),
                        "episode_number": ep.get("episode_number"),
                        "graph_node_id": ep.get("graph_node_id"),
                        "episode_title": ep.get("episode_title") or "",
                        "pub_year": ep.get("pub_year"),
                        "media_url": ep.get("media_url") or "",
                        "methods": [],
                        "concepts": [],
                        "score": 0.0,
                        "matched_terms": [],
                        "sample": None,
                    },
                )
                if "concept" not in existing["methods"]:
                    existing["methods"].append("concept")
                if concept["label"] not in existing["concepts"]:
                    existing["concepts"].append(concept["label"])
                if not existing["sample"] and ep.get("sample"):
                    existing["sample"] = ep.get("sample")
                existing["score"] = max(existing["score"], 0.5)
        for kw in keyword_entries:
            key = str(kw.get("file_id") or kw.get("episode_number"))
            existing = related.setdefault(
                key,
                {
                    "file_id": kw.get("file_id"),
                    "episode_number": kw.get("episode_number"),
                    "graph_node_id": kw.get("graph_node_id"),
                    "episode_title": kw.get("episode_title") or "",
                    "pub_year": kw.get("pub_year"),
                    "media_url": kw.get("media_url") or "",
                    "methods": [],
                    "concepts": [],
                    "score": 0.0,
                    "matched_terms": [],
                    "sample": None,
                },
            )
            if "keyword" not in existing["methods"]:
                existing["methods"].append("keyword")
            for term in kw.get("matched_terms") or []:
                if term not in existing["matched_terms"]:
                    existing["matched_terms"].append(term)
            existing["score"] = round(max(existing["score"], float(kw.get("score") or 0.0)), 4)

        related_rows = sorted(
            related.values(),
            key=lambda r: (-("concept" in r["methods"]), -r["score"], r.get("episode_number") or 10**6),
        )[:MAX_KEYWORD_EPISODES_PER_GUEST]
        for row in related_rows:
            row["relation"] = RELATION_LABEL
            row["is_citation"] = False
            linked_theme_episodes.add(str(row.get("file_id") or row.get("episode_number")))

        if concept_entries:
            guests_with_concepts += 1
        if keyword_entries:
            guests_with_keyword += 1

        guests_out.append(
            {
                "number": interview.get("number"),
                "file_id": fid,
                "guest": interview.get("guest") or "Convidado",
                "role": interview.get("role") or "",
                "field": interview.get("field") or "outros",
                "field_label": interview.get("field_label") or "",
                "pub_date": interview.get("pub_date") or "",
                "has_transcript": fid in guest_concepts,
                "concepts": concept_entries,
                "keyword_themes": guest_terms.get(fid) or [],
                "related_theme_episodes": related_rows,
                "relation": RELATION_LABEL,
                "is_citation": False,
            }
        )

    guests_out.sort(key=lambda g: g.get("number") or 10**6)

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "relation": RELATION_LABEL,
        "is_citation": False,
        "disclaimer": DISCLAIMER,
        "methodology": METHODOLOGY,
        "summary": {
            "guests_total": len(interviews),
            "transcripts_found": transcripts_found,
            "guests_with_concepts": guests_with_concepts,
            "guests_with_keyword_matches": guests_with_keyword,
            "concepts_bridged": len(concepts_out),
            "interview_concept_mentions": sum(c["interview_mentions"] for c in concepts_out),
            "theme_episodes_linked": len(linked_theme_episodes),
        },
        "concepts": concepts_out,
        "guests": guests_out,
    }
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interviews", type=Path, default=DEFAULT_INTERVIEWS)
    parser.add_argument("--transcripts-dir", type=Path, default=DEFAULT_TRANSCRIPTS_DIR)
    parser.add_argument("--concept-lifelines", type=Path, default=DEFAULT_CONCEPT_LIFELINES)
    parser.add_argument("--theme-db", type=Path, default=DEFAULT_THEME_DB)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    payload = build_interview_bridges(
        interviews_path=args.interviews,
        transcripts_dir=args.transcripts_dir,
        concept_lifelines_path=args.concept_lifelines,
        theme_db_path=args.theme_db,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    s = payload["summary"]
    print(
        f"Interview bridges: {s['concepts_bridged']} concepts bridged, "
        f"{s['guests_with_concepts']}/{s['guests_total']} guests with curated concepts "
        f"({s['interview_concept_mentions']} mentions), "
        f"{s['guests_with_keyword_matches']} guests with keyword matches, "
        f"{s['theme_episodes_linked']} theme episodes linked"
    )
    print(f"  -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
