"""Tests for the suggested "Convidado ↔ tema" interview bridge layer."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from indexer.interview_bridges import (
    DISCLAIMER,
    RELATION_LABEL,
    build_interview_bridges,
    collect_interview_concepts,
    compute_keyword_bridges,
)
from indexer.concept_lifelines import CONCEPT_DEFINITIONS
from search.api import create_app
from tests.test_api_v2 import _build_studio_fixture


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _write_theme_db(db_path: Path) -> None:
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
        CREATE TABLE recordings (
            guid TEXT PRIMARY KEY,
            episode_number INTEGER,
            graph_node_id INTEGER,
            title TEXT,
            pub_date TEXT,
            media_url TEXT
        );
        CREATE TABLE evidence (
            rowid INTEGER PRIMARY KEY AUTOINCREMENT,
            recording_guid TEXT,
            kind TEXT,
            search_text TEXT,
            is_boilerplate INTEGER
        );
        """
    )
    recordings = [
        ("g54", 54, 54, "Naruhodo #54 - Como funciona o efeito placebo?", "Mon, 10 Apr 2017 00:00:00 +0000"),
        ("g55", 55, 55, "Naruhodo #55 - Memória e sono", "Mon, 17 Apr 2017 00:00:00 +0000"),
        ("g56", 56, 56, "Naruhodo #56 - Corpo e movimento", "Mon, 24 Apr 2017 00:00:00 +0000"),
        ("g57", 57, 57, "Naruhodo #57 - Fígado e vacina", "Mon, 1 May 2017 00:00:00 +0000"),
        ("g58", 58, 58, "Naruhodo #58 - Futebol e estatística", "Mon, 8 May 2017 00:00:00 +0000"),
    ]
    for guid, number, node, title, pub in recordings:
        conn.execute(
            "INSERT INTO recordings (guid, episode_number, graph_node_id, title, pub_date, media_url) VALUES (?,?,?,?,?,?)",
            (guid, number, node, title, pub, f"https://cdn.simplecast.com/audio/{number}.mp3"),
        )
    passages = [
        ("g54", "passage", "memoria sono neurociencia aprendizado efeito placebo placebo", 0),
        ("g55", "passage", "memoria sono neurociencia aprendizado corpo", 0),
        ("g56", "passage", "corpo movimento equilibrio postura", 0),
        ("g57", "passage", "figado vacina imunidade alimento", 0),
        ("g58", "passage", "futebol estatistica numeros dado", 0),
        ("g54", "passage", "recado patrocinador abertura", 1),
    ]
    for guid, kind, text, boilerplate in passages:
        conn.execute(
            "INSERT INTO evidence (recording_guid, kind, search_text, is_boilerplate) VALUES (?,?,?,?)",
            (guid, kind, text, boilerplate),
        )
    conn.commit()
    conn.close()


