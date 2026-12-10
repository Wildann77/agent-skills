#!/usr/bin/env python3
"""
verify_doi.py

Verifikasi metadata DOI (Crossref + DOI Handle fallback), URL repositori kampus (.ac.id),
serta PMID/arXiv ID. Menutup loop otomatis dengan --csv outputs/literature.csv:
- Validasi DOI ke Crossref + cek kesamaan judul (title similarity)
- Cek URL repositori .ac.id untuk skripsi/tesis/jurnal lokal tanpa DOI
- Otomatis menaikkan status verifikasi L0 -> L1 -> L2 -> L3 -> L4
- Sinkronisasi otomatis ke outputs/literature.csv, outputs/references.bib, dan outputs/references.md

Hanya memakai Python standard library.
"""

import argparse
import difflib
import html
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from html.parser import HTMLParser

# Import shared utilities & writers from search_sources.py in the same directory
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import search_sources as ss  # noqa: E402

MAILTO = ss.MAILTO
USER_AGENT = ss.USER_AGENT
BROWSER_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

SIMILARITY_STOPWORDS = {
    "the",
    "and",
    "for",
    "with",
    "from",
    "into",
    "onto",
    "upon",
    "about",
    "between",
    "through",
    "during",
    "before",
    "after",
    "under",
    "over",
    "yang",
    "dan",
    "pada",
    "untuk",
    "dari",
    "dalam",
    "dengan",
    "oleh",
    "terhadap",
    "sebagai",
}


