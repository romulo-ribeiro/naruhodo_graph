"""Tests for the Naruhodo Entrevista metadata catalog and API endpoint."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from indexer.build_interviews_catalog import (
    build_from_feed_xml,
    direct_media_url,
    extract_role,
    parse_title,
    refresh_transcript_flags,
)
from search.api import create_app
from tests.test_api_v2 import _build_studio_fixture


SAMPLE_FEED = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"
     xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"
     xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <item>
      <title>Naruhodo #1 - Chá de camomila acalma?</title>
      <guid>guid-regular-1</guid>
      <pubDate>Mon, 22 Aug 2016 00:00:00 +0000</pubDate>
      <enclosure url="https://example.com/1.mp3" type="audio/mpeg" />
      <itunes:duration>07:37</itunes:duration>
    </item>
    <item>
      <title>Naruhodo Entrevista #01 - Nina da Hora</title>
      <guid>guid-entrevista-01</guid>
      <pubDate>Mon, 11 Sep 2023 03:00:00 +0000</pubDate>
      <enclosure url="https://chtbl.com/track/ABC/cdn.simplecast.com/audio/entrevista-01.mp3?aid=rss_feed" type="audio/mpeg" />
      <itunes:duration>78:38</itunes:duration>
      <itunes:image href="https://image.simplecastcdn.com/images/x/3000x3000/capa-01.jpg?aid=rss_feed" />
      <description><![CDATA[
        <p>Este é o episódio de estréia da série. E o primeiro episódio já chega chegando: é com a cientista da computação e hacker ativista Nina da Hora.</p>
        <p>Só vem!</p>
      ]]></description>
      <content:encoded><![CDATA[
        <p>Este é o episódio de estréia da série. E o primeiro episódio já chega chegando: é com a cientista da computação e hacker ativista Nina da Hora.</p>
        <p>Só vem!</p>
        <p>&gt; OUÇA (78min 38s)</p>
        <p>*</p>
        <p>Naruhodo! é o podcast pra quem tem fome de aprender. Com Ken Fujioka e Altay de Souza.</p>
        <p>http://naruhodo.b9.com.br</p>
        <p>*</p>
        <p>PARCERIA: ALURA</p>
        <p>Conteúdo de patrocinador.</p>
      ]]></content:encoded>
    </item>
    <item>
      <title>Naruhodo Entrevista #04: Ivanilson Dinis Geraldo Monteiro</title>
      <guid>guid-entrevista-04</guid>
      <pubDate>Mon, 16 Oct 2023 03:00:00 +0000</pubDate>
      <enclosure url="https://cdn.simplecast.com/audio/entrevista-04.mp3" type="audio/mpeg" />
      <itunes:duration>1:28:15</itunes:duration>
      <itunes:image href="https://image.simplecastcdn.com/images/x/3000x3000/capa-04.jpg" />
      <description><![CDATA[
        <p>Dando sequência à série, este episódio é uma exceção: um cientista nascido na Guiné Bissau que se tornou mestre e doutorando no Brasil -- o sociólogo Ivanilson Dinis Geraldo Monteiro.</p>
        <p>Só vem!</p>
      ]]></description>
      <content:encoded><![CDATA[
        <p>Dando sequência à série, este episódio é uma exceção: um cientista nascido na Guiné Bissau que se tornou mestre e doutorando no Brasil -- o sociólogo Ivanilson Dinis Geraldo Monteiro.</p>
        <p>Só vem!</p>
        <p>http://naruhodo.b9.com.br</p>
        <p>*</p>
        <p>PARCERIA: ALURA</p>
      ]]></content:encoded>
    </item>
    <item>
      <title>Naruhodo Entrevista #10: André Souza</title>
      <guid>guid-entrevista-10</guid>
      <pubDate>Mon, 29 Jan 2024 03:00:00 +0000</pubDate>
      <enclosure url="https://cdn.simplecast.com/audio/entrevista-10.mp3" type="audio/mpeg" />
      <itunes:duration>89:00</itunes:duration>
      <itunes:image href="https://image.simplecastcdn.com/images/x/3000x3000/capa-10.jpg" />
      <description><![CDATA[
        <p>Dando sequência à série, chegou a vez do linguista e doutor em psicologia cognitiva e neurociência, André Souza.</p>
        <p>Só vem!</p>
      ]]></description>
      <content:encoded><![CDATA[
        <p>Dando sequência à série, chegou a vez do linguista e doutor em psicologia cognitiva e neurociência, André Souza.</p>
        <p>Só vem!</p>
        <p>http://naruhodo.b9.com.br</p>
        <p>*</p>
        <p>André Souza é linguista e pesquisador de psicologia cognitiva e neurociência, com doutorado pela USP.</p>
        <p>*</p>
        <p>APOIE O NARUHODO!</p>
      ]]></content:encoded>
    </item>
  </channel>
</rss>
""".encode("utf-8")


