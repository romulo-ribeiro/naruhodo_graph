"""3-tier OpenAlex bibliometric enrichment pipeline for Naruhodo show notes.

Parses all show notes in ``data/rss_full_notes.json`` via ``indexer.notes``,
excludes internal Naruhodo links on ``b9.com.br``, enriches unique external
references via the free OpenAlex API using a 3-tier waterfall:

  - Tier 1: Batch DOI lookup (``match_method="exact_doi"``)
  - Tier 2: Batch PMID & PMCID lookup (``match_method="exact_pmid"``)
  - Tier 3: Concurrent title search with >= 0.88 normalized similarity
    (``match_method="title_match"``)

Persists an incremental cache (``data/.openalex_cache.json``) so re-runs are
instant and idempotent, and writes ``data/works_metadata.json`` and
``data/science_stats.json`` conforming to ``docs/CONTRACTS.md``.
"""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
import json
import os
from pathlib import Path
import re
import threading
import time
from typing import Any
import unicodedata
from urllib.parse import unquote, urlparse

import requests

from indexer.notes import PUBMED_RE, ParsedReference, extract_doi, parse_references_from_html


ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_RSS_NOTES_PATH = ROOT_DIR / "data" / "rss_full_notes.json"
DEFAULT_CACHE_PATH = ROOT_DIR / "data" / ".openalex_cache.json"
DEFAULT_WORKS_OUT_PATH = ROOT_DIR / "data" / "works_metadata.json"
DEFAULT_STATS_OUT_PATH = ROOT_DIR / "data" / "science_stats.json"

OPENALEX_API_URL = "https://api.openalex.org/works"
USER_AGENT = "naruhodo-research/1.0 (mailto:research@naruhodo-local.example)"
OPENALEX_SELECT = (
    "id,doi,ids,title,display_name,publication_year,type,primary_location,"
    "locations,open_access,authorships,cited_by_count,concepts,primary_topic,"
    "topics,mesh,study_designs"
)
BATCH_SIZE = 40
TITLE_SIMILARITY_THRESHOLD = 0.88
CACHE_FLUSH_EVERY = 50
MAX_AUTHORS_PER_WORK = 25

PMCID_RE = re.compile(r"\bPMC(\d+)\b", re.IGNORECASE)
YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")
VALID_DOI_RE = re.compile(r"^10\.\d{4,9}/[^\s|,]+$", re.IGNORECASE)
DOI_PATH_SUFFIX_RE = re.compile(
    r"(?:/(?:full/html|full/xml|full|abstract|pdf|epdf|html|meta|references|metrics|summary|suppl|asset))+$",
    re.IGNORECASE,
)
TITLE_PREFIX_NOISE_RE = re.compile(
    r"^(?:REFER[EÊ]NCIAS?|ARTIGO\s*\d*|ESTUDO\s*\d*|PAPER\s*\d*|LIVRO\s*\d*|FONTE|LINK|TEXTO|PDF|\[PDF\]|\(PDF\))\s*[:\-–—]?\s*",
    re.IGNORECASE,
)
NON_ACADEMIC_TITLE_PREFIX_RE = re.compile(
    r"^(?:podcasts?\s+das\s+#?minas|naruhodo\s*#|epis[oó]dio\s*#|arigatou\s+especial|"
    r"voc[eê]\s+sabia\s+que\s+pode\s+ajudar|apoie\s+o\s+naruhodo|sobre\s+o\s+epis[oó]dio|"
    r"exemplo\s+(?:gringo|brazuca)|coment[aá]rio\s+do|resposta\s+do\s+altay|"
    r"comprova\s*:|v[ií]deo\s*:|canal\s+|ig\s+nobel\s+prize\s*-\s*categoria)",
    re.IGNORECASE,
)

SCIENTIFIC_DOMAINS: tuple[str, ...] = (
    "sciencedirect",
    "springer",
    "nature.com",
    "wiley",
    "sagepub",
    "tandfonline",
    "oup.com",
    "plos",
    "frontiersin",
    "ncbi",
    "pubmed",
    "jstor",
    "apa.org",
    "scielo",
    "mdpi",
    "bmj",
    "thelancet",
    "cell.com",
    "pnas",
    "arxiv",
    "biorxiv",
    "medrxiv",
    "psyarxiv",
    "cambridge.org",
    "annualreviews",
    "jamanetwork",
    "science.org",
    "sciencemag",
    "researchgate",
    "royalsocietypublishing",
    "taylorfrancis",
    "nejm.org",
    "cochranelibrary",
    "biomedcentral",
    "springeropen",
    "elifesciences",
    "peerj",
    "proquest",
    "ssrn",
    "osf.io",
    "ieee",
    "acm.org",
    "karger",
    "liebertpub",
    "lww.com",
    "ahajournals",
    "jneurosci",
    "oxfordjournals",
    "degruyter",
    "brill",
    "emerald",
    "hindawi",
    "dovepress",
    "cureus",
    "f1000research",
    "aps.org",
    "acs.org",
    "rsc.org",
    "iopscience",
    "sci-hub",
    "semanticscholar",
    "europepmc",
    "psychiatrist.com",
    "guilford",
    "hogrefe",
    "thieme",
    "worldscientific",
    "diabetesjournals",
    "physiology.org",
    "jimmunol",
    "jbc.org",
    "aacrjournals",
    "mitpress",
    "uchicago.edu",
    "ingentaconnect",
    "biologists.org",
    "aappublications.org",
    "eric.ed.gov",
    "bvsalud.org",
    "academia.edu",
    "muse.jhu.edu",
    "citeseerx",
    "core.ac.uk",
    "escholarship.org",
    "diva-portal.org",
    "scholarlypublishingcollective.org",
    "elsevier.com",
    "sciepub.com",
    "jaoa.org",
)

