# riskdiff: Detecting Emerging Risks in Corporate SEC Filings

Compare the **Risk Factors (Item 1A)** sections of two consecutive annual Form 10-K
filings from the same company. The tool aligns paragraphs, highlights wording changes
as a redline, flags potential additions, deletions and revisions, tags risk categories,
and links every flagged passage back to the filing on SEC.gov.

The **Research assistant** also investigates business and operating questions across
an entire original 10-K. Enter a company name or ticker and a question in your own
language. For example, ask “根据苹果 2025 财年年报，管理层如何解释毛利率变化？”
or “Compare the supply-chain risk disclosures in Costco's two latest annual reports.”
The assistant chooses the filings, synchronizes their primary documents, and reads
passages from the database. Each opened passage includes its section, filing
date, passage ID and a link to the SEC filing. Risk-change questions still use the
existing Item 1A comparison.

**Try the team demo:** [Open Riskdiff](https://pediatric-adaptation-studies-carolina.trycloudflare.com)

> Temporary public demo, verified December 1, 2026. Open the link in your browser;
> no installation or personal API key is needed. Use the left navigation to try
> disclosure comparison, the research assistant, market monitoring, and Data & sources.
> The host computer and tunnel must remain running. Restarting the tunnel changes
> the URL; if this link is unavailable, ask the demo host for the current address.

**React workspace:** Disclosure comparison, the research assistant, the market
monitor, and Data & sources are available in React + TypeScript. The interface connects
to the existing Python services through FastAPI. See [React workspace setup and scope](docs/react_workspace.md)
for installation, local preview, and verification. The legacy Streamlit frontend has
been removed. For a temporary public demonstration, see [Public demo setup](docs/public_demo.md).
There is no permanent cloud deployment of the React application yet.

For a clean demonstration, run `scripts/reset_demo.ps1` from the repository root.
It prepares an isolated ten-company, twenty-filing database and an initial snapshot,
archives any previous demo state, and restarts only the API. The original database,
model configuration, and an existing public tunnel URL are preserved. See
[Demo preparation and reset](docs/demo_reset.md) for setup and browser-state details.

The included corpus has 20 filings from 10 companies: AAPL, NVDA, INTC, MSFT, AMZN,
JPM, JNJ, XOM, WMT and CAT. You can also look up any other SEC filer by name or ticker.
Use the React workspace to explore comparisons, ask the research agent, or watch prices
alongside filing dates; use the command line for batch exports and the
annotation/evaluation workflow.

This is **disclosure analysis**. The tool does not predict stock prices, and a change in
disclosure wording does not prove a change in actual business risk. All labels are
preliminary heuristic flags for human review; **no threshold has been validated and no
accuracy figures exist yet.**

Team: Jiajun Gao (coordination, semantic matching, change detection, integration, interface) ·
Yingcheng Deng (data collection, preprocessing, backend and evaluation workflow) · Sihan Wang
(risk categorisation, evaluation) · Zhenhan Zhao (interface, application testing).

## Requirements

| Requirement | Details |
| --- | --- |
| Python | 3.11 or newer (tested with 3.11–3.13) |
| Frontend build | Node.js 20.19+ or 22.12+ and npm |
| Compute | CPU only; no GPU required |
| Network | To install dependencies and download MiniLM on first use |
| SEC access | A real contact email in `SEC_USER_AGENT`, only for live EDGAR lookups and downloads |
| Optional | MySQL 8 or SQLite for the database views, an OpenAI or DeepSeek API key for the research agent |

The bundled filings work offline once dependencies are installed. TF-IDF and literal
comparison need no model download.

## Install and run

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
$env:PYTHONIOENCODING = "utf-8"
python -m uvicorn riskdiff.api:app --host 127.0.0.1 --port 8000
```

On macOS/Linux use `python3 -m venv .venv`, `source .venv/bin/activate` and
`cp .env.example .env`. `requirements.txt` pulls the CPU build of PyTorch, so the
embedding model does not download GPU libraries. `requirements-lock.txt` pins the
versions tested on Windows / Python 3.12 for the backend.

In a second terminal from the repository root:

```powershell
cd frontend
npm ci
npm run dev
```

Open **http://127.0.0.1:5173/**. Select **Disclosure comparison**, choose a company
and a filing pair, and use **Compare filings**. The offline TF-IDF and literal
methods work without credentials or a database server. For a single server serving
the built website, run `npm run build` in `frontend`, then start FastAPI and open
**http://127.0.0.1:8000/** instead.

### Database and credentials

For MySQL 8, create an empty database and an application user using an administrative connection. This example assumes the app and database run on the same machine. Choose a password locally and use the same value in your private `.env`.

```sql
CREATE DATABASE riskdiff CHARACTER SET utf8mb4;
CREATE USER 'riskdiff'@'localhost' IDENTIFIED BY 'replace-with-your-own-password';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, INDEX, REFERENCES ON riskdiff.* TO 'riskdiff'@'localhost';
```

Set `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`, `MYSQL_PASSWORD`, and `MYSQL_DATABASE` in `.env`. The application creates missing tables on connection, including the filing archive and passage index. Administrators can also create them with [sql/schema.sql](sql/schema.sql). For local SQLite, set `RISKDIFF_DATABASE_URL=sqlite:///data/cache/riskdiff.sqlite3` and launch from the repository root. SQLite uses the same repository and query paths. If the configured database is unreachable, the bundled Explorer still works and the status view offers connection guidance.

Set `SEC_USER_AGENT` to your project name and contact email for SEC downloads. Keep `.env` local. The research agent sends your question, recent chat context and retrieved evidence to the configured model provider. Completed queries, tool traces and replies are logged in the configured database. The provider bills for API usage.

OpenAI is the default provider. Set `LLM_API_KEY` to your OpenAI key and configure the model in `.env`.

```dotenv
LLM_MODEL=gpt-6-luna
LLM_REASONING_EFFORT=medium
```

To switch to Astra, set `LLM_MODEL=gpt-6-astra` (or an Astra model ID available to
your API account), keep `medium` or choose `low`, and restart the app. Use raw API
model IDs without an `openai:` prefix. Astra does not support `none`. For models
without reasoning support, such as `gpt-4o-mini`, set `LLM_REASONING_EFFORT=omit`.
Higher effort can increase latency and cost. Update dependencies with
`python -m pip install -r requirements.txt` if upgrading an existing installation.

The OpenAI integration uses Responses function calls. Optional arguments retain their
backend defaults, and every call is validated locally before execution. During a
question, the agent returns each result by its `call_id` and preserves all model
output items, including encrypted reasoning, for the next step. Requests set
`store=False`; encrypted reasoning is not included in the local database log.
See the [OpenAI function calling guide](https://developers.openai.com/api/docs/guides/function-calling)
and [reasoning guide](https://developers.openai.com/api/docs/guides/reasoning).

For DeepSeek, set the following in `.env` and restart FastAPI. Both providers can synchronize SEC filings, read archived passages and compare risk factors. The DeepSeek integration uses Chat Completions with thinking disabled for tool selection. [DeepSeek API documentation](https://api-docs.deepseek.com/guides/tool_calls)

```dotenv
LLM_PROVIDER=deepseek
LLM_MODEL=deepseek-flash
DEEPSEEK_API_KEY=your-deepseek-key
```

After editing `.env`, restart FastAPI with the command above. Open **Data & sources** to confirm which backend is connected.

### Try full-text research locally

Open **Research assistant**, enter the company name or ticker in your question, and
expand the retrieved passages to check the original wording. The report type currently
supported by this workflow is the original annual 10-K. Quarterly filings and amendments
have different coverage.

You can also exercise the document tools in the API's interactive `/docs` page
without a model key. First call `POST /api/research/filings/sync` with
`{"ticker":"AAPL","count":1}`. Copy the returned filing ID into
`POST /api/research/passages/search` with a query such as `Item 7 gross margin`.
Read a result with `GET /api/research/filings/{filing_id}/passages/{passage_id}?ticker=AAPL`.
Matching bundled filings can be used offline. The response identifies when it
could not confirm the latest filing. For other companies, configure `SEC_USER_AGENT`
and enable network access to EDGAR.

### Using the four views

- **Disclosure comparison.** Compare bundled issuers or use **Add from EDGAR** to find a ticker/name and store its latest two original 10-Ks. Inspect extraction previews and warnings, choose alignment settings, filter changes, and export CSV/JSON. Fiscal period ends and filing dates remain separate.
- **Research assistant.** Use a prompt card or type a question. Conversations are saved in this browser. Answers include warnings, dated quotes, cited passages, and tool operations from the Responses API agent. The tools cover company resolution, filing retrieval and synchronization, full-text search and passage reading, risk comparison, stored keyword search, and market data.
- **Market monitor.** Start with stored companies or add a ticker. Select 1D for five-minute bars, 1W for 30-minute bars over five sessions, or 1M through 2Y for daily history. Intraday timestamps are UTC. Daily quote metrics remain daily regardless of chart range. Manual/automatic refresh and date-only filing markers are available.
- **Data & sources.** Inspect counts, filter filings, read source paragraphs, verify extraction, or refresh a document from EDGAR. Refresh confirms replacement of stored text; changed paragraphs invalidate dependent comparisons.

Disclosure comparison opens in **Summary view**, showing six compact passages per
page. Select a card or **Compare Diff** to open a wide detail drawer with the
source excerpt, review signals, and both filing passages. Toggle **Highlight Diff**
for plain reading, use **Prev / Next** or the arrow keys to move through filtered
results, and press **Esc** to close. **Ask AI** opens the research assistant with a
removable source-context reference; it preserves your draft and waits for you to
send. **Classic view** restores the original inline comparison without rerunning
the analysis. See [comparison views and rollback](docs/disclosure_preview.txt).

The SEC ticker directory is cached for 24 hours and submissions for 15 minutes. The app checks accession numbers before downloading documents and reuses comparisons with matching source paragraphs and settings. When EDGAR is unavailable, stored filings are identified as such. Market data uses a two-minute cache and retains the original timestamp on fallback. The first embedding comparison downloads MiniLM (about 90 MB). TF-IDF needs no model download.

```powershell
python -m pytest -q
python scripts/fetch_filings.py              # reconstitute the bundled documents/extractions
python scripts/build_annotation_sample.py    # regenerate the 20 candidates
```

## Deployment

For the course demo, the built React site and FastAPI can be shared through a
temporary Cloudflare Quick Tunnel. Visitors receive an HTTPS URL while the application
and SQLite database stay on the host computer. No cloud account or Git push is needed.
The host computer, API server, and tunnel must remain running. Stop the tunnel after
the demo; its URL changes on the next launch. See [Public demo setup](docs/public_demo.md)
for commands and shutdown instructions. This is public demo access, not permanent hosting.

Streamlit Community Cloud does not deploy this replacement application. The old remote
app is not changed by local file removal; its owner can shut it down independently.
Permanent cloud hosting remains a separate deployment task.

## Command-line comparisons

List filing IDs and their actual period-end/filing dates:

```text
python -m riskdiff list
```

Compare two filings from the same company, in chronological order:

```text
python -m riskdiff compare --old INTC_FY2024 --new INTC_FY2025 --method embeddings --out outputs/intel.json
python -m riskdiff compare --old INTC_FY2024 --new INTC_FY2025 --method tfidf --out outputs/intel-tfidf.csv
python -m riskdiff compare --old INTC_FY2024 --new INTC_FY2025 --method literal --out outputs/intel-literal.csv
```

Use `--threshold 0.65`, for example, to change the embedding matching threshold.
Defaults are 0.60 for embeddings and 0.30 for TF-IDF. Literal comparison matches only
identical normalized paragraphs and uses a fixed threshold of 1.0. Fiscal-year labels
follow different company calendars; consult the listed dates when choosing filings.

Outputs are written to the requested path. CSV includes full source paragraphs and
IDs, SEC URLs, labels, scores/reasons, categories with keyword evidence, and extractive
summaries with source offsets. CLI JSON includes nested paragraphs, comparison
parameters and extraction diagnostics; UI JSON uses a flattened `results` format.

| Label | Interpretation |
| --- | --- |
| Unchanged | Identical normalized disclosure text |
| Minor rewording | Small lexical change without a number/negation review cue |
| Potential substantive revision | Larger wording change or a number/negation cue |
| Potential addition / deletion | A paragraph with no accepted counterpart |
| Uncertain match / needs review | Weak or ambiguous correspondence |

Categories are cybersecurity, regulatory, supply_chain, competition,
financial_condition, macroeconomic and other. Multiple categories can apply. Summaries
quote source text; they do not generate new claims. Labels and ranking are preliminary
review aids, not measures of financial severity or investment advice. No validated
real-data accuracy is currently reported.

## Download or restore source data

[data/manifest.json](data/manifest.json) contains source URLs, accession numbers,
dates and checksums. To restore missing source files, identify your SEC requests with
your own real contact email (replace the example):

```powershell
$env:SEC_USER_AGENT = "Your Project your.real.email@example.edu"
python scripts/fetch_filings.py
```

On macOS/Linux, set the variable with
`export SEC_USER_AGENT="Your Project your.real.email@example.edu"` before running the
same Python command. The contact is read at runtime and is not stored in the manifest.

`fetch_filings.py` skips existing downloads and re-extracts sections. Add `--force`
only when you intend to re-download all source filings. For the configured ten-company
scope, `python scripts/expand_corpus.py --as-of 2026-11-28` discovers missing company
pairs and preserves existing ones. It is not an arbitrary ticker-import command.
Refresh data before annotation: changing source text can invalidate a labeling batch.

## Annotation and evaluation

For the supplied evaluation batch, give each of two independent annotators one of
[annotator_a.csv](annotation/batch1/annotator_a.csv) and
[annotator_b.csv](annotation/batch1/annotator_b.csv), together with the
[annotation guidelines](annotation/annotation_guidelines.md). Both files contain the
same 200 examples with blank human fields and no model predictions. Keep the sampling
manifest with the coordinator until the independent pass is complete.

After both files are filled:

```text
python -m riskdiff reconcile annotation/batch1/annotator_a.csv annotation/batch1/annotator_b.csv --manifest annotation/batch1/manifest.json --out annotation/batch1/consensus.csv
```

Resolve rows marked `needs_review`: fill the final judgments, preserve both original
annotator columns and set `adjudication=resolved`. Then tune and evaluate:

```text
python -m riskdiff evaluate annotation/batch1/consensus.csv --manifest annotation/batch1/manifest.json --split tune --settings config/evaluation_defaults.json --out outputs/tune.json
python -m riskdiff freeze-settings outputs/tune.json --out outputs/frozen-settings.json
python -m riskdiff evaluate annotation/batch1/consensus.csv --manifest annotation/batch1/manifest.json --split test --settings outputs/frozen-settings.json --out outputs/test.json
```

Choose parameters using tuning companies only; freeze the selected tuning run before
looking at test results. The supplied batch has 60 tuning examples and 140 test
examples, separated by company. Empty labels or unresolved disagreements are rejected.
Metrics cover change detection, category classification and sampled ranking precision.
They are relative to the sampled candidate set, not exhaustive filing-level recall.
See [evaluation methodology](docs/evaluation_plan.md) for definitions and limitations.

To create a separate batch without overwriting human work:

```text
python -m riskdiff prepare-annotations --out annotation/batch2 --count 200 --seed 410
```

## Pipeline

1. **Ingestion.** The bundled corpus keeps original filing HTML in `data/raw/` with a manifest.
   Live lookup resolves the name or ticker to a CIK and checks the issuer’s SEC submissions for original
   10-Ks. It reuses stored filings by accession and sends newly downloaded documents to the same
   extractor. The database stores the source URL, raw document hash, extraction diagnostics and paragraphs.
   For full-text research, `filing_documents` archives the compressed original HTML and
   `filing_passages` stores searchable passages independently of the risk-factor extraction.
   A new investigation checks EDGAR for the requested fiscal periods. It reuses indexed documents
   and backfills older database records on demand. If EDGAR is unavailable, the response reports
   the limitation and searches matching local filings. Fiscal period bounds apply to period-end dates.
2. **Section extraction.** Flatten the HTML into ordered text blocks (one per leaf block
   element or table row). Find every block that looks like an "Item 1A" heading and span
   to the next "Item 1B / 1C / 2" heading; the table-of-contents entry gives a near-empty
   span, so the longest span is taken. If there is no Item 1A heading, fall back to a
   standalone "Risk Factors" heading bounded by the next recognised section title. Page
   numbers, "Table of Contents" links, and running headers/footers are removed, and
   paragraphs cut by a page break are rejoined. Warnings are raised when the section is
   missing, short, implausibly large, lacks an end marker, or came from the fallback.
   The Explorer shows the start/end markers, first and last passages, and section length, and
   accepts manually pasted text. Bundled overrides use `data/manual/`; live overrides use the database.
   Failed extraction blocks comparison. The Explorer asks readers to confirm uncertain boundaries,
   and the agent displays extraction warnings alongside the affected findings.
3. **Paragraph preprocessing.** Each block becomes a paragraph with a stable ID
   (`<filing>_p<position>`), original text, normalised text, a content hash, and heading
   context. Headings (bold, italic/underlined, or larger-font short blocks) are kept as
   their own units because risk headings are often full sentences whose wording matters.
   Normalisation only unifies Unicode forms, quotes, dashes, and whitespace; case,
   numbers, dates, punctuation, and negation are untouched. Only blocks with no letters
   or digits are filtered; short passages are kept.
4. **Alignment.** Identical normalised paragraphs are paired first, in order. For the
   rest, cosine similarity is computed either from `all-MiniLM-L6-v2` sentence embeddings
   (cached per filing in `data/cache/`; long paragraphs are split into chunks under the token limit and averaged, so nothing is truncated) or from TF-IDF vectors (unigrams and bigrams,
   stop words kept). Pairs at or above the threshold are accepted greedily from the
   highest similarity down, and only if both paragraphs are still free, so the matching
   is deterministic and one-to-one. A match is flagged *ambiguous* when a competing
   candidate scores within 0.05 of it. Unmatched paragraphs are kept.
5. **Change flags** (separate from alignment; see below).
6. **Ranking and export.** Review-priority ordering, CSV/JSON download, annotation files.

## Heuristic labels

Defaults live in `riskdiff/config.py`. **They are preliminary and have not been
validated.** High embedding similarity is never treated as evidence that meaning is
unchanged.

| Label | Rule |
| --- | --- |
| Unchanged | Matched pair whose normalised text is identical. |
| Uncertain match / needs review | Matched, but similarity is within 0.10 above the threshold, or the match is ambiguous and the texts differ by at least the minor-edit cutoff. |
| Minor rewording | Matched; lexical change below the minor-edit cutoff (default 0.15) and no review cue. |
| Potential substantive revision | Matched; lexical change at or above the cutoff, **or** a small edit that changes a number or negation term (this escalation can be switched off in the app). |
| Potential addition | New paragraph with no match. |
| Potential deletion | Old paragraph with no match. |

- *Lexical change* = 1 − `difflib.SequenceMatcher` ratio over lower-cased word tokens.
- *Matching threshold defaults*: 0.60 for embeddings, 0.30 for TF-IDF.
- *Review cues*: numbers present on one side only (amounts, percentages, years) and
  negation terms whose counts differ ("not", "no longer", "cannot", ...). They are shown
  as cues; they do not reliably indicate significance. A fiscal year rolling forward
  triggers the number cue, for example.

### Review priority

A transparent ordering score in [0, 1] - **not** financial severity, probability, or
business importance. No learning is involved.

```
priority = base(label)
         + 0.40 x lexical change            (matched pairs)
         + 0.20 x min(1, words / 150)       (unmatched passages)
         + 0.10 per cue type present        (numbers, negation; matched pairs)
         + 0.05 if the match is ambiguous
base: addition 0.70, deletion 0.70, uncertain 0.50, substantive 0.40, minor 0.05, unchanged 0
```

Every result shows the reason it was flagged.

## Verification and troubleshooting

```text
python -m pytest -q
python scripts/validate_corpus.py --report outputs/validation_results.json
```

The corpus validator runs ten pairs with all three methods and writes comparison
exports under `outputs/comparisons/`. It checks data integrity, paragraph coverage and
summary traceability. These checks do not establish human-label accuracy.

| Issue | Action |
| --- | --- |
| Missing Python package | Install requirements using the same Python interpreter that launches the application |
| Embedding model unavailable | Allow its first download, or use TF-IDF / literal comparison |
| SEC HTTP 403 | Check your real-contact User-Agent; stop and retry later rather than bypassing the rejection |
| Short or incomplete section | Inspect the original filing and supply a complete Risk Factors section; short manual overrides are rejected |
| Modified paragraph cache | Re-extract from the source with `python scripts/fetch_filings.py`; review any affected annotations |
| Unicode error in a Windows terminal | Set `PYTHONIOENCODING=utf-8` as in the installation instructions |

Matching is one-to-one and may misclassify split/merged paragraphs. Extraction,
categories, numeric cues and summaries remain heuristic and require source review.

## Known limitations

- **Splits and merges are not properly supported.** Matching is strictly one-to-one. If a
  paragraph is split in two, one half matches and the other appears as a "Potential
  addition" (the reason text says when a close passage was already taken). Reordered and
  restructured sections inflate additions and deletions the same way.
- Thresholds, cutoffs, and priority weights are hand-set and unvalidated.
- The labels measure wording change. A one-word edit can matter and a full rewrite may
  not; the number and negation cues are crude and noisy.
- Long paragraphs are embedded as an average of chunks, which can blur a change that
  sits in one part of a long passage. TF-IDF sees the whole paragraph but not paraphrase.
- Greedy matching is not globally optimal.
- Extraction is rule-based and tuned on three filers. Intel needs the fallback path.
  Paragraphs split by a page break at a sentence boundary cannot be detected and stay
  split. Heading detection depends on inline styling. Tables inside the section are
  flattened to one line per row.
- Paragraph IDs are positional: stable for a given extraction, but they change if the
  extraction rules change.
- The bundled corpus covers ten companies (20 filings). Live discovery expands coverage; extraction and label quality have not been validated across all issuers.

## Project layout

```
frontend/                   React + TypeScript pages, design tokens, Vite build, browser tests
riskdiff/
  api.py                    FastAPI adapter and built frontend hosting
  __main__.py               command line (list, compare, annotation and evaluation)
  config.py                 scope (companies, filings), paths, all heuristic defaults
  ingest.py, edgar_live.py  bundled downloads, live SEC discovery and metadata cache
  extract.py                HTML -> text blocks, Item 1A location, warnings
  preprocess.py             paragraph segmentation, IDs, normalisation, heading context
  align.py                  embeddings (chunked, cached), TF-IDF, literal, one-to-one matching
  changes.py                change labels, review cues, review priority, word diff
  enrichment.py             keyword risk categories and extractive summaries
  pipeline.py               glue between the stages
  export.py                 CSV/JSON export, annotation template, candidate sampling
  evaluation.py             annotation reconciliation, tuning and test metrics
  db.py, research.py        SQL repository and shared research operations
  agent.py                  OpenAI Responses tools, citations, traces and research logs
  market.py                 daily/intraday quotes, caching and stored snapshots
  io_utils.py               hashing and atomic JSON writes
scripts/                    corpus preparation, validation, annotation and demo sharing
tests/                      pipeline, backend, EDGAR, SQL, agent, market and HTTP API tests
sql/schema.sql              standalone MySQL 8 schema
config/                     evaluation defaults
data/raw/                   original filing HTML        data/extracted/  extracted text, paragraphs, diagnostics
data/manifest.json          sources, accession numbers, dates and checksums
annotation/                 guidelines, template, candidates and the 200-example batch1
docs/                       implementation notes, evaluation plan, team handoff, progress report
```

## Documentation

- [Implementation reference](docs/implementation.md): processing stages and defaults.
- [Evaluation methodology](docs/evaluation_plan.md) and [annotation guidelines](annotation/annotation_guidelines.md).
- [Team handoff / development progress](docs/team_handoff.md).
- [React workspace](docs/react_workspace.md) and [public demo setup](docs/public_demo.md).

Virtual environments, `.env`, embedding caches, the local database and generated
`outputs/` stay local and are not committed.
