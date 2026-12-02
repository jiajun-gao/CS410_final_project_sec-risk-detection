"""Resolve SEC-listed companies and retrieve their annual filing metadata."""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time
from datetime import date
from pathlib import Path

import requests

from . import config, ingest


TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/"
TICKER_TTL = 24 * 3600
SUBMISSION_TTL = 15 * 60
_REQUEST_INTERVAL = 0.125
_http_lock = threading.Lock()
_cache_lock = threading.Lock()
_last_request = 0.0
_archive_url = re.compile(
    r"https://www\.sec\.gov/Archives/edgar/data/[0-9]+/[0-9]{18}/[a-zA-Z0-9_.-]+"
)


class EdgarError(RuntimeError):
    """A lookup, network or SEC response error suitable for display."""


class CompanyMatchError(EdgarError):
    """The SEC directory was readable but could not identify a unique issuer."""


def _get(url: str) -> requests.Response:
    global _last_request
    user_agent = os.getenv("SEC_USER_AGENT", "").strip()
    if not user_agent:
        raise EdgarError("Set SEC_USER_AGENT to your name and contact email for live EDGAR requests.")
    try:
        with _http_lock:
            remaining = _REQUEST_INTERVAL - (time.monotonic() - _last_request)
            if remaining > 0:
                time.sleep(remaining)
            _last_request = time.monotonic()
            response = requests.get(url, headers={"User-Agent": user_agent},
                                    timeout=(10, 60), allow_redirects=False)
    except requests.RequestException as exc:
        raise EdgarError(f"EDGAR connection failed ({type(exc).__name__}). Try again later.") from exc
    if response.status_code in (403, 429):
        raise EdgarError(f"EDGAR declined the request (HTTP {response.status_code}). "
                         "Check SEC_USER_AGENT and retry later.")
    if response.status_code != 200:
        raise EdgarError(f"EDGAR returned HTTP {response.status_code} while retrieving {url}.")
    return response


def _cached_json(filename: str, url: str, ttl: int, refresh: bool = False) -> tuple[dict, str]:
    path = config.CACHE_DIR / "edgar" / filename
    with _cache_lock:
        try:
            if not refresh and 0 <= time.time() - path.stat().st_mtime < ttl:
                cached = json.loads(path.read_bytes())
                if isinstance(cached, dict):
                    return cached, "local EDGAR metadata cache"
        except (OSError, ValueError):
            pass
        response = _get(url)
        try:
            payload = response.json()
        except ValueError as exc:
            raise EdgarError("EDGAR returned an unreadable JSON response.") from exc
        if not isinstance(payload, dict):
            raise EdgarError("EDGAR returned an unexpected JSON structure.")
        path.parent.mkdir(parents=True, exist_ok=True)
        # Replace atomically so other app processes can read during a refresh.
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                temp_path = Path(stream.name)
                stream.write(response.content)
            temp_path.replace(path)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
        return payload, "EDGAR"


