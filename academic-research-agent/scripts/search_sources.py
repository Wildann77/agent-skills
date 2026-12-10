#!/usr/bin/env python3
"""
search_sources.py

Pencarian sumber akademik multi-API (Zero-Key Default + Opsional .env):
- OpenAlex (openalex)
- Crossref (crossref)
- Semantic Scholar (semanticscholar)
- PubMed / NCBI E-utilities dengan efetch XML abstrak penuh (pubmed)
- arXiv tanpa exact-phrase lock salah (arxiv)
- Tavily Web Search khusus riset/repositori (tavily - Mode Hemat Kuota)
- Serper Google Scholar & Search khusus riset/repositori (serper - Mode Hemat Kuota)

Mendukung:
- Filter CLI: --country, --lang, --type, --year-from, --year-to, --oa-only, --append, multi-query
- Mode Hemat Kuota: tavily & serper otomatis aktif hanya saat filter riset/skripsi Indonesia
  (--country ID atau --type thesis|dissertation|skripsi) atau dipanggil eksplisit lewat --sources
- Traceability 2 Dimensi: Source Tier (T1-T4) x Verification Level (L0-L4)
- Output:
  1. outputs/literature.csv (Tabel metadata & status verifikasi)
  2. outputs/references.bib (BibTeX source of truth agnostik format)
  3. outputs/references.md (Daftar pustaka terformat: apa7, ieee, vancouver, harvard + anotasi)

Hanya memakai Python standard library.
"""

import argparse
import csv
import html
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path


def load_dotenv():
    """Load .env file from CWD or skill root using Python standard library only."""
    skill_root = Path(__file__).resolve().parent.parent
    candidates = [Path.cwd() / ".env", skill_root / ".env"]
    for env_path in candidates:
        if not env_path.is_file():
            continue
        try:
            with open(env_path, "r", encoding="utf-8") as handle:
                for raw_line in handle:
                    line = raw_line.strip()
                    if not line or line.startswith("#"):
                        continue
                    if line.startswith("export "):
                        line = line[7:].strip()
                    if "=" not in line:
                        continue
                    key, val = line.split("=", 1)
                    key = key.strip()
                    val = val.strip()
                    if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
                        val = val[1:-1]
                    if key and val and not os.environ.get(key):
                        os.environ[key] = val
        except OSError:
            pass


load_dotenv()

MAILTO = os.getenv("RESEARCH_MAILTO", "academic-research-agent@example.com").strip() or "academic-research-agent@example.com"
USER_AGENT = f"AcademicResearchAgent/1.0 (mailto:{MAILTO})"
DEFAULT_STYLE = os.getenv("CITATION_STYLE", "apa7").strip().lower() or "apa7"
VALID_STYLES = {"apa7", "ieee", "vancouver", "harvard"}
if DEFAULT_STYLE not in VALID_STYLES:
    DEFAULT_STYLE = "apa7"

TAG_RE = re.compile(r"<[^>]+>")
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"<>]+", re.IGNORECASE)
YEAR_RE = re.compile(r"\b(18\d{2}|19\d{2}|20\d{2})\b")

CSV_FIELDNAMES = [
    "cite_key",
    "source_tier",
    "sinta_rank",
    "verification_level",
    "verification_status",
    "evidence_type",
    "source_api",
    "title",
    "authors",
    "year",
    "venue",
    "volume",
    "issue",
    "pages",
    "type",
    "doi",
    "pmid",
    "arxiv_id",
    "url",
    "open_access_url",
    "country",
    "language",
    "claim_supported",
    "evidence_location",
    "limitations",
    "notes",
    "abstract",
]


AUTHOR_SUFFIX_MAP = {
    "jr": "Jr.",
    "jr.": "Jr.",
    "sr": "Sr.",
    "sr.": "Sr.",
    "ii": "II",
    "iii": "III",
    "iv": "IV",
    "2nd": "II",
    "3rd": "III",
    "4th": "IV",
}

NOBILITY_PARTICLES = {
    "van",
    "von",
    "de",
    "del",
    "della",
    "di",
    "da",
    "dos",
    "das",
    "du",
    "des",
    "le",
    "la",
    "ten",
    "ter",
    "te",
    "der",
    "den",
    "los",
    "las",
    "bin",
    "binti",
    "ibn",
    "al",
    "el",
}


ACADEMIC_PREFIX_RE = re.compile(
    r"(?:^|(?<=[\s,;]))(?:Prof(?:esor)?\.?|Drs\.?|Dra\.?|Ir\.?|Drg\.?|Ns\.?|Apt\.?|Bdn\.?|K\.?H\.?|Hj\.|H\.|Dr\.)\s*",
    re.IGNORECASE,
)

ACADEMIC_DEGREE_RE = re.compile(
    r"(?:,\s*|\.\s+|\s+|^)(?:"
    r"Ph\.?\s*D\.?|M\.?\s*Eng(?:\.?\s*Sc)?\.?|B\.?\s*Eng\.?|M\.?\s*Sc\.?|B\.?\s*Sc\.?|M\.?\s*Phil\.?|"
    r"M\.?\s*Tech\.?|B\.?\s*Tech\.?|M\.?\s*B\.?\s*A\.?|LL\.?\s*[BM]\.?|"
    r"S\.\s*(?:T|Kom|Si|Pd(?:\.I)?|E(?:\.Sy)?|H|Sos|I\.?Kom|Psi|Ked|KM|Kep|Farm|Gz|Pt|P|Hut|Pi|Kel|Sn|Ds|Hum|Ag|Fil|IP|AP|AB|Par|Tr(?:\.\w+)?|ST|Ak)\.?|"
    r"M\.\s*(?:T|Kom|Si|Pd(?:\.I)?|E(?:\.Sy)?|M|H|Sos|I\.?Kom|Psi|Ked|KM|Kes|Kep|Farm|Gz|Pt|P|Hut|Pi|Sn|Ds|Hum|Ag|Fil|IP|AP|AB|Par|Cs|TI|ST|Ak|Kn|Biomed|Erg)\.?|"
    r"A\.?\s*Md(?:\.\s*[A-Za-z]+)?\.?|Sp\.\s*[A-Za-z]{1,4}\.?"
    r")(?=$|[\s,;.])",
    re.IGNORECASE,
)

STUDENT_ID_RE = re.compile(
    r"(?:\(\s*[A-Za-z0-9.\-]{5,}\s*\)|\b(?:nim|npm|nrp)\s*[:.]?\s*[A-Za-z0-9.\-]{4,}\b|\b[A-Za-z]?\d{5,}[A-Za-z0-9.\-]*\b)",
    re.IGNORECASE,
)


def normalize_author_suffix(token):
    if not token:
        return ""
    return AUTHOR_SUFFIX_MAP.get(str(token).strip().lower().rstrip(","), "")


