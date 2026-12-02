"""Exercise the same sync, search and read entry points used by the agent."""
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from riskdiff import api, db, edgar_live
from riskdiff.db import Repository
from riskdiff.research import Research


def test_cold_then_warm_full_text_research_without_item_1a(tmp_path, monkeypatch):
    repo = Repository(create_engine(f"sqlite:///{(tmp_path / 'research.db').as_posix()}"))
    company = {"ticker": "EX", "cik": "0000000111", "name": "Example"}
    filing = dict(filing_id="example-2025", cik=company["cik"], company=company["name"], ticker="EX",
                  accession_number="0000000111-25-000011", fiscal_period_end="2025-06-30", fiscal_year="FY2025",
                  filing_date="2025-08-05", source_url="https://www.sec.gov/example.htm",
                  index_url="https://www.sec.gov/example-index.htm", form="10-K", metadata_source="EDGAR")
    raw = (b"<html><body><p>Item 7. Management's Discussion and Analysis</p>"
           b"<p>Gross margin improved through lower freight costs.</p></body></html>")
    other = {"ticker": "OTHER", "cik": "0000000222", "name": "Other issuer"}
    monkeypatch.setattr(edgar_live, "resolve_company", lambda name: company if name == "EX" else other)
    listing = Mock(return_value=[filing])
    download = Mock(return_value=raw)
    monkeypatch.setattr(edgar_live, "list_filings", listing)
    monkeypatch.setattr(edgar_live, "download_filing", download)
    with TestClient(api.create_app(lambda: repo)) as client:
        path = "/api/research/filings/sync"
        first = client.post(path, json={"ticker": "EX"}).raise_for_status().json()
        assert first["edgar_checked_at"] and first["filings"][0]["document_status"] == "indexed"
        assert first["filings"][0]["n_paragraphs"] == 0
        listing.assert_called_once_with(company, 1, True, period_start=None, period_end=None)
        params = {"ticker": "EX", "filing_ids": ["example-2025"], "query": "gross margin"}
        search = client.post("/api/research/passages/search", json=params).raise_for_status().json()
        passage = search["passages"][0]
        assert "lower freight costs" in passage["text"] and passage["section"].startswith("Item 7")
        proof = client.get(f"/api/research/filings/example-2025/passages/{passage['passage_id']}",
                           params={"ticker": "EX"}).raise_for_status().json()["passages"]
        assert proof == [passage] and passage["source_url"] == filing["source_url"]
        assert client.post("/api/research/passages/search", json={**params, "ticker": "OTHER"}).status_code == 422

        # A cached submissions index can reference a freshly downloaded history
        # shard. Its source is not the timestamp of an issuer-level refresh.
        cached = client.post(path, json={"ticker": "EX", "refresh": False}).raise_for_status().json()
        assert cached["edgar_checked_at"] is None
        with repo.engine.begin() as conn:
            conn.execute(db.filing_documents.update().values(index_version=0))
        proof = client.get(f"/api/research/filings/example-2025/passages/{passage['passage_id']}",
                           params={"ticker": "EX"}).raise_for_status().json()["passages"]
        assert proof == [passage]

        listing.side_effect = edgar_live.EdgarError("Simulated outage")
        second = client.post(path, json={"ticker": "EX"}).raise_for_status().json()
        assert second["edgar_checked_at"] is None and second["warnings"]
        assert second["filings"][0]["document_source"] == "sqlite"
        no_match = client.post(path, json={"ticker": "EX", "period_end": "2024-12-31"}).raise_for_status().json()
        assert not no_match["filings"] and no_match["warnings"]
        assert client.post(path, json={"ticker": "EX", "period_end": "2024-13-01"}).status_code == 422
        download.assert_called_once_with(filing)


def test_stored_research_uses_cik_when_multiple_issuers_reuse_a_ticker(monkeypatch):
    repo = Repository(create_engine("sqlite://"))
    research = Research(repo)
    issuers = [dict(cik="0000000011", name="Former issuer", ticker="SHARED"),
               dict(cik="0000000022", name="Current issuer", ticker="SHARED")]
    raw = b"<body><p>Item 7. Management Discussion</p><p>Shipping volume increased.</p></body>"
    for issuer, year in zip(issuers, (2023, 2025)):
        cik = issuer["cik"]
        rec = dict(filing_id=f"annual-{cik}", form="10-K", fiscal_year=f"FY{year}",
                   fiscal_period_end=f"{year}-09-30", filing_date=f"{year}-11-01",
                   accession_number=f"{cik}-{year % 100}-000001",
                   index_url="https://example.org/index.htm", source_url="https://example.org/annual.htm")
        research.store_document(issuer, rec, raw)

    unavailable = Mock(side_effect=edgar_live.EdgarError("offline"))
    monkeypatch.setattr(edgar_live, "list_filings", unavailable)
    monkeypatch.setattr(edgar_live, "resolve_company", unavailable)
    for query in ("11", "0000000011", "Former issuer"):
        assert research.sync_filings(query)["filings"][0]["cik"] == issuers[0]["cik"]
        assert research.fetch_company_10k_filings(query)["filings"][0]["cik"] == issuers[0]["cik"]
    with pytest.raises(ValueError, match="Specify a CIK"):
        research.sync_filings("SHARED")
    with pytest.raises(ValueError, match="Two annual"):
        research.compare_risk_factors("11")

    monkeypatch.setattr(edgar_live, "resolve_company", lambda _: issuers[1])
    assert research.sync_filings("SHARED")["filings"][0]["cik"] == issuers[1]["cik"]
    monkeypatch.setattr(edgar_live, "resolve_company", Mock(side_effect=edgar_live.CompanyMatchError("No match")))
    with pytest.raises(edgar_live.CompanyMatchError):
        research.sync_filings("Former issuer")
    old, new = [f"annual-{issuer['cik']}" for issuer in issuers]
    with pytest.raises(ValueError, match="Specify a CIK"):
        research.search_stored_changes("SHARED")
    with pytest.raises(ValueError, match="Specify a CIK"):
        research.compare_risk_factors("SHARED", old, new)
    with pytest.raises(ValueError, match="both belong"):
        research.compare_risk_factors("Former issuer", old, new)