def _write_bridge_fixture(tmp_path: Path) -> dict[str, Path]:
    data_dir = tmp_path / "data"
    tr_dir = data_dir / "transcripts"
    tr_dir.mkdir(parents=True)

    _write_json(
        data_dir / "interviews.json",
        {
            "summary": {"total": 2},
            "interviews": [
                {
                    "file_id": "entrevista-01",
                    "number": 1,
                    "title": "Naruhodo Entrevista #01 - Nina da Hora",
                    "guest": "Nina da Hora",
                    "role": "cientista da computação e hacker ativista",
                    "field": "exatas",
                    "field_label": "Exatas, Computação & Engenharia",
                    "pub_date": "2023-09-11",
                    "media_url": "https://cdn.simplecast.com/audio/entrevista-01.mp3",
                    "has_transcript": True,
                },
                {
                    "file_id": "entrevista-02",
                    "number": 2,
                    "title": "Naruhodo Entrevista #02 - Marcelo Nery",
                    "guest": "Marcelo Nery",
                    "role": "sociólogo",
                    "field": "humanas",
                    "field_label": "Humanas & Ciências Sociais",
                    "pub_date": "2023-09-18",
                    "media_url": "https://cdn.simplecast.com/audio/entrevista-02.mp3",
                    "has_transcript": True,
                },
            ],
        },
    )
    _write_json(
        tr_dir / "entrevista-01.json",
        {
            "file_id": "entrevista-01",
            "segments": [
                {
                    "start": 2.0,
                    "end": 8.0,
                    "text": "Podcast Naruhodo com Ken Fujioka e Altay de Souza. Ciência, psicologia, estatística.",
                    "speaker": "SPEAKER_00",
                },
                {
                    "start": 60.0,
                    "end": 66.0,
                    "text": "O efeito placebo aparece muito nesse debate sobre método.",
                    "speaker": "SPEAKER_00",
                },
                {
                    "start": 200.0,
                    "end": 205.0,
                    "text": "E o placebo mostra como a expectativa muda o resultado.",
                    "speaker": "SPEAKER_00",
                },
            ],
        },
    )
    _write_json(
        tr_dir / "entrevista-02.json",
        {
            "file_id": "entrevista-02",
            "segments": [
                {
                    "start": 10.0,
                    "end": 16.0,
                    "text": "A memoria e o sono mudam com a neurociencia e o aprendizado.",
                    "speaker": "SPEAKER_00",
                }
            ],
        },
    )
    _write_json(
        data_dir / "concept_lifelines.json",
        {
            "concepts": [
                {
                    "id": "placebo",
                    "label": "Efeito Placebo / Nocebo",
                    "category": "metodologia",
                    "total_mentions": 2,
                    "episodes_count": 1,
                    "mentions": [
                        {
                            "file_id": "54",
                            "episode_number": 54,
                            "graph_node_id": 54,
                            "episode_title": "Naruhodo #54 - Como funciona o efeito placebo?",
                            "pub_year": 2017,
                            "start_sec": 100.0,
                            "end_sec": 104.0,
                            "speaker": "Altay de Souza",
                            "excerpt": "O efeito placebo é fascinante.",
                            "media_url": "https://chtbl.com/track/ABC/cdn.simplecast.com/audio/54.mp3",
                        },
                        {
                            "file_id": "54",
                            "episode_number": 54,
                            "graph_node_id": 54,
                            "episode_title": "Naruhodo #54 - Como funciona o efeito placebo?",
                            "pub_year": 2017,
                            "start_sec": 300.0,
                            "end_sec": 305.0,
                            "speaker": "Altay de Souza",
                            "excerpt": "Placebo e nocebo andam juntos.",
                            "media_url": "https://chtbl.com/track/ABC/cdn.simplecast.com/audio/54.mp3",
                        },
                    ],
                }
            ]
        },
    )
    db_path = data_dir / "naruhodo_full.db"
    _write_theme_db(db_path)
    return {
        "interviews": data_dir / "interviews.json",
        "transcripts": tr_dir,
        "lifelines": data_dir / "concept_lifelines.json",
        "db": db_path,
    }


def test_collect_concepts_skips_hallucination_and_dedups(tmp_path: Path):
    paths = _write_bridge_fixture(tmp_path)
    transcript = json.loads((paths["transcripts"] / "entrevista-01.json").read_text(encoding="utf-8"))
    interview = {
        "file_id": "entrevista-01",
        "title": "Naruhodo Entrevista #01 - Nina da Hora",
        "pub_date": "2023-09-11",
        "media_url": "https://cdn.simplecast.com/audio/entrevista-01.mp3",
    }
    compiled = [(d, d.compile()) for d in CONCEPT_DEFINITIONS]
    mentions = collect_interview_concepts(transcript["segments"], interview, compiled)
    placebo = mentions["placebo"]
    assert len(placebo) == 2
    assert placebo[0]["start_sec"] == 60.0
    assert "placebo" in placebo[0]["excerpt"].lower()
    assert len(placebo[0]["excerpt"]) <= 240
    # Hallucination segment at t=2s is suppressed
    assert all(m["start_sec"] >= 60.0 for m in placebo)


def test_build_interview_bridges_labels_and_links(tmp_path: Path):
    paths = _write_bridge_fixture(tmp_path)
    payload = build_interview_bridges(
        interviews_path=paths["interviews"],
        transcripts_dir=paths["transcripts"],
        concept_lifelines_path=paths["lifelines"],
        theme_db_path=paths["db"],
    )

    assert payload["relation"] == RELATION_LABEL
    assert payload["is_citation"] is False
    assert payload["disclaimer"] == DISCLAIMER

    summary = payload["summary"]
    assert summary["guests_total"] == 2
    assert summary["transcripts_found"] == 2
    assert summary["guests_with_concepts"] == 1
    assert summary["concepts_bridged"] == 1
    assert summary["guests_with_keyword_matches"] == 1

    concept = payload["concepts"][0]
    assert concept["id"] == "placebo"
    assert concept["is_citation"] is False
    assert concept["relation"] == RELATION_LABEL
    assert concept["guest_count"] == 1
    assert concept["interview_mentions"] == 2
    assert concept["theme_episodes_count"] == 1
    assert concept["theme_mentions"] == 2
    assert concept["guests"][0]["guest"] == "Nina da Hora"
    assert concept["guests"][0]["mentions"] == 2
    assert concept["guests"][0]["sample"]["start_sec"] == 60.0
    theme_ep = concept["theme_episodes"][0]
    assert theme_ep["episode_number"] == 54
    assert theme_ep["mentions"] == 2
    assert theme_ep["sample"]["excerpt"] == "O efeito placebo é fascinante."

    guests_by_num = {g["number"]: g for g in payload["guests"]}
    nina = guests_by_num[1]
    assert nina["has_transcript"] is True
    assert [c["id"] for c in nina["concepts"]] == ["placebo"]
    concept_links = [r for r in nina["related_theme_episodes"] if "concept" in r["methods"]]
    assert concept_links and concept_links[0]["episode_number"] == 54
    assert all(r["is_citation"] is False and r["relation"] == RELATION_LABEL for r in nina["related_theme_episodes"])

    marcelo = guests_by_num[2]
    assert marcelo["concepts"] == []
    keyword_links = [r for r in marcelo["related_theme_episodes"] if "keyword" in r["methods"]]
    assert keyword_links, "keyword fallback should bridge guests outside the curated concept set"
    matched_terms = {term for link in keyword_links for term in link["matched_terms"]}
    assert {"memoria", "sono"} & matched_terms
    assert keyword_links[0]["episode_number"] in {54, 55}


