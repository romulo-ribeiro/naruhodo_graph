"""Tests for boilerplate filtering, speaker ID, citation auditing, and co-citation extraction."""

from __future__ import annotations

import json
from pathlib import Path
import re

import numpy as np

from indexer.audit_citations import (
    AUDIO_EXPLICIT_NUM_RE,
    extract_audio_citations,
    is_false_positive_audio_match,
    parse_matched_episode_num,
    run_audit,
)
from indexer.boilerplate import (
    find_corpus_duplicate_passages,
    is_boilerplate_passage,
)
from indexer.cocitations import build_cocitations
from indexer.identify_speakers import (
    ALTAY_NAME,
    KEN_NAME,
    OTHER_NAME,
    identify_episode_speakers,
)
from indexer.passages import build_passages


# ---------------------------------------------------------------------------
# 1. Boilerplate & cross-episode duplicate passage detection
# ---------------------------------------------------------------------------


def test_boilerplate_detects_expanded_portuguese_promos():
    assert is_boilerplate_passage(
        "Como assinante você terá acesso ao grupo secreto no Telegram para conversar com a gente.",
        start_sec=600.0,
        duration_sec=3000.0,
    )
    assert is_boilerplate_passage(
        "E lembre-se, mande nome completo, idade, profissão e a cidade de onde você está falando.",
        start_sec=2950.0,
        duration_sec=3000.0,
    )
    assert is_boilerplate_passage(
        "Acesse apoia.se/naruhodo ou o aplicativo Orelo para apoiar o podcast.",
        start_sec=900.0,
        duration_sec=3000.0,
    )
    assert is_boilerplate_passage(
        "A Alura está com cupom de desconto especial para ouvintes do Naruhodo nos cursos de tecnologia.",
        start_sec=1100.0,
        duration_sec=3000.0,
    )
    assert is_boilerplate_passage(
        "A Insider trouxe a tech t-shirt com cupom de desconto exclusivo do Naruhodo.",
        start_sec=1400.0,
        duration_sec=3000.0,
    )
    assert is_boilerplate_passage(
        "Bem-vindo ao Naruhodo, o podcast para quem tem fome de aprender. Eu sou Ken Fujioka.",
        start_sec=12.0,
        duration_sec=2500.0,
    )


def test_boilerplate_does_not_flag_scientific_content():
    science_text = (
        "Na psicologia experimental, o apoio social e a comunicação em aplicativos como o Telegram "
        "podem modular a percepção de pertencimento sem que exista efeito causal direto sobre a memória."
    )
    assert not is_boilerplate_passage(science_text, start_sec=1200.0, duration_sec=3000.0)


def test_passages_uses_expanded_boilerplate_patterns():
    segs = [
        {
            "start": 500.0,
            "end": 520.0,
            "text": "Vamos para os recados da paróquia.",
            "speaker": "SPEAKER_01",
        },
        {
            "start": 521.0,
            "end": 545.0,
            "text": "Entre no grupo secreto no Telegram para apoiadores.",
            "speaker": "SPEAKER_01",
        },
        {
            "start": 546.0,
            "end": 580.0,
            "text": "Agora vamos analisar a metanálise publicada na revista Nature sobre sono.",
            "speaker": "SPEAKER_00",
        },
        {
            "start": 581.0,
            "end": 620.0,
            "text": "Os resultados mostram consolidação de memória declarativa durante o sono de ondas lentas.",
            "speaker": "SPEAKER_00",
        },
    ]
    chunks = build_passages(segs, duration_sec=2000.0, target_min_sec=30.0, target_max_sec=60.0, overlap_segments=0)
    assert len(chunks) == 2
    assert chunks[0].is_boilerplate is True
    assert chunks[1].is_boilerplate is False


