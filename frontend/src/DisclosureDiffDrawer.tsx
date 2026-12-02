import { useEffect, useId, useRef, useState } from 'react';
import {
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  ExternalLink,
  FileText,
  MessageSquareText,
  X,
} from 'lucide-react';
import { ChangeMetadata } from './DisclosureSummaryCard';
import { categoryName, date, heading, type ChangeRow, type Comparison } from './types';

export interface DisclosureContext {
  id: string;
  title: string;
  text: string;
}

export function disclosureContext(row: ChangeRow, result: Comparison['result']): DisclosureContext {
  // Keep room for the user's question within the existing 8,000-character API limit.
  const excerpt = (text: string) =>
    text.length > 1800 ? `${text.slice(0, 1800)} [excerpt truncated]` : text;
  return {
    id: crypto.randomUUID(),
    title: `${result.new_filing.ticker} · ${heading(row)}`,
    text: [
      `Disclosure context: ${result.new_filing.ticker}, Item 1A, ${heading(row).slice(0, 250)}`,
      `Classification: ${row.label}. Review cue, not a finding of business impact.`,
      ...(['old', 'new'] as const).map((side) => {
        const filing = side === 'old' ? result.old_filing : result.new_filing;
        return `${side === 'old' ? 'Previous' : 'Current'} filing: ${filing.filing_id} (${filing.fiscal_year})\nSource: ${filing.source_url}\nPassage: ${row[side]?.id || 'No matched passage'}\n${excerpt(row[side]?.text || 'No matched passage at the selected threshold.')}`;
      }),
      'Use the cited filing periods and passages. Distinguish supported observations from possible implications.',
    ].join('\n\n'),
  };
}

