"""Unit tests for concept_lifelines and speaker_dynamics analytics modules."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from indexer.concept_lifelines import (
    CONCEPT_DEFINITIONS,
    build_concept_lifelines,
    deduplicate_mentions,
    extract_concept_mentions_for_episode,
    strip_accents,
)
from indexer.speaker_dynamics import (
    aggregate_by_year,
    analyze_episode_dynamics,
    build_rhythm_strip,
    build_speaker_dynamics,
    compute_wpm,
    extract_catchphrase_hits,
    extract_editor_interventions,
    infer_speaker_mapping,
)


def test_strip_accents_and_accent_insensitive_concept_matching() -> None:
    assert strip_accents("Viés de Sobrevivência — Aristóteles") == "vies de sobrevivencia — aristoteles"

    compiled = [(d, d.compile()) for d in CONCEPT_DEFINITIONS]
    segments = [
        {
            "start": 10.0,
            "end": 16.0,
            "speaker": "SPEAKER_00",
            "text": "Segundo as quatro causas de Aristóteles, temos a causa material e a causa final.",
        },
        {
            "start": 100.0,
            "end": 105.0,
            "speaker": "SPEAKER_00",
            "text": "Isso é um clássico vies de sobrevivencia descrito por Abraham Wald.",
        },
        {
            "start": 200.0,
            "end": 206.0,
            "speaker": "SPEAKER_01",
            "text": "Aquele vies de confirmacao que aparece quando fazemos um estudo duplo-cego.",
        },
        {
            "start": 300.0,
            "end": 304.0,
            "speaker": "SPEAKER_00",
            "text": "Correlação não implica",
        },
        {
            "start": 304.5,
            "end": 309.0,
            "speaker": "SPEAKER_00",
            "text": "causalidade, como diria o teorema de Bayes.",
        },
        {
            "start": 400.0,
            "end": 407.0,
            "speaker": "SPEAKER_00",
            "text": "Os critérios de Bradford Hill e as 4 perguntas de Tinbergen.",
        },
    ]
    meta = {
        "file_id": "160",
        "episode_number": 160,
        "graph_node_id": 159,
        "episode_title": "Naruhodo #160 - Teste",
        "pub_year": 2018,
        "media_url": "https://cdn.simplecast.com/audio/test.mp3",
    }

    hits = extract_concept_mentions_for_episode(
        segments=segments,
        episode_meta=meta,
        compiled_concepts=compiled,
        speaker_mapping=None,  # graceful fallback to SPEAKER_xx
    )

    assert len(hits["aristotle_four_causes"]) == 1
    assert hits["aristotle_four_causes"][0]["speaker"] == "SPEAKER_00"
    assert len(hits["survivorship_bias"]) == 1
    assert len(hits["confirmation_bias"]) == 1
    assert len(hits["double_blind"]) == 1
    # Cross-segment match: "Correlação não implica" + "causalidade"
    assert len(hits["correlation_causation"]) == 1
    assert hits["correlation_causation"][0]["start_sec"] == 300.0
    assert hits["correlation_causation"][0]["end_sec"] == 309.0
    assert len(hits["bayes"]) == 1
    assert len(hits["bradford_hill"]) == 1
    assert len(hits["tinbergen"]) == 1


def test_concept_deduplication_within_45_seconds() -> None:
    mentions = [
        {"file_id": "160", "start_sec": 100.0, "excerpt": "causa material"},
        {"file_id": "160", "start_sec": 120.0, "excerpt": "causa formal"},
        {"file_id": "160", "start_sec": 145.0, "excerpt": "causa eficiente (exact 45s)"},
        {"file_id": "160", "start_sec": 145.1, "excerpt": "causa final (>45s from 100)"},
        {"file_id": "160", "start_sec": 170.0, "excerpt": "within 45s of 145.1"},
        {"file_id": "161", "start_sec": 110.0, "excerpt": "different episode kept"},
    ]

    deduped = deduplicate_mentions(mentions, window_sec=45.0)
    assert [(m["file_id"], m["start_sec"]) for m in deduped] == [
        ("160", 100.0),
        ("160", 145.1),
        ("161", 110.0),
    ]


def test_wpm_calculation_and_episode_dynamics() -> None:
    assert compute_wpm(180, 60.0) == 180.0
    assert compute_wpm(75, 30.0) == 150.0
    assert compute_wpm(0, 30.0) == 0.0
    assert compute_wpm(50, 0.0) == 0.0

    segments = [
        {
            "start": 0.0,
            "end": 20.0,
            "speaker": "SPEAKER_01",
            "text": "Bem-vindo ao Naruhodo ilustríssimo ouvinte",
            "words": [{"word": f"w{i}"} for i in range(50)],  # 50 words in 20s => 150 WPM
        },
        {
            "start": 20.0,
            "end": 80.0,
            "speaker": "SPEAKER_00",
            "text": "Depende do público leigo",
            "words": [{"word": f"a{i}"} for i in range(200)],  # 200 words in 60s => 200 WPM
        },
        {
            "start": 80.0,
            "end": 100.0,
            "speaker": "SPEAKER_02",
            "text": "Vinheta curta",
            "words": [{"word": "Vinheta"}, {"word": "curta"}],
        },
    ]
    mapping = {
        "SPEAKER_00": "Altay de Souza",
        "SPEAKER_01": "Ken Fujioka",
        "SPEAKER_02": "Outro",
    }

    metrics = analyze_episode_dynamics(
        file_id="363",
        segments=segments,
        duration_sec=100.0,
        speaker_mapping=mapping,
    )
    assert metrics["duration_sec"] == 100.0
    assert metrics["altay_share"] == pytest.approx(0.6, abs=1e-4)
    assert metrics["ken_share"] == pytest.approx(0.2, abs=1e-4)
    assert metrics["other_share"] == pytest.approx(0.2, abs=1e-4)
    assert metrics["wpm_altay"] == 200.0
    assert metrics["wpm_ken"] == 150.0
    assert metrics["turn_count"] == 3
    assert len(metrics["rhythm_strip"]) == 40


def test_rhythm_strip_40_bins_dominance_and_silence() -> None:
    # Duration = 400s => each of 40 bins is 10s wide.
    # Bin 0 (0-10s): Ken speaks 0-10s -> Ken
    # Bin 1 (10-20s): Ken speaks 10-13s (3s), Altay speaks 13-20s (7s) -> Altay
    # Bins 2..38: Altay speaks 20-380s -> Altay
    # Bin 39 (390-400s): silence -> Silence
    segments = [
        {"start": 0.0, "end": 13.0, "speaker": "SPEAKER_01", "text": "intro"},
        {"start": 13.0, "end": 380.0, "speaker": "SPEAKER_00", "text": "explicação"},
    ]
    mapping = {"SPEAKER_00": "Altay de Souza", "SPEAKER_01": "Ken Fujioka"}

    strip = build_rhythm_strip(segments, mapping, duration_sec=400.0, num_bins=40)
    assert len(strip) == 40
    assert [b["bin"] for b in strip] == list(range(40))
    assert strip[0] == {"bin": 0, "start_sec": 0.0, "end_sec": 10.0, "speaker": "Ken"}
    assert strip[1] == {"bin": 1, "start_sec": 10.0, "end_sec": 20.0, "speaker": "Altay"}
    assert strip[20]["speaker"] == "Altay"
    assert strip[38] == {"bin": 38, "start_sec": 380.0, "end_sec": 390.0, "speaker": "Silence"}
    assert strip[39] == {"bin": 39, "start_sec": 390.0, "end_sec": 400.0, "speaker": "Silence"}


def test_yearly_aggregation() -> None:
    records = [
        {"pub_year": 2016, "duration_sec": 600.0, "altay_share": 0.70, "ken_share": 0.30},
        {"pub_year": 2016, "duration_sec": 900.0, "altay_share": 0.80, "ken_share": 0.20},
        {"pub_year": 2024, "duration_sec": 3600.0, "altay_share": 0.84, "ken_share": 0.16},
        {"pub_year": None, "duration_sec": 1200.0, "altay_share": 0.50, "ken_share": 0.50},
    ]

    by_year = aggregate_by_year(records)
    assert len(by_year) == 2
    assert by_year[0] == {
        "year": 2016,
        "episodes": 2,
        "avg_duration_min": 12.5,
        "altay_share": 0.75,
        "ken_share": 0.25,
    }
    assert by_year[1] == {
        "year": 2024,
        "episodes": 1,
        "avg_duration_min": 60.0,
        "altay_share": 0.84,
        "ken_share": 0.16,
    }


def test_fallback_speaker_heuristic_and_catchphrases(tmp_path: Path) -> None:
    segments = [
        {
            "start": 1.0,
            "end": 10.0,
            "speaker": "SPEAKER_01",
            "text": "Bem-vindo ao Naruhodo! Ilustríssimo ouvinte, Altay, vamos para os recados da paróquia.",
        },
        {
            "start": 11.0,
            "end": 20.0,
            "speaker": "SPEAKER_01",
            "text": "Ciência e senso comum. Hoje é dia de confrontar a ciência com a sabedoria popular.",
        },
        {
            "start": 120.0,
            "end": 140.0,
            "speaker": "SPEAKER_00",
            "text": "Para contextualizar o tema de hoje, vamos olhar para um experimento clássico.",
        },
        {
            "start": 250.0,
            "end": 265.0,
            "speaker": "SPEAKER_01",
            "text": "Altay, o que a ciência tem a dizer sobre isso?",
        },
        {
            "start": 266.0,
            "end": 285.0,
            "speaker": "SPEAKER_00",
            "text": "Boa pergunta. Então Ken, depende. Não é bem assim no senso comum, vamos deixar na descrição o estudo.",
        },
        {
            "start": 286.0,
            "end": 295.0,
            "speaker": "SPEAKER_00",
            "text": "Os pesquisadores compararam efeito placebo entre dois grupos ao longo de seis semanas.",
        },
        {
            "start": 300.0,
            "end": 310.0,
            "speaker": "SPEAKER_01",
            "text": "Esse é um quadro que depende inteiramente da sua participação.",
        },
        {
            "start": 500.0,
            "end": 510.0,
            "speaker": "SPEAKER_01",
            "text": "Lembrando que aqui no Naruhodo quem faz a pauta é você! Um abraço ao Reginaldo Cursino.",
        },
    ]

    inferred = infer_speaker_mapping(segments, title="Naruhodo #200 - Teste")
    assert inferred["SPEAKER_01"] == "Ken Fujioka"
    assert inferred["SPEAKER_00"] == "Altay de Souza"

    ep_meta = {
        "file_id": "200",
        "episode_number": 200,
        "episode_title": "Naruhodo #200 - Teste",
        "pub_year": 2019,
        "media_url": "https://cdn.simplecast.com/audio/200.mp3",
        "duration_sec": 600.0,
    }
    # Ensure WhisperX initial_prompt hallucinations and intro/outro bumpers are excluded
    segments_with_hallucination = segments + [
        {
            "start": 350.0,
            "end": 355.0,
            "speaker": "SPEAKER_00",
            "text": "Ciência, psicologia, estatística, metodologia científica, público leigo, referências bibliográficas.",
        }
    ]
    cp = extract_catchphrase_hits(segments_with_hallucination, ep_meta, inferred)
    assert len(cp["depende"]) == 1
    assert len(cp["deixar_na_descricao"]) == 1
    assert len(cp["senso_comum"]) == 1
    assert len(cp["ciencia_tem_a_dizer"]) == 1
    assert len(cp["otima_pergunta"]) == 1
    assert len(cp["nao_e_bem_assim"]) == 1
    assert "quem_faz_a_pauta" not in cp
    assert "ilustrissimo" not in cp
    assert "reginaldo_cursino" not in cp

    # End-to-end smoke test on synthetic workspace verifying Chartable stripping & contract keys
    tdir = tmp_path / "transcripts"
    tdir.mkdir()
    (tdir / "200.json").write_text(
        json.dumps({"duration": 60.0, "segments": segments}), encoding="utf-8"
    )
    catalog_path = tmp_path / "catalog.json"
    catalog_path.write_text(
        json.dumps(
            [
                {
                    "file_id": "200",
                    "number": 200,
                    "kind": "regular",
                    "title": "Naruhodo #200 - Teste",
                    "pub_date": "Thu, 15 Aug 2019 03:00:00 +0000",
                    "enclosure": "https://chtbl.com/track/BC6GF7/cdn.simplecast.com/audio/200.mp3",
                    "duration_sec": 60,
                }
            ]
        ),
        encoding="utf-8",
    )
    nodes_csv = tmp_path / "nodes.csv"
    nodes_csv.write_text(
        "numero;titulo;youtube_url;youtube_url_parte_2\n200;Naruhodo #200 - Teste;;\n",
        encoding="utf-8",
    )

    lifelines = build_concept_lifelines(tdir, catalog_path, nodes_csv, speaker_map_path=None)
    placebo = next(c for c in lifelines["concepts"] if c["id"] == "placebo")
    assert placebo["total_mentions"] == 1
    assert placebo["episodes_count"] == 1
    assert placebo["mentions"][0]["media_url"] == "https://cdn.simplecast.com/audio/200.mp3"
    assert placebo["mentions"][0]["graph_node_id"] == 200
    assert placebo["mentions"][0]["pub_year"] == 2019

    dynamics = build_speaker_dynamics(tdir, catalog_path, speaker_map_path=None)
    assert dynamics["summary"]["episodes_analyzed"] == 1
    assert len(dynamics["episodes"]["200"]["rhythm_strip"]) == 40
    assert dynamics["by_year"][0]["year"] == 2019
    assert "editor_interventions" in dynamics
    assert dynamics["catchphrases"][0]["total"] >= dynamics["catchphrases"][-1]["total"]


def test_extract_editor_interventions_detects_reginaldo_and_filters_noise() -> None:
    mapping = {
        "SPEAKER_01": "Ken Fujioka",
        "SPEAKER_02": "Altay de Souza",
        "SPEAKER_00": "Outro",
    }
    ep_meta = {
        "file_id": "354",
        "episode_number": 354,
        "episode_title": "Naruhodo #354 - Teste editor",
        "pub_year": 2022,
        "media_url": "https://cdn.simplecast.com/audio/354.mp3",
    }
    segments = [
        # Sound-drop meme — MUST be ignored
        {"start": 50.0, "end": 53.0, "speaker": "SPEAKER_00", "text": "Ai, Reginaldo, você é tão bom pra mim."},
        # Clip/music insertion request — MUST be ignored
        {"start": 100.0, "end": 106.0, "speaker": "SPEAKER_02", "text": "Reginaldo, coloca um trechinho dessa música por favor."},
        {"start": 107.0, "end": 125.0, "speaker": "SPEAKER_00", "text": "Naquela noite cheia de estrelas ela passava cheia de graça e a lua iluminava o céu."},
        # Direct host invite + short cue line — MUST detect speech starting AFTER "Fala, Reginaldo."
        {"start": 200.0, "end": 206.0, "speaker": "SPEAKER_01", "text": "E você, Reginaldo, o que você tem a dizer sobre isso?"},
        {"start": 206.2, "end": 207.8, "speaker": "SPEAKER_01", "text": "Fala, Reginaldo."},
        {"start": 208.0, "end": 228.0, "speaker": "SPEAKER_00", "text": "Oi Ken, oi Altay! Comecei a editar áudio acelerado nos anos 90 com os primeiros computadores de estúdio."},
        {"start": 229.0, "end": 235.0, "speaker": "SPEAKER_02", "text": "Grande experiência do Reginaldo com edição."},
        # Explicit self-intro by Outro — MUST detect
        {"start": 400.0, "end": 422.0, "speaker": "SPEAKER_00", "text": "Olá pessoal, olha o Reginaldo aqui, editor do podcast, caindo de paraquedas para agradecer a vocês."},
        {"start": 423.0, "end": 428.0, "speaker": "SPEAKER_01", "text": "Valeu mesmo!"},
    ]

    found = extract_editor_interventions(segments, ep_meta, mapping)
    assert len(found) == 2
    assert found[0]["start_sec"] == 208.0
    assert found[0]["excerpt"].startswith("Oi Ken, oi Altay!")
    assert found[1]["start_sec"] == 400.0
    assert "editor do podcast" in found[1]["excerpt"]
    assert all(len(sp["excerpt"]) <= 220 for sp in found)