def test_find_corpus_duplicate_passages():
    rng = np.random.default_rng(42)
    ad_vec = rng.normal(size=32).astype(np.float32)
    ad_vec /= np.linalg.norm(ad_vec)

    vectors_by_ep = {}
    for ep in range(1, 11):  # 10 episodes
        # Passage 0: near-identical recurring ad vector across all 10 episodes
        noisy_ad = ad_vec + rng.normal(scale=0.02, size=32).astype(np.float32)
        # Passage 1: unique episode content vector
        unique_vec = rng.normal(size=32).astype(np.float32)
        vectors_by_ep[str(ep)] = np.vstack([noisy_ad, unique_vec])

    # Add a zero vector episode to verify numerical safety
    vectors_by_ep["zero"] = [np.zeros(32, dtype=np.float32)]

    dups = find_corpus_duplicate_passages(vectors_by_ep, threshold=0.90, min_episodes=8)
    for ep in range(1, 11):
        assert (str(ep), 0) in dups
        assert (str(ep), 1) not in dups
    assert ("zero", 0) not in dups

    # Also test (passage_id, vector) tuple format
    tuple_input = {
        f"ep-{i}": [(f"p-ad-{i}", ad_vec.copy()), (f"p-sci-{i}", rng.normal(size=32))]
        for i in range(9)
    }
    tuple_dups = find_corpus_duplicate_passages(tuple_input, threshold=0.90, min_episodes=8)
    assert all((f"ep-{i}", f"p-ad-{i}") in tuple_dups for i in range(9))
    assert not any((f"ep-{i}", f"p-sci-{i}") in tuple_dups for i in range(9))


# ---------------------------------------------------------------------------
# 2. Speaker identification heuristics
# ---------------------------------------------------------------------------


def test_identify_speakers_regular_episode_with_jingle_merge():
    segments = [
        # Pre-recorded jingle merged into SPEAKER_01 (Ken's label) — must NOT confuse Altay!
        {"start": 10.0, "end": 14.0, "text": "Bem-vindo ao Naruhodo, podcast para quem tem fome de aprender.", "speaker": "SPEAKER_01"},
        {"start": 14.1, "end": 15.2, "text": "Eu sou Ken Fujioka.", "speaker": "SPEAKER_01"},
        {"start": 15.3, "end": 16.4, "text": "Eu sou Altay de Souza.", "speaker": "SPEAKER_01"},
        {"start": 18.0, "end": 20.0, "text": "Ciência e senso comum.", "speaker": "SPEAKER_02"},
        # Host dialogue
        {"start": 35.0, "end": 55.0, "text": "Ilustríssimo ouvinte, a pergunta de hoje veio de São Paulo. E aí, Altay, o que a ciência diz?", "speaker": "SPEAKER_01"},
        {"start": 56.0, "end": 260.0, "text": "Olha, Ken, essa é uma pergunta excelente sobre causalidade e psicologia experimental.", "speaker": "SPEAKER_00"},
        {"start": 261.0, "end": 280.0, "text": "Mas Altay, isso vale para todos os estudos?", "speaker": "SPEAKER_01"},
        {"start": 281.0, "end": 520.0, "text": "Então, Ken, quando olhamos as metanálises mais recentes percebemos nuances importantes.", "speaker": "SPEAKER_00"},
        {"start": 521.0, "end": 540.0, "text": "E lembre-se, mande nome completo, idade, profissão para podcast@naruhodo.com.br.", "speaker": "SPEAKER_01"},
    ]
    res = identify_episode_speakers("363", segments, duration_sec=550.0, kind="regular")
    assert res["mapping"]["SPEAKER_00"] == ALTAY_NAME
    assert res["mapping"]["SPEAKER_01"] == KEN_NAME
    assert res["mapping"]["SPEAKER_02"] == OTHER_NAME
    assert res["needs_review"] is False
    assert res["confidence"] >= 0.85


def test_identify_speakers_extra_guest_episode():
    segments = [
        {"start": 5.0, "end": 30.0, "text": "Ilustríssimo ouvinte, a conversa de hoje é com nossa convidada pesquisadora.", "speaker": "SPEAKER_00"},
        {"start": 32.0, "end": 280.0, "text": "Olá Ken, muito obrigado pelo convite para falar do projeto de pesquisa.", "speaker": "SPEAKER_01"},
        {"start": 282.0, "end": 300.0, "text": "E como começou essa iniciativa?", "speaker": "SPEAKER_00"},
        {"start": 302.0, "end": 580.0, "text": "Pois é, Ken, começamos há quinze anos estudando o ecossistema marinho.", "speaker": "SPEAKER_01"},
        {"start": 582.0, "end": 600.0, "text": "E por hoje é isso. Naruhodo, ilustríssimo ouvinte.", "speaker": "SPEAKER_00"},
    ]
    res = identify_episode_speakers("extra-01", segments, duration_sec=610.0, kind="extra")
    assert res["mapping"]["SPEAKER_00"] == KEN_NAME
    assert res["mapping"]["SPEAKER_01"] == OTHER_NAME


