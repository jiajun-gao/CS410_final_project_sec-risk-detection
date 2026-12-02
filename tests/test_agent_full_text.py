"""Agent tool contracts for general 10-K research, with no network or API credentials."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from riskdiff import agent
from riskdiff.research import Research


def tool_call(name, **arguments):
    item = SimpleNamespace(type="function_call", name=name, call_id=f"call_{name}",
                           arguments=json.dumps(arguments))
    return SimpleNamespace(status="completed", output=[item], output_text="")


def test_general_research_returns_only_opened_source_passages(monkeypatch):
    fid = "EX_2024"
    source = "https://www.sec.gov/Archives/edgar/data/1/000000000124000001/annual.htm"
    filing = {"filing_id": fid, "filing_date": "2025-02-01", "fiscal_period_end": "2024-12-31",
              "source_url": source, "document_status": "indexed", "document_source": "sqlite"}
    passage = {"filing_id": fid, "passage_id": fid + "_f0021", "filing_date": filing["filing_date"],
               "text": "Our two largest customers accounted for twenty percent of total revenue. " * 12,
               "source_url": source, "section": "Item 1. Business"}
    other_hit = {**passage, "passage_id": fid + "_f0044", "text": "Customer service operations."}
    company = {"ticker": "EX", "name": "Example", "cik": "0000000001"}
    offline = "EDGAR could not confirm the latest filings. Showing stored filings."
    monkeypatch.setattr(Research, "resolve_company", Mock(return_value=company))
    sync = Mock(return_value={"company": company, "filings": [filing], "warnings": [offline]})
    monkeypatch.setattr(Research, "sync_filings", sync)
    search = Mock(return_value={"passages": [passage, other_hit], "warnings": []})
    monkeypatch.setattr(Research, "search_filing_passages", search)
    monkeypatch.setattr(Research, "read_filing_passage", Mock(return_value={"passages": [passage], "warnings": []}))
    sync_args = {"ticker": "EX", "period_start": "2024-01-01", "period_end": "2024-12-31"}
    search_args = {"ticker": "EX", "query": "customer concentration", "filing_ids": [fid]}
    read = tool_call("read_filing_passage", ticker="EX", filing_id=fid, passage_id=passage["passage_id"])
    conclusion = f"根据 {passage['passage_id']}，前两大客户贡献了 20% 的收入。"
    client = Mock()
    client.responses.create.side_effect = [
        tool_call("resolve_company", query="Example"), tool_call("sync_filings", **sync_args),
        tool_call("search_filing_passages", **search_args), read, read,
        SimpleNamespace(status="completed", output=[], output_text=conclusion)]
    result = agent.run_agent("Example 在 2024 财年的客户集中度如何？", Mock(), model="mock", client=client)

    assert result["response"] == conclusion
    assert result["passages"] == [passage]
    assert result["evidence"] == []
    assert result["warnings"] == [offline]
    assert result["trace"][1]["filings"][0]["document_status"] == "indexed"
    assert all("error" not in step for step in result["trace"])
    assert client.responses.create.call_args_list[3].kwargs["tool_choice"] == {
        "type": "function", "name": "read_filing_passage"}
    sync.assert_called_once_with(**sync_args)
    search.assert_called_once_with(**search_args)
    outputs = [json.loads(item["output"]) for item in client.responses.create.call_args.kwargs["input"]
               if isinstance(item, dict) and item.get("type") == "function_call_output"]
    assert outputs[2]["passages"][0]["text"] != passage["text"]
    assert outputs[3]["passages"][0] == passage


def test_multi_year_question_can_read_each_filing_and_return_its_answer(monkeypatch):
    ids = [f"EX_{year}" for year in range(2021, 2025)]
    passages = {fid: {"filing_id": fid, "passage_id": "p1", "text": "Operating margin improved."}
                for fid in ids}
    monkeypatch.setattr(Research, "sync_filings", lambda self, **kw: {
        "filings": [{"filing_id": fid, "document_status": "indexed"} for fid in ids], "warnings": []})
    monkeypatch.setattr(Research, "search_filing_passages", lambda self, filing_ids, **kw: {
        "passages": [passages[filing_ids[0]]], "warnings": []})
    monkeypatch.setattr(Research, "read_filing_passage", lambda self, filing_id, **kw: {
        "passages": [passages[filing_id]], "warnings": []})
    calls = [tool_call("sync_filings", ticker="EX", count=4)]
    for fid in ids:
        calls.append(tool_call("search_filing_passages", ticker="EX", filing_ids=[fid], query="operating margin"))
        calls.append(tool_call("read_filing_passage", ticker="EX", filing_id=fid, passage_id="p1"))
    calls.append(SimpleNamespace(status="completed", output=[], output_text="Four annual reports reviewed."))
    client = Mock()
    client.responses.create.side_effect = calls
    result = agent.run_agent("Compare four years of margins", Mock(), client=client, model="mock")
    assert result["response"] == "Four annual reports reviewed."
    assert [p["filing_id"] for p in result["passages"]] == ids


def test_search_requires_successful_read_of_matching_filing_and_passage(monkeypatch):
    target = {"filing_id": "EX_2024", "passage_id": "p1", "text": "Margin rose."}
    other = {**target, "filing_id": "EX_2023"}
    monkeypatch.setattr(Research, "search_filing_passages", Mock(return_value={"passages": [target]}))
    monkeypatch.setattr(Research, "read_filing_passage", Mock(side_effect=[
        ValueError("Unknown passage"), {"passages": [other]}, {"passages": [target]}]))
    client = Mock()
    client.responses.create.side_effect = [
        tool_call("search_filing_passages", ticker="EX", filing_ids=["EX_2024"], query="margin"),
        tool_call("read_filing_passage", ticker="EX", filing_id="EX_2024", passage_id="typo"),
        tool_call("read_filing_passage", ticker="EX", filing_id="EX_2023", passage_id="p1"),
        tool_call("read_filing_passage", ticker="EX", filing_id="EX_2024", passage_id="p1"),
        SimpleNamespace(status="completed", output=[], output_text="FY2024 margin rose.")]
    result = agent.run_agent("What changed?", Mock(), client=client, model="mock")

    forced_read = {"type": "function", "name": "read_filing_passage"}
    assert [c.kwargs["tool_choice"] for c in client.responses.create.call_args_list] == [
        "required", forced_read, forced_read, forced_read, "auto"]
    assert result["response"] == "FY2024 margin rose."
    assert result["warnings"] == []
    assert result["passages"] == [other, target]


@pytest.mark.parametrize("premature_summary", [True, False])
def test_unverified_search_cannot_supply_a_conclusion(monkeypatch, premature_summary):
    hit = {"filing_id": "EX_2024", "passage_id": "p1", "text": "Margin rose."}
    monkeypatch.setattr(Research, "search_filing_passages", Mock(return_value={"passages": [hit]}))
    monkeypatch.setattr(Research, "read_filing_passage", Mock(side_effect=ValueError("Unknown passage")))
    search = tool_call("search_filing_passages", ticker="EX", filing_ids=["EX_2024"], query="margin")
    wrong = tool_call("read_filing_passage", ticker="EX", filing_id="EX_2024", passage_id="typo")
    conclusion = "Margin rose, according to p1."
    final = SimpleNamespace(status="completed", output=[], output_text=conclusion)
    client = Mock()
    client.responses.create.side_effect = [search, final] if premature_summary else [search] + [wrong] * 8

    result = agent.run_agent("What changed?", Mock(), client=client, model="mock")

    assert result["passages"] == []
    assert result["response"] != conclusion
    expected_diagnostic = "verifying" if premature_summary else "limit"
    assert expected_diagnostic in result["response"]
    assert any("no verified source passage" in warning for warning in result["warnings"])


@pytest.mark.parametrize(("tool", "arguments"), [
    ("sync_filings", {"ticker": "EX", "count": 11}),
    ("sync_filings", {"ticker": "EX", "period_start": "last year"}),
    ("search_filing_passages", {"ticker": "EX", "query": "customers", "filing_ids": []}),
    ("search_filing_passages", {"ticker": "EX", "query": "customers"}),
    ("read_filing_passage", {"ticker": "EX", "filing_id": "EX_2024", "passage_id": ""}),
])
def test_full_text_tool_arguments_are_scoped(tool, arguments):
    with pytest.raises(ValueError, match="Invalid arguments"):
        agent.dispatch(tool, arguments, Mock())
