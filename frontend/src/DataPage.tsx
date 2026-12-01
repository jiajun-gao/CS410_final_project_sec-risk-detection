import { useCallback, useEffect, useState } from 'react';
import {
  ArrowUpRight,
  CheckCheck,
  Copy,
  Database,
  FileCheck2,
  FileText,
  Layers2,
  LoaderCircle,
  RefreshCw,
  Search,
  ShieldCheck,
} from 'lucide-react';
import { request } from './api';
import { SourceDialog } from './SourceDialog';
import { date, utcTime, type DataStatus, type Extraction } from './types';

export function DataPage({
  active,
  externalRevision,
  onDataChanged,
  onAddCompany,
}: {
  active: boolean;
  externalRevision: number;
  onDataChanged: () => void;
  onAddCompany: () => void;
}) {
  const [data, setData] = useState<DataStatus | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');
  const [company, setCompany] = useState('all');
  const [status, setStatus] = useState('all');
  const [selectedId, setSelectedId] = useState('');
  const [source, setSource] = useState<Extraction | null>(null);
  const [sourceLoading, setSourceLoading] = useState(false);
  const [paragraphId, setParagraphId] = useState('');
  const [paragraphQuery, setParagraphQuery] = useState('');
  const [refreshing, setRefreshing] = useState(false);
  const [notice, setNotice] = useState('');
  const [editor, setEditor] = useState(false);
  const [revision, setRevision] = useState(0);
  const [limit, setLimit] = useState(25);
  const [copied, setCopied] = useState(false);
  const load = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError('');
    try {
      const value = await request<DataStatus>('/data/status', { signal });
      if (!signal?.aborted) setData(value);
    } catch (error) {
      if (!signal?.aborted) setError((error as Error).message);
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);
  useEffect(() => {
    if (!active) return;
    const abort = new AbortController();
    void load(abort.signal);
    return () => abort.abort();
  }, [active, load, revision, externalRevision]);
  useEffect(() => {
    if (!active || !selectedId) return;
    const abort = new AbortController();
    setSourceLoading(true);
    setSource(null);
    setCopied(false);
    setParagraphId('');
    setParagraphQuery('');
    request<Extraction>(`/filings/${encodeURIComponent(selectedId)}/extraction`, {
      signal: abort.signal,
    })
      .then((value) => {
        if (!abort.signal.aborted) setSource(value);
      })
      .catch((error) => {
        if (!abort.signal.aborted) setError(error.message);
      })
      .finally(() => {
        if (!abort.signal.aborted) setSourceLoading(false);
      });
    return () => abort.abort();
  }, [active, selectedId, revision, externalRevision]);
  useEffect(() => setLimit(25), [query, company, status]);
  async function reconnect() {
    setLoading(true);
    setError('');
    try {
      await request('/database/reconnect', { method: 'POST' });
      setRevision((value) => value + 1);
      onDataChanged();
    } catch (error) {
      setError((error as Error).message);
    } finally {
      setLoading(false);
    }
  }
  async function refreshFiling() {
    if (
      !source ||
      !window.confirm(
        `Download ${source.filing.filing_id} again and replace its stored extraction? Any manual database override will be replaced.`,
      )
    )
      return;
    setRefreshing(true);
    setError('');
    setNotice('');
    try {
      await request(`/filings/${encodeURIComponent(selectedId)}/refresh`, { method: 'POST' });
      setNotice(`${selectedId} was refreshed from EDGAR.`);
      setRevision((value) => value + 1);
      onDataChanged();
    } catch (error) {
      setError((error as Error).message);
    } finally {
      setRefreshing(false);
    }
  }
  if (!active) return null;
  const filings = (data?.filings || []).filter(
    (filing) =>
      (company === 'all' || filing.ticker === company) &&
      (status === 'all' || filing.extraction_status === status) &&
      `${filing.ticker} ${filing.company} ${filing.filing_id} ${filing.accession_number}`
        .toLowerCase()
        .includes(query.toLowerCase()),
  );
  const paragraphs = (source?.paragraphs || []).filter((p) =>
    `${p.id} ${p.text}`.toLowerCase().includes(paragraphQuery.toLowerCase()),
  );
  const paragraph = paragraphs.find((p) => p.id === paragraphId) || paragraphs[0];
  return (
    <main className="main-content workspace-page data-page" id="data-workspace" tabIndex={-1}>
      <section className="page-heading">
        <div>
          <div className="eyebrow title-eyebrow">
            <span />A CLEAR LINE TO THE SOURCE
          </div>
          <h1>
            Trust begins with provenance<span>.</span>
          </h1>
          <p>Inspect the filings, extraction checks, and evidence behind your workspace.</p>
        </div>
        <button
          className="button secondary"
          disabled={loading}
          onClick={() => setRevision((value) => value + 1)}
        >
          <RefreshCw size={16} className={loading ? 'spin' : ''} />
          Refresh inventory
        </button>
      </section>
      {error && (
        <div className="notice error" role="alert">
          {error}
          <button className="text-button" onClick={() => setRevision((value) => value + 1)}>
            Retry
          </button>
        </div>
      )}
      {notice && (
        <div className="notice success" role="status">
          <CheckCheck size={17} />
          {notice}
        </div>
      )}
      <div className="database-status panel">
        <div>
          <span className={`database-symbol ${data?.database ? 'connected' : ''}`}>
            <Database size={22} />
          </span>
          <div>
            <strong>
              {data?.database
                ? `Connected to ${data.database === 'sqlite' ? 'SQLite' : 'MySQL'}`
                : loading
                  ? 'Checking your repository'
                  : 'Database connection unavailable'}
            </strong>
            <p>
              {data?.database
                ? 'Filings, comparisons, market snapshots, and research logs share one repository.'
                : 'Bundled disclosure comparisons remain available. Reconnect to use research and stored sources.'}
            </p>
          </div>
        </div>
        <button className="button secondary" disabled={loading} onClick={() => void reconnect()}>
          <RefreshCw size={15} />
          Reconnect
        </button>
      </div>
      <section className="data-metrics" aria-label="Repository statistics">
        {[
          { key: 'companies', label: 'Companies', icon: Layers2 },
          { key: 'filings', label: 'Stored filings', icon: FileText },
          { key: 'comparisons', label: 'Comparisons', icon: FileCheck2 },
          { key: 'stock_snapshots', label: 'Market snapshots', icon: Database },
        ].map((metric) => (
          <article className="data-metric panel" key={metric.key}>
            <span>
              <metric.icon size={18} />
              {metric.label}
            </span>
            <strong>{data?.counts[metric.key]?.toLocaleString() ?? '—'}</strong>
            <small>Stored in your repository</small>
          </article>
        ))}
      </section>
      <section className="source-library panel">
        <header className="library-heading">
          <div>
            <h2>
              Source library <span className="count-pill">{data?.filings.length || 0}</span>
            </h2>
            <p>Original annual filings, with extraction status at a glance.</p>
          </div>
          <button className="button primary" onClick={onAddCompany}>
            <FileText size={16} />
            Add company
          </button>
        </header>
        <div className="library-filters">
          <label className="library-search">
            <Search size={16} />
            <input
              aria-label="Search stored filings"
              placeholder="Search company, filing, or accession…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </label>
          <label>
            <span className="sr-only">Stored company filter</span>
            <select
              aria-label="Stored company filter"
              value={company}
              onChange={(e) => setCompany(e.target.value)}
            >
              <option value="all">All companies</option>
              {data?.companies.map((c) => (
                <option key={c.ticker} value={c.ticker}>
                  {c.name} ({c.ticker})
                </option>
              ))}
            </select>
          </label>
          <label>
            <span className="sr-only">Extraction status filter</span>
            <select
              aria-label="Extraction status filter"
              value={status}
              onChange={(e) => setStatus(e.target.value)}
            >
              <option value="all">All extraction states</option>
              <option value="ok">Complete</option>
              <option value="uncertain">Needs review</option>
              <option value="manual">Manual</option>
              <option value="failed">Failed</option>
              <option value="missing">Missing</option>
            </select>
          </label>
        </div>
        <div
          className="table-scroll"
          tabIndex={0}
          role="region"
          aria-label="Stored filing inventory"
        >
          <table className="filing-table">
            <thead>
              <tr>
                <th>Company</th>
                <th>Filing</th>
                <th>Filed</th>
                <th>Passages</th>
                <th>Extraction</th>
                <th>
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {filings.slice(0, limit).map((filing) => (
                <tr
                  key={filing.filing_id}
                  className={selectedId === filing.filing_id ? 'selected' : ''}
                >
                  <td>
                    <div className="table-company">
                      <span className={`company-monogram company-${filing.ticker.toLowerCase()}`}>
                        {filing.ticker[0]}
                      </span>
                      <span>
                        <strong>{filing.ticker}</strong>
                        <small>{filing.company}</small>
                      </span>
                    </div>
                  </td>
                  <td>
                    <strong>{filing.fiscal_year}</strong>
                    <small>Form 10-K</small>
                  </td>
                  <td>{date(filing.filing_date)}</td>
                  <td>{filing.n_paragraphs?.toLocaleString() ?? '—'}</td>
                  <td>
                    <span className={`status-badge status-${filing.extraction_status}`}>
                      <i />
                      {(
                        {
                          ok: 'Complete',
                          uncertain: 'Needs review',
                          manual: 'Manual',
                          failed: 'Failed',
                          missing: 'Missing',
                        } as Record<string, string>
                      )[filing.extraction_status || ''] || 'Unknown'}
                    </span>
                  </td>
                  <td>
                    <button
                      className="inspect-button"
                      aria-label={`Inspect ${filing.filing_id}`}
                      onClick={() => {
                        setSelectedId(filing.filing_id);
                        setNotice('');
                        requestAnimationFrame(() =>
                          document.querySelector('.source-inspector')?.scrollIntoView({
                            block: 'start',
                            behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches
                              ? 'instant'
                              : 'smooth',
                          }),
                        );
                      }}
                    >
                      Inspect
                      <ArrowUpRight size={14} />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!filings.length && (
            <div className="inventory-empty">
              <FileSearchIcon />
              <h3>
                {data?.filings.length
                  ? 'No filings match these filters.'
                  : 'Your source library starts here.'}
              </h3>
              <p>
                {data?.filings.length
                  ? 'Adjust the company, extraction state, or search query.'
                  : 'Add a company from EDGAR or compare bundled filings to populate the connected repository.'}
              </p>
            </div>
          )}
        </div>
        <footer className="library-footer">
          <span>
            {Math.min(limit, filings.length)} of {filings.length} filings
          </span>
          {filings.length > limit && (
            <button className="text-button" onClick={() => setLimit((n) => n + 25)}>
              Show 25 more
            </button>
          )}
          <span>
            <ShieldCheck size={14} />
            Original sources retained
          </span>
        </footer>
      </section>
      {selectedId && (
        <section className="source-inspector panel" aria-label="Filing inspector">
          <header className="library-heading">
            <div>
              <span className="eyebrow">FILING INSPECTOR</span>
              <h2>{selectedId}</h2>
            </div>
            <div className="inspector-actions">
              <button
                className="button secondary"
                disabled={!source || refreshing}
                onClick={() => setEditor(true)}
              >
                <FileCheck2 size={16} />
                Verify extraction
              </button>
              <button
                className="button secondary"
                disabled={!source || refreshing}
                onClick={() => void refreshFiling()}
              >
                <RefreshCw size={15} className={refreshing ? 'spin' : ''} />
                {refreshing ? 'Refreshing…' : 'Refresh from EDGAR'}
              </button>
            </div>
          </header>
          {sourceLoading ? (
            <div className="inspector-loading" role="status">
              <LoaderCircle className="spin" />
              Loading source details
            </div>
          ) : (
            source && (
              <div className="inspector-body">
                <div className="provenance-grid">
                  <section>
                    <h3>
                      <ShieldCheck size={17} />
                      Document provenance
                    </h3>
                    <dl>
                      <div>
                        <dt>Period ended</dt>
                        <dd>{date(source.filing.fiscal_period_end)}</dd>
                      </div>
                      <div>
                        <dt>Filed</dt>
                        <dd>{date(source.filing.filing_date)}</dd>
                      </div>
                      <div>
                        <dt>Accession</dt>
                        <dd>{source.filing.accession_number}</dd>
                      </div>
                      <div>
                        <dt>Retrieved</dt>
                        <dd>{utcTime(source.filing.retrieved_at)}</dd>
                      </div>
                    </dl>
                    <div className="source-links">
                      <a href={source.filing.source_url} target="_blank" rel="noreferrer">
                        Primary SEC filing
                        <ArrowUpRight size={14} />
                      </a>
                      {source.filing.index_url && (
                        <a href={source.filing.index_url} target="_blank" rel="noreferrer">
                          Filing index
                          <ArrowUpRight size={14} />
                        </a>
                      )}
                    </div>
                    <label className="hash-label">Raw document SHA-256</label>
                    <div className="source-hash">
                      <code>
                        {source.filing.raw_sha256 || 'Not recorded for this stored source.'}
                      </code>
                      {source.filing.raw_sha256 && (
                        <button
                          className="icon-button"
                          aria-label={copied ? 'Checksum copied' : 'Copy checksum'}
                          onClick={() =>
                            void navigator.clipboard
                              .writeText(source.filing.raw_sha256!)
                              .then(() => setCopied(true))
                              .catch(() => setError('Clipboard access is unavailable.'))
                          }
                        >
                          {copied ? <CheckCheck size={14} /> : <Copy size={14} />}
                        </button>
                      )}
                    </div>
                  </section>
                  <section>
                    <h3>
                      <FileCheck2 size={17} />
                      Extraction health
                    </h3>
                    <div className="extraction-counts">
                      <div>
                        <strong>{source.meta.n_paragraphs.toLocaleString()}</strong>
                        <span>Passages</span>
                      </div>
                      <div>
                        <strong>{source.meta.section_chars.toLocaleString()}</strong>
                        <span>Characters</span>
                      </div>
                    </div>
                    <p className="extraction-method">
                      Status: {source.meta.status} · Method: {source.meta.method}
                    </p>
                    {source.meta.warnings.map((warning, i) => (
                      <div className="notice warning" key={i}>
                        {warning}
                      </div>
                    ))}
                    {(source.meta.notes || []).map((note, i) => (
                      <p className="source-note" key={i}>
                        {note}
                      </p>
                    ))}
                  </section>
                </div>
                <section className="passage-browser">
                  <div>
                    <h3>Read the extracted passages</h3>
                    <span>{paragraphs.length} matches</span>
                  </div>
                  <div className="passage-browser-controls">
                    <label className="library-search">
                      <Search size={15} />
                      <input
                        aria-label="Search extracted passages"
                        placeholder="Search source text or paragraph ID…"
                        value={paragraphQuery}
                        onChange={(e) => setParagraphQuery(e.target.value)}
                      />
                    </label>
                    <select
                      aria-label="Extracted paragraph"
                      value={paragraph?.id || ''}
                      onChange={(e) => setParagraphId(e.target.value)}
                    >
                      {paragraphs.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.id}
                        </option>
                      ))}
                    </select>
                  </div>
                  {paragraph ? (
                    <div
                      className="source-passage"
                      tabIndex={0}
                      role="region"
                      aria-label="Extracted passage text"
                    >
                      <span>
                        {paragraph.id} · {paragraph.n_words} words
                      </span>
                      {paragraph.heading && <h4>{paragraph.heading}</h4>}
                      <p>{paragraph.text}</p>
                    </div>
                  ) : (
                    <p className="source-note">No passages match your search.</p>
                  )}
                </section>
              </div>
            )
          )}
        </section>
      )}
      {editor && source && (
        <SourceDialog
          sources={[source]}
          onClose={() => setEditor(false)}
          onUpdated={() => {
            setRevision((n) => n + 1);
            onDataChanged();
          }}
        />
      )}
    </main>
  );
}

function FileSearchIcon() {
  return <FileText size={30} strokeWidth={1.4} />;
}
