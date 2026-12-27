"""Compute speaker dynamics, speaking rate (WPM), 40-bin rhythm strips, and catchphrases."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re

from indexer.boilerplate import is_boilerplate_passage
from indexer.catalog import direct_media_url
from indexer.concept_lifelines import (
    build_verbatim_excerpt,
    is_asr_hallucination,
    load_speaker_map,
    parse_pub_year,
    strip_accents,
)


DEFAULT_RHYTHM_BINS = 40
DEFAULT_CATCHPHRASE_DEDUP_SEC = 15.0
MAX_CATCHPHRASE_SAMPLES = 24


# Heuristic linguistic cues when data/speaker_map.json is not yet available
KEN_STRONG_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bbem[\s-]+vind[oa]s?\s+ao\s+naruhodo\b"),
    re.compile(r"\bilustrissim[oa]s?\s+ouvinte\w*\b"),
    re.compile(r"\brecados\s+da\s+paroquia\b"),
    re.compile(r"\bquem\s+faz\s+a\s+pauta\s+e\s+voce\b"),
    re.compile(r"\bo\s+altay\s+e\s+eu\b|\beu\s+e\s+o\s+altay\b|\buma\s+pra\s+altay\s+e\s+uma\s+pra\s+mim\b"),
    re.compile(r"\bnaruhodo\s+ilustrad\w*\b"),
    re.compile(r"\bnaruhodo@b9\b|\bmande\s+seu\s+e[\s-]*mail\b"),
)
ALTAY_STRONG_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bpublico\s+leigo\b"),
    re.compile(r"\bcausa\s+(?:material|formal|eficiente|final)\b"),
    re.compile(r"\bvamos\s+deixar\s+na\s+descricao\b"),
    re.compile(r"\brevisao\s+sistematica\b|\bmeta[\s-]*analise\b"),
)
ADDR_ALTAY_RE = re.compile(r"\baltay\b")
SELF_ALTAY_RE = re.compile(r"\beu\s+sou\s+(?:o\s+)?altay\b|\baltay\s+de\s+souza\b")
ADDR_KEN_RE = re.compile(r"\bken\b")
SELF_KEN_RE = re.compile(r"\beu\s+sou\s+(?:o\s+)?ken\b|\bken\s+fujioka\b")


@dataclass(frozen=True)
class CatchphraseDefinition:
    id: str
    label: str
    pattern: re.Pattern[str]
    preferred_role: str | None = None


CATCHPHRASE_DEFINITIONS: tuple[CatchphraseDefinition, ...] = (
    CatchphraseDefinition(
        id="depende",
        label="Depende",
        pattern=re.compile(r"\bdepende\b"),
        preferred_role="Altay",
    ),
    CatchphraseDefinition(
        id="deixar_na_descricao",
        label="Vamos deixar na descrição",
        pattern=re.compile(
            r"\b(?:vamos|vou|a\s+gente\s+vai)\s+deixar\s+(?:na\s+descricao|no\s+post|os?\s+links?)\b|\bdeixar\s+(?:aqui\s+)?na\s+descricao\b"
        ),
        preferred_role="Altay",
    ),
    CatchphraseDefinition(
        id="senso_comum",
        label="Senso comum",
        pattern=re.compile(r"\bsenso\s+comum\b"),
        preferred_role="Altay",
    ),
    CatchphraseDefinition(
        id="ciencia_tem_a_dizer",
        label="O que a ciência tem a dizer",
        pattern=re.compile(r"\bciencia\s+tem\s+a\s+dizer\b"),
        preferred_role="Ken",
    ),
    CatchphraseDefinition(
        id="otima_pergunta",
        label="Boa / ótima pergunta",
        pattern=re.compile(r"\b(?:otima|excelente|boa)\s+pergunta\b"),
        preferred_role="Altay",
    ),
    CatchphraseDefinition(
        id="nao_e_bem_assim",
        label="Não é bem assim",
        pattern=re.compile(r"\bnao\s+e\s+bem\s+assim\b"),
        preferred_role="Altay",
    ),
)

_CATCHPHRASE_BUMPER_RE = re.compile(
    r"quem\s+faz\s+a\s+pauta\s+e\s+voce|"
    r"podcast\s+p(?:a)?ra\s+quem\s+tem\s+fome\s+de\s+aprender|"
    r"bem[\s-]+vind[oa]s?\s+ao\s+naruhodo|"
    r"ciencia\s+e\s+senso\s+comum|"
    r"confrontar\s+a\s+ciencia\s+com\s+a\s+sabedoria\s+popular|"
    r"este\s+podcast\s+e\s+apresentado\s+por|"
    r"(?:domo|tomo)\s+arigato|"
    r"ate\s+o\s+proximo\s+naruhodo|"
    r"recados\s+da\s+paroquia|"
    r"apoia\.se|apoia\s+se|orelo|picpay|padrim|"
    r"naruhodo@b9|podcast@naruhodo|"
    r"mande\s+(?:seu|um)\s+e[\s-]*mail|"
    r"grupo\s+(?:secreto\s+)?(?:no|do)\s+telegram|"
    r"manter\s+o\s+naruhodo\s+no\s+ar|"
    r"quadro\s+que\s+depende\s+inteiramente\s+da\s+sua\s+participacao|"
    r"depende\s+inteiramente\s+da\s+sua\s+participacao|"
    r"depende\s+de\s+voce\s+(?:tambem\s+)?(?:para|pra)\s+(?:manter|existir|continuar)"
)

# Deterministic detector patterns for Reginaldo Cursino's occasional spoken appearances
_EDITOR_SOUND_DROP_RE = re.compile(
    r"voce\s+e\s+tao\s+bom\s+pra\s+mim|que\s+fofinho|naruhoders|"
    r"legenda|obrigado\s+por\s+assistir|apoia\.se|ajudar\s+a\s+manter\s+o\s+naruhodo"
)
_EDITOR_OTHER_PERSON_INTRO_RE = re.compile(
    r"\b(?:meu\s+nome\s+e|aqui\s+(?:quem\s+fala\s+)?e\s+(?:o|a)\s+(?!reginaldo)|eu\s+sou\s+(?:o|a)\s+(?!reginaldo|editor))"
)
_EDITOR_SELF_REG_RE = re.compile(
    r"(?:aqui\s+(?:quem\s+fala\s+)?e\s+o\s+reginaldo|"
    r"olha\s+o\s+reginaldo\s+aqui|"
    r"reginaldo\s+(?:aqui|falando|na\s+area)|"
    r"\beu,?\s+reginaldo\b|"
    r"sou\s+o\s+reginaldo|"
    r"editor\s+(?:de\s+audio\s+)?do\s+(?:podcast|naruhodo))"
)
_EDITOR_CLIP_REQUEST_RE = re.compile(
    r"\b(?:excerto|trechinho|musica|colocar|coloque|coloca|pegar\s+um\s+pedacinho|"
    r"apresente\s+para\s+nos|apresentar\s+a\s+|audio\s+do\s+professor|audio\s+da\s+)\b"
)
_EDITOR_INVITE_REG_RE = re.compile(
    r"(?:(?:manda|fala|responde|conta)\s+(?:ai|pra\s+gente|entao)?[,.\s]+(?:a\s+sua\s+pergunta,?\s+)?(?:reginaldo|rei\s*ginaldo)|"
    r"fala,?\s+reginaldo|"
    r"por\s+favor,?\s+reginaldo|"
    r"e\s+voce,?\s+reginaldo|"
    r"reginaldo,?\s+(?:do\s+que|como\s+e\s+que\s+voce|voce\s+tem\s+(?:dificuldade|muitos)|por\s+favor,?\s+comente)|"
    r"o\s+que\s+voce\s+tem\s+a\s+dizer\s+sobre\s+isso,?\s+reginaldo|"
    r"pergunta\s+da\s+propria\s+voz\s+do\s+nosso\s+editor|"
    r"pedir\s+um\s+audio\s+do\s+reginaldo|"
    r"reginaldo\s+colocasse\s+um\s+audio\s+respondendo|"
    r"reginaldo\s+vai\s+nos\s+contar\s+a\s+sua\s+experiencia)"
)
_EDITOR_HOST_CUE_ONLY_RE = re.compile(
    r"^fala(?:\s+ai)?,?\s+(?:reginaldo|rei\s*ginaldo)[.!?]*$"
)
_EDITOR_GREET_START_RE = re.compile(
    r"^(?:opa,?\s+opa|e\s+verdade\.?\s+ola|ola|oi|grande\s+ken|fala\s+ken|fala\s+altay|fala\s+pessoal|salve\s+mestres?|e,?\s+altay)"
)
_EDITOR_END_CUE_RE = re.compile(
    r"grande\s+abraco\s+do\s+terceiro|salve\s+o\s+meu\s+casamento|grande\s+abraco!?\s*$|valeu,?\s+meus\s+amigos"
)
_EDITOR_HOST_RESUME_RE = re.compile(
    r"^(?:e\s+ai,?\s+altay|agora\s+outro\s+amigo|temos\s+aqui\s+a\s+resposta|entao,?\s+reginaldo|olha\s+ai,?\s+altay|tendo\s+agora)"
)


def canonical_role(speaker_name: str | None) -> str:
    """Normalize any mapped speaker name to 'Altay', 'Ken', or 'Other'."""
    if not speaker_name:
        return "Other"
    folded = strip_accents(speaker_name)
    if "altay" in folded:
        return "Altay"
    if "ken" in folded:
        return "Ken"
    return "Other"


def display_name_for_role(role: str, fallback: str = "Outro") -> str:
    if role == "Altay":
        return "Altay de Souza"
    if role == "Ken":
        return "Ken Fujioka"
    return fallback


def infer_speaker_mapping(segments: list[dict], title: str = "") -> dict[str, str]:
    """Lightweight intro/addressing/turn-stats fallback heuristic when speaker_map.json is absent."""
    durations: dict[str, float] = {}
    ken_score: dict[str, float] = {}
    altay_score: dict[str, float] = {}
    ken_hits_seen: dict[str, set[int]] = {}
    altay_hits_seen: dict[str, set[int]] = {}

    for seg in segments:
        spk = seg.get("speaker")
        if not spk:
            continue
        start = float(seg.get("start", 0.0))
        end = float(seg.get("end", start))
        durations[spk] = durations.get(spk, 0.0) + max(0.0, end - start)
        ken_score.setdefault(spk, 0.0)
        altay_score.setdefault(spk, 0.0)
        ken_hits_seen.setdefault(spk, set())
        altay_hits_seen.setdefault(spk, set())

        txt = strip_accents(seg.get("text", ""))
        if not txt:
            continue

        if start <= 35.0:
            ken_score[spk] += 0.35

        for idx, rx in enumerate(KEN_STRONG_PATTERNS):
            if rx.search(txt):
                bonus = 6.0 if idx not in ken_hits_seen[spk] else 1.5
                ken_score[spk] += bonus
                ken_hits_seen[spk].add(idx)

        for idx, rx in enumerate(ALTAY_STRONG_PATTERNS):
            if rx.search(txt):
                bonus = 3.0 if idx not in altay_hits_seen[spk] else 1.0
                altay_score[spk] += bonus
                altay_hits_seen[spk].add(idx)

        has_self_altay = bool(SELF_ALTAY_RE.search(txt))
        has_self_ken = bool(SELF_KEN_RE.search(txt))

        # Addressing the other host is one of the strongest signals across all episodes
        if ADDR_ALTAY_RE.search(txt) and not has_self_altay:
            ken_score[spk] += 2.5
        if ADDR_KEN_RE.search(txt) and not has_self_ken:
            altay_score[spk] += 2.5

        # Explicit self-introductions (only count Altay's if not merged into Ken's intro jingle)
        if has_self_ken and not has_self_altay:
            ken_score[spk] += 4.0
        if has_self_altay and not has_self_ken and start > 25.0:
            altay_score[spk] += 4.0

    speakers = sorted(durations.keys(), key=lambda s: -durations[s])
    if not speakers:
        return {}
    if len(speakers) == 1:
        only = speakers[0]
        if ken_score[only] > altay_score[only]:
            return {only: "Ken Fujioka"}
        return {only: "Altay de Souza"}

    total_dur = sum(durations.values()) or 1.0
    is_desafio = "desafio" in strip_accents(title)

    best_pair: tuple[str, str] | None = None
    best_score = float("-inf")
    for k in speakers:
        for a in speakers:
            if k == a:
                continue
            coverage_bonus = 4.0 * (durations[k] + durations[a]) / total_dur
            dur_prior = 0.0 if is_desafio else (1.0 if durations[a] > durations[k] else -0.5)
            pair_score = (
                ken_score[k]
                - 0.5 * altay_score[k]
                + altay_score[a]
                - 0.5 * ken_score[a]
                + coverage_bonus
                + dur_prior
            )
            if pair_score > best_score:
                best_score = pair_score
                best_pair = (k, a)

    mapping: dict[str, str] = {}
    if best_pair:
        k_spk, a_spk = best_pair
        mapping[k_spk] = "Ken Fujioka"
        mapping[a_spk] = "Altay de Souza"
    for spk in speakers:
        if spk not in mapping:
            mapping[spk] = "Outro"
    return mapping


def count_segment_words(seg: dict) -> int:
    """Count aligned words in a WhisperX segment, falling back to whitespace tokenization."""
    words = seg.get("words")
    if isinstance(words, list) and words:
        count = sum(1 for w in words if isinstance(w, dict) and str(w.get("word") or "").strip())
        if count > 0:
            return count
    text = (seg.get("text") or "").strip()
    return len(text.split()) if text else 0


def compute_wpm(word_count: int, speaking_sec: float) -> float:
    """Compute words per minute from word count and active speaking seconds."""
    if word_count <= 0 or speaking_sec <= 0.0:
        return 0.0
    return round(word_count / (speaking_sec / 60.0), 1)


def build_rhythm_strip(
    segments: list[dict],
    speaker_mapping: dict[str, str],
    duration_sec: float,
    num_bins: int = DEFAULT_RHYTHM_BINS,
) -> list[dict]:
    """Build a fixed-bin DAW-style speaker rhythm strip over [0, duration_sec]."""
    if num_bins <= 0:
        return []
    safe_dur = max(float(duration_sec), 0.0)
    if safe_dur <= 0.0 and segments:
        safe_dur = max(float(s.get("end", 0.0)) for s in segments)
    if safe_dur <= 0.0:
        return [
            {"bin": i, "start_sec": 0.0, "end_sec": 0.0, "speaker": "Silence"}
            for i in range(num_bins)
        ]

    bin_width = safe_dur / num_bins
    bin_totals: list[dict[str, float]] = [
        {"Altay": 0.0, "Ken": 0.0, "Other": 0.0} for _ in range(num_bins)
    ]

    for seg in segments:
        start = max(0.0, float(seg.get("start", 0.0)))
        end = min(safe_dur, float(seg.get("end", start)))
        if end <= start:
            continue
        raw_spk = seg.get("speaker")
        role = canonical_role(speaker_mapping.get(raw_spk, raw_spk)) if raw_spk else "Other"

        first_bin = min(num_bins - 1, max(0, int(start / bin_width)))
        last_bin = min(num_bins - 1, max(0, int((end - 1e-9) / bin_width)))
        for b in range(first_bin, last_bin + 1):
            b_start = b * bin_width
            b_end = (b + 1) * bin_width
            overlap = min(end, b_end) - max(start, b_start)
            if overlap > 0.0:
                bin_totals[b][role] += overlap

    strip: list[dict] = []
    for b in range(num_bins):
        totals = bin_totals[b]
        best_role = max(("Altay", "Ken", "Other"), key=lambda r: totals[r])
        dominant = best_role if totals[best_role] > 0.0 else "Silence"
        strip.append(
            {
                "bin": b,
                "start_sec": round(b * bin_width, 2),
                "end_sec": round((b + 1) * bin_width, 2),
                "speaker": dominant,
            }
        )
    return strip


def analyze_episode_dynamics(
    file_id: str,
    segments: list[dict],
    duration_sec: float,
    speaker_mapping: dict[str, str],
    num_bins: int = DEFAULT_RHYTHM_BINS,
) -> dict:
    """Compute per-episode talk shares, WPM, turn count, and 40-bin rhythm strip."""
    sec_by_role = {"Altay": 0.0, "Ken": 0.0, "Other": 0.0}
    words_by_role = {"Altay": 0, "Ken": 0, "Other": 0}
    turn_count = 0
    prev_role: str | None = None
    max_seg_end = 0.0

    for seg in segments:
        start = float(seg.get("start", 0.0))
        end = float(seg.get("end", start))
        dur = max(0.0, end - start)
        if end > max_seg_end:
            max_seg_end = end

        raw_spk = seg.get("speaker")
        role = canonical_role(speaker_mapping.get(raw_spk, raw_spk)) if raw_spk else "Other"
        sec_by_role[role] += dur
        words_by_role[role] += count_segment_words(seg)

        if raw_spk and role != prev_role:
            turn_count += 1
            prev_role = role

    eff_duration = float(duration_sec) if duration_sec and duration_sec > 0 else max_seg_end
    total_spoken = sec_by_role["Altay"] + sec_by_role["Ken"] + sec_by_role["Other"]
    if total_spoken > 0.0:
        altay_share = round(sec_by_role["Altay"] / total_spoken, 4)
        ken_share = round(sec_by_role["Ken"] / total_spoken, 4)
        other_share = round(sec_by_role["Other"] / total_spoken, 4)
    else:
        altay_share = 0.0
        ken_share = 0.0
        other_share = 0.0

    return {
        "file_id": str(file_id),
        "duration_sec": round(eff_duration, 2),
        "altay_share": altay_share,
        "ken_share": ken_share,
        "other_share": other_share,
        "wpm_altay": compute_wpm(words_by_role["Altay"], sec_by_role["Altay"]),
        "wpm_ken": compute_wpm(words_by_role["Ken"], sec_by_role["Ken"]),
        "turn_count": turn_count,
        "rhythm_strip": build_rhythm_strip(
            segments=segments,
            speaker_mapping=speaker_mapping,
            duration_sec=eff_duration,
            num_bins=num_bins,
        ),
    }


def extract_catchphrase_hits(
    segments: list[dict],
    episode_meta: dict,
    speaker_mapping: dict[str, str],
    definitions: tuple[CatchphraseDefinition, ...] = CATCHPHRASE_DEFINITIONS,
    dedup_window_sec: float = DEFAULT_CATCHPHRASE_DEDUP_SEC,
) -> dict[str, list[dict]]:
    """Extract deduplicated timestamped catchphrase hits for a single episode."""
    hits: dict[str, list[dict]] = {d.id: [] for d in definitions}
    last_ts: dict[str, float] = {}
    duration_sec = float(
        episode_meta.get("duration_sec")
        or (segments[-1].get("end", 0.0) if segments else 0.0)
    )

    for i, seg in enumerate(segments):
        norm_txt = strip_accents(seg.get("text", ""))
        if not norm_txt or is_asr_hallucination(norm_txt):
            continue
        matched = [defn for defn in definitions if defn.pattern.search(norm_txt)]
        if not matched:
            continue
        start = float(seg.get("start", 0.0))
        win_raw = " ".join(
            (segments[j].get("text") or "")
            for j in range(max(0, i - 1), min(len(segments), i + 2))
        )
        win_norm = strip_accents(win_raw)
        if _CATCHPHRASE_BUMPER_RE.search(win_norm) or is_boilerplate_passage(
            win_raw, start, duration_sec
        ):
            continue
        raw_spk = seg.get("speaker")
        mapped = speaker_mapping.get(raw_spk, raw_spk or "UNKNOWN") if raw_spk else "UNKNOWN"
        role = canonical_role(mapped)

        for defn in matched:
            prev = last_ts.get(defn.id)
            if prev is not None and start - prev <= dedup_window_sec:
                continue
            last_ts[defn.id] = start
            st, en, excerpt = build_verbatim_excerpt(segments, i, max_chars=220)
            hits[defn.id].append(
                {
                    "file_id": episode_meta["file_id"],
                    "episode_number": episode_meta["episode_number"],
                    "episode_title": episode_meta["episode_title"],
                    "pub_year": episode_meta["pub_year"],
                    "start_sec": st,
                    "end_sec": en,
                    "speaker": display_name_for_role(role, fallback=mapped),
                    "role": role,
                    "excerpt": excerpt,
                    "media_url": episode_meta["media_url"],
                }
            )
    return hits


def select_diverse_samples(
    hits: list[dict],
    preferred_role: str | None = None,
    max_samples: int = MAX_CATCHPHRASE_SAMPLES,
) -> list[dict]:
    """Select well-distributed playable samples across years (favoring preferred speaker)."""
    if not hits:
        return []
    candidates = hits
    if preferred_role:
        preferred = [h for h in hits if h.get("role") == preferred_role]
        if len(preferred) >= min(6, len(hits)):
            candidates = preferred

    ordered = sorted(
        candidates,
        key=lambda h: (
            h.get("pub_year") if h.get("pub_year") is not None else 9999,
            h.get("episode_number") if h.get("episode_number") is not None else 999999,
            float(h.get("start_sec", 0.0)),
        ),
    )

    # Prefer at most one sample per episode first so samples showcase variety
    by_ep: list[dict] = []
    seen_eps: set[str] = set()
    for item in ordered:
        fid = str(item["file_id"])
        if fid not in seen_eps:
            seen_eps.add(fid)
            by_ep.append(item)
    pool = by_ep if len(by_ep) >= min(max_samples, len(ordered)) else ordered

    if len(pool) <= max_samples:
        chosen = pool
    else:
        step = (len(pool) - 1) / float(max_samples - 1)
        chosen = [pool[round(i * step)] for i in range(max_samples)]

    # Strip internal `role` helper key from output payload
    return [{k: v for k, v in item.items() if k != "role"} for item in chosen]


def _trim_excerpt_word_boundary(text: str, max_chars: int = 220) -> str:
    clean = " ".join((text or "").split()).strip()
    if len(clean) <= max_chars:
        return clean
    cut = clean[: max_chars - 1].rsplit(" ", 1)[0].rstrip(" ,;:-")
    if not cut:
        cut = clean[: max_chars - 1].rstrip()
    return f"{cut}…"


def extract_editor_interventions(
    segments: list[dict],
    episode_meta: dict,
    speaker_mapping: dict[str, str],
) -> list[dict]:
    """Detect occasional spoken appearances by editor Reginaldo Cursino in one episode."""
    if not segments:
        return []

    def role_of(seg: dict) -> str:
        raw_spk = seg.get("speaker")
        if not raw_spk:
            return "Outro"
        mapped = speaker_mapping.get(raw_spk, "Outro")
        r = canonical_role(mapped)
        return r if r in ("Altay", "Ken") else "Outro"

    used_ranges: list[tuple[float, float]] = []
    speeches: list[dict] = []

    def overlaps(st: float, en: float) -> bool:
        return any(not (en < a or st > b) for a, b in used_ranges)

    def collect_turn(start_idx: int) -> tuple[float, float, str]:
        spk0 = segments[start_idx].get("speaker")
        r0 = role_of(segments[start_idx])
        st = float(segments[start_idx].get("start", 0.0) or 0.0)
        en = float(segments[start_idx].get("end", st) or st)
        texts = [str(segments[start_idx].get("text") or "").strip()]
        idx = start_idx + 1
        while idx < len(segments):
            s = segments[idx]
            s_st = float(s.get("start", 0.0) or 0.0)
            s_en = float(s.get("end", s_st) or s_st)
            s_txt = str(s.get("text") or "").strip()
            s_norm = strip_accents(s_txt)
            if r0 == "Outro":
                if role_of(s) != "Outro" or s.get("speaker") != spk0 or (s_st - en) > 8.0:
                    break
            else:
                if _EDITOR_HOST_RESUME_RE.search(s_norm) or (s_st - st) > 120.0:
                    break
                if _EDITOR_END_CUE_RE.search(strip_accents(texts[-1])):
                    break
            if _EDITOR_SOUND_DROP_RE.search(s_norm):
                break
            en = max(en, s_en)
            if s_txt:
                texts.append(s_txt)
            idx += 1
        return st, en, " ".join(texts)

    def add_speech(st: float, en: float, full_txt: str) -> None:
        used_ranges.append((st, en))
        speeches.append(
            {
                "file_id": episode_meta["file_id"],
                "episode_number": episode_meta["episode_number"],
                "episode_title": episode_meta["episode_title"],
                "pub_year": episode_meta["pub_year"],
                "start_sec": round(st, 1),
                "end_sec": round(en, 1),
                "duration_sec": round(en - st, 1),
                "excerpt": _trim_excerpt_word_boundary(full_txt, max_chars=220),
                "media_url": episode_meta["media_url"],
            }
        )

    # Pass 1: Explicit self-identification by an Outro speaker
    for i, s in enumerate(segments):
        norm = strip_accents(str(s.get("text") or ""))
        if not norm or is_asr_hallucination(norm) or _EDITOR_SOUND_DROP_RE.search(norm):
            continue
        if (
            role_of(s) == "Outro"
            and _EDITOR_SELF_REG_RE.search(norm)
            and not _EDITOR_OTHER_PERSON_INTRO_RE.search(norm)
        ):
            j = i
            spk0 = s.get("speaker")
            while j > 0 and role_of(segments[j - 1]) == "Outro" and segments[j - 1].get("speaker") == spk0:
                prev_end = float(segments[j - 1].get("end", segments[j - 1].get("start", 0.0)) or 0.0)
                cur_start = float(segments[j].get("start", 0.0) or 0.0)
                if cur_start - prev_end > 8.0:
                    break
                j -= 1
            st, en, full_txt = collect_turn(j)
            if (
                en - st >= 12.0
                and not overlaps(st, en)
                and not _EDITOR_OTHER_PERSON_INTRO_RE.search(strip_accents(full_txt[:220]))
            ):
                add_speech(st, en, full_txt)

    # Pass 2: Direct host invitation followed by Reginaldo speaking
    for i, s in enumerate(segments):
        if role_of(s) == "Outro":
            continue
        win_txt = " ".join(str(segments[k].get("text") or "").strip() for k in range(i, min(len(segments), i + 2)))
        win_norm = strip_accents(win_txt)
        if not win_norm or is_asr_hallucination(win_norm) or not _EDITOR_INVITE_REG_RE.search(win_norm):
            continue
        ctx_txt = " ".join(
            str(segments[k].get("text") or "").strip() for k in range(max(0, i - 2), min(len(segments), i + 2))
        )
        if _EDITOR_CLIP_REQUEST_RE.search(strip_accents(ctx_txt)):
            continue
        cue_end = float(s.get("end", s.get("start", 0.0)) or 0.0)
        for j in range(i + 1, min(len(segments), i + 8)):
            s2 = segments[j]
            st2 = float(s2.get("start", 0.0) or 0.0)
            if st2 - cue_end > 28.0:
                break
            norm2 = strip_accents(str(s2.get("text") or "")).strip()
            if not norm2 or _EDITOR_SOUND_DROP_RE.search(norm2):
                continue
            # Skip short host cue-in lines ("Fala, Reginaldo.") so start_sec lands on Reginaldo's voice
            if _EDITOR_HOST_CUE_ONLY_RE.match(norm2):
                cue_end = max(cue_end, float(s2.get("end", st2) or st2))
                continue
            if role_of(s2) == "Outro" or _EDITOR_GREET_START_RE.search(norm2):
                st, en, full_txt = collect_turn(j)
                head_norm = strip_accents(full_txt[:240])
                if (
                    en - st >= 12.0
                    and not overlaps(st, en)
                    and not _EDITOR_SOUND_DROP_RE.search(head_norm)
                    and not _EDITOR_OTHER_PERSON_INTRO_RE.search(head_norm)
                ):
                    add_speech(st, en, full_txt)
                break

    speeches.sort(key=lambda sp: float(sp.get("start_sec", 0.0)))
    return speeches


def aggregate_by_year(episode_records: list[dict]) -> list[dict]:
    """Aggregate episode count, average duration (min), and talk-time shares by year."""
    buckets: dict[int, list[dict]] = {}
    for rec in episode_records:
        year = rec.get("pub_year")
        if year is None:
            continue
        buckets.setdefault(int(year), []).append(rec)

    rows: list[dict] = []
    for year in sorted(buckets.keys()):
        items = buckets[year]
        n = len(items)
        avg_dur_min = sum(float(e["duration_sec"]) for e in items) / (60.0 * n)
        avg_altay = sum(float(e["altay_share"]) for e in items) / n
        avg_ken = sum(float(e["ken_share"]) for e in items) / n
        rows.append(
            {
                "year": year,
                "episodes": n,
                "avg_duration_min": round(avg_dur_min, 2),
                "altay_share": round(avg_altay, 4),
                "ken_share": round(avg_ken, 4),
            }
        )
    return rows


def build_speaker_dynamics(
    transcripts_dir: Path,
    catalog_path: Path,
    speaker_map_path: Path | None = None,
    num_bins: int = DEFAULT_RHYTHM_BINS,
) -> dict:
    """Build the full `speaker_dynamics.json` payload across all available transcripts."""
    catalog_rows = json.loads(catalog_path.read_text(encoding="utf-8"))
    catalog_by_file_id: dict[str, dict] = {
        str(row["file_id"]): row for row in catalog_rows if "file_id" in row
    }
    speaker_maps = load_speaker_map(speaker_map_path)

    episodes_out: dict[str, dict] = {}
    yearly_inputs: list[dict] = []
    all_catchphrases: dict[str, list[dict]] = {d.id: [] for d in CATCHPHRASE_DEFINITIONS}
    all_editor_interventions: list[dict] = []

    for path in sorted(transcripts_dir.glob("*.json")):
        file_id = path.stem
        cat_row = catalog_by_file_id.get(file_id)
        if not cat_row:
            continue

        transcript = json.loads(path.read_text(encoding="utf-8"))
        segments = transcript.get("segments")
        if not isinstance(segments, list):
            continue

        ep_num = cat_row.get("number")
        ep_num_int = int(ep_num) if ep_num is not None else None
        title = str(cat_row.get("title") or transcript.get("title") or "").strip()
        pub_year = parse_pub_year(cat_row.get("pub_date"))
        media_url = direct_media_url(
            str(cat_row.get("enclosure") or transcript.get("source") or "")
        )
        duration_sec = float(
            transcript.get("duration") or cat_row.get("duration_sec") or 0.0
        )

        mapping = speaker_maps.get(file_id)
        if not mapping:
            mapping = infer_speaker_mapping(segments, title=title)

        ep_metrics = analyze_episode_dynamics(
            file_id=file_id,
            segments=segments,
            duration_sec=duration_sec,
            speaker_mapping=mapping,
            num_bins=num_bins,
        )
        episodes_out[file_id] = ep_metrics
        yearly_inputs.append(
            {
                "pub_year": pub_year,
                "duration_sec": ep_metrics["duration_sec"],
                "altay_share": ep_metrics["altay_share"],
                "ken_share": ep_metrics["ken_share"],
            }
        )

        ep_meta = {
            "file_id": file_id,
            "episode_number": ep_num_int,
            "episode_title": title,
            "pub_year": pub_year,
            "media_url": media_url,
            "duration_sec": ep_metrics["duration_sec"],
        }
        cp_hits = extract_catchphrase_hits(segments, ep_meta, mapping)
        for cp_id, hits in cp_hits.items():
            all_catchphrases[cp_id].extend(hits)
        all_editor_interventions.extend(
            extract_editor_interventions(segments, ep_meta, mapping)
        )

    ep_list = list(episodes_out.values())
    n_eps = len(ep_list)
    wpm_altay_vals = [e["wpm_altay"] for e in ep_list if e["wpm_altay"] > 0]
    wpm_ken_vals = [e["wpm_ken"] for e in ep_list if e["wpm_ken"] > 0]

    summary = {
        "episodes_analyzed": n_eps,
        "overall_altay_share": round(
            sum(e["altay_share"] for e in ep_list) / n_eps, 4
        )
        if n_eps
        else 0.0,
        "overall_ken_share": round(
            sum(e["ken_share"] for e in ep_list) / n_eps, 4
        )
        if n_eps
        else 0.0,
        "avg_wpm_altay": round(
            sum(wpm_altay_vals) / len(wpm_altay_vals), 1
        )
        if wpm_altay_vals
        else 0.0,
        "avg_wpm_ken": round(
            sum(wpm_ken_vals) / len(wpm_ken_vals), 1
        )
        if wpm_ken_vals
        else 0.0,
    }

    by_year = aggregate_by_year(yearly_inputs)

    catchphrases_out: list[dict] = []
    for defn in CATCHPHRASE_DEFINITIONS:
        hits = all_catchphrases[defn.id]
        catchphrases_out.append(
            {
                "id": defn.id,
                "label": defn.label,
                "total": len(hits),
                "episodes_count": len({h["file_id"] for h in hits}),
                "samples": select_diverse_samples(
                    hits,
                    preferred_role=defn.preferred_role,
                    max_samples=MAX_CATCHPHRASE_SAMPLES,
                ),
            }
        )

    catchphrases_out.sort(key=lambda c: (-int(c["total"]), c["label"]))

    all_editor_interventions.sort(
        key=lambda sp: (
            sp.get("episode_number") if sp.get("episode_number") is not None else 999999,
            float(sp.get("start_sec", 0.0)),
        )
    )

    editor_interventions = {
        "editor_name": "Reginaldo Cursino",
        "role": "Editor de áudio e sonoplastia",
        "total_speeches": len(all_editor_interventions),
        "episodes_count": len({sp["file_id"] for sp in all_editor_interventions}),
        "total_duration_sec": round(
            sum(float(sp["duration_sec"]) for sp in all_editor_interventions), 1
        ),
        "speeches": all_editor_interventions,
    }

    return {
        "summary": summary,
        "by_year": by_year,
        "catchphrases": catchphrases_out,
        "editor_interventions": editor_interventions,
        "episodes": episodes_out,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build data/speaker_dynamics.json from WhisperX transcripts."
    )
    parser.add_argument(
        "--transcripts-dir",
        type=Path,
        default=Path("data/transcripts/whisperx-large-v3"),
    )
    parser.add_argument(
        "--catalog",
        type=Path,
        default=Path("data/catalog_full.json"),
    )
    parser.add_argument(
        "--speaker-map",
        type=Path,
        default=Path("data/speaker_map.json"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/speaker_dynamics.json"),
    )
    args = parser.parse_args()

    payload = build_speaker_dynamics(
        transcripts_dir=args.transcripts_dir,
        catalog_path=args.catalog,
        speaker_map_path=args.speaker_map,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    s = payload["summary"]
    print(
        f"Wrote {args.output} ({s['episodes_analyzed']} episodes, "
        f"Altay {s['overall_altay_share']*100:.1f}% / Ken {s['overall_ken_share']*100:.1f}%, "
        f"WPM {s['avg_wpm_altay']} / {s['avg_wpm_ken']})"
    )


if __name__ == "__main__":
    main()
