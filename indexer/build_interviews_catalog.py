#!/usr/bin/env python3
"""Build the Naruhodo Entrevista metadata catalog from the official RSS feed.

The 10-year retrospective analyses the 487 regular/extra "theme" episodes only.
The 82 interview episodes are a separate spin-off series (started Sep 2023); this
script extracts their public RSS metadata (guest, role/field, bio, cover, date,
duration, audio URL) without transcribing them.

Outputs:
  data/interviews.json          — metadata consumed by the API / UI
  data/catalog_interviews.json  — WhisperX-compatible catalog for a later
                                  transcription run (file_ids ``entrevista-01`` …)

Usage:
  PYTHONPATH=. .venv/bin/python -m indexer.build_interviews_catalog
  PYTHONPATH=. .venv/bin/python -m indexer.build_interviews_catalog --feed-xml /path/to/feed.xml

Later transcription (Colab GPU, separate output directory):
  .venv/bin/python pilot/run_colab_full_archive.py \
      --catalog data/catalog_interviews.json \
      --output data/transcripts/whisperx-large-v3-entrevistas \
      --allow-interviews
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import html as html_lib
import json
from pathlib import Path
import re
import urllib.request
import xml.etree.ElementTree as ET


FEED_URL = "https://feeds.simplecast.com/hwQVm5gy"
CHTBL_PREFIX_RE = re.compile(r"^https?://chtbl\.com/track/[^/]+/", re.IGNORECASE)
INTERVIEW_TITLE_RE = re.compile(
    r"^\s*Naruhodo\s+Entrevista\s*#?\s*(\d+)\s*(?:[-:–—]\s*)?(.*?)\s*$",
    re.IGNORECASE,
)
ROLE_MARKERS_RE = [
    re.compile(r"chegou a vez d[ao]\s+", re.IGNORECASE),
    re.compile(r"é com(?: com)?\s+[oa]\s+", re.IGNORECASE),
    re.compile(r"é uma exceção:\s*", re.IGNORECASE),
]
# A few older descriptions do not follow the standard "chegou a vez da …" formula.
ROLE_OVERRIDES = {
    4: "Sociólogo, mestre e doutorando (nascido na Guiné-Bissau)",
}
# Editorial field taxonomy for the "Mapa dos 82" constellation (curated from each guest's bio).
FIELD_LABELS = {
    "saude": "Saúde, Medicina & Psicologia",
    "vida": "Biologia, Ecologia & Vida",
    "humanas": "Humanas & Ciências Sociais",
    "exatas": "Exatas, Computação & Engenharia",
    "comunicacao": "Comunicação, Artes & Educação",
    "outros": "Outros",
}
FIELD_ORDER = ["saude", "vida", "humanas", "exatas", "comunicacao", "outros"]
FIELD_BY_NUMBER = {
    **{n: "saude" for n in [3, 6, 12, 16, 23, 25, 29, 30, 31, 32, 33, 35, 37, 42, 44, 45, 46, 48, 51, 56, 58, 59, 60, 62, 63, 65, 71, 75, 76, 77, 80]},
    **{n: "vida" for n in [7, 18, 20, 24, 26, 28, 39, 43, 54, 55, 67, 69, 70, 78, 81]},
    **{n: "humanas" for n in [2, 4, 9, 10, 13, 14, 19, 21, 27, 34, 38, 47, 49, 61, 66, 74, 83]},
    **{n: "exatas" for n in [1, 5, 8, 11, 22, 41, 53, 57, 64, 72, 73, 79]},
    **{n: "comunicacao" for n in [15, 17, 36, 40, 50, 52, 68, 82]},
}

# Institution mentions in roles/bios -> canonical short label (distinct guests per label).
INSTITUTION_PATTERNS = [
    # Brazilian public & private universities / research institutes
    ("USP", r"\b(?:FM|ECA|ICB|FFLCH|IME|EACH|FSP)?USP\b|Universida?de\s+(?:de\s+)?S[ãa]o\s+Paulo"),
    ("UNIFESP", r"\bUNIFESP\b|Universidade Federal de S[ãa]o Paulo|Escola Paulista de Medicina"),
    ("UNESP", r"\bUNESP\b|Universidade Estadual Paulista"),
    ("UFRJ", r"\bUFRJ\b|Universidade Federal do Rio de Janeiro"),
    ("UNICAMP", r"\bUNICAMP\b|Unicamp|Universidade Estadual de Campinas"),
    ("UFMG", r"\bUFMG\b|Universidade Federal de Minas Gerais"),
    ("UFABC", r"\bUFABC\b|Universidade Federal do ABC"),
    ("UFES", r"\bUFES\b|Universidade Federal do Esp[íi]rito Santo"),
    ("UFSC", r"\bUFSC\b|Universidade Federal de Santa Catarina"),
    ("UFSCar", r"\bUFSCar\b|Universidade Federal de S[ãa]o Carlos"),
    ("UnB", r"\bUnB\b|Universidade de Bras[íi]lia"),
    ("UEL", r"\bUEL\b|Universidade Estadual de Londrina"),
    ("UEM", r"\bUEM\b|Universidade Estadual de Maring[áa]"),
    ("UFRGS", r"\bUFRGS\b|Universidade Federal do Rio Grande do Sul|Federal University of Rio Grande do Sul"),
    ("UFC", r"\bUFC\b|Universidade Federal do Cear[áa]|Federal University of Cear[áa]"),
    ("UECE", r"\bUECE\b|Universidade Estadual do Cear[áa]"),
    ("UFPE", r"\bUFPE\b|Universidade Federal de Pernambuco"),
    ("UPE", r"\bUPE\b|Universidade de Pernambuco"),
    ("FGV", r"\bFGV\b|Funda[çc][ãa]o Get[úu]lio Vargas"),
    ("PUC-SP", r"\bPUC[-/\s]?SP\b|Pontif[íi]cia Universidade Cat[óo]lica de S[ãa]o Paulo"),
    ("PUC-RS", r"\bPUC[-/\s]?(?:RS\b|do\s+Rio\s+Grande\s+do\s+Sul)|Pontif[íi]cia Universidade Cat[óo]lica do Rio Grande do Sul"),
    ("PUC-Rio", r"\bPUC[-/\s]?(?:do\s+)?Rio\b(?!\s+Grande)|Pontif[íi]cia Universidade Cat[óo]lica do Rio de Janeiro"),
    ("PUC-MG", r"\bPUC[-/\s]?(?:Minas|MG)\b|Pontif[íi]cia Universidade Cat[óo]lica de Minas Gerais"),
    ("PUC-Campinas", r"PUC[-/\s]?Campinas|Pontif[íi]cia Universidade Cat[óo]lica de Campinas"),
    ("PUC-Goiás", r"PUC[-/\s]?GO\b|Pontif[íi]cia Universidade Cat[óo]lica de Goi[áa]s"),
    ("Fiocruz", r"\bFIOCRUZ\b|Funda[çc][ãa]o Oswaldo Cruz|Instituto Oswaldo Cruz"),
    ("INPE", r"\bINPE\b|Instituto Nacional de Pesquisas Espaciais"),
    ("UNILAB", r"\bUNILAB\b|Universidade da Integra[çc][ãa]o Internacional da Lusofonia Afro-Brasileira"),
    ("Mackenzie", r"\bMackenzie\b"),
    ("EBMSP (Bahiana)", r"Escola Bahiana de Medicina e Sa[úu]de P[úu]blica"),
    ("São Camilo", r"Centro Universit[áa]rio S[ãa]o Camilo"),
    ("UniFMU", r"\bUniFMU\b"),
    ("Impacta", r"Faculdade Impacta de Tecnologia"),
    ("IFCE", r"\bIFCE\b|Cefet[e]?\s+(?:de\s+Fortaleza|do\s+Cear[áa])"),
    ("FMJ (Jundiaí)", r"Faculdade de Medicina de Jundia[íi]"),
    ("UFF", r"\bUFF\b|Universidade Federal Fluminense"),
    ("UERJ", r"\bUERJ\b|Universidade do Estado do Rio de Janeiro"),
    ("UFRRJ", r"\bUFRRJ\b|Universidade Federal Rural do Rio de Janeiro"),
    ("UNIRIO", r"\bUNIRIO\b|Universidade Federal do Estado do Rio de Janeiro"),
    ("UFRN", r"\bUFRN\b|Universidade Federal do Rio Grande do Norte"),
    ("UFBA", r"\bUFBA\b|Universidade Federal da Bahia"),
    ("UNEB", r"\bUNEB\b|Universidade do Estado da Bahia"),
    ("UFPA", r"\bUFPA\b|Universidade Federal do Par[áa]\b"),
    ("UFPR", r"\bUFPR\b|Universidade Federal do Paran[áa]"),
    ("UTFPR", r"\bUTFPR\b|Universidade Tecnol[óo]gica Federal do Paran[áa]"),
    ("UFS", r"\bUFS\b|Universidade Federal de Sergipe"),
    ("UFT", r"\bUFT\b|Universidade Federal do Tocantins"),
    ("UFU", r"\bUFU\b|Universidade Federal de Uberl[âa]ndia"),
    ("UFPel", r"\bUFPEL\b|Universidade Federal de Pelotas"),
    ("FURG", r"\bFURG\b|Universidade Federal do Rio Grande\b(?!\s+do)"),
    ("URCA", r"\bURCA\b|Universidade Regional do Cariri"),
    ("ITA", r"\bITA\b|Instituto Tecnol[óo]gico da Aeron[áa]utica"),
    ("INCA", r"\bINCA\b|Instituto Nacional de C[âa]ncer"),
    ("IFSP", r"\bIFSP\b|Instituto Federal de S[ãa]o Paulo"),
    ("IFRJ", r"\bIFRJ\b|Instituto Federal do Rio de Janeiro"),
    ("CEFET-RJ", r"\bCEFET(?:-RJ)?\b"),
    ("ESPM", r"\bESPM\b|Escola Superior de Propaganda e Marketing"),
    ("FESPSP", r"\bFESPSP\b|Escola de Sociologia e Pol[íi]tica de S[ãa]o Paulo"),
    ("Senac", r"\bSENAC\b"),
    ("Santa Casa SP", r"Faculdade de Ci[êe]ncias M[ée]dicas da Santa Casa de S[ãa]o Paulo"),
    ("Cásper Líbero", r"C[áa]sper L[íi]bero"),
    ("Anhembi Morumbi", r"Universidade Anhembi Morumbi"),
    ("São Judas", r"Universidade S[ãa]o Judas Tadeu"),
    ("Metodista", r"Universidade Metodista"),
    ("Faculdade Paulista de Artes", r"Faculdade Paulista de Artes"),
    ("UNISINOS", r"\bUNISINOS\b|Universidade do Vale dos Sinos"),
    ("UNISUL", r"\bUNISUL\b|Universidade do Sul de Santa Catarina"),
    ("Tuiuti", r"Universidade Tuiuti do Paran[áa]"),
    ("Santa Úrsula", r"Universidade Santa [ÚU]rsula"),
    ("Zumbi dos Palmares", r"Universidade Zumbi dos Palmares"),
    # International universities & research centers cited in bios / interviews
    ("UT Austin", r"\bUT Austin\b|Universi(?:dade|ty of) (?:do )?Texas (?:em|at) Austin"),
    ("UTHealth Houston", r"University of Texas Health Science Center at Houston|Universidade do Texas em Houston"),
    ("Harvard", r"\bHarvard\b"),
    ("Oxford", r"\bOxford\b"),
    ("UC Berkeley", r"\bBerkeley\b"),
    ("UC Davis", r"\bUC Davis\b|Universidade da Calif[óo]rnia em Davis|University of California[,\s]+Davis"),
    ("UPenn", r"Universidade da Pensilv[âa]nia|Pennsylvania University|University of Pennsylvania"),
    ("U. of Michigan", r"Universi(?:dade|ty) (?:de|of) Michigan"),
    ("UNC", r"University of North Carolina"),
    ("Columbia", r"\bColumbia University\b"),
    ("Cornell", r"\bCornell University\b"),
    ("Carnegie Mellon", r"Carnegie Mellon University"),
    ("Temple (Fox Business)", r"Fox School of Business|Temple University"),
    ("NYU", r"\bNYU\b|New York University"),
    ("Johns Hopkins", r"Johns Hopkins"),
    ("SUNY Buffalo", r"State University of New York at Buffalo"),
    ("U. of Pittsburgh", r"University of Pittsburgh"),
    ("U. of Alabama", r"Universidade do Alabama|University of Alabama"),
    ("U. of Nebraska", r"University of Nebraska"),
    ("Wake Forest", r"Wake Forest University"),
    ("Bowling Green", r"Bowling Green State University"),
    ("San Diego State", r"San Diego State University"),
    ("U. of North Dakota", r"Universidade de Dakota do Norte|University of North Dakota"),
    ("Concordia (CA)", r"Concordia University"),
    ("U. of Alberta", r"University of Alberta"),
    ("SickKids Toronto", r"Hospital for Sick Children"),
    ("King's College London", r"King'?s College London"),
    ("Imperial College London", r"Imperial College"),
    ("Queen Mary London", r"Queen Mary Universi\w+\s+of\s+London"),
    ("U. of Manchester", r"University Of Manchester"),
    ("U. of Birmingham", r"University of Birmingham|Universidade de Birmingham"),
    ("Aberystwyth", r"Aberystwyth University"),
    ("Sorbonne", r"\bSorbonne\b"),
    ("École Polytechnique", r"[ÉE]cole Polytechnique"),
    ("U. Paris XIII", r"Universit[ée] de Paris XIII"),
    ("U. Grenoble Alpes", r"Universit[ée] Grenoble Alpes"),
    ("U. de Lorraine", r"Universit[ée] de Lorraine"),
    ("U. de Bourgogne", r"Universit[ée] de Bourgogne"),
    ("U. Montpellier III", r"Montpellier III"),
    ("U. Blaise Pascal", r"Universit[ée] Blaise Pascal"),
    ("U. of Bologna", r"Universit[àa] di Bologna|Universidade de Bolonha"),
    ("U. of Trento", r"Universit[àa] degli Studi di Trento|Universidade de Trento"),
    ("Universität Bonn", r"Universit[äa]t Bonn|Universidade de Bonn"),
    ("Charles University", r"Universidade Charles|Charles University"),
    ("U. de Lisboa", r"Universidade de Lisboa"),
    ("U. de Coimbra", r"Universidade de Coimbra"),
    ("U. de Salamanca", r"Universidade de Salamanca"),
    ("U. de Barcelona", r"Universidade de Barcelona"),
    ("Instituto Catalão de Oncologia", r"Instituto Catal[ãa]o de Oncologia"),
    ("U. de Zaragoza", r"Universidade de Zaragoza"),
    ("U. de Navarra", r"Universidad de Navarra"),
    ("U. de Cantábria", r"Universidad de Cant[áa]bria"),
    ("U. of Wrocław", r"University of Wroc[łl]aw"),
    ("U. N. de Córdoba", r"Universidad Nacional de C[óo]rdoba"),
    ("U. of Tsukuba", r"Universidade de Tsukuba"),
    ("Shizuoka U.", r"Shizuoka University"),
    ("Kyoto U. of Foreign Studies", r"Universidade de Estudos Estrangeiros de Kyoto"),
]

SPOKEN_BIO_START_RE = re.compile(
    r"(?:s[ée]rie Naruhodo Entrevista|primeiro epis[óo]dio da s[ée]rie|Ilustr[íi]ssim[oa]s?\s+ouvinte)",
    re.IGNORECASE,
)
SPOKEN_BIO_END_RE = re.compile(
    r"(?:Vamos\s+ent[ãa]o\s+para\s+(?:a\s+conversa|o\s+nosso\s+papo)|muito\s+obrigad[oa]\s+por\s+(?:ter\s+)?topa|d[áa]\s+um\s+salve|deixa\s+aqui\s+o\s+seu\s+primeiro\s+salve|Bem[- ]vind[oa]\s+ao\s+Naruhodo)",
    re.IGNORECASE,
)

# Timestamp-verified personal academic affiliations stated explicitly during the
# interview body that were absent from the guest's RSS or spoken intro bio.
TRANSCRIPT_INSTITUTION_SUPPLEMENTS: dict[int, list[str]] = {
    7: ["UC Davis"],  # Fulbright research fellowship at UC Davis (t=4721s)
    15: ["Senac"],  # docente na pós-graduação do Senac Lapa (t=6619s)
    17: ["PUC-MG"],  # docente na PUC Minas (t=3681s)
    20: ["UFRGS"],  # graduação em Ciências Biológicas e mestrado em Ecologia na UFRGS (t=1212s, t=2902s)
    23: ["USP", "U. of Birmingham"],  # mestrado/pós-doc na USP (t=3283s/4602s); sanduíche em Birmingham (t=4160s)
    24: ["UNESP"],  # graduação em Biologia na UNESP Rio Claro (t=1284s)
    25: ["USP"],  # doutorado na USP (t=50s)
    30: ["USP", "UNICAMP"],  # mestrado no NEC-USP (t=1733s); especialização na UNICAMP (t=3983s)
    64: ["Mackenzie"],  # graduação no Mackenzie (t=909s)
    77: ["FMJ (Jundiaí)", "UNICAMP"],  # graduação em Medicina em Jundiaí (t=1798s); residência na UNICAMP (t=1792s)
    82: ["IFCE"],  # ensino técnico no CEFET de Fortaleza / atual IFCE (t=1727s, t=2052s)
}

# Degree/role signals in roles/bios (not mutually exclusive; 7 bios lack detail).
DEGREE_PATTERNS = [
    ("doutorado", "Doutorado / doutoranda", r"doutor"),
    ("mestrado", "Mestrado / mestranda", r"mestr"),
    ("professor", "Professor(a)", r"professor"),
    ("comunicacao", "Divulgação & comunicação", r"divulga|criador[ea]?\s+de\s+conte|youtuber|comunicador|apresentador|roteirista|escritor"),
    ("posdoc", "Pós-doutorado", r"p[óo]s[\s-]?doutor"),
]
STOP_CHUNK_RE = re.compile(
    r"^(?:APOIO|APOIE|PARCERIA|PATROC[ÍI]NIO|REFER[ÊE]NCIAS|OUÇA|>>|>|Só vem|GR[ÁA]TIS:|LISTA VIP|PROMO|DESCONTO|BLACK FRIDAY)",
    re.IGNORECASE,
)
SPONSOR_CHUNK_RE = re.compile(r"\b(?:ALURA|ORELO|PICPAY)\b", re.IGNORECASE)


def direct_media_url(url: str) -> str:
    clean = (url or "").strip()
    if CHTBL_PREFIX_RE.match(clean):
        stripped = CHTBL_PREFIX_RE.sub("", clean)
        if not stripped.startswith(("http://", "https://")):
            stripped = "https://" + stripped
        return stripped
    return clean


def parse_duration(raw: str | None) -> int:
    if not raw:
        return 0
    s = raw.strip()
    if s.isdigit():
        return int(s)
    parts = [int(p) for p in s.split(":") if p.isdigit()]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return 0


def plain_text(raw_html: str | None) -> str:
    text = raw_html or ""
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</(?:p|div|li)>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html_lib.unescape(text)
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    return text


def split_chunks(raw_html: str | None) -> list[str]:
    text = plain_text(raw_html)
    parts = re.split(r"\s+\*\s+|\s*\*\s*\n|\n\s*\*\s*", text)
    chunks = []
    for part in parts:
        cleaned = re.sub(r"\s+", " ", part).strip()
        if cleaned:
            chunks.append(cleaned)
    return chunks


def parse_title(title: str) -> tuple[int, str] | None:
    match = INTERVIEW_TITLE_RE.match(title or "")
    if not match:
        return None
    number = int(match.group(1))
    guest = re.sub(r"\s+", " ", match.group(2)).strip()
    return number, guest


def extract_intro(description_html: str | None) -> str:
    text = plain_text(description_html)
    text = re.sub(r"\s+", " ", text).strip()
    cut = re.search(r"\bS[óo]\s+vem\b", text, re.IGNORECASE)
    if cut:
        text = text[: cut.start()]
    return text.strip()


def extract_role(intro: str, guest: str, number: int) -> str:
    if number in ROLE_OVERRIDES:
        return ROLE_OVERRIDES[number]
    if not intro or not guest:
        return ""
    match = re.search(re.escape(guest), intro, re.IGNORECASE)
    if not match:
        first = guest.split()[0]
        match = re.search(re.escape(first), intro, re.IGNORECASE)
    if not match:
        return ""
    before = intro[: match.start()]
    best = None
    for pattern in ROLE_MARKERS_RE:
        for hit in pattern.finditer(before):
            if best is None or hit.end() > best.end():
                best = hit
    role = before[best.end() :] if best else before
    role = re.sub(r"^(?:um|uma|o|a)\s+", "", role.strip(), flags=re.IGNORECASE)
    role = re.sub(r"[,\s;:–—-]+$", "", role).strip()
    role = re.sub(r"\s+", " ", role)
    return role


def extract_bio(content_html: str | None, guest: str) -> str:
    first_name = (guest or "").strip().split()[0] if (guest or "").strip() else ""
    for chunk in split_chunks(content_html):
        if len(chunk) < 40:
            continue
        if STOP_CHUNK_RE.match(chunk):
            continue
        if SPONSOR_CHUNK_RE.search(chunk) and (
            not first_name or first_name.casefold() not in chunk.casefold()
        ):
            continue
        if "Naruhodo! é o podcast" in chunk:
            continue
        if chunk.startswith("http") or "naruhodo.b9.com.br" in chunk:
            continue
        if "Ilustríssima ouvinte" in chunk or "Ilustríssimo ouvinte" in chunk:
            continue
        # Some descriptions glue the bio right after the intro without a "*" separator.
        glued = re.search(re.escape(guest) + r"\s+[ée]\s+", chunk, re.IGNORECASE)
        if glued:
            return chunk[glued.start() :].strip()
        if "Só vem" in chunk or "chegou a vez" in chunk or "Naruhodo Entrevista" in chunk:
            continue
        return chunk
    return ""


def parse_pub_date(raw: str | None) -> tuple[str, str]:
    """Return (ISO date YYYY-MM-DD, original RFC 2822 string)."""
    if not raw:
        return "", ""
    try:
        dt = parsedate_to_datetime(raw)
        return dt.date().isoformat(), raw
    except Exception:
        return "", raw


def _load_transcript_segments(transcript_path: Path | None) -> list[dict]:
    if transcript_path is None or not transcript_path.is_file():
        return []
    try:
        payload = json.loads(transcript_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    segments = payload.get("segments")
    return segments if isinstance(segments, list) else []


def extract_spoken_bio_from_transcript(transcript_path: Path) -> str:
    """Extract the host-read guest bio from the intro window (120s-750s) of a transcript."""
    segments = _load_transcript_segments(transcript_path)
    if not segments:
        return ""
    window = [
        str(seg.get("text") or "").strip()
        for seg in segments
        if 120 <= float(seg.get("start") or 0) <= 750
    ]
    full = " ".join(part for part in window if part).strip()
    if not full:
        return ""
    start_m = SPOKEN_BIO_START_RE.search(full)
    if not start_m:
        return ""
    full = full[start_m.start() :]
    end_m = SPOKEN_BIO_END_RE.search(full)
    if end_m:
        full = full[: end_m.start()]
    return full.strip()


def build_from_feed_xml(xml_bytes: bytes, transcripts_dir: Path | None = None) -> tuple[dict, list[dict]]:
    root = ET.fromstring(xml_bytes)
    ns = {
        "itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd",
        "content": "http://purl.org/rss/1.0/modules/content/",
    }

    interviews: list[dict] = []
    catalog_rows: list[dict] = []

    for item in root.find("channel").findall("item"):
        title = (item.findtext("title") or "").strip()
        parsed = parse_title(title)
        if not parsed:
            continue
        number, guest = parsed
        if not guest:
            continue

        description_html = item.findtext("description") or ""
        content_html = item.findtext("content:encoded", namespaces=ns) or description_html
        pub_date_raw = (item.findtext("pubDate") or "").strip()
        pub_iso, pub_raw = parse_pub_date(pub_date_raw)
        enclosure_el = item.find("enclosure")
        raw_enclosure = enclosure_el.attrib.get("url", "").strip() if enclosure_el is not None else ""
        duration_raw = item.findtext("itunes:duration", namespaces=ns)
        duration_sec = parse_duration(duration_raw)
        cover_el = item.find("itunes:image", namespaces=ns)
        cover_url = cover_el.attrib.get("href", "").strip() if cover_el is not None else ""
        # Feed serves 3000x3000 artwork; the CDN also serves a lightweight 300x300 variant.
        cover_url = cover_url.replace("/3000x3000/", "/300x300/")
        guid = (item.findtext("guid") or "").strip()
        link = (item.findtext("link") or "").strip()

        file_id = f"entrevista-{number:02d}"
        intro = extract_intro(description_html)
        role = extract_role(intro, guest, number)
        bio = extract_bio(content_html, guest)
        field = FIELD_BY_NUMBER.get(number, "outros")
        transcript_path = (transcripts_dir / f"{file_id}.json") if transcripts_dir else None
        has_transcript = bool(transcript_path and transcript_path.is_file())
        transcript_segments = _load_transcript_segments(transcript_path) if has_transcript else []
        spoken_bio = (
            extract_spoken_bio_from_transcript(transcript_path)
            if (not bio and transcript_path and has_transcript)
            else ""
        )
        bio_source = "rss" if bio else ("transcript_intro" if spoken_bio else "none")
        rss_bio_text = f"{role} {bio}"
        rss_institutions = [
            name for name, pattern in INSTITUTION_PATTERNS if re.search(pattern, rss_bio_text, re.IGNORECASE)
        ]
        analysis_text = f"{role} {bio} {spoken_bio}".strip()
        institutions = [
            name for name, pattern in INSTITUTION_PATTERNS if re.search(pattern, analysis_text, re.IGNORECASE)
        ]
        if transcript_segments:
            for extra_inst in TRANSCRIPT_INSTITUTION_SUPPLEMENTS.get(number, []):
                if extra_inst not in institutions:
                    institutions.append(extra_inst)
        institutions_from_transcript = [inst for inst in institutions if inst not in rss_institutions]
        degrees = [
            key for key, _label, pattern in DEGREE_PATTERNS if re.search(pattern, analysis_text, re.IGNORECASE)
        ]

        interviews.append(
            {
                "file_id": file_id,
                "number": number,
                "kind": "interview",
                "title": title,
                "guest": guest,
                "role": role,
                "field": field,
                "field_label": FIELD_LABELS.get(field, FIELD_LABELS["outros"]),
                "institutions": institutions,
                "institutions_from_transcript": institutions_from_transcript,
                "degrees": degrees,
                "bio": bio,
                "bio_source": bio_source,
                "intro": intro,
                "pub_date": pub_iso,
                "pub_date_raw": pub_raw,
                "duration_sec": duration_sec,
                "duration_min": round(duration_sec / 60.0, 1) if duration_sec else 0.0,
                "cover_url": cover_url,
                "media_url": direct_media_url(raw_enclosure),
                "raw_enclosure_url": raw_enclosure,
                "link": link,
                "guid": guid,
                "has_transcript": has_transcript,
            }
        )
        catalog_rows.append(
            {
                "file_id": file_id,
                "number": None,
                "kind": "interview",
                "interview_number": number,
                "guest": guest,
                "title": title,
                "guid": guid,
                "pub_date": pub_date_raw,
                "enclosure": raw_enclosure,
                "duration_sec": duration_sec,
            }
        )

    interviews.sort(key=lambda row: int(row["number"]))
    catalog_rows.sort(key=lambda row: int(row["interview_number"]))

    years: dict[int, dict] = {}
    for row in interviews:
        year = int(row["pub_date"][:4]) if row["pub_date"] else 0
        bucket = years.setdefault(year, {"year": year, "count": 0, "duration_sec": 0})
        bucket["count"] += 1
        bucket["duration_sec"] += int(row["duration_sec"] or 0)

    total_duration = sum(int(row["duration_sec"] or 0) for row in interviews)
    total = len(interviews)
    transcribed = sum(1 for row in interviews if row["has_transcript"])
    field_buckets: dict[str, dict] = {}
    for row in interviews:
        key = row.get("field") or "outros"
        bucket = field_buckets.setdefault(key, {"field": key, "label": FIELD_LABELS.get(key, "Outros"), "count": 0, "duration_sec": 0})
        bucket["count"] += 1
        bucket["duration_sec"] += int(row["duration_sec"] or 0)
    institution_counts: dict[str, int] = {}
    for row in interviews:
        for name in row.get("institutions") or []:
            institution_counts[name] = institution_counts.get(name, 0) + 1
    degrees_out = []
    for key, label, _pattern in DEGREE_PATTERNS:
        count = sum(1 for row in interviews if key in (row.get("degrees") or []))
        if count:
            degrees_out.append({"key": key, "label": label, "count": count})
    summary = {
        "total": total,
        "total_duration_sec": total_duration,
        "total_hours": round(total_duration / 3600.0, 1),
        "avg_minutes": round((total_duration / 60.0) / total, 1) if total else 0.0,
        "first_date": interviews[0]["pub_date"] if interviews else "",
        "last_date": interviews[-1]["pub_date"] if interviews else "",
        "by_year": [
            {
                "year": year,
                "count": bucket["count"],
                "hours": round(bucket["duration_sec"] / 3600.0, 1),
            }
            for year, bucket in sorted(years.items())
            if year
        ],
        "by_field": [
            {
                "field": field_buckets[key]["field"],
                "label": field_buckets[key]["label"],
                "count": field_buckets[key]["count"],
                "hours": round(field_buckets[key]["duration_sec"] / 3600.0, 1),
            }
            for key in FIELD_ORDER
            if key in field_buckets
        ],
        "by_degree": degrees_out,
        "by_institution": [
            {"name": name, "count": count}
            for name, count in sorted(institution_counts.items(), key=lambda item: (-item[1], item[0]))
        ],
        "institutions_recognized": sum(1 for row in interviews if row.get("institutions")),
        "institutions_from_transcript_guests": sum(1 for row in interviews if row.get("institutions_from_transcript")),
        "bios_missing": sum(1 for row in interviews if row.get("bio_source") == "none"),
        "transcribed": transcribed,
        "transcription_status": "complete" if total and transcribed == total else ("partial" if transcribed else "pending"),
    }
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_feed": FEED_URL,
        "summary": summary,
        "interviews": interviews,
    }
    return payload, catalog_rows


def refresh_transcript_flags(payload: dict, transcripts_dir: Path) -> dict:
    """Update has_transcript flags and transcription summary without re-fetching the feed."""
    interviews = payload.get("interviews") or []
    for row in interviews:
        fid = str(row.get("file_id") or "")
        row["has_transcript"] = bool(fid and (transcripts_dir / f"{fid}.json").is_file())
    total = len(interviews)
    transcribed = sum(1 for row in interviews if row.get("has_transcript"))
    summary = payload.setdefault("summary", {})
    summary["total"] = total
    summary["transcribed"] = transcribed
    summary["transcription_status"] = (
        "complete" if total and transcribed == total else ("partial" if transcribed else "pending")
    )
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--feed-url", default=FEED_URL)
    parser.add_argument("--feed-xml", type=Path, default=None, help="Optional local RSS XML snapshot")
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--catalog-output", type=Path, default=None)
    parser.add_argument(
        "--transcripts-only",
        action="store_true",
        help="Refresh has_transcript flags in an existing interviews.json without fetching the feed",
    )
    parser.add_argument(
        "--transcripts-dir",
        type=Path,
        default=Path("data/transcripts/whisperx-large-v3-entrevistas"),
        help="Directory checked for future interview transcripts (has_transcript flag)",
    )
    args = parser.parse_args()

    output = args.output or (args.data_dir / "interviews.json")
    catalog_output = args.catalog_output or (args.data_dir / "catalog_interviews.json")

    if args.transcripts_only:
        if not output.is_file():
            parser.error(f"--transcripts-only requires an existing {output}")
        payload = json.loads(output.read_text(encoding="utf-8"))
        refresh_transcript_flags(payload, args.transcripts_dir)
        output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        summary = payload["summary"]
        print(
            f"Transcript flags refreshed: {summary['transcribed']}/{summary['total']} "
            f"({summary['transcription_status']})"
        )
        print(f"  -> {output}")
        return 0

    if args.feed_xml is not None:
        xml_bytes = args.feed_xml.read_bytes()
    else:
        req = urllib.request.Request(args.feed_url, headers={"User-Agent": "naruhodo-interviews/1.0"})
        xml_bytes = urllib.request.urlopen(req, timeout=60).read()

    payload, catalog_rows = build_from_feed_xml(xml_bytes, transcripts_dir=args.transcripts_dir)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    catalog_output.write_text(json.dumps(catalog_rows, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = payload["summary"]
    print(
        f"Interviews: {summary['total']} episodes, {summary['total_hours']}h "
        f"({summary['first_date']} → {summary['last_date']}), "
        f"transcribed {summary['transcribed']}/{summary['total']} ({summary['transcription_status']})"
    )
    print(f"  -> {output}")
    print(f"  -> {catalog_output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
