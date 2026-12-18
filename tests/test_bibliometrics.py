"""Unit tests for the 3-tier OpenAlex bibliometric enrichment pipeline."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import requests

from indexer.enrich_bibliometrics import (
    OpenAlexClient,
    clean_doi_for_lookup,
    enrich_bibliometrics,
    infer_evidence_tier,
    is_internal_naruhodo_link,
    is_tier3_candidate,
    recency_bucket,
    title_similarity,
)


class FakeResponse:
    def __init__(self, status_code: int, payload: dict[str, Any] | None = None, headers: dict[str, str] | None = None):
        self.status_code = status_code
        self._payload = payload or {}
        self.headers = headers or {}

    def json(self) -> dict[str, Any]:
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}", response=self)


class FakeOpenAlexSession:
    """Mocked requests.Session simulating OpenAlex /works responses."""

    def __init__(
        self,
        by_doi: dict[str, dict[str, Any]] | None = None,
        by_pmid: dict[str, dict[str, Any]] | None = None,
        by_pmcid: dict[str, dict[str, Any]] | None = None,
        by_search: dict[str, list[dict[str, Any]]] | None = None,
        fail_first_429: bool = False,
        bad_doi: str | None = None,
    ) -> None:
        self.by_doi = by_doi or {}
        self.by_pmid = by_pmid or {}
        self.by_pmcid = by_pmcid or {}
        self.by_search = by_search or {}
        self.fail_first_429 = fail_first_429
        self.bad_doi = bad_doi
        self.calls: list[dict[str, Any]] = []

    def get(self, url: str, params: dict[str, Any] | None = None, headers: dict[str, str] | None = None, timeout: float = 20.0):
        params = dict(params or {})
        self.calls.append({"url": url, "params": params, "headers": dict(headers or {})})

        if self.fail_first_429:
            self.fail_first_429 = False
            return FakeResponse(429, headers={"Retry-After": "0"})

        flt = params.get("filter")
        if flt:
            if flt.startswith("doi:"):
                raw_ids = flt[len("doi:") :].split("|")
                if self.bad_doi and any(self.bad_doi in x for x in raw_ids):
                    return FakeResponse(400)
                results = []
                for rid in raw_ids:
                    norm = rid.replace("https://doi.org/", "").casefold()
                    if norm in self.by_doi:
                        results.append(self.by_doi[norm])
                return FakeResponse(200, {"results": results})

            if flt.startswith("ids.pmid:"):
                raw_ids = flt[len("ids.pmid:") :].split("|")
                results = [self.by_pmid[p] for p in raw_ids if p in self.by_pmid]
                return FakeResponse(200, {"results": results})

            if flt.startswith("ids.pmcid:"):
                raw_ids = flt[len("ids.pmcid:") :].split("|")
                results = [self.by_pmcid[p] for p in raw_ids if p in self.by_pmcid]
                return FakeResponse(200, {"results": results})

        search_q = params.get("search")
        if search_q is not None:
            for key, works in self.by_search.items():
                if key.casefold() in search_q.casefold():
                    return FakeResponse(200, {"results": works})
            return FakeResponse(200, {"results": []})

        return FakeResponse(200, {"results": []})


def _make_oa_work(
    *,
    oa_id: str,
    title: str,
    year: int,
    journal: str,
    authors: list[str],
    field: str,
    doi: str | None = None,
    pmid: str | None = None,
    pmcid: str | None = None,
    work_type: str = "article",
    cited_by: int = 10,
    is_oa: bool = True,
    concepts: list[str] | None = None,
    study_designs: list[str] | None = None,
) -> dict[str, Any]:
    ids: dict[str, Any] = {"openalex": oa_id}
    if doi:
        ids["doi"] = f"https://doi.org/{doi}"
    if pmid:
        ids["pmid"] = f"https://pubmed.ncbi.nlm.nih.gov/{pmid}"
    if pmcid:
        ids["pmcid"] = f"https://www.ncbi.nlm.nih.gov/pmc/articles/{pmcid}"

    return {
        "id": oa_id,
        "doi": f"https://doi.org/{doi}" if doi else None,
        "ids": ids,
        "title": title,
        "display_name": title,
        "publication_year": year,
        "type": work_type,
        "primary_location": {"source": {"display_name": journal}},
        "locations": [],
        "open_access": {"is_oa": is_oa},
        "authorships": [{"author": {"display_name": a}} for a in authors],
        "cited_by_count": cited_by,
        "primary_topic": {"field": {"display_name": field}},
        "topics": [{"field": {"display_name": field}}],
        "concepts": [{"display_name": c, "level": 1, "score": 0.7} for c in (concepts or [])],
        "study_designs": [{"display_name": s} for s in (study_designs or [])],
        "mesh": [],
    }


def test_clean_doi_and_internal_naruhodo_filter():
    assert clean_doi_for_lookup("https://doi.org/10.3389/fpsyg.2021.775032/full") == "10.3389/fpsyg.2021.775032"
    assert clean_doi_for_lookup("10.1111/j.1460-9568.2008.06392.x/abstract") == "10.1111/j.1460-9568.2008.06392.x"
    assert clean_doi_for_lookup("10.1037%2Fa0012345") == "10.1037/a0012345"
    assert clean_doi_for_lookup("not-a-doi") is None

    assert is_internal_naruhodo_link("https://www.b9.com.br/12345/naruhodo-160-ciencia/")
    assert not is_internal_naruhodo_link("https://www.b9.com.br/shows/mamilos/mamilos-157/")
    assert not is_internal_naruhodo_link("https://www.nature.com/articles/nature12373")


def test_title_similarity_and_tier3_filtering():
    assert title_similarity(
        "Decision time as information in judgment and choice",
        "Decision Time as Information in Judgment and Choice!",
    ) == 1.0
    assert title_similarity(
        "Decision time as information in judgment and choice",
        "Decision time as information in human judgment and choice",
    ) >= 0.88
    assert title_similarity(
        "Decision time as information in judgment and choice",
        "Completely unrelated neuroscience paper on sleep",
    ) < 0.88

    # Scientific domains pass Tier-3 eligibility
    assert is_tier3_candidate(
        "Artigo: Decision time as information in judgment and choice",
        "https://www.sciencedirect.com/science/article/pii/S0749597814000521",
    )
    # YouTube, Wikipedia, news excluded
    assert not is_tier3_candidate(
        "Long descriptive YouTube video title about neuroscience and sleep",
        "https://www.youtube.com/watch?v=abcdef12345",
    )
    assert not is_tier3_candidate(
        "Long Wikipedia article title on cognitive psychology and memory",
        "https://en.wikipedia.org/wiki/Cognitive_psychology",
    )
    assert not is_tier3_candidate(
        "Long New York Times article about sleep deprivation in teenagers",
        "https://www.nytimes.com/2020/01/01/health/sleep.html",
    )
    # Academic title >= 30 chars on non-excluded domain passes
    assert is_tier3_candidate(
        "Longitudinal effects of mindfulness training on attention networks",
        "https://example-university.edu/papers/mindfulness.pdf",
    )
    # Short non-scientific title rejected
    assert not is_tier3_candidate(
        "Short title here",
        "https://example-university.edu/papers/short.pdf",
    )


def test_evidence_tier_classification():
    # Priority: meta_analysis > systematic_review > rct > observational > review > other
    assert infer_evidence_tier("A Systematic Review and Meta-Analysis of Sleep Interventions") == "meta_analysis"
    assert infer_evidence_tier("Sleep Interventions", study_designs=["Meta-Analysis"]) == "meta_analysis"
    assert infer_evidence_tier("A Systematic Review of Cognitive Biases in Medicine") == "systematic_review"
    assert infer_evidence_tier("Effects of Caffeine: A Randomized Controlled Trial") == "rct"
    assert infer_evidence_tier("Placebo-controlled double-blind trial of chamomile tea") == "rct"
    assert infer_evidence_tier("A 10-year prospective cohort study of coffee consumption") == "observational"
    assert infer_evidence_tier("Cross-sectional survey of adolescent sleep habits") == "observational"
    assert infer_evidence_tier("Neural Mechanisms of Memory", work_type="review") == "review"
    assert infer_evidence_tier("A Narrative Review of Evolutionary Psychology") == "review"
    assert infer_evidence_tier("Decision time as information in judgment and choice", work_type="article") == "other"


def test_recency_bucketing():
    assert recency_bucket(-5) is None
    assert recency_bucket(-1) == "0-2y"  # ahead-of-print clamped to 0
    assert recency_bucket(0) == "0-2y"
    assert recency_bucket(2) == "0-2y"
    assert recency_bucket(3) == "3-5y"
    assert recency_bucket(5) == "3-5y"
    assert recency_bucket(6) == "6-10y"
    assert recency_bucket(10) == "6-10y"
    assert recency_bucket(11) == "11-20y"
    assert recency_bucket(20) == "11-20y"
    assert recency_bucket(21) == "21-40y"
    assert recency_bucket(40) == "21-40y"
    assert recency_bucket(41) == "40+y"


def test_three_tier_waterfall_and_cache_idempotency(tmp_path: Path):
    rss_sample = [
        {
            "file_id": "160",
            "pub_date": "Mon, 26 Nov 2018 00:00:00 +0000",
            "content_encoded_html": """
            <p>REFERÊNCIAS</p>
            <p>Naruhodo #159 - Episódio anterior<br/>https://www.b9.com.br/99999/naruhodo-159-anterior/</p>
            <p>Meta-analysis of eating behavior<br/>https://link.springer.com/article/10.1007/s40519-018-0528-8/full</p>
            <p>Chamomile RCT paper<br/>https://pubmed.ncbi.nlm.nih.gov/29915926/</p>
            <p>PMC Observational Cohort<br/>https://www.ncbi.nlm.nih.gov/pmc/articles/PMC3182719/</p>
            <p>Artigo: Decision time as information in judgment and choice<br/>https://www.sciencedirect.com/science/article/pii/S0749597814000521</p>
            <p>Low similarity paper on sleep cycles<br/>https://www.sciencedirect.com/science/article/pii/S9999999999999999</p>
            <p>YouTube video explaining the topic in great detail<br/>https://www.youtube.com/watch?v=xyz123</p>
            """,
        },
        {
            "file_id": "300",
            "pub_date": "Mon, 26 Nov 2022 00:00:00 +0000",
            "content_encoded_html": """
            <p>REFERÊNCIAS</p>
            <p>Meta-analysis of eating behavior<br/>https://link.springer.com/article/10.1007/s40519-018-0528-8/full</p>
            """,
        },
    ]

    rss_path = tmp_path / "rss_full_notes.json"
    rss_path.write_text(json.dumps(rss_sample), encoding="utf-8")
    works_path = tmp_path / "works_metadata.json"
    stats_path = tmp_path / "science_stats.json"
    cache_path = tmp_path / ".openalex_cache.json"

    fake_session = FakeOpenAlexSession(
        by_doi={
            "10.1007/s40519-018-0528-8": _make_oa_work(
                oa_id="https://openalex.org/W1001",
                doi="10.1007/s40519-018-0528-8",
                title="A Meta-Analysis of Eating Behavior",
                year=2018,
                journal="Eating and Weight Disorders",
                authors=["Alice Silva", "Bob Souza"],
                field="Psychology",
                cited_by=42,
                is_oa=True,
            )
        },
        by_pmid={
            "29915926": _make_oa_work(
                oa_id="https://openalex.org/W1002",
                pmid="29915926",
                title="Chamomile Tea: A Randomized Controlled Trial",
                year=2015,
                journal="Journal of Clinical Sleep Medicine",
                authors=["Alice Silva"],
                field="Medicine",
                cited_by=18,
                is_oa=False,
            )
        },
        by_pmcid={
            "PMC3182719": _make_oa_work(
                oa_id="https://openalex.org/W1003",
                pmcid="PMC3182719",
                title="Longitudinal Cohort Study of Dietary Habits",
                year=2010,
                journal="PLOS ONE",
                authors=["Carol Lima"],
                field="Medicine",
                cited_by=55,
                is_oa=True,
            )
        },
        by_search={
            "Decision time as information in judgment and choice": [
                _make_oa_work(
                    oa_id="https://openalex.org/W1004",
                    title="Decision time as information in judgment and choice",
                    year=2014,
                    journal="Organizational Behavior and Human Decision Processes",
                    authors=["Dan Ariely"],
                    field="Psychology",
                    cited_by=99,
                    is_oa=False,
                )
            ],
            "Low similarity paper on sleep cycles": [
                _make_oa_work(
                    oa_id="https://openalex.org/W9999",
                    title="Totally Different Paper About Quantum Mechanics",
                    year=2012,
                    journal="Physics Letters",
                    authors=["Eve Quantum"],
                    field="Physics",
                )
            ],
        },
    )
    client = OpenAlexClient(session=fake_session, min_request_interval=0.0, backoff_base=0.0)

    works_doc_1, stats_doc_1 = enrich_bibliometrics(
        rss_notes_path=rss_path,
        works_out_path=works_path,
        stats_out_path=stats_path,
        cache_path=cache_path,
        client=client,
        max_workers=2,
        verbose=False,
    )

    # Verify internal Naruhodo link was excluded
    assert all("naruhodo-159" not in k for k in works_doc_1["works"])
    assert stats_doc_1["summary"]["excluded_internal_links"] == 1
    assert stats_doc_1["summary"]["total_references"] == 7  # 6 in ep160 + 1 in ep300
    assert stats_doc_1["summary"]["unique_works"] == 6
    assert stats_doc_1["summary"]["enriched_papers"] == 4

    # Verify 3-tier waterfall counts
    assert works_doc_1["summary"] == {
        "total_unique_works": 6,
        "matched_doi": 1,
        "matched_pmid": 2,
        "matched_title": 1,
        "unmatched": 2,
    }

    # Verify DOI match + multi-episode aggregation
    doi_work = works_doc_1["works"]["doi:10.1007/s40519-018-0528-8/full"]
    assert doi_work["match_method"] == "exact_doi"
    assert doi_work["evidence_tier"] == "meta_analysis"
    assert doi_work["episodes"] == ["160", "300"]

    # Verify PMID & PMCID Tier 2 matches
    assert works_doc_1["works"]["pmid:29915926"]["match_method"] == "exact_pmid"
    assert works_doc_1["works"]["pmid:29915926"]["evidence_tier"] == "rct"
    pmc_work = works_doc_1["works"]["url:https://ncbi.nlm.nih.gov/pmc/articles/PMC3182719"]
    assert pmc_work["match_method"] == "exact_pmid"
    assert pmc_work["evidence_tier"] == "observational"

    # Verify Tier 3 similarity acceptance & rejection
    t3_hit = works_doc_1["works"]["pii:S0749597814000521"]
    assert t3_hit["match_method"] == "title_match"
    assert t3_hit["openalex_id"] == "https://openalex.org/W1004"

    t3_miss = works_doc_1["works"]["pii:S9999999999999999"]
    assert t3_miss["match_method"] == "unmatched"
    assert t3_miss["openalex_id"] is None

    # Verify YouTube was never queried in Tier 3
    search_queries = [c["params"]["search"] for c in fake_session.calls if "search" in c["params"]]
    assert all("YouTube" not in q for q in search_queries)

    # Verify polite User-Agent header sent on all requests
    assert len(fake_session.calls) > 0
    assert all("naruhodo-research/1.0" in c["headers"].get("User-Agent", "") for c in fake_session.calls)

    # Verify science_stats aggregations
    # Recency ages:
    #   W1001 (2018) in ep 160 (2018 -> 0y -> 0-2y) and ep 300 (2022 -> 4y -> 3-5y)
    #   W1002 (2015) in ep 160 (2018 -> 3y -> 3-5y)
    #   W1003 (2010) in ep 160 (2018 -> 8y -> 6-10y)
    #   W1004 (2014) in ep 160 (2018 -> 4y -> 3-5y)
    recency_map = {r["age_bucket"]: r["count"] for r in stats_doc_1["recency_histogram"]}
    assert recency_map["0-2y"] == 1
    assert recency_map["3-5y"] == 3
    assert recency_map["6-10y"] == 1

    assert stats_doc_1["top_authors"][0] == {"name": "Alice Silva", "count": 2}
    disc_map = {d["name"]: d["count"] for d in stats_doc_1["top_disciplines"]}
    assert disc_map == {"Medicine": 2, "Psychology": 2}
    assert stats_doc_1["papers_per_year"] == [
        {"year": 2010, "count": 1},
        {"year": 2014, "count": 1},
        {"year": 2015, "count": 1},
        {"year": 2018, "count": 1},
    ]

    # --- Cache idempotency check: second run must make ZERO HTTP calls ---
    calls_before = len(fake_session.calls)
    works_doc_2, stats_doc_2 = enrich_bibliometrics(
        rss_notes_path=rss_path,
        works_out_path=works_path,
        stats_out_path=stats_path,
        cache_path=cache_path,
        client=client,
        max_workers=2,
        verbose=False,
    )
    assert len(fake_session.calls) == calls_before
    assert works_doc_2 == works_doc_1
    assert stats_doc_2 == stats_doc_1


def test_client_retry_on_429_and_bisect_on_400():
    good_work = _make_oa_work(
        oa_id="https://openalex.org/W2001",
        doi="10.1000/good",
        title="Good Paper",
        year=2020,
        journal="Nature",
        authors=["Author A"],
        field="Biology",
    )
    fake_session = FakeOpenAlexSession(
        by_doi={"10.1000/good": good_work},
        fail_first_429=True,
        bad_doi="10.1000/bad",
    )
    client = OpenAlexClient(session=fake_session, min_request_interval=0.0, backoff_base=0.0)

    # First call hits 429 then retries -> 400 on combined batch -> bisects and recovers 10.1000/good
    found = client.batch_lookup_dois(["10.1000/good", "10.1000/bad"])
    assert "10.1000/good" in found
    assert found["10.1000/good"]["openalex_id"] == "https://openalex.org/W2001"
    assert "10.1000/bad" not in found
