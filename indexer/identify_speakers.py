#!/usr/bin/env python3
"""Identify WhisperX speaker labels (SPEAKER_00/01/02...) -> Altay de Souza / Ken Fujioka / Outro.

Combines intro/outro lexical cues, direct host address ("Altay"/"Ken", "ilustríssimo ouvinte"),
and monologue/turn-length statistics across all available WhisperX transcripts.
Writes data/speaker_map.json strictly matching docs/CONTRACTS.md.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Any


ALTAY_NAME = "Altay de Souza"
KEN_NAME = "Ken Fujioka"
OTHER_NAME = "Outro"

# Patterns for lexical speaker cues
SELF_INTRO_ALTAY_RE = re.compile(r"\b(?:eu\s+sou(?:\s+o)?|meu\s+nome\s+[eé]|aqui\s+[eé]\s+o)\s+alt[aá][iy]\b", re.IGNORECASE)
SELF_INTRO_KEN_RE = re.compile(r"\b(?:eu\s+sou(?:\s+o)?|meu\s+nome\s+[eé]|aqui\s+[eé]\s+o)\s+ken\b", re.IGNORECASE)
ALTAY_MENTION_RE = re.compile(r"\balt[aá][iy](?:r)?\b", re.IGNORECASE)
KEN_MENTION_RE = re.compile(r"\bken\b", re.IGNORECASE)
ILUSTRISSIMO_RE = re.compile(r"\bilustr[ií]ssim[oa]s?\b", re.IGNORECASE)
HOST_SCRIPT_RE = re.compile(
    r"\b(?:"
    r"bem[- ]vind[oa]s?\s+ao\s+naruhodo|"
    r"e\s+hoje\s+[eé]\s+dia\s+de\s+qu[eê]|"
    r"recados\s+da\s+par[oó]quia|"
    r"mande\s+nome\s+completo|"
    r"a\s+pergunta\s+de\s+hoje|"
    r"pergunta\s+de\s+hoje\s+veio|"
    r"e\s+por\s+hoje\s+[eé]\s+isso|"
    r"podcast[@.]naruhodo\.com\.br|"
    r"querid[oa]\s+ouvinte|"
    r"at[eé]\s+o\s+pr[oó]ximo\s+naruhodo"
    r")\b",
    re.IGNORECASE,
)
OUTRO_KEN_RE = re.compile(
    r"\b(?:mande\s+nome\s+completo|podcast[@.]naruhodo\.com\.br|e\s+por\s+hoje\s+[eé]\s+isso|at[eé]\s+o\s+pr[oó]ximo\s+naruhodo)\b",
    re.IGNORECASE,
)
ALTAY_INTRO_JINGLE_RE = re.compile(r"\balt[aá][iy]\s+de\s+souza\b", re.IGNORECASE)
GUEST_INTERVIEW_RE = re.compile(
    r"\b(?:a\s+conversa\s+de\s+hoje\s+[eé]\s+com|vamos\s+conversar\s+com|muito\s+prazer\s+em\s+te\s+receber|"
    r"acompanhar\s+ent[aã]o\s+a\s+conversa|neste\s+epis[oó]dio\s+especial\s+do\s+naruhodo)\b",
    re.IGNORECASE,
)


@dataclass
class SpeakerStats:
    speaker_id: str
    duration_sec: float = 0.0
    segment_count: int = 0
    turns: int = 0
    max_turn_sec: float = 0.0
    long_turns: int = 0  # contiguous turns >= 30s
    says_altay: int = 0
    says_ken: int = 0
    says_ilustrissimo: int = 0
    host_script_hits: int = 0
    outro_ken_hits: int = 0

    @property
    def avg_turn_sec(self) -> float:
        return self.duration_sec / self.turns if self.turns > 0 else 0.0


def compute_speaker_stats(segments: list[dict[str, Any]], duration_sec: float = 0.0) -> tuple[dict[str, SpeakerStats], dict[str, Any]]:
    """Aggregate per-speaker turn-length and lexical cue statistics."""
    stats: dict[str, SpeakerStats] = {}
    if not segments:
        return stats, {"has_altay_jingle": False, "has_guest_cue": False, "total_duration": 0.0}

    inferred_dur = duration_sec or max((float(s.get("end") or 0.0) for s in segments), default=0.0)
    has_altay_jingle = False
    has_guest_cue = False

    prev_spk: str | None = None
    cur_turn_dur = 0.0

    for seg in segments:
        start = float(seg.get("start") or 0.0)
        end = float(seg.get("end") or start)
        dur = max(0.0, end - start)
        text = str(seg.get("text") or "").strip()

        if start < 60.0 and ALTAY_INTRO_JINGLE_RE.search(text):
            has_altay_jingle = True
        if start < 240.0 and GUEST_INTERVIEW_RE.search(text):
            has_guest_cue = True

        spk = seg.get("speaker")
        if not spk:
            continue
        spk_id = str(spk)
        st = stats.setdefault(spk_id, SpeakerStats(speaker_id=spk_id))
        st.duration_sec += dur
        st.segment_count += 1

        if spk_id != prev_spk:
            if prev_spk is not None:
                prev_st = stats[prev_spk]
                if cur_turn_dur > prev_st.max_turn_sec:
                    prev_st.max_turn_sec = cur_turn_dur
                if cur_turn_dur >= 30.0:
                    prev_st.long_turns += 1
            st.turns += 1
            cur_turn_dur = dur
            prev_spk = spk_id
        else:
            cur_turn_dur += dur

        if not text:
            continue

        # Skip the pre-recorded 0-25s jingle for name-mention cues because WhisperX often merges
        # "Eu sou Ken Fujioka. Eu sou Altay de Souza." under a single speaker label.
        if start >= 25.0:
            if ALTAY_MENTION_RE.search(text) and not SELF_INTRO_ALTAY_RE.search(text):
                st.says_altay += 1
            if KEN_MENTION_RE.search(text) and not SELF_INTRO_KEN_RE.search(text):
                st.says_ken += 1

        if ILUSTRISSIMO_RE.search(text):
            st.says_ilustrissimo += 1

        if start < 210.0 or (inferred_dur > 0 and start > inferred_dur - 210.0):
            if HOST_SCRIPT_RE.search(text):
                st.host_script_hits += 1
        if inferred_dur > 0 and start > inferred_dur - 120.0:
            if OUTRO_KEN_RE.search(text):
                st.outro_ken_hits += 1

    if prev_spk is not None:
        prev_st = stats[prev_spk]
        if cur_turn_dur > prev_st.max_turn_sec:
            prev_st.max_turn_sec = cur_turn_dur
        if cur_turn_dur >= 30.0:
            prev_st.long_turns += 1

    total_dur = sum(st.duration_sec for st in stats.values())
    meta = {
        "has_altay_jingle": has_altay_jingle,
        "has_guest_cue": has_guest_cue,
        "total_duration": total_dur,
    }
    return stats, meta


def _ken_lexical_score(st: SpeakerStats) -> float:
    return (
        3.5 * min(st.says_ilustrissimo, 3)
        + 2.5 * min(st.says_altay, 6)
        + 1.5 * min(st.host_script_hits, 4)
        + 2.0 * min(st.outro_ken_hits, 2)
    )


def _altay_lexical_score(st: SpeakerStats) -> float:
    return 2.5 * min(st.says_ken, 6)


def identify_episode_speakers(
    file_id: str,
    segments: list[dict[str, Any]],
    duration_sec: float = 0.0,
    kind: str = "regular",
    title: str = "",
) -> dict[str, Any]:
    """Infer SPEAKER_XX -> host/other mapping with confidence and needs_review flag."""
    stats, meta = compute_speaker_stats(segments, duration_sec=duration_sec)
    if not stats:
        return {
            "file_id": file_id,
            "mapping": {},
            "confidence": 0.0,
            "method": "no_speakers",
            "needs_review": True,
        }

    ranked = sorted(stats.values(), key=lambda s: s.duration_sec, reverse=True)
    total_dur = max(meta["total_duration"], 1e-6)
    mapping: dict[str, str] = {s.speaker_id: OTHER_NAME for s in ranked}

    # Special case: Extra / guest-interview episode where Altay is not present
    total_says_altay = sum(s.says_altay for s in ranked)
    is_extra_guest = (
        kind == "extra"
        and not meta["has_altay_jingle"]
        and total_says_altay == 0
    )
    if is_extra_guest:
        ken_candidates = sorted(
            ranked,
            key=lambda s: (
                _ken_lexical_score(s) + (2.0 if any(o.says_ken > 0 for o in ranked if o.speaker_id != s.speaker_id) and s.says_ken == 0 else 0.0),
                -s.avg_turn_sec,
            ),
            reverse=True,
        )
        best_ken = ken_candidates[0]
        others_call_ken = sum(o.says_ken for o in ranked if o.speaker_id != best_ken.speaker_id)
        ken_score = _ken_lexical_score(best_ken) + 2.0 * min(others_call_ken, 3)
        if ken_score >= 3.0 and best_ken.duration_sec / total_dur >= 0.05:
            mapping[best_ken.speaker_id] = KEN_NAME
            conf = round(min(0.92, 0.72 + 0.03 * ken_score), 3)
            return {
                "file_id": file_id,
                "mapping": mapping,
                "confidence": conf,
                "method": "extra_host_and_guests",
                "needs_review": conf < 0.80,
            }
        return {
            "file_id": file_id,
            "mapping": mapping,
            "confidence": 0.45,
            "method": "extra_unidentified_speakers",
            "needs_review": True,
        }

    # Single-speaker collapsed diarization
    if len(ranked) == 1:
        only = ranked[0]
        mapping[only.speaker_id] = ALTAY_NAME if _altay_lexical_score(only) >= _ken_lexical_score(only) else KEN_NAME
        return {
            "file_id": file_id,
            "mapping": mapping,
            "confidence": 0.35,
            "method": "single_speaker_collapsed",
            "needs_review": True,
        }

    # Pick the two primary host candidates (consider top 3 by duration in case SPEAKER_02 is a host
    # or a tiny clip/jingle speaker ranked #2 in a very short episode)
    pool = [s for s in ranked[:4] if s.duration_sec / total_dur >= 0.03]
    if len(pool) < 2:
        pool = ranked[:2]

    # Evaluate every ordered pair (altay_cand, ken_cand) from the candidate pool
    best_pair: tuple[SpeakerStats, SpeakerStats] | None = None
    best_total_score = -1e9
    best_breakdown: tuple[float, float, float] = (0.0, 0.0, 0.0)
    second_total_score = -1e9

    for a in pool:
        for k in pool:
            if a.speaker_id == k.speaker_id:
                continue
            # Lexical score: Ken cues on k + Altay cues on a - inverted cues
            lex_score = (
                (_ken_lexical_score(k) - _ken_lexical_score(a))
                + (_altay_lexical_score(a) - _altay_lexical_score(k))
            )
            # Monologue & turn-length score: Altay speaks longer share, longer average turns, longer max turn
            dur_ratio = (a.duration_sec - k.duration_sec) / max(a.duration_sec + k.duration_sec, 1.0)
            avg_ratio = (a.avg_turn_sec - k.avg_turn_sec) / max(a.avg_turn_sec + k.avg_turn_sec, 1.0)
            max_ratio = (a.max_turn_sec - k.max_turn_sec) / max(a.max_turn_sec + k.max_turn_sec, 1.0)
            stat_score = 4.0 * dur_ratio + 3.0 * avg_ratio + 1.5 * max_ratio
            # Coverage preference: prefer the two dominant speakers over tiny <5% clips
            cov_bonus = 3.0 * ((a.duration_sec + k.duration_sec) / total_dur)

            total = lex_score + stat_score + cov_bonus
            if total > best_total_score:
                second_total_score = best_total_score
                best_total_score = total
                best_pair = (a, k)
                best_breakdown = (lex_score, stat_score, cov_bonus)
            elif total > second_total_score:
                second_total_score = total

    assert best_pair is not None
    altay_spk, ken_spk = best_pair
    lex_score, stat_score, _ = best_breakdown
    pair_coverage = (altay_spk.duration_sec + ken_spk.duration_sec) / total_dur

    mapping[altay_spk.speaker_id] = ALTAY_NAME
    mapping[ken_spk.speaker_id] = KEN_NAME

    # Detect potential diarization collapse (e.g. one speaker has >90% airtime AND strong Ken cues)
    collapsed_diarization = (
        altay_spk.duration_sec / total_dur > 0.88
        and ken_spk.duration_sec / total_dur < 0.08
        and (altay_spk.says_altay >= 2 or altay_spk.says_ilustrissimo >= 1)
    )

    # Determine method, confidence, and needs_review
    if collapsed_diarization:
        method = "diarization_merged_suspected"
        confidence = 0.55
        needs_review = True
    elif lex_score >= 3.0 and stat_score > 0.0:
        method = "intro_and_turn_stats"
        margin = max(0.0, best_total_score - second_total_score)
        confidence = min(0.99, 0.84 + 0.012 * min(lex_score, 10.0) + 0.01 * min(margin, 5.0))
        if pair_coverage < 0.80:
            confidence = min(confidence, 0.78)
        needs_review = confidence < 0.80
    elif lex_score >= 4.0 and stat_score <= 0.0:
        # Lexical cues strongly identify hosts even though Ken spoke longer (e.g. special/challenge ep)
        method = "lexical_cues_dominant"
        confidence = min(0.88, 0.72 + 0.015 * min(lex_score, 10.0))
        # Flag review if Altay candidate has heavy Ken cues or diarization looks odd
        conflict = _ken_lexical_score(altay_spk) >= 5.0
        if conflict:
            confidence = min(confidence, 0.65)
        needs_review = conflict or confidence < 0.75
    elif lex_score > 0.0 and stat_score > 0.5:
        method = "intro_and_turn_stats"
        confidence = min(0.90, 0.76 + 0.03 * lex_score + 0.02 * min(stat_score, 5.0))
        needs_review = confidence < 0.75
    elif stat_score >= 2.0 and lex_score >= -1.0:
        method = "turn_stats_only"
        confidence = min(0.76, 0.62 + 0.025 * min(stat_score, 5.0))
        needs_review = confidence < 0.75
    else:
        method = "ambiguous_fallback"
        confidence = 0.50
        needs_review = True

    return {
        "file_id": file_id,
        "mapping": mapping,
        "confidence": round(confidence, 3),
        "method": method,
        "needs_review": bool(needs_review),
    }


def build_speaker_map(
    catalog_path: Path,
    transcripts_dir: Path,
    high_confidence_threshold: float = 0.80,
) -> dict[str, Any]:
    """Run speaker identification over all available transcripts in catalog_full.json."""
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    episodes: dict[str, dict[str, Any]] = {}

    for row in catalog:
        file_id = str(row["file_id"])
        tr_path = transcripts_dir / f"{file_id}.json"
        if not tr_path.is_file():
            continue
        data = json.loads(tr_path.read_text(encoding="utf-8"))
        segments = data.get("segments")
        if not isinstance(segments, list):
            continue
        duration = float(data.get("duration") or row.get("duration_sec") or 0.0)
        result = identify_episode_speakers(
            file_id=file_id,
            segments=segments,
            duration_sec=duration,
            kind=str(row.get("kind") or "regular"),
            title=str(row.get("title") or ""),
        )
        episodes[file_id] = result

    total = len(episodes)
    needs_review_count = sum(1 for ep in episodes.values() if ep["needs_review"])
    high_conf_count = sum(
        1
        for ep in episodes.values()
        if not ep["needs_review"] and ep["confidence"] >= high_confidence_threshold
    )

    return {
        "episodes": episodes,
        "summary": {
            "total": total,
            "high_confidence": high_conf_count,
            "needs_review": needs_review_count,
        },
    }


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    result = build_speaker_map(
        catalog_path=root / "data/catalog_full.json",
        transcripts_dir=root / "data/transcripts/whisperx-large-v3",
    )
    out_path = root / "data/speaker_map.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = result["summary"]
    print(f"=== SPEAKER MAP ({summary['total']} transcripts) ===")
    print(json.dumps(summary, indent=2))
    flagged = [ep for ep in result["episodes"].values() if ep["needs_review"]]
    if flagged:
        print(f"\n--- Flagged needs_review ({len(flagged)}) ---")
        for ep in flagged[:25]:
            print(f"  {ep['file_id']:>8s}: conf={ep['confidence']:.3f} method={ep['method']} mapping={ep['mapping']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