NON_SCIENTIFIC_DOMAINS: tuple[str, ...] = (
    "youtube.com",
    "youtu.be",
    "wikipedia.org",
    "wikimedia.org",
    "spotify.com",
    "soundcloud.com",
    "mixcloud.com",
    "twitter.com",
    "x.com",
    "facebook.com",
    "instagram.com",
    "tiktok.com",
    "reddit.com",
    "linkedin.com",
    "9gag.com",
    "amazon.",
    "goodreads.com",
    "imdb.com",
    "netflix.com",
    "globo.com",
    "g1.globo",
    "folha.uol",
    "uol.com.br",
    "estadao.com.br",
    "abril.com.br",
    "bbc.com",
    "bbc.co.uk",
    "nytimes.com",
    "theguardian.com",
    "washingtonpost.com",
    "cnn.com",
    "forbes.com",
    "wired.com",
    "theatlantic.com",
    "newyorker.com",
    "economist.com",
    "medium.com",
    "substack.com",
    "ted.com",
    "b9.com.br",
    "exame.com",
    "elpais.com",
    "nexojornal.com.br",
    "revistagalileu",
    "terra.com.br",
    "r7.com",
    "vice.com",
    "vox.com",
    "buzzfeed.com",
    "huffpost",
    "slate.com",
    "salon.com",
    "quartz.com",
    "qz.com",
    "businessinsider",
    "bloomberg.com",
    "reuters.com",
    "apnews.com",
    "npr.org",
    "pbs.org",
    "vimeo.com",
    "dailymotion",
    "twitch.tv",
    "apple.com",
    "books.google",
    "quatrode15",
    "deviante.com.br",
    "dragoesdegaragem",
    "scicast",
    "mamilos",
    "jovemnerd",
    "xadrezverbal",
    "blogspot.",
    "wordpress.com",
    "tumblr.com",
    "pinterest.",
    "flickr.com",
    "bit.ly",
    "tinyurl",
    "goo.gl",
    "t.co",
    "gate.sc",
    "anchor.fm",
    "simplecast",
    "podbean",
    "deezer",
    "psychologytoday.com",
    "verywellmind.com",
    "healthline.com",
    "webmd.com",
    "mayoclinic.org",
    "britannica.com",
    "scientificamerican.com",
    "newscientist.com",
    "popsci.com",
    "livescience.com",
    "sciencedaily.com",
    "phys.org",
    "eurekalert.org",
    "smithsonianmag.com",
    "nationalgeographic.com",
    "theconversation.com",
    "aeon.co",
    "nautil.us",
    "quantamagazine.org",
    "statnews.com",
    "iflscience.com",
    "gizmodo",
    "theverge",
    "techcrunch",
    "arstechnica",
    "mashable",
    "cnet.com",
    "engadget",
    "hypescience.com",
    "canaltech.com.br",
    "meioemensagem.com.br",
)

EVIDENCE_TIER_LABELS: tuple[tuple[str, str], ...] = (
    ("meta_analysis", "Meta-análise"),
    ("systematic_review", "Revisão sistemática"),
    ("rct", "Ensaio clínico randomizado (RCT)"),
    ("observational", "Estudo observacional / coorte"),
    ("review", "Revisão de literatura"),
    ("other", "Outros estudos empíricos / artigos"),
)

RECENCY_BUCKETS: tuple[str, ...] = (
    "0-2y",
    "3-5y",
    "6-10y",
    "11-20y",
    "21-40y",
    "40+y",
)

