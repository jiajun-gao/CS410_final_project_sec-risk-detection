import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  ArrowDownRight,
  ArrowUpRight,
  CalendarDays,
  Check,
  ChevronDown,
  Clock3,
  Database,
  FileText,
  LoaderCircle,
  Plus,
  RefreshCw,
  Settings2,
  TrendingUp,
  X,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { request } from './api';
import { date, number, utcTime, type Catalog, type MarketBar, type MarketResponse } from './types';

const PERIODS = ['1d', '1w', '1m', '3m', '6m', '1y', '2y'] as const;
type Period = (typeof PERIODS)[number];
interface Preferences {
  watchlist: string[];
  known: string[];
  ticker: string;
  period: Period;
  interval: number;
  markers: boolean;
}
function preferences(): Preferences {
  const fallback = {
    watchlist: [],
    known: [],
    ticker: '',
    period: '1y' as const,
    interval: 0,
    markers: true,
  };
  try {
    const saved = JSON.parse(localStorage.getItem('riskdiff.market.v1') || 'null');
    return saved && Array.isArray(saved.watchlist) && Array.isArray(saved.known)
      ? {
          ...fallback,
          ...saved,
          watchlist: saved.watchlist
            .filter((s: unknown) => typeof s === 'string' && /^[A-Z0-9][A-Z0-9.-]{0,19}$/.test(s))
            .slice(0, 50),
          period: PERIODS.includes(saved.period) ? saved.period : '1y',
          interval: [0, 120, 300, 900].includes(saved.interval) ? saved.interval : 0,
        }
      : fallback;
  } catch {
    return fallback;
  }
}
const compactNumber = (value: number | null) =>
  value == null
    ? '—'
    : Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 2 }).format(value);
const timestamp = (value: string) =>
  new Date(value.length === 10 ? value + 'T12:00:00Z' : value).getTime();

