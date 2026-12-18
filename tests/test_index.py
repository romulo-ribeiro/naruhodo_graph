"""Tests for catalog reconciliation, show-note parsing, and idempotent SQLite indexing."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sqlite3

from indexer.build_index import index_corpus
from indexer.catalog import CatalogRecording, load_pilot_catalog, reconcile_catalog
from indexer.notes import normalize_url, parse_references_from_html
from indexer.passages import build_passages


ROOT = Path(__file__).resolve().parent.parent


class FakeEmbedder:
    """Deterministic lightweight bag-of-trigrams embedder for fast unit tests."""

    model_name = "fake-trigram-32"
    dim = 32

    def _vec(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        low = text.casefold()
        for i in range(max(1, len(low) - 2)):
            gram = low[i : i + 3]
            idx = int(hashlib.md5(gram.encode("utf-8")).hexdigest(), 16) % self.dim
            vec[idx] += 1.0
        norm = sum(v * v for v in vec) ** 0.5
        return [v / norm for v in vec] if norm > 0 else vec

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def embed_query(self, query: str) -> list[float]:
        return self._vec(query)


def test_catalog_reconciliation_multipart_and_interview_exclusion():
    rows = json.loads((ROOT / "pilot/catalog.json").read_text(encoding="utf-8"))
    # Inject a titled interview colliding with episode #363
    rows_with_interview = [
        *rows,
        {
            "number": 363,
            "title": "Naruhodo #363 - Entrevista especial com convidado",
            "guid": "fake-interview-guid-363",
            "enclosure": "https://example.com/interview.mp3",
        },
    ]
    recs = reconcile_catalog(rows_with_interview, ROOT / "public/data/nodes.csv")
    guids = {r.guid for r in recs}
    assert "fake-interview-guid-363" not in guids

    by_num = {r.episode_number: r for r in recs}
    assert by_num[159].graph_node_id == 159
    assert by_num[160].graph_node_id == 159
    assert by_num[160].guid != by_num[159].guid
    assert by_num[160].media_url != by_num[159].media_url
    assert by_num[363].graph_node_id == 363


def test_notes_parser_extracts_quatro_de_15_and_normalizes_urls():
    html_sample = """
    <p>PARCERIA: ALURA</p>
    <p><a href="https://bit.ly/naruhodo_alura">https://bit.ly/naruhodo_alura</a></p>
    <p>*</p>
    <p>REFERÊNCIAS</p>
    <p>Podcast Quatro de 15 - Mudança de hábitos e emagrecimento<br />
    https://quatrode15.com.br/podcast-58-mudanca-de-habitos-para-emagrecer/</p>
    <p>Study with proxy<br />
    https://www.sciencedirect.com.sci-hub.tw/science/article/pii/S030100821300141X?casa_token=ABC</p>
    <p>Springer DOI paper<br />
    https://link.springer.com/article/10.1007/s40519-018-0528-8</p>
    <p>*</p>
    <p>APOIE O NARUHODO!</p>
    <p>https://apoia.se/naruhodo</p>
    """
    refs = parse_references_from_html(html_sample)
    assert len(refs) == 3
    assert all("alura" not in (r.target_url or "") for r in refs)
    assert all("apoia.se" not in (r.target_url or "") for r in refs)

    q15 = refs[0]
    assert "Quatro de 15" in q15.display_text
    assert q15.target_url == "https://quatrode15.com.br/podcast-58-mudanca-de-habitos-para-emagrecer/"
    assert q15.canonical_key.startswith("url:https://quatrode15.com.br/")

    assert refs[1].canonical_key == "pii:S030100821300141X"
    assert refs[2].doi == "10.1007/s40519-018-0528-8"
    assert refs[2].canonical_key == "doi:10.1007/s40519-018-0528-8"
    assert "casa_token" not in normalize_url("https://example.com/p?casa_token=123&a=1")


def test_index_idempotency_and_notes_only_rebuild(tmp_path: Path):
    db_path = tmp_path / "test.db"
    tr_dir = tmp_path / "transcripts"
    tr_dir.mkdir()

    transcript = {
        "number": 160,
        "title": "Naruhodo #160 - A ciência consegue explicar tudo? - Parte 2 de 2",
        "guid": "guid-160",
        "sha256": "a" * 64,
        "duration": 180.0,
        "provenance": "ASR: whisperx/large-v3",
        "segments": [
            {"start": 10.0, "end": 45.0, "text": "Primeiro bloco sobre método científico.", "speaker": "SPEAKER_00"},
            {"start": 46.0, "end": 90.0, "text": "Segundo bloco sobre psicologia e evidência.", "speaker": "SPEAKER_01"},
        ],
    }
    (tr_dir / "160.json").write_text(json.dumps(transcript), encoding="utf-8")

    rec_v1 = CatalogRecording(
        guid="guid-160",
        episode_number=160,
        title=transcript["title"],
        graph_node_id=159,
        pub_date="Mon, 26 Nov 2018",
        show_note_url="https://example.com/160",
        media_url="https://example.com/160.mp3",
        notes_html="<p>REFERÊNCIAS</p><p>Podcast Quatro de 15<br/>https://quatrode15.com.br/podcast-58/</p>",
    )

    emb = FakeEmbedder()
    s1 = index_corpus(db_path, [rec_v1], tr_dir, emb)
    assert s1["passages_rebuilt"] == 1
    assert s1["references_rebuilt"] == 1

    # Re-running unchanged inputs duplicates nothing
    s2 = index_corpus(db_path, [rec_v1], tr_dir, emb)
    assert s2["passages_rebuilt"] == 0
    assert s2["references_rebuilt"] == 0
    assert s2["passages_total"] == 1
    assert s2["references_total"] == 1

    # Editing notes rebuilds references ONLY without touching passages
    rec_v2 = CatalogRecording(
        **{
            **rec_v1.__dict__,
            "notes_html": (
                "<p>REFERÊNCIAS</p>"
                "<p>Podcast Quatro de 15<br/>https://quatrode15.com.br/podcast-58/</p>"
                "<p>Causalidade de Bradford Hill<br/>https://www.edwardtufte.com/tufte/hill</p>"
            ),
        }
    )
    s3 = index_corpus(db_path, [rec_v2], tr_dir, emb)
    assert s3["passages_rebuilt"] == 0
    assert s3["passages_skipped"] == 1
    assert s3["references_rebuilt"] == 2
    assert s3["passages_total"] == 1
    assert s3["references_total"] == 2

    conn = sqlite3.connect(db_path)
    assert conn.execute("SELECT COUNT(*) FROM evidence").fetchone()[0] == 3
    conn.close()


def test_passages_chunking_preserves_offsets_and_overlap():
    segs = [
        {"start": i * 25.0, "end": (i + 1) * 25.0 - 0.5, "text": f"Frase número {i} sobre ciência.", "speaker": "SPEAKER_00"}
        for i in range(8)
    ]
    chunks = build_passages(segs, duration_sec=200.0)
    assert len(chunks) >= 2
    assert chunks[0].start_sec == 0.0
    assert chunks[1].start_sec < chunks[0].end_sec  # 1-segment overlap