META_ANALYSIS_RE = re.compile(
    r"\b(?:meta[\s-]?analy(?:sis|ses|tic)|meta[\s-]?an[aá]lise|umbrella\s+review)\b",
    re.IGNORECASE,
)
SYSTEMATIC_REVIEW_RE = re.compile(
    r"\b(?:systematic\s+(?:literature\s+)?review|revis[aã]o\s+sistem[aá]tica|cochrane|scoping\s+review|prisma)\b",
    re.IGNORECASE,
)
RCT_RE = re.compile(
    r"\b(?:randomi[sz]ed\s+(?:controlled\s+|clinical\s+)?trial|double[\s-]?blind|"
    r"placebo[\s-]?controlled|ensaio\s+cl[ií]nico\s+randomizado|rct)\b",
    re.IGNORECASE,
)
OBSERVATIONAL_RE = re.compile(
    r"\b(?:cohort\s+stud(?:y|ies)|longitudinal\s+(?:stud(?:y|ies)|analysis|cohort|follow[\s-]?up)|"
    r"cross[\s-]?sectional|case[\s-]?control|observational\s+stud(?:y|ies)|"
    r"epidemiolog(?:ical|y)\s+stud(?:y|ies)|prospective\s+(?:cohort|stud(?:y|ies))|"
    r"retrospective\s+(?:cohort|stud(?:y|ies))|"
    r"estudo\s+(?:de\s+coorte|longitudinal|transversal|observacional))\b",
    re.IGNORECASE,
)
REVIEW_RE = re.compile(
    r"\b(?:literature\s+review|narrative\s+review|critical\s+review|state\s+of\s+the\s+art|"
    r"a\s+review|review\s+of|annual\s+review|revis[aã]o\s+de\s+literatura|revis[aã]o\s+narrativa)\b",
    re.IGNORECASE,
)


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_path, path)


def _episode_sort_key(file_id: str) -> tuple[int, int, str]:
    if file_id.isdigit():
        return (0, int(file_id), file_id)
    return (1, 0, file_id)


def parse_episode_year(pub_date: str | None) -> int | None:
    if not pub_date:
        return None
    try:
        return parsedate_to_datetime(pub_date).year
    except Exception:
        m = YEAR_RE.search(str(pub_date))
        return int(m.group(1)) if m else None


def is_internal_naruhodo_link(url: str | None) -> bool:
    """Return True for internal Naruhodo episode/show links hosted on b9.com.br."""
    if not url:
        return False
    low = url.strip().casefold()
    host = (urlparse(low).netloc or "").casefold()
    return "b9.com.br" in host and "naruhodo" in low


def clean_doi_for_lookup(doi: str | None) -> str | None:
    """Normalize a raw DOI string for OpenAlex exact DOI filtering."""
    if not doi:
        return None
    val = unquote(doi.strip())
    val = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", val, flags=re.IGNORECASE)
    val = val.split("#", 1)[0].split("?", 1)[0]
    val = DOI_PATH_SUFFIX_RE.sub("", val)
    val = val.strip().rstrip(".,;:)/").casefold()
    if not VALID_DOI_RE.match(val):
        return None
    return val


def extract_pmid(canonical_key: str, target_url: str | None) -> str | None:
    if canonical_key.startswith("pmid:"):
        digits = canonical_key.split(":", 1)[1].strip()
        if digits.isdigit():
            return digits
    if target_url:
        m = PUBMED_RE.search(target_url)
        if m:
            return m.group(1)
    return None


def extract_pmcid(target_url: str | None) -> str | None:
    if not target_url:
        return None
    m = PMCID_RE.search(target_url)
    if m:
        return f"PMC{m.group(1)}"
    return None


def clean_candidate_title(display_text: str | None) -> str:
    if not display_text:
        return ""
    text = re.sub(r"\s+", " ", display_text).strip()
    if text.lower().startswith(("http://", "https://")):
        return ""
    # Strip repeated label prefixes (e.g. "REFERÊNCIA Artigo: ...")
    for _ in range(3):
        updated = TITLE_PREFIX_NOISE_RE.sub("", text).strip(" -–—:•*")
        if updated == text:
            break
        text = updated
    return text


def normalize_title_for_match(text: str | None) -> str:
    if not text:
        return ""
    cleaned = re.sub(r"<[^>]+>", " ", text)
    cleaned = cleaned.replace("&", " and ")
    decomposed = unicodedata.normalize("NFKD", cleaned.casefold())
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(re.findall(r"[a-z0-9]+", stripped))


def title_similarity(a: str | None, b: str | None) -> float:
    na = normalize_title_for_match(a)
    nb = normalize_title_for_match(b)
    if not na or not nb:
        return 0.0
    return SequenceMatcher(None, na, nb).ratio()


def is_tier3_candidate(display_text: str | None, target_url: str | None) -> bool:
    """Return True if an unmatched reference should be queried by title in OpenAlex."""
    title = clean_candidate_title(display_text)
    if not title or len(title) < 15:
        return False
    if NON_ACADEMIC_TITLE_PREFIX_RE.match(title):
        return False

    url_low = (target_url or "").strip().casefold()
    host = (urlparse(url_low).netloc or "").casefold()
    if host.startswith("www."):
        host = host[4:]

    if host and any(dom in host for dom in SCIENTIFIC_DOMAINS):
        return True

    if host and any(dom in host or dom in url_low for dom in NON_SCIENTIFIC_DOMAINS):
        return False

    return len(title) >= 30


