"""Tests for hybrid Portuguese retrieval, FastAPI endpoints, accents, overlap collapse, and attribution."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from indexer.build_index import index_corpus
from indexer.catalog import CatalogRecording
from search.api import create_app
from search.engine import SearchEngine
from tests.test_index import FakeEmbedder


def _build_fixture_db(tmp_path: Path) -> tuple[Path, FakeEmbedder]:
    db_path = tmp_path / "search.db"
    tr_dir = tmp_path / "tr"
    tr_dir.mkdir()

    # Episode #363 with two nearby overlapping passages around Stories + habits
    tr_363 = {
        "number": 363,
        "title": "Naruhodo #363 - Jejum de dopamina funciona?",
        "guid": "guid-363",
        "sha256": "b" * 64,
        "duration": 3250.0,
        "provenance": "ASR: whisperx/large-v3",
        "segments": [
            {"start": 2820.0, "end": 2860.0, "text": "Quando você fica meia hora nos stories do Instagram a escada sobe menos.", "speaker": "SPEAKER_00"},
            {"start": 2861.0, "end": 2895.0, "text": "Aí chega uma hora e fala já deu meia hora agora eu vou mudar de atividade e melhorar hábitos.", "speaker": "SPEAKER_00"},
            {"start": 2896.0, "end": 2935.0, "text": "O custo de alternar atividades ajuda a entender mudança de hábitos no cotidiano.", "speaker": "SPEAKER_00"},
        ],
    }
    (tr_dir / "363.json").write_text(json.dumps(tr_363), encoding="utf-8")

    recs = [
        CatalogRecording(
            guid="guid-363",
            episode_number=363,
            title=tr_363["title"],
            graph_node_id=363,
            pub_date="Mon, 5 Dec 2022",
            show_note_url="https://example.com/363",
            media_url="https://example.com/363.mp3",
            notes_html="<p>REFERÊNCIAS</p><p>Dopamine fasting review<br/>https://pubmed.ncbi.nlm.nih.gov/31279747/</p>",
        ),
        CatalogRecording(
            guid="guid-160",
            episode_number=160,
            title="Naruhodo #160 - A ciência consegue explicar tudo? - Parte 2 de 2",
            graph_node_id=159,
            pub_date="Mon, 26 Nov 2018",
            show_note_url="https://example.com/160",
            media_url="https://example.com/160.mp3",
            notes_html=(
                "<p>REFERÊNCIAS</p>"
                "<p>Podcast Quatro de 15 - Mudança de hábitos e emagrecimento<br/>"
                "https://quatrode15.com.br/podcast-58-mudanca-de-habitos-para-emagrecer/</p>"
            ),
        ),
    ]

    emb = FakeEmbedder()
    index_corpus(db_path, recs, tr_dir, emb)
    return db_path, emb


def test_search_accents_attribution_and_missing_ref_timestamps(tmp_path: Path):
    db_path, emb = _build_fixture_db(tmp_path)
    app = create_app(SearchEngine(db_path, embedder=emb))
    client = TestClient(app)

    # Query without accents should still match 'Mudança de hábitos'
    res = client.get("/api/search", params={"q": "mudanca de habitos", "mode": "hybrid"})
    assert res.status_code == 200
    body = res.json()

    assert len(body["passages"]) >= 1
    p0 = body["passages"][0]
    assert p0["episode_number"] == 363
    assert p0["evidence_kind"] == "passage"
    assert p0["start_sec"] is not None and p0["end_sec"] is not None
    assert p0["media_url"] == "https://example.com/363.mp3"
    assert p0["graph_node_id"] == 363

    # Overlapping passages in #363 should collapse to 1
    ep363_passages = [p for p in body["passages"] if p["episode_number"] == 363]
    assert len(ep363_passages) == 1

    # Reference hit for #160 has no timestamps and points graph_node_id to #159
    assert len(body["references"]) >= 1
    r0 = body["references"][0]
    assert r0["episode_number"] == 160
    assert r0["graph_node_id"] == 159
    assert r0["evidence_kind"] == "reference"
    assert r0["start_sec"] is None and r0["end_sec"] is None
    assert r0["media_url"] is None
    assert "Quatro de 15" in r0["raw_note_text"]
    assert r0["target_url"] == "https://quatrode15.com.br/podcast-58-mudanca-de-habitos-para-emagrecer/"

    # Reverse work lookup returns episode #160
    work_res = client.get("/api/work", params={"key": r0["canonical_key"]})
    assert work_res.status_code == 200
    assert work_res.json()["episodes"][0]["episode_number"] == 160


def test_blank_query_and_health(tmp_path: Path):
    db_path, emb = _build_fixture_db(tmp_path)
    app = create_app(SearchEngine(db_path, embedder=emb))
    client = TestClient(app)

    h = client.get("/api/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"

    # Blank query returns empty results
    blank = client.get("/api/search", params={"q": "   "})
    assert blank.status_code == 200
    assert blank.json()["passages"] == []
    assert blank.json()["references"] == []


def test_episode_grouping_exposes_other_moments_without_duplicate_cards(tmp_path: Path):
    """Non-overlapping hits in the same episode must group under 1 episode entry with other_moments."""
    db_path = tmp_path / "group.db"
    tr_dir = tmp_path / "tr_group"
    tr_dir.mkdir()

    tr_187 = {
        "number": 187,
        "title": "Naruhodo #187 - Por que procrastinamos?",
        "guid": "guid-187",
        "sha256": "c" * 64,
        "duration": 2400.0,
        "provenance": "ASR: whisperx/large-v3",
        "segments": [
            {"start": 180.0, "end": 265.0, "text": ("A procrastinação envolve regulação emocional quando adiamos tarefas difíceis e desconfortáveis no dia a dia. " * 6).strip(), "speaker": "SPEAKER_00"},
            {"start": 600.0, "end": 690.0, "text": ("Nesse intervalo falamos sobre história da psicologia experimental e estudos clássicos em laboratório. " * 6).strip(), "speaker": "SPEAKER_00"},
            {"start": 920.0, "end": 1005.0, "text": ("Outro mecanismo central da procrastinação é o desconto hiperbólico do futuro em decisões cotidianas. " * 6).strip(), "speaker": "SPEAKER_00"},
            {"start": 1300.0, "end": 1390.0, "text": ("Também comentamos exemplos práticos de estudantes e trabalhadores lidando com prazos longos. " * 6).strip(), "speaker": "SPEAKER_00"},
            {"start": 1600.0, "end": 1685.0, "text": ("Para lidar com a procrastinação, reduzir fricção ambiental e quebrar a tarefa funciona melhor. " * 6).strip(), "speaker": "SPEAKER_00"},
        ],
    }
    (tr_dir / "187.json").write_text(json.dumps(tr_187), encoding="utf-8")

    recs = [
        CatalogRecording(
            guid="guid-187",
            episode_number=187,
            title=tr_187["title"],
            graph_node_id=187,
            pub_date="Mon, 17 Jun 2019",
            show_note_url="https://example.com/187",
            media_url="https://example.com/187.mp3",
            notes_html=(
                "<p>REFERÊNCIAS</p>"
                "<p>Procrastination study<br/>https://doi.org/10.1000/proc1</p>"
                "<p>Procrastination study<br/>https://doi.org/10.1000/proc1</p>"
            ),
        ),
    ]
    emb = FakeEmbedder()
    index_corpus(db_path, recs, tr_dir, emb)
    client = TestClient(create_app(SearchEngine(db_path, embedder=emb)))

    res = client.get("/api/search", params={"q": "procrastinação", "mode": "hybrid"})
    assert res.status_code == 200
    body = res.json()

    # Only 1 card for episode #187, with additional distinct timestamps grouped in other_moments
    ep187_cards = [p for p in body["passages"] if p["episode_number"] == 187]
    assert len(ep187_cards) == 1
    assert ep187_cards[0]["matching_moments_count"] >= 2
    assert len(ep187_cards[0]["other_moments"]) >= 1

    # Duplicate references with the same canonical_key are deduplicated
    assert len(body["references"]) == 1