def normalize_for_similarity(text):
    if not text:
        return ""
    s = ss.strip_tags(text).lower()
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def title_similarity(title_a, title_b):
    """
    Compute robust title similarity between two titles [0.0 .. 1.0].
    Accounts for subtitles (where one title is a prefix/subset of the other)
    and filters common stopwords so generic words do not inflate similarity.
    """
    na = normalize_for_similarity(title_a)
    nb = normalize_for_similarity(title_b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0

    seq_ratio = difflib.SequenceMatcher(None, na, nb).ratio()

    raw_a = [t for t in na.split() if len(t) > 2]
    raw_b = [t for t in nb.split() if len(t) > 2]
    tokens_a = [t for t in raw_a if t not in SIMILARITY_STOPWORDS] or raw_a
    tokens_b = [t for t in raw_b if t not in SIMILARITY_STOPWORDS] or raw_b
    if not tokens_a or not tokens_b:
        return round(seq_ratio, 4)

    set_a = set(tokens_a)
    set_b = set(tokens_b)
    inter = len(set_a & set_b)
    union = len(set_a | set_b)
    jaccard = inter / union if union else 0.0

    # Subtitle tolerance: if the shorter title (at least 4 significant content words) is contained in the longer
    min_len = min(len(set_a), len(set_b))
    containment = (inter / min_len) * 0.92 if min_len >= 4 else 0.0

    return round(max(seq_ratio, jaccard, containment), 4)


def datacite_check(doi):
    """Check DataCite REST API for arXiv (10.48550/arxiv.*), Zenodo, Figshare, and institutional DataCite DOIs."""
    url = f"https://api.datacite.org/dois/{urllib.parse.quote(doi, safe='/')}"
    try:
        payload = ss.http_get_json(url, timeout=25, retries=1)
        attrs = (payload.get("data") or {}).get("attributes") or {}
        if not attrs:
            return None

        titles = attrs.get("titles") or []
        title = ""
        subtitle = ""
        for t_obj in titles:
            if isinstance(t_obj, dict) and t_obj.get("title"):
                if t_obj.get("titleType") == "Subtitle" and not subtitle:
                    subtitle = t_obj["title"]
                elif not title:
                    title = t_obj["title"]
        if not title:
            return None
        full_title = f"{title}: {subtitle}" if (title and subtitle and subtitle.lower() not in title.lower()) else title

        authors = []
        for creator in (attrs.get("creators") or [])[:12]:
            if isinstance(creator, dict):
                given = creator.get("givenName") or ""
                family = creator.get("familyName") or ""
                raw_name = f"{given} {family}".strip() or creator.get("name") or ""
                cname = ss.clean_author_token(raw_name)
                if cname:
                    authors.append(cname)

        year = str(attrs.get("publicationYear") or "")
        venue = ss.strip_tags(attrs.get("publisher") or "")
        types_dict = attrs.get("types") or {}
        raw_type = (types_dict.get("resourceTypeGeneral") or types_dict.get("ris") or "preprint").lower()

        abstract_parts = []
        for desc in attrs.get("descriptions") or []:
            if isinstance(desc, dict) and desc.get("description"):
                abstract_parts.append(ss.strip_tags(desc["description"]))
        abstract = " ".join(abstract_parts)[:2000]

        return {
            "doi": doi,
            "status": "valid_datacite_metadata",
            "title": ss.strip_tags(title),
            "full_title": ss.strip_tags(full_title),
            "authors": ", ".join(authors),
            "year": year,
            "venue": venue,
            "volume": "",
            "issue": "",
            "pages": "",
            "type": raw_type,
            "url": attrs.get("url") or f"https://doi.org/{doi}",
            "abstract": abstract,
            "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        }
    except Exception:
        return None


def doi_handle_check(doi):
    """Fallback check against official DOI Handle REST API."""
    url = f"https://doi.org/api/handles/{urllib.parse.quote(doi, safe='/')}"
    try:
        payload = ss.http_get_json(url, timeout=25, retries=1)
        if payload.get("responseCode") == 1:
            resolved_url = ""
            for val in payload.get("values", []) or []:
                if val.get("type") == "URL":
                    resolved_url = (val.get("data") or {}).get("value") or ""
                    break
            return {
                "doi": doi,
                "status": "valid_doi_handle",
                "url": resolved_url or f"https://doi.org/{doi}",
                "checked_at_utc": datetime.now(timezone.utc).isoformat(),
            }
    except Exception:
        pass
    return None


def crossref_check(doi):
    params = urllib.parse.urlencode({"mailto": MAILTO})
    url = f"https://api.crossref.org/works/{urllib.parse.quote(doi, safe='/')}?{params}"

    try:
        payload = ss.http_get_json(url, timeout=35, retries=1)
        message = payload.get("message", {})

        title_list = message.get("title") or []
        subtitle_list = message.get("subtitle") or []
        title = title_list[0] if title_list else ""
        subtitle = subtitle_list[0] if subtitle_list else ""
        full_title = f"{title}: {subtitle}" if (title and subtitle and subtitle.lower() not in title.lower()) else title

        container_list = message.get("container-title") or []
        venue = container_list[0] if container_list else ""
        if not venue and message.get("institution"):
            inst = message.get("institution")
            if isinstance(inst, list) and inst and isinstance(inst[0], dict):
                venue = inst[0].get("name") or ""
        if not venue:
            venue = message.get("publisher") or ""

        year = ""
        for df in ("published-print", "published-online", "published", "issued", "created"):
            parts = (message.get(df) or {}).get("date-parts", [[]])
            if parts and parts[0] and parts[0][0]:
                year = str(parts[0][0])
                break

        authors = []
        for contributor in message.get("author", [])[:12]:
            given = contributor.get("given", "")
            family = contributor.get("family", "")
            suffix = contributor.get("suffix", "")
            raw_name = f"{given} {family} {suffix}".strip() or contributor.get("name", "")
            cname = ss.clean_author_token(raw_name)
            if cname:
                authors.append(cname)

        abstract = ss.strip_tags(message.get("abstract", ""))[:2000]

        return {
            "doi": doi,
            "status": "valid_crossref_metadata",
            "title": ss.strip_tags(title),
            "full_title": ss.strip_tags(full_title),
            "authors": ", ".join(authors),
            "year": year,
            "venue": ss.strip_tags(venue),
            "volume": str(message.get("volume") or ""),
            "issue": str(message.get("issue") or ""),
            "pages": str(message.get("page") or ""),
            "type": message.get("type", ""),
            "url": message.get("URL") or f"https://doi.org/{doi}",
            "abstract": abstract,
            "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        }

    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            dc_res = datacite_check(doi)
            if dc_res:
                return dc_res
            handle_res = doi_handle_check(doi)
            if handle_res:
                return handle_res
        status = "not_found" if exc.code == 404 else f"http_error_{exc.code}"
        return {
            "doi": doi,
            "status": status,
            "error": str(exc),
            "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        }

    except Exception as exc:
        return {
            "doi": doi,
            "status": "error",
            "error": str(exc),
            "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        }


_RepoMetaHTMLParser = ss._WebAcademicMetaParser


def extract_html_metadata(html_text):
    """Parse repository HTML and return structured metadata dict."""
    parser = ss._WebAcademicMetaParser()
    try:
        parser.feed(html_text or "")
    except Exception:
        pass

    # Fallback regex if <title> was unclosed or malformed
    if not parser.titles and html_text:
        title_m = re.search(r"<title[^>]*>(.*?)</title>", html_text, flags=re.IGNORECASE | re.DOTALL)
        if title_m:
            t_val = ss.strip_tags(title_m.group(1))
            if t_val:
                parser.add_html_title(t_val)

    # Garuda article display page fallback (<h3 class="ui header"><xmp>...)
    if html_text and ("garuda" in html_text.lower() or "article-display" in html_text or "abstract-article" in html_text):
        g_title_m = re.search(r'<h3[^>]*class=["\'][^"\']*header[^"\']*["\'][^>]*>\s*<xmp>(.*?)</xmp>', html_text, re.DOTALL | re.IGNORECASE)
        if g_title_m:
            g_title = ss.strip_tags(html.unescape(g_title_m.group(1))).strip()
            if g_title:
                parser._scholar_titles.insert(0, g_title)
                parser.has_scholar_meta_title = True
        g_abs_m = re.search(r'<xmp[^>]*class=["\']abstract-article["\'][^>]*>(.*?)</xmp>', html_text, re.DOTALL | re.IGNORECASE)
        if g_abs_m:
            g_abs = ss.strip_tags(html.unescape(g_abs_m.group(1))).strip()
            if g_abs and g_abs not in parser.abstracts:
                parser.abstracts.insert(0, g_abs)
        g_authors = re.findall(r'<a[^>]*href=["\']/author/view/[^"\']+["\'][^>]*>\s*<xmp>(.*?)</xmp>', html_text, re.DOTALL | re.IGNORECASE)
        for a_raw in g_authors:
            c_name = ss.clean_author_token(ss.strip_tags(html.unescape(a_raw)).strip())
            if c_name and c_name not in parser.authors:
                parser.authors.append(c_name)

    best_abstract = max(parser.abstracts, key=len) if parser.abstracts else ""
    pages = parser.pages
    if not pages and (parser._firstpage or parser._lastpage):
        pages = f"{parser._firstpage}-{parser._lastpage}".strip("-")

    return {
        "titles": parser.titles,
        "has_scholar_meta_title": parser.has_scholar_meta_title,
        "abstract": best_abstract[:2000],
        "authors": ", ".join(parser.authors[:12]),
        "year": parser.year or parser._fallback_year,
        "venue": parser.venue,
        "pdf_url": parser.pdf_url or parser._fallback_pdf_url,
        "doi": parser.doi,
        "volume": parser.volume,
        "issue": parser.issue,
        "pages": pages,
    }


def extract_html_titles(html_text):
    """Extract candidate titles from repository HTML meta tags (Dublin Core, Google Scholar, OpenGraph, <title>)."""
    return extract_html_metadata(html_text)["titles"]


WAF_CHALLENGE_TITLE_RE = re.compile(
    r"^(?:just\s+a\s+moment\.{0,3}|attention\s+required!?.*|access\s+denied.*|403\s+forbidden.*|security\s+verification.*|bot\s+verification.*)$",
    re.IGNORECASE,
)


def _is_waf_challenge_page(title, body_text=""):
    t = (title or "").strip()
    if t and WAF_CHALLENGE_TITLE_RE.match(t):
        return True
    b = (body_text or "").lower()
    if "performing security verification" in b and "protect against malicious bots" in b:
        return True
    if "enable javascript and cookies to continue" in b and "cloudflare" in b:
        return True
    return False


def _clean_reader_markdown(text):
    if not text:
        return ""
    s = ss.strip_tags(text)
    s = re.sub(r"https?://\S+", " ", s)
    s = re.sub(r"!\[[^\]]*\]\([^\)]*\)", " ", s)
    s = re.sub(r"\[([^\]]+)\]\([^\)]*\)", r"\1", s)
    s = re.sub(r"(?<!\w)[*_]{1,3}([^*_]+)[*_]{1,3}(?!\w)", r"\1", s)
    s = re.sub(r"^\s*#+\s*", "", s, flags=re.MULTILINE)
    return re.sub(r"\s+", " ", s).strip()


def _optional_reader_fallback(url):
    """
    Optional fallback reader using JINA_API_KEY from .env
    when a repository blocks direct urllib requests with Cloudflare/WAF 403, 200 challenge, or network timeout.
    """
    jina_key = os.getenv("JINA_API_KEY", "").strip()
    if jina_key:
        try:
            req_headers = {
                "User-Agent": USER_AGENT,
                "Accept": "application/json",
                "Authorization": f"Bearer {jina_key}",
            }
            payload = ss.http_get_json(f"https://r.jina.ai/{url}", headers=req_headers, timeout=25, retries=0)
            data = payload.get("data") or {}
            title = _clean_reader_markdown(data.get("title") or "")
            desc = _clean_reader_markdown(data.get("description") or "")
            content = _clean_reader_markdown(data.get("content") or "")[:1500]
            abstract = desc if len(desc) >= 80 else content
            if title and not _is_waf_challenge_page(title, content):
                return {"titles": [title], "abstract": abstract}
        except Exception:
            pass
    return None


def verify_repository_url(url, expected_title=""):
    """
    Verify institutional repository URL (.ac.id, Neliti, Garuda, PubMed, arXiv)
    for theses/skripsi or local papers without a DOI.
    """
    if not url:
        return {"url": "", "status": "missing_url"}

    # Reject non-public IP addresses immediately without waiting 25s for connection timeout
    if hasattr(ss, "_is_public_http_url") and not ss._is_public_http_url(url):
        return {"url": url, "status": "unreachable", "error": "Non-public/private IP address"}

    def _fetch(ua=USER_AGENT, ssl_ctx=None):
        headers = {
            "User-Agent": ua,
            "Accept": "text/html,application/xhtml+xml,application/pdf,*/*;q=0.8",
        }
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=25, context=ssl_ctx) as resp:
            code = getattr(resp, "status", 200) or 200
            ctype = (resp.headers.get("Content-Type") or "").lower()
            raw = resp.read(65536)
            return code, ctype, raw

    def _try_reader_fallback():
        reader_data = _optional_reader_fallback(url)
        if reader_data and reader_data.get("titles"):
            cand_title = reader_data["titles"][0]
            sim = title_similarity(expected_title, cand_title) if expected_title else 0.0
            return {
                "url": url,
                "status": "valid_repo_url",
                "page_title": cand_title,
                "has_scholar_meta_title": False,
                "title_similarity": sim,
                "extracted_abstract": reader_data.get("abstract", ""),
                "ssl_fallback": False,
                "reader_fallback": True,
            }
        return None

    used_ssl_fallback = False
    code = 200
    ctype = ""
    raw = b""

    try:
        code, ctype, raw = _fetch(ua=USER_AGENT)
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 429, 503):
            # Retry once with standard browser User-Agent for university OJS/EPrints ModSecurity rules
            try:
                code, ctype, raw = _fetch(ua=BROWSER_USER_AGENT)
            except urllib.error.HTTPError as exc2:
                rf = _try_reader_fallback()
                if rf:
                    return rf
                status_str = "not_found" if exc2.code in (404, 410) else f"http_error_{exc2.code}"
                return {"url": url, "status": status_str, "http_code": exc2.code, "error": str(exc2)}
            except Exception as exc2:
                rf = _try_reader_fallback()
                if rf:
                    return rf
                return {"url": url, "status": "http_error_403", "http_code": 403, "error": str(exc2)}
        elif exc.code in (404, 410):
            return {"url": url, "status": "not_found", "http_code": exc.code, "error": str(exc)}
        else:
            return {"url": url, "status": f"http_error_{exc.code}", "http_code": exc.code, "error": str(exc)}
    except urllib.error.URLError as exc:
        is_ssl_err = "CERTIFICATE_VERIFY_FAILED" in str(exc) or "SSL" in str(exc).upper() or isinstance(getattr(exc, "reason", None), ssl.SSLError)
        if is_ssl_err and _is_local_id_repo_url(url):
            try:
                unverified_ctx = ssl._create_unverified_context()
                code, ctype, raw = _fetch(ua=BROWSER_USER_AGENT, ssl_ctx=unverified_ctx)
                used_ssl_fallback = True
            except urllib.error.HTTPError as inner_http:
                rf = _try_reader_fallback()
                if rf:
                    return rf
                status_str = "not_found" if inner_http.code in (404, 410) else f"http_error_{inner_http.code}"
                return {"url": url, "status": status_str, "http_code": inner_http.code, "error": str(inner_http)}
            except Exception as inner_exc:
                rf = _try_reader_fallback()
                if rf:
                    return rf
                return {"url": url, "status": "unreachable", "error": str(inner_exc)}
        else:
            # Network timeout, connection reset, or DNS error — check reader fallback (e.g. UGM ETD)
            rf = _try_reader_fallback()
            if rf:
                return rf
            return {"url": url, "status": "unreachable", "error": str(exc)}
    except Exception as exc:
        rf = _try_reader_fallback()
        if rf:
            return rf
        return {"url": url, "status": "unreachable", "error": str(exc)}

    if code >= 400:
        rf = _try_reader_fallback()
        if rf:
            return rf
        status_str = "not_found" if code in (404, 410) else f"http_error_{code}"
        return {"url": url, "status": status_str, "http_code": code}

    if "application/pdf" in ctype or raw.startswith(b"%PDF"):
        return {
            "url": url,
            "status": "valid_pdf_url",
            "title_similarity": 1.0 if expected_title else 0.0,
            "ssl_fallback": used_ssl_fallback,
        }

    text = raw.decode("utf-8", errors="replace")
    meta = extract_html_metadata(text)
    candidates = meta["titles"]
    best_sim = 0.0
    matched_title = ""
    if expected_title and candidates:
        for cand in candidates:
            sim = title_similarity(expected_title, cand)
            if sim > best_sim:
                best_sim = sim
                matched_title = cand

    page_title = matched_title or (candidates[0] if candidates else "")

    if _is_waf_challenge_page(page_title, text[:4000]):
        rf = _try_reader_fallback()
        if rf:
            return rf
        return {
            "url": url,
            "status": "http_error_403",
            "http_code": 403,
            "error": "WAF/Cloudflare bot challenge page",
            "ssl_fallback": used_ssl_fallback,
        }

    # Detect soft-404 error pages returning HTTP 200
    if page_title and best_sim < 0.50:
        if re.search(r"\b(?:404|page\s+not\s+found|item\s+not\s+found|document\s+not\s+found|tidak\s+ditemukan)\b", page_title, re.I):
            return {
                "url": url,
                "status": "not_found",
                "page_title": page_title,
                "title_similarity": best_sim,
                "ssl_fallback": used_ssl_fallback,
            }

    return {
        "url": url,
        "status": "valid_repo_url",
        "page_title": page_title,
        "has_scholar_meta_title": meta["has_scholar_meta_title"],
        "title_similarity": best_sim,
        "extracted_abstract": meta["abstract"],
        "extracted_authors": meta["authors"],
        "extracted_year": meta["year"],
        "extracted_venue": meta["venue"],
        "extracted_pdf_url": meta["pdf_url"],
        "extracted_doi": meta["doi"],
        "extracted_volume": meta["volume"],
        "extracted_issue": meta["issue"],
        "extracted_pages": meta["pages"],
        "ssl_fallback": used_ssl_fallback,
    }


def promote_row_verification(row, check_result):
    """
    Update a CSV row's verification_level (L0-L4), verification_status, and metadata
    based on Crossref / DataCite / Handle / Repository URL verification results.
    """
    status = check_result.get("status", "")
    row_title = (row.get("title") or "").strip()
    notes_list = [n.strip() for n in (row.get("notes") or "").split(";") if n.strip()]

    def add_note(msg):
        if msg and msg not in notes_list:
            notes_list.append(msg)

    if check_result.get("reader_fallback"):
        add_note("jina_reader_fallback")

    # Sanitize private or loopback IP addresses from open_access_url
    if row.get("open_access_url") and hasattr(ss, "_is_public_http_url") and not ss._is_public_http_url(row.get("open_access_url")):
        row["open_access_url"] = ""

    # Sanitize academic degrees from author strings if present
    if row.get("authors") and hasattr(ss, "strip_academic_degrees"):
        row["authors"] = ss.strip_academic_degrees(row["authors"])

    if status in {"valid_crossref_metadata", "valid_datacite_metadata"}:
        provider = "crossref" if status == "valid_crossref_metadata" else "datacite"
        cr_title = check_result.get("title") or ""
        cr_full_title = check_result.get("full_title") or cr_title
        sim = max(
            title_similarity(row_title, cr_title),
            title_similarity(row_title, cr_full_title),
        ) if row_title else 1.0

        if sim < 0.65:
            row["verification_level"] = "L0"
            row["verification_status"] = f"L0_title_mismatch(sim={sim:.2f})"
            add_note(f"{provider}_title_mismatch:{sim:.2f}")
        else:
            # Backfill missing fields only when title matches
            if not row_title and cr_title:
                row["title"] = cr_title
            for field in ("authors", "year", "venue", "volume", "issue", "pages", "url", "type"):
                if not (row.get(field) or "").strip() and check_result.get(field):
                    row[field] = str(check_result[field])
            if not (row.get("abstract") or "").strip() and check_result.get("abstract"):
                row["abstract"] = check_result["abstract"]

            row["evidence_type"] = ss.classify_evidence(row)
            row["source_tier"] = ss.classify_source_tier(row)

            add_note(f"{provider}_verified(sim={sim:.2f})")
            abstract_len = len((row.get("abstract") or "").strip())
            has_oa = bool((row.get("open_access_url") or "").strip())
            has_core = all(bool((row.get(f) or "").strip()) for f in ("title", "authors", "year", "venue"))

            if row.get("source_tier") == "T4":
                if abstract_len >= 80 or has_oa:
                    row["verification_level"] = "L3"
                    row["verification_status"] = "L3_preprint_verified"
                else:
                    row["verification_level"] = "L2"
                    row["verification_status"] = "L2_preprint_metadata_verified"
            elif abstract_len >= 80 and has_core and sim >= 0.80:
                row["verification_level"] = "L4"
                row["verification_status"] = "L4_ready_for_citation"
            elif abstract_len >= 80 or has_oa:
                row["verification_level"] = "L3"
                row["verification_status"] = "L3_abstract_checked" if abstract_len >= 80 else "L3_oa_link_verified"
            else:
                row["verification_level"] = "L2"
                row["verification_status"] = "L2_metadata_verified"

    elif status == "valid_doi_handle":
        if not (row.get("url") or "").strip() and check_result.get("url"):
            row["url"] = check_result["url"]
        row["evidence_type"] = ss.classify_evidence(row)
        row["source_tier"] = ss.classify_source_tier(row)
        add_note("doi_handle_verified")
        abstract_len = len((row.get("abstract") or "").strip())
        has_core = all(bool((row.get(f) or "").strip()) for f in ("title", "authors", "year", "venue"))
        if abstract_len >= 80 and has_core:
            if row.get("source_tier") == "T4":
                row["verification_level"] = "L3"
                row["verification_status"] = "L3_preprint_verified"
            else:
                row["verification_level"] = "L3"
                row["verification_status"] = "L3_handle_and_abstract_verified"
        else:
            row["verification_level"] = "L2"
            row["verification_status"] = "L2_doi_handle_verified"

    elif status == "valid_pdf_url":
        if check_result.get("ssl_fallback"):
            add_note("ac_id_ssl_fallback")
        add_note("direct_pdf_verified")
        if not (row.get("open_access_url") or "").strip() and check_result.get("url"):
            row["open_access_url"] = check_result["url"]
        row["evidence_type"] = ss.classify_evidence(row)
        row["source_tier"] = ss.classify_source_tier(row)
        abstract_len = len((row.get("abstract") or "").strip())
        has_core = all(bool((row.get(f) or "").strip()) for f in ("title", "authors", "year", "venue"))
        if row.get("source_tier") == "T4":
            row["verification_level"] = "L3"
            row["verification_status"] = "L3_preprint_verified"
        elif has_core and abstract_len >= 80:
            row["verification_level"] = "L4"
            row["verification_status"] = "L4_ready_for_citation"
        else:
            row["verification_level"] = "L3"
            row["verification_status"] = "L3_pdf_url_verified"

    elif status == "valid_repo_url":
        sim = check_result.get("title_similarity", 0.0)
        page_title = (check_result.get("page_title") or "").strip()
        if check_result.get("ssl_fallback"):
            add_note("ac_id_ssl_fallback")

        if row_title and not page_title:
            row["verification_level"] = "L1"
            row["verification_status"] = "L1_url_reachable_no_title_meta"
            add_note("repo_url_no_title_meta")
        elif row_title and sim < 0.40 and (check_result.get("has_scholar_meta_title") or check_result.get("reader_fallback")):
            row["verification_level"] = "L0"
            row["verification_status"] = f"L0_title_mismatch(sim={sim:.2f})"
            add_note(f"repo_title_mismatch:{sim:.2f}")
        elif row_title and sim < 0.65:
            row["verification_level"] = "L1"
            row["verification_status"] = f"L1_url_reachable_title_uncertain(sim={sim:.2f})"
            add_note(f"repo_title_uncertain:{sim:.2f}")
        else:
            add_note(f"repo_url_verified(sim={sim:.2f})")
            if (
                page_title
                and check_result.get("has_scholar_meta_title")
                and sim >= 0.75
                and ("…" in row_title or "..." in row_title or len(page_title) > len(row_title) + 8)
            ):
                row["title"] = ss.clean_web_academic_title(page_title) if hasattr(ss, "clean_web_academic_title") else page_title

            # Backfill missing metadata from verified repository HTML meta tags
            if not (row.get("abstract") or "").strip() and check_result.get("extracted_abstract"):
                row["abstract"] = check_result["extracted_abstract"]
            if not (row.get("authors") or "").strip() and check_result.get("extracted_authors"):
                row["authors"] = check_result["extracted_authors"]
            if not (row.get("year") or "").strip() and check_result.get("extracted_year"):
                row["year"] = check_result["extracted_year"]
            if not (row.get("venue") or "").strip() and check_result.get("extracted_venue"):
                row["venue"] = check_result["extracted_venue"]
            if not (row.get("venue") or "").strip() and hasattr(ss, "infer_venue_from_url_and_text"):
                inferred_v = ss.infer_venue_from_url_and_text(row.get("url") or check_result.get("url") or "", page_title)
                if inferred_v:
                    row["venue"] = inferred_v
            if not (row.get("open_access_url") or "").strip() and check_result.get("extracted_pdf_url"):
                row["open_access_url"] = check_result["extracted_pdf_url"]
            if not (row.get("doi") or "").strip() and check_result.get("extracted_doi"):
                row["doi"] = check_result["extracted_doi"]
            if not (row.get("volume") or "").strip() and check_result.get("extracted_volume"):
                row["volume"] = check_result["extracted_volume"]
            if not (row.get("issue") or "").strip() and check_result.get("extracted_issue"):
                row["issue"] = check_result["extracted_issue"]
            if not (row.get("pages") or "").strip() and check_result.get("extracted_pages"):
                row["pages"] = check_result["extracted_pages"]

            row["evidence_type"] = ss.classify_evidence(row)
            row["source_tier"] = ss.classify_source_tier(row)

            abstract_len = len((row.get("abstract") or "").strip())
            has_oa = bool((row.get("open_access_url") or "").strip())
            has_core = all(bool((row.get(f) or "").strip()) for f in ("title", "authors", "year", "venue"))

            if row.get("source_tier") == "T4":
                row["verification_level"] = "L3" if (abstract_len >= 80 or has_oa) else "L2"
                row["verification_status"] = "L3_preprint_verified" if (abstract_len >= 80 or has_oa) else "L2_repo_url_verified"
            elif abstract_len >= 80 and has_core and (sim >= 0.80 or not row_title):
                row["verification_level"] = "L4"
                row["verification_status"] = "L4_ready_for_citation"
            elif abstract_len >= 80 or has_oa:
                row["verification_level"] = "L3"
                row["verification_status"] = "L3_abstract_checked" if abstract_len >= 80 else "L3_oa_link_verified"
            else:
                row["verification_level"] = "L2"
                row["verification_status"] = "L2_repo_url_verified"

    else:
        # Verification failed, not found, or blocked by WAF/network
        has_l1_meta = bool(row_title and (row.get("authors") or "").strip() and (row.get("year") or "").strip())
        is_waf_or_transient = (
            status.startswith("http_error_") and status not in {"http_error_404", "http_error_410"}
        ) or status in {"unreachable", "error"}
        if is_waf_or_transient and has_l1_meta and not (row.get("doi") or "").strip():
            row["verification_level"] = "L1"
            row["verification_status"] = f"L1_repo_waf_or_unreachable({status})"
            add_note(f"repo_unreachable_or_waf:{status}")
        else:
            row["verification_level"] = "L0"
            row["verification_status"] = f"L0_{status or 'unverified'}"
            add_note(f"verify_failed:{status}")

    row["notes"] = "; ".join(notes_list)
    row["evidence_type"] = ss.classify_evidence(row)
    row["source_tier"] = ss.classify_source_tier(row)
    return row


def write_markdown(results, out_path):
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as handle:
        handle.write("# DOI & Source Verification Report\n\n")
        handle.write(f"Generated (UTC): `{datetime.now(timezone.utc).isoformat()}`\n\n")

        for item in results:
            ident = item.get("doi") or item.get("url") or "Unknown"
            handle.write(f"## Target: `{ident}`\n\n")
            handle.write(f"- **Status**: `{item.get('status', '')}`\n")
            if item.get("verification_level"):
                handle.write(f"- **Verification Level**: `{item.get('verification_level')}` (`{item.get('verification_status', '')}`)\n")
            if item.get("source_tier"):
                handle.write(f"- **Source Tier**: `{item.get('source_tier')}`\n")
            if item.get("title_similarity") is not None:
                handle.write(f"- **Title Similarity**: `{item.get('title_similarity')}`\n")
            if item.get("title"):
                handle.write(f"- **Title**: {item.get('title')}\n")
            if item.get("authors"):
                handle.write(f"- **Authors**: {item.get('authors')}\n")
            if item.get("year"):
                handle.write(f"- **Year**: {item.get('year')}\n")
            if item.get("sinta_rank"):
                handle.write(f"- **SINTA Rank**: `{item.get('sinta_rank')}`\n")
            if item.get("claim_supported"):
                handle.write(f"- **Claim Supported**: `{item.get('claim_supported')}`\n")
            if item.get("evidence_location"):
                handle.write(f"- **Evidence Location**: {item.get('evidence_location')}\n")
            if item.get("limitations"):
                handle.write(f"- **Limitations**: {item.get('limitations')}\n")
            if item.get("venue"):
                handle.write(f"- **Venue**: {item.get('venue')}\n")
            if item.get("type"):
                handle.write(f"- **Type**: {item.get('type')}\n")
            if item.get("url"):
                handle.write(f"- **URL**: {item.get('url')}\n")
            if item.get("error"):
                handle.write(f"- **Error**: {item.get('error')}\n")
            handle.write("\n")


def _is_local_id_repo_url(url):
    if not url:
        return False
    u = url.lower()
    if any(d in u for d in (".ac.id", ".go.id", ".or.id", ".my.id", ".web.id", ".co.id", "neliti.com", "garuda.")):
        return True
    if re.search(r"https?://[^/]+\.id(?:/|$)", u):
        return True
    if ss.ID_JOURNAL_URL_RE.search(u) or ss.ID_THESIS_REPO_URL_RE.search(u):
        return True
    return False


def run_csv_autosync(csv_path, style=None, out_json=None, out_md=None, sleep_sec=0.4, extract_pdf=False, download_pdf=False):
    if not os.path.isfile(csv_path):
        print(f"[ERROR] CSV file not found: {csv_path}", file=sys.stderr)
        sys.exit(1)

    rows = ss.load_existing_csv(csv_path)
    outdir = os.path.dirname(os.path.abspath(csv_path)) or "outputs"

    verification_records = []
    queries_seen = []

    for row in rows:
        for note_part in (row.get("notes") or "").split(";"):
            note_part = note_part.strip()
            if note_part.startswith("query:"):
                q_val = note_part[6:].strip()
                if q_val and q_val not in queries_seen:
                    queries_seen.append(q_val)

        clean_doi = ss.normalize_doi(row.get("doi"))
        row["doi"] = clean_doi

        if clean_doi:
            res = crossref_check(clean_doi)
            sim = title_similarity(row.get("title", ""), res.get("title", "") or res.get("full_title", ""))
            res["title_similarity"] = sim
            if res.get("status") == "not_found":
                # Only fallback for local Indonesian OJS/ETD URLs (.ac.id/Garuda/Neliti) where editors
                # sometimes mint unregistered DOIs, AND require verified title match (>= 0.65) or direct PDF.
                for cand_url in (row.get("url") or "", row.get("open_access_url") or ""):
                    cand_url = cand_url.strip()
                    if not cand_url or "doi.org/" in cand_url.lower() or not _is_local_id_repo_url(cand_url):
                        continue
                    repo_res = verify_repository_url(cand_url, expected_title=row.get("title", ""))
                    repo_ok = repo_res.get("status") == "valid_pdf_url" or (
                        repo_res.get("status") == "valid_repo_url" and repo_res.get("title_similarity", 0.0) >= 0.65
                    )
                    if repo_ok:
                        row["notes"] = "; ".join(filter(None, [row.get("notes", ""), f"unregistered_doi:{clean_doi}"]))
                        row["doi"] = ""
                        res = repo_res
                        break
            promote_row_verification(row, res)
            for k in ("title", "authors", "year", "venue"):
                if not res.get(k) and row.get(k):
                    res[k] = row[k]
        else:
            primary_url = (row.get("url") or "").strip()
            oa_url = (row.get("open_access_url") or "").strip()
            target_url = primary_url or oa_url
            if target_url:
                res = verify_repository_url(target_url, expected_title=row.get("title", ""))
                repo_ok = res.get("status") == "valid_pdf_url" or (
                    res.get("status") == "valid_repo_url" and res.get("title_similarity", 0.0) >= 0.65
                )
                if not repo_ok and oa_url and oa_url != target_url:
                    oa_res = verify_repository_url(oa_url, expected_title=row.get("title", ""))
                    if oa_res.get("status") == "valid_pdf_url" or (
                        oa_res.get("status") == "valid_repo_url" and oa_res.get("title_similarity", 0.0) >= 0.65
                    ):
                        res = oa_res
                promote_row_verification(row, res)
                res["title"] = row.get("title", "")
                res["authors"] = row.get("authors", "")
                res["year"] = row.get("year", "")
                res["venue"] = row.get("venue", "")
            else:
                row["verification_level"] = "L0"
                row["verification_status"] = "L0_missing_doi_and_url"
                res = {
                    "title": row.get("title", ""),
                    "status": "missing_doi_and_url",
                    "verification_level": "L0",
                    "verification_status": "L0_missing_doi_and_url",
                    "source_tier": row.get("source_tier", "T1"),
                }

        # SINTA rank lookup for T2 / Indonesian journal rows if missing
        if row.get("source_tier") == "T2" and not row.get("sinta_rank"):
            s_rank = ss.lookup_sinta_rank(
                venue=row.get("venue"),
                issn=ss.extract_issn(row),
                detail_url=row.get("url"),
            )
            row["sinta_rank"] = s_rank

        # PDF download & extraction if requested
        if download_pdf or extract_pdf:
            pdf_oa = (row.get("open_access_url") or "").strip()
            if not pdf_oa and (row.get("url") or "").lower().endswith(".pdf"):
                pdf_oa = row.get("url").strip()
            if pdf_oa and ss._is_public_http_url(pdf_oa):
                pdf_dir = os.path.join(outdir, "pdfs")
                os.makedirs(pdf_dir, exist_ok=True)
                cite_key = row.get("cite_key") or f"ref_{len(verification_records) + 1}"
                pdf_path = os.path.join(pdf_dir, f"{cite_key}.pdf")
                dl_ok = ss.download_pdf(pdf_oa, pdf_path)
                if dl_ok and extract_pdf:
                    p_text = ss.extract_pdf_text(pdf_path)
                    sections = ss.parse_pdf_sections(p_text)
                    row["claim_supported"] = sections["claim_supported"]
                    row["evidence_location"] = sections["evidence_location"]
                    row["limitations"] = sections["limitations"]
                    if row.get("verification_level") in {"L2", "L3"}:
                        row["verification_level"] = "L3"
                        row["verification_status"] = "L3_fulltext_checked"

        res["verification_level"] = row.get("verification_level")
        res["verification_status"] = row.get("verification_status")
        res["source_tier"] = row.get("source_tier")
        for k in ("sinta_rank", "claim_supported", "evidence_location", "limitations"):
            if row.get(k):
                res[k] = row[k]

        verification_records.append(res)
        time.sleep(sleep_sec if clean_doi else sleep_sec * 0.5)

    query_label = "; ".join(queries_seen) if queries_seen else "Verified Literature Set"
    csv_out, bib_out, md_out = ss.write_outputs(outdir, query_label, rows, style=style)

    level_summary = {"L0": 0, "L1": 0, "L2": 0, "L3": 0, "L4": 0}
    tier_summary = {"T1": 0, "T2": 0, "T3": 0, "T4": 0}
    for r in rows:
        lvl = r.get("verification_level", "L0")
        tr = r.get("source_tier", "T1")
        level_summary[lvl] = level_summary.get(lvl, 0) + 1
        tier_summary[tr] = tier_summary.get(tr, 0) + 1

    summary_payload = {
        "synced_csv": csv_out,
        "synced_bib": bib_out,
        "synced_md": md_out,
        "citation_style": (style or ss.DEFAULT_STYLE).lower(),
        "total_records": len(rows),
        "tier_counts": tier_summary,
        "verification_level_counts": level_summary,
        "results": verification_records,
    }

    if out_json:
        os.makedirs(os.path.dirname(os.path.abspath(out_json)), exist_ok=True)
        with open(out_json, "w", encoding="utf-8") as handle:
            json.dump(summary_payload, handle, indent=2, ensure_ascii=False)

    if out_md:
        write_markdown(verification_records, out_md)

    print(json.dumps(summary_payload, indent=2, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(
        description="Verify DOIs via Crossref/Handle and auto-sync verification levels (L0-L4) with literature.csv, references.bib, and references.md."
    )
    parser.add_argument("--doi", action="append", help="Single or multiple DOIs to verify.")
    parser.add_argument("--file", help="File containing one DOI per line.")
    parser.add_argument(
        "--csv",
        help="Path to outputs/literature.csv for automatic verification & L0-L4 sync across CSV, BibTeX, and Markdown.",
    )
    parser.add_argument(
        "--extract-pdf",
        action="store_true",
        help="Download OA PDFs and extract Methodology, Results, and Limitations sections.",
    )
    parser.add_argument(
        "--download-pdf",
        action="store_true",
        help="Download Open Access PDFs to <outdir>/pdfs/<cite_key>.pdf.",
    )
    parser.add_argument(
        "--style",
        default=ss.DEFAULT_STYLE,
        choices=sorted(ss.VALID_STYLES),
        help=f"Citation style when syncing references.md (default: {ss.DEFAULT_STYLE}).",
    )
    parser.add_argument("--out-json", help="Optional JSON output path.")
    parser.add_argument("--out-md", help="Optional Markdown verification report path.")
    parser.add_argument("--sleep", type=float, default=0.4, help="Polite delay between requests in seconds.")

    args = parser.parse_args()

    if args.csv:
        run_csv_autosync(
            csv_path=args.csv,
            style=args.style,
            out_json=args.out_json,
            out_md=args.out_md,
            sleep_sec=args.sleep,
            extract_pdf=args.extract_pdf,
            download_pdf=args.download_pdf,
        )
        return

    dois = []
    if args.doi:
        for d in args.doi:
            if d and d.strip():
                dois.append(d.strip())

    if args.file:
        with open(args.file, "r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if line and not line.startswith("#"):
                    dois.append(line)

    if not dois:
        parser.error("Provide --csv, --doi, or --file.")

    results = []
    for original in dois:
        clean_doi = ss.normalize_doi(original)
        if not clean_doi:
            results.append(
                {
                    "doi": original,
                    "status": "invalid_doi_format",
                    "checked_at_utc": datetime.now(timezone.utc).isoformat(),
                }
            )
            continue

        result = crossref_check(clean_doi)
        results.append(result)
        time.sleep(args.sleep)

    print(json.dumps(results, indent=2, ensure_ascii=False))

    if args.out_json:
        os.makedirs(os.path.dirname(os.path.abspath(args.out_json)), exist_ok=True)
        with open(args.out_json, "w", encoding="utf-8") as handle:
            json.dump(results, handle, indent=2, ensure_ascii=False)
        print(f"JSON saved to: {args.out_json}", file=sys.stderr)

    if args.out_md:
        write_markdown(results, args.out_md)
        print(f"Markdown saved to: {args.out_md}", file=sys.stderr)


if __name__ == "__main__":
    main()
