import { useState } from 'react';
import {
  CheckCheck,
  ExternalLink,
  FileText,
  LoaderCircle,
  RotateCcw,
  TriangleAlert,
} from 'lucide-react';
import { Modal } from './Modal';
import { request } from './api';
import { date, type Extraction } from './types';

export function SourceDialog({
  sources,
  onClose,
  onUpdated,
}: {
  sources: Extraction[];
  onClose: () => void;
  onUpdated: () => void;
}) {
  const [side, setSide] = useState(0);
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const source = sources[side];
  const { meta, filing } = source;
  const complete = ['ok', 'manual'].includes(meta.status);
  async function update(restore: boolean) {
    if (
      restore &&
      !window.confirm(
        'Discard the manual override and restore automatic extraction for this filing?',
      )
    )
      return;
    setBusy(true);
    setError('');
    try {
      await request(
        `/filings/${encodeURIComponent(filing.filing_id)}/${restore ? 'restore' : 'extraction'}`,
        {
          method: restore ? 'POST' : 'PUT',
          ...(!restore && { body: JSON.stringify({ text }) }),
        },
      );
      onUpdated();
      onClose();
    } catch (error) {
      setError((error as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal
      title="Source verification"
      subtitle="Inspect the extraction before interpreting a change."
      onClose={onClose}
      wide
    >
      <div className="source-tabs" role="tablist" aria-label="Source filing">
        {sources.map((s, index) => (
          <button
            key={index}
            role="tab"
            aria-selected={side === index}
            disabled={busy}
            className={side === index ? 'active' : ''}
            onClick={() => {
              setSide(index);
              setEditing(false);
              setText('');
              setError('');
            }}
          >
            <FileText size={16} />
            {sources.length === 1 ? 'Filing' : index === 0 ? 'Earlier' : 'Later'} ·{' '}
            {s.filing.fiscal_year}
          </button>
        ))}
      </div>
      <div className="modal-body source-body">
        <div className={`extraction-status ${complete ? 'good' : 'attention'}`}>
          {complete ? <CheckCheck size={21} /> : <TriangleAlert size={21} />}
          <div>
            <strong>
              {meta.status === 'manual'
                ? 'Manual extraction'
                : complete
                  ? 'Automatic extraction complete'
                  : 'Extraction needs review'}
            </strong>
            <p>
              {meta.n_paragraphs.toLocaleString()} passages · {meta.section_chars.toLocaleString()}{' '}
              characters · {source.source}
            </p>
          </div>
        </div>
        <dl className="source-facts">
          <div>
            <dt>Form</dt>
            <dd>10-K · Item 1A</dd>
          </div>
          <div>
            <dt>Period ended</dt>
            <dd>{date(filing.fiscal_period_end)}</dd>
          </div>
          <div>
            <dt>Filed</dt>
            <dd>{date(filing.filing_date)}</dd>
          </div>
          <div>
            <dt>Accession</dt>
            <dd>{filing.accession_number}</dd>
          </div>
        </dl>
        <a className="text-link" href={filing.source_url} target="_blank" rel="noreferrer">
          Open original SEC filing <ExternalLink size={14} />
        </a>
        {meta.warnings.map((warning, i) => (
          <div role="note" className="notice warning" key={i}>
            {warning}
          </div>
        ))}
        {(meta.notes || []).map((note, i) => (
          <p className="muted small" key={i}>
            {note}
          </p>
        ))}
        <div className="boundary-grid">
          <section>
            <h3>Section begins</h3>
            <span className="marker">{meta.start_marker || 'No boundary marker'}</span>
            {(meta.start_preview || []).map((line, i) => (
              <p key={i}>{line}</p>
            ))}
          </section>
          <section>
            <h3>Section ends</h3>
            <span className="marker">{meta.end_marker || 'No boundary marker'}</span>
            {(meta.end_preview || []).map((line, i) => (
              <p key={i}>{line}</p>
            ))}
          </section>
        </div>
        <div className="manual-section">
          <div>
            <h3>Correct the extracted text</h3>
            <p className="muted small">
              Use only when the source boundaries are incorrect. Existing comparisons will need to
              be rerun.
            </p>
          </div>
          <button className="button secondary" onClick={() => setEditing(!editing)} disabled={busy}>
            {editing ? 'Cancel editing' : 'Replace section text'}
          </button>
        </div>
        {editing && (
          <div className="manual-editor">
            <label htmlFor="manual-text">Complete Item 1A text</label>
            <textarea
              id="manual-text"
              value={text}
              onChange={(event) => setText(event.target.value)}
              placeholder="Paste the full Risk Factors section, with a blank line between paragraphs."
              rows={9}
            />
            <p className="muted small">
              {text.trim().length.toLocaleString()} / 15,000 minimum characters
            </p>
            <button
              className="button primary"
              disabled={busy || text.trim().length < 15000}
              onClick={() => void update(false)}
            >
              {busy && <LoaderCircle size={16} className="spin" />}Save replacement
            </button>
          </div>
        )}
        {(meta.status === 'manual' || meta.method === 'manual') && (
          <button
            className="button ghost danger-text"
            disabled={busy}
            onClick={() => void update(true)}
          >
            <RotateCcw size={15} />
            Restore automatic extraction
          </button>
        )}
        {error && (
          <div className="notice error" role="alert">
            {error}
          </div>
        )}
      </div>
    </Modal>
  );
}
