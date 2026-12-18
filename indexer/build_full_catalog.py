#!/usr/bin/env python3
"""Build the complete non-interview, non-replay Naruhodo RSS catalog (regular #1-#481 + extras)."""

from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import urllib.request
import xml.etree.ElementTree as ET


FEED_URL = "https://feeds.simplecast.com/hwQVm5gy"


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


def main() -> int:
    root_dir = Path(__file__).resolve().parent.parent
    data_dir = root_dir / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    req = urllib.request.Request(FEED_URL, headers={"User-Agent": "naruhodo-catalog/1.0"})
    xml_bytes = urllib.request.urlopen(req, timeout=60).read()
    root = ET.fromstring(xml_bytes)
    ns = {
        "itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd",
        "content": "http://purl.org/rss/1.0/modules/content/",
    }

    regular: list[dict] = []
    extras: list[dict] = []
    excluded_interviews = 0
    excluded_replays = 0

    for item in root.find("channel").findall("item"):
        title = (item.findtext("title") or "").strip()
        guid = (item.findtext("guid") or "").strip()
        pub_date = (item.findtext("pubDate") or "").strip()
        link = (item.findtext("link") or "").strip()
        enc = item.find("enclosure")
        enclosure = enc.attrib.get("url", "").strip() if enc is not None else ""
        dur = parse_duration(item.findtext("itunes:duration", namespaces=ns))
        desc = item.findtext("description") or ""
        encoded = item.findtext("content:encoded", namespaces=ns) or ""
        low = title.casefold()

        if "entrevista" in low:
            excluded_interviews += 1
            continue
        if re.search(r"\b(?:replay|repost|reprise)\b", low):
            excluded_replays += 1
            continue
        if not enclosure or not guid:
            continue

        m = re.match(r"^Naruhodo\s*#?(\d+)\b", title, re.IGNORECASE)
        if m:
            num = int(m.group(1))
            regular.append({
                "file_id": str(num),
                "number": num,
                "kind": "regular",
                "title": title,
                "guid": guid,
                "pub_date": pub_date,
                "link": link,
                "enclosure": enclosure,
                "duration_sec": dur,
                "description_html": desc,
                "content_encoded_html": encoded,
            })
        elif title == "Por que nos coçamos?" and "30 Nov 2026" in pub_date:
            # Published without the "Naruhodo #480 - " prefix between #479 and #481
            regular.append({
                "file_id": "480",
                "number": 480,
                "kind": "regular",
                "title": f"Naruhodo #480 - {title}",
                "rss_title": title,
                "guid": guid,
                "pub_date": pub_date,
                "link": link,
                "enclosure": enclosure,
                "duration_sec": dur,
                "description_html": desc,
                "content_encoded_html": encoded,
            })
        else:
            extras.append({
                "number": None,
                "kind": "extra",
                "title": title,
                "guid": guid,
                "pub_date": pub_date,
                "link": link,
                "enclosure": enclosure,
                "duration_sec": dur,
                "description_html": desc,
                "content_encoded_html": encoded,
            })

    regular.sort(key=lambda r: r["number"])
    # Verify no duplicate episode numbers
    nums = [r["number"] for r in regular]
    assert len(nums) == len(set(nums)), f"Duplicate episode numbers found!"

    # Order extras chronologically (oldest first) and assign stable extra-01..extra-NN file_ids
    extras.reverse()
    for idx, ex in enumerate(extras, 1):
        ex["file_id"] = f"extra-{idx:02d}"

    all_entries = regular + extras

    # Separate lightweight catalog (for Colab upload) from full HTML notes (for local indexer)
    catalog_light = [
        {
            "file_id": r["file_id"],
            "number": r["number"],
            "kind": r["kind"],
            "title": r["title"],
            "guid": r["guid"],
            "pub_date": r["pub_date"],
            "enclosure": r["enclosure"],
            "duration_sec": r["duration_sec"],
        }
        for r in all_entries
    ]
    notes_full = [
        {
            "file_id": r["file_id"],
            "number": r["number"],
            "kind": r["kind"],
            "title": r["title"],
            "rss_title": r.get("rss_title", r["title"]),
            "guid": r["guid"],
            "pub_date": r["pub_date"],
            "link": r["link"],
            "rss_enclosure": r["enclosure"],
            "duration_sec": r["duration_sec"],
            "description_html": r["description_html"],
            "content_encoded_html": r["content_encoded_html"],
        }
        for r in all_entries
    ]

    (data_dir / "catalog_full.json").write_text(json.dumps(catalog_light, ensure_ascii=False, indent=2), encoding="utf-8")
    (data_dir / "rss_full_notes.json").write_text(json.dumps(notes_full, ensure_ascii=False, indent=2), encoding="utf-8")

    # Seed canonical transcripts directory with already-completed pilot WhisperX JSONs
    tr_dir = data_dir / "transcripts" / "whisperx-large-v3"
    tr_dir.mkdir(parents=True, exist_ok=True)
    pilot_dir = root_dir / "pilot" / "naruhodo-whisperx-large-v3"
    seeded = 0
    if pilot_dir.is_dir():
        for src in sorted(pilot_dir.glob("*.json")):
            if src.name == "manifest.json":
                continue
            dst = tr_dir / src.name
            if not dst.exists():
                shutil.copy2(src, dst)
                seeded += 1

    already_done = sum(1 for r in catalog_light if (tr_dir / f"{r['file_id']}.json").is_file())
    rem = [r for r in catalog_light if not (tr_dir / f"{r['file_id']}.json").is_file()]
    print(f"Catalog written: {len(regular)} regular + {len(extras)} extras = {len(catalog_light)} total")
    print(f"Excluded: {excluded_interviews} interviews, {excluded_replays} replays/reposts")
    print(f"Seeded {seeded} pilot JSONs -> {already_done} already done, {len(rem)} remaining ({sum(r['duration_sec'] for r in rem)/3600:.1f}h)")
    for ex in extras:
        print(f"  {ex['file_id']}: [{ex['duration_sec']/60:.1f}m] {ex['title']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
