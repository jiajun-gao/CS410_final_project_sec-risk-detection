"""Exercise the persistence contract using the production SQLAlchemy tables."""
from concurrent.futures import ThreadPoolExecutor

import pytest
import sqlalchemy as sa

from riskdiff import changes, config, ingest, pipeline, preprocess
from riskdiff.db import Repository
from riskdiff.extract import Block


@pytest.fixture
def repo():
    return Repository(sa.create_engine("sqlite://"))


def store(repo, rec, words):
    paras = preprocess.segment([Block(text=s) for s in words], rec["filing_id"])
    meta = dict(status="uncertain", method="fallback", section_chars=sum(map(len, words)),
                n_paragraphs=len(paras), warnings=["Verify boundaries"], notes=["Fallback heading"],
                filing_id=rec["filing_id"])
    company = dict(name=rec["company"], ticker=rec["ticker"], cik=rec["cik"])
    repo.save_filing(company, rec, meta, paras)
    return meta, paras


def seed(repo):
    old, new = ingest.filing_records()[:2]
    _, pold = store(repo, old, ["Interest rates influence funding.", "Obsolete battery line."])
    _, pnew = store(repo, new, ["Interest rates influence funding.", "Tariff policy introduces 10% volatility."])
    result = pipeline.compare_paragraphs(pold, pnew, method="tfidf", threshold=0.9)
    result.update(old_filing=repo.filing(old["filing_id"]), new_filing=repo.filing(new["filing_id"]))
    return old, new, result


def find(repo, old, new):
    return repo.comparison(old["filing_id"], new["filing_id"], "tfidf", 0.9, config.MINOR_CHANGE_MAX, True)


def test_filing_and_comparison_round_trip(repo):
    old, new, result = seed(repo)
    ticker = old["ticker"]
    assert repo.companies() == [dict(cik=old["cik"], ticker=ticker, name=old["company"])]
    assert repo.resolve_stored(old["company"].lower()) == repo.resolve_stored(ticker.lower())
    assert repo.resolve_stored(str(int(old["cik"])))["ticker"] == ticker
    assert repo.resolve_stored("unknown") is None
    assert repo.filing("missing") is None
    assert [r["filing_id"] for r in repo.filings(ticker)] == [new["filing_id"], old["filing_id"]]
    cid = repo.save_comparison(result)
    assert cid == repo.save_comparison(result)
    cached = find(repo, old, new)
    assert cached["rows"] == result["rows"]
    assert cached["params"] == result["params"]
    assert cached["counts"] == result["counts"]
    assert repo.counts()["change_rows"] == len(result["rows"])
    hits = repo.search_changes(ticker, changes.ADDITION, "TaRiFf", 1)
    assert len(hits) == 1
    assert hits[0]["old"] is None
    assert hits[0]["new"] == dict(filing_id=new["filing_id"], filing_date=new["filing_date"],
                                  source_url=new["source_url"], paragraph_id=new["filing_id"] + "_p0001",
                                  text="Tariff policy introduces 10% volatility.")
    for literal in ("%", "_", "' OR 1=1 --"):
        assert repo.search_changes(ticker, keyword=literal) == (hits if literal == "%" else [])
    with pytest.raises(ValueError):
        repo.search_changes(ticker, limit=-1)
    # A literal label also remains a bound parameter.
    assert not repo.search_changes(ticker, label="' OR 1=1 --")


def test_atomic_refresh_and_stale_result(repo):
    old, new, result = seed(repo)
    repo.save_comparison(result)
    words = ["Interest rates influence funding.", "Tariff policy introduces 10% volatility."]
    meta, pars = store(repo, new, words)
    assert repo.extraction(new["filing_id"]) == (meta, pars)
    assert find(repo, old, new) is not None
    company = repo.resolve_stored(new["ticker"])
    # A uniqueness failure half-way through refresh rolls back all deletes.
    with pytest.raises(sa.exc.IntegrityError):
        repo.save_filing(company, new, meta, [pars[0], pars[0]])
    assert find(repo, old, new)["rows"] == result["rows"]
    store(repo, new, ["Revised text with new boundaries."])
    assert find(repo, old, new) is None
    assert repo.counts()["change_rows"] == 0
    assert repo.search_changes(new["ticker"]) == []
    with pytest.raises(ValueError, match="changed during comparison"):
        repo.save_comparison(result)
    # A file-based result that lacks DB revision also cannot be reinserted.
    result.update(old_filing=old, new_filing=new)
    with pytest.raises(ValueError, match="changed during comparison"):
        repo.save_comparison(result)


def test_snapshot_and_log(repo):
    assert repo.latest_snapshot("AAPL") is None
    snapshot = dict(ticker="AAPL", price=200.5, change_abs=-1.5, change_pct=-0.74,
                    volume=7_000_000_000, market_cap=6_000_000_000_000, currency="USD",
                    as_of_utc="2025-12-30T16:00:00-05:00")
    repo.save_snapshot(snapshot)
    repo.save_snapshot(dict(snapshot, price=201))
    quote = repo.latest_snapshot("aapl")
    assert quote["price"] == 201 and quote["as_of_utc"] == "2025-12-30T21:00:00+00:00"
    assert quote["market_cap"] == snapshot["market_cap"]
    repo.log_agent("Find tariffs", [dict(tool="search_stored_changes", source="sqlite")], "Found one.")
    assert repo.counts()["stock_snapshots"] == 1
    assert repo.counts()["agent_logs"] == 1


def test_duplicate_concurrent_cache_writes(tmp_path):
    repo = Repository(sa.create_engine("sqlite:///" + (tmp_path / "roundtrip.sqlite").as_posix()))
    old, new, result = seed(repo)
    with ThreadPoolExecutor(max_workers=3) as pool:
        ids = list(pool.map(repo.save_comparison, [result] * 3))
    assert len(set(ids)) == 1
    assert find(repo, old, new)["rows"] == result["rows"]
