"""Chunk WhisperX transcript segments into searchable 60-110s passages with exact offsets."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from indexer.boilerplate import BOILERPLATE_PATTERNS, is_boilerplate_passage


@dataclass(frozen=True)
class PassageChunk:
    index: int
    start_sec: float
    end_sec: float
    display_text: str
    speaker: str | None
    is_boilerplate: bool
    segment_count: int


def dominant_speaker(segments: list[dict]) -> str | None:
    counts: Counter[str] = Counter()
    for seg in segments:
        spk = seg.get("speaker")
        if spk:
            dur = max(0.1, float(seg.get("end", 0)) - float(seg.get("start", 0)))
            counts[str(spk)] += dur
    if not counts:
        return None
    top = [spk for spk, _ in counts.most_common(2)]
    return top[0] if len(top) == 1 else " / ".join(top)


def build_passages(
    segments: list[dict],
    duration_sec: float = 0.0,
    target_min_sec: float = 65.0,
    target_max_sec: float = 110.0,
    overlap_segments: int = 1,
) -> list[PassageChunk]:
    clean_segs = [
        s for s in segments
        if str(s.get("text", "")).strip() and s.get("start") is not None and s.get("end") is not None
    ]
    if not clean_segs:
        return []

    chunks: list[PassageChunk] = []
    n = len(clean_segs)
    i = 0
    chunk_idx = 0

    while i < n:
        start_sec = float(clean_segs[i]["start"])
        bucket = [clean_segs[i]]
        j = i + 1

        while j < n:
            seg = clean_segs[j]
            span = float(seg["end"]) - start_sec
            if span > target_max_sec and len(bucket) >= 2:
                break
            bucket.append(seg)
            j += 1
            if span >= target_min_sec:
                # Prefer breaking at a sentence ending or speaker change once >= target_min_sec
                txt = str(seg.get("text", "")).strip()
                next_spk = clean_segs[j].get("speaker") if j < n else None
                if txt.endswith((".", "?", "!")) or (next_spk and next_spk != seg.get("speaker")):
                    break

        end_sec = float(bucket[-1]["end"])
        text = " ".join(str(s["text"]).strip() for s in bucket).strip()
        chunks.append(
            PassageChunk(
                index=chunk_idx,
                start_sec=round(start_sec, 3),
                end_sec=round(end_sec, 3),
                display_text=text,
                speaker=dominant_speaker(bucket),
                is_boilerplate=is_boilerplate_passage(text, start_sec, duration_sec),
                segment_count=len(bucket),
            )
        )
        chunk_idx += 1

        if j >= n:
            break
        # Advance with 1-segment overlap (guaranteeing forward progress)
        next_i = max(i + 1, j - overlap_segments)
        i = next_i

    return chunks