export function MarketPage({
  active,
  catalog,
  company,
}: {
  active: boolean;
  catalog: Catalog | null;
  company: string;
}) {
  const [prefs, setPrefs] = useState(preferences);
  const [payload, setPayload] = useState<MarketResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [entry, setEntry] = useState('');
  const [reload, setReload] = useState(0);
  const refreshNext = useRef(false);
  const busy = useRef(false);
  const stored = useMemo(
    () =>
      catalog?.companies
        .filter((c) => c.filings.some((f) => f.revision))
        .map((c) => c.ticker)
        .sort() || [],
    [catalog],
  );
  const storedKey = stored.join(',');
  const watchlistKey = prefs.watchlist.join(',');
  const quote = payload?.quotes.find(
    (item) => item.ticker === prefs.ticker && item.period === prefs.period,
  );
  const intraday = prefs.period === '1d' || prefs.period === '1w';
  const chartData = useMemo(
    () => quote?.history.map((bar) => ({ ...bar, timestamp: timestamp(bar.date) })) || [],
    [quote],
  );
  const storedFilings = payload?.filings[prefs.ticker] || [];
  const filingMarkers = [
    ...new Set(
      storedFilings.filter((f) => f.form === '10-K').map((f) => f.filing_date.slice(0, 10)),
    ),
  ]
    .map((day) => {
      const matching = quote?.history.find(
        (bar) => (bar.session_date || bar.date.slice(0, 10)) === day,
      );
      return {
        day,
        timestamp: intraday ? (matching ? timestamp(matching.date) : null) : timestamp(day),
        filing: storedFilings.find((f) => f.filing_date.startsWith(day))!,
      };
    })
    .filter(
      (marker) =>
        marker.timestamp !== null &&
        chartData.length &&
        marker.timestamp >= chartData[0].timestamp &&
        marker.timestamp <= chartData.at(-1)!.timestamp,
    );

  useEffect(() => {
    setPrefs((previous) => {
      const added = stored.filter((symbol) => !previous.known.includes(symbol));
      return {
        ...previous,
        known: stored,
        watchlist: [...new Set([...previous.watchlist, ...added])].slice(0, 50),
        ticker: previous.ticker || (stored.includes(company) ? company : stored[0] || ''),
      };
    });
    // New stored companies are included; intentionally removed symbols stay removed.
  }, [storedKey]);
  useEffect(() => {
    if (prefs.watchlist.includes(company)) setPrefs((p) => ({ ...p, ticker: company }));
  }, [company]);
  useEffect(() => {
    try {
      localStorage.setItem('riskdiff.market.v1', JSON.stringify(prefs));
    } catch {
      /* The watchlist remains available for the current tab. */
    }
  }, [prefs]);
  useEffect(() => {
    if (!active || !prefs.watchlist.length) return;
    const abort = new AbortController();
    busy.current = true;
    setLoading(true);
    setError('');
    const refresh = refreshNext.current;
    refreshNext.current = false;
    request<MarketResponse>('/market/quotes', {
      method: 'POST',
      signal: abort.signal,
      body: JSON.stringify({ tickers: prefs.watchlist, period: prefs.period, refresh }),
    })
      .then((value) => {
        if (!abort.signal.aborted) setPayload(value);
      })
      .catch((error) => {
        if (!abort.signal.aborted) setError(error.message);
      })
      .finally(() => {
        if (!abort.signal.aborted) {
          setLoading(false);
          busy.current = false;
        }
      });
    return () => {
      abort.abort();
      busy.current = false;
    };
  }, [active, watchlistKey, prefs.period, reload]);
  useEffect(() => {
    if (!active || !prefs.interval) return;
    const timer = window.setInterval(() => {
      if (!busy.current && document.visibilityState === 'visible') {
        refreshNext.current = true;
        setReload((value) => value + 1);
      }
    }, prefs.interval * 1000);
    return () => window.clearInterval(timer);
  }, [active, prefs.interval]);

  function addTicker() {
    const symbol = entry.trim().toUpperCase();
    if (!/^[A-Z0-9][A-Z0-9.-]{0,19}$/.test(symbol)) {
      setError('Enter a ticker such as MSFT or BRK-B.');
      return;
    }
    if (prefs.watchlist.length >= 50 && !prefs.watchlist.includes(symbol)) {
      setError('This watchlist supports up to 50 symbols. Remove a symbol before adding another.');
      return;
    }
    setPrefs((previous) => ({
      ...previous,
      watchlist: [...new Set([...previous.watchlist, symbol])],
      ticker: symbol,
    }));
    setEntry('');
    setError('');
  }
  const removeTicker = (ticker: string) =>
    setPrefs((previous) => {
      const watchlist = previous.watchlist.filter((symbol) => symbol !== ticker);
      return {
        ...previous,
        watchlist,
        ticker: previous.ticker === ticker ? watchlist[0] || '' : previous.ticker,
      };
    });
  if (!active) return null;
  return (
    <main className="main-content workspace-page market-page" id="market-workspace" tabIndex={-1}>
      <section className="page-heading">
        <div>
          <div className="eyebrow title-eyebrow">
            <span />
            THE MARKET, IN CONTEXT
          </div>
          <h1>
            A wider view of the story<span>.</span>
          </h1>
          <p>
            Follow market prices alongside corporate disclosures, with clear sources and timestamps.
          </p>
        </div>
        <button
          className="button secondary"
          disabled={loading || !prefs.watchlist.length}
          onClick={() => {
            refreshNext.current = true;
            setReload((n) => n + 1);
          }}
        >
          <RefreshCw size={16} className={loading ? 'spin' : ''} />
          {loading ? 'Updating prices…' : 'Refresh prices'}
        </button>
      </section>
      {error && (
        <div className="notice error" role="alert">
          {error}
          <button className="text-button" onClick={() => setReload((n) => n + 1)}>
            Retry
          </button>
        </div>
      )}
      <section className="watchlist-control panel">
        <div>
          <span className="section-icon">
            <Activity size={19} />
          </span>
          <div>
            <h2>Your watchlist</h2>
            <p>Daily quotes. The selected chart range is independent.</p>
          </div>
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            addTicker();
          }}
        >
          <label className="sr-only" htmlFor="market-ticker">
            Add a ticker
          </label>
          <input
            id="market-ticker"
            placeholder="Add ticker, e.g. MSFT"
            value={entry}
            onChange={(e) => setEntry(e.target.value)}
            maxLength={20}
          />
          <button className="button primary" disabled={!entry.trim()}>
            <Plus size={16} />
            Add
          </button>
        </form>
        <details className="watchlist-picker">
          <summary>
            <Settings2 size={17} />
            <span>Manage</span>
            <ChevronDown size={14} />
          </summary>
          <div>
            {[...new Set([...stored, ...prefs.watchlist])].sort().map((symbol) => (
              <label key={symbol}>
                <input
                  type="checkbox"
                  checked={prefs.watchlist.includes(symbol)}
                  onChange={(e) =>
                    e.target.checked
                      ? setPrefs((p) => ({
                          ...p,
                          watchlist: [...p.watchlist, symbol].slice(0, 50),
                          ticker: p.ticker || symbol,
                        }))
                      : removeTicker(symbol)
                  }
                />
                {symbol}
              </label>
            ))}
          </div>
        </details>
      </section>
      {!!prefs.watchlist.length && (
        <section className="watchlist-strip" aria-label="Market watchlist">
          {prefs.watchlist.map((symbol) => {
            const q = payload?.quotes.find((item) => item.ticker === symbol);
            return (
              <article
                className={`watchlist-card ${prefs.ticker === symbol ? 'active' : ''}`}
                key={symbol}
              >
                <button
                  className="quote-select"
                  aria-label={`Chart ${symbol}`}
                  aria-pressed={prefs.ticker === symbol}
                  onClick={() => setPrefs((p) => ({ ...p, ticker: symbol }))}
                >
                  <span className="watchlist-symbol">
                    {symbol}
                    {prefs.ticker === symbol && <Check size={13} />}
                  </span>
                  <strong>
                    {q ? number(q.price) : '—'}
                    <small>{q?.currency || ''}</small>
                  </strong>
                  <span
                    className={
                      q?.change_pct == null ? 'neutral' : q.change_pct < 0 ? 'negative' : 'positive'
                    }
                  >
                    {q?.change_pct != null ? (
                      <>
                        {q.change_pct < 0 ? (
                          <ArrowDownRight size={14} />
                        ) : (
                          <ArrowUpRight size={14} />
                        )}
                        {number(q.change_pct)}% <small>daily</small>
                      </>
                    ) : (
                      <small>{loading ? 'Loading quote' : 'Quote unavailable'}</small>
                    )}
                  </span>
                </button>
                <button
                  className="remove-ticker icon-button"
                  aria-label={`Remove ${symbol}`}
                  onClick={() => removeTicker(symbol)}
                >
                  <X size={13} />
                </button>
              </article>
            );
          })}
        </section>
      )}
      {!prefs.watchlist.length ? (
        <div className="workspace-empty panel">
          <div className="empty-symbol">
            <TrendingUp size={34} />
          </div>
          <h2>Build your market perspective.</h2>
          <p>Add a ticker or select stored companies to follow prices alongside their filings.</p>
        </div>
      ) : (
        <>
          <section className="market-chart-panel panel">
            <header className="market-chart-heading">
              <div>
                <span className="eyebrow">{prefs.ticker} · MARKET OVERVIEW</span>
                <h2>
                  {number(quote?.price)} <small>{quote?.currency || ''}</small>
                </h2>
                <span
                  className={`quote-delta ${quote?.change_pct == null ? 'neutral' : quote.change_pct < 0 ? 'negative' : 'positive'}`}
                >
                  {quote?.change_abs != null
                    ? `${quote.change_abs >= 0 ? '+' : ''}${number(quote.change_abs)} (${number(quote.change_pct)}%)`
                    : 'Daily change unavailable'}
                  <small>vs. previous daily close</small>
                </span>
              </div>
              <div className="quote-source">
                <span>
                  <Clock3 size={14} />
                  {quote
                    ? utcTime(quote.as_of_utc)
                    : loading
                      ? 'Waiting for a quote'
                      : 'Quote unavailable'}
                </span>
                <span>
                  {quote?.as_of_basis || 'Daily quote metrics'} ·{' '}
                  {quote?.cache === 'live'
                    ? 'Provider response'
                    : quote?.cache || (loading ? 'Pending' : 'Unavailable')}
                </span>
              </div>
            </header>
            <div className="market-chart-controls">
              <div className="range-switch" role="group" aria-label="Chart history range">
                {PERIODS.map((period) => (
                  <button
                    key={period}
                    aria-pressed={prefs.period === period}
                    className={prefs.period === period ? 'active' : ''}
                    onClick={() => setPrefs((p) => ({ ...p, period }))}
                  >
                    {period.toUpperCase()}
                  </button>
                ))}
              </div>
              <div className="chart-options">
                <label>
                  <input
                    type="checkbox"
                    checked={prefs.markers}
                    onChange={(e) => setPrefs((p) => ({ ...p, markers: e.target.checked }))}
                  />
                  <CalendarDays size={14} />
                  10-K dates
                </label>
                <label>
                  <span className="sr-only">Auto-refresh</span>
                  <Clock3 size={14} />
                  <select
                    aria-label="Auto-refresh"
                    value={prefs.interval}
                    onChange={(e) => setPrefs((p) => ({ ...p, interval: Number(e.target.value) }))}
                  >
                    <option value={0}>Auto-refresh off</option>
                    {[120, 300, 900].map((value) => (
                      <option value={value} key={value}>
                        Every {value / 60} minutes
                      </option>
                    ))}
                  </select>
                </label>
              </div>
            </div>
            <div className="chart-resolution">
              <span>
                {prefs.period === '1d'
                  ? 'Latest trading session · 5-minute bars'
                  : prefs.period === '1w'
                    ? 'Latest five trading sessions · 30-minute bars'
                    : 'Daily closing prices'}
                {intraday ? ' · UTC' : ''}
              </span>
              {loading && (
                <span role="status">
                  <LoaderCircle size={14} className="spin" />
                  Updating chart
                </span>
              )}
            </div>
            <div
              className="price-chart"
              role="region"
              aria-label={`${prefs.ticker} ${prefs.period.toUpperCase()} price history`}
            >
              {quote && chartData.length ? (
                <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                  <AreaChart
                    data={chartData}
                    margin={{ top: 26, right: 24, left: 0, bottom: 12 }}
                    accessibilityLayer
                  >
                    <defs>
                      <linearGradient id="price-fill" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor="var(--accent)" stopOpacity={0.18} />
                        <stop offset="95%" stopColor="var(--accent)" stopOpacity={0.01} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid vertical={false} stroke="var(--line)" strokeDasharray="3 5" />
                    <XAxis
                      dataKey="timestamp"
                      type="number"
                      domain={['dataMin', 'dataMax']}
                      tickLine={false}
                      axisLine={false}
                      tick={{ fill: '#596980', fontSize: 12 }}
                      tickMargin={12}
                      minTickGap={45}
                      tickFormatter={(value) =>
                        new Intl.DateTimeFormat('en-US', {
                          ...(prefs.period === '1d'
                            ? { hour: '2-digit', minute: '2-digit' }
                            : { month: 'short', day: 'numeric' }),
                          timeZone: 'UTC',
                        }).format(new Date(value))
                      }
                    />
                    <YAxis
                      domain={['auto', 'auto']}
                      tickLine={false}
                      axisLine={false}
                      tick={{ fill: '#596980', fontSize: 12 }}
                      tickFormatter={(value) => number(value, 0)}
                      width={65}
                    />
                    <Tooltip
                      content={({ active: showing, payload: items }) => {
                        const bar = items?.[0]?.payload as
                          (MarketBar & { timestamp: number }) | undefined;
                        return showing && bar ? (
                          <div className="chart-tooltip">
                            <strong>{intraday ? utcTime(bar.date) : date(bar.date)}</strong>
                            <dl>
                              {[
                                ['Close', bar.close],
                                ['Open', bar.open],
                                ['High', bar.high],
                                ['Low', bar.low],
                                ['Volume', bar.volume],
                              ].map(([name, value]) => (
                                <div key={String(name)}>
                                  <dt>{name}</dt>
                                  <dd>
                                    {typeof value === 'number'
                                      ? number(value, name === 'Volume' ? 0 : 2)
                                      : '—'}
                                  </dd>
                                </div>
                              ))}
                            </dl>
                          </div>
                        ) : null;
                      }}
                    />
                    {prefs.markers &&
                      filingMarkers.map((marker) => (
                        <ReferenceLine
                          key={marker.day}
                          x={marker.timestamp!}
                          stroke="var(--accent)"
                          strokeDasharray="4 4"
                          label={{
                            value: '10-K',
                            position: 'insideTopRight',
                            fill: '#596980',
                            fontSize: 11,
                          }}
                        />
                      ))}
                    <Area
                      type="linear"
                      dataKey="close"
                      stroke="var(--accent)"
                      strokeWidth={2}
                      fill="url(#price-fill)"
                      isAnimationActive={false}
                      activeDot={{ r: 4, strokeWidth: 3, stroke: '#fff' }}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              ) : (
                <div className="chart-empty">
                  {loading ? <LoaderCircle size={28} className="spin" /> : <TrendingUp size={30} />}
                  <h3>{loading ? 'Loading market history' : 'No chart data available'}</h3>
                  <p>
                    {loading
                      ? 'Retrieving the selected range from the market provider.'
                      : 'A cached quote may still be available. Review the provider messages or try another range.'}
                  </p>
                </div>
              )}
            </div>
            <div className="market-facts">
              {[
                ['Volume', compactNumber(quote?.volume ?? null)],
                ['Market cap', compactNumber(quote?.market_cap ?? null)],
                ['Day range', `${number(quote?.day_low)} – ${number(quote?.day_high)}`],
                ['52-week range', `${number(quote?.year_low)} – ${number(quote?.year_high)}`],
              ].map(([name, value]) => (
                <div key={name}>
                  <span>{name}</span>
                  <strong>{value}</strong>
                </div>
              ))}
            </div>
          </section>
          <div className="market-context-grid">
            <section className="context-card panel">
              <span className="section-icon">
                <FileText size={19} />
              </span>
              <div>
                <h3>Disclosure timeline</h3>
                <p>
                  Filing dates provide context, not an explanation for price movements.
                  {intraday
                    ? ' Intraday markers represent the filing date, not the exact filing time.'
                    : ''}
                </p>
                {prefs.markers && filingMarkers.length ? (
                  <div className="filing-event-list">
                    {filingMarkers.map((marker) => (
                      <a
                        href={marker.filing.source_url}
                        key={marker.day}
                        target="_blank"
                        rel="noreferrer"
                      >
                        <span>10-K</span>
                        {date(marker.day)}
                        {intraday && <small>date only</small>}
                        <ArrowUpRight size={14} />
                      </a>
                    ))}
                  </div>
                ) : (
                  <small>
                    {prefs.markers
                      ? 'No stored filing dates within this chart range.'
                      : 'Filing date markers are hidden.'}
                  </small>
                )}
              </div>
            </section>
            <section className="context-card panel">
              <span className="section-icon">
                <Database size={19} />
              </span>
              <div>
                <h3>Know your data</h3>
                <p>{quote?.source || 'Yahoo Finance via yfinance'}. Quotes may be delayed.</p>
                <small>
                  Quote: {quote?.cache || 'unavailable'}
                  {intraday ? ` · History: ${quote?.history_cache || 'unavailable'}` : ''}
                </small>
                {intraday && <small>Last chart bar: {utcTime(quote?.history_as_of_utc)}</small>}
              </div>
            </section>
          </div>
          {!!payload && (
            <>
              <div className="market-warnings">
                {payload.warnings.map((warning, i) => (
                  <div className="notice warning" key={i}>
                    {warning}
                  </div>
                ))}
                {payload.errors
                  .filter((item) => prefs.watchlist.includes(item.ticker))
                  .map((item) => (
                    <div className="notice warning" key={item.ticker}>
                      {item.ticker}: {item.message}
                    </div>
                  ))}
                {payload.quotes
                  .filter((q) => prefs.watchlist.includes(q.ticker))
                  .flatMap((q) =>
                    q.warnings.map((warning, i) => (
                      <div className="notice warning" key={`${q.ticker}-${i}`}>
                        {q.ticker}: {warning}
                      </div>
                    )),
                  )}
              </div>
              <details className="quote-details panel">
                <summary>
                  Quote details <span>{payload.quotes.length} symbols</span>
                  <ChevronDown size={16} />
                </summary>
                <div
                  className="table-scroll"
                  tabIndex={0}
                  role="region"
                  aria-label="Detailed market quotes"
                >
                  <table>
                    <thead>
                      <tr>
                        {[
                          'Ticker',
                          'Price',
                          'Daily change',
                          'Change %',
                          'Volume',
                          'Market cap',
                          'Day low',
                          'Day high',
                          '52W low',
                          '52W high',
                          'As of (UTC)',
                          'Quote basis',
                          'Source',
                          'Cache',
                        ].map((name) => (
                          <th key={name}>{name}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {payload.quotes
                        .filter((q) => prefs.watchlist.includes(q.ticker))
                        .map((q) => (
                          <tr key={q.ticker}>
                            <th>{q.ticker}</th>
                            <td>
                              {number(q.price)} {q.currency}
                            </td>
                            <td>{number(q.change_abs)}</td>
                            <td>{number(q.change_pct)}%</td>
                            <td>{number(q.volume, 0)}</td>
                            <td>{number(q.market_cap, 0)}</td>
                            <td>{number(q.day_low)}</td>
                            <td>{number(q.day_high)}</td>
                            <td>{number(q.year_low)}</td>
                            <td>{number(q.year_high)}</td>
                            <td>{utcTime(q.as_of_utc)}</td>
                            <td>{q.as_of_basis}</td>
                            <td>{q.source}</td>
                            <td>{q.cache}</td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                </div>
              </details>
            </>
          )}
        </>
      )}
    </main>
  );
}
