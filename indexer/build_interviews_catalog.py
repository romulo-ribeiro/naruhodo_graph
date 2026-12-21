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
    ("USP", r"\bUSP\b|Universidade de S[ãa]o Paulo"),
    ("UNIFESP", r"\bUNIFESP\b|Universidade Federal de S[ãa]o Paulo"),
    ("UNESP", r"\bUNESP\b|Universidade Estadual Paulista"),
    ("UFRJ", r"\bUFRJ\b|Universidade Federal do Rio de Janeiro"),
    ("UNICAMP", r"\bUNICAMP\b|Unicamp|Universidade Estadual de Campinas"),
    ("UFMG", r"\bUFMG\b|Universidade Federal de Minas Gerais"),
    ("UFABC", r"\bUFABC\b|Universidade Federal do ABC"),
    ("FGV", r"\bFGV\b|Funda[çc][ãa]o Getulio Vargas"),
    ("UFSCar", r"\bUFSCar\b|Universidade Federal de S[ãa]o Carlos"),
    ("UFPE", r"\bUFPE\b|Universidade Federal de Pernambuco"),
    ("UFRGS", r"\bUFRGS\b|Universidade Federal do Rio Grande do Sul"),
    ("ITA", r"\bITA\b|Instituto Tecnol[óo]gico da Aeron[áa]utica"),
    ("UEL", r"\bUEL\b|Universidade Estadual de Londrina"),
    ("UFSC", r"\bUFSC\b|Universidade Federal de Santa Catarina"),
    ("UFC", r"\bUFC\b|Universidade Federal do Cear[áa]"),
    ("UPE", r"\bUPE\b|Universidade de Pernambuco"),
    ("UnB", r"\bUnB\b|Universidade de Bras[íi]lia"),
    ("UFPR", r"\bUFPR\b|Universidade Federal do Paran[áa]"),
    ("UFBA", r"\bUFBA\b|Universidade Federal da Bahia"),
    ("UFPA", r"\bUFPA\b|Universidade Federal do Par[áa]"),
]

# Degree/role signals in roles/bios (not mutually exclusive; 7 bios lack detail).
DEGREE_PATTERNS = [
    ("doutorado", "Doutorado / doutoranda", r"doutor"),
    ("mestrado", "Mestrado / mestranda", r"mestr"),
    ("professor", "Professor(a)", r"professor"),
    ("comunicacao", "Divulgação & comunicação", r"divulga|criador[ea]?\s+de\s+conte|youtuber|comunicador|apresentador|roteirista|escritor"),
    ("posdoc", "Pós-doutorado", r"p[óo]s[\s-]?doutor"),
]
STOP_CHUNK_RE = re.compile(
    r"^(?:APOIO|APOIE|PARCERIA|PATROC[ÍI]NIO|REFER[ÊE]NCIAS|OUÇA|>>|>|Só vem)",
    re.IGNORECASE,
)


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
    for chunk in split_chunks(content_html):
        if len(chunk) < 40:
            continue
        if STOP_CHUNK_RE.match(chunk):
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
        bio_text = f"{role} {bio}"
        institutions = [
            name for name, pattern in INSTITUTION_PATTERNS if re.search(pattern, bio_text, re.IGNORECASE)
        ]
        degrees = [
            key for key, _label, pattern in DEGREE_PATTERNS if re.search(pattern, bio_text, re.IGNORECASE)
        ]
        transcript_path = (transcripts_dir / f"{file_id}.json") if transcripts_dir else None
        has_transcript = bool(transcript_path and transcript_path.is_file())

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
                "degrees": degrees,
                "bio": bio,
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
    for key, label, pattern in DEGREE_PATTERNS:
        count = sum(
            1 for row in interviews if re.search(pattern, f"{row.get('role', '')} {row.get('bio', '')}", re.IGNORECASE)
        )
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
        "bios_missing": sum(1 for row in interviews if not row.get("bio")),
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
