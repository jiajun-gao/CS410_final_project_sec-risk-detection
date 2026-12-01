"""Recent Yahoo Finance quotes and daily OHLCV for disclosure timeline context."""
from __future__ import annotations

import math
import re
from collections import OrderedDict
from threading import Lock
from time import monotonic
from typing import NamedTuple

import pandas as pd


CACHE_SECONDS = 120
PERIOD_MONTHS = {"1m": 1, "3m": 3, "6m": 6, "1y": 12, "2y": 24}
SNAPSHOT_FIELDS = (
    "ticker", "price", "change_abs", "change_pct", "volume", "market_cap", "currency", "as_of_utc",
)


class _CacheEntry(NamedTuple):
    attempted_at: float
    quote: dict | None
    failed: bool


_cache: OrderedDict[str, _CacheEntry] = OrderedDict()
_cache_lock = Lock()
# Serialize concurrent requests for the same ticker without blocking all symbols.
_fetch_locks = [Lock() for _ in range(32)]


class MarketError(RuntimeError):
    """The market provider and available caches could not supply a quote."""


def normalize_ticker(ticker: str) -> str:
    symbol = ticker.strip().upper() if isinstance(ticker, str) else ""
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9.-]{0,19}", symbol):
        raise ValueError("Enter a stock ticker such as MSFT or BRK-B.")
    return symbol


def _number(value):
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _integer(value):
    number = _number(value)
    return None if number is None else int(number)


def _download(ticker):
    import yfinance as yf

    company = yf.Ticker(ticker)
    frame = company.history(period="2y", interval="1d", actions=False, auto_adjust=False, timeout=12)
    if frame.empty:
        raise MarketError(f"Yahoo Finance returned no daily prices for {ticker}.")
    frame = frame.sort_index().dropna(subset=["Close"])
    history = []
    for bar in frame.itertuples():
        if _number(bar.Close) is None:
            continue
        last_stamp = bar.Index
        history.append({
            "date": bar.Index.date().isoformat(), "open": _number(bar.Open),
            "high": _number(bar.High), "low": _number(bar.Low),
            "close": _number(bar.Close), "volume": _integer(bar.Volume),
        })
    if not history:
        raise MarketError(f"Yahoo Finance returned no usable closing prices for {ticker}.")

    warnings = []
    try:
        info = company.get_info() or {}
    except Exception:
        info = {}
        warnings.append("Yahoo Finance quote metadata is unavailable. Showing daily bar data.")

    last = history[-1]
    time_zone = last_stamp.tz or info.get("exchangeTimezoneName") or "UTC"
    bar_time = last_stamp if last_stamp.tz is not None else last_stamp.tz_localize(time_zone)
    price = last["close"]
    previous = history[-2]["close"] if len(history) > 1 else None
    as_of = bar_time.tz_convert("UTC")
    basis = "daily bar"
    high, low, volume = last["high"], last["low"], last["volume"]
    market_time = _number(info.get("regularMarketTime"))
    quote = _number(info.get("regularMarketPrice"))
    if market_time is not None and quote is not None:
        quote_time = pd.Timestamp(market_time, unit="s", tz="UTC")
        session = quote_time.tz_convert(time_zone).date()
        if session >= last_stamp.date():
            price, as_of, basis = quote, quote_time, "regular session quote"
            if session > last_stamp.date():
                previous, high, low, volume = last["close"], None, None, None
            quote_previous = _number(info.get("regularMarketPreviousClose"))
            if quote_previous is not None:
                previous = quote_previous
            if _number(info.get("regularMarketDayHigh")) is not None:
                high = _number(info["regularMarketDayHigh"])
            if _number(info.get("regularMarketDayLow")) is not None:
                low = _number(info["regularMarketDayLow"])
            if _integer(info.get("regularMarketVolume")) is not None:
                volume = _integer(info["regularMarketVolume"])

    cutoff = (as_of.tz_convert(time_zone) - pd.Timedelta(weeks=52)).date().isoformat()
    year = [bar for bar in history if bar["date"] > cutoff]
    year_highs = [bar["high"] for bar in year if bar["high"] is not None]
    year_lows = [bar["low"] for bar in year if bar["low"] is not None]
    if high is not None:
        year_highs.append(high)
    if low is not None:
        year_lows.append(low)
    change = None if previous is None else price - previous
    return {
        "ticker": ticker, "price": price, "change_abs": change,
        "change_pct": 100 * change / previous if previous else None,
        "volume": volume, "day_high": high, "day_low": low,
        "year_high": max(year_highs, default=None), "year_low": min(year_lows, default=None),
        "market_cap": _integer(info.get("marketCap")), "currency": info.get("currency"),
        "as_of_utc": as_of.isoformat(), "as_of_basis": basis, "history": history,
        "source": "Yahoo Finance via yfinance", "warnings": warnings,
    }


