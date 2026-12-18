"""Parser for Naruhodo RSS show notes -> structured bibliographic references."""

from __future__ import annotations

from dataclasses import dataclass
import html
import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse


URL_RE = re.compile(r"https?://[^\s<>\"')]+", re.IGNORECASE)
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s<>\"'?;,#\)]+)", re.IGNORECASE)
PUBMED_RE = re.compile(r"pubmed(?:\.ncbi\.nlm\.nih\.gov|)/(\d+)", re.IGNORECASE)
PII_RE = re.compile(r"/pii/([A-Z0-9]+)", re.IGNORECASE)

REF_HEADER_RE = re.compile(r"^(?:REFER[EÊ]NCIAS|FONTES|LINKS\s+CITADOS)\b", re.IGNORECASE)
STOP_SECTION_RE = re.compile(
    r"^(?:\*{1,3}|-{3,}|APOIA\.SE\b|APOIE\s+O\s+NARUHODO\b|PARCERIA\s*:|APOIO\s*:|ASSINE\b|SIGA\b|CONHEÇA\s+OS\s+PLANOS\b)",
    re.IGNORECASE,
)
PROMO_HOST_SUBSTRINGS = (
    "naruhodo.b9.com.br",
    "apoia.se",
    "orelo.cc",
    "alura.com.br",
    "insiderstore.com.br",
    "feedburner.com",
    "padrim.com.br",
    "picpay.me",
    "bit.ly/naruhodo",
    "b9.com.br/shows/naruhodo",
)
TRACKING_PARAMS = {
    "casa_token",
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
}


@dataclass(frozen=True)
class ParsedReference:
    display_text: str
    raw_note_text: str
    target_url: str | None
    canonical_key: str
    doi: str | None
    uncertain: bool


def extract_doi(text: str) -> str | None:
    m = DOI_RE.search(text or "")
    if not m:
        return None
    return m.group(1).rstrip(".,;:)").casefold()


def normalize_url(url: str) -> str:
    url = url.strip().rstrip(".,;:)")
    parsed = urlparse(url)
    host = (parsed.netloc or "").casefold()
    if host.startswith("www."):
        host = host[4:]
    # Strip sci-hub proxy suffixes like sciencedirect.com.sci-hub.tw
    host = re.sub(r"\.sci-hub\.[a-z0-9.-]+$", "", host)
    # Normalize mobile pubmed
    path = parsed.path or ""
    if host == "ncbi.nlm.nih.gov" and path.startswith("/m/pubmed/"):
        path = path[2:]
    path = re.sub(r"/+$", "", path)
    query_pairs = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.casefold() not in TRACKING_PARAMS
    ]
    query = urlencode(sorted(query_pairs))
    scheme = "https" if parsed.scheme in ("http", "https", "") else parsed.scheme
    return urlunparse((scheme, host, path, "", query, ""))


def build_canonical_key(title: str, url: str | None, doi: str | None) -> str:
    if doi:
        return f"doi:{doi}"
    if url:
        pm = PUBMED_RE.search(url)
        if pm:
            return f"pmid:{pm.group(1)}"
        pii = PII_RE.search(url)
        if pii:
            return f"pii:{pii.group(1).upper()}"
        return f"url:{normalize_url(url)}"
    slug = " ".join(re.findall(r"[a-z0-9]+", title.casefold()))[:120]
    return f"text:{slug}"


def is_promo_url(url: str) -> bool:
    low = url.casefold()
    return any(p in low for p in PROMO_HOST_SUBSTRINGS)


def html_to_lines(notes_html: str) -> list[str]:
    if not notes_html:
        return []
    # Preserve hrefs where link text might be shortened
    def repl_anchor(m: re.Match) -> str:
        href = html.unescape(m.group(1)).strip()
        inner = html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
        if not href:
            return inner
        if href in inner or inner.startswith("http"):
            return href
        return f"{inner}\n{href}" if inner else href

    text = re.sub(
        r'<a\s+[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
        repl_anchor,
        notes_html,
        flags=re.IGNORECASE | re.DOTALL,
    )
    text = re.sub(r"<br\s*/?>|</p>|</li>|</div>|</h\d>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    lines = []
    for raw in text.splitlines():
        cleaned = re.sub(r"\s+", " ", raw).strip()
        if cleaned:
            lines.append(cleaned)
    return lines


def parse_references_from_html(notes_html: str) -> list[ParsedReference]:
    lines = html_to_lines(notes_html)
    if not lines:
        return []

    ref_idx = next((i for i, ln in enumerate(lines) if REF_HEADER_RE.match(ln)), None)
    section_lines: list[str] = []

    if ref_idx is not None:
        for ln in lines[ref_idx + 1 :]:
            if STOP_SECTION_RE.match(ln):
                break
            section_lines.append(ln)
    else:
        # Older episodes (e.g. #150) list references right after http://naruhodo.b9.com.br without a heading.
        b9_idx = next((i for i, ln in enumerate(lines) if "naruhodo.b9.com.br" in ln.casefold()), None)
        if b9_idx is None:
            return []
        for ln in lines[b9_idx + 1 :]:
            if STOP_SECTION_RE.match(ln):
                break
            section_lines.append(ln)

    refs: list[ParsedReference] = []
    seen_keys: set[str] = set()
    pending_title: list[str] = []

    def emit(title_parts: list[str], url: str | None) -> None:
        title = " ".join(p for p in title_parts if p).strip(" -–—•*")
        if url and is_promo_url(url):
            return
        if not title and not url:
            return
        if not url and len(title) < 12:
            return
        doi = extract_doi(url or "") or extract_doi(title)
        key = build_canonical_key(title, url, doi)
        if key in seen_keys:
            return
        seen_keys.add(key)
        raw_note = f"{title}\n{url}".strip() if title and url else (title or url or "")
        display = title if title else (url or "")
        refs.append(
            ParsedReference(
                display_text=display,
                raw_note_text=raw_note,
                target_url=url,
                canonical_key=key,
                doi=doi,
                uncertain=url is None,
            )
        )

    for ln in section_lines:
        urls = URL_RE.findall(ln)
        if urls:
            # Strip URLs out of this line to check if title text is inline on the same line
            remainder = URL_RE.sub("", ln).strip(" -–—:•*")
            if remainder:
                pending_title.append(remainder)
            for idx, u in enumerate(urls):
                clean_u = u.rstrip(".,;:)")
                emit(pending_title if idx == 0 else [], clean_u)
            pending_title = []
        else:
            # If we already had a long standalone citation line (e.g., book citation with no URL)
            # and a new title starts, flush only at end or keep accumulating up to 2 lines
            if len(pending_title) >= 2:
                emit(pending_title, None)
                pending_title = [ln]
            else:
                pending_title.append(ln)

    if pending_title and ref_idx is not None:
        emit(pending_title, None)

    return refs
