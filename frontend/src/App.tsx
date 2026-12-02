import { lazy, Suspense, useEffect, useMemo, useState } from 'react';
import {
  ArrowDownToLine,
  ArrowLeftRight,
  ArrowUpRight,
  BookOpen,
  Building2,
  Check,
  CheckCheck,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronsUpDown,
  CircleHelp,
  Copy,
  Database,
  ExternalLink,
  FileCheck2,
  FileDiff,
  FileText,
  Filter,
  Layers2,
  LoaderCircle,
  Menu,
  MessageSquareText,
  PanelLeftClose,
  Plus,
  Search,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  TrendingUp,
  X,
} from 'lucide-react';
import { useWorkspace } from './useWorkspace';
import { Modal } from './Modal';
import { SourceDialog } from './SourceDialog';
import { DisclosureSummaryList } from './DisclosureSummaryCard';
import {
  DisclosureDiffDrawer,
  disclosureContext,
  type DisclosureContext,
} from './DisclosureDiffDrawer';
import './disclosure-comparison.css';
import { download, request } from './api';
import {
  LABELS,
  categoryName,
  date,
  heading,
  labelInfo,
  type Company,
  type ChangeRow,
  type Filing,
  type Label,
} from './types';

const ResearchPage = lazy(() =>
  import('./ResearchPage').then((module) => ({ default: module.ResearchPage })),
);
const MarketPage = lazy(() =>
  import('./MarketPage').then((module) => ({ default: module.MarketPage })),
);
const DataPage = lazy(() => import('./DataPage').then((module) => ({ default: module.DataPage })));
type WorkspaceView = 'comparison' | 'research' | 'market' | 'sources';
const viewFromHash = (): WorkspaceView => {
  const value = location.hash.slice(1);
  return ['research', 'market', 'sources'].includes(value)
    ? (value as WorkspaceView)
    : 'comparison';
};
const VIEW_LABELS = {
  comparison: 'Disclosure comparison',
  research: 'Research assistant',
  market: 'Market monitor',
  sources: 'Data & sources',
};

const badgeText = (label: Label) =>
  label === 'Potential substantive revision'
    ? 'Potential revision'
    : label === 'Uncertain match / needs review'
      ? 'Uncertain match'
      : label;
function Badge({ label }: { label: Label }) {
  return (
    <span className={`badge ${labelInfo(label).tone}`}>
      <i />
      {badgeText(label)}
    </span>
  );
}
function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <div className="brand">
      <span className="brand-mark">
        <Layers2 size={23} strokeWidth={1.5} />
      </span>
      {!compact && (
        <span>
          <strong>
            riskdiff<span className="brand-period">.</span>
          </strong>
          <small>DISCLOSURE INTELLIGENCE</small>
        </span>
      )}
    </div>
  );
}
function FilingSelect({
  label,
  value,
  records,
  onChange,
}: {
  label: string;
  value: string;
  records: Filing[];
  onChange: (value: string) => void;
}) {
  const selected = records.find((record) => record.filing_id === value);
  return (
    <label className="filing-select">
      <span className="filing-icon">
        <FileText size={20} strokeWidth={1.5} />
      </span>
      <span className="filing-select-text">
        <span className="eyebrow">{label}</span>
        <select aria-label={label} value={value} onChange={(event) => onChange(event.target.value)}>
          {records.map((record) => (
            <option key={record.filing_id} value={record.filing_id}>
              {record.fiscal_year} · 10-K
            </option>
          ))}
        </select>
        <span className="filing-date">
          Period ended {selected ? date(selected.fiscal_period_end) : '—'}
        </span>
      </span>
      <ChevronsUpDown size={15} />
    </label>
  );
}