def test_identify_speakers_single_speaker_flags_review():
    segments = [
        {"start": 0.0, "end": 120.0, "text": "Apenas um rótulo de locutor no áudio inteiro.", "speaker": "SPEAKER_00"},
    ]
    res = identify_episode_speakers("999", segments, duration_sec=120.0)
    assert res["needs_review"] is True
    assert res["confidence"] < 0.5


# ---------------------------------------------------------------------------
# 3. Citation audit false-positive filtering & end-to-end schema
# ---------------------------------------------------------------------------


def _check_fp(text: str, self_nums: set[int], max_source_ep: int | None) -> bool:
    m = AUDIO_EXPLICIT_NUM_RE.search(text)
    assert m is not None, f"Regex did not match test string: {text!r}"
    return is_false_positive_audio_match(
        m,
        seg_text=text,
        window_text=text,
        self_nums=self_nums,
        max_source_ep=max_source_ep,
    )


def test_audio_citation_false_positive_filters():
    # Self / multipart siblings excluded
    assert _check_fp("Como falamos no Naruhodo 159.", self_nums={159, 160}, max_source_ep=160) is True
    assert _check_fp("Na continuação do episódio 160.", self_nums={159, 160}, max_source_ep=160) is True
    # Numbers > 481 excluded
    assert _check_fp("No episódio 500 vamos discutir isso.", self_nums={480}, max_source_ep=480) is True
    assert _check_fp("No Naruhodo 999.", self_nums={480}, max_source_ep=480) is True
    # Future episodes excluded
    assert _check_fp("Veja o episódio 300 depois.", self_nums={25}, max_source_ep=25) is True
    # Non-Naruhodo TV/series/government/clinical contexts excluded
    assert _check_fp("Lembra do episódio 3 da série da Netflix?", self_nums={300}, max_source_ep=300) is True
    assert _check_fp("No episódio 1 de Star Wars aparece isso.", self_nums={300}, max_source_ep=300) is True
    assert _check_fp("Aquele episódio 2 da segunda temporada de Black Mirror.", self_nums={300}, max_source_ep=300) is True
    assert _check_fp("O programa 4 do governo federal.", self_nums={300}, max_source_ep=300) is True
    assert _check_fp("Naruhodo e Petrobras apresentam série especial. Episódio 1.", self_nums=set(), max_source_ep=None) is True
    # Multipart self "episódio 1/2" references excluded on late multipart episodes
    assert _check_fp("Chegamos ao episódio 2 do episódio duplo sobre psicologia.", self_nums={393, 394}, max_source_ep=394) is True
    assert _check_fp("Entre o episódio 1 e 2 durante a edição.", self_nums={437, 438}, max_source_ep=438) is True
    # Decimal / version numbers do not match
    assert AUDIO_EXPLICIT_NUM_RE.search("Isso é visto no episódio 8.2.") is None
    # Digit-by-digit WhisperX transcription ("3-3-8" -> 338, "3, 4, 5" -> 345)
    m_338 = AUDIO_EXPLICIT_NUM_RE.search("Isso bate no nosso Naruhodo 3-3-8 sobre fofoca.")
    assert m_338 is not None and parse_matched_episode_num(m_338.group("num")) == 338
    assert is_false_positive_audio_match(m_338, m_338.string, m_338.string, self_nums={475}, max_source_ep=475) is False

    # Genuine Naruhodo citations preserved
    assert _check_fp("A gente já falou disso no Naruhodo 159.", self_nums={363}, max_source_ep=363) is False
    assert _check_fp("Ele está se referindo ao episódio número 1 sobre chá de camomila.", self_nums={25}, max_source_ep=25) is False
    assert _check_fp("Já gravamos sobre isso no programa 83.", self_nums={200}, max_source_ep=200) is False


