# Riskdiff: Software Documentation

Detecting Emerging Risks in Corporate SEC Filings  
CS 410 · Text Information Systems · Fall 2026  
University of Illinois Urbana-Champaign  
Jiajun Gao, Yingcheng Deng, Sihan Wang, Zhenhan Zhao

[Repository](https://github.com/jiajun-gao/CS410_final_project_sec-risk-detection) · [Live demo](https://additions-stopped-describe-adaptor.trycloudflare.com/) · [README](../README.md)

## Contents

- [1. Using Riskdiff](#1-using-riskdiff)
  - [Getting started](#getting-started)
  - [Installation](#installation)
  - [User guide](#user-guide)
  - [Example: Apple](#example-apple)
  - [Command-line interface](#command-line-interface)
- [2. Implementation](#2-implementation)
  - [System architecture](#system-architecture)
  - [Data collection and preprocessing](#data-collection-and-preprocessing)
  - [Paragraph alignment and change detection](#paragraph-alignment-and-change-detection)
  - [Risk categories, summaries, and ranking](#risk-categories-summaries-and-ranking)
  - [Research assistant, market data, and storage](#research-assistant-market-data-and-storage)
  - [API and code organization](#api-and-code-organization)
- [3. Testing and evaluation](#3-testing-and-evaluation)
- [4. Limitations and troubleshooting](#4-limitations-and-troubleshooting)

## 1. Using Riskdiff

### Getting started

Riskdiff compares the Risk Factors (Item 1A) sections of two annual SEC Form 10-K filings from the same company. It matches corresponding passages, flags changes, and links the results to the original filings. Users can also ask questions about the disclosures and view market data alongside filing dates.

The bundled data contains 20 filings from 10 companies: AAPL, AMZN, CAT, INTC, JNJ, JPM, MSFT, NVDA, WMT, and XOM. Other companies can be added through SEC EDGAR.

Open the [live demo](https://additions-stopped-describe-adaptor.trycloudflare.com/) to try the software without installing anything or supplying an API key. The four workspaces are accessible from the sidebar:

| Workspace | What you can do |
| --- | --- |
| Disclosure comparison | Compare filings, filter results, read source passages, and export changes. |
| Research assistant | Ask questions about disclosures and market data. |
| Market monitor | View stock quotes, price history, and filing dates. |
| Data & sources | Browse filings, inspect extracted text, and check database status. |

The demo is hosted through a temporary Cloudflare tunnel. If it is unavailable, follow the local installation instructions below.

### Installation

#### Requirements

- Python 3.11 or later (3.11–3.13 tested)
- Node.js 20.19+ or 22.12+ and npm
- Git
- SQLite (recommended for local use) or MySQL 8 for database-backed features

No GPU is required. TF-IDF and literal comparisons of bundled filings work without credentials or a database server. Internet access is needed to install dependencies, download the MiniLM model on first use, or access live services.

#### Set up the backend

Clone the repository and create a virtual environment.

**macOS / Linux**

```bash
git clone https://github.com/jiajun-gao/CS410_final_project_sec-risk-detection.git
cd CS410_final_project_sec-risk-detection
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
[ -f .env ] || cp .env.example .env
```

**Windows (PowerShell)**

```powershell
git clone https://github.com/jiajun-gao/CS410_final_project_sec-risk-detection.git
cd CS410_final_project_sec-risk-detection
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
$env:PYTHONIOENCODING = "utf-8"
```

If PowerShell blocks activation, use `.\.venv\Scripts\python.exe` instead of `python` for the Python commands. `requirements-lock.txt` records the backend versions tested on Windows with Python 3.12.

#### Configure `.env`

For a local SQLite database, add or uncomment this line in `.env`:

```dotenv
RISKDIFF_DATABASE_URL=sqlite:///data/cache/riskdiff.sqlite3
```

The application creates the database tables on connection. Configure the following settings only as needed:

| Variable | Used for |
| --- | --- |
| `SEC_USER_AGENT` | Live SEC requests; provide a project name and a real contact email. |
| `LLM_API_KEY` | OpenAI API access for the research assistant. |
| `LLM_MODEL` | A model available to your API account. The example configuration uses `gpt-6-luna`. |
| `LLM_REASONING_EFFORT` | A model-compatible effort, such as `medium`. Use `omit` for models without reasoning support. |
| `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_DATABASE` | MySQL configuration if not using SQLite. See the [README](../README.md#database-and-credentials). |

Without a SQLite URL, the application attempts to connect using the MySQL settings. Keep `.env` out of version control and restart the backend after changing it.

#### Run locally

Start FastAPI from the repository root with the Python environment active:

```bash
python -m uvicorn riskdiff.api:app --host 127.0.0.1 --port 8000
```

Open a second terminal in the repository root and start the frontend:

```bash
cd frontend
npm ci
npm run dev
```

Visit [http://127.0.0.1:5173/](http://127.0.0.1:5173/). Vite forwards API requests to port 8000. Keep both terminals running.

To serve a production build instead, stop the existing backend, then run the following from the repository root with the Python environment active:

```bash
cd frontend
npm ci
npm run build
cd ..
python -m uvicorn riskdiff.api:app --host 127.0.0.1 --port 8000
```

Visit [http://127.0.0.1:8000/](http://127.0.0.1:8000/). FastAPI must start after the frontend build to mount the static files. Check [API health](http://127.0.0.1:8000/api/health) if the frontend cannot connect. If the database is unavailable, bundled-file comparisons remain available, but database-dependent features are limited.

### User guide

#### Disclosure comparison

1. Select a company in the sidebar. For a company outside the bundled corpus, click **Add from EDGAR** and search by name or ticker to retrieve its latest two original annual 10-Ks.
2. Choose the **Earlier filing** and **Later filing**. Click **Inspect source extraction** to review the section boundaries, metadata, and extracted text. Acknowledge uncertain extractions before comparing. Failed or missing extractions cannot be compared.
3. Choose an alignment method and click **Compare filings**. The first usable pair with complete or manual extractions is compared automatically using TF-IDF; rerun the comparison after changing the selection or settings.
4. Filter by change type, risk category, or passage text. Toggle **Headings** to include or exclude headings.
5. Click **Compare Diff** to read the old and new passages, see the reason for the label, and follow the SEC source link. Toggle **Highlight Diff** to show or hide edits. Use **Prev / Next** or the arrow keys to move between results; press Esc to close the drawer.
6. Click **Export comparison** to download CSV or JSON. The export includes all rows, not just the filtered results.

**Summary view** displays six passages per page. **Classic view** shows the same results in an inline layout. **Ask AI** opens the research assistant with the selected source context; it does not send a question automatically.

| Comparison setting | Default |
| --- | ---: |
| TF-IDF threshold | 0.30 |
| MiniLM threshold | 0.60 |
| Literal threshold (fixed) | 1.00 |
| Minor-edit cutoff | 0.15 |
| Number/negation escalation | On |

Higher matching thresholds may leave more passages unmatched. See [change detection](#paragraph-alignment-and-change-detection) for how the settings affect the results.

#### Research assistant

Open **Research assistant** (`/#research`) and select a suggested prompt or enter your own question. For example:

> What changed in Apple's AI-related risk disclosures between FY2025 and FY2026? Cite the relevant passages from both filings.

Press Enter or click Send. Shift+Enter inserts a line break. The response and tool trace appear together when processing finishes. Check the cited passages, dates, and extraction warnings. The question and any attached source context must fit within 8,000 characters.

The browser saves up to 20 conversations; the model receives up to eight previous messages. **Stop waiting** cancels the browser request, although the server may continue processing it. Deleting a conversation removes browser history, not server logs.

#### Market monitor

Open **Market monitor** (`/#market`), select or add a ticker, and choose a chart range.

| Range | Data shown |
| --- | --- |
| 1D | Five-minute bars from the latest trading session |
| 1W | 30-minute bars from the latest five trading sessions |
| 1M, 3M, 6M, 1Y, 2Y | Daily price history (1Y by default) |

Intraday timestamps use UTC. Quote cards report daily statistics regardless of the selected range. Toggle filing markers to display filing dates, and refresh manually or every two, five, or fifteen minutes while the page is active. Check the source and timestamp before using a quote; cached or unavailable data is marked in the interface. Adding a ticker to the watchlist does not retrieve SEC filings.

#### Data & sources

Open **Data & sources** (`/#sources`) to check the database connection and inventory. Click **Refresh inventory**, filter by company or extraction status, and select **Inspect** to read a filing's extracted passages and source metadata.

**Verify extraction** shows diagnostics and options for manual replacement or automatic restoration. A manual replacement must contain at least 15,000 non-padding characters. **Refresh from EDGAR** replaces the stored extraction after confirmation. Changes to the extracted passages invalidate dependent comparisons, which must then be rerun. Avoid editing the shared demo data during routine inspection.

### Example: Apple

Select AAPL and compare FY2025 with FY2026 using TF-IDF at threshold 0.30, with the remaining settings at their defaults.

| Filing | Period end | Filing date | Passages |
| --- | --- | --- | ---: |
| FY2025 | Sep. 27, 2025 | Oct. 31, 2025 | 106 |
| FY2026 | Sep. 26, 2026 | Nov. 3, 2026 | 121 |

The following results were observed in the live application on December 4, 2026, and match the [corpus validation report](validation_results.json):

| Change label | Rows |
| --- | ---: |
| Potential addition | 20 |
| Potential substantive revision | 31 |
| Potential deletion | 5 |
| Uncertain match / needs review | 1 |
| Minor rewording | 29 |
| Unchanged | 40 |
| **Total** | **126** |

There are 101 matched pairs, five unmatched earlier passages, and 20 unmatched later passages. The interface reports 86 changed rows, including minor edits and uncertain matches.

To explore the results, select **Additions** and find the passage about autonomous AI agents. Open **Compare Diff** to inspect the text and SEC link. Next, filter by **Supply Chain** or **Regulatory**, inspect another passage, and export the results. The two filings are also available in **Data & sources**.

A potential addition means the algorithm found no accepted counterpart; it does not prove the topic was absent from the earlier filing. These counts describe system output, not measured accuracy, and may change with the source text or settings.

### Command-line interface

From the repository root, use the CLI to list available filings or compare them without the frontend:

```bash
python -m riskdiff list
python -m riskdiff compare --old AAPL_FY2025 --new AAPL_FY2026 --method tfidf --out outputs/apple-tfidf.csv
python -m riskdiff compare --old AAPL_FY2025 --new AAPL_FY2026 --method embeddings --out outputs/apple-semantic.json
python -m riskdiff compare --old AAPL_FY2025 --new AAPL_FY2026 --method literal --out outputs/apple-literal.csv
```

Use `--threshold 0.65`, for example, to override the semantic matching threshold. CSV includes source text and IDs, SEC links, labels, scores, explanations, categories, and summary offsets. CLI JSON includes nested paragraph objects, settings, and diagnostics; web JSON uses flattened results. Additions have no old paragraph, and deletions have no new paragraph.

---

## 2. Implementation

### System architecture

React and TypeScript implement the four workspaces. FastAPI handles request validation, serves the built frontend, and calls the Python research services. The web interface and CLI share the same comparison pipeline. The frontend renders backend results, including redlines, as escaped text rather than inserting raw HTML.

```mermaid
flowchart TD
    UI[React / TypeScript] --> API[FastAPI]
    API --> R[Research service]
    API --> A[Research agent]
    API --> M[Market service]
    A --> R
    A --> M
    A --> L[OpenAI Responses API]
    R --> P[Comparison pipeline]
    R --> E[EDGAR retrieval]
    E --> SEC[SEC EDGAR]
    P --> F[(Local filings and caches)]
    R --> DB[(SQLite / MySQL)]
    A --> DB
    M --> DB
    M --> Y[Yahoo Finance]
    CLI[Python CLI] --> P
```

### Data collection and preprocessing

The [corpus manifest](../data/manifest.json) records SEC URLs, accession numbers, filing dates, fiscal period ends, and checksums. For live retrieval, `edgar_live.py` resolves the company to its Central Index Key (CIK), retrieves filing metadata, and downloads original annual 10-Ks. Existing filings are reused by accession number. The ticker directory is cached for 24 hours and submission metadata for 15 minutes. Stored fallback data is marked if live retrieval fails.

The extraction module (`extract.py`) converts HTML into ordered text blocks and identifies Item 1A through the next recognized section heading (Item 1B, 1C, or 2). It chooses the longest candidate section to avoid the table-of-contents entry. If no numbered heading is found, it falls back to a standalone Risk Factors heading and records a warning. Page artifacts are removed, and some paragraphs interrupted by page breaks are rejoined.

`preprocess.py` preserves the original text, positional paragraph IDs, order, hashes, word counts, and heading context. It normalizes Unicode, quotes, dashes, and whitespace without discarding case, numbers, dates, punctuation, or negation. Headings are retained as separate passages; blocks containing no letters or digits are removed. IDs remain stable as long as the extraction is unchanged.

To restore missing bundled sources, configure `SEC_USER_AGENT` and run `python scripts/fetch_filings.py`. Existing downloads are reused unless `--force` is specified. Changes to source text may invalidate comparisons and annotation batches.

### Paragraph alignment and change detection

```mermaid
flowchart TD
    A[Earlier and later 10-Ks] --> B[Extract and normalize Item 1A]
    B --> C[Pair identical passages]
    C --> D{Matching method}
    D -->|Literal| E[Leave remaining passages unmatched]
    D -->|TF-IDF| F[Unigram and bigram vectors]
    D -->|Semantic| G[MiniLM embeddings]
    F --> H[Cosine similarity and greedy matching]
    G --> H
    H --> I[Matched and unmatched passages]
    E --> I
    I --> J[Change labels and review cues]
    J --> K[Risk tags and extractive summaries]
    K --> L[Rank and export]
```

#### Alignment

`align.py` supports three matching methods:

| Method | Implementation |
| --- | --- |
| Literal | Matches identical normalized passages only. |
| TF-IDF | Fits unigram and bigram vectors on both filings using scikit-learn, with sublinear term frequency and stop words retained. |
| Semantic | Encodes passages with `all-MiniLM-L6-v2`. Long passages are split into token-limited chunks, combined using a token-weighted mean, and normalized. |

Both vector methods use cosine similarity:

$$
\cos(x,y)=\frac{x\cdot y}{\lVert x\rVert_2\lVert y\rVert_2}
$$

Identical normalized passages are paired first in document order. The remaining candidates are sorted by decreasing similarity, and a pair is accepted if its score meets the threshold and neither passage has been assigned. Ties are broken by position. A non-exact match is ambiguous if a competing candidate meets the threshold and scores at least the accepted score minus 0.05; exact-matched alternatives are excluded.

For *m* earlier and *n* later passages, the similarity matrix contains *m × n* entries. The greedy assignment is deterministic but not globally optimal. TF-IDF serves as a lexical baseline, while embeddings can match paraphrases. Cached embeddings are keyed by text hashes, model revision, library version, and algorithm identity.

#### Change detection

`changes.py` computes lexical change separately from alignment similarity. The change ratio is `1 − SequenceMatcher ratio` over lowercased token sequences. Number and negation cues are based on differences in token counts.

Matched pairs are labeled in the following order, using the default cutoffs:

| Condition | Label |
| --- | --- |
| Identical normalized text | Unchanged |
| Similarity below threshold + 0.10, or ambiguous match with change ratio ≥ 0.15 | Uncertain match / needs review |
| Change ratio &lt; 0.15 and either no cue or cue escalation is off | Minor rewording |
| Change ratio ≥ 0.15, or smaller edit escalated by a number/negation cue | Potential substantive revision |

An unmatched later passage is a **Potential addition**; an unmatched earlier passage is a **Potential deletion**. Each result includes an explanation and, when available for an unmatched passage, its closest candidate. Word-level redlines are computed separately on the original text.

### Risk categories, summaries, and ranking

#### Risk categorization

`enrichment.py` applies case-insensitive regular expressions to the later passage (earlier for deletions). Multiple tags may apply. The primary category is the one with the most distinct matched keyword strings, with alphabetical tie-breaking. A passage with no matches receives `other`.

| Category | Example keywords |
| --- | --- |
| Cybersecurity | Ransomware, data breach, unauthorized access |
| Regulatory | Compliance, litigation, antitrust |
| Supply chain | Suppliers, manufacturing, logistics |
| Competition | Market share, pricing pressure |
| Financial condition | Debt, liquidity, interest rates |
| Macroeconomic | Inflation, recession, tariffs |
| Other | No matching keywords |

The matching keywords are returned as evidence. This is a rule-based classifier, not an LLM or a trained classification model.

#### Extractive summaries

Summaries use text from the later passage, or the earlier passage for deletions. For matched substantive revisions and uncertain matches, the algorithm favors a new sentence least similar to sentences in the earlier passage. Otherwise, it selects the first sentence. Sentence splitting accounts for common abbreviations and decimals. Excerpts longer than 420 characters are marked as truncated. The source passage and character offsets identify the exact excerpt.

#### Review priority

The ranking starts with a base score determined by the change label:

| Label | Base score |
| --- | ---: |
| Addition / deletion | 0.70 |
| Uncertain match | 0.50 |
| Substantive revision | 0.40 |
| Minor rewording | 0.05 |
| Unchanged | 0.00 |

For matched changed passages, add `0.40 × change ratio`, `0.10` for each number/negation cue type present, and `0.05` for ambiguity. For unmatched passages, add `0.20 × min(1, word count / 150)` instead. Scores are capped at 1 and rounded to four decimals. Unchanged passages always receive zero; ties are broken by passage order and side.

For example, a substantive revision with a change ratio of 0.25, one number cue, and no ambiguity receives `0.40 + 0.40 × 0.25 + 0.10 = 0.60`.

The score determines review order. It is not a confidence score or a measure of financial risk.

### Research assistant, market data, and storage

#### Research assistant

`agent.py` uses the OpenAI Responses API to answer questions through five function tools:

| Tool | Function |
| --- | --- |
| `resolve_company` | Resolve company name or ticker to CIK. |
| `fetch_company_10k_filings` | Retrieve filings, source metadata, and warnings. |
| `compare_risk_factors` | Compare filings with TF-IDF or embeddings. |
| `search_stored_changes` | Search stored results by keyword or label. |
| `get_stock_price` | Retrieve dated quotes and price history. |

```mermaid
sequenceDiagram
    participant U as User
    participant A as Agent
    participant L as OpenAI API
    participant T as Research tools
    U->>A: Question and recent context
    A->>L: Instructions and tool schemas
    loop Tool calls
        L->>A: Tool call and call ID
        A->>T: Validate and execute
        T-->>A: Evidence or error
        A->>L: Result with call ID
    end
    L-->>A: Final answer
    A-->>U: Answer, citations, warnings, and trace
```

Tool arguments are validated locally. The model has no arbitrary SQL execution tool. It is instructed to cite paragraph IDs, filing dates, and SEC URLs; treat retrieved text as evidence rather than instructions; and keep market quotes separate from disclosure analysis. Users should still check citations against the original sources.

#### Market data

`market.py` uses Yahoo Finance through `yfinance` for daily and intraday prices. A two-minute cache reduces repeated requests. If the provider fails, the service can return the previous in-memory result or a stored quote, retaining its original timestamp and indicating missing history. Filing markers show dates, not evidence that a disclosure caused a price change.

#### Storage and privacy

SQLAlchemy supports SQLite and MySQL through `db.py`. Seven tables store companies, filings, paragraphs, comparisons, change rows, market snapshots, and agent logs. Comparison results are reused when source text and settings match. Changed extraction data invalidates dependent comparisons, and the API checks source revisions before comparison.

Server credentials are not sent to the browser. Research questions, recent context, and evidence are sent to OpenAI with `store=False`; the local database retains completed queries, tool traces, and responses. Chat history and watchlist preferences are stored in the browser. API requests may incur charges. The public demo has no login or per-user database isolation, so do not submit confidential information.

### API and code organization

#### REST API

The API is defined in [`riskdiff/api.py`](../riskdiff/api.py). Interactive OpenAPI documentation is available at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) when the backend is running.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/api/health` | API and database status |
| GET | `/api/catalog` | Companies, filings, and defaults |
| GET | `/api/filings/{fid}/extraction` | Source passages and diagnostics |
| PUT | `/api/filings/{fid}/extraction` | Save manual extraction |
| POST | `/api/filings/{fid}/restore` | Restore automatic extraction |
| POST | `/api/filings/{fid}/refresh` | Refresh stored filing from EDGAR |
| POST | `/api/companies/fetch` | Retrieve latest two annual 10-Ks |
| POST | `/api/comparisons` | Compare filings and return results and exports |
| GET | `/api/agent/status` | Assistant configuration status |
| POST | `/api/agent/messages` | Run research assistant |
| POST | `/api/market/quotes` | Retrieve market data and filing dates |
| GET | `/api/data/status` | Database inventory |
| POST | `/api/database/reconnect` | Reconnect database |

#### Repository layout

| Path | Responsibility |
| --- | --- |
| [`frontend/src/`](../frontend/src/) | Web interface and client state |
| [`riskdiff/__main__.py`](../riskdiff/__main__.py) | CLI |
| [`riskdiff/config.py`](../riskdiff/config.py) | Defaults and data configuration |
| [`ingest.py`](../riskdiff/ingest.py), [`edgar_live.py`](../riskdiff/edgar_live.py) | Filing ingestion and live lookup |
| [`extract.py`](../riskdiff/extract.py), [`preprocess.py`](../riskdiff/preprocess.py) | Extraction and normalization |
| [`align.py`](../riskdiff/align.py), [`changes.py`](../riskdiff/changes.py) | Alignment, change labels, redlines, and ranking |
| [`enrichment.py`](../riskdiff/enrichment.py) | Categories and summaries |
| [`pipeline.py`](../riskdiff/pipeline.py), [`export.py`](../riskdiff/export.py) | Comparison and export |
| [`research.py`](../riskdiff/research.py), [`db.py`](../riskdiff/db.py) | Shared services and persistence |
| [`agent.py`](../riskdiff/agent.py), [`market.py`](../riskdiff/market.py) | Research tools and market data |
| [`evaluation.py`](../riskdiff/evaluation.py) | Annotation, tuning, and metrics |
| [`data/`](../data/), [`annotation/`](../annotation/), [`config/`](../config/) | Corpus and evaluation inputs |
| [`scripts/`](../scripts/), [`tests/`](../tests/), [`frontend/tests/`](../frontend/tests/) | Setup, validation, and tests |

See also the [implementation reference](implementation.md), [React workspace](react_workspace.md), and [SQL schema](../sql/schema.sql).

---

## 3. Testing and evaluation

### Automated tests

Run the backend tests and corpus validator from the repository root:

```bash
python -m pytest -q
python scripts/validate_corpus.py --report outputs/validation_results.json
```

The validator checks source integrity, paragraph coverage, and summary offsets across all ten company pairs and all three matching methods. Semantic validation requires MiniLM.

With the API and Vite running, use another terminal for frontend checks:

```bash
cd frontend
npm run build
npm run format:check
npm run test:e2e
```

The browser tests use Microsoft Edge by default. Set `PLAYWRIGHT_CHANNEL=chrome` for installed Chrome. For bundled Chromium, run `npx playwright install chromium` and set `PLAYWRIGHT_CHANNEL=chromium`. Use a disposable local database. Automated agent and market tests use controlled provider responses instead of paid API calls.

The [December 1 team handoff](team_handoff.md) records these results:

| Check | Result |
| --- | --- |
| Corpus | 10 companies, 20 filings, 3,412 passages |
| Corpus validation | 30 comparisons; integrity, coverage, and offsets verified |
| Python tests | 98 passed |
| Browser tests | 32 passed |
| Frontend build and formatting | Passed |

These are recorded test results, not a new test run. The full [validation report](validation_results.json) is included in the repository.

### Manual checks

| Action | Expected behavior |
| --- | --- |
| Compare AAPL FY2025/FY2026 with TF-IDF | See the results in [Example: Apple](#example-apple). |
| Switch matching methods and rerun | Correspondences reflect the selected method. |
| Filter results and open Compare Diff | The selected result shows available source passages. |
| Export while filters are active | The file still contains all comparison rows. |
| Inspect an Intel filing | Acknowledge the extraction warning before comparison. |
| Ask a question with the assistant configured | A response with evidence or an explicit error appears. |
| Change the market chart range | History granularity changes; quote and history timestamps are displayed separately. |

### Human evaluation

The evaluation compares literal, TF-IDF, and semantic alignment on a shared set of candidate edges from the three methods. Candidates are deduplicated and sampled by company and label with seed 410. The 200 examples are split by company to reduce leakage of issuer-specific language:

| Split | Companies | Examples |
| --- | --- | ---: |
| Tuning | AMZN, INTC, WMT | 60 |
| Test | AAPL, CAT, JNJ, JPM, MSFT, NVDA, XOM | 140 |

Two annotators independently label changes, risk categories, and relevance without seeing model predictions. Agreement is measured before adjudication, including Cohen's kappa for change labels. Disagreements must be resolved before scoring.

As of December 4, 2026, both [annotator A](../annotation/batch1/annotator_a.csv) and [annotator B](../annotation/batch1/annotator_b.csv) contain 200 examples with blank change labels. Human-labeled accuracy results are therefore not available.

After annotation, reconcile the files:

```bash
python -m riskdiff reconcile annotation/batch1/annotator_a.csv annotation/batch1/annotator_b.csv --manifest annotation/batch1/manifest.json --out annotation/batch1/consensus.csv
```

Resolve `needs_review` rows, retain both original judgments, and mark adjudicated rows `adjudication=resolved`. Tune on the tuning companies, freeze the selected settings, then evaluate on the held-out companies:

```bash
python -m riskdiff evaluate annotation/batch1/consensus.csv --manifest annotation/batch1/manifest.json --split tune --settings config/evaluation_defaults.json --out outputs/tune.json
python -m riskdiff freeze-settings outputs/tune.json --out outputs/frozen-settings.json
python -m riskdiff evaluate annotation/batch1/consensus.csv --manifest annotation/batch1/manifest.json --split test --settings outputs/frozen-settings.json --out outputs/test.json
```

The tune command shows the starting configuration. Select the final settings using tuning results before inspecting test results. Each method runs independently on full filing pairs; an absent candidate is recorded as `Not selected by method`.

| Metric | Measures |
| --- | --- |
| Substantive precision, recall, F1 | Detection of substantive revisions, additions, and deletions |
| Per-label and macro F1 | Agreement on the six change labels |
| Primary-category accuracy and multilabel F1 | Agreement on risk categories |
| Sampled Precision@5/10/20 | Human relevance of the highest-ranked sampled candidates |

Recall and ranking precision apply to the candidate sample, not all filing passages. Functional tests do not establish classification accuracy. See the [evaluation protocol](evaluation_plan.md) and [annotation guidelines](../annotation/annotation_guidelines.md) for details.

## 4. Limitations and troubleshooting

### Limitations

- Extraction depends on HTML structure and headings. Both bundled Intel filings use a flagged fallback extraction.
- One-to-one matching cannot represent split or merged passages; extra pieces may be labeled as additions or deletions. Averaging embeddings can also obscure changes within long passages.
- Change labels, risk tags, and ranking are heuristic. Their thresholds and weights have not been validated against human judgments. Changes in wording do not necessarily reflect changes in underlying business risk.
- The bundled corpus covers ten companies. Other issuers may have different filing structures. Live data and the research assistant depend on external services.

Future work includes many-to-many alignment, broader extraction testing, human evaluation, and improved categorization. Form 10-Q and MD&A analysis are outside the current scope.

### Deployment

The public demo uses a Cloudflare Quick Tunnel to the host computer's FastAPI server and built frontend. The computer, server, and tunnel must remain running. Restarting the tunnel changes its URL. See [public demo setup](public_demo.md) and [demo reset](demo_reset.md) for host instructions. GitHub Pages alone cannot run the Python backend. Use local installation if the demo is unavailable.

Do not commit `.env`, database files, virtual environments, model caches, generated builds, or runtime logs.

### Troubleshooting

| Problem | What to check |
| --- | --- |
| Missing Python dependency | Activate the virtual environment and reinstall `requirements.txt`. |
| Frontend cannot connect | Check the backend terminal and `/api/health`. Vite uses port 5173 and FastAPI port 8000. |
| Port in use | Stop the previous server before starting another. |
| Built site missing | Run `npm run build` in `frontend/`, then restart FastAPI. |
| Database unavailable | Configure SQLite or repair MySQL, restart FastAPI, and use **Reconnect**. |
| SEC request fails or returns HTTP 403 | Check `SEC_USER_AGENT`, respect access restrictions, and retry later. Use bundled filings meanwhile. |
| Uncertain or failed extraction | Review diagnostics and the original SEC filing. |
| MiniLM unavailable | Allow the initial model download or use TF-IDF or literal matching. |
| Research assistant unavailable | Check database connectivity, API key, model, and reasoning effort. Restart after changes. |
| Market data stale or missing | Check timestamps and provider warnings. |
| Unexpected comparison results | Verify filing dates, source text, and comparison settings; rerun. |
| Evaluation rejected | Complete labels, resolve disagreements, and verify the manifest and frozen settings. |

### References

[SEC EDGAR APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) · [scikit-learn text features](https://scikit-learn.org/stable/modules/feature_extraction.html#text-feature-extraction) · [MiniLM](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) · [Python difflib](https://docs.python.org/3/library/difflib.html) · [FastAPI](https://fastapi.tiangolo.com/) · [React](https://react.dev/) · [OpenAI function calling](https://developers.openai.com/api/docs/guides/function-calling) · [yfinance](https://ranaroussi.github.io/yfinance/) · [Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)
