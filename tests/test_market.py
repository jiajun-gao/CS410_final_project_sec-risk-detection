"""Market quote, watchlist display, cache and provider error checks using synthetic prices."""
import json
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd
import pytest

from riskdiff import market, market_ui


@pytest.fixture(autouse=True)
def empty_cache():
    market._cache.clear()
    yield
    market._cache.clear()


@pytest.fixture
def provider(monkeypatch):
    dates = pd.to_datetime(["2023-01-25", "2024-01-25", "2024-04-23", "2024-04-24"]).tz_localize("America/New_York")
    frame = pd.DataFrame({
        "Open": [61, 59, 99, 100], "High": [500, 61, 101, 104], "Low": [5, 58, 98, 99],
        "Close": [60, 60, 100, 103], "Volume": [11, 12, 13, 14],
    }, index=dates)
    source = Mock()
    source.history.return_value = frame
    source.get_info.return_value = {
        "regularMarketTime": pd.Timestamp("2024-04-24T19:25:00Z").timestamp(),
        "regularMarketPrice": 103.25, "currency": "USD", "marketCap": 123000000,
    }
    monkeypatch.setitem(sys.modules, "yfinance", SimpleNamespace(Ticker=lambda ticker: source))
    return source


def test_quote_format_period_cache_and_persistence(provider):
    repo = Mock()
    first = market.get_stock_price(" abc ", "1M", repo)
    assert first["ticker"] == "ABC" and first["cache"] == "live"
    assert first["price"] == 103.25 and first["change_abs"] == 3.25 and first["change_pct"] == 3.25
    assert (first["year_low"], first["year_high"]) == (58, 104)
    assert first["volume"] == 14 and first["day_low"] == 99
    assert first["history"][-1] == {"date": "2024-04-24", "open": 100, "high": 104, "low": 99,
                                    "close": 103, "volume": 14}
    assert len(first["history"]) == 2
    assert market_ui.price_text(first["price"], first["currency"]) == "103.25 USD"
    assert market_ui._delta(first) == "+3.25 (+3.25%)"
    json.dumps(first, allow_nan=False)
    saved = repo.save_snapshot.call_args.args[0]
    assert saved["as_of_utc"] == "2024-04-24T19:25:00+00:00"
    assert set(saved) == set(market.SNAPSHOT_FIELDS)
    wider = market.get_stock_price("ABC", "2Y", repo)
    assert len(wider["history"]) == 4 and wider["cache"] == "memory"
    provider.history.assert_called_once()
    repo.save_snapshot.assert_called_once()
    market.get_stock_price("ABC", refresh=True, repo=repo)
    assert provider.history.call_count == 2


def test_price_available_if_metadata_or_database_unavailable(provider):
    provider.get_info.side_effect = RuntimeError("metadata unavailable")
    repo = Mock()
    repo.save_snapshot.side_effect = RuntimeError("DB unavailable")
    quote = market.get_stock_price("ABC", repo=repo)
    assert quote["as_of_basis"] == "daily bar" and quote["price"] == 103
    assert quote["as_of_utc"] == "2024-04-24T04:00:00+00:00"
    assert len(quote["warnings"]) == 2
    assert quote["currency"] is None and quote["market_cap"] is None
    assert market_ui.price_text(None) == "—"


def test_database_fallback_has_original_date_and_no_invented_history(provider):
    provider.history.side_effect = TimeoutError()
    repo = Mock(backend="sqlite")
    repo.latest_snapshot.return_value = {
        "ticker": "ABC", "price": 13, "change_abs": None, "change_pct": None, "volume": 0,
        "market_cap": None, "currency": "USD", "as_of_utc": "2024-01-25T21:00:00",
    }
    quote = market.get_stock_price("ABC", repo=repo)
    assert quote["cache"] == "database" and quote["history"] == [] and quote["warnings"]
    assert quote["as_of_utc"] == "2024-01-25T21:00:00+00:00" and quote["volume"] == 0
    repo.latest_snapshot.assert_called_once_with("ABC")
    repo.save_snapshot.assert_not_called()
    assert market_ui._delta(quote) is None
    json.dumps(quote, allow_nan=False)


def test_missing_price_retries_after_ttl_and_revalidates(provider, monkeypatch):
    now = [0]
    monkeypatch.setattr(market, "monotonic", lambda: now[0])
    provider.history.side_effect = TimeoutError()
    for _ in range(2):
        with pytest.raises(market.MarketError, match="No market data"):
            market.get_stock_price("ABC")
    provider.history.assert_called_once()
    now[0] += market.CACHE_SECONDS + 1
    provider.history.side_effect = None
    assert market.get_stock_price("ABC")["cache"] == "live"
    now[0] += market.CACHE_SECONDS + 1
    provider.history.side_effect = TimeoutError()
    assert market.get_stock_price("ABC")["warnings"]
    with pytest.raises(ValueError, match="ticker"):
        market.get_stock_price("abc/def")
    with pytest.raises(ValueError, match="period"):
        market.get_stock_price("ABC", "7y")


def test_filing_markers_only_show_ten_ks_in_selected_window(provider):
    quote = market.get_stock_price("ABC", "1m")
    fig = market_ui._chart(quote, [
        {"form": "10-K", "filing_date": "2024-04-23"},
        {"form": "10-Q", "filing_date": "2024-04-24"},
        {"form": "10-K", "filing_date": "2023-01-25"},
    ])
    assert [s.x0 for s in fig.layout.shapes] == ["2024-04-23"]
    assert fig.data[0].y[-1] == 103
