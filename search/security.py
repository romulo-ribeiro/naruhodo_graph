"""Anti-scraping and transcript-extraction defenses for Naruhodo Search API.

Protects the 487-episode transcript corpus from automated harvesting via:
  1. Multi-window per-IP rate limiting (per-minute, per-hour, per-day)
  2. Per-IP unique-passage extraction budgets (global daily cap + per-episode cap)
  3. Bot User-Agent blocking on search endpoints (opt-in via NARUHODO_BLOCK_BOT_UA)
  4. Stopword / wildcard harvesting query rejection
  5. Global daily uncached AI call circuit breaker
"""

from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
import ipaddress
import os
import re
import time
from typing import Iterable

from fastapi import HTTPException, Request

from search.engine import PT_STOPWORDS, normalize_pt

BOT_UA_PATTERNS = (
    "scrapy",
    "python-requests",
    "python-urllib",
    "aiohttp",
    "httpx",
    "curl/",
    "wget/",
    "go-http-client",
    "libwww-perl",
    "java/",
    "apache-httpclient",
    "headlesschrome",
    "phantomjs",
    "selenium",
    "playwright",
    "puppeteer",
)

STOPWORD_ONLY_RE = re.compile(r"^[a-z0-9]+$")


def _is_tailscale_peer(peer: str) -> bool:
    try:
        addr = ipaddress.ip_address(peer)
    except ValueError:
        return False
    return addr in ipaddress.ip_network("100.64.0.0/10") or addr.is_loopback


def extract_client_ip(request: Request) -> str:
    """Resolve real client IP behind trusted local proxies (Tailscale Funnel / cloudflared).

    Proxy headers are only honoured when the direct peer is a local trusted hop:
      - loopback / testclient (cloudflared or pytest ASGI client): CF-Connecting-IP
        first (set by Cloudflare), then X-Forwarded-For
      - Tailscale CGNAT peer (Tailscale Funnel listener): X-Forwarded-For (rewritten
        by Tailscale with the real client IP); client-supplied CF-Connecting-IP is ignored
    Any other peer is treated as a direct client connection; headers are ignored so
    spoofed X-Forwarded-For / CF-Connecting-IP cannot rotate rate-limit buckets.
    """
    peer = request.client.host if request.client else "local"
    xff = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    cf_ip = (request.headers.get("cf-connecting-ip") or "").strip()

    is_local_proxy = peer in ("127.0.0.1", "::1", "localhost", "testclient")
    if is_local_proxy:
        if cf_ip:
            return cf_ip
        if xff:
            return xff
        return peer
    if _is_tailscale_peer(peer):
        if xff:
            return xff
        # The Tailscale serve listener runs on the host's own tailscale IP; if no
        # XFF is present, fall back to the peer rather than trusting raw headers.
        return peer
    return peer


def is_low_signal_harvest_query(query: str) -> bool:
    """Reject wildcard / single-char / pure-stopword queries commonly used to dump corpora."""
    raw = (query or "").strip()
    if len(raw) < 2:
        return True
    if any(ch in raw for ch in ("*", "%", "?", "^")):
        # Allow normal Portuguese trailing question marks like "por que procrastinamos?"
        stripped_q = raw.replace("?", "").strip()
        if len(stripped_q) < 2 or any(ch in stripped_q for ch in ("*", "%", "^")):
            return True
    norm = normalize_pt(raw)
    words = re.findall(r"[a-z0-9]{2,}", norm)
    if not words:
        return True
    meaningful = [w for w in words if w not in PT_STOPWORDS]
    if not meaningful:
        return True
    # Single 2-char token is too broad for transcript search
    if len(meaningful) == 1 and len(meaningful[0]) < 3 and not meaningful[0].isdigit():
        return True
    return False


