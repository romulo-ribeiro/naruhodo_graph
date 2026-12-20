"""Tests for anti-scraping transcript protection and on-demand OpenRouter AI search advisor."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from indexer.build_index import index_corpus
from indexer.catalog import CatalogRecording
from search.ai_search import OpenRouterSearchAdvisor
from search.api import create_app
from search.engine import SearchEngine
from search.security import AntiScraperGuard
from tests.test_index import FakeEmbedder


def _build_fixture(tmp_path: Path) -> tuple[Path, FakeEmbedder]:
    db_path = tmp_path / "sec.db"
    tr_dir = tmp_path / "tr"
    tr_dir.mkdir()
    tr_347 = {
        "number": 347,
        "title": "Naruhodo #347 - PNL tem base científica? - Parte 2 de 2",
        "guid": "guid-347",
        "sha256": "d" * 64,
        "duration": 2600.0,
        "provenance": "ASR: whisperx/large-v3",
        "segments": [
            {"start": 1165.0, "end": 1245.0, "text": ("O método galinha ou protocolo galinha começa com gratidão e atividade física segundo evidências. " * 6).strip(), "speaker": "SPEAKER_00"},
            {"start": 1480.0, "end": 1560.0, "text": ("No protocolo galinha também entram lazer, inspiração e novidade para ampliar repertório. " * 6).strip(), "speaker": "SPEAKER_00"},
            {"start": 1820.0, "end": 1900.0, "text": ("Por fim o protocolo galinha fecha com humildade e alteridade baseada em ciência aberta. " * 6).strip(), "speaker": "SPEAKER_00"},
        ],
    }
    (tr_dir / "347.json").write_text(json.dumps(tr_347), encoding="utf-8")
    recs = [
        CatalogRecording(
            guid="guid-347",
            episode_number=347,
            title=tr_347["title"],
            graph_node_id=346,
            pub_date="Mon, 15 Aug 2022",
            show_note_url="https://example.com/347",
            media_url="https://example.com/347.mp3",
            notes_html="<p>REFERÊNCIAS</p><p>PNL review<br/>https://doi.org/10.1000/pnl</p>",
        )
    ]
    emb = FakeEmbedder()
    index_corpus(db_path, recs, tr_dir, emb)
    return db_path, emb


def test_anti_scraper_low_signal_bot_ua_rate_and_episode_cap(tmp_path: Path):
    db_path, emb = _build_fixture(tmp_path)
    guard = AntiScraperGuard(
        search_rpm=4,
        search_rph=20,
        search_rpd=50,
        max_passages_per_ep_day=1,
        max_unique_passages_day=20,
        block_bot_ua=True,
    )
    app = create_app(
        SearchEngine(db_path, embedder=emb),
        data_dir=tmp_path,
        security_guard=guard,
    )
    client = TestClient(app)

    # 1. Bot User-Agent blocked with 403
    bot_res = client.get(
        "/api/search",
        params={"q": "protocolo galinha"},
        headers={"X-Forwarded-For": "203.0.113.10", "User-Agent": "python-requests/2.31.0"},
    )
    assert bot_res.status_code == 403

    # 2. Low-signal wildcard / stopword harvesting queries return empty
    human_headers = {"X-Forwarded-For": "203.0.113.20", "User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"}
    for bad_q in ("*", "de", "a", "o de"):
        r = client.get("/api/search", params={"q": bad_q}, headers=human_headers)
        assert r.status_code == 200
        assert r.json()["passages"] == []

    # 3. Per-episode unique passage cap limits harvested moments per episode (1 max here)
    ip2_headers = {"X-Forwarded-For": "203.0.113.21", "User-Agent": "Mozilla/5.0"}
    r1 = client.get("/api/search", params={"q": "protocolo galinha"}, headers=ip2_headers)
    assert r1.status_code == 200
    p0 = r1.json()["passages"][0]
    assert len(p0["excerpt"]) <= 240
    assert len(p0.get("other_moments") or []) == 0  # capped at 1 total unique moment for this episode

    # 4. Burst rate limit triggers 429 on 5th call within 60s
    for _ in range(3):
        assert client.get("/api/search", params={"q": "protocolo galinha"}, headers=ip2_headers).status_code == 200
    r_limited = client.get("/api/search", params={"q": "protocolo galinha"}, headers=ip2_headers)
    assert r_limited.status_code == 429


def test_ai_search_advisor_grounded_validation_caching_and_missing_key(tmp_path: Path):
    db_path, emb = _build_fixture(tmp_path)

    # 1. Missing API key degrades cleanly without 500
    advisor_no_key = OpenRouterSearchAdvisor(tmp_path / "ai1.db", api_key="")
    client_no_key = TestClient(
        create_app(SearchEngine(db_path, embedder=emb), data_dir=tmp_path, ai_advisor=advisor_no_key)
    )
    res_nk = client_no_key.get("/api/search/ai", params={"q": "protocolo galinha"})
    assert res_nk.status_code == 200
    assert res_nk.json()["available"] is False
    assert res_nk.json()["reason"] == "missing_key"

    # 2. Grounded advisor strips hallucinated CIDs and caches in SQLite (1 upstream call for 2 requests)
    calls = {"count": 0}

    class MockAdvisor(OpenRouterSearchAdvisor):
        def _call_openrouter(self, model: str, user_payload: str) -> tuple[str, str]:
            calls["count"] += 1
            payload = {
                "summary_pt": "O protocolo galinha é apresentado no #347 reunindo gratidão, atividade física, lazer, inspiração, novidade, humildade e alteridade.",
                "recommended": [
                    {"cid": "ep347_m0", "reason_pt": "Apresenta os pilares do protocolo galinha."},
                    {"cid": "ep999_fake", "reason_pt": "Alucinação que deve ser descartada."},
                ],
            }
            return json.dumps(payload), "mock/free"

    advisor = MockAdvisor(tmp_path / "ai2.db", api_key="sk-or-test")
    guard = AntiScraperGuard(ai_rpm=5, ai_rpd=5, ai_global_daily_cap=1, block_bot_ua=False)
    client = TestClient(
        create_app(
            SearchEngine(db_path, embedder=emb),
            data_dir=tmp_path,
            ai_advisor=advisor,
            security_guard=guard,
        )
    )

    h = {"X-Forwarded-For": "203.0.113.55", "User-Agent": "Mozilla/5.0"}
    first = client.get("/api/search/ai", params={"q": "protocolo galinha"}, headers=h)
    assert first.status_code == 200
    d1 = first.json()
    assert d1["available"] is True
    assert d1["cached"] is False
    assert len(d1["recommended"]) == 1  # ep999_fake was rejected!
    assert d1["recommended"][0]["episode_number"] == 347
    assert calls["count"] == 1

    # Second call hits SQLite cache (0 upstream calls, does not hit global uncached cap!)
    second = client.get("/api/search/ai", params={"q": "protocolo galinha"}, headers=h)
    assert second.status_code == 200
    assert second.json()["cached"] is True
    assert calls["count"] == 1

    # Different uncached query hits global daily cap (set to 1) -> 429
    third = client.get("/api/search/ai", params={"q": "gratidão atividade física"}, headers=h)
    assert third.status_code == 429


def test_query_max_length_atlas_and_trilha_hardening(tmp_path: Path):
    db_path, emb = _build_fixture(tmp_path)
    guard = AntiScraperGuard(
        search_rpm=3,
        search_rph=20,
        search_rpd=50,
        max_passages_per_ep_day=1,
        max_unique_passages_day=20,
        block_bot_ua=True,
    )
    app = create_app(
        SearchEngine(db_path, embedder=emb),
        data_dir=tmp_path,
        security_guard=guard,
    )
    client = TestClient(app)

    # /api/health must not expose full filesystem path
    h_json = client.get("/api/health").json()
    assert "/" not in h_json["db"]
    assert h_json["db"] == db_path.name

    human = {"X-Forwarded-For": "203.0.113.40", "User-Agent": "Mozilla/5.0"}
    too_long = "a" * 201
    for path in ("/api/search", "/api/search/ai", "/api/trilha", "/api/atlas"):
        r = client.get(path, params={"q": too_long}, headers=human)
        assert r.status_code == 422, f"{path} returned {r.status_code}"

    # /api/atlas?q=... enforces bot UA blocking and rate limiting
    bot = {"X-Forwarded-For": "203.0.113.41", "User-Agent": "python-requests/2.31.0"}
    assert client.get("/api/atlas", params={"q": "protocolo galinha"}, headers=bot).status_code == 403
    for _ in range(3):
        assert client.get("/api/atlas", params={"q": "protocolo galinha"}, headers=human).status_code == 200
    assert client.get("/api/atlas", params={"q": "protocolo galinha"}, headers=human).status_code == 429

    # /api/trilha rejects low-signal queries and counts clips against per-episode unique-passage cap (incl. cache hits)
    tr_ip = {"X-Forwarded-For": "203.0.113.42", "User-Agent": "Mozilla/5.0"}
    assert client.get("/api/trilha", params={"q": "*"}, headers=tr_ip).json()["clips"] == []
    assert client.get("/api/trilha", params={"q": "de"}, headers=tr_ip).json()["clips"] == []

    # Fresh trilha call records clip in ep budget; different ip already maxed by /api/search gets 0 clips from cache
    t_ip2 = {"X-Forwarded-For": "203.0.113.43", "User-Agent": "Mozilla/5.0"}
    t1 = client.get("/api/trilha", params={"q": "protocolo galinha"}, headers=t_ip2).json()
    assert len(t1["clips"]) == 1
    assert t1["episode_count"] == 1

    # Different query hitting same episode on cached trilha/search budget stays capped at 1 unique passage
    s_ip = {"X-Forwarded-For": "203.0.113.44", "User-Agent": "Mozilla/5.0"}
    guard2 = AntiScraperGuard(search_rpm=10, max_passages_per_ep_day=1, block_bot_ua=False)
    c2 = TestClient(create_app(SearchEngine(db_path, embedder=emb), data_dir=tmp_path, security_guard=guard2))
    # Consume episode 347 budget via /api/search first
    s_res = c2.get("/api/search", params={"q": "protocolo galinha gratidão"}, headers=s_ip).json()
    assert len(s_res["passages"]) == 1
    # Prime trilha cache with another IP
    other_ip = {"X-Forwarded-For": "203.0.113.45", "User-Agent": "Mozilla/5.0"}
    assert len(c2.get("/api/trilha", params={"q": "protocolo galinha humildade"}, headers=other_ip).json()["clips"]) == 1
    # Cached trilha hit for s_ip must drop the clip from ep 347 if it is a different 20s moment
    t_cached = c2.get("/api/trilha", params={"q": "protocolo galinha humildade"}, headers=s_ip).json()
    assert len(t_cached["clips"]) <= 1
    assert t_cached["episode_count"] == len(t_cached["clips"])
    assert len(guard2._ip_ep_passages["203.0.113.44"]["347"]) <= 1


def test_public_mode_allowlist_cors_docs_and_security_headers(tmp_path: Path):
    db_path, emb = _build_fixture(tmp_path)
    app = create_app(
        SearchEngine(db_path, embedder=emb),
        data_dir=tmp_path,
        public_mode=True,
    )
    client = TestClient(app)

    # Docs and non-public routes return 404
    for blocked in ("/docs", "/openapi.json", "/redoc", "/api/atlas", "/api/recording/347", "/api/graph/layers"):
        r = client.get(blocked)
        assert r.status_code == 404, f"{blocked} expected 404, got {r.status_code}"
        assert r.headers.get("x-content-type-options") == "nosniff"
        assert r.headers.get("referrer-policy") == "strict-origin-when-cross-origin"

    # Allowed public endpoints respond 200
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/search", params={"q": "protocolo galinha"}).status_code == 200
    assert client.get("/api/trilha", params={"q": "protocolo galinha"}).status_code == 200

    # Strict CORS: allowed Cloudflare Pages origin succeeds; unknown origin omitted
    ok_cors = client.get(
        "/api/health",
        headers={"Origin": "https://naruhodo-10-anos.pages.dev"},
    )
    assert ok_cors.headers.get("access-control-allow-origin") == "https://naruhodo-10-anos.pages.dev"

    preview_cors = client.get(
        "/api/health",
        headers={"Origin": "https://abc123.naruhodo-10-anos.pages.dev"},
    )
    assert preview_cors.headers.get("access-control-allow-origin") == "https://abc123.naruhodo-10-anos.pages.dev"

    bad_cors = client.get(
        "/api/health",
        headers={"Origin": "https://evil.example.com"},
    )
    assert "access-control-allow-origin" not in bad_cors.headers


def test_guard_prunes_stale_buckets_and_caps_tracked_ips():
    from collections import deque
    import time

    guard = AntiScraperGuard(max_tracked_ips=2, search_rpm=10, search_rpd=10)
    stale_ts = time.monotonic() - 90000.0
    guard._search_hits["198.51.100.1"] = deque([stale_ts])
    guard._ai_hits["198.51.100.2"] = deque([stale_ts])
    guard._day_key = "1999-01-01"
    guard._rollover_day_if_needed()
    assert "198.51.100.1" not in guard._search_hits
    assert "198.51.100.2" not in guard._ai_hits

    # Cap eviction bounds memory strictly
    guard._check_windows(guard._search_hits, "198.51.100.10", rpm=5, rph=10, rpd=20, message="lim")
    guard._check_windows(guard._search_hits, "198.51.100.11", rpm=5, rph=10, rpd=20, message="lim")
    guard._check_windows(guard._search_hits, "198.51.100.12", rpm=5, rph=10, rpd=20, message="lim")
    assert len(guard._search_hits) <= 2
