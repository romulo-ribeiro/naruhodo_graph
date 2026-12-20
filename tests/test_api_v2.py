"""Comprehensive tests for Research Studio v2 FastAPI endpoints, speaker filtering, and graceful degradation."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from indexer.build_index import index_corpus
from indexer.catalog import CatalogRecording
from search.api import create_app
from search.engine import SearchEngine, default_db_path
from tests.test_index import FakeEmbedder


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _build_studio_fixture(tmp_path: Path) -> tuple[Path, Path, Path, FakeEmbedder]:
    data_dir = tmp_path / "data"
    public_data_dir = tmp_path / "public" / "data"
    tr_dir = tmp_path / "tr"
    data_dir.mkdir(parents=True)
    public_data_dir.mkdir(parents=True)
    tr_dir.mkdir(parents=True)

    # Baseline Patrick Natan CSVs (up to #479, missing #480 and #481)
    (public_data_dir / "nodes.csv").write_text(
        "transcricao_copiada;numero;titulo;youtube_url;youtube_url_parte_2\n"
        "FALSE;159;A ciência consegue explicar tudo?;https://youtu.be/159;https://youtu.be/160\n"
        "FALSE;363;Jejum de dopamina funciona?;https://youtu.be/363;\n"
        "FALSE;479;Episódio 479;https://youtu.be/479;\n",
        encoding="utf-8",
    )
    (public_data_dir / "edges.csv").write_text(
        "ep,referencia\n363,159\n",
        encoding="utf-8",
    )

    # Catalog including Chartable-wrapped URLs and new episodes #480/#481
    _write_json(
        data_dir / "catalog_full.json",
        [
            {
                "file_id": "159",
                "number": 159,
                "kind": "regular",
                "title": "Naruhodo #159 - A ciência consegue explicar tudo? - Parte 1 de 2",
                "guid": "guid-159",
                "pub_date": "Mon, 19 Nov 2018 00:00:00 +0000",
                "enclosure": "https://chtbl.com/track/ABC/cdn.simplecast.com/audio/159.mp3",
                "duration_sec": 2400,
            },
            {
                "file_id": "363",
                "number": 363,
                "kind": "regular",
                "title": "Naruhodo #363 - Jejum de dopamina funciona?",
                "guid": "guid-363",
                "pub_date": "Mon, 5 Dec 2022 00:00:00 +0000",
                "enclosure": "https://chtbl.com/track/ABC/cdn.simplecast.com/audio/363.mp3",
                "duration_sec": 3250,
            },
            {
                "file_id": "480",
                "number": 480,
                "kind": "regular",
                "title": "Naruhodo #480 - Por que nos coçamos?",
                "guid": "guid-480",
                "pub_date": "Thu, 15 Jan 2026 00:00:00 +0000",
                "enclosure": "https://chtbl.com/track/ABC/cdn.simplecast.com/audio/480.mp3",
                "duration_sec": 2900,
            },
            {
                "file_id": "481",
                "number": 481,
                "kind": "regular",
                "title": "Naruhodo #481 - O que é limerência e como lidar com ela?",
                "guid": "guid-481",
                "pub_date": "Thu, 22 Jan 2026 00:00:00 +0000",
                "enclosure": "https://chtbl.com/track/ABC/cdn.simplecast.com/audio/481.mp3",
                "duration_sec": 3100,
            },
        ],
    )

    # Transcripts with distinct speakers for #159 and #363
    _write_json(
        tr_dir / "159.json",
        {
            "number": 159,
            "title": "Naruhodo #159 - A ciência consegue explicar tudo? - Parte 1 de 2",
            "guid": "guid-159",
            "sha256": "a" * 64,
            "duration": 2400.0,
            "provenance": "ASR: whisperx/large-v3",
            "segments": [
                {
                    "start": 400.0,
                    "end": 455.0,
                    "text": "As quatro causas de Aristóteles explicam como hábitos e causalidade científica funcionam.",
                    "speaker": "SPEAKER_00",
                },
                {
                    "start": 460.0,
                    "end": 500.0,
                    "text": "Ken pergunta por que a mudança de hábitos depende do método científico.",
                    "speaker": "SPEAKER_01",
                },
            ],
        },
    )
    _write_json(
        tr_dir / "363.json",
        {
            "number": 363,
            "title": "Naruhodo #363 - Jejum de dopamina funciona?",
            "guid": "guid-363",
            "sha256": "b" * 64,
            "duration": 3250.0,
            "provenance": "ASR: whisperx/large-v3",
            "segments": [
                {
                    "start": 1200.0,
                    "end": 1265.0,
                    "text": "A mudança de hábitos exige reduzir estímulos de reforço imediato no ambiente.",
                    "speaker": "SPEAKER_00",
                },
                {
                    "start": 1600.0,
                    "end": 1650.0,
                    "text": "Eu fico curioso sobre jejum de dopamina e mudança de hábitos no celular.",
                    "speaker": "SPEAKER_01",
                },
            ],
        },
    )

    recs = [
        CatalogRecording(
            guid="guid-159",
            episode_number=159,
            title="Naruhodo #159 - A ciência consegue explicar tudo? - Parte 1 de 2",
            graph_node_id=159,
            pub_date="Mon, 19 Nov 2018 00:00:00 +0000",
            show_note_url="https://example.com/159",
            media_url="https://chtbl.com/track/ABC/cdn.simplecast.com/audio/159.mp3",
            notes_html=(
                "<p>REFERÊNCIAS</p>"
                "<p>Aristotle Four Causes Paper<br/>https://doi.org/10.1000/aristotle-159</p>"
            ),
        ),
        CatalogRecording(
            guid="guid-363",
            episode_number=363,
            title="Naruhodo #363 - Jejum de dopamina funciona?",
            graph_node_id=363,
            pub_date="Mon, 5 Dec 2022 00:00:00 +0000",
            show_note_url="https://example.com/363",
            media_url="https://chtbl.com/track/ABC/cdn.simplecast.com/audio/363.mp3",
            notes_html=(
                "<p>REFERÊNCIAS</p>"
                "<p>Dopamine fasting review<br/>https://doi.org/10.1000/dopamine-363</p>"
                "<p>Aristotle Four Causes Paper<br/>https://doi.org/10.1000/aristotle-159</p>"
            ),
        ),
    ]

    db_path = data_dir / "naruhodo.db"
    emb = FakeEmbedder()
    index_corpus(db_path, recs, tr_dir, emb)
    return db_path, data_dir, public_data_dir, emb


def test_default_db_path_prefers_full_over_pilot(tmp_path: Path):
    pilot = tmp_path / "naruhodo.db"
    pilot.write_text("", encoding="utf-8")
    assert default_db_path(tmp_path) == pilot

    full = tmp_path / "naruhodo_full.db"
    full.write_text("", encoding="utf-8")
    assert default_db_path(tmp_path) == full


def test_graceful_degradation_when_track_layers_absent(tmp_path: Path):
    db_path, data_dir, public_data_dir, emb = _build_studio_fixture(tmp_path)
    engine = SearchEngine(db_path, embedder=emb, speaker_map_path=data_dir / "speaker_map.json")
    app = create_app(engine=engine, data_dir=data_dir, public_data_dir=public_data_dir)
    client = TestClient(app)

    # Health reports all 8 layer flags cleanly as False
    h = client.get("/api/health").json()
    assert h["status"] == "ok"
    for key in (
        "speaker_map",
        "citations_audited",
        "cocitations",
        "science_stats",
        "lifelines",
        "dynamics",
        "atlas",
        "related_episodes",
        "interviews",
    ):
        assert h["layers"][key] is False

    # Atlas degrades cleanly with available: False while still computing search highlight IDs
    atlas = client.get("/api/atlas", params={"q": "mudança de hábitos"}).json()
    assert atlas["available"] is False
    assert atlas["points"] == []
    assert "363" in atlas["highlighted_file_ids"]

    # Science, dynamics, lifelines degrade cleanly
    assert client.get("/api/stats/science").json()["available"] is False
    assert client.get("/api/stats/dynamics").json()["available"] is False
    assert client.get("/api/lifelines").json()["available"] is False

    # Graph layers falls back to edges.csv and includes #480 and #481 from catalog_full.json
    gl = client.get("/api/graph/layers").json()
    node_ids = {n["id"] for n in gl["nodes"]}
    assert {159, 363, 479, 480, 481}.issubset(node_ids)
    assert gl["sources"]["citations"] == "edges_csv"
    assert len(gl["citations"]) == 1
    assert gl["citations"][0]["source_node"] == 363
    assert gl["citations"][0]["target_node"] == 159
    # Chartable redirect stripped on nodes
    node_363 = next(n for n in gl["nodes"] if n["id"] == 363)
    assert node_363["media_url"] == "https://cdn.simplecast.com/audio/363.mp3"

    # Unknown recording returns 404
    assert client.get("/api/recording/99999").status_code == 404


def test_speaker_filter_direct_media_url_and_trilha(tmp_path: Path):
    db_path, data_dir, public_data_dir, emb = _build_studio_fixture(tmp_path)

    # Provide Track A speaker_map.json so SPEAKER_00 -> Altay de Souza, SPEAKER_01 -> Ken Fujioka
    _write_json(
        data_dir / "speaker_map.json",
        {
            "episodes": {
                "159": {"file_id": "159", "mapping": {"SPEAKER_00": "Altay de Souza", "SPEAKER_01": "Ken Fujioka"}, "confidence": 0.96},
                "363": {"file_id": "363", "mapping": {"SPEAKER_00": "Altay de Souza", "SPEAKER_01": "Ken Fujioka"}, "confidence": 0.98},
            },
            "summary": {"total": 2, "high_confidence": 2, "needs_review": 0},
        },
    )

    engine = SearchEngine(db_path, embedder=emb, speaker_map_path=data_dir / "speaker_map.json")
    app = create_app(engine=engine, data_dir=data_dir, public_data_dir=public_data_dir)
    client = TestClient(app)

    # Filter by Altay (case-insensitive substring)
    res_altay = client.get("/api/search", params={"q": "mudança de hábitos", "speaker": "altay"}).json()
    assert len(res_altay["passages"]) >= 1
    for p in res_altay["passages"]:
        assert "altay" in p["speaker"].lower()
        assert "chtbl.com" not in p["media_url"]
        assert p["media_url"].startswith("https://cdn.simplecast.com/")

    # Filter by Ken
    res_ken = client.get("/api/search", params={"q": "mudança de hábitos", "speaker": "Ken"}).json()
    assert len(res_ken["passages"]) >= 1
    for p in res_ken["passages"]:
        assert "ken" in p["speaker"].lower()

    # Non-existent speaker returns 0 passages
    res_none = client.get("/api/search", params={"q": "mudança de hábitos", "speaker": "Einstein"}).json()
    assert res_none["passages"] == []

    # /api/trilha builds deterministic chronological distinct-episode playlist with 2-3 min bounds + deduped reading list
    trilha = client.get("/api/trilha", params={"q": "mudança de hábitos", "max_clips": 6}).json()
    assert trilha["episode_count"] == 2
    clips = trilha["clips"]
    # Ordered chronologically (#159 before #363)
    assert [c["episode_number"] for c in clips] == [159, 363]
    assert clips[0]["step"] == 1 and clips[0]["stage"] == "Fundamento"
    assert clips[1]["step"] == 2 and clips[1]["stage"] == "Síntese"
    for c in clips:
        dur = c["clip_end_sec"] - c["clip_start_sec"]
        assert 115.0 <= dur <= 185.0
        assert "chtbl.com" not in c["media_url"]

    # Reading list deduplicates doi:10.1000/aristotle-159 shared across #159 and #363
    keys = [r["canonical_key"] for r in trilha["reading_list"]]
    assert keys.count("doi:10.1000/aristotle-159") == 1
    shared_ref = next(r for r in trilha["reading_list"] if r["canonical_key"] == "doi:10.1000/aristotle-159")
    assert len(shared_ref["episodes"]) == 2


def test_populated_layers_recording_graph_atlas_science_dynamics_lifelines(tmp_path: Path):
    db_path, data_dir, public_data_dir, emb = _build_studio_fixture(tmp_path)

    _write_json(
        data_dir / "speaker_map.json",
        {"episodes": {"363": {"file_id": "363", "mapping": {"SPEAKER_00": "Altay de Souza", "SPEAKER_01": "Ken Fujioka"}, "confidence": 0.97}}},
    )
    _write_json(
        data_dir / "citations_audited.json",
        {
            "summary": {"total_edges_csv": 1, "verified_both": 1, "verified_notes_only": 0, "verified_audio_only": 0, "unverified": 0, "discovered_missing": 0},
            "edges": [
                {
                    "source_node": 363,
                    "target_node": 159,
                    "source_recording": "363",
                    "status": "verified_both",
                    "in_edges_csv": True,
                    "note_evidence": ["Episódio #159"],
                    "audio_evidence": [
                        {"file_id": "363", "start_sec": 510.0, "end_sec": 528.0, "speaker": "Altay de Souza", "excerpt": "Como já falamos no episódio 159..."}
                    ],
                }
            ],
        },
    )
    _write_json(
        data_dir / "related_episodes_full.json",
        {
            "edges": [
                {
                    "source_node": 363,
                    "target_node": 480,
                    "ep_a": 363,
                    "ep_b": 480,
                    "combined_score": 0.88,
                    "bridges": [
                        {
                            "cosine_sim": 0.89,
                            "passage_a": {"start_sec": 1200.0, "end_sec": 1240.0, "speaker": "Altay", "excerpt": "Reforço imediato"},
                            "passage_b": {"start_sec": 300.0, "end_sec": 340.0, "speaker": "Altay", "excerpt": "Coceira e ciclo de alívio"},
                        }
                    ],
                }
            ]
        },
    )
    _write_json(
        data_dir / "cocitations.json",
        {
            "summary": {"shared_works": 1, "episode_pairs": 1},
            "edges": [
                {
                    "source_node": 159,
                    "target_node": 363,
                    "shared_count": 1,
                    "shared_works": [
                        {"canonical_key": "doi:10.1000/aristotle-159", "display_text": "Aristotle Four Causes Paper", "target_url": "https://doi.org/10.1000/aristotle-159"}
                    ],
                }
            ],
        },
    )
    _write_json(
        data_dir / "works_metadata.json",
        {
            "summary": {"total_unique_works": 1, "matched_doi": 1},
            "works": {
                "doi:10.1000/aristotle-159": {
                    "canonical_key": "doi:10.1000/aristotle-159",
                    "match_method": "exact_doi",
                    "openalex_id": "https://openalex.org/W12345",
                    "title": "Aristotle's Four Causes in Modern Science",
                    "publication_year": 2017,
                    "journal": "Philosophy of Science",
                    "authors": ["A. Researcher"],
                    "disciplines": ["Philosophy"],
                    "cited_by_count": 88,
                    "is_oa": True,
                    "evidence_tier": "review",
                    "episodes": ["159", "363", "480"],
                }
            },
        },
    )
    _write_json(
        data_dir / "science_stats.json",
        {
            "summary": {"total_references": 2500, "unique_works": 1800, "enriched_papers": 1200},
            "top_journals": [{"name": "Nature", "count": 42}],
            "top_disciplines": [{"name": "Psychology", "count": 320}],
            "top_authors": [{"name": "Kahneman", "count": 15}],
            "recency_histogram": [{"age_bucket": "0-2y", "count": 210}],
            "evidence_tiers": [{"tier": "meta_analysis", "label": "Meta-análise", "count": 90}],
            "papers_per_year": [{"year": 2022, "count": 180}],
        },
    )
    _write_json(
        data_dir / "speaker_dynamics.json",
        {
            "summary": {"episodes_analyzed": 487, "overall_altay_share": 0.78, "overall_ken_share": 0.21, "avg_wpm_altay": 162.0, "avg_wpm_ken": 145.0},
            "by_year": [{"year": 2022, "episodes": 48, "avg_duration_min": 52.0, "altay_share": 0.79, "ken_share": 0.20}],
            "catchphrases": [{"id": "ilustrissimo", "label": "Ilustríssimo ouvinte", "total": 410, "samples": [{"file_id": "363", "start_sec": 14.0, "excerpt": "Ilustríssimo ouvinte!"}]}],
            "editor_interventions": {
                "editor_name": "Reginaldo Cursino",
                "role": "Editor de áudio e sonoplastia",
                "total_speeches": 1,
                "episodes_count": 1,
                "total_duration_sec": 45.0,
                "speeches": [{"file_id": "363", "episode_number": 363, "start_sec": 120.0, "end_sec": 165.0, "duration_sec": 45.0, "excerpt": "Aqui é o Reginaldo, editor do podcast."}],
            },
            "episodes": {
                "363": {
                    "file_id": "363",
                    "duration_sec": 3250.0,
                    "altay_share": 0.82,
                    "ken_share": 0.17,
                    "other_share": 0.01,
                    "wpm_altay": 165.0,
                    "wpm_ken": 148.0,
                    "turn_count": 120,
                    "rhythm_strip": [{"bin": 0, "start_sec": 0.0, "end_sec": 65.0, "speaker": "Ken"}],
                }
            },
        },
    )
    _write_json(
        data_dir / "concept_lifelines.json",
        {
            "concepts": [
                {
                    "id": "aristotle_four_causes",
                    "label": "4 Causas de Aristóteles",
                    "category": "epistemologia",
                    "total_mentions": 1,
                    "episodes_count": 1,
                    "mentions": [
                        {
                            "file_id": "159",
                            "episode_number": 159,
                            "graph_node_id": 159,
                            "episode_title": "Naruhodo #159",
                            "pub_year": 2018,
                            "start_sec": 400.0,
                            "end_sec": 455.0,
                            "speaker": "Altay de Souza",
                            "excerpt": "As quatro causas de Aristóteles...",
                            "media_url": "https://chtbl.com/track/ABC/cdn.simplecast.com/audio/159.mp3",
                        }
                    ],
                }
            ]
        },
    )
    _write_json(
        data_dir / "atlas_episodes.json",
        {
            "clusters": [{"id": 0, "label": "Hábitos e Comportamento"}],
            "points": [
                {"file_id": "363", "episode_number": 363, "graph_node_id": 363, "title": "Jejum de dopamina funciona?", "x": 1.2, "y": -0.5, "cluster_id": 0, "cluster_label": "Hábitos e Comportamento", "year": 2022},
                {"file_id": "159", "episode_number": 159, "graph_node_id": 159, "title": "A ciência consegue explicar tudo?", "x": -1.4, "y": 0.8, "cluster_id": 0, "cluster_label": "Hábitos e Comportamento", "year": 2018},
            ],
        },
    )
    _write_json(
        data_dir / "topics_over_time.json",
        {"years": [2018, 2022], "series": [{"label": "Hábitos", "counts": [5, 12]}]},
    )
    _write_json(
        data_dir / "interviews.json",
        {
            "summary": {"total": 1, "total_hours": 1.5, "by_year": [{"year": 2023, "count": 1, "hours": 1.5}]},
            "interviews": [
                {
                    "file_id": "entrevista-01",
                    "number": 1,
                    "title": "Naruhodo Entrevista #01 - Nina da Hora",
                    "guest": "Nina da Hora",
                    "pub_date": "2023-09-11",
                    "duration_sec": 4717,
                    "media_url": "https://cdn.simplecast.com/audio/entrevista-01.mp3",
                }
            ],
        },
    )
    _write_json(
        data_dir / "interview_bridges.json",
        {
            "relation": "suggested_theme_bridge",
            "is_citation": False,
            "disclaimer": "Conexões sugeridas, não são citações.",
            "summary": {"guests_total": 1, "concepts_bridged": 1},
            "concepts": [],
            "guests": [],
        },
    )

    engine = SearchEngine(db_path, embedder=emb, speaker_map_path=data_dir / "speaker_map.json")
    app = create_app(engine=engine, data_dir=data_dir, public_data_dir=public_data_dir)
    client = TestClient(app)

    # Health reports all layers True
    health = client.get("/api/health").json()
    assert all(health["layers"].values())

    # /api/work enriched with OpenAlex metadata and includes ep #480 from works_metadata
    work = client.get("/api/work", params={"key": "doi:10.1000/aristotle-159"}).json()
    assert work["metadata_available"] is True
    assert work["metadata"]["journal"] == "Philosophy of Science"
    assert {e["episode_number"] for e in work["episodes"]} == {159, 363, 480}

    # /api/recording/363 aggregates all layers cleanly
    rec = client.get("/api/recording/363").json()
    assert rec["media_url"] == "https://cdn.simplecast.com/audio/363.mp3"
    assert rec["speakers"]["confidence"] == 0.97
    assert rec["dynamics"]["turn_count"] == 120
    assert len(rec["dynamics"]["rhythm_strip"]) == 1
    assert len(rec["citations_outgoing"]) == 1
    assert rec["citations_outgoing"][0]["audio_evidence"][0]["media_url"] == "https://cdn.simplecast.com/audio/363.mp3"
    assert len(rec["uncited_bridges"]) == 1
    assert rec["uncited_bridges"][0]["bridges"][0]["passage_b"]["media_url"] == "https://cdn.simplecast.com/audio/480.mp3"
    assert len(rec["shared_paper_neighbors"]) == 1
    assert rec["shared_paper_neighbors"][0]["neighbor_node"] == 159
    assert any(b.get("work_metadata", {}).get("journal") == "Philosophy of Science" for b in rec["bibliography"])

    # /api/graph/layers includes all 3 populated layers
    gl = client.get("/api/graph/layers").json()
    assert gl["sources"]["citations"] == "audited"
    assert gl["sources"]["semantic_bridges"] == "full"
    assert gl["sources"]["cocitations_available"] is True
    assert len(gl["citations"]) == 1
    assert len(gl["semantic_bridges"]) == 1
    assert len(gl["cocitations"]) == 1

    # /api/atlas returns points + search highlight + direct media_url
    atlas = client.get("/api/atlas", params={"q": "dopamina"}).json()
    assert atlas["available"] is True
    assert len(atlas["points"]) == 2
    assert atlas["points"][0]["media_url"] == "https://cdn.simplecast.com/audio/363.mp3"
    assert "363" in atlas["highlighted_file_ids"]

    # /api/stats/science, /api/stats/dynamics, /api/lifelines
    sci = client.get("/api/stats/science").json()
    assert sci["available"] is True and sci["summary"]["enriched_papers"] == 1200

    dyn = client.get("/api/stats/dynamics").json()
    assert dyn["available"] is True
    assert "episodes" not in dyn  # lightweight summary response
    assert dyn["catchphrases"][0]["samples"][0]["media_url"] == "https://cdn.simplecast.com/audio/363.mp3"
    assert dyn["editor_interventions"]["speeches"][0]["media_url"] == "https://cdn.simplecast.com/audio/363.mp3"

    life = client.get("/api/lifelines").json()
    assert life["available"] is True
    assert life["concepts"][0]["mentions"][0]["media_url"] == "https://cdn.simplecast.com/audio/159.mp3"