class AntiScraperGuard:
    """In-memory sliding-window rate limiter + per-IP transcript extraction budget."""

    def __init__(
        self,
        *,
        search_rpm: int | None = None,
        search_rph: int | None = None,
        search_rpd: int | None = None,
        ai_rpm: int | None = None,
        ai_rpd: int | None = None,
        ai_global_daily_cap: int | None = None,
        max_passages_per_ep_day: int | None = None,
        max_unique_passages_day: int | None = None,
        block_bot_ua: bool | None = None,
        max_tracked_ips: int | None = None,
    ) -> None:
        self.search_rpm = int(os.environ.get("NARUHODO_SEARCH_RPM", "15")) if search_rpm is None else search_rpm
        self.search_rph = int(os.environ.get("NARUHODO_SEARCH_RPH", "90")) if search_rph is None else search_rph
        self.search_rpd = int(os.environ.get("NARUHODO_SEARCH_RPD", "240")) if search_rpd is None else search_rpd
        self.ai_rpm = int(os.environ.get("NARUHODO_AI_RPM", "6")) if ai_rpm is None else ai_rpm
        self.ai_rpd = int(os.environ.get("NARUHODO_AI_RPD", "20")) if ai_rpd is None else ai_rpd
        self.ai_global_daily_cap = (
            int(os.environ.get("NARUHODO_AI_GLOBAL_DAILY_CAP", "45"))
            if ai_global_daily_cap is None
            else ai_global_daily_cap
        )
        self.max_passages_per_ep_day = (
            int(os.environ.get("NARUHODO_MAX_PASSAGES_PER_EP_DAY", "18"))
            if max_passages_per_ep_day is None
            else max_passages_per_ep_day
        )
        self.max_unique_passages_day = (
            int(os.environ.get("NARUHODO_MAX_UNIQUE_PASSAGES_DAY", "450"))
            if max_unique_passages_day is None
            else max_unique_passages_day
        )
        self.block_bot_ua = (
            os.environ.get("NARUHODO_BLOCK_BOT_UA", "0") == "1"
            if block_bot_ua is None
            else block_bot_ua
        )
        self.max_tracked_ips = (
            int(os.environ.get("NARUHODO_MAX_TRACKED_IPS", "50000"))
            if max_tracked_ips is None
            else max_tracked_ips
        )

        self._search_hits: dict[str, deque[float]] = {}
        self._ai_hits: dict[str, deque[float]] = {}
        self._day_key: str = self._utc_day()
        self._ip_unique_passages: dict[str, set[str]] = {}
        self._ip_ep_passages: dict[str, dict[str, set[str]]] = {}
        self._ai_global_uncached_today: int = 0

    @staticmethod
    def _utc_day() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    @staticmethod
    def _prune_stale_buckets(buckets: dict[str, deque[float]], now: float) -> None:
        day_cutoff = now - 86400.0
        stale = [k for k, dq in buckets.items() if not dq or dq[-1] < day_cutoff]
        for k in stale:
            buckets.pop(k, None)

    def _rollover_day_if_needed(self) -> None:
        today = self._utc_day()
        if today != self._day_key:
            self._day_key = today
            self._ip_unique_passages.clear()
            self._ip_ep_passages.clear()
            self._ai_global_uncached_today = 0
            now = time.monotonic()
            self._prune_stale_buckets(self._search_hits, now)
            self._prune_stale_buckets(self._ai_hits, now)

    def _is_exempt(self, request: Request) -> bool:
        # Never exempt based on request-controlled values (e.g. a spoofed
        # "CF-Connecting-IP: testclient") — that disabled every guard).
        return False

    def check_bot_ua(self, request: Request) -> None:
        if not self.block_bot_ua or self._is_exempt(request):
            return
        ua = (request.headers.get("user-agent") or "").strip().lower()
        if not ua or any(pat in ua for pat in BOT_UA_PATTERNS):
            raise HTTPException(
                status_code=403,
                detail="Acesso automatizado bloqueado para proteger o acervo.",
            )

    def _check_windows(
        self,
        buckets: dict[str, deque[float]],
        ip: str,
        *,
        rpm: int,
        rph: int | None,
        rpd: int,
        message: str,
    ) -> None:
        now = time.monotonic()
        if ip not in buckets and self.max_tracked_ips > 0 and len(buckets) >= self.max_tracked_ips:
            self._prune_stale_buckets(buckets, now)
            while len(buckets) >= self.max_tracked_ips:
                oldest_key = next(iter(buckets), None)
                if oldest_key is None:
                    break
                buckets.pop(oldest_key, None)
        dq = buckets.setdefault(ip, deque())
        day_cutoff = now - 86400.0
        while dq and dq[0] < day_cutoff:
            dq.popleft()

        if rpd > 0 and len(dq) >= rpd:
            raise HTTPException(status_code=429, detail=message)
        if rph and rph > 0:
            hr_cutoff = now - 3600.0
            hr_count = sum(1 for ts in dq if ts >= hr_cutoff)
            if hr_count >= rph:
                raise HTTPException(status_code=429, detail=message)
        if rpm > 0:
            min_cutoff = now - 60.0
            min_count = sum(1 for ts in dq if ts >= min_cutoff)
            if min_count >= rpm:
                raise HTTPException(status_code=429, detail=message)
        dq.append(now)

    def check_search_request(self, request: Request) -> str:
        """Enforce bot UA check, rate windows, and daily unique-passage budget before search."""
        self._rollover_day_if_needed()
        self.check_bot_ua(request)
        ip = extract_client_ip(request)
        if self._is_exempt(request):
            return ip
        self._check_windows(
            self._search_hits,
            ip,
            rpm=self.search_rpm,
            rph=self.search_rph,
            rpd=self.search_rpd,
            message="Muitas buscas seguidas. Aguarde alguns instantes para continuar pesquisando.",
        )
        if self.max_unique_passages_day > 0:
            seen_total = len(self._ip_unique_passages.get(ip, ()))
            if seen_total >= self.max_unique_passages_day:
                raise HTTPException(
                    status_code=429,
                    detail="Limite diário de excertos atingido para proteger o acervo. Tente novamente amanhã ou explore o Mapa e as Trilhas.",
                )
        return ip

    def filter_and_record_passages(self, request: Request, passages: Iterable[dict]) -> list[dict]:
        """Enforce per-episode daily passage extraction cap so no IP can harvest full transcripts."""
        items = list(passages)
        if self._is_exempt(request) or self.max_passages_per_ep_day <= 0:
            return items

        self._rollover_day_if_needed()
        ip = extract_client_ip(request)
        total_set = self._ip_unique_passages.setdefault(ip, set())
        ep_map = self._ip_ep_passages.setdefault(ip, {})

        filtered: list[dict] = []
        for p in items:
            ep_key = str(p.get("episode_number") or p.get("recording_guid") or "unknown")
            ep_set = ep_map.setdefault(ep_key, set())
            raw_start = p.get("start_sec") if p.get("start_sec") is not None else p.get("passage_start_sec")
            primary_sig = f"{ep_key}:{int(float(raw_start or 0) // 20)}"

            # Allow already-seen primary moments, or new moments if under the per-episode & global caps
            if primary_sig not in ep_set:
                if len(ep_set) >= self.max_passages_per_ep_day:
                    continue
                if self.max_unique_passages_day > 0 and len(total_set) >= self.max_unique_passages_day:
                    continue
                ep_set.add(primary_sig)
                total_set.add(primary_sig)

            # Also gate other_moments under the same per-episode daily budget
            out_p = dict(p)
            raw_others = p.get("other_moments") or []
            if raw_others:
                kept_others = []
                for m in raw_others:
                    m_sig = f"{ep_key}:{int(float(m.get('start_sec') or 0) // 20)}"
                    if m_sig in ep_set:
                        kept_others.append(m)
                    elif len(ep_set) < self.max_passages_per_ep_day and (
                        self.max_unique_passages_day <= 0 or len(total_set) < self.max_unique_passages_day
                    ):
                        ep_set.add(m_sig)
                        total_set.add(m_sig)
                        kept_others.append(m)
                out_p["other_moments"] = kept_others
            filtered.append(out_p)
        return filtered

    def check_ai_request(self, request: Request, *, is_cached: bool) -> str:
        """Enforce stricter per-IP limits + global daily OpenRouter cap on uncached AI calls."""
        self._rollover_day_if_needed()
        self.check_bot_ua(request)
        ip = extract_client_ip(request)
        if self._is_exempt(request):
            return ip
        # Cached AI answers only count against generous per-minute search limit
        if is_cached:
            self._check_windows(
                self._search_hits,
                ip,
                rpm=self.search_rpm,
                rph=self.search_rph,
                rpd=self.search_rpd,
                message="Muitas requisições seguidas. Aguarde alguns instantes.",
            )
            return ip

        self._check_windows(
            self._ai_hits,
            ip,
            rpm=self.ai_rpm,
            rph=None,
            rpd=self.ai_rpd,
            message="Limite de resumos com IA atingido por hoje para este acesso. A busca híbrida continua livre!",
        )
        if self.ai_global_daily_cap > 0 and self._ai_global_uncached_today >= self.ai_global_daily_cap:
            raise HTTPException(
                status_code=429,
                detail="Cota diária gratuita de resumos com IA atingida. Os resultados da busca híbrida seguem disponíveis!",
            )
        return ip

    def record_uncached_ai_call(self) -> None:
        self._rollover_day_if_needed()
        self._ai_global_uncached_today += 1