export default function App() {
  const w = useWorkspace();
  const [view, setView] = useState<WorkspaceView>(viewFromHash);
  const [comparisonLayout, setComparisonLayout] = useState<'summary' | 'classic'>(() =>
    new URLSearchParams(location.search).get('comparison') === 'classic' ? 'classic' : 'summary',
  );
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [researchContext, setResearchContext] = useState<DisclosureContext | null>(null);
  const [visited, setVisited] = useState(() => new Set<WorkspaceView>([viewFromHash()]));
  const [dataVersion, setDataVersion] = useState(0);
  useEffect(() => {
    const navigate = () => {
      setView(viewFromHash());
      setSidebarOpen(false);
      window.scrollTo({ top: 0 });
    };
    window.addEventListener('hashchange', navigate);
    return () => window.removeEventListener('hashchange', navigate);
  }, []);
  useEffect(() => {
    setVisited((previous) => new Set([...previous, view]));
    document.title = `${VIEW_LABELS[view]} | Riskdiff`;
  }, [view]);
  const refreshWorkspace = () => {
    void w.loadCatalog();
    w.reloadSources();
    setDataVersion((n) => n + 1);
  };
  const [companySearch, setCompanySearch] = useState('');
  const [search, setSearch] = useState('');
  const [label, setLabel] = useState<Label | 'changes' | 'all'>('changes');
  const [category, setCategory] = useState('all');
  const [includeHeadings, setIncludeHeadings] = useState(true);
  const [selectedRank, setSelectedRank] = useState<number | null>(null);
  const [highlight, setHighlight] = useState(true);
  const [dialog, setDialog] = useState<
    'sources' | 'settings' | 'company' | 'help' | 'export' | null
  >(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [compact, setCompact] = useState(window.matchMedia('(max-width: 900px)').matches);
  const [copied, setCopied] = useState(false);
  const [companyQuery, setCompanyQuery] = useState('');
  const [fetching, setFetching] = useState(false);
  const [fetchError, setFetchError] = useState('');
  const [fetchWarnings, setFetchWarnings] = useState<string[]>([]);
  const [listLimit, setListLimit] = useState(50);
  const result = w.comparison?.result;
  const counts = result?.counts;
  const rows = useMemo(() => result?.rows || [], [result]);
  const categories = useMemo(
    () => Array.from(new Set(rows.flatMap((row) => row.risk_categories))).sort(),
    [rows],
  );
  const visible = useMemo(
    () =>
      rows.filter(
        (row) =>
          (label === 'all' ||
            (label === 'changes' ? row.label !== 'Unchanged' : row.label === label)) &&
          (category === 'all' || row.risk_categories.includes(category)) &&
          (includeHeadings || (row.new || row.old)?.kind !== 'heading') &&
          (!search ||
            `${row.old?.text || ''} ${row.new?.text || ''} ${heading(row)}`
              .toLowerCase()
              .includes(search.toLowerCase())),
      ),
    [rows, label, category, includeHeadings, search],
  );
  const selected = visible.find((row) => row.rank === selectedRank) || visible[0];
  const selectedIndex = selected ? visible.indexOf(selected) : -1;
  const changes = rows.filter((row) => row.label !== 'Unchanged').length;
  useEffect(
    () => setDrawerOpen(false),
    [rows, label, category, search, includeHeadings, view, w.comparing],
  );
  const askAboutChange = (row: ChangeRow) => {
    if (!result) return;
    setDrawerOpen(false);
    setResearchContext(disclosureContext(row, result));
    location.hash = 'research';
  };
  const changeLayout = (layout: 'summary' | 'classic') => {
    setComparisonLayout(layout);
    setDrawerOpen(false);
    const url = new URL(location.href);
    url.searchParams.set('comparison', layout);
    history.replaceState(null, '', url);
  };
  const companyList =
    w.catalog?.companies.filter((company) =>
      `${company.ticker} ${company.name}`.toLowerCase().includes(companySearch.toLowerCase()),
    ) || [];

  useEffect(() => {
    setSelectedRank(
      rows.find((row) => row.label === 'Potential substantive revision')?.rank ??
        rows[0]?.rank ??
        null,
    );
    setSearch('');
    setLabel('changes');
    setCategory('all');
    setListLimit(50);
  }, [rows]);
  useEffect(() => {
    setListLimit(50);
  }, [label, category, search, includeHeadings]);
  useEffect(() => {
    setCopied(false);
  }, [selected?.rank, result]);
  useEffect(() => {
    const media = window.matchMedia('(max-width: 900px)');
    const update = () => setCompact(media.matches);
    media.addEventListener('change', update);
    return () => media.removeEventListener('change', update);
  }, []);
  useEffect(() => {
    const list = document.querySelector<HTMLElement>('.change-list');
    const item = list?.querySelector<HTMLElement>('.change-item.active');
    if (!list || !item) return;
    const bounds = list.getBoundingClientRect(),
      target = item.getBoundingClientRect();
    if (window.innerWidth <= 680) {
      if (target.left < bounds.left || target.right > bounds.right)
        list.scrollLeft += target.left - bounds.left;
    } else if (target.top < bounds.top || target.bottom > bounds.bottom)
      list.scrollTop += target.top - bounds.top;
  }, [selected?.rank, listLimit, result]);
  useEffect(() => {
    if (!compact || !sidebarOpen) return;
    document.querySelector<HTMLButtonElement>('.mobile-close')?.focus();
    const escape = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !document.querySelector('dialog[open]')) {
        setSidebarOpen(false);
        requestAnimationFrame(() =>
          document.querySelector<HTMLButtonElement>('.mobile-menu')?.focus(),
        );
      }
    };
    window.addEventListener('keydown', escape);
    return () => window.removeEventListener('keydown', escape);
  }, [compact, sidebarOpen]);
  useEffect(() => {
    const findCompany = (event: KeyboardEvent) => {
      if (
        event.key !== '/' ||
        event.ctrlKey ||
        event.metaKey ||
        event.altKey ||
        (event.target instanceof HTMLElement &&
          (['INPUT', 'TEXTAREA', 'SELECT'].includes(event.target.tagName) ||
            event.target.isContentEditable)) ||
        document.querySelector('dialog[open]')
      )
        return;
      event.preventDefault();
      setSidebarOpen(true);
      window.setTimeout(
        () =>
          document.querySelector<HTMLInputElement>('input[aria-label="Find a company"]')?.focus(),
        0,
      );
    };
    window.addEventListener('keydown', findCompany);
    return () => window.removeEventListener('keydown', findCompany);
  }, []);

  const selectCompany = (company: Company) => {
    w.selectCompany(company.ticker);
    setSidebarOpen(false);
  };
  const selectNeighbor = (offset: number) => {
    const row = visible[selectedIndex + offset];
    if (row) {
      setSelectedRank(row.rank);
      setListLimit((limit) => Math.max(limit, selectedIndex + offset + 1));
    }
  };
  async function fetchCompany() {
    setFetching(true);
    setFetchError('');
    try {
      const fetched = await request<{ filings: Filing[]; warnings: string[] }>('/companies/fetch', {
        method: 'POST',
        body: JSON.stringify({ query: companyQuery.trim() }),
      });
      if (!fetched.filings.length) {
        setFetchError('No annual Form 10-K filings were found for this company.');
        return;
      }
      await w.loadCatalog();
      setDataVersion((n) => n + 1);
      w.selectCompany(fetched.filings[0].ticker);
      setFetchWarnings(fetched.warnings);
      setDialog(null);
      setSidebarOpen(false);
      setCompanyQuery('');
    } catch (error) {
      setFetchError((error as Error).message);
    } finally {
      setFetching(false);
    }
  }
  async function copyPassage() {
    if (!selected || !result) return;
    try {
      await navigator.clipboard.writeText(
        `${heading(selected)}\n\n${result.old_filing.fiscal_year}\n${selected.old?.text || '(No matched passage)'}\n\n${result.new_filing.fiscal_year}\n${selected.new?.text || '(No matched passage)'}\n\nSources:\n${result.old_filing.source_url}\n${result.new_filing.source_url}`,
      );
      setCopied(true);
    } catch {
      w.setError('Clipboard access was denied. You can export the comparison instead.');
    }
  }

  return (
    <div className="app-shell">
      <a
        className="skip-link"
        href={view === 'sources' ? '#data-workspace' : `#${view}-workspace`}
        onClick={(event) => {
          event.preventDefault();
          document.querySelector<HTMLElement>('main:not([hidden])')?.focus();
        }}
      >
        Skip to workspace
      </a>
      {sidebarOpen && (
        <button
          className="sidebar-scrim"
          aria-label="Close navigation"
          onClick={() => setSidebarOpen(false)}
        />
      )}
      <aside
        className={`sidebar ${sidebarOpen ? 'is-open' : ''}`}
        aria-label="Workspace navigation"
        inert={compact && !sidebarOpen}
      >
        <div className="sidebar-brand">
          <Brand />
          <button
            className="icon-button mobile-close"
            aria-label="Close navigation"
            onClick={() => setSidebarOpen(false)}
          >
            <PanelLeftClose size={18} />
          </button>
        </div>
        <div className="workspace-switch">
          <span className="workspace-avatar">
            <Building2 size={16} />
          </span>
          <span>
            <strong>Research workspace</strong>
            <small>Personal workspace</small>
          </span>
          <span className="workspace-version">01</span>
        </div>
        <p className="nav-caption">WORKSPACE</p>
        <nav className="primary-nav">
          {(
            [
              { key: 'comparison', icon: FileDiff },
              { key: 'research', icon: MessageSquareText },
              { key: 'market', icon: TrendingUp },
              { key: 'sources', icon: Database },
            ] as const
          ).map((item) => (
            <a
              key={item.key}
              className={`nav-item ${view === item.key ? 'active' : ''}`}
              href={`#${item.key}`}
              aria-current={view === item.key ? 'page' : undefined}
              onClick={() => setSidebarOpen(false)}
            >
              <item.icon size={18} />
              <span>{VIEW_LABELS[item.key]}</span>
              {view === item.key && <span className="active-dot" />}
            </a>
          ))}
        </nav>
        <div className="company-section">
          <div className="nav-caption caption-row">
            <span>YOUR COMPANIES</span>
            <span>{w.catalog?.companies.length || '—'}</span>
          </div>
          <label className="company-search">
            <Search size={15} />
            <input
              aria-label="Find a company"
              placeholder="Find a company…"
              value={companySearch}
              onChange={(event) => setCompanySearch(event.target.value)}
            />
            <kbd>/</kbd>
          </label>
          <div className="company-list">
            {companyList.map((company) => (
              <button
                key={company.ticker}
                className={`company-row ${w.ticker === company.ticker ? 'active' : ''}`}
                onClick={() => selectCompany(company)}
                aria-pressed={w.ticker === company.ticker}
              >
                <span className={`company-monogram company-${company.ticker.toLowerCase()}`}>
                  {company.ticker.slice(0, 1)}
                </span>
                <span className="company-row-label">
                  <strong>
                    {company.name.replace(/ Corporation| Inc\.| Inc|\.com| & Co\./g, '')}
                  </strong>
                  <small>{company.ticker}</small>
                </span>
                <span className="filing-count">{company.filings.length}</span>
              </button>
            ))}
          </div>
          {!companyList.length && !w.loading && (
            <p className="muted small company-empty">No matching companies.</p>
          )}
          <button
            className="add-company"
            onClick={() => {
              setDialog('company');
              setFetchError('');
            }}
          >
            <Plus size={16} />
            Add from EDGAR
          </button>
        </div>
        <div className="sidebar-bottom">
          <div className="sidebar-note">
            <ShieldCheck size={18} />
            <div>
              <strong>Evidence comes first.</strong>
              <p>Every change connects back to its original disclosure.</p>
            </div>
          </div>
          <button className="help-button" onClick={() => setDialog('help')}>
            <CircleHelp size={17} />
            <span>Workspace guide</span>
            <span className="version-tag">PREVIEW</span>
          </button>
          <div className="workspace-owner">
            <span className="owner-avatar">R</span>
            <div>
              <strong>Disclosure research</strong>
              <small>Local workspace</small>
            </div>
            <span className="connection-dot" title="Local workspace" />
          </div>
        </div>
      </aside>

      <div className="main-shell" inert={compact && sidebarOpen}>
        <header className="topbar">
          <div className="breadcrumb">
            <button
              className="icon-button mobile-menu"
              aria-label="Open navigation"
              onClick={() => setSidebarOpen(true)}
            >
              <Menu size={20} />
            </button>
            <span>Workspace</span>
            <ChevronRight size={13} />
            <strong>{VIEW_LABELS[view]}</strong>
          </div>
          <div className="topbar-right">
            <span className="data-label">
              <span />
              SEC filing data
            </span>
            <div className="topbar-divider" />
            <button
              className="icon-button"
              aria-label="Open workspace guide"
              onClick={() => setDialog('help')}
            >
              <CircleHelp size={18} />
            </button>
            <span className="top-avatar">R</span>
          </div>
        </header>
        <main
          id="comparison-workspace"
          className="main-content"
          hidden={view !== 'comparison'}
          tabIndex={-1}
        >
          <div className="sr-only" role="status" aria-live="polite">
            {w.comparing
              ? 'Comparing filings.'
              : result
                ? `Comparison ready. ${changes} changed passages across ${rows.length} aligned rows.`
                : ''}
          </div>
          <section className="page-heading">
            <div>
              <div className="eyebrow title-eyebrow">
                <span />
                THE DISCLOSURE WORKSPACE
              </div>
              <h1>
                Clarity in every change<span>.</span>
              </h1>
              <p>Compare the language. Follow the evidence. See what deserves a closer look.</p>
            </div>
            <button
              className="button secondary export-button"
              disabled={!w.comparison || w.comparing}
              onClick={() => setDialog('export')}
            >
              <ArrowDownToLine size={16} />
              Export comparison
              <ChevronDown size={14} />
            </button>
          </section>

          {w.error && (
            <div className="notice error" role="alert">
              <span>{w.error}</span>
              <button
                className="text-button"
                onClick={() => {
                  void w.loadCatalog();
                  w.reloadSources();
                }}
              >
                Retry
              </button>
              <button
                className="icon-button"
                aria-label="Dismiss error"
                onClick={() => w.setError('')}
              >
                <X size={16} />
              </button>
            </div>
          )}
          {fetchWarnings.map((warning, i) => (
            <div className="notice warning" key={i}>
              {warning}
            </div>
          ))}
          {w.catalog?.warnings.map((warning, i) => (
            <div className="notice neutral" key={i}>
              {warning}
            </div>
          ))}

          <section className="comparison-config panel" aria-label="Comparison configuration">
            <div className="issuer-row">
              <div className="issuer-identity">
                <span className={`issuer-monogram company-${w.ticker.toLowerCase()}`}>
                  {w.ticker.slice(0, 1)}
                </span>
                <div>
                  <h2>
                    {w.company?.name || 'Loading workspace…'}
                    <span className="ticker-pill">{w.ticker}</span>
                  </h2>
                  <p>
                    Annual disclosures <span>·</span> Item 1A — Risk Factors
                  </p>
                </div>
              </div>
              <button
                className="source-check"
                aria-label={w.uncertain ? 'Review source extraction' : 'Inspect source extraction'}
                disabled={!w.sources}
                onClick={() => setDialog('sources')}
              >
                <CheckCheck size={16} />
                <span>
                  {w.sourceLoading
                    ? 'Checking sources'
                    : w.uncertain
                      ? 'Review source extraction'
                      : 'Inspect source extraction'}
                </span>
                <ArrowUpRight size={14} />
              </button>
            </div>
            <div className="config-row">
              <div className="filing-pair">
                <FilingSelect
                  label="Earlier filing"
                  records={w.company?.filings || []}
                  value={w.oldId}
                  onChange={w.setOldId}
                />
                <span className="filing-connector">
                  <ArrowLeftRight size={17} />
                </span>
                <FilingSelect
                  label="Later filing"
                  records={w.company?.filings || []}
                  value={w.newId}
                  onChange={w.setNewId}
                />
              </div>
              <div className="comparison-actions">
                <button
                  className="settings-button"
                  aria-label={
                    w.settings.method === 'tfidf'
                      ? 'TF-IDF alignment'
                      : w.settings.method === 'literal'
                        ? 'Literal matching'
                        : 'MiniLM alignment'
                  }
                  onClick={() => setDialog('settings')}
                >
                  <SlidersHorizontal size={16} />
                  <span>
                    {w.settings.method === 'tfidf'
                      ? 'TF-IDF alignment'
                      : w.settings.method === 'literal'
                        ? 'Literal matching'
                        : 'MiniLM alignment'}
                  </span>
                  <ChevronDown size={14} />
                </button>
                <button
                  className="button primary compare-button"
                  disabled={
                    w.invalidPair ||
                    w.comparing ||
                    w.sourceLoading ||
                    (w.uncertain && !w.acceptUncertain)
                  }
                  onClick={() => void w.run()}
                >
                  {w.comparing ? (
                    <LoaderCircle size={17} className="spin" />
                  ) : (
                    <FileDiff size={17} />
                  )}
                  {w.comparing ? 'Comparing filings…' : 'Compare filings'}
                </button>
              </div>
            </div>
            {w.sources && w.invalidPair && (
              <div className="config-note warning">
                Choose two usable filings from the same company, with the earlier period first.
              </div>
            )}
            {w.uncertain && (
              <label className="config-note warning check-row">
                <input
                  type="checkbox"
                  checked={w.acceptUncertain}
                  onChange={(event) => w.setAcceptUncertain(event.target.checked)}
                />
                I have checked the source previews and accept the uncertain extraction.
              </label>
            )}
            {w.staleSettings && (
              <div className="config-note">
                Settings changed. Select Compare filings to update the results below.
              </div>
            )}
          </section>

          <section className="metric-grid" aria-label="Comparison summary">
            {[
              {
                name: 'Potential additions',
                key: 'Potential addition',
                icon: Plus,
                tone: 'added',
                detail: 'Newly disclosed passages',
              },
              {
                name: 'Potential revisions',
                key: 'Potential substantive revision',
                icon: FileDiff,
                tone: 'revised',
                detail: 'Substantive wording changes',
              },
              {
                name: 'Potential deletions',
                key: 'Potential deletion',
                icon: FileText,
                tone: 'deleted',
                detail: 'No matching later passage',
              },
              {
                name: 'Unchanged passages',
                key: 'Unchanged',
                icon: FileCheck2,
                tone: 'unchanged',
                detail: 'Consistent across both filings',
              },
            ].map((item) => (
              <button
                className={`metric-card ${item.tone} ${label === item.key ? 'selected' : ''}`}
                key={item.key}
                disabled={!result}
                onClick={() => setLabel(item.key as Label)}
              >
                <span className="metric-top">
                  <span>{item.name}</span>
                  <span className="metric-icon">
                    <item.icon size={17} strokeWidth={1.6} />
                  </span>
                </span>
                <strong className={w.comparing ? 'metric-loading' : ''}>
                  {counts ? counts[item.key as Label].toLocaleString() : '—'}
                </strong>
                <span className="metric-detail">{item.detail}</span>
              </button>
            ))}
          </section>

          <section
            className="review-section"
            aria-label="Disclosure changes"
            aria-busy={w.comparing}
          >
            <div className="section-heading">
              <div>
                <h2>
                  Changes, in context <span className="count-pill">{result ? changes : '—'}</span>
                </h2>
                <p>
                  {comparisonLayout === 'summary'
                    ? 'Scan the changes. Open a passage for the full comparison.'
                    : 'Review the passages that changed, with both filings side by side.'}
                </p>
              </div>
              <div className="comparison-layout-switch" aria-label="Comparison layout">
                <button
                  aria-pressed={comparisonLayout === 'summary'}
                  onClick={() => changeLayout('summary')}
                >
                  Summary view
                </button>
                <button
                  aria-pressed={comparisonLayout === 'classic'}
                  onClick={() => changeLayout('classic')}
                >
                  Classic view
                </button>
              </div>
            </div>
            {result && (
              <div className="change-distribution" aria-label="Distribution of comparison labels">
                {LABELS.map((item) =>
                  counts?.[item.label] ? (
                    <button
                      key={item.label}
                      className={item.tone}
                      style={{ flexGrow: counts[item.label] }}
                      title={`${item.label}: ${counts[item.label]}`}
                      aria-label={`Filter ${item.label}: ${counts[item.label]}`}
                      onClick={() => setLabel(item.label)}
                    />
                  ) : null,
                )}
              </div>
            )}
            <div className="filter-bar">
              <div className="label-filters" aria-label="Filter by change type">
                <button
                  className={label === 'changes' ? 'active' : ''}
                  onClick={() => setLabel('changes')}
                >
                  All changes <span>{result ? changes : '—'}</span>
                </button>
                {LABELS.map((item) => (
                  <button
                    key={item.label}
                    className={label === item.label ? 'active' : ''}
                    onClick={() => setLabel(item.label)}
                  >
                    <i className={`filter-dot ${item.tone}`} />
                    {item.short}
                    <span>{counts?.[item.label] ?? '—'}</span>
                  </button>
                ))}
              </div>
            </div>
            {comparisonLayout === 'summary' ? (
              <div className="disclosure-overview panel" aria-busy={w.comparing}>
                <div className="disclosure-filter-tools">
                  <label className="change-search">
                    <Search size={16} />
                    <input
                      aria-label="Search passages"
                      placeholder="Search passages…"
                      value={search}
                      onChange={(event) => setSearch(event.target.value)}
                    />
                    {search && (
                      <button
                        className="icon-button"
                        aria-label="Clear passage search"
                        onClick={() => setSearch('')}
                      >
                        <X size={14} />
                      </button>
                    )}
                  </label>
                  <label className="category-filter">
                    <Filter size={14} />
                    <select
                      aria-label="Risk category"
                      value={category}
                      onChange={(event) => setCategory(event.target.value)}
                    >
                      <option value="all">All risk categories</option>
                      {categories.map((value) => (
                        <option key={value} value={value}>
                          {categoryName(value)}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="disclosure-heading-filter">
                    <input
                      type="checkbox"
                      checked={includeHeadings}
                      onChange={(event) => setIncludeHeadings(event.target.checked)}
                    />
                    Headings
                  </label>
                  <span className="disclosure-order">By review priority</span>
                </div>
                {w.comparing ? (
                  <div className="disclosure-list-status" role="status">
                    <LoaderCircle className="spin" size={22} />
                    Comparing source passages…
                  </div>
                ) : (
                  <DisclosureSummaryList
                    rows={visible}
                    onOpen={(row) => {
                      setSelectedRank(row.rank);
                      setDrawerOpen(true);
                    }}
                    onAsk={askAboutChange}
                  />
                )}
                {!w.comparing && !visible.length && (
                  <div className="disclosure-list-status">
                    <Search size={24} />
                    <p>
                      {result
                        ? 'No passages match these filters.'
                        : 'Select two filings to compare their Risk Factors sections.'}
                    </p>
                    {result && (
                      <button
                        className="text-button"
                        onClick={() => {
                          setLabel('all');
                          setSearch('');
                          setCategory('all');
                          setIncludeHeadings(true);
                        }}
                      >
                        Reset filters
                      </button>
                    )}
                  </div>
                )}
              </div>
            ) : (
              <div className="review-workbench panel">
                <aside className="change-sidebar" aria-label="Changed passages">
                  <div className="change-search">
                    <Search size={16} />
                    <input
                      aria-label="Search passages"
                      placeholder="Search passages…"
                      value={search}
                      onChange={(event) => setSearch(event.target.value)}
                    />
                    {search && (
                      <button
                        className="icon-button"
                        aria-label="Clear passage search"
                        onClick={() => setSearch('')}
                      >
                        <X size={14} />
                      </button>
                    )}
                  </div>
                  <label className="category-filter">
                    <Filter size={14} />
                    <select
                      aria-label="Risk category"
                      value={category}
                      onChange={(event) => setCategory(event.target.value)}
                    >
                      <option value="all">All risk categories</option>
                      {categories.map((value) => (
                        <option key={value} value={value}>
                          {categoryName(value)}
                        </option>
                      ))}
                    </select>
                    <ChevronDown size={13} />
                  </label>
                  <div className="list-caption">
                    <span>
                      {visible.length} {visible.length === 1 ? 'passage' : 'passages'}
                    </span>
                    <label>
                      <input
                        type="checkbox"
                        checked={includeHeadings}
                        onChange={(event) => setIncludeHeadings(event.target.checked)}
                      />
                      Headings
                    </label>
                  </div>
                  <div className="change-list" role="list" aria-label="Comparison passages">
                    {w.comparing ? (
                      <div
                        role="listitem"
                        className="list-skeleton"
                        aria-label="Comparing passages"
                      >
                        {[0, 1, 2, 3].map((n) => (
                          <div key={n}>
                            <i />
                            <i />
                            <i />
                          </div>
                        ))}
                      </div>
                    ) : (
                      visible.slice(0, listLimit).map((row) => (
                        <div role="listitem" key={row.rank}>
                          <button
                            className={`change-item ${selected?.rank === row.rank ? 'active' : ''}`}
                            aria-pressed={selected?.rank === row.rank}
                            onClick={() => setSelectedRank(row.rank)}
                          >
                            <div className="change-item-top">
                              <span className={`change-type ${labelInfo(row.label).tone}`}>
                                {labelInfo(row.label).short === 'Revisions'
                                  ? 'REVISION'
                                  : labelInfo(row.label).short.toUpperCase()}
                              </span>
                              <span className="passage-rank">
                                {String(row.rank).padStart(2, '0')}
                              </span>
                            </div>
                            <h3>{heading(row)}</h3>
                            <p>{row.summary}</p>
                            <div className="change-item-bottom">
                              <span>{categoryName(row.risk_category)}</span>
                              <ChevronRight size={14} />
                            </div>
                          </button>
                        </div>
                      ))
                    )}
                    {!w.comparing && !visible.length && (
                      <div role="listitem" className="list-empty">
                        <Search size={24} />
                        <p>
                          {result
                            ? 'No passages match these filters.'
                            : 'Your passages will appear here.'}
                        </p>
                        {result && (
                          <button
                            className="text-button"
                            onClick={() => {
                              setLabel('all');
                              setSearch('');
                              setCategory('all');
                              setIncludeHeadings(true);
                            }}
                          >
                            Reset filters
                          </button>
                        )}
                      </div>
                    )}
                    {visible.length > listLimit && (
                      <div role="listitem">
                        <button className="load-more" onClick={() => setListLimit((n) => n + 50)}>
                          Show 50 more passages
                        </button>
                      </div>
                    )}
                  </div>
                </aside>

                <div className="document-workspace">
                  {w.comparing ? (
                    <div className="workspace-empty loading-state">
                      <div className="empty-symbol">
                        <FileDiff size={32} />
                        <LoaderCircle size={20} className="spin" />
                      </div>
                      <h3>Finding the meaningful differences.</h3>
                      <p>Aligning paragraphs and tracing changes back to the source filings.</p>
                      <span className="loading-line" />
                    </div>
                  ) : selected && result ? (
                    <>
                      <div className="document-toolbar">
                        <div className="document-view-label">
                          <BookOpen size={16} />
                          <strong>Passage comparison</strong>
                        </div>
                        <div className="document-tools">
                          <button
                            className={`highlight-toggle ${highlight ? 'active' : ''}`}
                            aria-pressed={highlight}
                            onClick={() => setHighlight(!highlight)}
                          >
                            <span />
                            Highlight changes
                          </button>
                          <span className="tool-separator" />
                          <button
                            className="icon-button"
                            aria-label={copied ? 'Passage copied' : 'Copy passage and sources'}
                            onClick={() => void copyPassage()}
                          >
                            {copied ? <Check size={16} /> : <Copy size={16} />}
                          </button>
                        </div>
                      </div>
                      <div className="passage-heading">
                        <div className="passage-meta">
                          <Badge label={selected.label} />
                          <span className="category-tag">
                            {categoryName(selected.risk_category)}
                          </span>
                        </div>
                        <h3>{heading(selected)}</h3>
                        <div className="passage-navigation">
                          <span>
                            Passage {selectedIndex + 1} of {visible.length}
                          </span>
                          <div>
                            <button
                              className="icon-button"
                              aria-label="Previous passage"
                              disabled={selectedIndex <= 0}
                              onClick={() => selectNeighbor(-1)}
                            >
                              <ChevronLeft size={17} />
                            </button>
                            <button
                              className="icon-button"
                              aria-label="Next passage"
                              disabled={selectedIndex >= visible.length - 1}
                              onClick={() => selectNeighbor(1)}
                            >
                              <ChevronRight size={17} />
                            </button>
                          </div>
                        </div>
                      </div>
                      <div className="document-pair">
                        {(['old', 'new'] as const).map((side) => {
                          const filing = side === 'old' ? result.old_filing : result.new_filing;
                          const passage = selected[side];
                          return (
                            <section
                              className={`document-column ${side}`}
                              key={side}
                              aria-label={`${side === 'old' ? 'Earlier' : 'Later'} passage`}
                            >
                              <header>
                                <span className="document-tab">
                                  <FileText size={16} />
                                  <strong>{filing.fiscal_year}</strong>
                                  <span>10-K</span>
                                </span>
                                <a
                                  href={filing.source_url}
                                  target="_blank"
                                  rel="noreferrer"
                                  aria-label={`Open ${filing.fiscal_year} SEC source`}
                                >
                                  <ExternalLink size={15} />
                                </a>
                              </header>
                              <div className="document-subheader">
                                <span>ITEM 1A. RISK FACTORS</span>
                                <span>{date(filing.filing_date)}</span>
                              </div>
                              <div
                                className="document-text"
                                tabIndex={0}
                                role="region"
                                aria-label={`${filing.fiscal_year} paragraph text`}
                              >
                                {passage ? (
                                  <>
                                    <p>
                                      {highlight
                                        ? selected.diff[side].map((part, i) =>
                                            part.changed ? (
                                              <mark key={i}>{part.text}</mark>
                                            ) : (
                                              <span key={i}>{part.text}</span>
                                            ),
                                          )
                                        : passage.text}
                                    </p>
                                    <div className="paragraph-reference">
                                      <span />
                                      {passage.id}
                                    </div>
                                  </>
                                ) : (
                                  <div className="no-counterpart">
                                    <FileText size={30} strokeWidth={1} />
                                    <strong>No matched passage</strong>
                                    <p>
                                      {side === 'old'
                                        ? 'This passage has no match in the earlier filing at the selected threshold.'
                                        : 'This passage has no match in the later filing at the selected threshold.'}
                                    </p>
                                  </div>
                                )}
                              </div>
                            </section>
                          );
                        })}
                      </div>
                      <div className="diff-legend">
                        <span>
                          <i className="removed-key" />
                          Removed wording
                        </span>
                        <span>
                          <i className="added-key" />
                          Added wording
                        </span>
                        <span className="legend-note">Original filing text</span>
                      </div>
                      <details className="evidence-panel" open>
                        <summary>
                          <span>
                            <Sparkles size={16} />
                            Review insight
                          </span>
                          <span className="evidence-method">
                            EXTRACTIVE · SOURCE-GROUNDED
                            <ChevronDown size={14} />
                          </span>
                        </summary>
                        <div className="evidence-body">
                          <p className="source-quote">“{selected.summary}”</p>
                          <div className="evidence-citation">
                            <FileCheck2 size={13} />
                            {selected.summary_evidence.side === 'new'
                              ? result.new_filing.fiscal_year
                              : result.old_filing.fiscal_year}{' '}
                            · {selected[selected.summary_evidence.side]?.id} · chars{' '}
                            {selected.summary_evidence.start}–{selected.summary_evidence.end}
                          </div>
                          <p className="reason">{selected.reason}</p>
                          <div className="evidence-chips">
                            <span>
                              Review priority <strong>{selected.priority.toFixed(2)}</strong>
                            </span>
                            {selected.similarity !== null && (
                              <span>
                                Similarity{' '}
                                <strong>{(selected.similarity * 100).toFixed(1)}%</strong>
                              </span>
                            )}
                            {Object.entries(selected.category_evidence).map(([key, words]) => (
                              <span key={key} title={words.join(', ')}>
                                {categoryName(key)}: {words.slice(0, 3).join(', ')}
                                {words.length > 3 ? '…' : ''}
                              </span>
                            ))}
                          </div>
                        </div>
                      </details>
                    </>
                  ) : (
                    <div className="workspace-empty">
                      <div className="empty-symbol">
                        <FileDiff size={34} />
                        <span>
                          <Search size={18} />
                        </span>
                      </div>
                      <span className="eyebrow">FOLLOW THE EVIDENCE</span>
                      <h3>
                        {result
                          ? 'A clearer view starts with a passage.'
                          : 'Two filings. A clearer picture.'}
                      </h3>
                      <p>
                        {result
                          ? 'Adjust your filters to find a passage, then explore the original wording side by side.'
                          : 'Select a company and two filing periods above, then compare their Risk Factors sections.'}
                      </p>
                      {result && (
                        <button
                          className="button secondary"
                          onClick={() => {
                            setLabel('all');
                            setSearch('');
                            setCategory('all');
                          }}
                        >
                          Show all passages
                        </button>
                      )}
                      <div className="empty-steps">
                        <span>
                          <FileText size={15} />
                          Select filings
                        </span>
                        <span>
                          <ArrowLeftRight size={15} />
                          Trace changes
                        </span>
                        <span>
                          <ShieldCheck size={15} />
                          Verify sources
                        </span>
                      </div>
                    </div>
                  )}
                </div>
              </div>
            )}
            <footer className="review-footer">
              <span>
                <ShieldCheck size={14} />
                Preliminary review cues, not a measure of actual business risk.
              </span>
              <span>
                {w.comparison
                  ? `${w.comparison.result.params.method.toUpperCase()} · threshold ${w.comparison.result.params.threshold.toFixed(2)} · ${rows.length} aligned rows`
                  : 'Grounded in SEC disclosures'}
              </span>
            </footer>
          </section>
          <footer className="page-footer">
            <span>
              RISKDIFF <span>/</span> DISCLOSURE INTELLIGENCE
            </span>
            <span>Read the change. Understand the context.</span>
          </footer>
        </main>
        <Suspense
          fallback={
            <div className="page-loading" role="status">
              <LoaderCircle className="spin" />
              Opening workspace
            </div>
          }
        >
          {visited.has('research') && (
            <ResearchPage
              active={view === 'research'}
              company={w.ticker}
              onDataChanged={refreshWorkspace}
              disclosureContext={researchContext}
              onContextConsumed={() => setResearchContext(null)}
            />
          )}
          {visited.has('market') && (
            <MarketPage active={view === 'market'} catalog={w.catalog} company={w.ticker} />
          )}
          {visited.has('sources') && (
            <DataPage
              active={view === 'sources'}
              externalRevision={dataVersion}
              onDataChanged={refreshWorkspace}
              onAddCompany={() => {
                setDialog('company');
                setFetchError('');
              }}
            />
          )}
        </Suspense>
      </div>

      {drawerOpen && selected && result && view === 'comparison' && !w.comparing && (
        <DisclosureDiffDrawer
          row={selected}
          result={result}
          index={selectedIndex}
          count={visible.length}
          onClose={() => setDrawerOpen(false)}
          onNavigate={selectNeighbor}
          onAsk={() => askAboutChange(selected)}
        />
      )}
      {dialog === 'sources' && w.sources && (
        <SourceDialog
          sources={w.sources}
          onClose={() => setDialog(null)}
          onUpdated={w.reloadSources}
        />
      )}
      {dialog === 'settings' && (
        <Modal
          title="Comparison settings"
          subtitle="Transparent methods. Adjustable review cues."
          onClose={() => setDialog(null)}
        >
          <div className="modal-body settings-body">
            <fieldset>
              <legend>Alignment method</legend>
              {[
                {
                  value: 'tfidf',
                  title: 'TF-IDF cosine',
                  body: 'Compare vocabulary overlap. Fast, offline baseline.',
                },
                {
                  value: 'embeddings',
                  title: 'Semantic · MiniLM',
                  body: 'Match similar meaning using all-MiniLM-L6-v2. First use may download the model.',
                },
                {
                  value: 'literal',
                  title: 'Literal matching',
                  body: 'Match identical normalized passages. A strict baseline.',
                },
              ].map((method) => (
                <label
                  className={`method-option ${w.settings.method === method.value ? 'active' : ''}`}
                  key={method.value}
                >
                  <input
                    type="radio"
                    name="method"
                    value={method.value}
                    checked={w.settings.method === method.value}
                    onChange={() =>
                      w.setSettings((s) => ({
                        ...s,
                        method: method.value as typeof s.method,
                        threshold:
                          w.catalog?.defaults.thresholds[method.value as typeof s.method] ?? 0.3,
                      }))
                    }
                  />
                  <span>
                    <strong>{method.title}</strong>
                    <small>{method.body}</small>
                  </span>
                  {w.settings.method === method.value && <Check size={17} />}
                </label>
              ))}
            </fieldset>
            <label className="slider-label">
              <span>
                Minimum match similarity<strong>{w.settings.threshold.toFixed(2)}</strong>
              </span>
              <input
                type="range"
                aria-label="Minimum match similarity"
                min="0.05"
                max="1"
                step="0.01"
                disabled={w.settings.method === 'literal'}
                value={w.settings.threshold}
                onChange={(event) =>
                  w.setSettings((s) => ({ ...s, threshold: Number(event.target.value) }))
                }
              />
              <small>Pairs below this threshold remain unmatched.</small>
            </label>
            <label className="slider-label">
              <span>
                Minor-edit cutoff<strong>{w.settings.minor_max.toFixed(2)}</strong>
              </span>
              <input
                type="range"
                aria-label="Minor-edit cutoff"
                min="0.02"
                max="0.60"
                step="0.01"
                value={w.settings.minor_max}
                onChange={(event) =>
                  w.setSettings((s) => ({ ...s, minor_max: Number(event.target.value) }))
                }
              />
              <small>
                Share of changed tokens before a matched pair is flagged as a potential revision.
              </small>
            </label>
            <label className="check-row">
              <input
                type="checkbox"
                checked={w.settings.escalate_cues}
                onChange={(event) =>
                  w.setSettings((s) => ({ ...s, escalate_cues: event.target.checked }))
                }
              />
              <span>Escalate small edits that change numbers or negations</span>
            </label>
            <p className="notice neutral">
              These heuristics are preliminary and have not been validated against human
              annotations.
            </p>
            <button className="button primary full-width" onClick={() => setDialog(null)}>
              Apply settings
            </button>
          </div>
        </Modal>
      )}
      {dialog === 'company' && (
        <Modal
          title="Add a company"
          subtitle="Bring the latest two annual 10-K filings into your workspace."
          onClose={() => {
            if (!fetching) setDialog(null);
          }}
        >
          <form
            className="modal-body company-form"
            onSubmit={(event) => {
              event.preventDefault();
              void fetchCompany();
            }}
          >
            <label htmlFor="company-query">Company name, ticker, or CIK</label>
            <div className="large-input">
              <Search size={18} />
              <input
                id="company-query"
                autoFocus
                value={companyQuery}
                onChange={(event) => setCompanyQuery(event.target.value)}
                placeholder="e.g. Microsoft or MSFT"
                maxLength={200}
                required
                disabled={fetching}
              />
            </div>
            <div className="notice neutral">
              <Database size={18} />
              <span>
                Filings are retrieved from SEC EDGAR, extracted, and stored in your configured
                database.
              </span>
            </div>
            {!w.catalog?.database && (
              <div className="notice warning">
                Connect a database to add companies. Bundled comparisons remain available.
              </div>
            )}
            {fetchError && (
              <div role="alert" className="notice error">
                {fetchError}
              </div>
            )}
            <button
              className="button primary full-width"
              disabled={!companyQuery.trim() || fetching || !w.catalog?.database}
            >
              {fetching ? <LoaderCircle size={17} className="spin" /> : <Plus size={17} />}
              {fetching ? 'Retrieving and extracting filings…' : 'Fetch latest filings'}
            </button>
          </form>
        </Modal>
      )}
      {dialog === 'export' && w.comparison && (
        <Modal
          title="Export comparison"
          subtitle="Download all passages with their source references and applied settings."
          onClose={() => setDialog(null)}
        >
          <div className="modal-body export-options">
            {(['csv', 'json'] as const).map((format) => (
              <button
                key={format}
                onClick={() => {
                  if (!w.comparison) return;
                  download(
                    w.comparison.exports[format],
                    `${w.oldId}__${w.newId}__${w.comparison.result.params.method}.${format}`,
                    format === 'csv' ? 'text/csv;charset=utf-8' : 'application/json',
                  );
                  setDialog(null);
                }}
              >
                <span className="file-format">{format.toUpperCase()}</span>
                <span>
                  <strong>{format === 'csv' ? 'Spreadsheet' : 'Structured data'}</strong>
                  <small>
                    {format === 'csv'
                      ? 'Review passages in Excel or your analysis tools.'
                      : 'Includes metadata, settings, and source evidence.'}
                  </small>
                </span>
                <ArrowDownToLine size={19} />
              </button>
            ))}
            <p className="muted small">
              Exports include every comparison row, regardless of the current filters.
            </p>
          </div>
        </Modal>
      )}
      {dialog === 'help' && (
        <Modal
          title="A workspace for closer reading"
          subtitle="Disclosure intelligence, grounded in the original documents."
          onClose={() => setDialog(null)}
        >
          <div className="modal-body guide-body">
            <div>
              <FileText />
              <section>
                <h3>Start with the sources</h3>
                <p>
                  Select two annual filings and inspect the extracted Item 1A boundaries. Uncertain
                  extractions require your acknowledgment.
                </p>
              </section>
            </div>
            <div>
              <ArrowLeftRight />
              <section>
                <h3>Explore the differences</h3>
                <p>
                  Filter changes by type or category. Select a passage to see both versions,
                  highlighted wording, and the reason it was flagged.
                </p>
              </section>
            </div>
            <div>
              <ShieldCheck />
              <section>
                <h3>Keep the evidence in view</h3>
                <p>
                  Review priorities and risk categories are heuristic cues. A wording change does
                  not establish increased business risk. Source links open the original SEC filing.
                </p>
              </section>
            </div>
            <div className="notice neutral">
              Use the research assistant to investigate questions, the market monitor for dated
              quotes, and Data & sources to inspect the underlying repository. All four workspaces
              use the same Python research services.
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
}