def _remember(ticker, data, failed=False):
    with _cache_lock:
        _cache[ticker] = _CacheEntry(monotonic(), data, failed)
        _cache.move_to_end(ticker)
        if len(_cache) > 256:
            _cache.popitem(last=False)


def _fallback(ticker, previous, repo):
    if previous:
        return {**previous, "cache": "memory", "warnings": [
            *previous["warnings"], "Market provider unavailable. Showing the last cached quote and history.",
        ]}
    if repo is not None:
        try:
            saved = repo.latest_snapshot(ticker)
        except Exception as exc:
            raise MarketError(f"Market data and the stored snapshot for {ticker} are unavailable.") from exc
        if saved:
            stamp = pd.Timestamp(saved["as_of_utc"])
            stamp = stamp.tz_localize("UTC") if stamp.tz is None else stamp.tz_convert("UTC")
            return {
                "ticker": ticker, "currency": saved["currency"], "as_of_utc": stamp.isoformat(),
                "price": _number(saved["price"]), "change_abs": _number(saved["change_abs"]),
                "change_pct": _number(saved["change_pct"]), "volume": _integer(saved["volume"]),
                "market_cap": _integer(saved["market_cap"]), "history": [], "as_of_basis": "stored snapshot",
                "day_high": None, "day_low": None, "year_high": None, "year_low": None,
                "cache": "database", "source": f"{repo.backend} snapshot of Yahoo Finance",
                "warnings": ["Market provider unavailable. Showing a stored quote. Historical prices are unavailable."],
            }
    raise MarketError(f"No market data available for {ticker}. Check the ticker or try again later.")


def get_stock_price(ticker, period="1y", repo=None, refresh=False):
    """Return a JSON-ready quote and the requested daily history; persist fresh snapshots."""
    ticker = normalize_ticker(ticker)
    period = period.lower().replace("mo", "m") if isinstance(period, str) else ""
    if period not in PERIOD_MONTHS:
        raise ValueError("Choose a history period of 1M, 3M, 6M, 1Y, or 2Y.")
    with _fetch_locks[hash(ticker) % len(_fetch_locks)]:
        with _cache_lock:
            cached = _cache.get(ticker)
        previous = cached.quote if cached else None
        if cached and not refresh and monotonic() - cached.attempted_at < CACHE_SECONDS:
            data = _fallback(ticker, previous, repo) if cached.failed else previous
            cache = data.get("cache", "memory")
        else:
            try:
                data = _download(ticker)
            except Exception:
                # Preserve the last good history and throttle retries, even when no quote exists.
                _remember(ticker, previous, failed=True)
                data = _fallback(ticker, previous, repo)
                cache = data["cache"]
            else:
                _remember(ticker, data)
                cache = "live"
                if repo is not None:
                    try:
                        repo.save_snapshot({key: data[key] for key in SNAPSHOT_FIELDS})
                    except Exception:
                        data = {**data, "warnings": [*data["warnings"], "Could not save the market snapshot to the database."]}

    bars = data["history"]
    if bars:
        start = (pd.Timestamp(bars[-1]["date"]) - pd.DateOffset(months=PERIOD_MONTHS[period])).date().isoformat()
        bars = [bar.copy() for bar in bars if bar["date"] >= start]
    return {**data, "period": period, "cache": cache, "history": bars, "warnings": list(data["warnings"])}