def _name(text: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def _short_name(name: str) -> str:
    return re.sub(r"(?:\s+(?:inc|incorporated|corp|corporation|co|company|plc|ltd|limited))+$",
                  "", name)


def _cik(value) -> str:
    digits = str(value)
    if not re.fullmatch(r"[0-9]{1,10}", digits) or int(digits) == 0:
        raise EdgarError("EDGAR requires a valid numeric company CIK.")
    return digits.zfill(10)


def resolve_company(query: str) -> dict:
    """Match ticker, CIK, official name, or unambiguous partial name."""
    if not isinstance(query, str) or not _name(query):
        raise EdgarError("Enter a company name or ticker.")
    query = query.strip()
    entries, source = _cached_json("company_tickers.json", TICKERS_URL, TICKER_TTL)
    named = _name(query)
    symbol = query.upper().replace(".", "-")
    # Give an exact ticker priority over every type of name match.
    candidates: dict[int, list[dict]] = {}
    for item in entries.values():
        try:
            ticker, title, cik = item["ticker"], item["title"], _cik(item["cik_str"])
            if not isinstance(title, str) or not isinstance(ticker, str):
                continue
        except (KeyError, TypeError, EdgarError):
            continue
        title_norm = _name(title)
        if ticker.upper().replace(".", "-") == symbol:
            score = 0
        elif cik == query.zfill(10) or title_norm == named:
            score = 1
        elif _short_name(title_norm) == _short_name(named):
            score = 2
        elif f" {named} " in f" {title_norm} ":
            score = 3
        else:
            continue
        candidates.setdefault(score, []).append({"ticker": ticker, "name": title, "cik": cik,
                                                 "metadata_source": source})
    if not candidates:
        raise CompanyMatchError(f"No SEC-listed company matched {query!r}. Try its official name or stored CIK.")
    matches = candidates[min(candidates)]
    if len({record["cik"] for record in matches}) > 1:
        choices = ", ".join(f"{rec['ticker']} ({rec['name']})" for rec in matches[:5])
        raise CompanyMatchError(f"Several companies matched {query!r}. Choose a ticker: {choices}.")
    # SEC sometimes lists multiple share classes for the same company.
    return matches[0]


def _records(columns: dict, company: dict, source: str, bundled: dict) -> list[dict]:
    required = ("form", "accessionNumber", "reportDate", "filingDate", "primaryDocument")
    if not isinstance(columns, dict) or not all(isinstance(columns.get(k), list) for k in required):
        raise EdgarError("EDGAR submissions are missing the expected filing columns.")
    if len({len(columns[k]) for k in required}) != 1:
        raise EdgarError("EDGAR submissions contained inconsistent filing columns.")
    cik = _cik(company["cik"])
    rows = []
    for form, accession, period, filed, doc in zip(*(columns[k] for k in required)):
        if form != "10-K":
            continue
        if not (isinstance(accession, str) and re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", accession)
                and isinstance(doc, str) and re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", doc)):
            continue
        if not all(isinstance(d, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", d)
                   for d in (period, filed)):
            continue
        base = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}"
        legacy = bundled.get((cik, accession), {})
        # Accession-based IDs survive ticker changes and multiple filings in one fiscal year.
        fid = legacy.get("filing_id", f"CIK{cik}_{accession}")
        rows.append({
            "filing_id": fid, "ticker": company["ticker"], "cik": cik, "name": company["name"],
            "company": company["name"], "form": form, "fiscal_period_end": period,
            "fiscal_year": legacy.get("fiscal_year", f"FY{period[:4]}"), "filing_date": filed,
            "accession_number": accession, "source_url": f"{base}/{doc}",
            "index_url": f"{base}/{accession}-index.htm", "raw_path": f"data/raw/{fid}.htm",
            "metadata_source": source,
        })
    return rows


def validate_period(period_start, period_end):
    for value in (period_start, period_end):
        if value is not None:
            if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                raise ValueError("Use YYYY-MM-DD for fiscal period bounds.")
            date.fromisoformat(value)
    if period_start and period_end and period_start > period_end:
        raise ValueError("The start of the fiscal period range must precede its end.")


def in_period(record, period_start, period_end):
    end = record["fiscal_period_end"]
    return (not period_start or period_start <= end) and (not period_end or end <= period_end)


def list_filings(company: dict, count: int = 2, refresh: bool = False, *,
                 period_start: str | None = None, period_end: str | None = None) -> list[dict]:
    """Newest available original 10-Ks, consulting SEC history files when needed."""
    if type(count) is not int or count < 1:
        raise EdgarError("Filing count must be a positive integer.")
    validate_period(period_start, period_end)
    cik = _cik(company["cik"])
    filename = f"CIK{cik}.json"
    payload, source = _cached_json(filename, SUBMISSIONS_URL + filename, SUBMISSION_TTL, refresh)
    filings = payload.get("filings")
    if not isinstance(filings, dict):
        raise EdgarError("EDGAR returned no submissions history for this CIK.")
    bundled = {(r["cik"], r["accession_number"]): r for r in ingest.filing_records()}
    recent = _records(filings.get("recent"), company, source, bundled)
    by_accession = {r["accession_number"]: r for r in recent if in_period(r, period_start, period_end)}
    histories = filings.get("files", [])
    if not isinstance(histories, list) or not all(isinstance(f, dict) for f in histories):
        raise EdgarError("EDGAR returned an invalid submissions history list.")
    for archive in sorted(histories, key=lambda f: f.get("filingTo", ""), reverse=True):
        if len(by_accession) >= count:
            break
        # A filing published before the requested fiscal period cannot cover it.
        if period_start and archive.get("filingTo") and archive["filingTo"] < period_start:
            continue
        filename = archive.get("name", "")
        if not re.fullmatch(rf"CIK{cik}-submissions-[0-9]+\.json", filename):
            raise EdgarError("EDGAR returned an invalid submissions history filename.")
        payload, source = _cached_json(filename, SUBMISSIONS_URL + filename, TICKER_TTL, refresh)
        for record in _records(payload, company, source, bundled):
            if in_period(record, period_start, period_end):
                by_accession.setdefault(record["accession_number"], record)
    return sorted(by_accession.values(), key=lambda r: (r["filing_date"], r["accession_number"]),
                  reverse=True)[:count]


def download_filing(filing: dict) -> bytes:
    """Download one EDGAR primary document for extraction."""
    url = filing.get("source_url", "")
    if not isinstance(url, str) or not _archive_url.fullmatch(url) or url.rsplit("/", 1)[1] in (".", ".."):
        raise EdgarError("Expected the primary document URL of a filing in the SEC archive.")
    content = _get(url).content
    start = content[:8192].lower()
    if not content.strip() or any(marker in start for marker in
                                  (b"undeclared automated tool", b"request rate threshold exceeded")):
        raise EdgarError("EDGAR returned an empty document or a request-limit page.")
    return content