def test_api_interview_bridges_endpoint_graceful_and_populated(tmp_path: Path):
    db_path, data_dir, public_data_dir, emb = _build_studio_fixture(tmp_path)
    from search.engine import SearchEngine

    engine = SearchEngine(db_path, embedder=emb, speaker_map_path=data_dir / "speaker_map.json")
    app = create_app(engine=engine, data_dir=data_dir, public_data_dir=public_data_dir)
    client = TestClient(app)

    missing = client.get("/api/interview-bridges").json()
    assert missing["available"] is False
    assert missing["is_citation"] is False
    assert missing["concepts"] == [] and missing["guests"] == []
    assert client.get("/api/health").json()["layers"]["interview_bridges"] is False

    chartable = "https://chtbl.com/track/ABC/cdn.simplecast.com/audio/363.mp3"
    _write_json(
        data_dir / "interview_bridges.json",
        {
            "relation": RELATION_LABEL,
            "is_citation": False,
            "disclaimer": DISCLAIMER,
            "summary": {"guests_total": 1, "concepts_bridged": 1},
            "concepts": [
                {
                    "id": "placebo",
                    "label": "Efeito Placebo / Nocebo",
                    "category": "metodologia",
                    "guest_count": 1,
                    "interview_mentions": 1,
                    "theme_episodes_count": 1,
                    "theme_mentions": 1,
                    "relation": RELATION_LABEL,
                    "is_citation": False,
                    "guests": [
                        {
                            "number": 1,
                            "file_id": "entrevista-01",
                            "guest": "Nina da Hora",
                            "field": "exatas",
                            "mentions": 1,
                            "sample": {"start_sec": 60.0, "end_sec": 66.0, "speaker": "SPEAKER_00", "excerpt": "Efeito placebo..."},
                        }
                    ],
                    "theme_episodes": [
                        {
                            "file_id": "363",
                            "episode_number": 363,
                            "graph_node_id": 363,
                            "episode_title": "Naruhodo #363 - Jejum de dopamina funciona?",
                            "pub_year": 2022,
                            "media_url": chartable,
                            "mentions": 1,
                            "sample": {
                                "start_sec": 100.0,
                                "end_sec": 105.0,
                                "speaker": "Altay de Souza",
                                "excerpt": "Efeito placebo...",
                                "media_url": chartable,
                            },
                        }
                    ],
                }
            ],
            "guests": [
                {
                    "number": 1,
                    "file_id": "entrevista-01",
                    "guest": "Nina da Hora",
                    "field": "exatas",
                    "concepts": [],
                    "keyword_themes": [{"term": "placebo", "score": 0.1}],
                    "related_theme_episodes": [
                        {
                            "file_id": "363",
                            "episode_number": 363,
                            "graph_node_id": 363,
                            "episode_title": "Naruhodo #363 - Jejum de dopamina funciona?",
                            "pub_year": 2022,
                            "media_url": chartable,
                            "methods": ["keyword"],
                            "concepts": [],
                            "score": 0.1,
                            "matched_terms": ["placebo"],
                            "sample": None,
                            "relation": RELATION_LABEL,
                            "is_citation": False,
                        }
                    ],
                    "relation": RELATION_LABEL,
                    "is_citation": False,
                }
            ],
        },
    )

    res = client.get("/api/interview-bridges")
    assert res.status_code == 200
    body = res.json()
    assert body["available"] is True
    assert body["relation"] == RELATION_LABEL
    assert body["is_citation"] is False
    assert body["disclaimer"] == DISCLAIMER
    ep = body["concepts"][0]["theme_episodes"][0]
    assert ep["media_url"] == "https://cdn.simplecast.com/audio/363.mp3"
    assert ep["sample"]["media_url"] == "https://cdn.simplecast.com/audio/363.mp3"
    related = body["guests"][0]["related_theme_episodes"][0]
    assert related["media_url"] == "https://cdn.simplecast.com/audio/363.mp3"
    assert related["is_citation"] is False
    assert client.get("/api/health").json()["layers"]["interview_bridges"] is True