def test_audit_citations_end_to_end_and_speaker_mapping(tmp_path: Path):
    nodes_csv = tmp_path / "nodes.csv"
    nodes_csv.write_text(
        "transcricao_copiada;numero;titulo;youtube_url;youtube_url_parte_2\n"
        "FALSE;10;Episódio Dez;https://www.youtube.com/watch?v=ep10;\n"
        "FALSE;159;A ciência explica tudo?;https://www.youtube.com/watch?v=ep159;https://www.youtube.com/watch?v=ep160\n"
        "FALSE;200;Episódio Duzentos;https://www.youtube.com/watch?v=ep200;\n",
        encoding="utf-8",
    )
    edges_csv = tmp_path / "edges.csv"
    edges_csv.write_text("ep,referencia\n200,159\n200,10\n", encoding="utf-8")

    catalog_path = tmp_path / "catalog_full.json"
    catalog_path.write_text(
        json.dumps([
            {"file_id": "10", "number": 10, "kind": "regular", "title": "Naruhodo #10 - Episódio Dez"},
            {"file_id": "159", "number": 159, "kind": "regular", "title": "Naruhodo #159 - A ciência explica tudo? - Parte 1 de 2"},
            {"file_id": "160", "number": 160, "kind": "regular", "title": "Naruhodo #160 - A ciência explica tudo? - Parte 2 de 2"},
            {"file_id": "200", "number": 200, "kind": "regular", "title": "Naruhodo #200 - Episódio Duzentos"},
        ]),
        encoding="utf-8",
    )
    rss_path = tmp_path / "rss_full_notes.json"
    rss_path.write_text(
        json.dumps([
            {
                "file_id": "200",
                "number": 200,
                "title": "Naruhodo #200 - Episódio Duzentos",
                "content_encoded_html": "<p>REFERÊNCIAS</p><p>Naruhodo #159 - A ciência explica tudo?</p>",
            },
            {
                "file_id": "160",
                "number": 160,
                "title": "Naruhodo #160 - A ciência explica tudo? - Parte 2 de 2",
                "content_encoded_html": "<p>Naruhodo #159 - Parte 1</p><p>Naruhodo #10 - Episódio Dez</p>",
            },
        ]),
        encoding="utf-8",
    )
    tr_dir = tmp_path / "transcripts"
    tr_dir.mkdir()
    (tr_dir / "200.json").write_text(
        json.dumps({
            "file_id": "200",
            "segments": [
                {"start": 100.0, "end": 112.5, "text": "Como explicamos no Naruhodo 160 sobre ciência.", "speaker": "SPEAKER_00"},
                {"start": 200.0, "end": 210.0, "text": "Parece o episódio 3 da série da Netflix.", "speaker": "SPEAKER_01"},
            ],
        }),
        encoding="utf-8",
    )
    speaker_map_path = tmp_path / "speaker_map.json"
    speaker_map_path.write_text(
        json.dumps({
            "episodes": {
                "200": {
                    "file_id": "200",
                    "mapping": {"SPEAKER_00": ALTAY_NAME, "SPEAKER_01": KEN_NAME},
                    "confidence": 0.95,
                    "method": "intro_and_turn_stats",
                    "needs_review": False,
                }
            },
            "summary": {"total": 1, "high_confidence": 1, "needs_review": 0},
        }),
        encoding="utf-8",
    )

    report = run_audit(
        root=tmp_path,
        catalog_path=catalog_path,
        rss_notes_path=rss_path,
        transcripts_dir=tr_dir,
        nodes_csv=nodes_csv,
        edges_csv=edges_csv,
        speaker_map_path=speaker_map_path,
    )

    assert report["summary"]["total_edges_csv"] == 2
    # 200 -> 159 is verified_both because audio mentions #160 (resolved to node 159) AND notes mention #159!
    assert report["summary"]["verified_both"] == 1
    assert report["summary"]["unverified"] == 1  # 200 -> 10 has no evidence
    # 159 (via rec 160) -> 10 is discovered_missing; self-sibling 160 -> 159 is excluded; Netflix ep 3 excluded!
    assert report["summary"]["discovered_missing"] == 1

    edges_by_pair = {(e["source_node"], e["target_node"]): e for e in report["edges"]}
    e_200_159 = edges_by_pair[(200, 159)]
    assert e_200_159["status"] == "verified_both"
    assert e_200_159["in_edges_csv"] is True
    assert e_200_159["audio_evidence"][0]["speaker"] == ALTAY_NAME
    assert e_200_159["audio_evidence"][0]["start_sec"] == 100.0
    assert (159, 159) not in edges_by_pair
    assert (200, 3) not in edges_by_pair
    assert edges_by_pair[(159, 10)]["status"] == "discovered_missing"


