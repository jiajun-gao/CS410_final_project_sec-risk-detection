"""The agent follows actual tool-call messages while network providers are mocked."""
import json
from unittest.mock import Mock

import openai
import pytest
from openai.types.chat import ChatCompletionMessage
from sqlalchemy import create_engine

from riskdiff import agent, changes, edgar_live, export, market
from riskdiff.db import Repository
from riskdiff.research import Research


def reply(content=None, name=None, **arguments):
    calls = None if name is None else [{"id": "call_" + name, "type": "function",
                                        "function": {"name": name, "arguments": json.dumps(arguments)}}]
    message = ChatCompletionMessage(role="assistant", content=content, tool_calls=calls)
    return Mock(choices=[Mock(message=message)])


@pytest.fixture
def repo():
    return Repository(create_engine("sqlite://"))


def test_live_tools_extract_store_compare_cite_and_reuse(monkeypatch, repo):
    company = {"cik": "0000000001", "ticker": "EX", "name": "Example Industries"}
    filings = [
        {"cik": company["cik"], "company": company["name"], "ticker": "EX", "form": "10-K",
         "fiscal_year": f"FY{year}", "filing_id": str(year), "filing_date": f"{year}-11-01",
         "fiscal_period_end": f"{year}-09-30", "source_url": f"https://example.invalid/{year}",
         "index_url": f"https://example.invalid/{year}/index", "accession_number": str(year),
         "metadata_source": "EDGAR"} for year in (2025, 2024)]
    def document(rec):
        paragraph = ("Severe storms can disrupt transportation across our supply chain." if rec["filing_id"] == "2024"
                     else "New tariffs could increase import costs and slow shipments.")
        return f"<html><body><div>Item 1A. Risk Factors</div><div>{paragraph * 30}</div><div>Item 1B. Unresolved Staff Comments</div></body></html>".encode()

    monkeypatch.setattr(edgar_live, "resolve_company", lambda _: company)
    monkeypatch.setattr(edgar_live, "list_filings", lambda *args, **kwargs: filings)
    download = Mock(side_effect=document)
    monkeypatch.setattr(edgar_live, "download_filing", download)
    monkeypatch.setattr(market, "get_stock_price", lambda **kwargs: {
        "ticker": "EX", "source": "test quote", "price": 10, "history": [], "cache": "live"})
    client = Mock()
    client.chat.completions.create.side_effect = [
        reply(name="resolve_company", query="Example Industries"), reply(name="fetch_company_10k_filings", ticker="EX"),
        reply(name="compare_risk_factors", ticker="EX", old_filing_id="2024", new_filing_id="2025", method="tfidf"),
        reply(name="get_stock_price", ticker="EX"), reply("Disclosure findings and separate market quote.")]
    answer = agent.run_agent("Analyze Example and show its price", repo, client=client, model="mock")
    assert [e["tool"] for e in answer["trace"]] == [
        "resolve_company", "fetch_company_10k_filings", "compare_risk_factors", "get_stock_price"]
    assert all("error" not in t for t in answer["trace"]), answer["trace"]
    assert answer["warnings"] and repo.counts()["agent_logs"] == 1
    added = next(r["new"] for r in answer["evidence"] if r["label"] == changes.ADDITION)
    assert added["paragraph_id"] == "2025_p0000"
    assert (added["filing_date"], added["source_url"]) == ("2025-11-01", filings[0]["source_url"])
    research = Research(repo)
    again = research.compare_risk_factors("EX", method="tfidf")
    assert download.call_count == 2 and again["source"] == "sqlite"
    assert all(f["document_source"] == "sqlite" for f in again["filing_sources"])
    hits = research.search_stored_changes("EX", changes.ADDITION, "tariffs")
    assert hits["changes"][0]["new"]["paragraph_id"] == added["paragraph_id"]
    assert any(w.startswith("2024:") for w in hits["warnings"])
    assert any(w.startswith("2025:") for w in hits["warnings"])
    assert answer["quotes"][0]["price"] == 10

    def unavailable(*args, **kwargs):
        raise edgar_live.EdgarError("SEC request unavailable")
    monkeypatch.setattr(edgar_live, "list_filings", unavailable)
    offline = research.fetch_company_10k_filings("EX")
    assert offline["warnings"] and all(f["document_source"] == "sqlite" for f in offline["filings"])
    saved = repo.filing("2025")
    monkeypatch.setattr(edgar_live, "download_filing", lambda _: b"<html><p>Missing section.</p></html>")
    with pytest.raises(edgar_live.EdgarError, match="previous extraction"):
        research.refresh(saved)
    assert repo.filing("2025") == saved and repo.counts()["comparisons"] == 1


def test_dispatch_rejects_undeclared_tools_and_arguments(repo):
    for name, args in [("execute_sql", {}), ("get_stock_price", {"ticker": "A", "url": "arbitrary"}),
                       ("fetch_company_10k_filings", {"ticker": "A", "count": 100}),
                       ("compare_risk_factors", {"ticker": "A", "threshold": -1})]:
        with pytest.raises(ValueError):
            agent.dispatch(name, args, Research(repo))


def test_agent_records_tool_failure_and_handles_missing_credentials(repo, monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    with pytest.raises(ValueError, match="LLM_API_KEY"):
        agent.run_agent("Hello", repo)
    client = Mock()
    client.chat.completions.create.side_effect = [
        reply(name="execute_sql", query="unused"), reply("The requested tool is unavailable.")]
    answer = agent.run_agent("Try a tool", repo, model="mock", client=client)
    assert answer["trace"][0]["error"] == "Unknown research tool."
    assert repo.counts()["agent_logs"] == 1


def test_agent_provider_failure_omits_secret_details(repo):
    client = Mock()
    client.chat.completions.create.side_effect = openai.OpenAIError("private configuration detail")
    answer = agent.run_agent("Query", repo, model="mock", client=client)
    assert "OpenAI" in answer["response"] and "private configuration" not in answer["response"]


def test_sampler_visits_each_available_pair_and_label_before_repeating():
    data = {pair: [{"label": label, "company": pair, "new_text": "one two three four five six seven eight",
                    "old_text": ""} for label in changes.LABELS for _ in range(3)]
            for pair in ("A", "B", "C")}
    selected = export.sample_candidates(data, 18)
    assert len({(r["company"], r["label"]) for r in selected}) == 18