def infer_evidence_tier(
    title: str | None,
    work_type: str | None = None,
    concepts: list[str] | None = None,
    study_designs: list[str] | None = None,
    mesh: list[str] | None = None,
) -> str:
    """Classify a paper into an evidence-hierarchy tier."""
    title_str = title or ""
    wtype = (work_type or "").strip().casefold()
    tags = {
        t.strip().casefold()
        for t in (*(concepts or []), *(study_designs or []), *(mesh or []))
        if isinstance(t, str) and t.strip()
    }

    if META_ANALYSIS_RE.search(title_str) or "meta-analysis" in tags or "meta analysis" in tags:
        return "meta_analysis"

    if (
        SYSTEMATIC_REVIEW_RE.search(title_str)
        or "systematic review" in tags
        or "scoping review" in tags
    ):
        return "systematic_review"

    if (
        RCT_RE.search(title_str)
        or "randomized controlled trial" in tags
        or "randomised controlled trial" in tags
        or "randomized clinical trial" in tags
    ):
        return "rct"

    if (
        OBSERVATIONAL_RE.search(title_str)
        or bool(
            tags
            & {
                "cohort study",
                "cohort studies",
                "longitudinal study",
                "longitudinal studies",
                "cross-sectional study",
                "cross-sectional studies",
                "case-control study",
                "case-control studies",
                "observational study",
                "prospective studies",
                "retrospective studies",
            }
        )
    ):
        return "observational"

    if wtype == "review" or REVIEW_RE.search(title_str) or "review" in tags:
        return "review"

    return "other"


def recency_bucket(study_age: int) -> str | None:
    """Bucket study age (episode_pub_year - paper_pub_year) into histogram intervals."""
    if study_age < -2:
        return None
    age = max(0, study_age)
    if age <= 2:
        return "0-2y"
    if age <= 5:
        return "3-5y"
    if age <= 10:
        return "6-10y"
    if age <= 20:
        return "11-20y"
    if age <= 40:
        return "21-40y"
    return "40+y"


def normalize_openalex_work(raw_work: dict[str, Any]) -> dict[str, Any]:
    """Extract a compact, normalized metadata dict from an OpenAlex work object."""
    ids = raw_work.get("ids") or {}

    raw_doi = raw_work.get("doi") or ids.get("doi")
    norm_doi = clean_doi_for_lookup(raw_doi) if raw_doi else None

    raw_pmid = ids.get("pmid")
    norm_pmid = None
    if raw_pmid:
        m = re.search(r"(\d+)", str(raw_pmid))
        if m:
            norm_pmid = m.group(1)

    raw_pmcid = ids.get("pmcid")
    norm_pmcid = extract_pmcid(str(raw_pmcid)) if raw_pmcid else None

    title = (raw_work.get("title") or raw_work.get("display_name") or "").strip()

    journal: str | None = None
    primary_loc = raw_work.get("primary_location") or {}
    primary_src = primary_loc.get("source") or {}
    if isinstance(primary_src, dict) and primary_src.get("display_name"):
        journal = str(primary_src["display_name"]).strip()
    if not journal:
        for loc in raw_work.get("locations") or []:
            src = (loc or {}).get("source") or {}
            if isinstance(src, dict) and src.get("display_name"):
                journal = str(src["display_name"]).strip()
                break

    authors: list[str] = []
    seen_authors: set[str] = set()
    for auth in (raw_work.get("authorships") or [])[:MAX_AUTHORS_PER_WORK]:
        name = ((auth or {}).get("author") or {}).get("display_name")
        if name:
            clean_name = str(name).strip()
            if clean_name and clean_name not in seen_authors:
                seen_authors.add(clean_name)
                authors.append(clean_name)

    disciplines: list[str] = []
    seen_disc: set[str] = set()
    topic_candidates: list[dict[str, Any]] = []
    if isinstance(raw_work.get("primary_topic"), dict):
        topic_candidates.append(raw_work["primary_topic"])
    for topic in raw_work.get("topics") or []:
        if isinstance(topic, dict):
            topic_candidates.append(topic)
    for topic in topic_candidates:
        field_name = ((topic.get("field") or {}).get("display_name") or "").strip()
        if field_name and field_name not in seen_disc:
            seen_disc.add(field_name)
            disciplines.append(field_name)
            if len(disciplines) >= 3:
                break

    concepts_list: list[str] = []
    for concept in raw_work.get("concepts") or []:
        if not isinstance(concept, dict):
            continue
        cname = (concept.get("display_name") or "").strip()
        if not cname:
            continue
        concepts_list.append(cname)
        if not disciplines and concept.get("level") == 0 and float(concept.get("score") or 0.0) >= 0.3:
            if cname not in seen_disc:
                seen_disc.add(cname)
                disciplines.append(cname)

    study_designs = [
        str(sd.get("display_name")).strip()
        for sd in (raw_work.get("study_designs") or [])
        if isinstance(sd, dict) and sd.get("display_name")
    ]
    mesh_terms = [
        str(m.get("descriptor_name")).strip()
        for m in (raw_work.get("mesh") or [])
        if isinstance(m, dict) and m.get("descriptor_name")
    ]

    pub_year = raw_work.get("publication_year")
    pub_year_int = int(pub_year) if isinstance(pub_year, int) else None

    cited_by = raw_work.get("cited_by_count")
    cited_by_int = int(cited_by) if isinstance(cited_by, int) else 0

    oa_info = raw_work.get("open_access") or {}
    is_oa = bool(oa_info.get("is_oa")) if isinstance(oa_info, dict) else False

    return {
        "openalex_id": raw_work.get("id"),
        "doi": norm_doi,
        "pmid": norm_pmid,
        "pmcid": norm_pmcid,
        "title": title,
        "publication_year": pub_year_int,
        "journal": journal,
        "authors": authors,
        "disciplines": disciplines,
        "cited_by_count": cited_by_int,
        "is_oa": is_oa,
        "type": raw_work.get("type"),
        "concepts": concepts_list[:12],
        "study_designs": study_designs,
        "mesh": mesh_terms[:12],
    }


