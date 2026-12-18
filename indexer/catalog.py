"""Catalog reconciliation for Naruhodo recordings against the citation graph nodes.csv."""

from __future__ import annotations

import csv
from dataclasses import dataclass
import json
from pathlib import Path
import re
import unicodedata


INTERVIEW_PATTERN = re.compile(r"\bentrevista\b", re.IGNORECASE)
EPISODE_NUM_PATTERN = re.compile(r"^Naruhodo\s*#?(\d+)\b", re.IGNORECASE)
CHTBL_PREFIX_RE = re.compile(r"^https?://chtbl\.com/track/[^/]+/", re.IGNORECASE)


def direct_media_url(url: str) -> str:
    """Strip Chartable tracking redirect prefix so adblockers don't block audio playback."""
    clean = (url or "").strip()
    if CHTBL_PREFIX_RE.match(clean):
        stripped = CHTBL_PREFIX_RE.sub("", clean)
        if not stripped.startswith(("http://", "https://")):
            stripped = "https://" + stripped
        return stripped
    return clean
PART_SUFFIX_PATTERN = re.compile(
    r"\s*[-–—:]?\s*parte\s+(\d+)(?:\s+de\s+\d+)?\s*$",
    re.IGNORECASE,
)


def normalize_title(text: str) -> str:
    text = re.sub(r"^Naruhodo\s*#\d+\s*[-–—:]?\s*", "", text.strip(), flags=re.IGNORECASE)
    text = PART_SUFFIX_PATTERN.sub("", text)
    decomposed = unicodedata.normalize("NFD", text.casefold())
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", stripped))


def is_interview_title(title: str) -> bool:
    return bool(INTERVIEW_PATTERN.search(title or ""))


def parse_part_number(title: str) -> int | None:
    m = PART_SUFFIX_PATTERN.search(title or "")
    return int(m.group(1)) if m else None


@dataclass(frozen=True)
class GraphNode:
    node_id: int
    title: str
    normalized_title: str
    youtube_url: str
    youtube_url_part2: str


@dataclass(frozen=True)
class CatalogRecording:
    guid: str
    episode_number: int | None
    title: str
    graph_node_id: int | None
    pub_date: str
    show_note_url: str
    media_url: str
    notes_html: str


def load_graph_nodes(nodes_csv: Path) -> tuple[dict[int, GraphNode], dict[str, int]]:
    by_id: dict[int, GraphNode] = {}
    by_norm_title: dict[str, int] = {}
    with nodes_csv.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh, delimiter=";"):
            raw_num = (row.get("numero") or "").strip()
            if not raw_num.isdigit():
                continue
            node_id = int(raw_num)
            title = (row.get("titulo") or "").strip()
            norm = normalize_title(title)
            node = GraphNode(
                node_id=node_id,
                title=title,
                normalized_title=norm,
                youtube_url=(row.get("youtube_url") or "").strip(),
                youtube_url_part2=(row.get("youtube_url_parte_2") or "").strip(),
            )
            by_id[node_id] = node
            if norm and norm not in by_norm_title:
                by_norm_title[norm] = node_id
    return by_id, by_norm_title


def resolve_graph_node_id(
    episode_number: int | None,
    title: str,
    nodes_by_id: dict[int, GraphNode],
    nodes_by_norm_title: dict[str, int],
) -> int | None:
    if episode_number is not None and episode_number in nodes_by_id:
        return episode_number

    # Multipart follow-ups (e.g. #160 "A ciência consegue explicar tudo? - Parte 2 de 2")
    # share the graph node of Part 1 (#159) in Patrick Natan's citation graph.
    norm = normalize_title(title)
    if norm and norm in nodes_by_norm_title:
        return nodes_by_norm_title[norm]

    part = parse_part_number(title)
    if part and part > 1 and episode_number is not None:
        candidate = episode_number - (part - 1)
        if candidate in nodes_by_id:
            node = nodes_by_id[candidate]
            if node.youtube_url_part2 or node.normalized_title == norm:
                return candidate
    return None


def reconcile_catalog(
    catalog_rows: list[dict],
    nodes_csv: Path,
    rss_notes_by_guid: dict[str, dict] | None = None,
) -> list[CatalogRecording]:
    nodes_by_id, nodes_by_norm_title = load_graph_nodes(nodes_csv)
    notes_map = rss_notes_by_guid or {}
    recordings: list[CatalogRecording] = []
    seen_guids: set[str] = set()

    for row in catalog_rows:
        guid = str(row.get("guid") or "").strip()
        title = str(row.get("title") or "").strip()
        if not guid or guid in seen_guids:
            continue
        if is_interview_title(title):
            continue

        ep_num = row.get("number")
        if ep_num is None:
            m = EPISODE_NUM_PATTERN.match(title)
            ep_num = int(m.group(1)) if m else None
        else:
            ep_num = int(ep_num)

        note_info = notes_map.get(guid, {})
        rss_title = str(note_info.get("rss_title") or "").strip()
        if rss_title and is_interview_title(rss_title):
            continue

        graph_node_id = resolve_graph_node_id(ep_num, title, nodes_by_id, nodes_by_norm_title)
        notes_html = str(note_info.get("content_encoded_html") or note_info.get("description_html") or "")
        show_note_url = str(note_info.get("link") or row.get("show_note_url") or "").strip()
        if not show_note_url or show_note_url.rstrip("/") == "http://naruhodo.b9.com.br":
            # Prefer a specific episode URL when available in notes or keep publisher feed URL
            show_note_url = show_note_url or "https://feeds.simplecast.com/hwQVm5gy"

        recordings.append(
            CatalogRecording(
                guid=guid,
                episode_number=ep_num,
                title=title,
                graph_node_id=graph_node_id,
                pub_date=str(note_info.get("pub_date") or row.get("pub_date") or "").strip(),
                show_note_url=show_note_url,
                media_url=direct_media_url(str(row.get("enclosure") or note_info.get("rss_enclosure") or "").strip()),
                notes_html=notes_html,
            )
        )
        seen_guids.add(guid)

    return recordings


def load_pilot_catalog(
    catalog_json: Path,
    nodes_csv: Path,
    rss_notes_json: Path | None = None,
) -> list[CatalogRecording]:
    catalog_rows = json.loads(catalog_json.read_text(encoding="utf-8"))
    notes_by_guid: dict[str, dict] = {}
    if rss_notes_json and rss_notes_json.is_file():
        for item in json.loads(rss_notes_json.read_text(encoding="utf-8")):
            notes_by_guid[item["guid"]] = item
    return reconcile_catalog(catalog_rows, nodes_csv, notes_by_guid)
