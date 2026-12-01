"""Ingestion and metadata: download 10-K primary documents from SEC EDGAR
and maintain the data-source manifest (data/manifest.json)."""
from __future__ import annotations

import hashlib
import json
import time
import re
from datetime import datetime, timezone

import requests

from . import config
from .io_utils import write_json


def filing_id(ticker: str, fiscal_year: str) -> str:
    return f"{ticker}_{fiscal_year}"


def filing_records() -> list[dict]:
    """Six original pinned filings plus the discovered corpus in the manifest."""
    records = []
    for ticker, fy, period_end, filed, accession, doc in config.FILINGS:
        company = config.COMPANIES[ticker]
        cik_int = str(int(company["cik"]))
        acc_nodash = accession.replace("-", "")
        base = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}"
        records.append({
            "filing_id": filing_id(ticker, fy),
            "ticker": ticker,
            "company": company["name"],
            "cik": company["cik"],
            "form": "10-K",
            "fiscal_year": fy,
            "fiscal_period_end": period_end,
            "filing_date": filed,
            "accession_number": accession,
            "source_url": f"{base}/{doc}",
            "index_url": f"{base}/{accession}-index.htm",
            "raw_path": f"data/raw/{filing_id(ticker, fy)}.htm",
        })
    # Keep the original six pinned records; extend the corpus using the manifest.
    known = {r['filing_id'] for r in records}
    for rec in load_manifest().get('filings', []):
        if rec['filing_id'] not in known and rec['ticker'] in config.COMPANIES:
            records.append(rec)
            known.add(rec['filing_id'])
    return records


def load_manifest() -> dict:
    if config.MANIFEST_PATH.exists():
        return json.loads(config.MANIFEST_PATH.read_text(encoding="utf-8"))
    return {"filings": []}


def save_manifest(manifest: dict) -> None:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    write_json(config.MANIFEST_PATH, manifest)


def _request(url: str):
    """Identified SEC requests with bounded retry; never bypass a 403."""
    if not re.search(r'[^\s@]+@[^\s@]+\.[^\s@]+', config.SEC_USER_AGENT):
        raise ValueError('Set SEC_USER_AGENT to a project name and a real contact email before downloading.')
    for attempt in range(3):
        time.sleep(0.55)
        response = requests.get(url, headers={'User-Agent': config.SEC_USER_AGENT}, timeout=(10, 60))
        if response.status_code in (429, 500, 502, 503, 504) and attempt < 2:
            time.sleep(2 ** (attempt + 1))
            continue
        response.raise_for_status()
        return response
    raise RuntimeError('SEC request failed.')


def discover_additional_filings(as_of: str = '2026-11-28') -> list[dict]:
    """Discover two annual reports for each company absent from the pinned six.

    Both report date and filing date must be on/before the explicit as-of date.
    Existing company pairs are preserved, so a rerun does not silently change data.
    """
    from datetime import date
    date.fromisoformat(as_of)
    manifest = load_manifest()
    existing = {r['filing_id']: r for r in filing_records()}
    added = []
    for ticker, company in config.COMPANIES.items():
        if sum(r['ticker'] == ticker for r in existing.values()) >= 2:
            continue
        index = _request(f"https://data.sec.gov/submissions/CIK{company['cik']}.json").json()
        eligible = []

        def collect(block):
            for i, form in enumerate(block.get('form', [])):
                period, filed = block['reportDate'][i], block['filingDate'][i]
                if form == '10-K' and period and period <= as_of and filed <= as_of:
                    eligible.append((period, filed, block['accessionNumber'][i], block['primaryDocument'][i]))

        collect(index['filings']['recent'])
        for older in index['filings'].get('files', []):
            if len({r[0] for r in eligible}) >= 2:
                break
            if not re.fullmatch(r'CIK\d+-submissions-\d+\.json', older['name']):
                raise ValueError('Unexpected historical submissions filename.')
            collect(_request('https://data.sec.gov/submissions/' + older['name']).json())
        unique = {}
        for row in sorted(eligible, key=lambda r: r[1]):
            unique.setdefault(row[0], row)
        selected = sorted(unique.values(), reverse=True)[:2]
        if len(selected) != 2:
            raise ValueError(f'Two eligible annual reports were not found for {ticker}.')
        for period, filed, accession, document in reversed(selected):
            from urllib.parse import quote
            base = f"https://www.sec.gov/Archives/edgar/data/{int(company['cik'])}/{accession.replace('-', '')}"
            fid = f'{ticker}_FY{period[:4]}'
            if fid in existing:
                raise ValueError(f'Ambiguous fiscal-year ID {fid}; inspect the company calendar.')
            rec = {'filing_id': fid, 'ticker': ticker, 'company': company['name'], 'cik': company['cik'],
                   'form': '10-K', 'fiscal_year': 'FY'+period[:4], 'fiscal_period_end': period,
                   'filing_date': filed, 'accession_number': accession,
                   'source_url': base+'/'+quote(document, safe=''), 'index_url': base+'/'+accession+'-index.htm',
                   'raw_path': f'data/raw/{fid}.htm', 'discovery_as_of': as_of}
            existing[fid] = rec
            added.append(rec)
        manifest['filings'] = list(existing.values())
        save_manifest(manifest)
    return added


def update_manifest_entry(fid: str, **fields) -> None:
    manifest = load_manifest()
    for rec in manifest["filings"]:
        if rec["filing_id"] == fid:
            rec.update(fields)
    save_manifest(manifest)


def fetch_all(force: bool = False, log=print) -> dict:
    """Download every in-scope filing not already on disk. Returns the manifest."""
    config.RAW_DIR.mkdir(parents=True, exist_ok=True)
    previous = {r["filing_id"]: r for r in load_manifest().get("filings", [])}
    out = []
    for rec in filing_records():
        rec = {**previous.get(rec["filing_id"], {}), **rec}
        path = config.ROOT / rec["raw_path"]
        if force or not path.exists():
            log(f"Downloading {rec['filing_id']} from {rec['source_url']}")
            resp = _request(rec['source_url'])
            if b"Undeclared Automated Tool" in resp.content[:5000] or len(resp.content) < 100_000:
                raise RuntimeError(
                    "SEC.gov did not return the filing (it asks automated tools to declare a "
                    "contact). Set the SEC_USER_AGENT environment variable to "
                    "'Your Name your@email' and retry, or save the page from a browser to "
                    f"{rec['raw_path']}.")
            path.write_bytes(resp.content)
            rec["retrieved_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            time.sleep(0.5)  # stay well under SEC's 10 requests/second limit
        else:
            log(f"Already present: {rec['filing_id']}")
        data = path.read_bytes()
        rec["raw_bytes"] = len(data)
        rec["raw_sha256"] = hashlib.sha256(data).hexdigest()
        out.append(rec)
    manifest = {
        "description": "Data-source manifest for the ten-company annual Risk Factors corpus. "
                       "Source: SEC EDGAR (public). Fiscal period end and filing "
                       "date are recorded separately.",
        "filings": out,
    }
    save_manifest(manifest)
    return manifest
