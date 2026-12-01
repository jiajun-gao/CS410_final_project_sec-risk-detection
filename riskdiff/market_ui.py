"""Streamlit watchlist and price history with optional SEC filing-date markers."""
from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from . import market, theme


def price_text(value, currency=None):
    if value is None:
        return "—"
    return f"{value:,.2f} {currency or ''}".strip()


def _delta(quote):
    change = quote["change_abs"]
    if change is None:
        return None
    text = f"{change:+,.2f}"
    if quote["change_pct"] is not None:
        text += f" ({quote['change_pct']:+.2f}%)"
    return text


def _chart(quote, filings):
    history = quote["history"]
    fig = go.Figure(go.Scatter(
        x=[bar["date"] for bar in history], y=[bar["close"] for bar in history],
        mode="lines", name="Daily close", line={"color": theme.INK, "width": 1.8},
        customdata=[[bar[k] for k in ("open", "high", "low", "volume")] for bar in history],
        hovertemplate=("%{x|%b %d, %Y}<br>Close %{y:,.2f}<br>Open %{customdata[0]:,.2f}"
                       "<br>High %{customdata[1]:,.2f}<br>Low %{customdata[2]:,.2f}"
                       "<br>Volume %{customdata[3]:,}<extra></extra>"),
    ))
    for date in sorted({str(f["filing_date"])[:10] for f in filings if f["form"] == "10-K"}):
        if history[0]["date"] <= date <= history[-1]["date"]:
            fig.add_vline(x=date, line_width=1.5, line_dash="dot", line_color=theme.LABELS["Potential substantive revision"][1])
            fig.add_annotation(x=date, y=1, yref="paper", text=f"10-K filed {theme.fmt_date(date)}", showarrow=False,
                               yanchor="bottom", font={"size": 12, "color": theme.MUTED})
    theme.plotly_layout(fig, 420)
    fig.update_layout(xaxis_title=None, yaxis_title=f"Close ({quote['currency']})" if quote["currency"] else "Close",
                      hovermode="x unified", showlegend=False)
    return fig


def _prices(repo, watchlist, period, ticker, markers):
    refresh = st.button("Refresh Prices")
    quotes = {}
    for symbol in watchlist:
        try:
            quote = market.get_stock_price(symbol, period, repo=repo, refresh=refresh)
        except (market.MarketError, ValueError) as exc:
            st.warning(str(exc))
            continue
        quotes[symbol] = quote
        for warning in quote["warnings"]:
            st.warning(f"{symbol}: {warning}")
    cards = list(quotes.values())
    for start in range(0, len(cards), 4):
        for column, quote in zip(st.columns(min(4, len(cards) - start)), cards[start:start + 4]):
            column.metric(quote["ticker"], price_text(quote["price"], quote["currency"]), _delta(quote))
    if not quotes:
        return
    st.dataframe([{
        "Ticker": q["ticker"], "Currency": q["currency"], "Price": q["price"],
        "Daily change": q["change_abs"], "Change (%)": q["change_pct"], "Volume": q["volume"],
        "Market cap": q["market_cap"], "Day low": q["day_low"], "Day high": q["day_high"],
        "52-week low": q["year_low"], "52-week high": q["year_high"], "As of (UTC)": q["as_of_utc"],
        "Quote basis": q["as_of_basis"], "Source": q["source"], "Cache": q["cache"],
    } for q in cards], use_container_width=True, hide_index=True)

    quote = quotes.get(ticker)
    if not quote or not quote["history"]:
        return
    filings = []
    if markers and repo is not None:
        try:
            filings = repo.filings(ticker)
        except Exception:
            st.warning("Could not load filing dates from the database.")
    st.markdown(f"#### {ticker} daily close")
    st.plotly_chart(_chart(quote, filings), use_container_width=True)
    st.caption("Yahoo Finance quotes may be delayed. Filing dates are shown for timeline context only and do not establish a cause for price movements.")


def render(repo):
    theme.page_header("Stock prices",
                      "Daily closes for your watchlist, with the dates each 10-K was filed. "
                      "The filing dates are context only; they do not explain price moves.")
    stored = []
    if repo is not None:
        try:
            stored = [company["ticker"] for company in repo.companies()]
        except Exception:
            st.warning("The database watchlist is unavailable. You can still add a ticker.")
    else:
        st.warning("Database unavailable. You can look up prices without saving snapshots.")

    # Keep selections in separate session keys so navigation between app views preserves them.
    state = st.session_state
    custom = state.setdefault("market_custom", [])
    prior = state.get("market_stored", [])
    selected = list(state.get("market_selected", []))
    options = sorted(set(stored) | set(custom) | set(selected))
    newly_stored = [symbol for symbol in stored if symbol not in prior and symbol not in selected]
    selected.extend(newly_stored)
    state["market_stored"] = stored
    with st.form("market_add_form", clear_on_submit=True):
        entry = st.text_input("Add a ticker", placeholder="MSFT")
        add = st.form_submit_button("Add to watchlist")
    if add:
        try:
            added = market.normalize_ticker(entry)
        except ValueError as exc:
            st.warning(str(exc))
        else:
            if added not in custom:
                custom.append(added)
            options = sorted(set(options) | {added})
            if added not in selected:
                selected.append(added)
    if newly_stored or add or "market_widget" not in state:
        state["market_widget"] = selected
    watchlist = st.multiselect("Watchlist", options, key="market_widget")
    state["market_selected"] = list(watchlist)
    if not watchlist:
        st.info("Select or add a ticker to view market data.")
        return

    first, second, third = st.columns(3)
    ticker = first.selectbox("Chart ticker", watchlist)
    period = second.selectbox("History", list(market.PERIOD_MONTHS), index=3, format_func=str.upper)
    interval = third.selectbox("Auto-refresh", [None, 120, 300, 900],
                               format_func=lambda secs: f"{secs // 60} minutes" if secs else "Off")
    markers = st.checkbox("Show stored 10-K filing dates", value=True)

    @st.fragment(run_every=interval)
    def watch_prices():
        _prices(repo, watchlist, period, ticker, markers)

    watch_prices()
