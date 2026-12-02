import { ArrowLeftRight, ChevronLeft, ChevronRight, MessageSquareText } from 'lucide-react';
import { useEffect, useState } from 'react';
import { categoryName, heading, labelInfo, type ChangeRow } from './types';

export function ChangeMetadata({ row }: { row: ChangeRow }) {
  return (
    <span className="disclosure-metadata">
      <span className="category-tag">Item 1A</span>
      <span className={`badge ${labelInfo(row.label).tone}`}>
        <i />
        {labelInfo(row.label).short}
      </span>
      <span className="category-tag">{categoryName(row.risk_category)}</span>
    </span>
  );
}

export function DisclosureSummaryCard({
  row,
  onOpen,
  onAsk,
}: {
  row: ChangeRow;
  onOpen: () => void;
  onAsk: () => void;
}) {
  return (
    <article className="disclosure-card">
      <button
        className="disclosure-card-main"
        onClick={onOpen}
        aria-label={`Compare Diff: ${heading(row)}`}
      >
        <span className="disclosure-rank">{String(row.rank).padStart(2, '0')}</span>
        <span className="disclosure-card-content">
          <ChangeMetadata row={row} />
          <strong className="disclosure-card-title">{heading(row)}</strong>
          <span className="disclosure-card-summary">
            {row.summary || row.reason || 'Open the source passages to review this change.'}
          </span>
        </span>
      </button>
      <div className="disclosure-card-actions">
        <button className="button secondary" onClick={onOpen}>
          <ArrowLeftRight size={14} />
          Compare Diff
        </button>
        <button
          className="button ghost"
          onClick={(event) => {
            event.stopPropagation();
            onAsk();
          }}
        >
          <MessageSquareText size={14} />
          Ask AI
        </button>
      </div>
    </article>
  );
}

export function DisclosureSummaryList({
  rows,
  onOpen,
  onAsk,
}: {
  rows: ChangeRow[];
  onOpen: (row: ChangeRow) => void;
  onAsk: (row: ChangeRow) => void;
}) {
  const [page, setPage] = useState(0);
  useEffect(() => setPage(0), [rows]);
  const last = Math.max(0, Math.ceil(rows.length / 6) - 1);
  const current = Math.min(page, last);
  return (
    <>
      <div className="disclosure-summary-list" aria-label="Comparison summaries">
        {rows.slice(current * 6, (current + 1) * 6).map((row) => (
          <DisclosureSummaryCard
            key={row.rank}
            row={row}
            onOpen={() => onOpen(row)}
            onAsk={() => onAsk(row)}
          />
        ))}
      </div>
      {!!rows.length && (
        <div className="disclosure-pagination">
          <span>
            {current * 6 + 1}–{Math.min((current + 1) * 6, rows.length)} of {rows.length} passages
          </span>
          <div>
            <button
              className="icon-button"
              aria-label="Previous summary page"
              disabled={current === 0}
              onClick={() => setPage(current - 1)}
            >
              <ChevronLeft size={17} />
            </button>
            <span>
              Page {current + 1} / {last + 1}
            </span>
            <button
              className="icon-button"
              aria-label="Next summary page"
              disabled={current === last}
              onClick={() => setPage(current + 1)}
            >
              <ChevronRight size={17} />
            </button>
          </div>
        </div>
      )}
    </>
  );
}
