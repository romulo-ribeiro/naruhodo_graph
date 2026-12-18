"""Portuguese boilerplate detection and cross-episode duplicate passage filtering for Naruhodo."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import re
from typing import Any

import numpy as np


# Unmistakable sponsor/CTA/promo phrases that indicate boilerplate even as a single match.
STRONG_BOILERPLATE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bapoia\.se\b|\bapoia\s+se\b", re.IGNORECASE),
    re.compile(r"\borelo\b", re.IGNORECASE),
    re.compile(r"\bpicpay\b", re.IGNORECASE),
    re.compile(r"\bpadrim\b", re.IGNORECASE),
    re.compile(r"\bgrupo\s+secreto\s+no\s+telegram\b", re.IGNORECASE),
    re.compile(r"\bmande\s+nome\s+completo\b", re.IGNORECASE),
    re.compile(r"\bnome\s+completo\s*,?\s*idade\s*,?\s*profiss[aã]o\b", re.IGNORECASE),
    re.compile(r"\brecados\s+da\s+par[oó]quia\b", re.IGNORECASE),
    re.compile(r"\bpodcast[@.]naruhodo\.com\.br\b", re.IGNORECASE),
    re.compile(
        r"\balura\b.{0,140}\b(?:desconto|cupom|cursos?|carreira|naruhodo|tecnologia|plataforma)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\binsider\b.{0,140}\b(?:cupom|desconto|cal[çc]a|camiseta|roupa|tech\s*t[- ]?shirt|naruhodo)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:ajudar\s+a\s+)?manter\s+o\s+naruhodo\s+no\s+ar\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bduas\s+cocas?\s+zero\b", re.IGNORECASE),
    re.compile(
        r"\bvoc[êe]\s+j[áa]\s+sabe\b.{0,120}\b(?:apoie|apoiar|contribua|assinante)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bindique\s+um\s+epis[oó]dio\s+do\s+naruhodo\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\btamanho\s+d[ae]\s+nossa\s+podosfera\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bvantagens\s+especiais\b.{0,140}\b(?:telegram|epis[oó]dios|assinante)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\boferecimento\s+(?:da|do|de)\b.{0,80}\b(?:petrobras|enel|alura|insider|farma)\b",
        re.IGNORECASE,
    ),
    # WhisperX initial_prompt silence hallucination ("público leigo" repeated or standalone)
    re.compile(
        r"^(?:[\s,.;:!?-]*p[úu]blico\s+leigo[\s,.;:!?-]*)+$",
        re.IGNORECASE,
    ),
)

# Contextual intro/outro/network phrases that confirm boilerplate near episode boundaries or in combination.
CONTEXTUAL_BOILERPLATE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\bbem[- ]vind[oa]s?\s+ao\s+naruhodo\b.{0,160}\b(?:ken\s+fujioka|altay\s+de\s+souza|podcast\s+p(?:a)?ra\s+quem\s+tem\s+fome)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bpodcast\s+p(?:a)?ra\s+quem\s+tem\s+fome\s+de\s+aprender\b",
        re.IGNORECASE,
    ),
    re.compile(r"\beste\s+podcast\s+[eé]\s+apresentado\s+por\b", re.IGNORECASE),
    re.compile(r"\b(?:domo|tomo)\s+arigato\b.{0,80}\bnaruhodo\b", re.IGNORECASE),
    re.compile(r"\bat[eé]\s+o\s+pr[oó]ximo\s+naruhodo\b", re.IGNORECASE),
    re.compile(r"\bitunes\s+store\b.{0,80}\b(?:5|cinco)\s+estrelas\b", re.IGNORECASE),
    re.compile(r"\bal[eé]m\s+da\s+nossa\s+gratid[aã]o\b", re.IGNORECASE),
    re.compile(r"\bapoio\s+mensal\b.{0,80}\b(?:reais|assinante|contribuir)\b", re.IGNORECASE),
    re.compile(r"\bgrupo\s+do\s+telegram\b", re.IGNORECASE),
    re.compile(
        r"\bpetrobras\b.{0,140}\b(?:energia\s+que\s+transforma|energia\s+para\s+transformar|apresentam)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\benel\b.{0,140}\b(?:sustent[aá]vel|energia\s+el[eé]trica|cidades\s+inteligentes)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bb9\.com\.br\b.{0,120}\b(?:podcast|apoie|naruhodo|epis[oó]dio)\b",
        re.IGNORECASE,
    ),
)

BOILERPLATE_PATTERNS: tuple[re.Pattern[str], ...] = (
    STRONG_BOILERPLATE_PATTERNS + CONTEXTUAL_BOILERPLATE_PATTERNS
)


def is_boilerplate_passage(text: str, start_sec: float, duration_sec: float) -> bool:
    """Return True if a transcript passage is an intro/outro/sponsor/CTA boilerplate read."""
    if not text or not text.strip():
        return True

    strong_hits = sum(1 for pat in STRONG_BOILERPLATE_PATTERNS if pat.search(text))
    contextual_hits = sum(1 for pat in CONTEXTUAL_BOILERPLATE_PATTERNS if pat.search(text))
    total_hits = strong_hits + contextual_hits

    if total_hits >= 2:
        return True

    near_edges = start_sec < 210.0 or (duration_sec > 0 and start_sec > duration_sec - 240.0)
    if strong_hits >= 1:
        # Unmistakable CTA/promo phrase; allow only if buried inside a huge non-edge science block
        if near_edges or len(text) < 1600:
            return True

    if contextual_hits == 1:
        if near_edges or len(text) < 450:
            return True

    return False


def _unpack_episode_vectors(
    entries: Any,
) -> tuple[list[Any], list[np.ndarray]]:
    """Accept either an ndarray/list of vectors or a list of (passage_id, vector) pairs."""
    if isinstance(entries, np.ndarray):
        if entries.size == 0:
            return [], []
        if entries.ndim == 1:
            return [0], [np.asarray(entries, dtype=np.float32)]
        return list(range(entries.shape[0])), [
            np.asarray(entries[i], dtype=np.float32) for i in range(entries.shape[0])
        ]

    ids: list[Any] = []
    vecs: list[np.ndarray] = []
    for idx, item in enumerate(entries):
        if (
            isinstance(item, tuple)
            and len(item) == 2
            and isinstance(item[0], (str, int))
            and not isinstance(item[0], bool)
        ):
            pid, raw_vec = item
            ids.append(pid)
            vecs.append(np.asarray(raw_vec, dtype=np.float32))
        else:
            ids.append(idx)
            vecs.append(np.asarray(item, dtype=np.float32))
    return ids, vecs


def find_corpus_duplicate_passages(
    vectors_by_ep: Mapping[Any, Sequence[Any] | np.ndarray],
    threshold: float = 0.90,
    min_episodes: int = 8,
    batch_size: int = 512,
) -> set[tuple[Any, Any]]:
    """Identify boilerplate/repeated passages recurring across many distinct episodes.

    Args:
        vectors_by_ep: Mapping of ``ep_id -> vectors`` where ``vectors`` is either:
            - a 2D numpy array / sequence of 1D embedding vectors (passage indices 0..N-1), or
            - a sequence of ``(passage_id, vector)`` tuples.
        threshold: Minimum cosine similarity to treat two passages as near-duplicates.
        min_episodes: Minimum number of distinct episodes (including the passage's own episode)
            in which a near-duplicate passage must appear to be flagged.
        batch_size: Number of rows per matrix-multiply batch for memory efficiency.

    Returns:
        Set of ``(ep_id, passage_key)`` tuples for all passages matching at least
        ``min_episodes`` distinct episodes at cosine similarity >= ``threshold``.
    """
    if not vectors_by_ep or min_episodes <= 0:
        return set()

    keys: list[tuple[Any, Any]] = []
    ep_indices: list[int] = []
    raw_vecs: list[np.ndarray] = []

    for ep_idx, (ep_id, entries) in enumerate(vectors_by_ep.items()):
        pids, vecs = _unpack_episode_vectors(entries)
        for pid, vec in zip(pids, vecs):
            if vec.ndim != 1 or vec.size == 0:
                continue
            keys.append((ep_id, pid))
            ep_indices.append(ep_idx)
            raw_vecs.append(vec)

    total = len(raw_vecs)
    if total == 0:
        return set()

    # Fast short-circuit: cannot reach min_episodes if fewer distinct episodes have vectors
    distinct_eps = len(set(ep_indices))
    if distinct_eps < min_episodes:
        return set()

    mat = np.vstack(raw_vecs).astype(np.float32, copy=False)
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    valid_mask = (norms[:, 0] > 0.0)
    safe_norms = np.where(norms > 0.0, norms, 1.0)
    mat = mat / safe_norms
    mat[~valid_mask] = 0.0

    ep_arr = np.asarray(ep_indices, dtype=np.int32)
    duplicates: set[tuple[Any, Any]] = set()

    for start in range(0, total, batch_size):
        end = min(total, start + batch_size)
        sims = mat[start:end] @ mat.T
        for local_r in range(end - start):
            global_r = start + local_r
            if not valid_mask[global_r]:
                continue
            matched_cols = np.flatnonzero(sims[local_r] >= threshold)
            if matched_cols.size < min_episodes:
                continue
            if np.unique(ep_arr[matched_cols]).size >= min_episodes:
                duplicates.add(keys[global_r])

    return duplicates