def test_compute_keyword_bridges_stopword_only_returns_empty_tuples() -> None:
    """TfidfVectorizer ValueError on empty vocab must still return a 2-tuple."""
    result = compute_keyword_bridges(
        {"guest-1": "de que para com"},
        {"theme-1": {"text": "de que para com"}},
    )
    assert result == ({}, {})


def test_interview_bridges_excludes_extra_episodes(tmp_path: Path) -> None:
    """Extra episodes must never appear in bridges, while regular episodes (even without graph_node_id) stay."""
    paths = _write_bridge_fixture(tmp_path)
    # Add an extra episode with very high lexical overlap + a regular #480 without graph_node_id
    conn = sqlite3.connect(str(paths["db"]))
    conn.execute(
        "INSERT INTO recordings (guid, episode_number, graph_node_id, title, pub_date, media_url) VALUES (?,?,?,?,?,?)",
        ("g-extra-4", None, None, "Naruhodo Extra - Inovação farmacêutica", "Mon, 1 May 2023 00:00:00 +0000", "https://cdn.simplecast.com/audio/extra4.mp3"),
    )
    conn.execute(
        "INSERT INTO recordings (guid, episode_number, graph_node_id, title, pub_date, media_url) VALUES (?,?,?,?,?,?)",
        ("g480", 480, None, "Naruhodo #480 - Por que nos coçamos?", "Mon, 1 Dec 2025 00:00:00 +0000", "https://cdn.simplecast.com/audio/480.mp3"),
    )
    conn.execute(
        "INSERT INTO evidence (recording_guid, kind, search_text, is_boilerplate) VALUES (?,?,?,?)",
        ("g-extra-4", "passage", "memoria sono neurociencia aprendizado efeito placebo placebo aristoteles causas", 0),
    )
    conn.execute(
        "INSERT INTO evidence (recording_guid, kind, search_text, is_boilerplate) VALUES (?,?,?,?)",
        ("g480", "passage", "causas aristoteles efeito placebo memoria sono neurociencia", 0),
    )
    conn.commit()
    conn.close()

    # Add an extra-episode mention and a regular #480 mention into concept_lifelines.json
    lifelines = json.loads(paths["lifelines"].read_text(encoding="utf-8"))
    assert lifelines.get("concepts")
    lifelines["concepts"][0]["mentions"].extend(
        [
            {
                "file_id": "extra-04",
                "episode_number": None,
                "graph_node_id": None,
                "episode_title": "Naruhodo Extra - Inovação farmacêutica",
                "pub_year": 2023,
                "media_url": "https://cdn.simplecast.com/audio/extra4.mp3",
                "start_sec": 10.0,
                "end_sec": 20.0,
                "speaker": "Altay",
                "excerpt": "Menção em episódio extra",
            },
            {
                "file_id": "480",
                "episode_number": 480,
                "graph_node_id": None,
                "episode_title": "Naruhodo #480 - Por que nos coçamos?",
                "pub_year": 2025,
                "media_url": "https://cdn.simplecast.com/audio/480.mp3",
                "start_sec": 30.0,
                "end_sec": 45.0,
                "speaker": "Altay",
                "excerpt": "Menção em episódio regular 480 sem graph_node_id",
            },
        ]
    )
    _write_json(paths["lifelines"], lifelines)

    payload = build_interview_bridges(
        interviews_path=paths["interviews"],
        transcripts_dir=paths["transcripts"],
        concept_lifelines_path=paths["lifelines"],
        theme_db_path=paths["db"],
    )

    concept_eps = [ep for c in payload["concepts"] for ep in c.get("theme_episodes") or []]
    guest_eps = [ep for g in payload["guests"] for ep in g.get("related_theme_episodes") or []]
    for ep in concept_eps + guest_eps:
        assert ep.get("episode_number") is not None
        assert not str(ep.get("file_id") or "").lower().startswith("extra")
        assert not str(ep.get("episode_title") or "").lower().startswith("naruhodo extra")

    assert any(ep.get("episode_number") == 480 for ep in concept_eps)
    # Extra mentions should not inflate theme_mentions beyond actual counted regular episodes
    for c in payload["concepts"]:
        assert c["theme_mentions"] >= len(c["theme_episodes"])
