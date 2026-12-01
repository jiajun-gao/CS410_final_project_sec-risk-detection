"""Market quotes, caches and provider error checks using synthetic prices."""
import json
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd
import pytest

from riskdiff import market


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


@pytest.fixture
def intraday_provider(provider):
    daily = provider.history.return_value
    dates = pd.to_datetime(["2024-04-24 09:30", "2024-04-24 09:35", "2024-04-24 09:40"]).tz_localize("America/New_York")
    bars = pd.DataFrame({"Open": [100, 101, 102], "High": [102, 103, 104],
                         "Low": [99, 100, 101], "Close": [101, 102, 103], "Volume": [10, 11, 12]}, index=dates)
    state = {"fail": False, "empty": False, "bars": bars}
    def history(**kwargs):
        if kwargs["interval"] == "1d":
            return daily
        if state["fail"]:
            raise TimeoutError("Intraday provider unavailable")
        return pd.DataFrame() if state["empty"] else state["bars"]
    provider.history.side_effect = history
    return provider, state


@pytest.mark.parametrize('period,provider_period,interval', [('1D', '1d', '5m'), ('1W', '5d', '30m')])
def test_intraday_request_timestamps_and_daily_metrics(intraday_provider, period, provider_period, interval):
    provider, _ = intraday_provider
    quote = market.get_stock_price('ABC', period)
    request = provider.history.call_args.kwargs
    assert (request['period'], request['interval'], request['prepost']) == (provider_period, interval, False)
    assert len(quote['history']) == 3
    assert quote['history'][0]['date'] == '2024-04-24T13:30:00+00:00'
    assert quote['history'][-1]['date'] == '2024-04-24T13:40:00+00:00'
    assert quote['history_interval'] == interval and quote['history_cache'] == 'live'
    # Quote changes must still use the previous day's close, not the previous intraday bar.
    assert quote['change_abs'] == quote['change_pct'] == 3.25
    assert (quote['volume'], quote['year_high'], quote['year_low']) == (14, 104, 58)
    json.dumps(quote, allow_nan=False)


def test_intraday_caches_are_separate_and_do_not_replace_monthly_history(intraday_provider):
    provider, _ = intraday_provider
    day = market.get_stock_price('ABC', '1d')
    assert provider.history.call_count == 2  # daily quote context plus intraday chart
    cached = market.get_stock_price('ABC', '1d')
    assert cached['history'] == day['history'] and cached['history_cache'] == 'memory'
    assert provider.history.call_count == 2
    week = market.get_stock_price('ABC', '1w')
    assert week['history_interval'] == '30m' and provider.history.call_count == 3
    month = market.get_stock_price('ABC', '1m')
    assert month['history_interval'] == '1d' and len(month['history']) == 2
    assert month['history'][-1]['date'] == '2024-04-24'
    assert provider.history.call_count == 3


def test_intraday_outage_retains_timestamp_and_refresh_recovers(intraday_provider):
    provider, state = intraday_provider
    first = market.get_stock_price('ABC', '1d')
    state['fail'] = True
    stale = market.get_stock_price('ABC', '1d', refresh=True)
    assert stale['history'] == first['history']
    assert stale['history_as_of_utc'] == first['history_as_of_utc']
    assert stale['history_cache'] == 'memory' and any('cached bars' in w for w in stale['warnings'])
    count = provider.history.call_count
    market.get_stock_price('ABC', '1d')
    assert provider.history.call_count == count
    # A failed weekly request must not fill the chart with daily bars or 5m bars.
    missing_week = market.get_stock_price('ABC', '1w')
    assert missing_week['history'] == [] and missing_week['history_cache'] == 'unavailable'
    assert missing_week['price'] == 103.25
    state['fail'] = False
    recovered = market.get_stock_price('ABC', '1w', refresh=True)
    assert recovered['history_cache'] == 'live' and not recovered['warnings']


def test_empty_or_untimed_intraday_bars_do_not_fabricate_a_chart(intraday_provider):
    _, state = intraday_provider
    state['empty'] = True
    quote = market.get_stock_price('ABC', '1d')
    assert quote['history'] == [] and quote['history_as_of_utc'] is None
    assert quote['warnings'] and quote['price'] == 103.25
    state['empty'] = False
    state['bars'].index = state['bars'].index.tz_localize(None)
    assert market.get_stock_price('ABC', '1d', refresh=True)['history'] == []