def test_refresh_transcript_flags_without_feed(tmp_path: Path):
    transcripts_dir = tmp_path / "transcripts"
    transcripts_dir.mkdir()
    (transcripts_dir / "entrevista-02.json").write_text('{"segments": []}', encoding="utf-8")
    payload = {
        "summary": {"total": 0, "transcribed": 0, "transcription_status": "pending"},
        "interviews": [
            {"file_id": "entrevista-01", "has_transcript": False},
            {"file_id": "entrevista-02", "has_transcript": False},
        ],
    }
    refresh_transcript_flags(payload, transcripts_dir)
    assert payload["interviews"][0]["has_transcript"] is False
    assert payload["interviews"][1]["has_transcript"] is True
    assert payload["summary"]["total"] == 2
    assert payload["summary"]["transcribed"] == 1
    assert payload["summary"]["transcription_status"] == "partial"


def test_parse_title_and_role_helpers():
    assert parse_title("Naruhodo Entrevista #01 - Nina da Hora") == (1, "Nina da Hora")
    assert parse_title("Naruhodo Entrevista #82: Idelfranio Moreira") == (82, "Idelfranio Moreira")
    assert parse_title("Naruhodo #1 - Chá de camomila acalma?") is None
    assert (
        extract_role(
            "chegou a vez da Psicóloga, Mestra em Psicologia, Renatha Ferreira.",
            "Renatha Ferreira",
            44,
        )
        == "Psicóloga, Mestra em Psicologia"
    )
    assert extract_role("qualquer", "Ivanilson Monteiro", 4) == (
        "Sociólogo, mestre e doutorando (nascido na Guiné-Bissau)"
    )
    assert direct_media_url("https://chtbl.com/track/ABC/cdn.simplecast.com/a.mp3") == (
        "https://cdn.simplecast.com/a.mp3"
    )


def test_build_interview_catalog_metadata_and_summary(tmp_path: Path):
    transcripts_dir = tmp_path / "transcripts"
    transcripts_dir.mkdir()
    (transcripts_dir / "entrevista-10.json").write_text('{"segments": []}', encoding="utf-8")

    payload, catalog_rows = build_from_feed_xml(SAMPLE_FEED, transcripts_dir=transcripts_dir)
    summary = payload["summary"]
    assert summary["total"] == 3
    assert summary["first_date"] == "2023-09-11"
    assert summary["last_date"] == "2024-01-29"
    assert summary["transcribed"] == 1
    assert summary["transcription_status"] == "partial"
    assert [y["count"] for y in summary["by_year"]] == [2, 1]

    by_num = {row["number"]: row for row in payload["interviews"]}
    assert set(by_num) == {1, 4, 10}
    nina = by_num[1]
    assert nina["file_id"] == "entrevista-01"
    assert nina["guest"] == "Nina da Hora"
    assert nina["role"] == "cientista da computação e hacker ativista"
    assert nina["field"] == "exatas"
    assert nina["field_label"] == "Exatas, Computação & Engenharia"
    assert nina["bio"] == ""
    assert nina["institutions"] == []
    assert nina["media_url"].startswith("https://cdn.simplecast.com/")
    assert "/300x300/" in nina["cover_url"] and "/3000x3000/" not in nina["cover_url"]
    assert nina["has_transcript"] is False

    assert by_num[4]["role"] == "Sociólogo, mestre e doutorando (nascido na Guiné-Bissau)"
    assert by_num[4]["field"] == "humanas"
    assert {"mestrado", "doutorado"}.issubset(set(by_num[4]["degrees"]))
    assert by_num[10]["institutions"] == ["USP"]
    assert "doutorado" in by_num[10]["degrees"]
    by_field = {item["field"]: item["count"] for item in summary["by_field"]}
    assert by_field["exatas"] == 1
    assert by_field["humanas"] == 2
    assert "saude" not in by_field
    assert summary["by_institution"] == [{"name": "USP", "count": 1}]
    assert summary["institutions_recognized"] == 1
    assert summary["bios_missing"] == 2
    by_degree = {item["key"]: item["count"] for item in summary["by_degree"]}
    assert by_degree["doutorado"] == 2
    assert by_degree["mestrado"] == 1
    andre = by_num[10]
    assert andre["role"] == "linguista e doutor em psicologia cognitiva e neurociência"
    assert andre["bio"].startswith("André Souza é linguista")
    assert "APOIE" not in andre["bio"]
    assert andre["has_transcript"] is True

    assert len(catalog_rows) == 3
    row1 = catalog_rows[0]
    assert row1["file_id"] == "entrevista-01"
    assert row1["number"] is None
    assert row1["interview_number"] == 1
    assert row1["guid"] == "guid-entrevista-01"
    assert row1["enclosure"].startswith("https://chtbl.com/track/ABC/")


