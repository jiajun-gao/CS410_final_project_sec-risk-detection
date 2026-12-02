"""EDGAR lookup, metadata cache and primary document tests, all offline."""
import json
import os
import time

import pytest
import requests

from riskdiff import edgar_live as edgar


MSFT = {"ticker": "MSFT", "name": "MICROSOFT CORP", "cik": "0000789019"}
DIRECTORY = {
    "0": {"ticker": "MSFT", "title": "MICROSOFT CORP", "cik_str": 789019},
    "1": {"ticker": "AMD", "title": "ADVANCED MICRO DEVICES INC", "cik_str": 2488},
    "2": {"ticker": "AMAT", "title": "APPLIED MATERIALS INC", "cik_str": 6951},
    "3": {"ticker": "TEST", "title": "ADVANCED EXAMPLE INC", "cik_str": 123},
}


@pytest.fixture
def http(monkeypatch, tmp_path):
    calls, responses = [], {}
    monkeypatch.setattr(edgar.config, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(edgar, "_REQUEST_INTERVAL", 0)
    monkeypatch.setenv("SEC_USER_AGENT", "Example Research contact@example.org")

    def get(url, **kwargs):
        assert kwargs["headers"]["User-Agent"] == "Example Research contact@example.org"
        assert kwargs["allow_redirects"] is False
        calls.append(url)
        response = requests.Response()
        body = responses[url]
        response.status_code = 200
        if isinstance(body, int):
            response.status_code = body
            body = b""
        response._content = body if isinstance(body, bytes) else json.dumps(body).encode()
        return response

    monkeypatch.setattr(edgar.requests, "get", get)
    return calls, responses


def test_resolve_name_ticker_and_cache(http, tmp_path):
    calls, responses = http
    responses[edgar.TICKERS_URL] = DIRECTORY
    assert edgar.resolve_company(" Microsoft ") == {**MSFT, "metadata_source": "EDGAR"}
    assert edgar.resolve_company("msft") == {**MSFT, "metadata_source": "local EDGAR metadata cache"}
    assert edgar.resolve_company("Advanced Micro Devices")["ticker"] == "AMD"
    assert calls == [edgar.TICKERS_URL]
    with pytest.raises(edgar.EdgarError, match="Choose a ticker"):
        edgar.resolve_company("advanced")
    with pytest.raises(edgar.EdgarError, match="No SEC-listed"):
        edgar.resolve_company("unknown")
    stale = time.time() - edgar.TICKER_TTL - 1
    os.utime(tmp_path / "edgar" / "company_tickers.json", (stale, stale))
    assert edgar.resolve_company("MSFT")["metadata_source"] == "EDGAR"
    assert len(calls) == 2


def annual(form, accession, period, filed, primary):
    return dict(form=form, accessionNumber=accession, reportDate=period,
                filingDate=filed, primaryDocument=primary)


def columns(*rows):
    return {key: [r[key] for r in rows] for key in rows[0]}


def test_submissions_history_and_download(http):
    calls, responses = http
    latest = annual("10-K", "0000789019-25-000001", "2025-06-30", "2025-07-30", "msft.htm")
    amended = annual("10-K/A", "0000789019-25-000002", "2025-06-30", "2025-07-31", "amend.htm")
    previous = annual("10-K", "0000789019-24-000003", "2024-06-30", "2024-07-30", "older.htm")
    primary = edgar.SUBMISSIONS_URL + "CIK0000789019.json"
    archive = "CIK0000789019-submissions-001.json"
    responses[primary] = {"filings": {"recent": columns(amended, latest), "files": [{"name": archive}]}}
    responses[edgar.SUBMISSIONS_URL + archive] = columns(latest, previous)
    rows = edgar.list_filings(MSFT)
    assert [r["filing_date"] for r in rows] == ["2025-07-30", "2024-07-30"]
    row = rows[0]
    assert row["filing_id"] != rows[1]["filing_id"]
    assert row["fiscal_period_end"] == "2025-06-30"
    assert row["source_url"] == "https://www.sec.gov/Archives/edgar/data/789019/000078901925000001/msft.htm"
    assert row["index_url"].endswith("/0000789019-25-000001-index.htm")
    assert all(r["metadata_source"] == "local EDGAR metadata cache" for r in edgar.list_filings(MSFT))
    assert calls == [primary, edgar.SUBMISSIONS_URL + archive]
    assert edgar.list_filings(MSFT, count=1, refresh=True)[0]["metadata_source"] == "EDGAR"
    assert calls[-1] == primary
    responses[row["source_url"]] = b"<html><body>Example annual report</body></html>"
    assert edgar.download_filing(row) == responses[row["source_url"]]


def test_bundled_accession_keeps_existing_filing_id(http):
    _, responses = http
    rec = annual("10-K", "0000050863-25-000009", "2024-12-28", "2025-01-31", "intc.htm")
    responses[edgar.SUBMISSIONS_URL + "CIK0000050863.json"] = {"filings": {"recent": columns(rec)}}
    company = {"ticker": "INTC", "cik": "0000050863", "name": "Intel Corporation"}
    assert edgar.list_filings(company)[0]["filing_id"] == "INTC_FY2024"


def test_requested_period_in_history_even_when_recent_has_enough_filings(http):
    calls, responses = http
    recent = annual("10-K", "0000789019-25-000010", "2025-06-30", "2025-07-30", "recent.htm")
    older = annual("10-K", "0000789019-23-000004", "2023-06-30", "2023-07-30", "previous.htm")
    archive = "CIK0000789019-submissions-003.json"
    primary = edgar.SUBMISSIONS_URL + "CIK0000789019.json"
    responses[primary] = {"filings": {"recent": columns(recent), "files": [{"name": archive}]}}
    responses[edgar.SUBMISSIONS_URL + archive] = columns(older)
    selected = edgar.list_filings(MSFT, 1, period_start="2023-01-01", period_end="2023-12-31")
    assert [row["fiscal_period_end"] for row in selected] == ["2023-06-30"]
    assert calls == [primary, edgar.SUBMISSIONS_URL + archive]


def test_live_configuration_and_provider_errors(http, monkeypatch):
    calls, responses = http
    responses[edgar.TICKERS_URL] = 429
    with pytest.raises(edgar.EdgarError, match="HTTP 429"):
        edgar.resolve_company("MSFT")
    monkeypatch.delenv("SEC_USER_AGENT")
    with pytest.raises(edgar.EdgarError, match="SEC_USER_AGENT"):
        edgar.resolve_company("MSFT")
    assert calls == [edgar.TICKERS_URL]
    with pytest.raises(edgar.EdgarError, match="SEC archive"):
        edgar.download_filing({"source_url": "https://example.com/report.htm"})


def test_malformed_submissions(http):
    _, responses = http
    rec = annual("10-K", "0000789019-25-000001", "2025-06-30", "2025-07-30", "msft.htm")
    malformed = columns(rec)
    malformed["reportDate"] = []
    responses[edgar.SUBMISSIONS_URL + "CIK0000789019.json"] = {"filings": {"recent": malformed}}
    with pytest.raises(edgar.EdgarError, match="inconsistent filing columns"):
        edgar.list_filings(MSFT)