def strip_tags(value):
    """Strip XML/HTML tags, decode HTML entities (including double-escaped), and normalize whitespace."""
    if not value:
        return ""
    text = str(value)
    for _ in range(3):
        unescaped = html.unescape(text)
        if unescaped == text:
            break
        text = unescaped
    text = TAG_RE.sub(" ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def strip_academic_degrees(text):
    """Remove academic degrees, titles (Dr., Ir., S.T., M.T., Ph.D., etc.), and student ID numbers."""
    if not text:
        return ""
    s = str(text)
    s = STUDENT_ID_RE.sub(" ", s)
    for _ in range(4):
        prev = s
        s = ACADEMIC_DEGREE_RE.sub(" ", s)
        s = ACADEMIC_PREFIX_RE.sub(" ", s)
        if s == prev:
            break
    # Clean stray trailing periods on word tokens like "Suryawan." while keeping single-letter initials "J."
    s = re.sub(r"\b([A-Za-z]{2,})\.(?=\s|$|,)", r"\1", s)
    s = re.sub(r"\s*,\s*(?:,\s*)+", ", ", s)
    return re.sub(r"\s+", " ", s).strip(" ,;-")


def clean_author_token(name):
    """
    Clean single author display name:
    - remove placeholder tokens ('not provided', 'none', 'null', 'unknown')
    - remove academic titles/degrees ('S.T.', 'M.T.', 'Ph.D', 'Ir.', 'Dr.') and student ID numbers (NIM/NRP)
    - preserve generational suffixes ('John Smith, Jr.' -> 'John Smith Jr.', 'Smith, John, Jr.' -> 'John Smith Jr.')
    - normalize 'Family, Given' to 'Given Family'
    - collapse consecutive duplicate name tokens ('Putro Putro' -> 'Putro', 'Jesan, Jesan' -> 'Jesan')
    - normalize ALL-CAPS full words while keeping compact uppercase initial blocks ('MD', 'AZ')
    """
    if not name:
        return ""
    s = strip_tags(name)
    s = re.sub(r"\b(?:not\s+provided|none|null|unknown)\b", "", s, flags=re.IGNORECASE)
    s = strip_academic_degrees(s)
    if not s:
        return ""

    if "," in s:
        parts = [p.strip() for p in s.split(",") if p.strip()]
        if len(parts) == 2:
            sfx = normalize_author_suffix(parts[1])
            if sfx:
                s = f"{parts[0]} {sfx}"
            else:
                s = f"{parts[1]} {parts[0]}"
        elif len(parts) == 3:
            sfx = normalize_author_suffix(parts[2])
            if sfx:
                s = f"{parts[1]} {parts[0]} {sfx}"
            else:
                s = " ".join(parts)

    s = strip_academic_degrees(s)
    raw_tokens = s.split()
    if len(raw_tokens) >= 3:
        sfx = normalize_author_suffix(raw_tokens[-1])
        if sfx:
            raw_tokens[-1] = sfx

    # Deduplicate consecutive identical tokens (e.g. 'Jesan Jesan' -> 'Jesan', 'Putro Putro' -> 'Putro')
    deduped = []
    for tok in raw_tokens:
        if deduped and deduped[-1].lower().rstrip(".") == tok.lower().rstrip("."):
            continue
        deduped.append(tok)

    # Normalize ALL-CAPS name words while preserving generational suffixes and 1-3 letter initial blocks
    all_alpha_upper = sum(1 for t in deduped if t.isalpha() and len(t) >= 3 and t.isupper())
    norm_tokens = []
    for idx, tok in enumerate(deduped):
        sfx = normalize_author_suffix(tok)
        if sfx:
            norm_tokens.append(sfx)
            continue
        core = tok.rstrip(".")
        is_last = idx == len(deduped) - 1
        if core.isalpha() and core.isupper():
            if len(core) >= 4 or (len(core) == 3 and (is_last or all_alpha_upper >= 2)):
                norm_tokens.append(core.capitalize())
                continue
        norm_tokens.append(tok)

    s = " ".join(norm_tokens)
    s = re.sub(r"\s+", " ", s).lstrip(" ,;.").rstrip(" ,;")
    if s.endswith(".") and s.split() and not normalize_author_suffix(s.split()[-1]) and len(s.split()[-1].rstrip(".")) > 1:
        s = s.rstrip(".")
    return s




def normalize_doi(value):
    """
    Normalize DOI and strip trailing punctuation cleanly while preserving
    legitimate balanced parentheses inside DOIs (e.g. 10.1016/s0021-9258(18)34217-x).
    """
    if not value:
        return ""
    text = html.unescape(str(value)).strip()
    text = re.sub(r"^https?://(dx\.)?doi\.org/", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^(urn:)?doi:\s*", "", text, flags=re.IGNORECASE)
    match = DOI_RE.search(text)
    if not match:
        return ""
    doi = match.group(0)
    # Strip trailing punctuation and unbalanced closing brackets/parens
    while doi:
        if doi[-1] in ".,;:'\"?!]}>":
            doi = doi[:-1]
        elif doi.endswith(")") and doi.count(")") > doi.count("("):
            doi = doi[:-1]
        elif doi.endswith("]") and doi.count("]") > doi.count("["):
            doi = doi[:-1]
        else:
            break
    return doi.lower()


def normalize_pmid(value):
    if not value:
        return ""
    text = str(value).strip()
    text = re.sub(r"^https?://pubmed\.ncbi\.nlm\.nih\.gov/", "", text, flags=re.IGNORECASE)
    text = text.strip("/")
    digits = re.search(r"\b(\d{4,10})\b", text)
    return digits.group(1) if digits else ""


def http_get(url, headers=None, timeout=45, retries=2):
    req_headers = {
        "User-Agent": USER_AGENT,
        "Accept": "*/*",
    }
    if headers:
        req_headers.update(headers)

    last_err = None
    for attempt in range(retries + 1):
        try:
            request = urllib.request.Request(url, headers=req_headers)
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            last_err = exc
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(1.2 * (attempt + 1))
                continue
            raise
        except Exception as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(0.8 * (attempt + 1))
                continue
            raise
    raise last_err


def http_get_json(url, headers=None, timeout=45, retries=2):
    req_headers = {"Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    data = http_get(url, headers=req_headers, timeout=timeout, retries=retries)
    return json.loads(data.decode("utf-8", errors="replace"))


def http_post_json(url, payload, headers=None, timeout=35, retries=1):
    req_headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    if headers:
        req_headers.update(headers)
    body = json.dumps(payload).encode("utf-8")

    last_err = None
    for attempt in range(retries + 1):
        try:
            request = urllib.request.Request(url, data=body, headers=req_headers, method="POST")
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read()
                return json.loads(raw.decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            last_err = exc
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(1.2 * (attempt + 1))
                continue
            raise
        except Exception as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(0.8 * (attempt + 1))
                continue
            raise
    raise last_err


def openalex_abstract_from_inverted(inverted_index):
    if not isinstance(inverted_index, dict) or not inverted_index:
        return ""
    positions = []
    for word, pos_list in inverted_index.items():
        if not isinstance(pos_list, list):
            continue
        for pos in pos_list:
            if isinstance(pos, int):
                positions.append((pos, word))
    if not positions:
        return ""
    positions.sort(key=lambda x: x[0])
    abstract = " ".join(word for _, word in positions)
    return strip_tags(abstract)[:2000]


def map_openalex_type(doc_type):
    """
    Map CLI --type to OpenAlex work type.
    CRITICAL FIX: OpenAlex uses 'dissertation' for theses/dissertations, NOT 'thesis'.
    """
    if not doc_type:
        return ""
    t = doc_type.strip().lower()
    mapping = {
        "thesis": "dissertation",
        "dissertation": "dissertation",
        "skripsi": "dissertation",
        "tesis": "dissertation",
        "disertasi": "dissertation",
        "article": "article",
        "journal-article": "article",
        "journal": "article",
        "primary": "article",
        "review": "review",
        "systematic_review": "review",
        "meta_analysis": "review",
        "preprint": "preprint",
        "book": "book",
        "book-chapter": "book-chapter",
        "dataset": "dataset",
        "report": "report",
    }
    return mapping.get(t, t)


def _parse_openalex_work_dict(work, note="", filters=None):
    filters = filters or {}
    doi = normalize_doi(work.get("doi"))
    ids_dict = work.get("ids") or {}
    pmid = normalize_pmid(ids_dict.get("pmid"))

    primary_location = work.get("primary_location") or {}
    source = primary_location.get("source") or {}
    venue = source.get("display_name") or ""
    landing_page = primary_location.get("landing_page_url") or ""
    pdf_url = primary_location.get("pdf_url") or ""
    oa_info = work.get("open_access") or {}
    oa_url = oa_info.get("oa_url") or pdf_url or ""

    if doi and not landing_page and not oa_url:
        landing_page = f"https://doi.org/{doi}"

    authors = []
    countries = []
    for authorship in work.get("authorships", [])[:12]:
        author = authorship.get("author") or {}
        name = clean_author_token(author.get("display_name"))
        if name:
            authors.append(name)
        for inst in authorship.get("institutions", []) or []:
            cc = inst.get("country_code")
            if cc and cc not in countries:
                countries.append(cc)
            if not venue and inst.get("display_name") and (work.get("type") == "dissertation"):
                venue = inst.get("display_name")

    biblio = work.get("biblio") or {}
    volume = str(biblio.get("volume") or "")
    issue = str(biblio.get("issue") or "")
    first_page = str(biblio.get("first_page") or "")
    last_page = str(biblio.get("last_page") or "")
    pages = f"{first_page}-{last_page}".strip("-") if (first_page or last_page) else ""

    arxiv_id = ""
    for check_url in (landing_page, oa_url):
        m = re.search(r"arxiv\.org/(?:abs|pdf)/([0-9]{4}\.[0-9]{4,5}(?:v\d+)?)", check_url or "", re.I)
        if m:
            arxiv_id = m.group(1)
            break

    item = {
        "source_api": "OpenAlex",
        "title": strip_tags(work.get("display_name") or work.get("title")),
        "authors": ", ".join(authors),
        "year": str(work.get("publication_year") or ""),
        "venue": strip_tags(venue),
        "volume": volume,
        "issue": issue,
        "pages": pages,
        "type": work.get("type") or "",
        "doi": doi,
        "pmid": pmid,
        "arxiv_id": arxiv_id,
        "url": landing_page or oa_url or (work.get("id") or ""),
        "open_access_url": oa_url,
        "country": ",".join(countries) or (filters.get("country", "").upper() if filters.get("country") else ""),
        "language": work.get("language") or "",
        "abstract": openalex_abstract_from_inverted(work.get("abstract_inverted_index")),
        "notes": note,
    }
    item["evidence_type"] = classify_evidence(item)
    item["source_tier"] = classify_source_tier(item)
    return item


def openalex_search(query, max_results, filters=None):
    filters = filters or {}
    limit = min(max(1, int(max_results)), 50)

    params = {
        "search": query,
        "per-page": str(limit),
        "mailto": MAILTO,
    }

    api_key = os.getenv("OPENALEX_API_KEY", "").strip()
    if api_key:
        params["api_key"] = api_key

    oa_filters = []
    if filters.get("country"):
        oa_filters.append(f"institutions.country_code:{filters['country'].upper()}")
    if filters.get("lang"):
        oa_filters.append(f"language:{filters['lang'].lower()}")
    if filters.get("type"):
        mapped_type = map_openalex_type(filters["type"])
        if mapped_type:
            oa_filters.append(f"type:{mapped_type}")
    if filters.get("year_from"):
        oa_filters.append(f"from_publication_date:{int(filters['year_from'])}-01-01")
    if filters.get("year_to"):
        oa_filters.append(f"to_publication_date:{int(filters['year_to'])}-12-31")
    if filters.get("oa_only"):
        oa_filters.append("is_oa:true")

    if oa_filters:
        params["filter"] = ",".join(oa_filters)

    url = "https://api.openalex.org/works?" + urllib.parse.urlencode(params)

    try:
        payload = http_get_json(url)
    except Exception as exc:
        print(f"[WARN] OpenAlex error for '{query}': {exc}", file=sys.stderr)
        return []

    items = []
    for work in payload.get("results", []):
        items.append(_parse_openalex_work_dict(work, note=f"query:{query}", filters=filters))

    return items


def run_citation_snowballing(seed, depth=1, max_per_direction=15, filters=None, sleep=0.5):
    """
    Citation Snowballing (Forward & Backward Chaining).
    Uses OpenAlex API with Semantic Scholar fallback.
    - Backward citations: referenced_works
    - Forward citations: cites:{openalex_id} or cited_by_api_url
    Recurse if depth == 2.
    """
    if not seed or not str(seed).strip():
        return []

    seed_str = str(seed).strip()
    clean_seed_doi = normalize_doi(seed_str)
    filters = filters or {}
    items = []
    seen_ids = set()

    # Step 1: Resolve seed work in OpenAlex
    seed_work = None
    openalex_url = None
    if seed_str.startswith("W") and seed_str[1:].isdigit():
        openalex_url = f"https://api.openalex.org/works/{seed_str}?mailto={MAILTO}"
    elif "openalex.org/W" in seed_str:
        w_id = seed_str.rstrip("/").split("/")[-1]
        openalex_url = f"https://api.openalex.org/works/{w_id}?mailto={MAILTO}"
    elif clean_seed_doi:
        openalex_url = f"https://api.openalex.org/works/https://doi.org/{clean_seed_doi}?mailto={MAILTO}"

    if openalex_url:
        try:
            seed_work = http_get_json(openalex_url, timeout=20)
        except Exception as exc:
            print(f"[WARN] OpenAlex seed lookup failed for {seed_str}: {exc}", file=sys.stderr)

    if seed_work and seed_work.get("id"):
        seed_item = _parse_openalex_work_dict(seed_work, note=f"snowball_seed:{seed_str}", filters=filters)
        items.append(seed_item)
        seed_openalex_id = seed_work["id"].rstrip("/").split("/")[-1]
        seen_ids.add(seed_openalex_id)

        # Backward citations (referenced_works)
        raw_ref_ids = [w.rstrip("/").split("/")[-1] for w in seed_work.get("referenced_works", []) if w]
        if raw_ref_ids:
            chunk = raw_ref_ids[:max_per_direction]
            try:
                fetch_url = f"https://api.openalex.org/works?filter=openalex_id:{'|'.join(chunk)}&per-page={len(chunk)}&mailto={MAILTO}"
                resp = http_get_json(fetch_url, timeout=25)
                for w in resp.get("results", []):
                    w_id = w.get("id", "").rstrip("/").split("/")[-1]
                    if w_id and w_id not in seen_ids:
                        seen_ids.add(w_id)
                        items.append(_parse_openalex_work_dict(w, note=f"snowball_backward:{seed_str}", filters=filters))
            except Exception as exc:
                print(f"[WARN] OpenAlex backward snowballing error: {exc}", file=sys.stderr)

        time.sleep(sleep)

        # Forward citations (cites filter)
        try:
            cites_url = f"https://api.openalex.org/works?filter=cites:{seed_openalex_id}&per-page={max_per_direction}&mailto={MAILTO}"
            resp = http_get_json(cites_url, timeout=25)
            for w in resp.get("results", []):
                w_id = w.get("id", "").rstrip("/").split("/")[-1]
                if w_id and w_id not in seen_ids:
                    seen_ids.add(w_id)
                    items.append(_parse_openalex_work_dict(w, note=f"snowball_forward:{seed_str}", filters=filters))
        except Exception as exc:
            print(f"[WARN] OpenAlex forward snowballing error: {exc}", file=sys.stderr)

        # If depth == 2, expand top items from depth 1
        if depth >= 2:
            depth1_ids = [w_id for w_id in list(seen_ids)[:3] if w_id != seed_openalex_id]
            for d1_id in depth1_ids:
                time.sleep(sleep)
                try:
                    cites_url = f"https://api.openalex.org/works?filter=cites:{d1_id}&per-page={max(1, max_per_direction // 2)}&mailto={MAILTO}"
                    resp = http_get_json(cites_url, timeout=25)
                    for w in resp.get("results", []):
                        w_id = w.get("id", "").rstrip("/").split("/")[-1]
                        if w_id and w_id not in seen_ids:
                            seen_ids.add(w_id)
                            items.append(_parse_openalex_work_dict(w, note=f"snowball_depth2_forward:{d1_id}", filters=filters))
                except Exception:
                    pass

    else:
        # Fallback to Semantic Scholar
        s2_id = clean_seed_doi or seed_str
        try:
            s2_url = (
                f"https://api.semanticscholar.org/graph/v1/paper/{s2_id}?"
                f"fields=title,authors,year,venue,externalIds,openAccessPdf,"
                f"references.title,references.authors,references.year,references.venue,references.externalIds,references.openAccessPdf,"
                f"citations.title,citations.authors,citations.year,citations.venue,citations.externalIds,citations.openAccessPdf"
            )
            s2_data = http_get_json(s2_url, timeout=25)
            seed_item = {
                "source_api": "SemanticScholar",
                "title": strip_tags(s2_data.get("title") or ""),
                "authors": ", ".join(clean_author_token(a.get("name")) for a in s2_data.get("authors", []) if a.get("name")),
                "year": str(s2_data.get("year") or ""),
                "venue": strip_tags(s2_data.get("venue") or ""),
                "volume": "",
                "issue": "",
                "pages": "",
                "type": "journal-article",
                "doi": normalize_doi((s2_data.get("externalIds") or {}).get("DOI")),
                "pmid": normalize_pmid((s2_data.get("externalIds") or {}).get("PubMed")),
                "arxiv_id": (s2_data.get("externalIds") or {}).get("ArXiv") or "",
                "url": f"https://doi.org/{clean_seed_doi}" if clean_seed_doi else "",
                "open_access_url": (s2_data.get("openAccessPdf") or {}).get("url") or "",
                "country": "",
                "language": "",
                "abstract": "",
                "notes": f"snowball_seed:{seed_str}",
            }
            seed_item["evidence_type"] = classify_evidence(seed_item)
            seed_item["source_tier"] = classify_source_tier(seed_item)
            items.append(seed_item)

            for ref in (s2_data.get("references") or [])[:max_per_direction]:
                ext = ref.get("externalIds") or {}
                r_item = {
                    "source_api": "SemanticScholar",
                    "title": strip_tags(ref.get("title") or ""),
                    "authors": ", ".join(clean_author_token(a.get("name")) for a in ref.get("authors", []) if a.get("name")),
                    "year": str(ref.get("year") or ""),
                    "venue": strip_tags(ref.get("venue") or ""),
                    "volume": "",
                    "issue": "",
                    "pages": "",
                    "type": "journal-article",
                    "doi": normalize_doi(ext.get("DOI")),
                    "pmid": normalize_pmid(ext.get("PubMed")),
                    "arxiv_id": ext.get("ArXiv") or "",
                    "url": f"https://doi.org/{ext.get('DOI')}" if ext.get("DOI") else "",
                    "open_access_url": (ref.get("openAccessPdf") or {}).get("url") or "",
                    "country": "",
                    "language": "",
                    "abstract": "",
                    "notes": f"snowball_backward:{seed_str}",
                }
                r_item["evidence_type"] = classify_evidence(r_item)
                r_item["source_tier"] = classify_source_tier(r_item)
                items.append(r_item)

            for cit in (s2_data.get("citations") or [])[:max_per_direction]:
                ext = cit.get("externalIds") or {}
                c_item = {
                    "source_api": "SemanticScholar",
                    "title": strip_tags(cit.get("title") or ""),
                    "authors": ", ".join(clean_author_token(a.get("name")) for a in cit.get("authors", []) if a.get("name")),
                    "year": str(cit.get("year") or ""),
                    "venue": strip_tags(cit.get("venue") or ""),
                    "volume": "",
                    "issue": "",
                    "pages": "",
                    "type": "journal-article",
                    "doi": normalize_doi(ext.get("DOI")),
                    "pmid": normalize_pmid(ext.get("PubMed")),
                    "arxiv_id": ext.get("ArXiv") or "",
                    "url": f"https://doi.org/{ext.get('DOI')}" if ext.get("DOI") else "",
                    "open_access_url": (cit.get("openAccessPdf") or {}).get("url") or "",
                    "country": "",
                    "language": "",
                    "abstract": "",
                    "notes": f"snowball_forward:{seed_str}",
                }
                c_item["evidence_type"] = classify_evidence(c_item)
                c_item["source_tier"] = classify_source_tier(c_item)
                items.append(c_item)
        except Exception as exc:
            print(f"[WARN] Semantic Scholar snowball fallback error: {exc}", file=sys.stderr)

    return items


def crossref_search(query, max_results, filters=None):
    filters = filters or {}
    limit = min(max(1, int(max_results)), 50)

    params = {
        "query.bibliographic": query,
        "rows": str(limit),
        "sort": "relevance",
        "mailto": MAILTO,
    }

    cr_filters = []
    if filters.get("year_from"):
        cr_filters.append(f"from-pub-date:{int(filters['year_from'])}")
    if filters.get("year_to"):
        cr_filters.append(f"until-pub-date:{int(filters['year_to'])}")
    if filters.get("type"):
        t = filters["type"].strip().lower()
        cr_type_map = {
            "thesis": "dissertation",
            "dissertation": "dissertation",
            "skripsi": "dissertation",
            "tesis": "dissertation",
            "disertasi": "dissertation",
            "article": "journal-article",
            "journal-article": "journal-article",
            "primary": "journal-article",
            "review": "journal-article",
            "preprint": "posted-content",
            "book": "book",
            "book-chapter": "book-chapter",
            "proceedings": "proceedings-article",
        }
        if t in cr_type_map:
            cr_filters.append(f"type:{cr_type_map[t]}")

    if cr_filters:
        params["filter"] = ",".join(cr_filters)

    url = "https://api.crossref.org/works?" + urllib.parse.urlencode(params)

    try:
        payload = http_get_json(url)
    except Exception as exc:
        print(f"[WARN] Crossref error for '{query}': {exc}", file=sys.stderr)
        return []

    items = []
    for item in payload.get("message", {}).get("items", []):
        doi = normalize_doi(item.get("DOI"))
        title_list = item.get("title") or []
        title = title_list[0] if title_list else ""

        container_list = item.get("container-title") or []
        venue = container_list[0] if container_list else ""
        if not venue and item.get("institution"):
            inst_list = item.get("institution") or []
            if isinstance(inst_list, list) and inst_list and isinstance(inst_list[0], dict):
                venue = inst_list[0].get("name") or ""
        if not venue:
            venue = item.get("publisher") or ""

        year = ""
        for date_field in ("published-print", "published-online", "published", "issued", "created"):
            parts = (item.get(date_field) or {}).get("date-parts", [[]])
            if parts and parts[0] and parts[0][0]:
                year = str(parts[0][0])
                break

        authors = []
        for contributor in item.get("author", [])[:12]:
            given = contributor.get("given", "")
            family = contributor.get("family", "")
            suffix = contributor.get("suffix", "")
            raw_name = f"{given} {family} {suffix}".strip() or contributor.get("name", "")
            cname = clean_author_token(raw_name)
            if cname:
                authors.append(cname)

        oa_url = ""
        for link_info in item.get("link", []) or []:
            if isinstance(link_info, dict) and link_info.get("URL"):
                ctype = (link_info.get("content-type") or "").lower()
                if "pdf" in ctype or "text" in ctype:
                    oa_url = link_info["URL"]
                    break

        landing_url = item.get("URL") or (f"https://doi.org/{doi}" if doi else "")

        record = {
            "source_api": "Crossref",
            "title": strip_tags(title),
            "authors": ", ".join(authors),
            "year": year,
            "venue": strip_tags(venue),
            "volume": str(item.get("volume") or ""),
            "issue": str(item.get("issue") or ""),
            "pages": str(item.get("page") or ""),
            "type": item.get("type") or "",
            "doi": doi,
            "pmid": "",
            "arxiv_id": "",
            "url": landing_url,
            "open_access_url": oa_url,
            "country": "",
            "language": item.get("language") or "",
            "abstract": strip_tags(item.get("abstract", ""))[:2000],
            "notes": f"query:{query}",
        }
        items.append(record)

    return items


def semanticscholar_search(query, max_results, filters=None):
    filters = filters or {}
    limit = min(max(1, int(max_results)), 50)

    params = {
        "query": query,
        "limit": str(limit),
        "fields": "title,authors,year,venue,publicationVenue,externalIds,url,isOpenAccess,openAccessPdf,abstract,publicationTypes",
    }

    yf = filters.get("year_from")
    yt = filters.get("year_to")
    if yf and yt:
        params["year"] = f"{int(yf)}-{int(yt)}"
    elif yf:
        params["year"] = f"{int(yf)}-"
    elif yt:
        params["year"] = f"-{int(yt)}"

    if filters.get("oa_only"):
        params["openAccessPdf"] = ""

    headers = {}
    s2_key = (os.getenv("S2_API_KEY") or os.getenv("SEMANTIC_SCHOLAR_API_KEY") or "").strip()
    if s2_key:
        headers["x-api-key"] = s2_key

    url = "https://api.semanticscholar.org/graph/v1/paper/search?" + urllib.parse.urlencode(params)

    try:
        payload = http_get_json(url, headers=headers, timeout=15, retries=1 if s2_key else 0)
    except urllib.error.HTTPError as exc:
        if exc.code == 429 and not s2_key:
            print(
                f"[WARN] SemanticScholar public rate limit (429) for '{query}' (set S2_API_KEY in .env for dedicated quota).",
                file=sys.stderr,
            )
        else:
            print(f"[WARN] SemanticScholar error for '{query}': {exc}", file=sys.stderr)
        return []
    except Exception as exc:
        print(f"[WARN] SemanticScholar error for '{query}': {exc}", file=sys.stderr)
        return []

    items = []
    for paper in payload.get("data", []) or []:
        ext_ids = paper.get("externalIds") or {}
        doi = normalize_doi(ext_ids.get("DOI"))
        pmid = normalize_pmid(ext_ids.get("PubMed"))
        arxiv_id = str(ext_ids.get("ArXiv") or "").strip()

        authors = []
        for a in paper.get("authors", [])[:12]:
            if isinstance(a, dict) and a.get("name"):
                cname = clean_author_token(a["name"])
                if cname:
                    authors.append(cname)

        pub_venue = paper.get("publicationVenue") or {}
        venue = (pub_venue.get("name") if isinstance(pub_venue, dict) else "") or paper.get("venue") or ""

        oa_pdf = paper.get("openAccessPdf") or {}
        oa_url = oa_pdf.get("url") if isinstance(oa_pdf, dict) else ""

        pub_types = paper.get("publicationTypes") or []
        raw_type = ",".join(pub_types) if isinstance(pub_types, list) and pub_types else "journal-article"

        landing_url = paper.get("url") or (f"https://doi.org/{doi}" if doi else "")

        item = {
            "source_api": "SemanticScholar",
            "title": strip_tags(paper.get("title")),
            "authors": ", ".join(authors),
            "year": str(paper.get("year") or ""),
            "venue": strip_tags(venue),
            "volume": "",
            "issue": "",
            "pages": "",
            "type": raw_type,
            "doi": doi,
            "pmid": pmid,
            "arxiv_id": arxiv_id,
            "url": landing_url,
            "open_access_url": oa_url or "",
            "country": "",
            "language": "",
            "abstract": strip_tags(paper.get("abstract") or "")[:2000],
            "notes": f"query:{query}",
        }
        items.append(item)

    return items


def pubmed_search(query, max_results, filters=None):
    """
    Search PubMed via NCBI E-utilities (esearch.fcgi + efetch.fcgi XML).
    CRITICAL FIX: Uses efetch.fcgi XML to retrieve full structured abstracts,
    publication types, DOIs, and PMC Open Access links.
    """
    filters = filters or {}
    limit = min(max(1, int(max_results)), 50)
    base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
    api_key = os.getenv("NCBI_API_KEY", "").strip()

    term_parts = [query]
    if filters.get("year_from") or filters.get("year_to"):
        y_from = int(filters.get("year_from") or 1800)
        y_to = int(filters.get("year_to") or 2099)
        term_parts.append(f"({y_from}:{y_to}[dp])")
    if filters.get("type"):
        t = filters["type"].strip().lower()
        if t == "review":
            term_parts.append("Review[pt]")
        elif t == "systematic_review":
            term_parts.append("Systematic Review[pt]")
        elif t == "meta_analysis":
            term_parts.append("Meta-Analysis[pt]")
    if filters.get("oa_only"):
        term_parts.append("free full text[sb]")
    if filters.get("lang"):
        lang_map = {"id": "ind[la]", "en": "eng[la]"}
        if filters["lang"].lower() in lang_map:
            term_parts.append(lang_map[filters["lang"].lower()])

    full_term = " AND ".join(term_parts)

    params = {
        "db": "pubmed",
        "term": full_term,
        "retmode": "json",
        "retmax": str(limit),
        "tool": "academic_research_agent",
        "email": MAILTO,
    }
    if api_key:
        params["api_key"] = api_key

    esearch_url = base + "esearch.fcgi?" + urllib.parse.urlencode(params)

    try:
        payload = http_get_json(esearch_url)
    except Exception as exc:
        print(f"[WARN] PubMed esearch error for '{query}': {exc}", file=sys.stderr)
        return []

    ids = payload.get("esearchresult", {}).get("idlist", [])
    if not ids:
        return []

    time.sleep(0.35)

    efetch_params = {
        "db": "pubmed",
        "id": ",".join(ids),
        "retmode": "xml",
        "tool": "academic_research_agent",
        "email": MAILTO,
    }
    if api_key:
        efetch_params["api_key"] = api_key

    efetch_url = base + "efetch.fcgi?" + urllib.parse.urlencode(efetch_params)

    try:
        raw_xml = http_get(efetch_url)
        root = ET.fromstring(raw_xml)
    except Exception as exc:
        print(f"[WARN] PubMed efetch XML error for '{query}': {exc}", file=sys.stderr)
        return []

    items = []
    for pubmed_article in root.findall(".//PubmedArticle"):
        medline = pubmed_article.find("MedlineCitation")
        if medline is None:
            continue
        pmid = (medline.findtext("PMID") or "").strip()
        article = medline.find("Article")
        if article is None:
            continue

        title_el = article.find("ArticleTitle")
        title = strip_tags("".join(title_el.itertext())) if title_el is not None else ""

        # Extract full abstract from all <AbstractText> sections
        abstract_parts = []
        for ab_el in article.findall(".//Abstract/AbstractText"):
            ab_text = strip_tags("".join(ab_el.itertext()))
            if not ab_text:
                continue
            label = (ab_el.attrib.get("Label") or "").strip()
            if label and not ab_text.lower().startswith(label.lower()):
                abstract_parts.append(f"{label}: {ab_text}")
            else:
                abstract_parts.append(ab_text)
        abstract = " ".join(abstract_parts)[:2000]

        # Authors
        authors = []
        for author_el in article.findall(".//AuthorList/Author")[:12]:
            last = (author_el.findtext("LastName") or "").strip()
            fore = (author_el.findtext("ForeName") or author_el.findtext("Initials") or "").strip()
            suffix = (author_el.findtext("Suffix") or "").strip()
            collective = (author_el.findtext("CollectiveName") or "").strip()
            raw_name = f"{fore} {last} {suffix}".strip() or collective
            cname = clean_author_token(raw_name)
            if cname:
                authors.append(cname)

        # Journal, Year, Volume, Issue, Pages
        journal_el = article.find("Journal")
        venue = ""
        year = ""
        volume = ""
        issue = ""
        if journal_el is not None:
            venue = strip_tags(journal_el.findtext("Title") or journal_el.findtext("ISOAbbreviation") or "")
            ji = journal_el.find("JournalIssue")
            if ji is not None:
                volume = (ji.findtext("Volume") or "").strip()
                issue = (ji.findtext("Issue") or "").strip()
                pubdate = ji.find("PubDate")
                if pubdate is not None:
                    year = (pubdate.findtext("Year") or "").strip()
                    if not year:
                        medline_date = pubdate.findtext("MedlineDate") or ""
                        ym = YEAR_RE.search(medline_date)
                        if ym:
                            year = ym.group(1)

        if not year:
            art_year = article.findtext("ArticleDate/Year") or ""
            if art_year.isdigit():
                year = art_year

        pages = (article.findtext("Pagination/MedlinePgn") or "").strip()

        # Publication types
        pub_types = []
        for pt_el in article.findall(".//PublicationTypeList/PublicationType"):
            if pt_el.text:
                pub_types.append(pt_el.text.strip())
        type_str = ", ".join(pub_types) if pub_types else "journal-article"

        # DOI and PMC ID
        doi = ""
        pmcid = ""
        for id_el in pubmed_article.findall(".//PubmedData/ArticleIdList/ArticleId"):
            id_type = (id_el.attrib.get("IdType") or "").lower()
            val = (id_el.text or "").strip()
            if id_type == "doi" and val:
                doi = normalize_doi(val)
            elif id_type == "pmc" and val:
                pmcid = val

        if not doi:
            for eloc in article.findall("ELocationID"):
                if (eloc.attrib.get("EIdType") or "").lower() == "doi":
                    doi = normalize_doi(eloc.text)
                    if doi:
                        break

        url = f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else (f"https://doi.org/{doi}" if doi else "")
        oa_url = f"https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/" if pmcid else ""

        item = {
            "source_api": "PubMed",
            "title": title,
            "authors": ", ".join(authors),
            "year": year,
            "venue": venue,
            "volume": volume,
            "issue": issue,
            "pages": pages,
            "type": type_str,
            "doi": doi,
            "pmid": pmid,
            "arxiv_id": "",
            "url": url,
            "open_access_url": oa_url,
            "country": "",
            "language": (article.findtext("Language") or "").strip(),
            "abstract": abstract,
            "notes": f"query:{query}" + (f"; pmcid:{pmcid}" if pmcid else ""),
        }
        items.append(item)

    return items


def build_arxiv_search_query(query):
    """
    Build arXiv search_query WITHOUT locking the entire query in exact-phrase quotes.
    Preserves explicitly quoted phrases while joining individual tokens with AND.
    """
    q = (query or "").strip()
    if not q:
        return ""
    if any(prefix in q for prefix in ("all:", "ti:", "au:", "abs:", "cat:")):
        return q

    clauses = []
    # Extract explicitly quoted phrases first
    for phrase in re.findall(r'"([^"]+)"', q):
        clean_p = re.sub(r"[^\w\s\-+.]", " ", phrase).strip()
        if clean_p:
            clauses.append(f'all:"{clean_p}"')

    remainder = re.sub(r'"[^"]+"', " ", q)
    tokens = re.findall(r"[\w\-+.]+", remainder)
    stopwords = {"and", "or", "the", "of", "in", "on", "for", "to", "with"}
    filtered_tokens = [t for t in tokens if t.lower() not in stopwords] or tokens

    for token in filtered_tokens[:10]:
        clauses.append(f"all:{token}")

    return " AND ".join(clauses)


def _arxiv_via_openalex_fallback(query, limit, filters=None):
    """Fallback to OpenAlex's indexed_in:arxiv preprint index when export.arxiv.org rate-limits."""
    filters = dict(filters or {})
    oa_filters = ["indexed_in:arxiv", "type:preprint"]
    if filters.get("year_from"):
        oa_filters.append(f"from_publication_date:{int(filters['year_from'])}-01-01")
    if filters.get("year_to"):
        oa_filters.append(f"to_publication_date:{int(filters['year_to'])}-12-31")

    params = {
        "search": query,
        "per-page": str(limit),
        "filter": ",".join(oa_filters),
        "mailto": MAILTO,
    }
    api_key = os.getenv("OPENALEX_API_KEY", "").strip()
    if api_key:
        params["api_key"] = api_key

    url = "https://api.openalex.org/works?" + urllib.parse.urlencode(params)
    try:
        payload = http_get_json(url, timeout=20, retries=1)
    except Exception as exc:
        print(f"[WARN] arXiv fallback error for '{query}': {exc}", file=sys.stderr)
        return []

    items = []
    for work in payload.get("results", []):
        doi = normalize_doi(work.get("doi"))
        arxiv_id = ""
        m_doi = re.search(r"10\.48550/arxiv\.([0-9]{4}\.[0-9]{4,5}(?:v\d+)?)", doi, re.I)
        if m_doi:
            arxiv_id = m_doi.group(1)

        primary_location = work.get("primary_location") or {}
        landing_page = primary_location.get("landing_page_url") or ""
        oa_url = (work.get("open_access") or {}).get("oa_url") or primary_location.get("pdf_url") or ""
        if not arxiv_id:
            for u in (landing_page, oa_url):
                m_u = re.search(r"arxiv\.org/(?:abs|pdf)/([0-9]{4}\.[0-9]{4,5}(?:v\d+)?)", u or "", re.I)
                if m_u:
                    arxiv_id = m_u.group(1)
                    break

        if arxiv_id and not landing_page:
            landing_page = f"https://arxiv.org/abs/{arxiv_id}"
        if arxiv_id and not oa_url:
            oa_url = f"https://arxiv.org/pdf/{arxiv_id}"

        authors = []
        for authorship in work.get("authorships", [])[:12]:
            author = authorship.get("author") or {}
            cname = clean_author_token(author.get("display_name"))
            if cname:
                authors.append(cname)

        items.append({
            "source_api": "arXiv",
            "title": strip_tags(work.get("display_name") or work.get("title")),
            "authors": ", ".join(authors),
            "year": str(work.get("publication_year") or ""),
            "venue": "arXiv",
            "volume": "",
            "issue": "",
            "pages": "",
            "type": "preprint",
            "doi": doi,
            "pmid": "",
            "arxiv_id": arxiv_id,
            "url": landing_page or oa_url or (f"https://doi.org/{doi}" if doi else ""),
            "open_access_url": oa_url or landing_page,
            "country": "",
            "language": work.get("language") or "en",
            "abstract": openalex_abstract_from_inverted(work.get("abstract_inverted_index")),
            "notes": f"query:{query}; Preprint - peer-review status must be checked.",
        })
    return items


def arxiv_search(query, max_results, filters=None):
    filters = filters or {}
    if filters.get("type"):
        req_type = filters["type"].strip().lower()
        if req_type not in {"preprint", "all"}:
            return []
    if filters.get("lang"):
        req_lang = filters["lang"].strip().lower()
        if req_lang not in {"en", "eng", "english"}:
            return []

    limit = min(max(1, int(max_results)), 50)
    search_query = build_arxiv_search_query(query)
    if not search_query:
        return []

    params = {
        "search_query": search_query,
        "start": "0",
        "max_results": str(limit),
    }

    url = "https://export.arxiv.org/api/query?" + urllib.parse.urlencode(params)

    try:
        raw = http_get(url, timeout=12, retries=0)
        if raw.strip().lower().startswith(b"rate exceeded"):
            return _arxiv_via_openalex_fallback(query, limit, filters=filters)
        root = ET.fromstring(raw)
    except Exception:
        return _arxiv_via_openalex_fallback(query, limit, filters=filters)

    ns = {
        "atom": "http://www.w3.org/2005/Atom",
        "arxiv": "http://arxiv.org/schemas/atom",
    }

    items = []
    for entry in root.findall("atom:entry", ns):
        title = entry.findtext("atom:title", "", ns) or ""
        title = " ".join(title.split())
        if not title or title.lower() == "error":
            continue

        authors = []
        for author in entry.findall("atom:author", ns)[:12]:
            name = author.findtext("atom:name", "", ns)
            cname = clean_author_token(name)
            if cname:
                authors.append(cname)

        published = entry.findtext("atom:published", "", ns) or ""
        year = published[:4] if published[:4].isdigit() else ""

        link = (entry.findtext("atom:id", "", ns) or "").strip()
        arxiv_id = ""
        m = re.search(r"arxiv\.org/abs/([^\s/]+)$", link, re.I)
        if m:
            arxiv_id = m.group(1)

        pdf_url = link
        for l_el in entry.findall("atom:link", ns):
            if l_el.attrib.get("title") == "pdf" or l_el.attrib.get("type") == "application/pdf":
                pdf_url = l_el.attrib.get("href") or pdf_url
                break

        abstract = entry.findtext("atom:summary", "", ns) or ""
        abstract = " ".join(abstract.split())[:2000]

        doi = normalize_doi(entry.findtext("arxiv:doi", "", ns))
        journal_ref = strip_tags(entry.findtext("arxiv:journal_ref", "", ns) or "")

        item = {
            "source_api": "arXiv",
            "title": title,
            "authors": ", ".join(authors),
            "year": year,
            "venue": journal_ref or "arXiv",
            "volume": "",
            "issue": "",
            "pages": "",
            "type": "preprint",
            "doi": doi,
            "pmid": "",
            "arxiv_id": arxiv_id,
            "url": link,
            "open_access_url": pdf_url or link,
            "country": "",
            "language": "en",
            "abstract": abstract,
            "notes": f"query:{query}; Preprint - peer-review status must be checked.",
        }
        items.append(item)

    return items


BROWSER_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

ID_THESIS_REPO_URL_RE = re.compile(
    r"https?://(?:"
    r"(?:eprints|repository|repositori|repo|etd|digilib|dspace|lib|library|openlibrary|scholar|kc|rama|studentpasca|perpus|perpustakaan)\.[^/]+\.ac\.id/"
    r"|[^/]+\.ac\.id/(?:repository|repositori|repo|eprint|eprints|etd|dspace|bitstream|handle|thesis|skripsi|dissertation|tugas-akhir)/"
    r")",
    re.IGNORECASE,
)

ID_JOURNAL_URL_RE = re.compile(
    r"(?:"
    r"https?://(?:journal|ejournal|e-journal|jurnal|ojs|prosiding|publishing)[^/]*\.ac\.id/"
    r"|/index\.php/[^/]+/article/(?:view|download|viewfile)/"
    r"|/article/(?:view|download|viewfile)/"
    r"|neliti\.com/publications/"
    r"|garuda\.(?:kemdikbud|kemdiktisaintek)\.go\.id/(?:documents/)?"
    r")",
    re.IGNORECASE,
)

NON_ITEM_REPO_URL_RE = re.compile(
    r"(?:"
    r"/(?:view/(?:subjects|year|divisions|creators)|browse|simple-search|discover|cgi/search|search|collections?|communities)(?:/|$|\?)"
    r"|[?&](?:search|subject|query|q|filter|sort_by|order)="
    r")",
    re.IGNORECASE,
)

BLOG_LISTICLE_TITLE_RE = re.compile(
    r"\b(?:"
    r"\d+\s+(?:ide|contoh|judul|inspirasi|tips|langkah|cara|rekomendasi)\b"
    r"|ide\s+skripsi|contoh\s+judul\s+skripsi|cara\s+membuat\s+skripsi|panduan\s+skripsi"
    r"|syarat\s+skripsi|pengumuman\s+sidang|jadwal\s+sidang|pendaftaran\s+wisuda"
    r")\b",
    re.IGNORECASE,
)

AC_ID_INSTITUTION_MAP = {
    "ui.ac.id": "Universitas Indonesia",
    "ugm.ac.id": "Universitas Gadjah Mada",
    "itb.ac.id": "Institut Teknologi Bandung",
    "its.ac.id": "Institut Teknologi Sepuluh Nopember",
    "undip.ac.id": "Universitas Diponegoro",
    "unair.ac.id": "Universitas Airlangga",
    "ub.ac.id": "Universitas Brawijaya",
    "unpad.ac.id": "Universitas Padjadjaran",
    "ipb.ac.id": "IPB University",
    "upi.ac.id": "Universitas Pendidikan Indonesia",
    "uns.ac.id": "Universitas Sebelas Maret",
    "uny.ac.id": "Universitas Negeri Yogyakarta",
    "um.ac.id": "Universitas Negeri Malang",
    "unnes.ac.id": "Universitas Negeri Semarang",
    "unesa.ac.id": "Universitas Negeri Surabaya",
    "usu.ac.id": "Universitas Sumatera Utara",
    "unhas.ac.id": "Universitas Hasanuddin",
    "unand.ac.id": "Universitas Andalas",
    "unsri.ac.id": "Universitas Sriwijaya",
    "unila.ac.id": "Universitas Lampung",
    "unej.ac.id": "Universitas Jember",
    "unsoed.ac.id": "Universitas Jenderal Soedirman",
    "untirta.ac.id": "Universitas Sultan Ageng Tirtayasa",
    "unsyiah.ac.id": "Universitas Syiah Kuala",
    "usk.ac.id": "Universitas Syiah Kuala",
    "unp.ac.id": "Universitas Negeri Padang",
    "unimed.ac.id": "Universitas Negeri Medan",
    "unm.ac.id": "Universitas Negeri Makassar",
    "ung.ac.id": "Universitas Negeri Gorontalo",
    "unj.ac.id": "Universitas Negeri Jakarta",
    "unri.ac.id": "Universitas Riau",
    "unja.ac.id": "Universitas Jambi",
    "unib.ac.id": "Universitas Bengkulu",
    "untan.ac.id": "Universitas Tanjungpura",
    "ulm.ac.id": "Universitas Lambung Mangkurat",
    "unlam.ac.id": "Universitas Lambung Mangkurat",
    "unmul.ac.id": "Universitas Mulawarman",
    "unsrat.ac.id": "Universitas Sam Ratulangi",
    "untad.ac.id": "Universitas Tadulako",
    "uho.ac.id": "Universitas Halu Oleo",
    "unud.ac.id": "Universitas Udayana",
    "undiksha.ac.id": "Universitas Pendidikan Ganesha",
    "unram.ac.id": "Universitas Mataram",
    "undana.ac.id": "Universitas Nusa Cendana",
    "unpatti.ac.id": "Universitas Pattimura",
    "uncen.ac.id": "Universitas Cenderawasih",
    "itera.ac.id": "Institut Teknologi Sumatera",
    "itk.ac.id": "Institut Teknologi Kalimantan",
    "isi.ac.id": "Institut Seni Indonesia Yogyakarta",
    "telkomuniversity.ac.id": "Telkom University",
    "binus.ac.id": "Bina Nusantara University",
    "uii.ac.id": "Universitas Islam Indonesia",
    "umy.ac.id": "Universitas Muhammadiyah Yogyakarta",
    "ums.ac.id": "Universitas Muhammadiyah Surakarta",
    "umm.ac.id": "Universitas Muhammadiyah Malang",
    "umsu.ac.id": "Universitas Muhammadiyah Sumatera Utara",
    "uhamka.ac.id": "Universitas Muhammadiyah Prof. Dr. HAMKA",
    "umj.ac.id": "Universitas Muhammadiyah Jakarta",
    "umsida.ac.id": "Universitas Muhammadiyah Sidoarjo",
    "umpo.ac.id": "Universitas Muhammadiyah Ponorogo",
    "umb.ac.id": "Universitas Muhammadiyah Bengkulu",
    "mercubuana.ac.id": "Universitas Mercu Buana",
    "budiluhur.ac.id": "Universitas Budi Luhur",
    "gunadarma.ac.id": "Universitas Gunadarma",
    "dinus.ac.id": "Universitas Dian Nuswantoro",
    "nusamandiri.ac.id": "Universitas Nusa Mandiri",
    "bsi.ac.id": "Universitas Bina Sarana Informatika",
    "amikom.ac.id": "Universitas Amikom Yogyakarta",
    "amikompurwokerto.ac.id": "Universitas Amikom Purwokerto",
    "uinjkt.ac.id": "UIN Syarif Hidayatullah Jakarta",
    "uinsuka.ac.id": "UIN Sunan Kalijaga Yogyakarta",
    "uinsgd.ac.id": "UIN Sunan Gunung Djati Bandung",
    "uinsby.ac.id": "UIN Sunan Ampel Surabaya",
    "uin-malang.ac.id": "UIN Maulana Malik Ibrahim Malang",
    "uin-alauddin.ac.id": "UIN Alauddin Makassar",
    "uin-suska.ac.id": "UIN Sultan Syarif Kasim Riau",
    "uinsu.ac.id": "UIN Sumatera Utara",
    "radenintan.ac.id": "UIN Raden Intan Lampung",
    "walisongo.ac.id": "UIN Walisongo Semarang",
    "uinpalopo.ac.id": "IAIN Palopo",
    "iainpare.ac.id": "IAIN Parepare",
    "uinfasbengkulu.ac.id": "UIN Fatmawati Sukarno Bengkulu",
    "uigm.ac.id": "Universitas Indo Global Mandiri",
    "uisi.ac.id": "Universitas Internasional Semen Indonesia",
    "unpkediri.ac.id": "Universitas Nusantara PGRI Kediri",
    "unugiri.ac.id": "Universitas Nahdlatul Ulama Sunan Giri",
    "polinela.ac.id": "Politeknik Negeri Lampung",
    "polines.ac.id": "Politeknik Negeri Semarang",
    "polban.ac.id": "Politeknik Negeri Bandung",
    "polinema.ac.id": "Politeknik Negeri Malang",
    "pens.ac.id": "Politeknik Elektronika Negeri Surabaya",
    "pnb.ac.id": "Politeknik Negeri Bali",
    "polibatam.ac.id": "Politeknik Negeri Batam",
    "poliupg.ac.id": "Politeknik Negeri Ujung Pandang",
    "pnj.ac.id": "Politeknik Negeri Jakarta",
    "polsri.ac.id": "Politeknik Negeri Sriwijaya",
    "idu.ac.id": "Universitas Pertahanan Republik Indonesia",
    "usni.ac.id": "Universitas Satya Negara Indonesia",
    "widyagama.ac.id": "Universitas Widyagama Malang",
    "itn.ac.id": "Institut Teknologi Nasional Malang",
    "itpln.ac.id": "Institut Teknologi PLN",
    "uniska-kediri.ac.id": "Universitas Islam Kadiri",
    "pancabudi.ac.id": "Universitas Pembangunan Panca Budi",
    "ubharajaya.ac.id": "Universitas Bhayangkara Jakarta Raya",
    "ivet.ac.id": "Universitas Ivet",
    "teknokrat.ac.id": "Universitas Teknokrat Indonesia",
    "universitasbumigora.ac.id": "Universitas Bumigora",
    "lppmunindra.ac.id": "Universitas Indraprasta PGRI",
    "unimus.ac.id": "Universitas Muhammadiyah Semarang",
    "upbatam.ac.id": "Universitas Putera Batam",
    "polgan.ac.id": "Politeknik Ganesha Medan",
}

BLOCKED_WEB_DOMAINS = (
    "scribd.com",
    "coursehero.com",
    "studocu.com",
    "123dok.com",
    "adoc.pub",
    "pdfcoffee.com",
    "slideshare.net",
    "academia.edu",
    "blogspot.com",
    "wordpress.com",
    "medium.com",
    "kompasiana.com",
    "wikipedia.org",
)

PRIVATE_HOST_RE = re.compile(
    r"^(?:"
    r"localhost|127\.\d+\.\d+\.\d+|10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|169\.254\.\d+\.\d+|0\.0\.0\.0"
    r"|172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+"
    r"|.*\.local|.*\.internal"
    r")$",
    re.IGNORECASE,
)


def _is_public_http_url(url):
    """Return True if url is a valid public HTTP(S) URL (not an RFC1918 private/loopback IP)."""
    if not url:
        return False
    u = str(url).strip()
    if not (u.startswith("http://") or u.startswith("https://")):
        return False
    try:
        host = (urllib.parse.urlparse(u).hostname or "").strip().lower()
    except Exception:
        return False
    if not host or PRIVATE_HOST_RE.match(host):
        return False
    return True


def download_pdf(url, output_path, max_bytes=25 * 1024 * 1024, timeout=30):
    """
    Downloads PDF from a valid public HTTP(S) URL to output_path.
    Limits file size to max_bytes (default: 25MB) and timeout to 30 seconds.
    Uses Python urllib standard library.
    Returns True if downloaded successfully, False otherwise.
    """
    if not url or not _is_public_http_url(url):
        return False

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    tmp_path = str(output_path) + ".tmp"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": BROWSER_USER_AGENT,
            "Accept": "application/pdf,application/octet-stream,*/*",
        },
    )
    ssl_ctx = ssl._create_unverified_context()

    try:
        with urllib.request.urlopen(req, context=ssl_ctx, timeout=timeout) as resp:
            content_length = resp.headers.get("Content-Length")
            if content_length and int(content_length) > max_bytes:
                print(f"[WARN] PDF download aborted (exceeds {max_bytes} bytes): {url}", file=sys.stderr)
                return False

            total = 0
            with open(tmp_path, "wb") as handle:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        handle.close()
                        if os.path.isfile(tmp_path):
                            os.remove(tmp_path)
                        print(f"[WARN] PDF download aborted (exceeded {max_bytes} bytes during transfer): {url}", file=sys.stderr)
                        return False
                    handle.write(chunk)

        # Verify PDF header magic bytes
        with open(tmp_path, "rb") as handle:
            header_sample = handle.read(1024)
        if b"%PDF-" not in header_sample:
            if os.path.isfile(tmp_path):
                os.remove(tmp_path)
            print(f"[WARN] Downloaded content is not a valid PDF (missing %PDF- header): {url}", file=sys.stderr)
            return False

        os.replace(tmp_path, output_path)
        return True
    except Exception as exc:
        if os.path.isfile(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        print(f"[WARN] Failed downloading PDF from {url}: {exc}", file=sys.stderr)
        return False


def extract_pdf_text(pdf_path, max_pages=100):
    """
    Extract text from PDF file using pdftotext (standard Linux utility)
    or pypdf if available, with graceful fallback.
    """
    if not os.path.isfile(pdf_path):
        return ""

    # 1. Try standard Linux utility: pdftotext
    if shutil.which("pdftotext"):
        try:
            res = subprocess.run(
                ["pdftotext", "-layout", str(pdf_path), "-"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if res.returncode == 0 and res.stdout.strip():
                return res.stdout
        except Exception:
            pass

    # 2. Try pypdf if installed
    try:
        import pypdf  # type: ignore
        reader = pypdf.PdfReader(str(pdf_path))
        pages_text = []
        for page in reader.pages[:max_pages]:
            t = page.extract_text()
            if t:
                pages_text.append(t)
        if pages_text:
            return "\n".join(pages_text)
    except Exception:
        pass

    return ""


def parse_pdf_sections(text):
    """
    Heuristic parser to detect and extract sections:
    - Metodologi (Bab 3 / Methodology / Materials & Methods)
    - Hasil & Pembahasan (Bab 4 / Results & Discussion)
    - Keterbatasan (Limitations)
    Returns:
    {
        "methodology": str,
        "results": str,
        "limitations": str,
        "claim_supported": str,
        "evidence_location": str,
    }
    """
    if not text or not text.strip():
        return {
            "methodology": "",
            "results": "",
            "limitations": "",
            "claim_supported": "Unverified (PDF text empty)",
            "evidence_location": "",
        }

    normalized = re.sub(r"\r\n?", "\n", text)

    re_method = re.compile(
        r"(?:\n|^)\s*(?:"
        r"(?:(?:BAB|CHAPTER)\s*(?:III|3)[\s.:\-–—]*[^\n]*)|"
        r"(?:(?:(?:[1-9]\.|\b)\s*)?(?:METODE(?:\s+PENELITIAN)?|METODOLOGI(?:\s+PENELITIAN)?|MATERIALS?\s+(?:AND|&)\s+METHODS?|RESEARCH\s+METHODS?|METHODS?|METHODOLOGY))\b"
        r")([^\n]*)",
        re.IGNORECASE,
    )
    re_results = re.compile(
        r"(?:\n|^)\s*(?:"
        r"(?:(?:BAB|CHAPTER)\s*(?:IV|4)[\s.:\-–—]*[^\n]*)|"
        r"(?:(?:(?:[1-9]\.|\b)\s*)?(?:HASIL(?:\s+(?:DAN|&)\s+PEMBAHASAN)?|PEMBAHASAN|RESULTS?(?:\s+(?:AND|&)\s+DISCUSSION)?|FINDINGS|DISCUSSION))\b"
        r")([^\n]*)",
        re.IGNORECASE,
    )
    re_limit = re.compile(
        r"(?:\n|^)\s*(?:"
        r"(?:KETERBATASAN(?:\s+PENELITIAN)?|BATASAN(?:\s+MASALAH|\s+PENELITIAN)?|LIMITATIONS?(?:\s+OF\s+(?:THE\s+)?(?:STUDY|RESEARCH))?|STUDY\s+LIMITATIONS?)\b"
        r")([^\n]*)",
        re.IGNORECASE,
    )

    m_meth = re_method.search(normalized)
    m_res = re_results.search(normalized)
    m_lim = re_limit.search(normalized)

    method_text = ""
    results_text = ""
    limit_text = ""
    loc_parts = []

    if m_meth:
        loc_parts.append("Metodologi (Bab 3/Methods)")
        start = m_meth.start()
        end = m_res.start() if (m_res and m_res.start() > start) else min(len(normalized), start + 4000)
        method_text = re.sub(r"\s+", " ", normalized[start:end]).strip()[:1000]

    if m_res:
        loc_parts.append("Hasil & Pembahasan (Bab 4/Results)")
        start = m_res.start()
        end = m_lim.start() if (m_lim and m_lim.start() > start) else min(len(normalized), start + 4000)
        results_text = re.sub(r"\s+", " ", normalized[start:end]).strip()[:1000]

    if m_lim:
        loc_parts.append("Keterbatasan (Limitations)")
        start = m_lim.start()
        end = min(len(normalized), start + 2000)
        limit_text = re.sub(r"\s+", " ", normalized[start:end]).strip()[:500]

    if m_meth and m_res:
        claim = "Supported (Methodology & Results full-text verified)"
    elif m_meth or m_res:
        claim = "Partially Supported (Partial full-text sections detected)"
    elif len(normalized) > 3000:
        claim = "Supported (Full-Text Validated: unstructured sections)"
        loc_parts.append("Full-Text Extracted")
    else:
        claim = "Unverified (Sections not detected)"

    evidence_location = "; ".join(loc_parts)
    if not limit_text:
        limit_text = "None explicitly noted in detected limitation sections"

    return {
        "methodology": method_text,
        "results": results_text,
        "limitations": limit_text,
        "claim_supported": claim,
        "evidence_location": evidence_location,
    }


_SINTA_CACHE = {}
ISSN_RE = re.compile(r"\b(\d{4}-?\d{3}[\dX])\b", re.IGNORECASE)


def extract_issn(item_or_text):
    if isinstance(item_or_text, dict):
        candidates = [
            item_or_text.get("venue", ""),
            item_or_text.get("notes", ""),
            item_or_text.get("url", ""),
            item_or_text.get("open_access_url", ""),
        ]
        for c in candidates:
            m = ISSN_RE.search(c or "")
            if m:
                clean = m.group(1).replace("-", "")
                if len(clean) == 8:
                    return f"{clean[:4]}-{clean[4:]}"
        return ""
    elif isinstance(item_or_text, str):
        m = ISSN_RE.search(item_or_text)
        if m:
            clean = m.group(1).replace("-", "")
            if len(clean) == 8:
                return f"{clean[:4]}-{clean[4:]}"
    return ""


def extract_sinta_from_garuda_html(html_content):
    if not html_content:
        return None
    # 0. Badge class pattern (e.g. badge-sinta-s2, badge-s2)
    m_badge_cls = re.search(r'badge(?:-sinta)?-s([1-6])\b', html_content, re.IGNORECASE)
    if m_badge_cls:
        return f"S{m_badge_cls.group(1).upper()}"
    # 1. Text badge pattern (e.g. S1 Accredited, S2 Akreditasi)
    m_text = re.search(r'\b(S[1-6])\b\s*(?:<[^>]+>\s*)*(?:Accredited|Akreditasi)', html_content, re.IGNORECASE)
    if m_text:
        return m_text.group(1).upper()
    # 2. Accredited : Sinta [1-6] pattern
    m_accred = re.search(r'(?:Accred(?:ited)?|Akreditasi)\s*(?::|<[^>]+>|\s)*\s*S(?:inta)?\s*([1-6])\b', html_content, re.IGNORECASE)
    if m_accred:
        return f"S{m_accred.group(1)}"
    # 3. Direct Sinta [1-6] mention
    m_sinta = re.search(r'\bSinta\s*([1-6])\b', html_content, re.IGNORECASE)
    if m_sinta:
        return f"S{m_sinta.group(1)}"
    # 4. Sinta badge image url pattern (e.g. badge/journal?id=7521 or badge?id=...)
    m_badge = re.search(r'sinta\.[^/]+/badge/journal\?id=(\d+)', html_content)
    if m_badge:
        return fetch_sinta_journal_by_id(m_badge.group(1))
    # 5. Sinta journal detail / profile link
    m_link = re.search(r'sinta\.[^/]+/journals/(?:detail|profile)[^"\']*id=(\d+)', html_content)
    if m_link:
        return fetch_sinta_journal_by_id(m_link.group(1))
    return None


def fetch_sinta_journal_by_id(journal_id, timeout=10):
    if not journal_id:
        return None
    url = f"https://sinta.kemdiktisaintek.go.id/journals/profile/{journal_id}"
    cache_key = f"id:{journal_id}"
    if cache_key in _SINTA_CACHE:
        return _SINTA_CACHE[cache_key]

    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": BROWSER_USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            },
        )
        ssl_ctx = ssl._create_unverified_context()
        with urllib.request.urlopen(req, context=ssl_ctx, timeout=timeout) as resp:
            content = resp.read().decode("utf-8", errors="ignore")
            m = re.search(r'<div[^>]*class=["\']stat-num["\'][^>]*>\s*Sinta\s*([1-6])\s*</div>', content, re.IGNORECASE)
            if m:
                rank = f"S{m.group(1)}"
                _SINTA_CACHE[cache_key] = rank
                return rank
            m2 = re.search(r'Accred\s*:\s*Sinta\s*([1-6])', content, re.IGNORECASE)
            if m2:
                rank = f"S{m2.group(1)}"
                _SINTA_CACHE[cache_key] = rank
                return rank
            m3 = re.search(r'<span[^>]*class=["\'][^"\']*accredited[^"\']*["\'][^>]*>[\s\S]*?\b(S[1-6])\b', content, re.IGNORECASE)
            if m3:
                rank = m3.group(1).upper()
                _SINTA_CACHE[cache_key] = rank
                return rank
    except Exception:
        pass
    _SINTA_CACHE[cache_key] = "Unaccredited"
    return "Unaccredited"


def lookup_sinta_rank(venue=None, issn=None, detail_url=None, timeout=10):
    """
    Lookup dynamic SINTA rank (S1-S6 or Unaccredited).
    1. Checks in-memory cache.
    2. Checks Garuda detail/journal URL if provided.
    3. Queries SINTA public search endpoint https://sinta.kemdiktisaintek.go.id/journals?q=...
       with ISSN (both hyphenated and unhyphenated) or venue name.
    """
    clean_issn = extract_issn(issn) if issn else ""
    clean_venue = re.sub(r"\b(?:Vol\.?|No\.?|\d{4})\b.*", "", venue or "", flags=re.IGNORECASE).strip(" ,;:-–—")
    clean_venue = re.sub(r"\s+", " ", clean_venue).strip()

    cache_key = clean_issn or clean_venue.lower()
    if cache_key and cache_key in _SINTA_CACHE:
        return _SINTA_CACHE[cache_key]

    # 1. Check Garuda URL if provided
    if detail_url and ("garuda.kemdiktisaintek.go.id" in detail_url or "garuda.kemdikbud.go.id" in detail_url):
        try:
            req = urllib.request.Request(
                detail_url,
                headers={
                    "User-Agent": BROWSER_USER_AGENT,
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                },
            )
            ssl_ctx = ssl._create_unverified_context()
            with urllib.request.urlopen(req, context=ssl_ctx, timeout=timeout) as resp:
                doc_html = resp.read().decode("utf-8", errors="ignore")
                rank = extract_sinta_from_garuda_html(doc_html)
                if rank and rank in {"S1", "S2", "S3", "S4", "S5", "S6"}:
                    if cache_key:
                        _SINTA_CACHE[cache_key] = rank
                    return rank
                m_jv = re.search(r'/journal/view/(\d+)', doc_html)
                if m_jv:
                    jv_url = f"https://garuda.kemdiktisaintek.go.id/journal/view/{m_jv.group(1)}"
                    with urllib.request.urlopen(urllib.request.Request(jv_url, headers={"User-Agent": BROWSER_USER_AGENT}), context=ssl_ctx, timeout=timeout) as jv_resp:
                        jv_html = jv_resp.read().decode("utf-8", errors="ignore")
                        rank_jv = extract_sinta_from_garuda_html(jv_html)
                        if rank_jv and rank_jv in {"S1", "S2", "S3", "S4", "S5", "S6"}:
                            if cache_key:
                                _SINTA_CACHE[cache_key] = rank_jv
                            return rank_jv
        except Exception:
            pass

    # 2. Query SINTA search endpoint by ISSN or venue
    queries = []
    if clean_issn:
        queries.append(clean_issn)
        queries.append(clean_issn.replace("-", ""))
    if clean_venue and len(clean_venue) >= 3:
        queries.append(clean_venue)

    if not queries:
        return "Unaccredited"

    ssl_ctx = ssl._create_unverified_context()
    for q in queries:
        encoded_q = urllib.parse.quote(q)
        sinta_url = f"https://sinta.kemdiktisaintek.go.id/journals?q={encoded_q}"
        try:
            req = urllib.request.Request(
                sinta_url,
                headers={
                    "User-Agent": BROWSER_USER_AGENT,
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                },
            )
            with urllib.request.urlopen(req, context=ssl_ctx, timeout=timeout) as resp:
                content = resp.read().decode("utf-8", errors="ignore")
                m = re.findall(
                    r'<span[^>]*class=["\'][^"\']*accredited[^"\']*["\'][^>]*>[\s\S]*?\b(S[1-6])\b',
                    content,
                    re.IGNORECASE,
                )
                if m:
                    res_rank = m[0].upper()
                    if cache_key:
                        _SINTA_CACHE[cache_key] = res_rank
                    return res_rank
        except Exception:
            continue

    if cache_key:
        _SINTA_CACHE[cache_key] = "Unaccredited"
    return "Unaccredited"


class _WebAcademicMetaParser(HTMLParser):
    """Lightweight HTML meta parser for enriching Tavily/Serper repository results."""

    TITLE_KEYS = {"dc.title", "dcterms.title", "citation_title", "eprints.title", "og:title", "twitter:title"}
    SCHOLAR_TITLE_KEYS = {"dc.title", "dcterms.title", "citation_title", "eprints.title"}
    ABSTRACT_KEYS = {
        "dc.description",
        "dc.description.abstract",
        "dcterms.abstract",
        "citation_abstract",
        "eprints.abstract",
        "abstract",
        "description",
        "og:description",
    }
    AUTHOR_KEYS = {
        "dc.creator",
        "dc.creator.personalname",
        "dcterms.creator",
        "citation_author",
        "eprints.creators_name",
        "author",
    }
    PRIMARY_DATE_KEYS = {
        "dc.date",
        "dc.date.issued",
        "dcterms.issued",
        "eprints.date",
        "citation_publication_date",
    }
    FALLBACK_DATE_KEYS = {"citation_date", "dcterms.dateaccepted", "eprints.datestamp"}
    VENUE_KEYS = {
        "citation_dissertation_institution",
        "citation_journal_title",
        "citation_conference_title",
        "eprints.institution",
        "eprints.corp_creators",
        "eprints.publication",
        "dc.source",
        "dc.publisher",
        "dcterms.publisher",
    }
    PDF_KEYS = {"citation_pdf_url", "eprints.document_url"}
    DOI_KEYS = {"citation_doi", "dc.identifier.doi", "dc.identifier", "dcterms.identifier", "prism.doi"}
    VOLUME_KEYS = {"citation_volume", "dc.source.volume", "prism.volume"}
    ISSUE_KEYS = {"citation_issue", "dc.source.issue", "prism.number"}
    PAGE_KEYS = {"dc.identifier.pagenumber", "eprints.pagerange"}

    def __init__(self):
        super().__init__()
        self._scholar_titles = []
        self._og_titles = []
        self._html_titles = []
        self.has_scholar_meta_title = False
        self.abstracts = []
        self.authors = []
        self.year = ""
        self._fallback_year = ""
        self.venue = ""
        self.pdf_url = ""
        self._fallback_pdf_url = ""
        self.doi = ""
        self.volume = ""
        self.issue = ""
        self.pages = ""
        self._firstpage = ""
        self._lastpage = ""
        self._in_title_tag = False
        self._title_buf = []

    @property
    def titles(self):
        """Return candidate titles with scholarly <meta> titles strictly prioritized over <title>."""
        ordered = list(self._scholar_titles)
        for t in self._og_titles:
            if t not in ordered:
                ordered.append(t)
        for t in self._html_titles:
            if t not in ordered:
                ordered.append(t)
        return ordered

    def add_html_title(self, t_val):
        if t_val and t_val not in self._html_titles:
            self._html_titles.append(t_val)

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        if t == "title":
            self._in_title_tag = True
            self._title_buf = []
            return
        if t != "meta":
            return

        attr_map = {}
        for k, v in attrs:
            if k and v is not None:
                attr_map[k.lower()] = v

        key = (attr_map.get("name") or attr_map.get("property") or "").strip().lower()
        content = strip_tags(attr_map.get("content") or "")
        if not key or not content:
            return

        if key in self.TITLE_KEYS or (key == "name" and len(content) >= 15):
            if key in self.SCHOLAR_TITLE_KEYS or (key == "name" and len(content) >= 15):
                self.has_scholar_meta_title = True
                if content not in self._scholar_titles:
                    self._scholar_titles.append(content)
            else:
                if content not in self._og_titles:
                    self._og_titles.append(content)
        elif key in self.ABSTRACT_KEYS:
            if len(content) >= 40 and content not in self.abstracts:
                self.abstracts.append(content)
        elif key in self.AUTHOR_KEYS:
            c_low = content.lower()
            if not (
                "http://" in c_low
                or "https://" in c_low
                or "www." in c_low
                or any(
                    inst in c_low
                    for inst in (
                        "universitas",
                        "institut",
                        "politeknik",
                        "sekolah tinggi",
                        "akademi",
                        "repository",
                        "perpustakaan",
                        "unpab",
                    )
                )
            ):
                cname = clean_author_token(content)
                if cname and cname not in self.authors:
                    self.authors.append(cname)
        elif key in self.PRIMARY_DATE_KEYS and not self.year:
            ym = YEAR_RE.search(content)
            if ym:
                self.year = ym.group(1)
        elif key in self.FALLBACK_DATE_KEYS and not self._fallback_year:
            ym = YEAR_RE.search(content)
            if ym:
                self._fallback_year = ym.group(1)
        elif key in self.VENUE_KEYS and not self.venue:
            self.venue = content
        elif key in self.PDF_KEYS:
            c_low = content.lower()
            if _is_public_http_url(content) and "/website/detail/" not in c_low:
                is_aux_doc = any(
                    aux in c_low
                    for aux in ("ithenticate", "turnitin", "similarity", "plagiasi", "plagiarism", "persetujuan", "pengesahan")
                )
                if not is_aux_doc and not self.pdf_url:
                    self.pdf_url = content
                elif not self._fallback_pdf_url:
                    self._fallback_pdf_url = content
        elif key in self.DOI_KEYS and not self.doi:
            nd = normalize_doi(content)
            if nd:
                self.doi = nd
        elif key in self.VOLUME_KEYS and not self.volume:
            self.volume = content
        elif key in self.ISSUE_KEYS and not self.issue:
            self.issue = content
        elif key in self.PAGE_KEYS and not self.pages:
            self.pages = content
        elif key == "citation_firstpage" and not self._firstpage:
            self._firstpage = content
        elif key == "citation_lastpage" and not self._lastpage:
            self._lastpage = content

    def handle_data(self, data):
        if self._in_title_tag and data:
            self._title_buf.append(data)

    def handle_endtag(self, tag):
        if tag.lower() == "title" and self._in_title_tag:
            self._in_title_tag = False
            t_val = strip_tags("".join(self._title_buf))
            self.add_html_title(t_val)


def should_auto_enable_web_sources(filters):
    """
    Quota-Saving Rule (Mode Hemat Kuota):
    Automatically enable tavily and serper ONLY when Indonesian research/thesis
    filters are active (--country ID or --type thesis|dissertation|skripsi|tesis|disertasi).
    """
    if not filters:
        return False
    country = (filters.get("country") or "").strip().upper()
    if country == "ID":
        return True
    doc_type = (filters.get("type") or "").strip().lower()
    if doc_type in {"thesis", "dissertation", "skripsi", "tesis", "disertasi"}:
        return True
    return False


def _is_indonesian_search_context(query="", filters=None):
    """Return True if filters or query indicate an Indonesian academic/repository search."""
    filters = filters or {}
    country = (filters.get("country") or "").strip().upper()
    lang = (filters.get("lang") or "").strip().lower()
    doc_type = (filters.get("type") or "").strip().lower()

    if country == "ID" or lang in {"id", "ind"} or doc_type in {"skripsi", "tesis", "disertasi"}:
        return True
    if country and country != "ID":
        return False
    if lang and lang not in {"id", "ind"}:
        return False
    if doc_type in {"thesis", "dissertation"}:
        return True
    q_low = (query or "").lower()
    if ".ac.id" in q_low or "indonesia" in q_low:
        return True
    id_q_words = {
        "dan", "yang", "pada", "untuk", "dengan", "dalam", "terhadap", "analisis", "pengaruh",
        "studi", "sistem", "rancang", "bangun", "implementasi", "perancangan", "pengembangan",
        "skripsi", "tesis", "disertasi", "jurnal", "mahasiswa", "pembelajaran", "berbasis",
    }
    q_tokens = set(re.findall(r"[a-z]{3,}", q_low))
    return bool(q_tokens & id_q_words)


def _is_direct_pdf_url(url):
    if not url:
        return False
    u = url.strip().lower()
    base = u.split("?")[0].split("#")[0]
    if base.endswith(".pdf"):
        return True
    if "/article/download/" in u or "/article/viewfile/" in u:
        return True
    return False


def derive_repo_landing_and_pdf_urls(raw_url, explicit_pdf_url=""):
    """
    Given a URL from Tavily or Serper (and optional pdfUrl from Serper Scholar),
    return (landing_url, open_access_pdf_url, is_derived_landing).
    Converts direct EPrints/DSpace PDF bitstream URLs into their HTML landing page URLs
    while preserving the direct PDF URL in open_access_url.
    """
    raw_url = (raw_url or "").strip()
    explicit_pdf_url = (explicit_pdf_url or "").strip()
    if explicit_pdf_url and not _is_public_http_url(explicit_pdf_url):
        explicit_pdf_url = ""
    if not raw_url:
        return "", explicit_pdf_url, False

    if _is_direct_pdf_url(raw_url):
        pdf_url = explicit_pdf_url or (raw_url if _is_public_http_url(raw_url) else "")
        # 1. EPrints /id/eprint/<id>/<seq>/<file>.pdf
        m = re.match(r"^(https?://[^/]+/id/eprint/\d+)/\d+/[^?#]+", raw_url, flags=re.IGNORECASE)
        if m:
            return m.group(1) + "/", pdf_url, True
        # 2. EPrints root /<id>/<seq>/<file>.pdf on repository subdomains
        m = re.match(
            r"^(https?://(?:eprints|repository|repositori|repo|digilib|etd)\.[^/]+/\d+)/\d+/[^?#]+",
            raw_url,
            flags=re.IGNORECASE,
        )
        if m:
            return m.group(1) + "/", pdf_url, True
        # 3. DSpace /bitstream/handle/<prefix>/<id>/...
        m = re.match(
            r"^(https?://[^/]+(?:/dspace|/xmlui|/jspui)?)/bitstream/handle/(\d+/\d+)/[^?#]+",
            raw_url,
            flags=re.IGNORECASE,
        )
        if m:
            return f"{m.group(1)}/handle/{m.group(2)}", pdf_url, True
        # 4. DSpace /bitstream/<prefix>/<id>/<seq>/...
        m = re.match(
            r"^(https?://[^/]+(?:/dspace|/xmlui|/jspui)?)/bitstream/(\d+/\d+)/\d+/[^?#]+",
            raw_url,
            flags=re.IGNORECASE,
        )
        if m:
            return f"{m.group(1)}/handle/{m.group(2)}", pdf_url, True
        return raw_url, pdf_url, False

    return raw_url, explicit_pdf_url, False


def infer_venue_from_url_and_text(url, text="", raw_venue=""):
    """
    Infer clean institution or journal venue name from explicit venue, snippet text,
    or Indonesian .ac.id / Neliti / Garuda domain.
    """
    rv = strip_tags(raw_venue or "").strip(" -–—|:;,.")
    u = (url or "").strip().lower()
    host = ""
    try:
        host = urllib.parse.urlparse(u).hostname or ""
    except Exception:
        host = ""
    host = re.sub(r":\d+$", "", host)

    # For thesis repository URLs on .ac.id, prefer canonical institution name from AC_ID_INSTITUTION_MAP
    # when raw_venue is missing, a raw domain, or an all-caps acronym/label (e.g. 'ITPLN', 'ITN MALANG')
    mapped_inst = ""
    if host.endswith(".ac.id"):
        for dom, inst_name in AC_ID_INSTITUTION_MAP.items():
            if host == dom or host.endswith("." + dom):
                mapped_inst = inst_name
                break

    if rv and not re.match(r"^(?:https?://|[a-z0-9\-]+\.[a-z0-9.\-]+\.[a-z]{2,})$", rv, flags=re.IGNORECASE):
        if mapped_inst and ID_THESIS_REPO_URL_RE.search(u) and (len(rv) <= 14 or rv.isupper()):
            return mapped_inst
        return rv

    if mapped_inst:
        return mapped_inst

    # Check snippet/title text for explicit Indonesian institution names
    combined = strip_tags(f"{raw_venue or ''} {text or ''}")
    inst_m = re.search(
        r"\b((?:Universitas|Institut\s+Teknologi|Institut\s+Pertanian|Institut\s+Seni|Institut\s+Agama\s+Islam|Politeknik\s+Negeri|Politeknik|UIN|IAIN|STMIK|STIE|Sekolah\s+Tinggi)\s+[A-Z][A-Za-z0-9\s.\-']{2,55}?)"
        r"(?=\s*(?:\(|,|\.|;|:|\||-|\b(?:Tahun|Jakarta|Bandung|Surabaya|Yogyakarta|Semarang|Malang|Medan|Makassar|20\d{2}|19\d{2}|Fakultas|Program|Jurusan|Skripsi|Tesis|Disertasi)\b|$))",
        combined,
    )
    if inst_m:
        cand = re.sub(r"\s+", " ", inst_m.group(1)).strip(" -–—|:;,.")
        if 6 <= len(cand) <= 80:
            return cand

    if "neliti.com" in host:
        return "Neliti Repository"
    if "garuda.kemdikbud.go.id" in host or "garuda.kemdiktisaintek.go.id" in host:
        return "Garuda Kemdiktisaintek"
    if host.endswith(".ac.id"):
        parts = host.split(".")
        if len(parts) >= 3:
            core = parts[-3].upper()
            return f"Repository {core} ({host})"
        return host
    return rv or host


SITE_SUFFIX_RE = re.compile(
    r"\s*(?:\||::|—|–|\s-\s)\s*("
    r"[^|—–\-]*(?:repository|repositori|eprints|e-prints|digilib|digital\s+library|etd|open\s*library|"
    r"perpustakaan|universitas|institut|politeknik|uin\b|iain\b|stmik\b|stie\b|neliti|garuda|"
    r"jurnal|journal|e-journal|ejournal|ojs|scholar|portal|polsri|itpln|undip|unila|unm|ugm)[^|—–\-]*"
    r")$",
    re.IGNORECASE,
)

LEADING_REPO_PREFIX_RE = re.compile(
    r"^(?:(?:institutional\s+)?repository(?:\s+[^:\-–—|]{2,60})?|eprints?(?:\s+[^:\-–—|]{2,50})?|digilib(?:\s+[^:\-–—|]{2,50})?|etd(?:\s+[^:\-–—|]{2,50})?|search\s+for\s+collections\s+on\s+[^:\-–—|]+)\s*[:\-–—|]?\s*",
    re.IGNORECASE,
)

GENERIC_WEB_TITLE_RE = re.compile(
    r"^(?:"
    r"skripsi(?:\s+program\s+studi.*)?|tesis(?:\s+program\s+studi.*)?|disertasi(?:\s+program\s+studi.*)?"
    r"|(?:skripsi|tesis|disertasi|tugas\s+akhir)(?:[\s,&/]+(?:skripsi|tesis|disertasi|tugas\s+akhir))+.*"
    r"|(?:panduan|pedoman|petunjuk|template|sop)\s+(?:penulisan\s+|unggah\s+)?(?:skripsi|tesis|disertasi|repository|rama).*"
    r"|tugas\s+akhir.*|laporan\s+(?:skripsi|tesis|tugas\s+akhir).*"
    r"|bab\s+[ivx1-5]+.*|halaman\s+(?:judul|pengesahan|sampul).*"
    r"|(?:institutional\s+)?repository\b.*|eprints?\b.*|digilib\b.*|open\s*library\b.*"
    r"|search\s+for\s+collections\b.*|daftar\s+katalog\b.*"
    r"|politeknik\s+.*|universitas\s+.*|institut\s+.*"
    r"|untitled|pdf|full\s*text"
    r")$",
    re.IGNORECASE,
)


def _has_unbalanced_closing_paren(text):
    if not text:
        return False
    depth = 0
    for ch in str(text):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < 0:
                return True
    return False


def clean_web_academic_title(raw_title, snippet="", url=""):
    """
    Clean academic title from web/repository search results:
    - Strip [PDF], [HTML], leading/trailing ellipses (..., …)
    - Strip repository site prefixes/suffixes (e.g. '- ITS Repository', '| Digilib ...', 'Institutional Repository ...:')
    - Recover real thesis title from snippet ('Judul Skripsi : ...', EPrints citation, 'berjudul “...”') or URL slug when raw_title is generic or truncated.
    """
    t = strip_tags(raw_title or "")
    t = re.sub(r"^\s*\[(?:pdf|doc|docx|html|full\s*text)\]\s*", "", t, flags=re.IGNORECASE)
    t = re.sub(r"^\s*(?:skripsi|tesis|disertasi|tugas\s+akhir|thesis|dissertation)\s*[:\-–—]\s*", "", t, flags=re.IGNORECASE)
    t = LEADING_REPO_PREFIX_RE.sub("", t).strip()

    # Strip trailing repository/site name suffixes (up to 2 passes)
    for _ in range(2):
        new_t = SITE_SUFFIX_RE.sub("", t).strip()
        if new_t and len(new_t) >= 12 and new_t != t:
            t = new_t
        else:
            break

    had_ellipsis = ("…" in t) or ("..." in t)
    t = re.sub(r"^[.\s…\-–—|:;]+|[.\s…\-–—|:;]+$", "", t).strip()

    is_broken_ocr = _has_unbalanced_closing_paren(t) or bool(
        re.search(r"(?:\)\s*skripsi(?:\s+[a-z0-9]{1,2})?|\b(?:skripsi|tesis|disertasi)\s+[a-z0-9])$", t, flags=re.IGNORECASE)
    )
    is_generic = bool(GENERIC_WEB_TITLE_RE.match(t)) or len(t.split()) < 4 or is_broken_ocr

    if (is_generic or had_ellipsis) and snippet:
        clean_snip = strip_tags(snippet)
        explicit_patterns = (
            # EPrints citation snippet: "Surname, Given (2025) TITLE. Skripsi thesis..."
            r"[A-Z][A-Za-z'’.\-]+,\s*[A-Z][A-Za-z\s.'’\-]{1,40}\(\s*(?:19|20)\d{2}\s*\)\s*([^\n\r]{18,220}?)\.\s*(?:Skripsi|Tesis|Disertasi|Tugas\s+Akhir|Undergraduate|Master|Doctoral|Diploma|[A-Z]\d\s+|[Tt]hesis)",
            r"(?:judul\s+(?:skripsi|tesis|disertasi|tugas\s+akhir|penelitian)\s*[:\-]\s*)([^\n\r\"“”]{18,220}?)(?=\s+(?:telah\s+dipertahankan|diajukan|disusun|oleh|nama\s*:|nim\s*:|program\s+studi|fakultas|\d{4}\b)|[.\n\r]|$)",
            r"(?:berjudul|entitled|titled)\s*[“\"']([^”\"'\n\r]{18,220})[”\"']",
            r"(?:skripsi|tesis|disertasi|penelitian)\s+yang\s+berjudul\s+[“\"']?([^”\"'\n\r.]{18,220})",
        )
        for pat in explicit_patterns:
            m = re.search(pat, clean_snip, flags=re.IGNORECASE)
            if m:
                cand = re.sub(r"\s+", " ", m.group(1)).strip(" \"'“”.,;:-–—")
                if len(cand.split()) >= 5 and not _has_unbalanced_closing_paren(cand):
                    t = cand
                    is_generic = False
                    is_broken_ocr = False
                    break

    if (is_generic or len(t.split()) < 4) and url:
        path = urllib.parse.unquote(urllib.parse.urlparse(url).path or "")
        segments = [seg for seg in path.split("/") if seg and not seg.isdigit()]
        if segments:
            last_seg = re.sub(r"\.(?:html?|pdf|php|jsp)$", "", segments[-1], flags=re.IGNORECASE)
            slug_words = [w for w in re.split(r"[\-_+,]+", last_seg) if w and not w.isdigit() and not re.fullmatch(r"[0-9a-f]{16,}", w, re.I)]
            if len(slug_words) >= 6:
                t = " ".join(slug_words).title()
                is_broken_ocr = False

    if is_broken_ocr:
        return ""
    return t


def extract_authors_from_web_text(text="", url="", pub_info=""):
    """Extract author names from Serper Scholar publicationInfo, Serper date byline, web snippet, or repository PDF filename."""
    # 1. Serper Scholar publicationInfo ("AM Teguh - 2025 - repository.its.ac.id") or Serper Web date ("oleh DR Firdaus · 2025")
    if pub_info:
        raw_pi = str(pub_info).strip()
        raw_pi = re.sub(r"^(?:by|oleh)\s+", "", raw_pi, flags=re.IGNORECASE).strip()
        parts = [p.strip() for p in re.split(r"\s+-\s+|\s*·\s*", raw_pi) if p.strip()]
        if parts:
            auth_part = re.sub(r"[….]+\s*$", "", parts[0]).strip()
            if (
                auth_part
                and not YEAR_RE.fullmatch(auth_part)
                and ".ac.id" not in auth_part.lower()
                and not re.search(r"\b(?:jan|feb|mar|apr|may|mei|jun|jul|aug|agu|sep|oct|okt|nov|dec|des|ago|hari|minggu|bulan)\b", auth_part, re.I)
            ):
                authors = []
                for raw_a in auth_part.split(","):
                    raw_a = re.sub(r"[…]+", "", raw_a).strip()
                    cname = clean_author_token(raw_a)
                    if cname and len(cname) >= 2 and not any(ch.isdigit() for ch in cname):
                        authors.append(cname)
                if authors:
                    return ", ".join(authors[:8])

    clean_t = strip_tags(text or "")
    if clean_t:
        # 2. EPrints citation snippet ("Parawansa, Putri Hafsari (2025) JUDUL...")
        m_ep = re.search(
            r"(?:^|—\s*)([A-Z][A-Za-z'’.\-]+,\s*[A-Z][A-Za-z\s.'’\-]{2,40}?)\s*\(\s*(?:19|20)\d{2}\s*\)",
            clean_t,
        )
        if m_ep:
            cname = clean_author_token(m_ep.group(1))
            if cname and 3 <= len(cname) <= 50 and not any(ch.isdigit() for ch in cname):
                return cname

        # 3. Google Scholar / web byline ("by J RENALDO · 2024" or "oleh D Ardhito · Dirujuk")
        m_by = re.search(
            r"(?:^|\b)(?:by|oleh)\s+([A-Z][A-Za-z\s.,'\-]{2,65}?)\s*(?:·|\||—|–|-|\b(?:19|20)\d{2}\b|\bDirujuk\b|\bCited\b)",
            clean_t,
        )
        if m_by:
            cand_chunk = m_by.group(1).strip(" ,;:-·")
            authors = []
            for raw_a in cand_chunk.split(","):
                cname = clean_author_token(raw_a)
                if cname and 2 <= len(cname) <= 45 and not any(ch.isdigit() for ch in cname):
                    authors.append(cname)
            if authors:
                return ", ".join(authors[:6])

        # 4. OpenLibrary / Telkom / Indonesian thesis cover page ("Pengarang. Nama. Aqila Rana Naufal", "Disusun Oleh: ...")
        m_cov = re.search(
            r"\b(?:pengarang\s*[.;:]?\s*nama|disusun\s+oleh|diajukan\s+oleh|nama\s+mahasiswa|nama\s+penulis|penulis|nama|oleh)\s*[:.\-]\s*([A-Z][A-Za-z\s.,']{3,45}?)"
            r"(?=\s*(?:;|nim|npm|nrp|stambuk|no\.?\s*pokok|jenjang|program|jurusan|fakultas|universitas|institut|politeknik|sekolah|penerbit|dosen|\d{5,})|[\n\r,;|]|$)",
            clean_t,
            flags=re.IGNORECASE,
        )
        if m_cov:
            cname = clean_author_token(m_cov.group(1))
            if cname and 3 <= len(cname) <= 45 and not any(ch.isdigit() for ch in cname):
                bad_tokens = {"program", "studi", "fakultas", "universitas", "institut", "politeknik", "skripsi", "tesis"}
                if not (set(cname.lower().split()) & bad_tokens):
                    return cname

    # 5. Extract from descriptive PDF filename if present (e.g. Skripsi_Sadewo_Aji_Guno_111170170000015.pdf)
    if url:
        fname = urllib.parse.unquote(urllib.parse.urlparse(url).path.split("/")[-1])
        fname = re.sub(r"\.pdf$", "", fname, flags=re.IGNORECASE)
        m_fn = re.search(
            r"(?:skripsi|tesis|disertasi|thesis)[\s_(\-]*([A-Za-z][A-Za-z\s_]{3,40}?)(?:[\s_\-()]*\d{6,}|$)",
            fname,
            flags=re.IGNORECASE,
        )
        if m_fn:
            raw_fn_name = re.sub(r"[_\-]+", " ", m_fn.group(1)).strip()
            raw_fn_name = re.sub(r"([a-z])([A-Z])", r"\1 \2", raw_fn_name)
            cname = clean_author_token(raw_fn_name)
            if cname and len(cname) >= 3:
                return cname

    return ""


def extract_year_from_web_text(text="", url="", title="", pub_info="", explicit_year=None, filters=None):
    """Extract plausible publication year (1950..current_year+1) from web result fields."""
    max_valid_year = datetime.now(timezone.utc).year + 1

    def _valid_yr(y_str):
        if not y_str or not str(y_str).isdigit():
            return ""
        yv = int(y_str)
        return str(yv) if 1950 <= yv <= max_valid_year else ""

    if explicit_year:
        ym = YEAR_RE.search(str(explicit_year))
        if ym and _valid_yr(ym.group(1)):
            return _valid_yr(ym.group(1))

    if pub_info:
        for ym in YEAR_RE.finditer(str(pub_info)):
            vy = _valid_yr(ym.group(1))
            if vy:
                return vy

    clean_t = strip_tags(text or "")
    # Check EPrints citation or Google Scholar byline year first
    m_by = re.search(
        r"(?:(?:by|oleh)\s+[^·\n]{2,65}·\s*|\(\s*)(19[89]\d|20[0-2]\d)\b",
        clean_t,
        flags=re.IGNORECASE,
    )
    if m_by and _valid_yr(m_by.group(1)):
        return _valid_yr(m_by.group(1))

    # Collect all plausible years from title, URL, and snippet
    candidates = []
    for src in (title or "", url or "", clean_t):
        for ym in re.finditer(r"(?:^|\D)(19[89]\d|20[0-2]\d)(?:\D|$)", src):
            vy = _valid_yr(ym.group(1))
            if vy and vy not in candidates:
                candidates.append(vy)

    if not candidates:
        return ""

    filters = filters or {}
    yf = int(filters["year_from"]) if filters.get("year_from") else None
    yt = int(filters["year_to"]) if filters.get("year_to") else None
    if yf is not None or yt is not None:
        in_range = [
            y for y in candidates
            if (yf is None or int(y) >= yf) and (yt is None or int(y) <= yt)
        ]
        if in_range:
            return max(in_range, key=int)

    return max(candidates, key=int)


def _jina_reader_meta_peek(url, timeout=12):
    """Optional fallback metadata peek via Jina Reader API (JINA_API_KEY) when direct repository request times out or hits WAF."""
    jina_key = os.getenv("JINA_API_KEY", "").strip()
    if not jina_key or not _is_public_http_url(url) or _is_direct_pdf_url(url):
        return None
    try:
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Authorization": f"Bearer {jina_key}",
        }
        payload = http_get_json(f"https://r.jina.ai/{url}", headers=headers, timeout=timeout, retries=0)
        data = payload.get("data") or {}
        title = strip_tags(data.get("title") or "")
        desc = strip_tags(data.get("description") or "")
        content = strip_tags(data.get("content") or "")
        content = re.sub(r"(?<!\w)_([^_\n]+)_(?!\w)", r"\1", content)
        abstract = (desc if len(desc) >= 80 else content)[:2000]
        if not title or re.match(
            r"^(?:just\s+a\s+moment\.{0,3}|attention\s+required!?.*|access\s+denied.*|403\s+forbidden.*|security\s+verification.*|404\b.*|page\s+not\s+found.*)$",
            title.strip(),
            flags=re.IGNORECASE,
        ):
            return None
        if "performing security verification" in content[:2000].lower():
            return None
        return {
            "title": title,
            "has_scholar_meta_title": True,
            "abstract": abstract,
            "authors": extract_authors_from_web_text(content, url=url),
            "year": "",
            "venue": "",
            "pdf_url": "",
            "doi": normalize_doi(content[:2000]),
            "volume": "",
            "issue": "",
            "pages": "",
        }
    except Exception:
        return None


def _peek_repo_html_meta(url, timeout=6):
    """
    Fast, lightweight metadata peek for repository/OJS HTML landing pages.
    Returns parsed metadata dict or None if unreachable / WAF challenge / PDF.
    """
    if not url or not _is_public_http_url(url) or _is_direct_pdf_url(url):
        return None

    def _do_req(ua=USER_AGENT, ssl_ctx=None):
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": ua,
                "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout, context=ssl_ctx) as resp:
            code = getattr(resp, "status", 200) or 200
            ctype = (resp.headers.get("Content-Type") or "").lower()
            raw = resp.read(49152)
            return code, ctype, raw

    try:
        code, ctype, raw = _do_req(ua=USER_AGENT)
    except urllib.error.HTTPError as exc:
        if exc.code == 403:
            try:
                code, ctype, raw = _do_req(ua=BROWSER_USER_AGENT)
            except Exception:
                return _jina_reader_meta_peek(url)
        else:
            return None
    except urllib.error.URLError as exc:
        is_ssl = "CERTIFICATE_VERIFY_FAILED" in str(exc) or "SSL" in str(exc).upper()
        if is_ssl and (".ac.id" in url.lower() or ".go.id" in url.lower()):
            try:
                code, ctype, raw = _do_req(ua=BROWSER_USER_AGENT, ssl_ctx=ssl._create_unverified_context())
            except Exception:
                return _jina_reader_meta_peek(url)
        else:
            return _jina_reader_meta_peek(url)
    except Exception:
        return _jina_reader_meta_peek(url)

    if code >= 400 or "application/pdf" in ctype or raw.startswith(b"%PDF"):
        return None

    text = raw.decode("utf-8", errors="replace")
    parser = _WebAcademicMetaParser()
    try:
        parser.feed(text)
    except Exception:
        pass

    if not parser.titles:
        tm = re.search(r"<title[^>]*>(.*?)</title>", text, flags=re.IGNORECASE | re.DOTALL)
        if tm:
            tv = strip_tags(tm.group(1))
            if tv:
                parser.add_html_title(tv)

    top_title = parser.titles[0] if parser.titles else ""
    if re.match(
        r"^(?:just\s+a\s+moment\.{0,3}|attention\s+required!?.*|access\s+denied.*|403\s+forbidden.*|security\s+verification.*|404\b.*|page\s+not\s+found.*)$",
        top_title.strip(),
        flags=re.IGNORECASE,
    ):
        return _jina_reader_meta_peek(url)
    low_body = text[:4000].lower()
    if "performing security verification" in low_body and "protect against malicious bots" in low_body:
        return _jina_reader_meta_peek(url)

    pages = parser.pages
    if not pages and (parser._firstpage or parser._lastpage):
        pages = f"{parser._firstpage}-{parser._lastpage}".strip("-")

    return {
        "title": top_title,
        "has_scholar_meta_title": parser.has_scholar_meta_title,
        "abstract": (max(parser.abstracts, key=len) if parser.abstracts else "")[:2000],
        "authors": ", ".join(parser.authors[:12]),
        "year": parser.year or parser._fallback_year,
        "venue": parser.venue,
        "pdf_url": parser.pdf_url or parser._fallback_pdf_url,
        "doi": parser.doi,
        "volume": parser.volume,
        "issue": parser.issue,
        "pages": pages,
    }


def _has_query_keyword_overlap(query, text):
    if not query:
        return True
    q_stopwords = {
        "and", "or", "the", "of", "in", "on", "for", "to", "with", "site", "filetype", "pdf",
        "dan", "yang", "pada", "untuk", "dengan", "dalam", "terhadap", "studi", "analisis", "pengaruh",
        "skripsi", "tesis", "disertasi", "thesis", "dissertation", "repository", "jurnal", "journal",
    }
    q_tokens = [t.lower() for t in re.findall(r"[A-Za-z0-9]{3,}", query) if t.lower() not in q_stopwords]
    if not q_tokens:
        return True
    haystack = (text or "").lower()
    return any(tok in haystack for tok in q_tokens)


def is_valid_web_academic_candidate(url, title="", snippet="", filters=None, query=""):
    """Filter out non-item search/browse pages, scraper sites, static library guides, campus blog listicles, and off-topic hits."""
    if not _is_public_http_url(url):
        return False
    u_low = url.lower()
    parsed = urllib.parse.urlparse(u_low)
    host = parsed.hostname or ""
    parsed_path = parsed.path or ""

    if any(host == dom or host.endswith("." + dom) for dom in BLOCKED_WEB_DOMAINS):
        return False
    if re.match(
        r"^/(?:skripsi|tesis|disertasi|tugas-akhir|panduan|pedoman|petunjuk|about|tentang|home|index)(?:\.html?|\.php)?/?$",
        parsed_path,
        flags=re.IGNORECASE,
    ):
        return False
    if re.search(r"/view/(?:subjects|year|divisions|creators)/", parsed_path, flags=re.IGNORECASE):
        return False
    if NON_ITEM_REPO_URL_RE.search(u_low) and "/article/view/" not in u_low and "/handle/" not in u_low and "/eprint/" not in u_low:
        return False
    if BLOG_LISTICLE_TITLE_RE.search(title or ""):
        return False
    if re.search(r"\b(?:panduan|pedoman|petunjuk\s+teknis|juknis|sop)\s+(?:rama|repository|repositori|skripsi|tesis|unggah)\b", title or "", flags=re.IGNORECASE):
        return False

    if query and not _has_query_keyword_overlap(query, f"{title or ''} {snippet or ''} {u_low}"):
        return False

    filters = filters or {}
    req_type = (filters.get("type") or "").strip().lower()
    is_thesis_req = req_type in {"thesis", "dissertation", "skripsi", "tesis", "disertasi"}
    is_id_ctx = _is_indonesian_search_context(query, filters)

    if is_id_ctx:
        is_id_host = (
            any(d in u_low for d in (".ac.id", ".go.id", ".or.id", ".my.id", ".co.id", ".web.id", "neliti.com", "garuda."))
            or bool(re.search(r"https?://[^/]+\.id(?:/|$)", u_low))
            or bool(ID_JOURNAL_URL_RE.search(u_low))
        )
        if not is_id_host and "indonesia" not in ((title or "") + " " + (snippet or "")).lower():
            return False

    if is_thesis_req:
        # Exclude OJS journal articles that merely mention 'skripsi' in their title
        if ID_JOURNAL_URL_RE.search(u_low):
            return False
        # Require either a repository/thesis URL, direct PDF, or explicit thesis marker
        has_repo_marker = bool(ID_THESIS_REPO_URL_RE.search(u_low)) or _is_direct_pdf_url(u_low)
        combined_low = f"{title or ''} {snippet or ''} {u_low}".lower()
        has_thesis_word = any(w in combined_low for w in ("skripsi", "tesis", "disertasi", "thesis", "dissertation", "tugas akhir", "eprint", "repository", "etd", "digilib"))
        if not (has_repo_marker or has_thesis_word):
            return False

    return True


def _sanitize_query_quotes_and_parens(q):
    """Balance stray double-quotes and parentheses so Serper/Tavily do not reject malformed boolean queries."""
    s = (q or "").strip()
    if s.count('"') % 2 == 1:
        s = s.replace('"', " ")
    # Remove unbalanced parentheses if counts do not match or closing comes before opening
    depth = 0
    balanced = True
    for ch in s:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < 0:
                balanced = False
                break
    if not balanced or depth != 0:
        s = re.sub(r"[()]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def build_web_academic_query(query, filters=None, mode="scholar"):
    """
    Construct targeted query for Serper Scholar/Search or Tavily.
    Uses boolean thesis terms and site:ac.id when in Indonesian academic context,
    while respecting international/English queries when --country is not ID.
    """
    q = _sanitize_query_quotes_and_parens(query)
    if not q:
        return ""
    filters = filters or {}
    doc_type = (filters.get("type") or "").strip().lower()
    is_thesis = doc_type in {"thesis", "dissertation", "skripsi", "tesis", "disertasi"}
    is_id_ctx = _is_indonesian_search_context(q, filters)
    has_site_op = bool(re.search(r"\bsite:", q, flags=re.IGNORECASE))
    has_id_thesis_word = bool(re.search(r"\b(?:skripsi|tesis|disertasi)\b", q, flags=re.IGNORECASE))

    if mode == "scholar":
        if is_thesis:
            if is_id_ctx:
                parts = [q]
                if not has_id_thesis_word:
                    parts.append("(skripsi OR tesis OR disertasi)")
                if not has_site_op:
                    parts.append("site:ac.id")
                return " ".join(parts).strip()
            return f"{q} (thesis OR dissertation)"
        if is_id_ctx and not has_site_op:
            return f"{q} site:ac.id"
        return q

    if mode == "tavily":
        # Strip explicit site: operator for Tavily since include_domains handles domain restriction cleanly
        q_clean = re.sub(r"\bsite:([^\s]+)", r"\1", q, flags=re.IGNORECASE).strip()
        q_phrase = f'"{q_clean}"' if (" " in q_clean and '"' not in q_clean and len(q_clean.split()) <= 4) else q_clean
        if is_thesis:
            if is_id_ctx:
                res_q = f"{q_phrase} skripsi repository" if not has_id_thesis_word else f"{q_phrase} repository"
            else:
                res_q = f"{q_phrase} thesis dissertation repository"
        elif is_id_ctx:
            res_q = f"{q_phrase} penelitian jurnal repository"
        else:
            res_q = q_clean
        return res_q[:380].strip()

    # mode == "web" (Serper /search)
    if is_thesis:
        if is_id_ctx:
            parts = [q]
            if not has_id_thesis_word:
                parts.append("(skripsi OR tesis OR disertasi)")
            if not has_site_op:
                parts.append("site:ac.id")
            return " ".join(parts).strip()
        return f"{q} thesis dissertation"
    if is_id_ctx and not has_site_op:
        return f"{q} jurnal site:ac.id"
    return q


def _build_enriched_web_record(
    source_api,
    raw_title,
    raw_url,
    snippet="",
    pub_info="",
    explicit_year=None,
    explicit_pdf_url="",
    query="",
    filters=None,
):
    """Build and enrich a standardized record from a Tavily or Serper search item without fabricating missing fields."""
    filters = filters or {}
    landing_url, oa_pdf_url, is_derived_landing = derive_repo_landing_and_pdf_urls(raw_url, explicit_pdf_url)

    title = clean_web_academic_title(raw_title, snippet=snippet, url=raw_url)
    authors = extract_authors_from_web_text(snippet, url=raw_url, pub_info=pub_info)
    year = extract_year_from_web_text(
        snippet,
        url=raw_url,
        title=title,
        pub_info=pub_info,
        explicit_year=explicit_year,
        filters=filters,
    )
    doi = normalize_doi(raw_url) or normalize_doi(snippet)
    venue = ""
    if pub_info:
        parts = [p.strip() for p in str(pub_info).split(" - ") if p.strip()]
        if len(parts) >= 2:
            mid = re.sub(r",?\s*(?:19|20)\d{2}\b", "", parts[1]).strip(" ,;….")
            if mid and not mid.isdigit() and ".ac.id" not in mid.lower():
                venue = mid

    volume = ""
    issue = ""
    pages = ""
    abstract = strip_tags(snippet)[:2000]
    final_url = landing_url or raw_url

    # Peek HTML landing page metadata if it's an HTML URL and we can enrich title/authors/year/abstract/venue
    needs_meta_peek = (
        is_derived_landing
        or not title
        or not authors
        or not year
        or not venue
        or len(abstract) < 220
        or "…" in (raw_title or "")
        or "..." in (raw_title or "")
        or bool(GENERIC_WEB_TITLE_RE.match(title))
    )
    if needs_meta_peek and landing_url and not _is_direct_pdf_url(landing_url):
        meta = _peek_repo_html_meta(landing_url)
        if meta:
            final_url = landing_url
            meta_title = clean_web_academic_title(meta.get("title") or "", snippet=meta.get("abstract") or snippet, url=landing_url)
            if meta_title and (
                not title
                or meta.get("has_scholar_meta_title")
                or bool(GENERIC_WEB_TITLE_RE.match(title))
                or "…" in (raw_title or "")
                or "..." in (raw_title or "")
            ):
                title = meta_title
            if meta.get("authors"):
                authors = meta["authors"]
            if meta.get("year"):
                year = meta["year"]
            if meta.get("venue"):
                venue = meta["venue"]
            if meta.get("abstract") and len(meta["abstract"]) > len(abstract):
                abstract = meta["abstract"]
            if meta.get("pdf_url") and not oa_pdf_url and _is_public_http_url(meta["pdf_url"]):
                oa_pdf_url = meta["pdf_url"]
            if meta.get("doi") and not doi:
                doi = meta["doi"]
            if meta.get("volume"):
                volume = meta["volume"]
            if meta.get("issue"):
                issue = meta["issue"]
            if meta.get("pages"):
                pages = meta["pages"]
        elif is_derived_landing:
            # Derived landing page was blocked by WAF or 404; keep direct PDF URL as primary url
            final_url = raw_url

    if not year and abstract != strip_tags(snippet)[:2000]:
        year = extract_year_from_web_text(abstract, url=final_url, title=title, pub_info=pub_info, filters=filters)

    venue = infer_venue_from_url_and_text(final_url, text=f"{raw_title or ''} {snippet or ''}", raw_venue=venue)

    # Determine document type
    req_type = (filters.get("type") or "").strip().lower()
    u_combined = f"{final_url} {oa_pdf_url}".lower()
    t_combined = f"{title} {snippet}".lower()
    if ID_JOURNAL_URL_RE.search(u_combined):
        doc_type = "journal-article"
    elif (
        req_type in {"thesis", "dissertation", "skripsi", "tesis", "disertasi"}
        or ID_THESIS_REPO_URL_RE.search(u_combined)
        or any(w in t_combined for w in ("skripsi", "tesis", "disertasi", "undergraduate thesis", "master's thesis", "doctoral dissertation", "tugas akhir"))
    ):
        doc_type = "dissertation"
    else:
        doc_type = "journal-article"

    is_id = (
        any(d in u_combined for d in (".ac.id", ".go.id", ".or.id", ".my.id", ".co.id", ".web.id", "neliti.com", "garuda."))
        or bool(re.search(r"https?://[^/]+\.id(?:/|$)", u_combined))
        or bool(ID_JOURNAL_URL_RE.search(u_combined))
        or ((filters.get("country") or "").strip().upper() == "ID")
    )
    country = "ID" if is_id else (filters.get("country") or "").strip().upper()

    id_words = {"dan", "yang", "pada", "untuk", "dengan", "dalam", "terhadap", "analisis", "pengaruh", "studi", "sistem", "metode", "berbasis"}
    tokens_low = set(re.findall(r"[a-z]+", f"{title} {abstract}".lower()))
    lang = "id" if (tokens_low & id_words) else ((filters.get("lang") or "").strip().lower() or ("id" if is_id else "en"))

    return {
        "source_api": source_api,
        "title": title,
        "authors": authors,
        "year": str(year or ""),
        "venue": venue,
        "volume": volume,
        "issue": issue,
        "pages": pages,
        "type": doc_type,
        "doi": doi,
        "pmid": "",
        "arxiv_id": "",
        "url": final_url,
        "open_access_url": oa_pdf_url if _is_public_http_url(oa_pdf_url) else "",
        "country": country,
        "language": lang,
        "abstract": abstract,
        "notes": f"query:{query}",
    }


def tavily_search(query, max_results, filters=None):
    """
    Search via Tavily Search API (https://api.tavily.com/search).
    Reads TAVILY_API_KEY from environment (.env).
    Optimized for Indonesian university repositories (.ac.id), Neliti, and Garuda.
    """
    filters = filters or {}
    api_key = os.getenv("TAVILY_API_KEY", "").strip()
    if not api_key:
        print("[WARN] TAVILY_API_KEY not set in .env; skipping Tavily search.", file=sys.stderr)
        return []

    limit = min(max(1, int(max_results)), 20)
    search_q = build_web_academic_query(query, filters=filters, mode="tavily")
    if not search_q:
        return []

    payload = {
        "api_key": api_key,
        "query": search_q,
        "search_depth": "basic",
        "max_results": min(max(limit * 3, 8), 20),
    }

    doc_type = (filters.get("type") or "").strip().lower()
    is_thesis = doc_type in {"thesis", "dissertation", "skripsi", "tesis", "disertasi"}
    is_id_ctx = _is_indonesian_search_context(query, filters)
    if is_id_ctx and is_thesis:
        payload["include_domains"] = ["ac.id"]
    elif is_id_ctx:
        payload["include_domains"] = ["ac.id", "neliti.com", "garuda.kemdiktisaintek.go.id"]

    try:
        resp_data = http_post_json("https://api.tavily.com/search", payload, timeout=25, retries=1)
    except Exception as exc:
        print(f"[WARN] Tavily error for '{query}': {exc}", file=sys.stderr)
        return []

    items = []
    for res in resp_data.get("results") or []:
        raw_url = (res.get("url") or "").strip()
        raw_title = (res.get("title") or "").strip()
        snippet = (res.get("content") or "").strip()
        pub_date = res.get("published_date")

        if not is_valid_web_academic_candidate(raw_url, title=raw_title, snippet=snippet, filters=filters, query=query):
            continue

        record = _build_enriched_web_record(
            source_api="Tavily",
            raw_title=raw_title,
            raw_url=raw_url,
            snippet=snippet,
            pub_info="",
            explicit_year=pub_date,
            explicit_pdf_url="",
            query=query,
            filters=filters,
        )
        if not record.get("title") or GENERIC_WEB_TITLE_RE.match(record["title"]):
            continue
        if not _has_query_keyword_overlap(query, f"{record.get('title', '')} {record.get('abstract', '')} {record.get('url', '')}"):
            continue
        record["evidence_type"] = classify_evidence(record)
        if matches_post_filters(record, filters):
            items.append(record)
            if len(items) >= limit:
                break

    return items


def serper_search(query, max_results, filters=None):
    """
    Search via Serper Google Scholar & Search API (https://google.serper.dev/scholar & /search).
    Reads SERPER_API_KEY from environment (.env).
    Prioritizes Serper Scholar for structured academic metadata (publicationInfo, year, pdfUrl, abstract)
    and falls back to Serper Web Search if needed.
    """
    filters = filters or {}
    api_key = os.getenv("SERPER_API_KEY", "").strip()
    if not api_key:
        print("[WARN] SERPER_API_KEY not set in .env; skipping Serper search.", file=sys.stderr)
        return []

    limit = min(max(1, int(max_results)), 20)
    headers = {"X-API-KEY": api_key}
    items = []
    seen_urls = set()

    is_id_ctx = _is_indonesian_search_context(query, filters)
    gl_val = "id" if is_id_ctx else ((filters.get("country") or "").strip().lower() or None)
    hl_val = "id" if is_id_ctx else ((filters.get("lang") or "").strip().lower() or None)

    # 1. Primary: Serper Google Scholar API
    scholar_q = build_web_academic_query(query, filters=filters, mode="scholar")
    scholar_payload = {
        "q": scholar_q,
        "num": min(max(limit * 3, 10), 20),
    }
    if gl_val:
        scholar_payload["gl"] = gl_val
    if hl_val:
        scholar_payload["hl"] = hl_val

    quota_or_auth_failed = False
    try:
        try:
            scholar_data = http_post_json(
                "https://google.serper.dev/scholar",
                scholar_payload,
                headers=headers,
                timeout=25,
                retries=1,
            )
        except urllib.error.HTTPError as exc_http:
            if exc_http.code in (401, 402, 403, 429):
                quota_or_auth_failed = True
                raise
            # If HTTP 400 due to complex boolean/site pattern, retry once with simplified query
            if exc_http.code == 400:
                simple_q = re.sub(r"\bsite:[^\s)]+", "", scholar_q, flags=re.IGNORECASE)
                simple_q = re.sub(r"[()\"']", " ", simple_q)
                simple_q = re.sub(r"\bOR\b", " ", simple_q)
                scholar_payload["q"] = re.sub(r"\s+", " ", simple_q).strip()
                scholar_data = http_post_json(
                    "https://google.serper.dev/scholar",
                    scholar_payload,
                    headers=headers,
                    timeout=25,
                    retries=0,
                )
            else:
                raise

        for entry in scholar_data.get("organic") or []:
            raw_url = (entry.get("link") or "").strip()
            raw_title = (entry.get("title") or "").strip()
            snippet = (entry.get("abstract") or entry.get("snippet") or "").strip()
            pub_info = (entry.get("publicationInfo") or "").strip()
            exp_year = entry.get("year")
            pdf_url = (entry.get("pdfUrl") or "").strip()

            if not raw_url or raw_url in seen_urls:
                continue
            if not is_valid_web_academic_candidate(raw_url, title=raw_title, snippet=snippet, filters=filters, query=query):
                continue

            record = _build_enriched_web_record(
                source_api="Serper",
                raw_title=raw_title,
                raw_url=raw_url,
                snippet=snippet,
                pub_info=pub_info,
                explicit_year=exp_year,
                explicit_pdf_url=pdf_url,
                query=query,
                filters=filters,
            )
            if not record.get("title") or GENERIC_WEB_TITLE_RE.match(record["title"]):
                continue
            if not _has_query_keyword_overlap(query, f"{record.get('title', '')} {record.get('abstract', '')} {record.get('url', '')}"):
                continue
            record["evidence_type"] = classify_evidence(record)
            if matches_post_filters(record, filters):
                seen_urls.add(raw_url)
                seen_urls.add(record.get("url") or "")
                items.append(record)
                if len(items) >= limit:
                    return items
    except Exception as exc:
        print(f"[WARN] Serper Scholar error for '{query}': {exc}", file=sys.stderr)
        if quota_or_auth_failed:
            return items

    # 2. Secondary Fallback: Serper Google Web Search API (only if Scholar returned < limit items)
    if len(items) < limit:
        web_q = build_web_academic_query(query, filters=filters, mode="web")
        web_payload = {
            "q": web_q,
            "num": min(max((limit - len(items)) * 3, 10), 20),
        }
        if gl_val:
            web_payload["gl"] = gl_val
        if hl_val:
            web_payload["hl"] = hl_val
        try:
            web_data = http_post_json(
                "https://google.serper.dev/search",
                web_payload,
                headers=headers,
                timeout=25,
                retries=1,
            )
            for entry in web_data.get("organic") or []:
                raw_url = (entry.get("link") or "").strip()
                raw_title = (entry.get("title") or "").strip()
                snippet = (entry.get("snippet") or "").strip()
                date_byline = str(entry.get("date") or "").strip()

                if not raw_url or raw_url in seen_urls:
                    continue
                if not is_valid_web_academic_candidate(raw_url, title=raw_title, snippet=snippet, filters=filters, query=query):
                    continue

                record = _build_enriched_web_record(
                    source_api="Serper",
                    raw_title=raw_title,
                    raw_url=raw_url,
                    snippet=snippet,
                    pub_info=date_byline,
                    explicit_year=date_byline,
                    explicit_pdf_url="",
                    query=query,
                    filters=filters,
                )
                if not record.get("title") or GENERIC_WEB_TITLE_RE.match(record["title"]):
                    continue
                if not _has_query_keyword_overlap(query, f"{record.get('title', '')} {record.get('abstract', '')} {record.get('url', '')}"):
                    continue
                record["evidence_type"] = classify_evidence(record)
                if matches_post_filters(record, filters):
                    seen_urls.add(raw_url)
                    seen_urls.add(record.get("url") or "")
                    items.append(record)
                    if len(items) >= limit:
                        break
        except Exception as exc:
            print(f"[WARN] Serper Search fallback error for '{query}': {exc}", file=sys.stderr)

    return items


def garuda_search(query, max_results, filters=None):
    """
    Search official Indonesian national journals via GARUDA (Garba Rujukan Digital):
    Portal: https://garuda.kemdiktisaintek.go.id/
    Endpoint: https://garuda.kemdiktisaintek.go.id/documents?q=<query>
    Uses Python standard library (urllib.request, ssl._create_unverified_context).
    Retrieves article metadata (title, authors, year, venue, detail URL, open_access_url, DOI, abstract, sinta_rank).
    Returns records with source_api="Garuda", source_tier="T2", country="ID", type="journal-article".
    """
    if not query or not query.strip():
        return []

    filters = filters or {}
    limit = min(max(1, int(max_results)), 50)
    items = []
    seen_ids = set()
    seen_titles = set()
    seen_dois = set()

    max_pages = max(1, min(10, (limit + 9) // 10 + 1))
    encoded_q = urllib.parse.quote(query.strip())
    ssl_ctx = ssl._create_unverified_context()

    def _fetch_html(url_to_fetch, timeout=20):
        req = urllib.request.Request(
            url_to_fetch,
            headers={
                "User-Agent": BROWSER_USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            },
        )
        with urllib.request.urlopen(req, context=ssl_ctx, timeout=timeout) as resp:
            return resp.read().decode("utf-8", errors="ignore")

    for page in range(1, max_pages + 1):
        if len(items) >= limit:
            break

        url = f"https://garuda.kemdiktisaintek.go.id/documents?q={encoded_q}"
        if page > 1:
            url += f"&page={page}"

        try:
            page_html = _fetch_html(url, timeout=20)
        except Exception as exc:
            print(f"[WARN] Garuda search error on page {page} for '{query}': {exc}", file=sys.stderr)
            break

        article_blocks = re.findall(
            r'<div class="article-item">(.*?)(?=<div class="article-item">|<div class="ui divider"></div>\s*<div class="ui|\Z)',
            page_html,
            re.DOTALL,
        )
        if not article_blocks:
            article_blocks = re.findall(
                r'<div[^>]*class=["\'][^"\']*article-item[^"\']*["\'][^>]*>(.*?)(?=<div[^>]*class=["\'][^"\']*article-item|\Z)',
                page_html,
                re.DOTALL | re.IGNORECASE,
            )
        if not article_blocks:
            article_blocks = re.findall(
                r'<div[^>]*class=["\'][^"\']*ui\s+segment[^"\']*["\'][^>]*>(.*?)(?=<div[^>]*class=["\'][^"\']*ui\s+segment|\Z)',
                page_html,
                re.DOTALL | re.IGNORECASE,
            )
        if not article_blocks:
            break

        for block in article_blocks:
            # 1. Title and Detail URL (Multi-pattern fallback)
            m_title = re.search(
                r'<a[^>]*class=["\']title-article["\'][^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
                block,
                re.DOTALL | re.IGNORECASE,
            )
            if not m_title:
                m_title = re.search(
                    r'<a[^>]*href=["\']([^"\']*/documents/detail/[^"\']+)["\'][^>]*class=["\'][^"\']*title-article[^"\']*["\'][^>]*>(.*?)</a>',
                    block,
                    re.DOTALL | re.IGNORECASE,
                )
            if not m_title:
                m_title = re.search(
                    r'<a[^>]*href=["\']([^"\']*/documents/detail/\d+[^"\']*)["\'][^>]*>(.*?)</a>',
                    block,
                    re.DOTALL | re.IGNORECASE,
                )
            if not m_title:
                continue

            detail_href = m_title.group(1).strip()
            raw_title = m_title.group(2).strip()
            title = strip_tags(html.unescape(raw_title))
            title = re.sub(r"\s+", " ", title).strip()
            if not title:
                continue

            doc_id = detail_href.rstrip("/").split("/")[-1]
            if doc_id in seen_ids:
                continue

            norm_title = re.sub(r"\W+", " ", title.lower()).strip()
            if norm_title in seen_titles:
                continue

            if detail_href.startswith("/"):
                detail_url = f"https://garuda.kemdiktisaintek.go.id{detail_href}"
            elif detail_href.startswith("http"):
                detail_url = detail_href
            else:
                detail_url = f"https://garuda.kemdiktisaintek.go.id/{detail_href}"

            # 2. Authors (Multi-pattern fallback)
            raw_authors = re.findall(
                r'<a[^>]*class=["\']author-article["\'][^>]*>(.*?)</a>',
                block,
                re.DOTALL | re.IGNORECASE,
            )
            if not raw_authors:
                raw_authors = re.findall(
                    r'<a[^>]*href=["\'][^"\']*/author/view/[^"\']+["\'][^>]*>(.*?)</a>',
                    block,
                    re.DOTALL | re.IGNORECASE,
                )
            if not raw_authors:
                m_auth_txt = re.search(r'(?:Penulis|Author)\s*:\s*([^<\n]+)', block, re.IGNORECASE)
                if m_auth_txt:
                    raw_authors = [m_auth_txt.group(1)]

            authors = []
            for a_str in raw_authors:
                cleaned_name = clean_author_token(strip_tags(html.unescape(a_str)))
                if cleaned_name and cleaned_name not in authors:
                    authors.append(cleaned_name)

            # 3. Subtitle (Journal Venue, Vol, Issue, Year) & Publisher (Multi-pattern fallback)
            raw_subtitles = re.findall(
                r'<xmp[^>]*class=["\']subtitle-article["\'][^>]*>(.*?)</xmp>',
                block,
                re.DOTALL | re.IGNORECASE,
            )
            if not raw_subtitles:
                raw_subtitles = re.findall(
                    r'<div[^>]*class=["\']subtitle-article["\'][^>]*>(.*?)</div>',
                    block,
                    re.DOTALL | re.IGNORECASE,
                )
            if not raw_subtitles:
                raw_subtitles = re.findall(
                    r'<span[^>]*class=["\']subtitle-article["\'][^>]*>(.*?)</span>',
                    block,
                    re.DOTALL | re.IGNORECASE,
                )
            sub1 = strip_tags(html.unescape(raw_subtitles[0])).strip() if raw_subtitles else ""
            publisher = strip_tags(html.unescape(raw_subtitles[1])).strip() if len(raw_subtitles) > 1 else ""

            venue = ""
            volume = ""
            issue = ""
            year = ""

            if sub1:
                m_yr = re.search(r"\((19\d\d|20\d\d)\)", sub1)
                if not m_yr:
                    m_yr = re.search(r"\b(19\d\d|20\d\d)\b", sub1)
                if m_yr:
                    year = m_yr.group(1)

                m_vol = re.search(r"\bVol(?:\.|\s+)?\s*(\d+)", sub1, re.IGNORECASE)
                if m_vol:
                    volume = m_vol.group(1)

                m_iss = re.search(r"\bNo(?:\.|\s+)?\s*(\d+)", sub1, re.IGNORECASE)
                if m_iss:
                    issue = m_iss.group(1)

                m_split = re.split(r"\b(?:Vol\.?|No\.?|\((?:19|20)\d\d\))\b", sub1, maxsplit=1, flags=re.IGNORECASE)
                if m_split and m_split[0].strip():
                    venue = m_split[0].strip(" ,;:-–—")
                else:
                    venue = sub1

            if not venue and publisher:
                venue = publisher

            # 4. Download / Open Access URL (Download Original > Original Source > Full PDF > Fallback)
            oa_url = ""
            m_dl_orig = re.search(
                r'<a[^>]*class=["\']title-citation["\'][^>]*href=["\']([^"\']+)["\'][^>]*>[\s\S]*?Download\s+Original',
                block,
                re.IGNORECASE,
            )
            if m_dl_orig:
                oa_url = html.unescape(m_dl_orig.group(1)).strip()

            if not oa_url:
                m_orig_src = re.search(
                    r'<a[^>]*class=["\']title-citation["\'][^>]*href=["\']([^"\']+)["\'][^>]*>[\s\S]*?Original\s+Source',
                    block,
                    re.IGNORECASE,
                )
                if m_orig_src:
                    oa_url = html.unescape(m_orig_src.group(1)).strip()

            if not oa_url:
                m_full_pdf = re.search(
                    r'<a[^>]*class=["\']title-citation["\'][^>]*href=["\']([^"\']+)["\'][^>]*>[\s\S]*?Full\s+PDF',
                    block,
                    re.IGNORECASE,
                )
                if m_full_pdf:
                    oa_url = html.unescape(m_full_pdf.group(1)).strip()

            if not oa_url:
                m_dl_any = re.search(r'href=["\']([^"\']*(?:/download/|/article/download/|\.pdf)[^"\']*)["\']', block, re.IGNORECASE)
                if m_dl_any:
                    oa_url = html.unescape(m_dl_any.group(1)).strip()

            # 5. DOI
            doi = ""
            m_doi = re.search(
                r'href=["\'](?:https?://(?:dx\.)?doi\.org/)?(10\.\d{4,9}/[^"\']+)["\'][^>]*>[\s\S]*?DOI:',
                block,
                re.IGNORECASE,
            )
            if not m_doi:
                m_doi = re.search(r'DOI:\s*(10\.\d{4,9}/[^\s<"\']+)', block, re.IGNORECASE)
            if not m_doi:
                m_doi = re.search(r'href=["\']https?://(?:dx\.)?doi\.org/(10\.\d{4,9}/[^"\']+)["\']', block, re.IGNORECASE)
            if m_doi:
                doi = normalize_doi(html.unescape(m_doi.group(1)).strip())

            if doi and doi in seen_dois:
                continue

            # 6. Abstract (Multi-pattern fallback)
            abstract = ""
            m_abs = re.search(
                r'<xmp[^>]*class=["\']abstract-article["\'][^>]*>(.*?)</xmp>',
                block,
                re.DOTALL | re.IGNORECASE,
            )
            if not m_abs:
                m_abs = re.search(
                    r'<div[^>]*class=["\']abstract-article["\'][^>]*>\s*<xmp[^>]*>(.*?)</xmp>',
                    block,
                    re.DOTALL | re.IGNORECASE,
                )
            if not m_abs:
                m_abs = re.search(
                    r'<div[^>]*class=["\'][^"\']*abstract-article[^"\']*["\'][^>]*>(.*?)</div>',
                    block,
                    re.DOTALL | re.IGNORECASE,
                )
            if not m_abs:
                m_abs = re.search(
                    r'<p[^>]*class=["\'][^"\']*abstract-article[^"\']*["\'][^>]*>(.*?)</p>',
                    block,
                    re.DOTALL | re.IGNORECASE,
                )
            if m_abs:
                abstract = strip_tags(html.unescape(m_abs.group(1))).strip()

            pages = ""
            s_rank = extract_sinta_from_garuda_html(block) or ""

            # If abstract or DOI or authors is missing, peek at detail page
            if (not abstract or not doi or not authors or not s_rank) and detail_url:
                try:
                    det_html = _fetch_html(detail_url, timeout=12)
                    if not s_rank:
                        s_rank = extract_sinta_from_garuda_html(det_html) or ""
                    if not abstract:
                        m_det_abs = re.search(
                            r'<xmp[^>]*class=["\']abstract-article["\'][^>]*>(.*?)</xmp>',
                            det_html,
                            re.DOTALL | re.IGNORECASE,
                        )
                        if not m_det_abs:
                            m_det_abs = re.search(
                                r'<div[^>]*class=["\'][^"\']*abstract-article[^"\']*["\'][^>]*>(.*?)</div>',
                                det_html,
                                re.DOTALL | re.IGNORECASE,
                            )
                        if m_det_abs:
                            abstract = strip_tags(html.unescape(m_det_abs.group(1))).strip()

                    if not doi:
                        m_det_doi = re.search(r'(?:https?://(?:dx\.)?doi\.org/|doi:)?(10\.\d{4,9}/[^\s"\'<>]+)', det_html, re.IGNORECASE)
                        if m_det_doi:
                            doi = normalize_doi(html.unescape(m_det_doi.group(1)).strip())

                    if not authors:
                        det_authors = re.findall(
                            r'<a[^>]*href=["\']/author/view/[^"\']+["\'][^>]*>(.*?)</a>',
                            det_html,
                            re.DOTALL | re.IGNORECASE,
                        )
                        for da in det_authors:
                            cname = clean_author_token(strip_tags(html.unescape(da)))
                            if cname and cname not in authors:
                                authors.append(cname)
                except Exception:
                    pass

            id_words = {
                "dan", "yang", "pada", "untuk", "dengan", "dalam", "terhadap", "analisis",
                "pengaruh", "studi", "sistem", "metode", "berbasis", "pembelajaran", "perancangan",
            }
            tokens_low = set(re.findall(r"[a-z]+", f"{title} {abstract}".lower()))
            lang = "id" if (tokens_low & id_words) else ((filters.get("lang") or "").strip().lower() or "id")

            record = {
                "source_api": "Garuda",
                "title": title,
                "authors": ", ".join(authors),
                "year": str(year or ""),
                "venue": venue,
                "volume": volume,
                "issue": issue,
                "pages": pages,
                "type": "journal-article",
                "doi": doi,
                "pmid": "",
                "arxiv_id": "",
                "url": detail_url,
                "open_access_url": oa_url if _is_public_http_url(oa_url) else "",
                "country": "ID",
                "language": lang,
                "abstract": abstract[:2000],
                "source_tier": "T2",
                "sinta_rank": s_rank,
                "notes": f"query:{query}",
            }

            record["evidence_type"] = classify_evidence(record)
            if matches_post_filters(record, filters):
                seen_ids.add(doc_id)
                seen_titles.add(norm_title)
                if doi:
                    seen_dois.add(doi)
                items.append(record)
                if len(items) >= limit:
                    break

        if page < max_pages and len(items) < limit:
            time.sleep(0.5)

    return items


def europepmc_search(query, max_results, filters=None):
    """
    Search biomedical & health literature via Europe PMC REST API:
    Endpoint: https://www.ebi.ac.uk/europepmc/webservices/rest/search
    Returns records with source_api="EuropePMC", source_tier="T1".
    """
    if not query or not query.strip():
        return []

    filters = filters or {}
    limit = min(max(1, int(max_results)), 50)
    encoded_q = urllib.parse.quote(query.strip())
    url = f"https://www.ebi.ac.uk/europepmc/webservices/rest/search?query={encoded_q}&format=json&pageSize={limit}&resultType=core"

    try:
        data = http_get_json(url, timeout=25)
    except Exception as exc:
        print(f"[WARN] Europe PMC search error for '{query}': {exc}", file=sys.stderr)
        return []

    results = data.get("resultList", {}).get("result", [])
    items = []

    for r in results:
        title = strip_tags(r.get("title") or "")
        if not title:
            continue

        raw_authors = r.get("authorString") or ""
        authors = [clean_author_token(a) for a in raw_authors.split(",") if clean_author_token(a)]

        year = str(r.get("pubYear") or "")
        journal_info = r.get("journalInfo") or {}
        journal = journal_info.get("journal") or {}
        venue = journal.get("title") or r.get("journalTitle") or ""

        doi = normalize_doi(r.get("doi"))
        pmid = normalize_pmid(r.get("pmid"))
        abstract = strip_tags(r.get("abstractText") or "").strip()

        oa_url = ""
        full_text_list = (r.get("fullTextUrlList") or {}).get("fullTextUrl") or []
        for ft in full_text_list:
            if ft.get("availabilityCode") == "OA" and ft.get("documentStyle") == "pdf":
                oa_url = ft.get("url") or ""
                break
        if not oa_url:
            for ft in full_text_list:
                if ft.get("availabilityCode") == "OA":
                    oa_url = ft.get("url") or ""
                    break

        item = {
            "source_api": "EuropePMC",
            "title": title,
            "authors": ", ".join(authors[:12]),
            "year": year,
            "venue": strip_tags(venue),
            "volume": str(journal_info.get("volume") or ""),
            "issue": str(journal_info.get("issue") or ""),
            "pages": str(r.get("pageInfo") or ""),
            "type": "journal-article",
            "doi": doi,
            "pmid": pmid,
            "arxiv_id": "",
            "url": f"https://doi.org/{doi}" if doi else (f"https://europepmc.org/article/MED/{pmid}" if pmid else ""),
            "open_access_url": oa_url,
            "country": "",
            "language": "en",
            "abstract": abstract[:2000],
            "source_tier": "T1",
            "notes": f"query:{query}",
        }
        item["evidence_type"] = classify_evidence(item)
        if matches_post_filters(item, filters):
            items.append(item)

    return items


def onesearch_search(query, max_results, filters=None):
    """
    Search Indonesian library catalogs and institutional repositories via Indonesia OneSearch:
    Endpoint: https://onesearch.id/Search/Results?lookfor=<query>
    Uses Python standard library with multi-pattern VuFind HTML parser fallback.
    Returns records with source_api="OneSearch", country="ID", source_tier="T3" or "T2".
    """
    if not query or not query.strip():
        return []

    filters = filters or {}
    limit = min(max(1, int(max_results)), 50)
    encoded_q = urllib.parse.quote(query.strip())
    url = f"https://onesearch.id/Search/Results?lookfor={encoded_q}"

    ssl_ctx = ssl._create_unverified_context()
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": BROWSER_USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        },
    )

    try:
        with urllib.request.urlopen(req, context=ssl_ctx, timeout=15) as resp:
            page_html = resp.read().decode("utf-8", errors="ignore")
    except Exception as exc:
        print(f"[WARN] OneSearch search error for '{query}': {exc}", file=sys.stderr)
        return []

    items = []
    blocks = re.findall(
        r'<div[^>]*class=["\'][^"\']*result\b[^"\']*["\'][^>]*>(.*?)(?=<div[^>]*class=["\'][^"\']*result\b|\Z)',
        page_html,
        re.DOTALL | re.IGNORECASE,
    )
    if not blocks:
        blocks = re.findall(
            r'<div[^>]*class=["\'][^"\']*record-item[^"\']*["\'][^>]*>(.*?)(?=<div[^>]*class=["\'][^"\']*record-item|\Z)',
            page_html,
            re.DOTALL | re.IGNORECASE,
        )

    for block in blocks:
        m_title = re.search(
            r'<a[^>]*href=["\'](/Record/[^"\']+)["\'][^>]*class=["\'][^"\']*title[^"\']*["\'][^>]*>(.*?)</a>',
            block,
            re.DOTALL | re.IGNORECASE,
        )
        if not m_title:
            m_title = re.search(
                r'<a[^>]*class=["\'][^"\']*title[^"\']*["\'][^>]*href=["\'](/Record/[^"\']+)["\'][^>]*>(.*?)</a>',
                block,
                re.DOTALL | re.IGNORECASE,
            )
        if not m_title:
            m_title = re.search(r'<a[^>]*href=["\'](/Record/[^"\']+)["\'][^>]*>(.*?)</a>', block, re.DOTALL | re.IGNORECASE)

        if not m_title:
            continue

        rec_link = m_title.group(1).strip()
        raw_title = strip_tags(html.unescape(m_title.group(2))).strip()
        title = re.sub(r"\s+", " ", raw_title).strip()
        if not title:
            continue

        full_url = f"https://onesearch.id{rec_link}"

        authors = []
        m_auth = re.search(r'<span[^>]*class=["\'][^"\']*author[^"\']*["\'][^>]*>(.*?)</span>', block, re.DOTALL | re.IGNORECASE)
        if not m_auth:
            m_auth = re.search(r'(?:By|Penulis|Pengarang)\s*:\s*([^<\n]+)', block, re.IGNORECASE)
        if m_auth:
            auth_str = strip_tags(html.unescape(m_auth.group(1))).strip()
            for part in auth_str.split(";"):
                cleaned = clean_author_token(part)
                if cleaned and cleaned not in authors:
                    authors.append(cleaned)

        year = ""
        m_yr = re.search(r"\b(19\d\d|20\d\d)\b", block)
        if m_yr:
            year = m_yr.group(1)

        venue = ""
        m_inst = re.search(r'<span[^>]*class=["\'][^"\']*(?:institution|repository|location)[^"\']*["\'][^>]*>(.*?)</span>', block, re.DOTALL | re.IGNORECASE)
        if m_inst:
            venue = strip_tags(html.unescape(m_inst.group(1))).strip()

        doc_type = "dissertation"
        if re.search(r'\b(?:jurnal|journal|article)\b', f"{title} {block}", re.IGNORECASE):
            doc_type = "journal-article"
            tier = "T2"
        else:
            tier = "T3"

        item = {
            "source_api": "OneSearch",
            "title": title,
            "authors": ", ".join(authors),
            "year": year,
            "venue": venue or "Indonesia OneSearch Repository",
            "volume": "",
            "issue": "",
            "pages": "",
            "type": doc_type,
            "doi": "",
            "pmid": "",
            "arxiv_id": "",
            "url": full_url,
            "open_access_url": "",
            "country": "ID",
            "language": "id",
            "abstract": "",
            "source_tier": tier,
            "notes": f"query:{query}",
        }
        item["evidence_type"] = classify_evidence(item)
        if matches_post_filters(item, filters):
            items.append(item)
            if len(items) >= limit:
                break

    return items


def classify_evidence(item):
    """
    Classify evidence type accurately.
    CRITICAL FIX:
    - Distinguishes meta_analysis, systematic_review, review, thesis, preprint, book, primary.
    - Avoids false-positive 'review' classification when journal venue name contains 'Review'
      (e.g., Physical Review Letters, American Economic Review).
    - Avoids false-positive 'thesis' classification when an OJS journal article title mentions 'skripsi'.
    """
    typ = (item.get("type") or "").lower()
    venue = (item.get("venue") or "").lower()
    title = (item.get("title") or "").lower()
    source_api = (item.get("source_api") or "").lower()
    url = ((item.get("url") or "") + " " + (item.get("open_access_url") or "")).lower()

    is_journal_url = bool(ID_JOURNAL_URL_RE.search(url))
    is_explicit_journal_type = typ in {"journal-article", "article", "proceedings-article"}

    # 1. Thesis / Dissertation / Skripsi
    thesis_keywords = (
        "dissertation",
        "thesis",
        "skripsi",
        "tesis",
        "disertasi",
        "tugas akhir",
    )
    if any(k in typ for k in thesis_keywords):
        return "thesis"
    if not is_journal_url and not is_explicit_journal_type:
        if any(k in title for k in ("skripsi", "tesis", "disertasi", "undergraduate thesis", "master's thesis", "doctoral dissertation")):
            return "thesis"
    if ID_THESIS_REPO_URL_RE.search(url) and not is_journal_url:
        return "thesis"

    # 2. Preprint
    if source_api == "arxiv" or "preprint" in typ or typ == "posted-content":
        return "preprint"
    if venue in {"arxiv", "biorxiv", "medrxiv", "ssrn", "chemrxiv", "osf preprints", "research square"}:
        return "preprint"

    # 3. Meta-analysis & Systematic Review
    if "meta-analysis" in typ or "meta-analysis" in title or "meta analysis" in title or "meta-analisis" in title:
        return "meta_analysis"
    if "systematic review" in typ or "systematic review" in title or "scoping review" in title or "tinjauan sistematis" in title or "systematic literature review" in title:
        return "systematic_review"

    # 4. Narrative / Literature Review (Do NOT trigger on arbitrary 'Review' in journal title)
    if typ == "review" or "review" in [t.strip() for t in re.split(r"[,;]", typ)]:
        return "review"
    review_title_patterns = (
        r"\ba review\b",
        r"\breview of\b",
        r":\s*review\b",
        r"\bliterature review\b",
        r"\btinjauan pustaka\b",
        r"\bstudi literatur\b",
        r"\bkajian pustaka\b",
    )
    if any(re.search(pat, title) for pat in review_title_patterns):
        return "review"
    if re.search(r"\b(?:annual review of|nature reviews|trends in|cochrane database)\b", venue):
        return "review"

    # 5. Books, Reports, Datasets
    if any(b in typ for b in ("book", "monograph", "reference-book", "edited-book")):
        return "book"
    if "dataset" in typ:
        return "dataset"
    if "report" in typ:
        return "report"

    # 6. Primary Research (Journal articles, conference proceedings, clinical trials)
    if any(p in typ for p in ("journal-article", "article", "proceedings", "conference", "clinical trial")) or source_api == "pubmed":
        return "primary"

    return "unknown"


def classify_source_tier(item):
    """
    2D Traceability Dimension 1 - Source Tier (T1-T4):
    - T1: Jurnal internasional peer-reviewed / prosiding internasional bereputasi / buku akademik global
    - T2: Jurnal nasional terakreditasi / SINTA / OJS .ac.id / publikasi ilmiah lokal Indonesia
    - T3: Skripsi / Tesis / Disertasi / Tugas Akhir repositori kampus (.ac.id, type=dissertation)
    - T4: Preprint belum peer-review (arXiv, bioRxiv, medRxiv, SSRN, posted-content)
    """
    ev = item.get("evidence_type") or classify_evidence(item)
    typ = (item.get("type") or "").lower()
    source_api = (item.get("source_api") or "").lower()
    url = ((item.get("url") or "") + " " + (item.get("open_access_url") or "")).lower()
    venue = (item.get("venue") or "").lower()
    country = (item.get("country") or "").upper()
    lang = (item.get("language") or "").lower()

    if source_api == "garuda":
        return "T2"

    if source_api == "europepmc":
        return "T1"

    if source_api == "onesearch":
        if ev == "thesis" or typ in {"dissertation", "thesis"}:
            return "T3"
        return "T2"

    if ev == "preprint" or source_api == "arxiv" or "preprint" in typ or typ == "posted-content":
        return "T4"

    if ev == "thesis" or typ in {"dissertation", "thesis"}:
        return "T3"

    if ID_THESIS_REPO_URL_RE.search(url) and not ID_JOURNAL_URL_RE.search(url):
        return "T3"

    # Check Indonesian national journal (T2)
    is_id_domain = (
        ".ac.id" in url
        or ".go.id" in url
        or ".or.id" in url
        or ".my.id" in url
        or ".co.id" in url
        or ".web.id" in url
        or "neliti.com" in url
        or "garuda.kemdikbud.go.id" in url
        or "garuda.kemdiktisaintek.go.id" in url
        or bool(re.search(r"https?://[^/]+\.id(?:/|$)", url))
        or bool(ID_JOURNAL_URL_RE.search(url))
    )
    is_id_venue = bool(re.search(r"\b(jurnal|berkala|buletin|prosiding|indonesia|indonesian|sinta)\b", venue))
    if is_id_domain or lang == "id" or (country == "ID" and is_id_venue):
        return "T2"

    return "T1"


def determine_initial_verification(item):
    """
    2D Traceability Dimension 2 - Verification Level (L0-L4):
    Initial assignment after search (before running verify_doi.py):
    - L0 (L0_unverified): Missing core identity (no title/year or no identifier/URL)
    - L1 (L1_metadata_found): Has title, authors/year, and stable ID/URL from academic API
    """
    existing_lvl = (item.get("verification_level") or "").strip().upper()
    existing_status = (item.get("verification_status") or "").strip()
    if existing_lvl in {"L1", "L2", "L3", "L4"} and existing_status:
        return existing_lvl, existing_status
    if existing_lvl == "L0" and existing_status and existing_status != "L0_unverified":
        return existing_lvl, existing_status

    has_title = bool((item.get("title") or "").strip())
    has_id = bool(item.get("doi") or item.get("pmid") or item.get("arxiv_id") or item.get("url"))
    has_meta = bool((item.get("authors") or "").strip() and (item.get("year") or "").strip())

    if has_title and has_id and has_meta:
        return "L1", "L1_metadata_found"
    return "L0", "L0_unverified"


def matches_post_filters(item, filters):
    if not filters:
        return True

    if filters.get("year_from") or filters.get("year_to"):
        y_str = str(item.get("year") or "").strip()
        if not y_str.isdigit():
            return False
        y_val = int(y_str)
        if filters.get("year_from") and y_val < int(filters["year_from"]):
            return False
        if filters.get("year_to") and y_val > int(filters["year_to"]):
            return False

    if filters.get("oa_only"):
        has_oa = bool((item.get("open_access_url") or "").strip()) or (item.get("source_api") == "arXiv")
        if not has_oa:
            return False

    if filters.get("type"):
        req_t = filters["type"].strip().lower()
        ev = item.get("evidence_type") or classify_evidence(item)
        raw_t = (item.get("type") or "").lower()
        if req_t in {"thesis", "dissertation", "skripsi", "tesis", "disertasi"}:
            if ev != "thesis" and "dissertation" not in raw_t and "thesis" not in raw_t:
                return False
        elif req_t == "preprint":
            if ev != "preprint":
                return False
        elif req_t == "systematic_review":
            if ev != "systematic_review":
                return False
        elif req_t == "meta_analysis":
            if ev != "meta_analysis":
                return False
        elif req_t == "review":
            if ev not in {"review", "systematic_review", "meta_analysis"}:
                return False
        elif req_t in {"article", "journal-article", "journal", "primary"}:
            if ev != "primary":
                return False
        elif req_t in {"book", "monograph", "book-chapter"}:
            if ev != "book" and "book" not in raw_t:
                return False
        elif req_t == "dataset":
            if ev != "dataset" and "dataset" not in raw_t:
                return False
        elif req_t == "report":
            if ev != "report" and "report" not in raw_t:
                return False

    if filters.get("country"):
        req_c = filters["country"].strip().upper()
        item_c = [c.strip().upper() for c in (item.get("country") or "").split(",") if c.strip()]
        if item_c:
            if req_c not in item_c:
                return False
        else:
            if req_c == "ID":
                tier = item.get("source_tier") or classify_source_tier(item)
                combined_text = " ".join([
                    item.get("venue") or "",
                    item.get("title") or "",
                    item.get("url") or "",
                    item.get("open_access_url") or "",
                ]).lower()
                if tier in {"T2", "T3"} or (item.get("language") or "").lower() in {"id", "ind"} or "indonesia" in combined_text:
                    item["country"] = "ID"
                else:
                    return False
            else:
                return False

    if filters.get("lang"):
        req_l = filters["lang"].strip().lower()
        lang_equiv = {
            "id": {"id", "ind", "in", "indonesian", "bahasa indonesia"},
            "ind": {"id", "ind", "in", "indonesian", "bahasa indonesia"},
            "en": {"en", "eng", "english"},
            "eng": {"en", "eng", "english"},
        }
        allowed = lang_equiv.get(req_l, {req_l})
        item_l = (item.get("language") or "").strip().lower()
        if item_l:
            if item_l not in allowed:
                return False
        else:
            if req_l in {"id", "ind"}:
                text_words = set(re.findall(r"[a-z]+", ((item.get("title") or "") + " " + (item.get("abstract") or "")).lower()))
                id_markers = {"dan", "yang", "pada", "untuk", "dengan", "dalam", "terhadap", "analisis", "pengaruh", "studi", "indonesia"}
                if not (text_words & id_markers):
                    return False

    return True


def merge_and_dedupe(items):
    seen = {}
    merged = []

    level_rank = {"L0": 0, "L1": 1, "L2": 2, "L3": 3, "L4": 4}

    for item in items:
        item["doi"] = normalize_doi(item.get("doi"))
        item["pmid"] = normalize_pmid(item.get("pmid"))
        doi = item["doi"]
        pmid = item["pmid"]
        arxiv_id = (item.get("arxiv_id") or "").strip().lower()

        if doi:
            key = f"doi:{doi}"
        elif pmid:
            key = f"pmid:{pmid}"
        elif arxiv_id:
            key = f"arxiv:{arxiv_id}"
        else:
            title_key = re.sub(r"\W+", " ", (item.get("title") or "").lower()).strip()
            if title_key:
                key = f"title:{title_key}:{item.get('year', '')}"
            else:
                key = f"url:{item.get('url', '')}"

        if key not in seen:
            seen[key] = len(merged)
            merged.append(dict(item))
            continue

        idx = seen[key]
        existing = merged[idx]

        for field in ("doi", "pmid", "arxiv_id", "authors", "year", "venue", "volume", "issue", "pages", "open_access_url", "country", "language", "sinta_rank", "claim_supported", "evidence_location", "limitations"):
            if not existing.get(field) and item.get(field):
                existing[field] = item[field]

        # Keep longer/richer abstract
        if len(item.get("abstract") or "") > len(existing.get("abstract") or ""):
            existing["abstract"] = item["abstract"]

        # Keep higher verification level if merging with already verified CSV rows,
        # but never overwrite an explicit negative verification (e.g. L0_not_found / L0_title_mismatch)
        old_lvl = existing.get("verification_level") or "L0"
        old_stat = existing.get("verification_status") or ""
        new_lvl = item.get("verification_level") or "L0"
        new_stat = item.get("verification_status") or ""
        old_is_explicit_fail = old_lvl == "L0" and old_stat and old_stat != "L0_unverified"
        new_is_explicit_fail = new_lvl == "L0" and new_stat and new_stat != "L0_unverified"
        if new_is_explicit_fail and not old_is_explicit_fail:
            existing["verification_level"] = "L0"
            existing["verification_status"] = new_stat
        elif not old_is_explicit_fail and level_rank.get(new_lvl, 0) > level_rank.get(old_lvl, 0):
            existing["verification_level"] = new_lvl
            existing["verification_status"] = new_stat

        src_api = item.get("source_api", "")
        if src_api and src_api not in (existing.get("source_api") or ""):
            note = f"also_in:{src_api}"
            if note not in (existing.get("notes") or ""):
                existing["notes"] = "; ".join(filter(None, [existing.get("notes", ""), note]))

    return merged


def split_authors(authors_str):
    if not authors_str:
        return []
    # If string contains semicolons, split by semicolon
    s_in = str(authors_str)
    if ";" in s_in:
        raw_chunks = [c.strip() for c in s_in.split(";") if c.strip()]
    elif " and " in s_in:
        raw_chunks = [c.strip() for c in re.split(r"\s+and\s+", s_in) if c.strip()]
    else:
        # Check if single author with academic degrees like "Bambang Hari Purwoto, S.T., M.T."
        stripped_full = strip_academic_degrees(s_in)
        raw_chunks = [c.strip() for c in stripped_full.split(",") if c.strip()]

    merged_chunks = []
    for chunk in raw_chunks:
        sfx = normalize_author_suffix(chunk)
        if sfx and merged_chunks:
            merged_chunks[-1] = f"{merged_chunks[-1]} {sfx}"
        else:
            merged_chunks.append(chunk)

    cleaned = [clean_author_token(a) for a in merged_chunks]
    deduped = []
    for a in cleaned:
        if a and (not deduped or a.strip().lower() != deduped[-1].strip().lower()):
            deduped.append(a)
    return deduped


def _extract_initials_list(given):
    """
    Extract list of uppercase initials from given-name string.
    Handles standard names ('John' -> ['J']), dotted initials ('J. D.' -> ['J', 'D']),
    and Google Scholar compact initials ('MD' -> ['M', 'D'], 'RRA' -> ['R', 'R', 'A']).
    """
    if not given:
        return []
    tokens = re.findall(r"[A-Za-z]+", given)
    initials = []
    for tok in tokens:
        if tok.isupper() and 2 <= len(tok) <= 3:
            initials.extend(list(tok))
        else:
            initials.append(tok[0].upper())
    return initials


def parse_author_parts_with_suffix(full_name):
    """
    Return (family, given, suffix) for an author name.
    Preserves compound nobility particles (e.g., 'van der Waals', 'von Neumann', 'de la Cruz')
    in the family name and separates generational suffixes ('Jr.', 'Sr.', 'II', 'III', 'IV').
    """
    cleaned = clean_author_token(full_name)
    parts = cleaned.split()
    if not parts:
        return "", "", ""
    if len(parts) == 1:
        return parts[0], "", ""

    suffix = ""
    if len(parts) >= 3:
        sfx = normalize_author_suffix(parts[-1])
        if sfx:
            suffix = sfx
            parts = parts[:-1]

    if len(parts) == 1:
        return parts[0], "", suffix

    surname_start = len(parts) - 1
    while surname_start > 1 and parts[surname_start - 1].lower().rstrip(".") in NOBILITY_PARTICLES:
        surname_start -= 1

    family = " ".join(parts[surname_start:])
    given = " ".join(parts[:surname_start])
    return family, given, suffix


def parse_author_parts(full_name):
    """Return (family, given) where family includes suffix if present."""
    family, given, suffix = parse_author_parts_with_suffix(full_name)
    if suffix:
        return f"{family} {suffix}".strip(), given
    return family, given


def assign_cite_keys(items):
    used_keys = set()
    stopwords = {"the", "a", "an", "of", "in", "on", "for", "and", "to", "with", "analisis", "pengaruh", "studi", "pada"}

    for item in items:
        existing_key = (item.get("cite_key") or "").strip()
        if existing_key and existing_key not in used_keys:
            used_keys.add(existing_key)
            continue

        authors_list = split_authors(item.get("authors"))
        if authors_list:
            family_core, _, _ = parse_author_parts_with_suffix(authors_list[0])
            surname = re.sub(r"[^a-z0-9]", "", family_core.lower()) or "anon"
        else:
            surname = "anon"

        year = str(item.get("year") or "nd").strip()
        if not year.isdigit():
            year = "nd"

        title_words = re.findall(r"[a-z0-9]{3,}", (item.get("title") or "").lower())
        first_word = next((w for w in title_words if w not in stopwords), title_words[0] if title_words else "work")

        base_key = f"{surname}{year}{first_word}"
        candidate = base_key
        suffix_idx = 0
        while candidate in used_keys:
            suffix_idx += 1
            candidate = f"{base_key}{chr(ord('a') + (suffix_idx - 1) % 26)}"
            if suffix_idx > 26:
                candidate = f"{base_key}_{suffix_idx}"
        used_keys.add(candidate)
        item["cite_key"] = candidate


def format_authors_apa7(authors_str):
    authors = split_authors(authors_str)
    if not authors:
        return "Anonymous"
    formatted = []
    for name in authors[:20]:
        family, given, suffix = parse_author_parts_with_suffix(name)
        if not given:
            entry = f"{family}, {suffix}" if suffix else family
        else:
            init_list = _extract_initials_list(given)
            initials = " ".join(f"{ch}." for ch in init_list)
            entry = f"{family}, {initials}, {suffix}" if suffix else f"{family}, {initials}"
        formatted.append(entry)
    if len(formatted) == 1:
        return formatted[0]
    if len(formatted) == 2:
        return f"{formatted[0]}, & {formatted[1]}"
    return ", ".join(formatted[:-1]) + f", & {formatted[-1]}"


def format_authors_ieee(authors_str):
    authors = split_authors(authors_str)
    if not authors:
        return "Anonymous"

    def _fmt_one(name):
        family, given, suffix = parse_author_parts_with_suffix(name)
        init_list = _extract_initials_list(given)
        initials = " ".join(f"{ch}." for ch in init_list)
        base = f"{initials} {family}".strip()
        if suffix:
            return f"{base}, {suffix}" if suffix in {"Jr.", "Sr."} else f"{base} {suffix}"
        return base

    if len(authors) > 6:
        return f"{_fmt_one(authors[0])} et al.".strip()
    formatted = [_fmt_one(name) for name in authors]
    if len(formatted) == 1:
        return formatted[0]
    if len(formatted) == 2:
        return f"{formatted[0]} and {formatted[1]}"
    return ", ".join(formatted[:-1]) + f", and {formatted[-1]}"


def format_authors_vancouver(authors_str):
    authors = split_authors(authors_str)
    if not authors:
        return "Anonymous"
    formatted = []
    for name in authors[:6]:
        family, given, suffix = parse_author_parts_with_suffix(name)
        init_list = _extract_initials_list(given)
        initials = "".join(init_list)
        sfx_clean = suffix.rstrip(".") if suffix else ""
        formatted.append(" ".join(filter(None, [family, initials, sfx_clean])).strip())
    res = ", ".join(formatted)
    if len(authors) > 6:
        res += ", et al"
    return res


def format_authors_harvard(authors_str):
    authors = split_authors(authors_str)
    if not authors:
        return "Anonymous"

    def _fmt_one(name):
        family, given, suffix = parse_author_parts_with_suffix(name)
        init_list = _extract_initials_list(given)
        initials = "".join(f"{ch}." for ch in init_list)
        base = f"{family}, {initials}".strip(", ")
        return f"{base}, {suffix}" if suffix else base

    if len(authors) > 3:
        return f"{_fmt_one(authors[0])} *et al.*".strip()
    formatted = [_fmt_one(name) for name in authors]
    if len(formatted) == 1:
        return formatted[0]
    return ", ".join(formatted[:-1]) + f" and {formatted[-1]}"


def format_citation(item, style="apa7", index=1):
    style = (style or "apa7").lower()
    title = (item.get("title") or "Untitled").rstrip(".")
    year = str(item.get("year") or "n.d.").strip() or "n.d."
    venue = (item.get("venue") or "").strip()
    vol = (item.get("volume") or "").strip()
    iss = (item.get("issue") or "").strip()
    pages = (item.get("pages") or "").strip()
    doi = (item.get("doi") or "").strip()
    url = (item.get("url") or item.get("open_access_url") or "").strip()
    ev = item.get("evidence_type") or "unknown"

    link_part = f"https://doi.org/{doi}" if doi else url

    if style == "ieee":
        auth = format_authors_ieee(item.get("authors"))
        parts = [f"[{index}] {auth}", f'"{title},"']
        if venue:
            parts.append(f"*{venue}*,")
        if vol:
            parts.append(f"vol. {vol},")
        if iss:
            parts.append(f"no. {iss},")
        if pages:
            parts.append(f"pp. {pages},")
        parts.append(f"{year}.")
        if doi:
            parts.append(f"doi: {doi}.")
        elif url:
            parts.append(f"[Online]. Available: {url}")
        return " ".join(parts)

    if style == "vancouver":
        auth = format_authors_vancouver(item.get("authors")).rstrip(".")
        venue_str = f" {venue}." if venue else ""
        vol_part = ""
        if vol:
            vol_part = f";{vol}" + (f"({iss})" if iss else "")
        page_part = f":{pages}" if pages else ""
        loc_str = f" doi:{doi}." if doi else (f" Available from: {url}" if url else "")
        return f"{index}. {auth}. {title}.{venue_str} {year}{vol_part}{page_part}.{loc_str}".replace("..", ".")

    if style == "harvard":
        auth = format_authors_harvard(item.get("authors"))
        venue_part = f", *{venue}*" if venue else ""
        vol_part = f", {vol}" + (f"({iss})" if iss else "") if vol else ""
        page_part = f", pp. {pages}" if pages else ""
        avail = f" Available at: {link_part}" if link_part else ""
        return f"{auth} ({year}) '{title}'{venue_part}{vol_part}{page_part}.{avail}"

    # Default: APA 7th Edition
    auth = format_authors_apa7(item.get("authors")).rstrip(".")
    type_tag = " [Skripsi/Tesis/Disertasi]" if ev == "thesis" else (" [Preprint]" if ev == "preprint" else "")
    venue_block = ""
    if venue:
        venue_block = f" *{venue}*"
        if vol:
            venue_block += f", *{vol}*"
            if iss:
                venue_block += f"({iss})"
        if pages:
            venue_block += f", {pages}"
        venue_block += "."
    link_block = f" {link_part}" if link_part else ""
    return f"{auth}. ({year}). {title}{type_tag}.{venue_block}{link_block}"


def escape_bibtex(text):
    if not text:
        return ""
    s = str(text).replace("\\", "\\textbackslash ")
    for ch in ("{", "}", "%", "&", "$", "#", "_"):
        s = s.replace(ch, f"\\{ch}")
    return s


def format_bibtex_entry(item):
    key = item.get("cite_key") or "ref"
    ev = item.get("evidence_type") or "unknown"
    typ = (item.get("type") or "").lower()

    if ev == "thesis" or typ in {"dissertation", "thesis"}:
        bib_type = "phdthesis"
    elif ev == "book" or typ in {"book", "monograph"}:
        bib_type = "book"
    elif typ == "book-chapter":
        bib_type = "incollection"
    elif "proceedings" in typ or "conference" in typ:
        bib_type = "inproceedings"
    elif ev == "preprint":
        bib_type = "misc"
    else:
        bib_type = "article"

    authors = split_authors(item.get("authors"))
    bib_author_list = []
    for name in authors:
        family, given, suffix = parse_author_parts_with_suffix(name)
        if suffix and given:
            bib_author_list.append(f"{family}, {suffix}, {given}")
        elif given:
            bib_author_list.append(f"{family}, {given}")
        else:
            bib_author_list.append(family)
    bib_authors = " and ".join(bib_author_list) if bib_author_list else "Anonymous"

    fields = [
        ("author", escape_bibtex(bib_authors)),
        ("title", "{" + escape_bibtex(item.get("title") or "Untitled") + "}"),
        ("year", str(item.get("year") or "n.d.")),
    ]

    venue = escape_bibtex(item.get("venue") or "")
    if venue:
        if bib_type == "phdthesis":
            fields.append(("school", venue))
        elif bib_type in {"inproceedings", "incollection"}:
            fields.append(("booktitle", venue))
        elif bib_type == "book":
            fields.append(("publisher", venue))
        else:
            fields.append(("journal", venue))

    if item.get("volume"):
        fields.append(("volume", escape_bibtex(item["volume"])))
    if item.get("issue"):
        fields.append(("number", escape_bibtex(item["issue"])))
    if item.get("pages"):
        fields.append(("pages", escape_bibtex(item["pages"])))
    if item.get("doi"):
        fields.append(("doi", item["doi"]))
    if item.get("pmid"):
        fields.append(("pmid", item["pmid"]))
    if item.get("arxiv_id"):
        fields.append(("eprint", item["arxiv_id"]))
        fields.append(("archivePrefix", "arXiv"))
    if item.get("url"):
        fields.append(("url", item["url"]))

    tier = item.get("source_tier", "T1")
    v_lvl = item.get("verification_level", "L1")
    v_stat = item.get("verification_status", "L1_metadata_found")
    fields.append(("note", escape_bibtex(f"Tier:{tier} | Verification:{v_lvl} ({v_stat}) | Evidence:{ev}")))

    lines = [f"@{bib_type}{{{key},"]
    for k, v in fields:
        if v:
            lines.append(f"  {k} = {{{v}}},")
    lines.append("}")
    return "\n".join(lines)


def load_existing_csv(csv_path):
    if not os.path.isfile(csv_path):
        return []
    rows = []
    try:
        with open(csv_path, "r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                rows.append(dict(row))
    except Exception as exc:
        print(f"[WARN] Failed reading existing CSV {csv_path}: {exc}", file=sys.stderr)
    return rows


def enrich_and_finalize(items):
    for item in items:
        item["doi"] = normalize_doi(item.get("doi"))
        item["pmid"] = normalize_pmid(item.get("pmid"))
        item["evidence_type"] = classify_evidence(item)
        item["source_tier"] = classify_source_tier(item)
        if item.get("source_tier") == "T2" and not item.get("sinta_rank"):
            item["sinta_rank"] = lookup_sinta_rank(
                venue=item.get("venue"),
                issn=extract_issn(item),
                detail_url=item.get("url"),
            )
        lvl, status = determine_initial_verification(item)
        item["verification_level"] = lvl
        item["verification_status"] = status
    assign_cite_keys(items)
    return items


def write_outputs(outdir, query_label, items, style=None):
    os.makedirs(outdir, exist_ok=True)
    active_style = (style or DEFAULT_STYLE).lower()
    if active_style not in VALID_STYLES:
        active_style = "apa7"

    enrich_and_finalize(items)

    csv_path = os.path.join(outdir, "literature.csv")
    bib_path = os.path.join(outdir, "references.bib")
    md_path = os.path.join(outdir, "references.md")

    # 1. Write CSV
    with open(csv_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDNAMES, extrasaction="ignore")
        writer.writeheader()
        for item in items:
            row = dict(item)
            row["abstract"] = (row.get("abstract") or "").replace("\n", " ")[:1200]
            writer.writerow(row)

    # 2. Write BibTeX (Source of Truth)
    with open(bib_path, "w", encoding="utf-8") as handle:
        handle.write(f"% BibTeX Source of Truth - Generated by Academic Research Agent\n")
        handle.write(f"% Query: {query_label}\n")
        handle.write(f"% Generated (UTC): {datetime.now(timezone.utc).isoformat()}\n\n")
        for item in items:
            handle.write(format_bibtex_entry(item) + "\n\n")

    # 3. Write Markdown (Formatted Bibliography + 2D Traceability Matrix + Annotations)
    tier_counts = {"T1": 0, "T2": 0, "T3": 0, "T4": 0}
    level_counts = {"L0": 0, "L1": 0, "L2": 0, "L3": 0, "L4": 0}
    for item in items:
        t = item.get("source_tier", "T1")
        l = item.get("verification_level", "L0")
        tier_counts[t] = tier_counts.get(t, 0) + 1
        level_counts[l] = level_counts.get(l, 0) + 1

    with open(md_path, "w", encoding="utf-8") as handle:
        handle.write("# Research References & Traceability Report\n\n")
        handle.write(f"- **Query**: `{query_label}`\n")
        handle.write(f"- **Generated (UTC)**: `{datetime.now(timezone.utc).isoformat()}`\n")
        handle.write(f"- **Citation Style**: `{active_style.upper()}`\n")
        handle.write(f"- **BibTeX Source of Truth**: `references.bib`\n")
        handle.write(f"- **Total Unique Records**: **{len(items)}**\n\n")

        handle.write("## 1. Traceability Summary (2D Schema: Tier × Verification Level)\n\n")
        handle.write("- **Source Tiers**: " + ", ".join(f"`{k}`: {v}" for k, v in tier_counts.items()) + "\n")
        handle.write("- **Verification Levels**: " + ", ".join(f"`{k}`: {v}" for k, v in level_counts.items()) + "\n\n")

        if not items:
            handle.write("No results found.\n")
            return csv_path, bib_path, md_path

        handle.write(f"## 2. Formatted Bibliography ({active_style.upper()})\n\n")
        for idx, item in enumerate(items, start=1):
            formatted_ref = format_citation(item, style=active_style, index=idx)
            tier = item.get("source_tier", "T1")
            lvl = item.get("verification_level", "L1")
            key = item.get("cite_key", f"ref{idx}")
            s_rank = (item.get("sinta_rank") or "").strip().upper()
            if s_rank in {"S1", "S2", "S3", "S4", "S5", "S6"}:
                badge = f"[{tier}|{s_rank}|{lvl}]"
            else:
                badge = f"[{tier}|{lvl}]"
            handle.write(f"- `[{key}]` `{badge}` {formatted_ref}\n")
        handle.write("\n")

        handle.write("## 3. Detailed Source Annotations\n\n")
        for idx, item in enumerate(items, start=1):
            title = item.get("title") or "Untitled"
            key = item.get("cite_key") or f"ref{idx}"
            tier = item.get("source_tier", "T1")
            lvl = item.get("verification_level", "L1")
            v_stat = item.get("verification_status", "")

            handle.write(f"### {idx}. [{key}] {title}\n\n")
            handle.write(f"- **Traceability**: Tier `{tier}` | Level `{lvl}` (`{v_stat}`)\n")
            if item.get("sinta_rank"):
                handle.write(f"- **SINTA Rank**: `{item.get('sinta_rank')}`\n")
            handle.write(f"- **Evidence Type**: `{item.get('evidence_type', '')}` (raw type: `{item.get('type', '')}`)\n")
            if item.get("claim_supported"):
                handle.write(f"- **Claim Supported**: `{item.get('claim_supported')}`\n")
            if item.get("evidence_location"):
                handle.write(f"- **Evidence Location**: {item.get('evidence_location')}\n")
            if item.get("limitations"):
                handle.write(f"- **Limitations**: {item.get('limitations')}\n")
            handle.write(f"- **Authors**: {item.get('authors', '')}\n")
            handle.write(f"- **Year**: {item.get('year', '')}\n")
            handle.write(f"- **Venue**: {item.get('venue', '')}\n")
            if item.get("doi"):
                handle.write(f"- **DOI**: `{item.get('doi')}` (https://doi.org/{item.get('doi')})\n")
            if item.get("pmid"):
                handle.write(f"- **PMID**: `{item.get('pmid')}`\n")
            if item.get("arxiv_id"):
                handle.write(f"- **arXiv ID**: `{item.get('arxiv_id')}`\n")
            handle.write(f"- **URL**: {item.get('url', '')}\n")
            if item.get("open_access_url"):
                handle.write(f"- **Open Access URL**: {item.get('open_access_url')}\n")
            handle.write(f"- **Source API**: {item.get('source_api', '')}\n")
            if item.get("notes"):
                handle.write(f"- **Notes**: {item.get('notes')}\n")

            abstract = (item.get("abstract") or "").replace("\n", " ").strip()
            if abstract:
                handle.write("\n**Abstract snippet**:\n\n")
                handle.write(f"> {abstract[:600]}\n")
            else:
                handle.write("\n> *Abstract not available from metadata API (abstract_not_fetched).*\n")
            handle.write("\n")

    return csv_path, bib_path, md_path


def parse_queries(raw_queries):
    queries = []
    for q_arg in raw_queries or []:
        for part in str(q_arg).split(";"):
            clean_q = part.strip()
            if clean_q and clean_q not in queries:
                queries.append(clean_q)
    return queries


def resolve_selected_sources(sources_arg, filters=None):
    """
    Resolve active search sources using Quota-Saving Mode (Mode Hemat Kuota):
    - Default general search: only the 5 free academic APIs (openalex, crossref, semanticscholar, pubmed, arxiv).
    - Auto-enable garuda when Indonesian filter is active (--country ID).
    - Auto-enable tavily & serper ONLY when Indonesian research/thesis filters are active
      (--country ID or --type thesis|dissertation|skripsi|tesis|disertasi) and --sources was not restricted.
    - Explicit override: always run sources explicitly specified in --sources.
    """
    default_free = {"openalex", "crossref", "semanticscholar", "pubmed", "arxiv"}
    auto_web = should_auto_enable_web_sources(filters)
    country_id = bool(filters and (filters.get("country") or "").strip().upper() == "ID")

    if sources_arg is None:
        selected = set(default_free)
        if country_id:
            selected.add("garuda")
        if auto_web:
            if os.getenv("TAVILY_API_KEY", "").strip():
                selected.add("tavily")
            if os.getenv("SERPER_API_KEY", "").strip():
                selected.add("serper")
        return selected

    raw_tokens = {s.strip().lower() for s in str(sources_arg).split(",") if s.strip()}
    if not raw_tokens or "all" in raw_tokens:
        selected = set(default_free) | {"garuda", "europepmc", "onesearch"} | (raw_tokens - {"all"})
        if auto_web or "all" in raw_tokens:
            if os.getenv("TAVILY_API_KEY", "").strip():
                selected.add("tavily")
            if os.getenv("SERPER_API_KEY", "").strip():
                selected.add("serper")
        return selected

    return raw_tokens


def main():
    parser = argparse.ArgumentParser(
        description="Search academic sources across 8 academic APIs + quota-saving Tavily/Serper with 2D traceability and BibTeX/multi-style citation export."
    )
    parser.add_argument(
        "--query",
        "-q",
        action="append",
        required=False,
        help="Research query. Repeat --query or separate with ';' for multi-query search.",
    )
    parser.add_argument(
        "--snowball",
        help="Seed DOI or OpenAlex work ID for forward & backward citation snowballing.",
    )
    parser.add_argument(
        "--snowball-depth",
        type=int,
        default=1,
        choices=[1, 2],
        help="Snowball depth (1 or 2, default: 1).",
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
    parser.add_argument("--max-per-source", type=int, default=5, help="Max results per API per query (default: 5).")
    parser.add_argument("--outdir", default="outputs", help="Output directory (default: outputs).")
    parser.add_argument(
        "--sources",
        default=None,
        help=(
            "Comma-separated APIs: openalex,crossref,semanticscholar,pubmed,arxiv,garuda,tavily,serper,europepmc,onesearch or all. "
            "Default runs the 5 free APIs and auto-enables garuda,tavily,serper when --country ID is set."
        ),
    )
    parser.add_argument("--country", help="Filter by institution country ISO code (e.g., ID for Indonesia).")
    parser.add_argument("--lang", help="Filter by publication language ISO code (e.g., id, en).")
    parser.add_argument(
        "--type",
        dest="doc_type",
        help="Filter by document type: thesis/dissertation/skripsi, article, review, preprint, book.",
    )
    parser.add_argument("--year-from", type=int, help="Minimum publication year (inclusive).")
    parser.add_argument("--year-to", type=int, help="Maximum publication year (inclusive).")
    parser.add_argument("--oa-only", action="store_true", help="Keep only Open Access works with free full-text/PDF links.")
    parser.add_argument(
        "--append",
        action="store_true",
        help="Append and deduplicate with existing outputs/literature.csv instead of overwriting.",
    )
    parser.add_argument(
        "--style",
        default=DEFAULT_STYLE,
        choices=sorted(VALID_STYLES),
        help=f"Citation formatting style for references.md (default: {DEFAULT_STYLE}).",
    )
    parser.add_argument("--sleep", type=float, default=0.5, help="Polite delay between API requests in seconds.")

    args = parser.parse_args()
    queries = parse_queries(args.query)
    if not queries and not args.snowball:
        parser.error("At least one --query or --snowball is required.")

    filters = {
        "country": args.country,
        "lang": args.lang,
        "type": args.doc_type,
        "year_from": args.year_from,
        "year_to": args.year_to,
        "oa_only": args.oa_only,
    }

    selected = resolve_selected_sources(args.sources, filters=filters)
    if args.sources is None and ("tavily" in selected or "serper" in selected or "garuda" in selected):
        enabled_web = ", ".join(s for s in ("garuda", "tavily", "serper") if s in selected)
        print(f"[INFO] Auto-activation: enabled {enabled_web} for Indonesian filter.")

    all_items = []
    seen_queries = []
    if args.append:
        existing_csv = os.path.join(args.outdir, "literature.csv")
        existing_rows = load_existing_csv(existing_csv)
        if existing_rows:
            print(f"[INFO] Loaded {len(existing_rows)} existing records from {existing_csv}")
            all_items.extend(existing_rows)
            for r in existing_rows:
                for np in (r.get("notes") or "").split(";"):
                    np = np.strip()
                    if np.startswith("query:"):
                        qv = np[6:].strip()
                        if qv and qv not in seen_queries:
                            seen_queries.append(qv)

    # 1. Snowballing
    if args.snowball:
        print(f"[INFO] Running citation snowballing for: {args.snowball} (depth={args.snowball_depth})")
        snow_items = run_citation_snowballing(
            seed=args.snowball,
            depth=args.snowball_depth,
            max_per_direction=max(5, args.max_per_source * 2),
            filters=filters,
            sleep=args.sleep,
        )
        all_items.extend(snow_items)
        snow_label = f"snowball:{args.snowball}"
        if snow_label not in seen_queries:
            seen_queries.append(snow_label)

    # 2. Query search
    for q in queries:
        if q not in seen_queries:
            seen_queries.append(q)

    api_runners = [
        ("openalex", openalex_search),
        ("crossref", crossref_search),
        ("semanticscholar", semanticscholar_search),
        ("pubmed", pubmed_search),
        ("arxiv", arxiv_search),
        ("garuda", garuda_search),
        ("tavily", tavily_search),
        ("serper", serper_search),
        ("europepmc", europepmc_search),
        ("onesearch", onesearch_search),
    ]

    new_fetched = []
    for q in queries:
        for api_name, runner in api_runners:
            if api_name in selected:
                fetched = runner(q, args.max_per_source, filters=filters)
                new_fetched.extend(fetched)
                time.sleep(args.sleep)

    # Enrich & filter newly fetched items
    filtered_new = []
    for item in new_fetched:
        item["evidence_type"] = classify_evidence(item)
        if matches_post_filters(item, filters):
            filtered_new.append(item)

    all_items.extend(filtered_new)
    query_label = "; ".join(seen_queries) if seen_queries else "Literature Search"

    if not all_items:
        print("No results found matching the criteria.", file=sys.stderr)
        csv_path, bib_path, md_path = write_outputs(args.outdir, query_label, [], style=args.style)
        print(f"CSV: {csv_path}\nBibTeX: {bib_path}\nMarkdown: {md_path}")
        sys.exit(0)

    merged = merge_and_dedupe(all_items)
    assign_cite_keys(merged)

    # Auto-lookup SINTA rank for T2 records if missing
    for item in merged:
        if item.get("source_tier") == "T2" and not item.get("sinta_rank"):
            s_rank = lookup_sinta_rank(
                venue=item.get("venue"),
                issn=extract_issn(item),
                detail_url=item.get("url"),
            )
            item["sinta_rank"] = s_rank

    # Handle PDF Download & Extraction if requested
    if args.download_pdf or args.extract_pdf:
        pdf_dir = os.path.join(args.outdir, "pdfs")
        os.makedirs(pdf_dir, exist_ok=True)
        for item in merged:
            oa_url = (item.get("open_access_url") or "").strip()
            if not oa_url and (item.get("url") or "").lower().endswith(".pdf"):
                oa_url = item.get("url").strip()
            if oa_url and _is_public_http_url(oa_url):
                cite_key = item.get("cite_key") or "ref"
                pdf_path = os.path.join(pdf_dir, f"{cite_key}.pdf")
                dl_ok = download_pdf(oa_url, pdf_path)
                if dl_ok and args.extract_pdf:
                    p_text = extract_pdf_text(pdf_path)
                    sections = parse_pdf_sections(p_text)
                    item["claim_supported"] = sections["claim_supported"]
                    item["evidence_location"] = sections["evidence_location"]
                    item["limitations"] = sections["limitations"]
                    lvl = item.get("verification_level") or "L1"
                    if lvl in {"L1", "L2", "L3"}:
                        item["verification_level"] = "L3"
                        item["verification_status"] = "L3_fulltext_checked"

    csv_path, bib_path, md_path = write_outputs(args.outdir, query_label, merged, style=args.style)

    print(f"Saved {len(merged)} unique records (style={args.style}).")
    print(f"CSV: {csv_path}")
    print(f"BibTeX: {bib_path}")
    print(f"Markdown: {md_path}")


if __name__ == "__main__":
    main()