export function DisclosureDiffDrawer({
  row,
  result,
  index,
  count,
  onClose,
  onNavigate,
  onAsk,
}: {
  row: ChangeRow;
  result: Comparison['result'];
  index: number;
  count: number;
  onClose: () => void;
  onNavigate: (offset: number) => void;
  onAsk: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const body = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const [highlight, setHighlight] = useState(true);
  const [copyState, setCopyState] = useState('');
  const [leaving, setLeaving] = useState(false);
  const afterClose = useRef<() => void>(onClose);
  const copyVersion = useRef(0);
  useEffect(() => {
    const element = dialog.current!;
    const opener = document.activeElement as HTMLElement | null;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    element.showModal();
    return () => {
      copyVersion.current++;
      element.close();
      document.body.style.overflow = overflow;
      if (opener?.isConnected) opener.focus({ preventScroll: true });
    };
  }, []);
  useEffect(() => {
    copyVersion.current++;
    setCopyState('');
    if (body.current) body.current.scrollTop = 0;
  }, [row.rank]);
  useEffect(() => {
    if (!leaving) return;
    const timer = window.setTimeout(
      () => afterClose.current(),
      window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 180,
    );
    return () => window.clearTimeout(timer);
  }, [leaving]);
  const dismiss = (action = onClose) => {
    if (leaving) return;
    afterClose.current = action;
    setLeaving(true);
  };
  async function copySummary() {
    const version = copyVersion.current;
    try {
      await navigator.clipboard.writeText(
        `${heading(row)}\n\n${row.summary || row.reason}\n\n${row.reason}\n\nSources:\n${result.old_filing.source_url}\n${result.new_filing.source_url}`,
      );
      if (version === copyVersion.current) setCopyState('Copied');
    } catch {
      if (version === copyVersion.current)
        setCopyState('Clipboard unavailable. Select and copy the summary above.');
    }
  }
  return (
    <dialog
      ref={dialog}
      className={`disclosure-drawer ${leaving ? 'is-leaving' : ''}`}
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        dismiss();
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget) dismiss();
      }}
      onKeyDown={(event) => {
        if (event.key === 'Tab') {
          const focusable = Array.from(
            event.currentTarget.querySelectorAll<HTMLElement>(
              'button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), summary, [tabindex="0"]',
            ),
          ).filter((element) => element.getClientRects().length > 0);
          const first = focusable[0];
          const last = focusable.at(-1);
          if (event.shiftKey && document.activeElement === first) {
            event.preventDefault();
            last?.focus();
          } else if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault();
            first?.focus();
          }
          return;
        }
        const target = event.target as HTMLElement;
        if (
          event.altKey ||
          event.ctrlKey ||
          event.metaKey ||
          event.shiftKey ||
          target.isContentEditable ||
          ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)
        )
          return;
        if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
          event.preventDefault();
          onNavigate(event.key === 'ArrowLeft' ? -1 : 1);
        }
      }}
    >
      <div className="disclosure-drawer-surface">
        <header className="disclosure-drawer-header">
          <div className="drawer-topline">
            <span className="eyebrow">DISCLOSURE DETAIL</span>
            <button
              autoFocus
              className="icon-button"
              aria-label="Close comparison"
              onClick={() => dismiss()}
            >
              <X size={20} />
            </button>
          </div>
          <ChangeMetadata row={row} />
          <h2 id={titleId}>{heading(row)}</h2>
          <div className="drawer-navigation">
            <span>
              Filtered passages ·{' '}
              <strong aria-live="polite">
                {index + 1} / {count}
              </strong>
            </span>
            <div>
              <button
                className="button ghost"
                disabled={index <= 0 || leaving}
                onClick={() => onNavigate(-1)}
                aria-label="Previous passage"
              >
                <ChevronLeft size={16} />
                Prev
              </button>
              <button
                className="button ghost"
                disabled={index >= count - 1 || leaving}
                onClick={() => onNavigate(1)}
                aria-label="Next passage"
              >
                Next
                <ChevronRight size={16} />
              </button>
            </div>
          </div>
        </header>
        <div className="disclosure-drawer-body" ref={body}>
          <section className="disclosure-takeaway" aria-label="Key takeaway">
            <div className="drawer-takeaway-heading">
              <h3>Key takeaway</h3>
              <span>EXTRACTIVE · SOURCE-GROUNDED</span>
            </div>
            <p className="source-quote">
              {row.summary || 'No extractive summary is available for this passage.'}
            </p>
            <p className="evidence-citation">
              {row.summary_evidence.side === 'new'
                ? result.new_filing.fiscal_year
                : result.old_filing.fiscal_year}{' '}
              · {row[row.summary_evidence.side]?.id || 'No matched passage'} · chars{' '}
              {row.summary_evidence.start}–{row.summary_evidence.end}
            </p>
            <p className="reason">{row.reason}</p>
            <details className="drawer-signals">
              <summary>Review signals & category evidence</summary>
              <div className="evidence-chips">
                <span>
                  Review priority <strong>{row.priority.toFixed(2)}</strong>
                </span>
                {row.similarity !== null && (
                  <span>
                    Similarity <strong>{(row.similarity * 100).toFixed(1)}%</strong>
                  </span>
                )}
                {Object.entries(row.category_evidence).map(([key, words]) => (
                  <span key={key}>
                    {categoryName(key)}: {words.join(', ')}
                  </span>
                ))}
              </div>
            </details>
          </section>
          <div className="drawer-diff-toolbar">
            <h3>Source comparison</h3>
            <button
              className={`highlight-toggle ${highlight ? 'active' : ''}`}
              aria-pressed={highlight}
              onClick={() => setHighlight(!highlight)}
            >
              <span />
              Highlight Diff
            </button>
          </div>
          <div className="document-pair">
            {(['old', 'new'] as const).map((side) => {
              const filing = side === 'old' ? result.old_filing : result.new_filing;
              const passage = row[side];
              return (
                <section
                  className={`document-column ${side}`}
                  key={side}
                  aria-label={`${side === 'old' ? 'Previous' : 'Current'} filing`}
                >
                  <header>
                    <span className="document-tab">
                      <FileText size={15} />
                      <strong>{filing.fiscal_year}</strong>
                      <span>10-K</span>
                    </span>
                    <a
                      href={filing.source_url}
                      target="_blank"
                      rel="noreferrer"
                      aria-label={`Open ${filing.fiscal_year} SEC source`}
                    >
                      <ExternalLink size={16} />
                    </a>
                  </header>
                  <div className="document-subheader">
                    <span>{side === 'old' ? 'Previous Filing' : 'Current Filing'}</span>
                    <span>{date(filing.filing_date)}</span>
                  </div>
                  <div className="document-text">
                    {passage?.text ? (
                      <>
                        <p>
                          {highlight && row.diff[side]?.length
                            ? row.diff[side].map((part, i) =>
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
                        <FileText size={28} />
                        <strong>{passage ? 'Empty source passage' : 'No matched passage'}</strong>
                        <p>
                          {passage
                            ? 'No source text is available for this paragraph.'
                            : `No counterpart was matched in the ${side === 'old' ? 'previous' : 'current'} filing at the selected threshold.`}
                        </p>
                      </div>
                    )}
                  </div>
                </section>
              );
            })}
          </div>
          {highlight && (
            <div className="diff-legend">
              <span>
                <i className="removed-key" />
                Removed wording
              </span>
              <span>
                <i className="added-key" />
                Added wording
              </span>
            </div>
          )}
        </div>
        <footer className="disclosure-drawer-footer">
          <div>
            <button className="button secondary" onClick={() => void copySummary()}>
              {copyState === 'Copied' ? <Check size={15} /> : <Copy size={15} />}
              {copyState === 'Copied' ? 'Copied' : 'Copy Summary'}
            </button>
            <span role="status" className="drawer-copy-status">
              {copyState}
            </span>
          </div>
          <button className="button primary" disabled={leaving} onClick={() => dismiss(onAsk)}>
            <MessageSquareText size={16} />
            Ask AI about this change
          </button>
        </footer>
      </div>
    </dialog>
  );
}
