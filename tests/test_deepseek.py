"""Exercise the DeepSeek chat wire protocol and the real filing tool chain offline."""
import json
from unittest.mock import Mock

import httpx2 as httpx
import pytest
from openai import OpenAI
from sqlalchemy import create_engine

from riskdiff import agent, edgar_live
from riskdiff.db import Repository
from riskdiff.research import Research


def chat_message(tool, call_id, **arguments):
    return {"role": "assistant", "content": None, "tool_calls": [{
        "id": call_id, "type": "function",
        "function": {"name": tool, "arguments": json.dumps(arguments)},
    }]}


def chat_reply(message, reason, model):
    return httpx.Response(200, json={
        "id": "chat-fixture", "object": "chat.completion", "created": 1, "model": model,
        "choices": [{"index": 0, "finish_reason": reason, "message": message}],
    })


def test_deepseek_sync_search_read_and_citations(monkeypatch):
    repo = Repository(create_engine("sqlite://"))
    company = {"cik": "0000000111", "ticker": "EX", "name": "Example"}
    record = dict(filing_id="EX-2026", cik=company["cik"], company="Example", ticker="EX",
                  accession_number="0000000111-26-000001", fiscal_period_end="2026-08-30",
                  fiscal_year="FY2026", filing_date="2026-10-02", form="10-K",
                  source_url="https://example.invalid/annual.htm", index_url="https://example.invalid/index.htm",
                  metadata_source="EDGAR")
    raw = (b"<html><body><div>Item 7. Management's Discussion and Analysis</div><p>"
           + b"Gross margin declined as shipping costs increased. " * 13 + b"</p></body></html>")
    monkeypatch.setattr(edgar_live, "resolve_company", lambda _: company)
    monkeypatch.setattr(edgar_live, "list_filings", lambda *args, **kw: [record])
    download = Mock(return_value=raw)
    monkeypatch.setattr(edgar_live, "download_filing", download)
    requests = []
    model = "deepseek-flash"

    def handle(request):
        assert request.url.path == "/chat/completions"
        body = json.loads(request.content)
        requests.append(body)
        if len(requests) == 1:
            reply = chat_message("sync_filings", "id-sync", ticker="EX")
        elif len(requests) == 2:
            reply = chat_message("search_filing_passages", "id-search", ticker=company["cik"],
                                 filing_ids=[record["filing_id"]], query="Item 7 gross margin")
        else:
            output = json.loads(body["messages"][-1]["content"])
            hit = output["passages"][0]
            if len(requests) == 3:
                reply = chat_message("read_filing_passage", "id-read", ticker=company["cik"],
                                     filing_id=hit["filing_id"], passage_id=hit["passage_id"])
            else:
                conclusion = f"Shipping costs rose. [{hit['passage_id']}]({hit['source_url']})"
                return chat_reply({"role": "assistant", "content": conclusion}, "stop", model)
        return chat_reply(reply, "tool_calls", model)

    with OpenAI(api_key="test-key", base_url="https://model.invalid", max_retries=0,
                http_client=httpx.Client(transport=httpx.MockTransport(handle))) as client:
        result = agent.run_agent("What changed in Example's gross margin?", repo, client=client,
                                 model=model, provider="deepseek")

    assert len(requests) == 4
    assert all(body["model"] == model for body in requests)
    assert requests[0]["tool_choice"] == "required"
    assert requests[2]["tool_choice"] == {"type": "function", "function": {"name": "read_filing_passage"}}
    definitions = {tool["function"]["name"] for tool in requests[0]["tools"] if tool["type"] == "function"}
    assert {"sync_filings", "search_filing_passages", "read_filing_passage"} <= definitions
    messages = requests[-1]["messages"]
    call_ids = [call["id"] for msg in messages for call in msg.get("tool_calls", [])]
    results = [msg for msg in messages if msg["role"] == "tool"]
    assert call_ids == [msg["tool_call_id"] for msg in results] == ["id-sync", "id-search", "id-read"]
    preview = json.loads(results[1]["content"])["passages"][0]
    passage = json.loads(results[2]["content"])["passages"][0]
    assert len(preview["text"]) < len(passage["text"])
    assert result["passages"] == [passage]
    assert result["response"] == f"Shipping costs rose. [{passage['passage_id']}]({record['source_url']})"
    assert passage == Research(repo).read_filing_passage("EX", record["filing_id"], passage["passage_id"])["passages"][0]
    assert repo.counts()["agent_logs"] == 1
    download.assert_called_once_with(record)


def test_truncated_deepseek_tool_arguments_are_never_executed(monkeypatch):
    lookup = Mock()
    monkeypatch.setattr(Research, "resolve_company", lookup)
    msg = chat_message("resolve_company", "truncated", query="EX")
    model = "deepseek-flash"
    transport = httpx.MockTransport(lambda _: chat_reply(msg, "length", model))
    with OpenAI(api_key="test-key", base_url="https://model.invalid", max_retries=0,
                http_client=httpx.Client(transport=transport)) as client:
        result = agent.run_agent("Find EX", Mock(), client=client, model=model, provider="deepseek")
    assert result["response"] and result["trace"] == []
    lookup.assert_not_called()


def test_deepseek_credentials_are_separate_from_openai(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "openai-test-key")
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "deepseek")
    assert agent.provider_settings() == {"provider": "deepseek", "model": "deepseek-flash", "configured": False}
    with pytest.raises(ValueError, match="DEEPSEEK_API_KEY"):
        agent.run_agent("Example question", Mock())
    monkeypatch.setenv("DEEPSEEK_API_KEY", "deepseek-test-key")
    assert agent.provider_settings()["configured"] is True
    monkeypatch.delenv("LLM_PROVIDER")
    assert agent.provider_settings()["provider"] == "openai"