class OpenAlexCache:
    """Thread-safe persistent incremental cache for OpenAlex lookups."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()
        self._data: dict[str, dict[str, Any]] = {
            "doi": {},
            "pmid": {},
            "pmcid": {},
            "title": {},
        }
        self._load()

    def _load(self) -> None:
        if not self.path.is_file():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return
        if not isinstance(raw, dict):
            return
        for ns in ("doi", "pmid", "pmcid", "title"):
            bucket = raw.get(ns)
            if isinstance(bucket, dict):
                self._data[ns] = dict(bucket)

    def has(self, namespace: str, key: str) -> bool:
        with self._lock:
            return key in self._data[namespace]

    def get(self, namespace: str, key: str) -> dict[str, Any] | None:
        with self._lock:
            return self._data[namespace].get(key)

    def set(self, namespace: str, key: str, value: dict[str, Any] | None) -> None:
        with self._lock:
            self._data[namespace][key] = value

    def save(self) -> None:
        with self._lock:
            snapshot = {
                "version": 1,
                "doi": dict(self._data["doi"]),
                "pmid": dict(self._data["pmid"]),
                "pmcid": dict(self._data["pmcid"]),
                "title": dict(self._data["title"]),
            }
        _atomic_write_json(self.path, snapshot)


class OpenAlexClient:
    """Polite OpenAlex HTTP client with batching, retries, and exponential backoff."""

    def __init__(
        self,
        session: requests.Session | None = None,
        timeout: float = 20.0,
        max_retries: int = 4,
        backoff_base: float = 0.8,
        min_request_interval: float = 0.08,
    ) -> None:
        self._session = session
        self._thread_local = threading.local()
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self.min_request_interval = min_request_interval
        self._rate_lock = threading.Lock()
        self._last_request_ts = 0.0

    def _get_session(self) -> requests.Session:
        if self._session is not None:
            return self._session
        sess = getattr(self._thread_local, "session", None)
        if sess is None:
            sess = requests.Session()
            sess.headers.update({"User-Agent": USER_AGENT})
            self._thread_local.session = sess
        return sess

    def _pace(self) -> None:
        if self.min_request_interval <= 0:
            return
        with self._rate_lock:
            now = time.monotonic()
            wait = self.min_request_interval - (now - self._last_request_ts)
            if wait > 0:
                time.sleep(wait)
            self._last_request_ts = time.monotonic()

    def _get_json(self, params: dict[str, Any]) -> dict[str, Any]:
        sess = self._get_session()
        headers = {"User-Agent": USER_AGENT}
        last_exc: Exception | None = None
        for attempt in range(self.max_retries):
            self._pace()
            try:
                resp = sess.get(
                    OPENALEX_API_URL,
                    params=params,
                    headers=headers,
                    timeout=self.timeout,
                )
            except requests.RequestException as exc:
                last_exc = exc
                time.sleep(self.backoff_base * (2**attempt))
                continue

            if resp.status_code == 200:
                return resp.json()
            if resp.status_code == 400:
                raise requests.HTTPError("400 Bad Request", response=resp)
            if resp.status_code in (429, 500, 502, 503, 504):
                retry_after = resp.headers.get("Retry-After")
                if retry_after and retry_after.isdigit():
                    delay = min(15.0, float(retry_after))
                else:
                    delay = self.backoff_base * (2**attempt)
                time.sleep(delay)
                continue
            resp.raise_for_status()

        if last_exc is not None:
            raise last_exc
        return {"results": []}

    def _batch_filter_lookup(
        self,
        filter_key: str,
        raw_ids: list[str],
        format_id,
        extract_result_id,
    ) -> dict[str, dict[str, Any]]:
        if not raw_ids:
            return {}
        filter_expr = f"{filter_key}:" + "|".join(format_id(x) for x in raw_ids)
        params = {
            "filter": filter_expr,
            "per-page": max(50, len(raw_ids)),
            "select": OPENALEX_SELECT,
        }
        try:
            payload = self._get_json(params)
        except requests.HTTPError as exc:
            if exc.response is not None and exc.response.status_code == 400 and len(raw_ids) > 1:
                mid = len(raw_ids) // 2
                left = self._batch_filter_lookup(filter_key, raw_ids[:mid], format_id, extract_result_id)
                right = self._batch_filter_lookup(filter_key, raw_ids[mid:], format_id, extract_result_id)
                left.update(right)
                return left
            return {}

        matched: dict[str, dict[str, Any]] = {}
        for item in payload.get("results") or []:
            norm = normalize_openalex_work(item)
            rid = extract_result_id(norm)
            if rid:
                matched[rid] = norm
        return matched

    def batch_lookup_dois(self, dois: list[str]) -> dict[str, dict[str, Any]]:
        return self._batch_filter_lookup(
            "doi",
            dois,
            format_id=lambda d: f"https://doi.org/{d}",
            extract_result_id=lambda w: w.get("doi"),
        )

    def batch_lookup_pmids(self, pmids: list[str]) -> dict[str, dict[str, Any]]:
        return self._batch_filter_lookup(
            "ids.pmid",
            pmids,
            format_id=lambda p: p,
            extract_result_id=lambda w: w.get("pmid"),
        )

    def batch_lookup_pmcids(self, pmcids: list[str]) -> dict[str, dict[str, Any]]:
        return self._batch_filter_lookup(
            "ids.pmcid",
            pmcids,
            format_id=lambda p: p,
            extract_result_id=lambda w: w.get("pmcid"),
        )

    def search_by_title(self, query_title: str) -> dict[str, Any] | None:
        params = {
            "search": query_title,
            "per-page": 3,
            "select": OPENALEX_SELECT,
        }
        try:
            payload = self._get_json(params)
        except Exception:
            return None

        best_work: dict[str, Any] | None = None
        best_sim = 0.0
        for item in payload.get("results") or []:
            cand_title = item.get("title") or item.get("display_name") or ""
            sim = title_similarity(query_title, cand_title)
            if sim > best_sim:
                best_sim = sim
                best_work = item

        if best_work is not None and best_sim >= TITLE_SIMILARITY_THRESHOLD:
            return normalize_openalex_work(best_work)
        return None


def collect_references(
    rss_notes: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, int | None], int, int]:
    """Parse all show notes and aggregate unique external references."""
    unique_works: dict[str, dict[str, Any]] = {}
    episode_years: dict[str, int | None] = {}
    total_references = 0
    excluded_internal_links = 0

    for ep in rss_notes:
        file_id = str(ep.get("file_id") or "").strip()
        if not file_id:
            continue
        episode_years[file_id] = parse_episode_year(ep.get("pub_date"))
        notes_html = str(ep.get("content_encoded_html") or ep.get("description_html") or "")
        refs: list[ParsedReference] = parse_references_from_html(notes_html)

        for ref in refs:
            if is_internal_naruhodo_link(ref.target_url):
                excluded_internal_links += 1
                continue

            total_references += 1
            ckey = ref.canonical_key
            raw_doi = (
                ref.doi
                or extract_doi(unquote(ref.target_url or ""))
                or extract_doi(ref.display_text)
            )
            lookup_doi = clean_doi_for_lookup(raw_doi)
            pmid = extract_pmid(ckey, ref.target_url)
            pmcid = extract_pmcid(ref.target_url)

            entry = unique_works.get(ckey)
            if entry is None:
                unique_works[ckey] = {
                    "canonical_key": ckey,
                    "display_text": ref.display_text,
                    "target_url": ref.target_url,
                    "doi": lookup_doi,
                    "pmid": pmid,
                    "pmcid": pmcid,
                    "episodes": {file_id},
                }
            else:
                entry["episodes"].add(file_id)
                if not entry["doi"] and lookup_doi:
                    entry["doi"] = lookup_doi
                if not entry["pmid"] and pmid:
                    entry["pmid"] = pmid
                if not entry["pmcid"] and pmcid:
                    entry["pmcid"] = pmcid
                if not entry["target_url"] and ref.target_url:
                    entry["target_url"] = ref.target_url
                # Prefer a non-URL descriptive display_text if current one is a URL or shorter
                cur_title = clean_candidate_title(entry["display_text"])
                new_title = clean_candidate_title(ref.display_text)
                if len(new_title) > len(cur_title):
                    entry["display_text"] = ref.display_text

    return unique_works, episode_years, total_references, excluded_internal_links


def _chunked(items: list[str], size: int) -> list[list[str]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def enrich_bibliometrics(
    rss_notes_path: Path = DEFAULT_RSS_NOTES_PATH,
    works_out_path: Path = DEFAULT_WORKS_OUT_PATH,
    stats_out_path: Path = DEFAULT_STATS_OUT_PATH,
    cache_path: Path = DEFAULT_CACHE_PATH,
    client: OpenAlexClient | None = None,
    max_workers: int = 4,
    max_tier3: int | None = None,
    verbose: bool = True,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run the 3-tier OpenAlex enrichment waterfall and write output artifacts."""
    rss_notes = json.loads(Path(rss_notes_path).read_text(encoding="utf-8"))
    unique_works, episode_years, total_references, excluded_internal_links = collect_references(
        rss_notes
    )

    cache = OpenAlexCache(cache_path)
    api = client or OpenAlexClient()

    # --- Tier 1: Batch DOI lookup ---
    pending_dois = sorted(
        {
            entry["doi"]
            for entry in unique_works.values()
            if entry["doi"] and not cache.has("doi", entry["doi"])
        }
    )
    if verbose:
        print(f"[Tier 1] Unique DOIs to query: {len(pending_dois)}", flush=True)
    if pending_dois:
        for batch_idx, batch in enumerate(_chunked(pending_dois, BATCH_SIZE), start=1):
            found = api.batch_lookup_dois(batch)
            for d in batch:
                cache.set("doi", d, found.get(d))
            if batch_idx % 5 == 0 or batch_idx == len(_chunked(pending_dois, BATCH_SIZE)):
                cache.save()

    matched_by_key: dict[str, tuple[str, dict[str, Any]]] = {}
    for ckey, entry in unique_works.items():
        if entry["doi"]:
            hit = cache.get("doi", entry["doi"])
            if hit is not None:
                matched_by_key[ckey] = ("exact_doi", hit)

    # --- Tier 2: Batch PMID & PMCID lookup ---
    pending_pmids = sorted(
        {
            entry["pmid"]
            for ckey, entry in unique_works.items()
            if ckey not in matched_by_key and entry["pmid"] and not cache.has("pmid", entry["pmid"])
        }
    )
    if verbose:
        print(f"[Tier 2a] Unique PMIDs to query: {len(pending_pmids)}", flush=True)
    if pending_pmids:
        for batch in _chunked(pending_pmids, BATCH_SIZE):
            found = api.batch_lookup_pmids(batch)
            for p in batch:
                cache.set("pmid", p, found.get(p))
        cache.save()

    for ckey, entry in unique_works.items():
        if ckey in matched_by_key:
            continue
        if entry["pmid"]:
            hit = cache.get("pmid", entry["pmid"])
            if hit is not None:
                matched_by_key[ckey] = ("exact_pmid", hit)

    pending_pmcids = sorted(
        {
            entry["pmcid"]
            for ckey, entry in unique_works.items()
            if ckey not in matched_by_key
            and entry["pmcid"]
            and not cache.has("pmcid", entry["pmcid"])
        }
    )
    if verbose:
        print(f"[Tier 2b] Unique PMCIDs to query: {len(pending_pmcids)}", flush=True)
    if pending_pmcids:
        for batch in _chunked(pending_pmcids, BATCH_SIZE):
            found = api.batch_lookup_pmcids(batch)
            for p in batch:
                cache.set("pmcid", p, found.get(p))
        cache.save()

    for ckey, entry in unique_works.items():
        if ckey in matched_by_key:
            continue
        if entry["pmcid"]:
            hit = cache.get("pmcid", entry["pmcid"])
            if hit is not None:
                matched_by_key[ckey] = ("exact_pmid", hit)

    # --- Tier 3: Concurrent title search (similarity >= 0.88) ---
    tier3_by_norm: dict[str, str] = {}
    work_to_norm_title: dict[str, str] = {}
    for ckey, entry in unique_works.items():
        if ckey in matched_by_key:
            continue
        if not is_tier3_candidate(entry["display_text"], entry["target_url"]):
            continue
        clean_title = clean_candidate_title(entry["display_text"])
        norm_title = normalize_title_for_match(clean_title)
        if not norm_title:
            continue
        work_to_norm_title[ckey] = norm_title
        if not cache.has("title", norm_title) and norm_title not in tier3_by_norm:
            tier3_by_norm[norm_title] = clean_title

    tier3_items = list(tier3_by_norm.items())
    if max_tier3 is not None:
        tier3_items = tier3_items[:max_tier3]

    if verbose:
        print(f"[Tier 3] Title queries to run: {len(tier3_items)}", flush=True)

    if tier3_items:
        completed = 0
        matched_t3_live = 0
        with ThreadPoolExecutor(max_workers=max(1, max_workers)) as executor:
            futures = {
                executor.submit(api.search_by_title, q_title): norm_key
                for norm_key, q_title in tier3_items
            }
            for fut in as_completed(futures):
                norm_key = futures[fut]
                try:
                    hit = fut.result()
                except Exception:
                    hit = None
                cache.set("title", norm_key, hit)
                completed += 1
                if hit is not None:
                    matched_t3_live += 1
                if completed % CACHE_FLUSH_EVERY == 0:
                    cache.save()
                    if verbose:
                        print(
                            f"  [Tier 3] {completed}/{len(tier3_items)} done "
                            f"({matched_t3_live} matched)",
                            flush=True,
                        )
        cache.save()

    for ckey, norm_title in work_to_norm_title.items():
        if ckey in matched_by_key:
            continue
        hit = cache.get("title", norm_title)
        if hit is not None:
            matched_by_key[ckey] = ("title_match", hit)

    # --- Assemble works_metadata.json ---
    works_out: dict[str, dict[str, Any]] = {}
    counts_by_method = Counter()

    for ckey in sorted(unique_works.keys()):
        entry = unique_works[ckey]
        episodes_sorted = sorted(entry["episodes"], key=_episode_sort_key)
        match = matched_by_key.get(ckey)

        if match is not None:
            method, meta = match
            counts_by_method[method] += 1
            title = meta.get("title") or clean_candidate_title(entry["display_text"]) or entry["display_text"]
            ev_tier = infer_evidence_tier(
                title=title,
                work_type=meta.get("type"),
                concepts=meta.get("concepts"),
                study_designs=meta.get("study_designs"),
                mesh=meta.get("mesh"),
            )
            works_out[ckey] = {
                "canonical_key": ckey,
                "match_method": method,
                "openalex_id": meta.get("openalex_id"),
                "title": title,
                "publication_year": meta.get("publication_year"),
                "journal": meta.get("journal"),
                "authors": list(meta.get("authors") or []),
                "disciplines": list(meta.get("disciplines") or []),
                "cited_by_count": int(meta.get("cited_by_count") or 0),
                "is_oa": bool(meta.get("is_oa")),
                "evidence_tier": ev_tier,
                "episodes": episodes_sorted,
            }
        else:
            counts_by_method["unmatched"] += 1
            fallback_title = clean_candidate_title(entry["display_text"]) or entry["display_text"]
            works_out[ckey] = {
                "canonical_key": ckey,
                "match_method": "unmatched",
                "openalex_id": None,
                "title": fallback_title,
                "publication_year": None,
                "journal": None,
                "authors": [],
                "disciplines": [],
                "cited_by_count": None,
                "is_oa": None,
                "evidence_tier": infer_evidence_tier(fallback_title),
                "episodes": episodes_sorted,
            }

    works_metadata_doc: dict[str, Any] = {
        "summary": {
            "total_unique_works": len(works_out),
            "matched_doi": counts_by_method["exact_doi"],
            "matched_pmid": counts_by_method["exact_pmid"],
            "matched_title": counts_by_method["title_match"],
            "unmatched": counts_by_method["unmatched"],
        },
        "works": works_out,
    }

    # --- Assemble science_stats.json ---
    journal_counts: Counter[str] = Counter()
    discipline_counts: Counter[str] = Counter()
    author_counts: Counter[str] = Counter()
    recency_counts: Counter[str] = Counter()
    evidence_counts: Counter[str] = Counter()
    year_counts: Counter[int] = Counter()

    enriched_papers = 0
    for work in works_out.values():
        if work["match_method"] == "unmatched":
            continue
        enriched_papers += 1

        if work["journal"]:
            journal_counts[work["journal"]] += 1
        for disc in work["disciplines"]:
            discipline_counts[disc] += 1
        for author in work["authors"]:
            author_counts[author] += 1

        evidence_counts[work["evidence_tier"]] += 1

        pub_year = work["publication_year"]
        if isinstance(pub_year, int) and 1800 <= pub_year <= 2027:
            year_counts[pub_year] += 1
            for fid in work["episodes"]:
                ep_year = episode_years.get(fid)
                if ep_year is not None:
                    bucket = recency_bucket(ep_year - pub_year)
                    if bucket is not None:
                        recency_counts[bucket] += 1

    science_stats_doc: dict[str, Any] = {
        "summary": {
            "total_references": total_references,
            "unique_works": len(works_out),
            "enriched_papers": enriched_papers,
            "excluded_internal_links": excluded_internal_links,
        },
        "top_journals": [
            {"name": name, "count": cnt}
            for name, cnt in sorted(journal_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:25]
        ],
        "top_disciplines": [
            {"name": name, "count": cnt}
            for name, cnt in sorted(discipline_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:20]
        ],
        "top_authors": [
            {"name": name, "count": cnt}
            for name, cnt in sorted(author_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:25]
        ],
        "recency_histogram": [
            {"age_bucket": bucket, "count": recency_counts[bucket]} for bucket in RECENCY_BUCKETS
        ],
        "evidence_tiers": [
            {"tier": tier, "label": label, "count": evidence_counts[tier]}
            for tier, label in EVIDENCE_TIER_LABELS
        ],
        "papers_per_year": [
            {"year": yr, "count": cnt} for yr, cnt in sorted(year_counts.items())
        ],
    }

    _atomic_write_json(Path(works_out_path), works_metadata_doc)
    _atomic_write_json(Path(stats_out_path), science_stats_doc)
    return works_metadata_doc, science_stats_doc


def main() -> None:
    parser = argparse.ArgumentParser(description="Enrich Naruhodo show-note references with OpenAlex.")
    parser.add_argument("--rss-notes", type=Path, default=DEFAULT_RSS_NOTES_PATH)
    parser.add_argument("--works-out", type=Path, default=DEFAULT_WORKS_OUT_PATH)
    parser.add_argument("--stats-out", type=Path, default=DEFAULT_STATS_OUT_PATH)
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE_PATH)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--max-tier3", type=int, default=None)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    t0 = time.monotonic()
    works_doc, stats_doc = enrich_bibliometrics(
        rss_notes_path=args.rss_notes,
        works_out_path=args.works_out,
        stats_out_path=args.stats_out,
        cache_path=args.cache,
        max_workers=args.workers,
        max_tier3=args.max_tier3,
        verbose=not args.quiet,
    )
    elapsed = time.monotonic() - t0
    if not args.quiet:
        print(f"Done in {elapsed:.1f}s.")
        print("Works summary:", json.dumps(works_doc["summary"], ensure_ascii=False))
        print("Science summary:", json.dumps(stats_doc["summary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
