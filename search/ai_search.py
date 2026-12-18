"""On-demand AI reranking and grounded summary via OpenRouter (:free models) with SQLite cache.

Security & anti-hallucination design:
  - API key stays strictly server-side (OPENROUTER_API_KEY env var)
  - Sends only short clipped excerpts (<= 220 chars) of top retrieved candidates, never full transcripts
  - Validates every recommended (episode_number, start_sec) strictly against the retrieved candidate set
  - Persists responses in a dedicated SQLite cache (data/ai_search_cache.db) so repeated queries cost 0 API calls
  - Automatic fallback across OpenRouter :free models + graceful degradation on missing key / 429 / timeout
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import time
from typing import Any
import urllib.error
import urllib.request

OPENROUTER_CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"

logger = logging.getLogger(__name__)

# Verified free models that return final JSON content; reasoning is disabled in
# the request so the token budget is spent on the answer instead of hidden thinking.
DEFAULT_FREE_MODELS = [
    "nvidia/nemotron-3-ultra-550b-a55b:free",
    "nvidia/nemotron-3.5-lightning:free",
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
    "openrouter/free",
]

SYSTEM_PROMPT = (
    "Você é o curador científico do arquivo de 10 anos do podcast Naruhodo! (Ken Fujioka e Altay de Souza). "
    "Sua tarefa é analisar a pergunta do ouvinte e os trechos recuperados do acervo para:\n"
    "1. Escrever um resumo objetivo em português (2 a 3 frases curtas) respondendo à pergunta SOMENTE com base nos trechos fornecidos.\n"
    "2. Ordenar de 1 a 4 melhores momentos onde o assunto é de fato APRESENTADO ou EXPLICADO (priorize episódios-base e explicações claras sobre menções rápidas).\n"
    "REGRAS RÍGIDAS:\n"
    "- NUNCA invente números de episódio, tempos ou citações fora da lista de candidatos fornecida.\n"
    "- Cada item em 'recommended' DEVE copiar exatamente o campo 'cid' de um candidato fornecido.\n"
    "- Responda APENAS com JSON válido, sem markdown ou texto extra, no formato:\n"
    '{"summary_pt":"...","recommended":[{"cid":"...","reason_pt":"frase curta de até 14 palavras"}]}'
)


def _format_mmss(sec: float | int | None) -> str:
    total = max(0, int(float(sec or 0)))
    m, s = divmod(total, 60)
    return f"{m:02d}:{s:02d}"


def _extract_json_object(raw_text: str) -> dict[str, Any] | None:
    text = (raw_text or "").strip()
    if not text:
        return None
    # Strip optional ```json ... ``` fences
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not m:
        return None
    try:
        parsed = json.loads(m.group(0))
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


class AISearchCache:
    """Lightweight persistent SQLite cache for grounded AI search summaries."""

    def __init__(self, db_path: Path, ttl_seconds: int = 30 * 86400) -> None:
        self.db_path = Path(db_path)
        self.ttl_seconds = ttl_seconds
        self._init_db()

    def _init_db(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(str(self.db_path)) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS ai_search_cache (
                    cache_key TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    model TEXT,
                    created_at REAL NOT NULL
                )
                """
            )
            conn.commit()

    def get(self, cache_key: str) -> dict[str, Any] | None:
        now = time.time()
        with sqlite3.connect(str(self.db_path)) as conn:
            row = conn.execute(
                "SELECT payload_json, created_at FROM ai_search_cache WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
        if not row:
            return None
        payload_json, created_at = row
        if self.ttl_seconds > 0 and (now - float(created_at)) > self.ttl_seconds:
            return None
        try:
            data = json.loads(payload_json)
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def put(self, cache_key: str, payload: dict[str, Any], model: str | None = None) -> None:
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        with sqlite3.connect(str(self.db_path)) as conn:
            conn.execute(
                """
                INSERT INTO ai_search_cache (cache_key, payload_json, model, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    model = excluded.model,
                    created_at = excluded.created_at
                """,
                (cache_key, raw, model, time.time()),
            )
            conn.commit()


class OpenRouterSearchAdvisor:
    """Calls OpenRouter :free models to synthesize and rerank grounded podcast search hits."""

    def __init__(
        self,
        cache_path: Path,
        *,
        api_key: str | None = None,
        models: list[str] | None = None,
        timeout_sec: float = 12.0,
        total_budget_sec: float = 35.0,
    ) -> None:
        self.cache = AISearchCache(cache_path)
        self._explicit_api_key = api_key
        self._explicit_models = models
        self.timeout_sec = timeout_sec
        self.total_budget_sec = total_budget_sec

    @property
    def api_key(self) -> str:
        if self._explicit_api_key is not None:
            return self._explicit_api_key.strip()
        return (os.environ.get("OPENROUTER_API_KEY") or "").strip()

    @property
    def models(self) -> list[str]:
        if self._explicit_models is not None:
            return list(self._explicit_models)
        env_models = (os.environ.get("OPENROUTER_MODELS") or "").strip()
        if env_models:
            parsed = [m.strip() for m in env_models.split(",") if m.strip()]
            if parsed:
                return parsed
        return list(DEFAULT_FREE_MODELS)

    @staticmethod
    def build_cache_key(query: str, speaker: str | None = None) -> str:
        norm_q = " ".join((query or "").strip().lower().split())
        norm_sp = (speaker or "").strip().lower()
        return f"v1|{norm_q}|{norm_sp}"

    def get_cached(self, query: str, speaker: str | None = None) -> dict[str, Any] | None:
        return self.cache.get(self.build_cache_key(query, speaker))

    def _build_candidates(self, passages: list[dict]) -> tuple[list[dict], dict[str, dict]]:
        """Flatten top passages + their top 2 other_moments into compact, strictly-grounded candidates."""
        prompt_rows: list[dict] = []
        lookup: dict[str, dict] = {}
        for idx, p in enumerate(passages[:8]):
            ep_num = p.get("episode_number")
            base_cid = f"ep{ep_num}_m0" if ep_num is not None else f"c{idx}_m0"
            is_origin = bool(p.get("cited_by_matching_count", 0) >= 2)
            row_main = {
                "cid": base_cid,
                "episode_number": ep_num,
                "episode_title": p.get("episode_title") or "",
                "start_sec": p.get("start_sec"),
                "end_sec": p.get("end_sec"),
                "time": _format_mmss(p.get("start_sec")),
                "speaker": p.get("speaker") or "",
                "is_base_episode": is_origin,
                "moments_in_episode": p.get("matching_moments_count") or 1,
                "excerpt": str(p.get("excerpt") or "")[:220],
                "media_url": p.get("media_url"),
                "graph_node_id": p.get("graph_node_id"),
            }
            lookup[base_cid] = row_main
            prompt_rows.append(
                {
                    "cid": base_cid,
                    "ep": f"#{ep_num}" if ep_num is not None else "?",
                    "title": row_main["episode_title"],
                    "time": row_main["time"],
                    "base": is_origin,
                    "moments": row_main["moments_in_episode"],
                    "excerpt": row_main["excerpt"],
                }
            )
            # Include up to 2 extra moments for the top 3 episodes so LLM can pinpoint exact explanation time
            if idx < 3:
                for m_idx, m in enumerate((p.get("other_moments") or [])[:2], 1):
                    m_cid = f"ep{ep_num}_m{m_idx}" if ep_num is not None else f"c{idx}_m{m_idx}"
                    row_m = {
                        "cid": m_cid,
                        "episode_number": ep_num,
                        "episode_title": p.get("episode_title") or "",
                        "start_sec": m.get("start_sec"),
                        "end_sec": m.get("end_sec"),
                        "time": _format_mmss(m.get("start_sec")),
                        "speaker": m.get("speaker") or p.get("speaker") or "",
                        "is_base_episode": is_origin,
                        "moments_in_episode": p.get("matching_moments_count") or 1,
                        "excerpt": str(m.get("excerpt") or "")[:160],
                        "media_url": p.get("media_url"),
                        "graph_node_id": p.get("graph_node_id"),
                    }
                    lookup[m_cid] = row_m
                    prompt_rows.append(
                        {
                            "cid": m_cid,
                            "ep": f"#{ep_num}" if ep_num is not None else "?",
                            "title": row_m["episode_title"],
                            "time": row_m["time"],
                            "base": is_origin,
                            "excerpt": row_m["excerpt"],
                        }
                    )
        return prompt_rows, lookup

    def _call_openrouter(self, model: str, user_payload: str) -> tuple[str, str]:
        req_body: dict[str, Any] = {
            "model": model,
            "temperature": 0.2,
            "max_tokens": 1400,
            "reasoning": {"enabled": False},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_payload},
            ],
        }
        data = json.dumps(req_body, ensure_ascii=False).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": os.environ.get("OPENROUTER_SITE_URL", "https://naruhodo-10-anos.pages.dev"),
            "X-Title": "Naruhodo 10 Anos - Busca Cientifica",
        }
        req = urllib.request.Request(OPENROUTER_CHAT_URL, data=data, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        choices = body.get("choices") or []
        content = ""
        if choices and isinstance(choices[0], dict):
            msg = choices[0].get("message") or {}
            content = str(msg.get("content") or "")
        used_model = str(body.get("model") or model)
        return content, used_model

    def analyze(
        self,
        query: str,
        passages: list[dict],
        *,
        speaker: str | None = None,
    ) -> dict[str, Any]:
        """Return grounded AI summary + reranked recommendations from OpenRouter (or cached)."""
        cache_key = self.build_cache_key(query, speaker)
        cached = self.cache.get(cache_key)
        if cached is not None:
            return {**cached, "cached": True}

        if not passages:
            return {
                "available": False,
                "reason": "no_candidates",
                "message": "Nenhum trecho encontrado para sintetizar.",
                "cached": False,
            }

        if not self.api_key:
            return {
                "available": False,
                "reason": "missing_key",
                "message": "Resumo com IA ainda não ativado neste servidor (configure OPENROUTER_API_KEY).",
                "cached": False,
            }

        prompt_rows, lookup = self._build_candidates(passages)
        user_payload = json.dumps(
            {
                "query": query,
                "candidates": prompt_rows,
            },
            ensure_ascii=False,
        )

        last_err = "unavailable"
        deadline = time.monotonic() + self.total_budget_sec
        for model in self.models:
            if time.monotonic() >= deadline:
                logger.warning("OpenRouter total budget exhausted before model %s", model)
                break
            try:
                raw_text, used_model = self._call_openrouter(model, user_payload)
                if not (raw_text or "").strip():
                    last_err = "empty_content"
                    logger.warning("OpenRouter model %s returned empty content", model)
                    continue
                parsed = _extract_json_object(raw_text)
                if not parsed:
                    last_err = "invalid_json"
                    logger.warning("OpenRouter model %s returned invalid JSON", model)
                    continue
                summary = str(parsed.get("summary_pt") or "").strip()
                if not summary:
                    last_err = "empty_summary"
                    logger.warning("OpenRouter model %s returned empty summary", model)
                    continue

                rec_out: list[dict] = []
                seen_cids: set[str] = set()
                for item in parsed.get("recommended") or []:
                    if not isinstance(item, dict):
                        continue
                    cid = str(item.get("cid") or "").strip()
                    cand = lookup.get(cid)
                    if not cand or cid in seen_cids:
                        continue
                    seen_cids.add(cid)
                    rec_out.append(
                        {
                            "cid": cid,
                            "episode_number": cand["episode_number"],
                            "episode_title": cand["episode_title"],
                            "start_sec": cand["start_sec"],
                            "end_sec": cand["end_sec"],
                            "time": cand["time"],
                            "speaker": cand["speaker"],
                            "media_url": cand["media_url"],
                            "graph_node_id": cand["graph_node_id"],
                            "reason_pt": str(item.get("reason_pt") or "").strip()[:160],
                        }
                    )
                    if len(rec_out) >= 4:
                        break

                result = {
                    "available": True,
                    "query": query,
                    "summary_pt": summary[:600],
                    "recommended": rec_out,
                    "model": used_model,
                    "cached": False,
                }
                self.cache.put(cache_key, result, model=used_model)
                return result
            except urllib.error.HTTPError as exc:
                last_err = "rate_limited" if exc.code == 429 else f"http_{exc.code}"
                logger.warning("OpenRouter model %s failed with HTTP %s", model, exc.code)
                if exc.code in (401, 403):
                    break
                continue
            except Exception as exc:
                last_err = "unavailable"
                logger.warning("OpenRouter model %s failed: %s", model, type(exc).__name__)
                continue

        msg = (
            "Os modelos gratuitos do OpenRouter estão temporariamente lotados. Tente novamente em alguns minutos."
            if last_err == "rate_limited"
            else "Não foi possível gerar o resumo com IA agora. Os resultados da busca híbrida abaixo seguem disponíveis."
        )
        return {
            "available": False,
            "reason": last_err,
            "message": msg,
            "cached": False,
        }