def test_api_interviews_endpoint_graceful_and_populated(tmp_path: Path):
    db_path, data_dir, public_data_dir, emb = _build_studio_fixture(tmp_path)
    from search.engine import SearchEngine

    engine = SearchEngine(db_path, embedder=emb, speaker_map_path=data_dir / "speaker_map.json")
    app = create_app(engine=engine, data_dir=data_dir, public_data_dir=public_data_dir)
    client = TestClient(app)

    # Missing file degrades cleanly and health marks the layer absent
    missing = client.get("/api/interviews").json()
    assert missing["available"] is False
    assert missing["interviews"] == []
    assert client.get("/api/health").json()["layers"]["interviews"] is False

    # Write catalog and verify normalization + summary passthrough
    payload, _ = build_from_feed_xml(SAMPLE_FEED)
    (data_dir / "interviews.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    res = client.get("/api/interviews")
    assert res.status_code == 200
    body = res.json()
    assert body["available"] is True
    assert body["summary"]["total"] == 3
    assert body["summary"]["total_hours"] == round(sum(int(i["duration_sec"]) for i in body["interviews"]) / 3600.0, 1)
    assert [i["file_id"] for i in body["interviews"]] == ["entrevista-01", "entrevista-04", "entrevista-10"]
    assert all(i["media_url"].startswith("https://cdn.simplecast.com/") for i in body["interviews"])
    assert client.get("/api/health").json()["layers"]["interviews"] is True


def test_extract_bio_skips_sponsor_ads_and_maps_all_institutions():
    from indexer.build_interviews_catalog import INSTITUTION_PATTERNS, extract_bio
    import re

    ad_feed = (
        "<p>Introdução * "
        "GRÁTIS: IMERSÃO DEV BACK-END DA ALURA Você já atua no mercado tech? * "
        "LISTA VIP BLACK FRIDAY ALURA 2024 O recado da Alura esta semana é: NÃO COMPRE ALURA. * "
        "Sabine Pompeia é bióloga, docente do Departamento de Psicobiologia da Universidade Federal de São Paulo.</p>"
    )
    bio = extract_bio(ad_feed, "Sabine Pompeia")
    assert bio.startswith("Sabine Pompeia é bióloga")
    assert "ALURA" not in bio.upper()

    sample_text = (
        "Professora da Universidade Federal de Santa Catarina (UFSC), graduação na UFMG, "
        "mestrado na UnB, doutorado em Berkeley, pós-doc em UT Austin, colaboração com "
        "Fiocruz e PUC-SP."
    )
    matched = {name for name, pat in INSTITUTION_PATTERNS if re.search(pat, sample_text, re.IGNORECASE)}
    assert {"UFSC", "UFMG", "UnB", "UC Berkeley", "UT Austin", "Fiocruz", "PUC-SP"}.issubset(matched)


def test_extract_institutions_from_transcript_spoken_bio_and_supplements(tmp_path: Path):
    import re
    from indexer.build_interviews_catalog import INSTITUTION_PATTERNS, build_from_feed_xml

    def match_insts(text: str) -> set[str]:
        return {name for name, pat in INSTITUTION_PATTERNS if re.search(pat, text, re.IGNORECASE)}

    # Disambiguation and typo fixes
    assert match_insts("graduada pela Universidade Federal do Paraná") == {"UFPR"}
    assert "UFPA" not in match_insts("Universidade Federal do Paraná")
    assert match_insts("especialista pela PUC do Rio Grande do Sul") == {"PUC-RS"}
    assert "PUC-Rio" not in match_insts("PUC do Rio Grande do Sul")
    assert "USP" in match_insts("doutorado pela Universidde de São Paulo")

    # Synthetic feed with #01 (no RSS bio) and #20 (RSS bio without institution)
    feed = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"
         xmlns:content="http://purl.org/rss/1.0/modules/content/">
      <channel>
        <item>
          <title>Naruhodo Entrevista #01 - Nina da Hora</title>
          <guid>g1</guid>
          <pubDate>Mon, 11 Sep 2023 03:00:00 +0000</pubDate>
          <enclosure url="https://cdn.simplecast.com/audio/e1.mp3" type="audio/mpeg" />
          <itunes:duration>60:00</itunes:duration>
          <description><![CDATA[<p>É com a cientista da computação Nina da Hora.</p><p>Só vem!</p>]]></description>
          <content:encoded><![CDATA[<p>PARCERIA: ALURA</p>]]></content:encoded>
        </item>
        <item>
          <title>Naruhodo Entrevista #20 - Mari Kruger</title>
          <guid>g20</guid>
          <pubDate>Mon, 10 Jun 2024 03:00:00 +0000</pubDate>
          <enclosure url="https://cdn.simplecast.com/audio/e20.mp3" type="audio/mpeg" />
          <itunes:duration>60:00</itunes:duration>
          <description><![CDATA[<p>Chegou a vez da bióloga Mari Kruger.</p><p>Só vem!</p>]]></description>
          <content:encoded><![CDATA[<p>Mari Kruger é bióloga e criadora de conteúdo científico em vídeos curtos.</p>]]></content:encoded>
        </item>
      </channel>
    </rss>""".encode("utf-8")

    # Without transcripts, #01 stays bio_source="none" and #20 does not get supplements
    payload_no_tr, _ = build_from_feed_xml(feed, transcripts_dir=tmp_path)
    by_num_no = {r["number"]: r for r in payload_no_tr["interviews"]}
    assert by_num_no[1]["bio_source"] == "none"
    assert by_num_no[1]["institutions"] == []
    assert by_num_no[20]["institutions"] == []

    # With transcripts, #01 extracts spoken intro bio (without leaking text into bio)
    # and #20 merges verified transcript supplement.
    (tmp_path / "entrevista-01.json").write_text(
        json.dumps(
            {
                "segments": [
                    {
                        "start": 250.0,
                        "text": "Este é o primeiro episódio da série Naruhodo Entrevista. "
                        "Ela é bacharel pela PUC do Rio, pesquisadora da FGV Rio e mestranda na Unicamp. "
                        "Vamos então para o nosso papo com a Nina.",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "entrevista-20.json").write_text(
        json.dumps({"segments": [{"start": 1212.0, "text": "Entrei na Universidade Federal do Rio Grande do Sul."}]}),
        encoding="utf-8",
    )
    payload_tr, _ = build_from_feed_xml(feed, transcripts_dir=tmp_path)
    by_num = {r["number"]: r for r in payload_tr["interviews"]}
    assert by_num[1]["bio"] == ""
    assert by_num[1]["bio_source"] == "transcript_intro"
    assert {"PUC-Rio", "FGV", "UNICAMP"}.issubset(set(by_num[1]["institutions"]))
    assert set(by_num[1]["institutions_from_transcript"]) == set(by_num[1]["institutions"])
    assert "mestrado" in by_num[1]["degrees"]
    assert by_num[20]["institutions"] == ["UFRGS"]
    assert by_num[20]["institutions_from_transcript"] == ["UFRGS"]
    assert payload_tr["summary"]["bios_missing"] == 0
    assert payload_tr["summary"]["institutions_recognized"] == 2
    assert payload_tr["summary"]["institutions_from_transcript_guests"] == 2
