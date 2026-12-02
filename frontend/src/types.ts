export type Method = 'tfidf' | 'embeddings' | 'literal';
export type Label =
  | 'Potential addition'
  | 'Potential deletion'
  | 'Potential substantive revision'
  | 'Uncertain match / needs review'
  | 'Minor rewording'
  | 'Unchanged';
export interface Filing {
  filing_id: string;
  ticker: string;
  company: string;
  cik: string;
  fiscal_year: string;
  fiscal_period_end: string;
  filing_date: string;
  source_url: string;
  accession_number: string;
  form?: string;
  revision?: string;
  index_url?: string;
  raw_sha256?: string;
  retrieved_at?: string;
  extraction_status?: string;
  n_paragraphs?: number;
}
export interface Company {
  ticker: string;
  name: string;
  cik: string;
  filings: Filing[];
}
export interface Catalog {
  companies: Company[];
  database: string | null;
  warnings: string[];
  defaults: { thresholds: Record<Method, number>; minor_max: number };
}
export interface Paragraph {
  id: string;
  text: string;
  heading: string;
  kind: string;
  order: number;
  n_words: number;
}
export interface Extraction {
  filing: Filing;
  paragraphs: Paragraph[];
  source: string;
  revision: string;
  meta: {
    status: string;
    method: string;
    n_paragraphs: number;
    section_chars: number;
    warnings: string[];
    notes: string[];
    start_preview: string[];
    end_preview: string[];
    start_marker: string;
    end_marker: string;
  };
}
export interface ChangeRow {
  rank: number;
  label: Label;
  priority: number;
  reason: string;
  similarity: number | null;
  change_ratio: number | null;
  ambiguous: boolean;
  number_cue: string;
  negation_cue: string;
  old: Paragraph | null;
  new: Paragraph | null;
  risk_category: string;
  risk_categories: string[];
  category_evidence: Record<string, string[]>;
  summary: string;
  summary_kind: string;
  summary_evidence: { side: 'old' | 'new'; start: number; end: number; truncated: boolean };
  diff: Record<'old' | 'new', { text: string; changed: boolean }[]>;
}
export interface Comparison {
  result: {
    old_filing: Filing;
    new_filing: Filing;
    counts: Record<Label, number>;
    rows: ChangeRow[];
    params: { method: Method; threshold: number; minor_max: number; escalate_cues: boolean };
  };
  exports: { csv: string; json: string };
  source: string;
  generated_at: string;
}
export interface Settings {
  method: Method;
  threshold: number;
  minor_max: number;
  escalate_cues: boolean;
}

export interface AgentEvidence {
  label: string;
  old: { paragraph_id: string; text: string; filing_date: string; source_url: string } | null;
  new: { paragraph_id: string; text: string; filing_date: string; source_url: string } | null;
}
export interface FilingPassage {
  filing_id: string;
  passage_id: string;
  section: string;
  text: string;
  filing_date: string;
  source_url: string;
}
export interface AgentQuote {
  ticker: string;
  price: number;
  currency: string | null;
  as_of_utc: string;
  as_of_basis: string;
  source: string;
  cache: string;
}
export interface AgentReply {
  response: string;
  evidence: AgentEvidence[];
  passages?: FilingPassage[];
  trace: Record<string, unknown>[];
  warnings: string[];
  quotes: AgentQuote[];
}
export interface MarketBar {
  date: string;
  session_date?: string;
  close: number;
  open: number | null;
  high: number | null;
  low: number | null;
  volume: number | null;
}
export interface MarketQuote extends AgentQuote {
  change_abs: number | null;
  change_pct: number | null;
  volume: number | null;
  market_cap: number | null;
  day_low: number | null;
  day_high: number | null;
  year_low: number | null;
  year_high: number | null;
  history: MarketBar[];
  history_interval: string;
  history_cache?: string;
  history_as_of_utc?: string;
  warnings: string[];
  period: string;
}
export interface MarketResponse {
  quotes: MarketQuote[];
  errors: { ticker: string; message: string }[];
  filings: Record<string, Filing[]>;
  warnings: string[];
}
export interface DataStatus {
  database: string | null;
  counts: Record<string, number>;
  companies: { ticker: string; name: string }[];
  filings: Filing[];
}
export const utcTime = (value?: string | null) =>
  value
    ? new Intl.DateTimeFormat('en-US', {
        month: 'short',
        day: 'numeric',
        year: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
        timeZone: 'UTC',
      }).format(new Date(value)) + ' UTC'
    : 'Unavailable';
export const number = (value?: number | null, digits = 2) =>
  value == null
    ? '—'
    : value.toLocaleString('en-US', {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
      });

export const LABELS: { label: Label; short: string; tone: string }[] = [
  { label: 'Potential addition', short: 'Additions', tone: 'added' },
  { label: 'Potential substantive revision', short: 'Revisions', tone: 'revised' },
  { label: 'Potential deletion', short: 'Deletions', tone: 'deleted' },
  { label: 'Uncertain match / needs review', short: 'Uncertain', tone: 'uncertain' },
  { label: 'Minor rewording', short: 'Minor edits', tone: 'minor' },
  { label: 'Unchanged', short: 'Unchanged', tone: 'unchanged' },
];
export const labelInfo = (label: Label) => LABELS.find((item) => item.label === label)!;
export const categoryName = (value: string) =>
  value.replaceAll('_', ' ').replace(/\b\w/g, (c) => c.toUpperCase());
export const date = (value: string) =>
  new Intl.DateTimeFormat('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    timeZone: 'UTC',
  }).format(new Date(value + 'T12:00:00Z'));
export const heading = (row: ChangeRow) =>
  (row.new || row.old)?.heading || (row.new || row.old)?.text || 'Risk factors';
