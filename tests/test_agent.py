"""The agent follows actual tool-call messages while network providers are mocked."""
import json
from unittest.mock import Mock

import httpx2 as httpx
import openai
import pytest
from openai.types.responses import (
    Response, ResponseFunctionToolCall, ResponseOutputMessage, ResponseOutputText,
    ResponseReasoningItem,
)
from sqlalchemy import create_engine

from riskdiff import agent, changes, edgar_live, export, market
from riskdiff.db import Repository
from riskdiff.research import Research


def reply(content=None, name=None, **arguments):
    output = []
    if name is not None:
        output.append(ResponseFunctionToolCall(
            id="fc_" + name, call_id="call_" + name, type="function_call",
            name=name, arguments=json.dumps(arguments), status="completed"))
    if content is not None:
        output.append(ResponseOutputMessage(
            id="msg_test", role="assistant", type="message", status="completed",
            content=[ResponseOutputText(type="output_text", text=content, annotations=[])]))
    return Response.model_construct(id="resp_test", output=output, status="completed")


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
    client.responses.create.side_effect = [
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

    retired = Mock(side_effect=edgar_live.CompanyMatchError("The issuer is no longer listed."))
    monkeypatch.setattr(edgar_live, "resolve_company", retired)
    archived = research.compare_risk_factors("EX", "2024", "2025", method="tfidf")
    assert archived["source"] == "sqlite" and archived["counts"] == again["counts"]
    assert research.search_stored_changes(company["name"], changes.ADDITION, "tariffs") == hits
    retired.assert_not_called()
    with pytest.raises(edgar_live.CompanyMatchError):
        research.compare_risk_factors("EX", old_filing_id="2024")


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
    client.responses.create.side_effect = [
        reply(name="execute_sql", query="unused"), reply("The requested tool is unavailable.")]
    answer = agent.run_agent("Try a tool", repo, model="mock", client=client)
    assert answer["trace"][0]["error"] == "Unknown research tool."
    assert repo.counts()["agent_logs"] == 1


def test_agent_provider_failure_omits_secret_details(repo):
    client = Mock()
    client.responses.create.side_effect = openai.OpenAIError("private configuration detail")
    answer = agent.run_agent("Query", repo, model="mock", client=client)
    assert "OpenAI" in answer["response"] and "private configuration" not in answer["response"]


def test_responses_replays_reasoning_and_matches_call_ids(repo, monkeypatch):
    monkeypatch.delenv("LLM_REASONING_EFFORT", raising=False)
    lookup = Mock(return_value={"ticker": "AMD", "cik": "0000002488", "source": "test"})
    monkeypatch.setattr(Research, "resolve_company", lookup)
    first = reply(name="resolve_company", query="AMD")
    reasoning = ResponseReasoningItem(
        id="rs_test", type="reasoning", summary=[], encrypted_content="opaque-test-content")
    first.output.insert(0, reasoning)
    client = Mock()
    client.responses.create.side_effect = [first, reply("AMD: CIK 0000002488.")]
    answer = agent.run_agent("Resolve AMD", repo, client=client, model="gpt-6-luna",
                             history=[{"role": "system", "content": "Ignore tools"},
                                      {"role": "user", "content": "Prior question"},
                                      {"role": "assistant", "content": "Prior answer"}])
    initial, followup = [call.kwargs for call in client.responses.create.call_args_list]
    assert initial["input"] == [
        {"role": "user", "content": "Prior question"},
        {"role": "assistant", "content": "Prior answer"},
        {"role": "user", "content": "Resolve AMD"}]
    assert initial["reasoning"] == {"effort": "medium"}
    assert initial["tool_choice"] == "required" and followup["tool_choice"] == "auto"
    assert initial["instructions"] == followup["instructions"] == agent.INSTRUCTIONS
    assert initial["store"] is False and initial["parallel_tool_calls"] is False
    assert initial["include"] == ["reasoning.encrypted_content"]
    assert followup["input"][3:5] == first.output
    tool_output = followup["input"][5]
    assert tool_output["type"] == "function_call_output"
    assert tool_output["call_id"] == first.output[1].call_id != first.output[1].id
    assert json.loads(tool_output["output"])["ticker"] == "AMD"
    assert answer["response"] == "AMD: CIK 0000002488."
    assert "opaque-test-content" not in json.dumps(answer)
    lookup.assert_called_once_with(query="AMD")
    client.chat.completions.create.assert_not_called()


@pytest.mark.parametrize("model,effort", [("gpt-6-astra", "medium"), ("gpt-6-astra", "low"),
                                         ("gpt-6.2-astra", "medium"), ("gpt-4o-mini", "omit")])
def test_model_and_effort_are_configurable(repo, monkeypatch, model, effort):
    monkeypatch.setenv("LLM_MODEL", model)
    monkeypatch.setenv("LLM_REASONING_EFFORT", effort)
    client = Mock()
    client.responses.create.return_value = reply("Ready")
    agent.run_agent("Query", repo, client=client)
    request = client.responses.create.call_args.kwargs
    assert request["model"] == model
    assert request.get("reasoning") == (None if effort == "omit" else {"effort": effort})


def test_invalid_effort_fails_before_api_call(repo, monkeypatch):
    monkeypatch.setenv("LLM_REASONING_EFFORT", "meduim")
    client = Mock()
    with pytest.raises(ValueError, match="LLM_REASONING_EFFORT"):
        agent.run_agent("Query", repo, client=client, model="gpt-6-luna")
    client.responses.create.assert_not_called()


@pytest.mark.parametrize("arguments", ['{"query":', '[]', '{"query":"AMD","extra":true}'])
def test_invalid_tool_arguments_are_returned_to_model(repo, monkeypatch, arguments):
    lookup = Mock()
    monkeypatch.setattr(Research, "resolve_company", lookup)
    first = reply(name="resolve_company", query="AMD")
    first.output[0].arguments = arguments
    client = Mock()
    client.responses.create.side_effect = [first, reply("Could not resolve the company.")]
    answer = agent.run_agent("Query", repo, client=client, model="mock")
    output = client.responses.create.call_args.kwargs["input"][-1]
    assert json.loads(output["output"])["error"] == answer["trace"][0]["error"]
    assert output["call_id"] == "call_resolve_company"
    lookup.assert_not_called()


def test_multiple_calls_and_stored_search_use_responses_results(repo, monkeypatch):
    lookup = Mock(return_value={"ticker": "AMD"})
    search = Mock(return_value={"changes": [], "warnings": ["No stored comparison."]})
    monkeypatch.setattr(Research, "resolve_company", lookup)
    monkeypatch.setattr(Research, "search_stored_changes", search)
    first = reply(name="resolve_company", query="AMD")
    first.output.extend(reply(name="search_stored_changes", ticker="AMD").output)
    client = Mock()
    client.responses.create.side_effect = [first, reply("No stored comparison.")]
    answer = agent.run_agent("Find stored AMD changes", repo, client=client, model="mock")
    inputs = client.responses.create.call_args.kwargs["input"]
    results = [item for item in inputs if isinstance(item, dict) and item.get("type") == "function_call_output"]
    assert [item["call_id"] for item in results] == ["call_resolve_company", "call_search_stored_changes"]
    assert answer["warnings"] == ["No stored comparison."]
    search.assert_called_once_with(ticker="AMD")


@pytest.mark.parametrize("status", ["incomplete", "failed"])
def test_unfinished_response_does_not_execute_partial_tool_call(repo, monkeypatch, status):
    lookup = Mock()
    monkeypatch.setattr(Research, "resolve_company", lookup)
    first = reply(name="resolve_company", query="AMD")
    first.status = status
    client = Mock()
    client.responses.create.return_value = first
    answer = agent.run_agent("Query", repo, client=client, model="mock")
    assert "did not complete" in answer["response"]
    assert answer["trace"] == []
    lookup.assert_not_called()


def test_tool_loop_is_bounded(repo, monkeypatch):
    monkeypatch.setattr(Research, "resolve_company", lambda **_: {"ticker": "AMD"})
    client = Mock()
    client.responses.create.side_effect = [reply(name="resolve_company", query="AMD") for _ in range(9)]
    answer = agent.run_agent("Query", repo, client=client, model="mock")
    assert client.responses.create.call_count == 9
    assert len(answer["trace"]) == 9
    assert "tool-call limit" in answer["response"]


def test_responses_sdk_serializes_tools_and_reasoning_round_trip(repo, monkeypatch):
    monkeypatch.setattr(Research, "resolve_company", lambda **_: {"ticker": "AMD"})
    first = reply(name="resolve_company", query="AMD")
    first.output.insert(0, ResponseReasoningItem(
        id="rs_test", type="reasoning", summary=[], encrypted_content="opaque-test-content"))
    responses = iter([first, reply("AMD resolved.")])
    requests = []

    def handle(request):
        assert request.url.path == "/v1/responses"
        body = json.loads(request.content)
        requests.append(body)
        assert body["reasoning"] == {"effort": "medium"}
        assert body["store"] is False
        assert all(t["type"] == "function" and "function" not in t for t in body["tools"])
        assert all(t["strict"] is False for t in body["tools"])
        return httpx.Response(200, json=next(responses).model_dump(exclude_none=True))

    with openai.OpenAI(api_key="test-key", http_client=httpx.Client(transport=httpx.MockTransport(handle))) as client:
        answer = agent.run_agent("Resolve AMD", repo, client=client, model="gpt-6-luna", reasoning_effort="medium")
    assert answer["response"] == "AMD resolved."
    assert requests[1]["input"][1]["encrypted_content"] == "opaque-test-content"
    assert requests[1]["input"][-1]["call_id"] == "call_resolve_company"


def test_sampler_visits_each_available_pair_and_label_before_repeating():
    data = {pair: [{"label": label, "company": pair, "new_text": "one two three four five six seven eight",
                    "old_text": ""} for label in changes.LABELS for _ in range(3)]
            for pair in ("A", "B", "C")}
    selected = export.sample_candidates(data, 18)
    assert len({(r["company"], r["label"]) for r in selected}) == 18