# ---------------------------------------------------------------------------
# 4. Shared-bibliography co-citation extraction
# ---------------------------------------------------------------------------


def test_cocitations_excludes_self_links_multipart_and_truncated_pii_collisions(tmp_path: Path):
    nodes_csv = tmp_path / "nodes.csv"
    nodes_csv.write_text(
        "transcricao_copiada;numero;titulo;youtube_url;youtube_url_parte_2\n"
        "FALSE;159;Ciência explica tudo?;https://www.youtube.com/watch?v=naru159;https://www.youtube.com/watch?v=naru160\n"
        "FALSE;363;Jejum de dopamina;https://www.youtube.com/watch?v=naru363;\n"
        "FALSE;400;Outro episódio;https://www.youtube.com/watch?v=naru400;\n",
        encoding="utf-8",
    )
    rss_notes = [
        {
            "file_id": "159",
            "number": 159,
            "title": "Naruhodo #159 - Ciência explica tudo? - Parte 1 de 2",
            "content_encoded_html": (
                "<p>REFERÊNCIAS</p>"
                "<p>Shared Paper<br/>https://link.springer.com/article/10.1007/s40519-018-0528-8</p>"
                "<p>Multipart Only Paper<br/>https://doi.org/10.1111/multipart.only</p>"
                "<p>Cell Paper A<br/>https://www.cell.com/current-biology/fulltext/S0960-9822(09)01129-4</p>"
                "<p>Naruhodo #10<br/>https://www.b9.com.br/12345/naruhodo-10-teste/</p>"
            ),
        },
        {
            "file_id": "160",
            "number": 160,
            "title": "Naruhodo #160 - Ciência explica tudo? - Parte 2 de 2",
            "content_encoded_html": (
                "<p>REFERÊNCIAS</p>"
                "<p>Multipart Only Paper<br/>https://doi.org/10.1111/multipart.only</p>"
            ),
        },
        {
            "file_id": "363",
            "number": 363,
            "title": "Naruhodo #363 - Jejum de dopamina",
            "content_encoded_html": (
                "<p>REFERÊNCIAS</p>"
                "<p>Shared Paper (Full Title)<br/>https://link.springer.com/article/10.1007/s40519-018-0528-8</p>"
                "<p>Cell Paper B<br/>https://www.cell.com/current-biology/fulltext/S0960-9822(09)02201-5</p>"
                "<p>Naruhodo #10<br/>https://www.b9.com.br/12345/naruhodo-10-teste/</p>"
                "<p>Naruhodo #159<br/>https://www.youtube.com/watch?v=naru159</p>"
            ),
        },
        {
            "file_id": "400",
            "number": 400,
            "title": "Naruhodo #400 - Outro episódio",
            "content_encoded_html": (
                "<p>REFERÊNCIAS</p>"
                "<p>Naruhodo #159<br/>https://www.youtube.com/watch?v=naru159</p>"
            ),
        },
    ]
    rss_path = tmp_path / "rss_full_notes.json"
    rss_path.write_text(json.dumps(rss_notes), encoding="utf-8")

    result = build_cocitations(rss_path, nodes_csv)
    assert result["summary"] == {"shared_works": 1, "episode_pairs": 1}
    assert len(result["edges"]) == 1
    edge = result["edges"][0]
    assert edge["source_node"] == 159
    assert edge["target_node"] == 363
    assert edge["shared_count"] == 1
    assert edge["shared_works"][0]["canonical_key"] == "doi:10.1007/s40519-018-0528-8"
    assert edge["shared_works"][0]["display_text"] == "Shared Paper (Full Title)"
