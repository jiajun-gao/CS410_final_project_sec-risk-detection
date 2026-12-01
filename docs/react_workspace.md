# React disclosure intelligence workspace

Four workspaces are available in React, TypeScript, and Vite, backed by a thin FastAPI
adapter: disclosure comparison, the research assistant, the market monitor, and
Data & sources. The legacy Streamlit frontend has been removed. React uses the
existing Python research services and configured database through FastAPI.

## Run locally

Requirements:

- Python 3.11 or newer and the project's existing Python dependencies.
- Node.js 20.19+ or 22.12+; Node.js 26.13.1 was used for local verification.
- npm; use the committed `frontend/package-lock.json` for reproducible installation.
- Optional SQLite or MySQL for persistent comparisons and live EDGAR additions.
- A real contact in `SEC_USER_AGENT` for EDGAR access. No LLM key is needed for
  disclosure comparison. The React client never receives server credentials.
- `LLM_API_KEY`, `LLM_MODEL`, and `LLM_REASONING_EFFORT` in the server's private `.env`
  for the research assistant. Existing Responses API configuration is preserved;
  see the main README for Luna and Astra settings.

From the repository root, install the Python dependencies:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Start the API in one terminal, also from the repository root:

```powershell
.\.venv\Scripts\python.exe -m uvicorn riskdiff.api:app --host 127.0.0.1 --port 8000
```

Start the frontend in a second terminal:

```powershell
cd frontend
npm ci
npm run dev
```

Open **http://127.0.0.1:5173/**. On macOS or Linux, replace the Python executable
above with `.venv/bin/python`. Vite proxies `/api` to the local server on port 8000.
Keep the servers running while using the preview. Stop them with Ctrl+C when finished.

The API uses the project's private `.env` configuration. For local SQLite,
set `RISKDIFF_DATABASE_URL=sqlite:///data/cache/riskdiff.sqlite3` in `.env`. If the
configured database cannot connect during startup, the API offers bundled-file
comparisons and disables company addition and research. Use **Reconnect** in Data &
sources after repairing the database service. Restart the API after changing environment
configuration. The included companies are a starting corpus, not a company limit.

For a single-server local preview:

```powershell
cd frontend
npm run build
cd ..
.\.venv\Scripts\python.exe -m uvicorn riskdiff.api:app --host 127.0.0.1 --port 8000
```

Then open **http://127.0.0.1:8000/**. Start or restart the API after the first build
so its static asset mount is registered. Vite is unnecessary in this mode.

For a temporary public demo, see [Public demo setup](public_demo.md). It exposes the
built site and API through an HTTPS tunnel while the host computer remains running.
There is no login or tenant isolation: demo visitors use the same shared repository.
Permanent cloud hosting is not configured.

## Use the comparison workspace

1. Choose a company from the left navigation, or add one from EDGAR. The company
   selection is reflected in `?company=TICKER` so the workspace can be bookmarked.
2. Select earlier and later filing periods. The initial usable pair is automatically
   compared with the offline TF-IDF baseline. Company or period changes clear the
   previous result; use **Compare filings** to run the newly selected pair.
3. Inspect the source extraction. Review the first and last passages, filing date,
   accession, and extraction diagnostics. Uncertain extractions require acknowledgment
   before comparison; failed or missing extractions block it. Intel's restored FY2024
   extraction has 162 passages but still carries its original boundary warning.
4. Choose TF-IDF, semantic MiniLM, or literal matching under comparison settings.
   Adjust the similarity threshold, minor-edit cutoff, and number/negation escalation.
   Changed settings are explicitly marked until the comparison is rerun. Literal
   matching fixes the similarity threshold at 1.0.
5. Filter by change type, risk category, keyword, or heading inclusion. The change
   list retains the backend's review-priority order. Select a passage or use the
   previous/next buttons to read both versions with optional word-level highlights.
6. Check the extractive summary, paragraph ID, character offsets, classification
   evidence, and original SEC links. Copy both passage versions with their sources,
   or export all comparison rows to CSV or JSON.

Source verification also supports the existing manual replacement and automatic
restoration workflows. Replacement text must contain at least 15,000 non-padding
characters, as required by the existing pipeline. The API checks source revisions
before comparison to prevent silently comparing text that changed after inspection.

## Design and implementation

The visual system uses a distinct gray-blue canvas (`#EDF2F8`) with a subtle indigo
radial wash, white content cards, navy navigation/actions, restrained indigo accents,
Inter for controls, and Newsreader for document reading. Fonts are
bundled locally. Color, surface, radius, focus, and shadow tokens are defined at the
top of `frontend/src/styles.css`; no framework-specific Streamlit selectors are used.
The navigation header is sticky and translucent. Cards use fine borders, 16-pixel
corners, soft layered shadows, and restrained hover movement. Numeric data uses tabular
figures; focus-visible, loading, disabled, and error states are explicit.

The page consists of company navigation, source-pair configuration, clickable change
metrics, a filterable passage list, a dual-document canvas, and an evidence panel.
On narrow screens, navigation moves into a drawer, the passage list scrolls horizontally,
and documents stack vertically. Dialogs contain focus and return it to the opener;
document scroll regions support keyboard focus. Reduced-motion preferences are respected.

Change colors describe **textual differences**, not financial or legal severity:
green for potential additions, rose for potential deletions, indigo for potential
revisions, amber for uncertain matches, and muted blue-gray for minor/unchanged text.
Counts, dates, and evidence are returned by the existing backend. No accuracy,
confidence, or business-risk scores are invented for presentation.

| File | Responsibility |
| --- | --- |
| `riskdiff/api.py` | HTTP validation, local-origin checks, source inspection/editing, backend orchestration, redline serialization, and static hosting |
| `frontend/src/useWorkspace.ts` | Catalog loading, selection, request cancellation, source revision tracking, settings, and comparison state |
| `frontend/src/App.tsx` | Disclosure workspace, navigation, filters, document canvas, evidence, settings, and exports |
| `frontend/src/ResearchPage.tsx` | Local conversations, question composer, source citations, quotes, and tool trace |
| `frontend/src/MarketPage.tsx` | Watchlist, chart ranges, dated filing markers, refresh, and provider states |
| `frontend/src/DataPage.tsx` | Stored inventory, database reconnect, provenance, paragraph inspection, and refresh |
| `frontend/src/SourceDialog.tsx` | Source diagnostics and manual text workflows |
| `frontend/src/Modal.tsx` | Native modal behavior and focus restoration |
| `frontend/src/api.ts` | HTTP error normalization and browser downloads |
| `frontend/src/types.ts` | Shared client shapes and presentation helpers |
| `frontend/src/styles.css` | Design tokens, components, responsive layouts, and motion |
| `frontend/src/workspace-pages.css` | Research, market, and source layouts using shared tokens |
| `tests/test_api.py` | Backend reuse, source revision, validation, export, and editing contracts |
| `frontend/tests/workspace.spec.ts` | Real-data browser flows, error recovery, export fidelity, keyboard behavior, and responsive checks |
| `frontend/tests/pages.spec.ts` | Conversation lifecycle, market semantics, source inspection, responsive layouts, and accessibility |

The adapter delegates to `Research`, `run_agent`, `market`, `pipeline`, `changes`, and `export` instead of
reimplementing alignment, categorization, summarization, or export rules. Word-level
redlines reuse `changes.diff_html` and are converted into text segments; React escapes
the text rather than inserting untrusted HTML. CSV and JSON downloads are produced
by the existing backend exporters and include all rows, independent of UI filters.

Request cancellation prevents late responses from replacing a newly selected company,
pair, or market range. It does not interrupt Python work already executing on the server.
The local adapter serializes comparison and source-edit operations in
one process. It does not introduce a distributed job queue or new persistent schema.
Market requests reuse the service's per-symbol locks and caches, with at most four
concurrent symbols per HTTP request. Page modules load on first navigation and retain
their in-tab state while hidden. Market polling pauses when its page is inactive or
the browser document is hidden. Hash navigation supports browser back/forward.

## API surface

Interactive schema documentation is available locally at **http://127.0.0.1:8000/docs**.

| Method | Route | Purpose |
| --- | --- | --- |
| GET | `/api/health` | API and configured database availability |
| POST | `/api/database/reconnect` | Reconnect using server database configuration |
| GET | `/api/agent/status` | Assistant configuration and database availability, without credentials |
| POST | `/api/agent/messages` | Run the existing Responses API agent with bounded conversation history |
| POST | `/api/market/quotes` | Fetch watchlist quotes/history and stored filing dates with partial errors |
| GET | `/api/data/status` | Database counts and stored filing inventory |
| GET | `/api/catalog` | Merged bundled/stored companies, filings, and default parameters |
| GET | `/api/filings/{id}/extraction` | Full extracted paragraphs, diagnostics, provenance, and revision |
| PUT | `/api/filings/{id}/extraction` | Save a validated manual replacement |
| POST | `/api/filings/{id}/restore` | Restore automatic extraction using the existing pipeline |
| POST | `/api/filings/{id}/refresh` | Redownload a stored filing and replace its database extraction |
| POST | `/api/companies/fetch` | Resolve a company and fetch its latest two original annual 10-Ks |
| POST | `/api/comparisons` | Compare a validated pair and return counts, rows, redlines, and exports |

## Verification

From the repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m py_compile riskdiff/api.py
git diff --check
cd frontend
npm run build
```

With the API and Vite running on the documented ports:

```powershell
cd frontend
npm run test:e2e
```

The browser suite uses installed Microsoft Edge by default. To use Chrome, set
`PLAYWRIGHT_CHANNEL=chrome`. For bundled Chromium, install it with
`npx playwright install chromium` and set `PLAYWRIGHT_CHANNEL=chromium`.
Browser tests use actual bundled/stored Apple and Intel filings. Automated agent and
market tests use controlled provider responses; they do not call an LLM or download
new EDGAR filings. Tests may populate the normal comparison cache. The source refresh
confirmation is dismissed during browser tests, leaving the stored extraction intact.
Live company retrieval is tested at the API integration boundary with a controlled
service response; no external SEC availability claim follows from those tests.

The migration includes Python integration coverage for agent delegation, market ranges
and timestamps, partial provider errors, source refresh, reconnect, and offline behavior.
Browser checks cover desktop and narrow layouts, exact CSV export comparison, source
acknowledgment, dialog focus, chat persistence/retry, chart controls, and automated axe
accessibility scans. Automated accessibility scans supplement visual and keyboard
checks; they are not a certification of every possible state. Install the main Python requirements before running API tests.

After removing the legacy frontend on December 1, 2026, 91 Python tests pass, including 17 API
integration tests; all 22 React browser tests passed. The eight retired tests covered
obsolete Streamlit/Plotly presentation. TypeScript/Vite production build,
Prettier validation, and `git diff --check` passed. The four pages were checked at
1920, 1280, and 390 pixels; the disclosure page was also checked at 768 pixels.
Automated accessibility scans included loaded answers, chart controls, source
inspection, comparison dialogs, and the narrow layouts.

A live assistant smoke check through FastAPI resolved Apple's ticker and CIK with the
existing `resolve_company` tool and returned a final response. Live market checks
returned some provider quotes and stored snapshots; other symbols were unavailable.
Those provider failures are displayed rather than replaced with demonstration data.

Generated bundles, node_modules, browser artifacts, Python caches, screenshots,
database files, and private configuration remain ignored by Git. No deployment is
required to inspect this stage.

## Use the research assistant

Open `/#research`. Choose a prompt card or enter a question. **Enter** sends;
**Shift + Enter** adds a line. Questions are limited to 8,000 characters; the previous
eight messages are passed to the unchanged agent. Completed answers show Markdown,
source passages, filing links, market quote timestamps, warnings, and tool operations.
The loading state indicates work is in progress; responses and tool traces arrive
together when the existing backend finishes, rather than being streamed.

Create, search, switch, or delete conversations from the history rail. Up to 20
conversations are saved in this browser's local storage. Deleting one removes only
browser history; the existing server research log is retained. Avoid clearing browser
storage if you need this local history. The composer explicitly reports storage failures.
**Stop waiting** cancels the browser request; the server may still finish and log it.

## Use the market monitor

Open `/#market`. Stored companies initially populate the watchlist; add other ticker
symbols or remove entries without changing the filing catalog. The watchlist, selected
range, filing-marker toggle, and refresh interval are saved in this browser.

- **1D** shows the latest trading session in five-minute bars; **1W** shows the latest
  five trading sessions in 30-minute bars. Intraday chart labels and hover values use UTC.
- **1M, 3M, 6M, 1Y, and 2Y** use daily history. The default remains 1Y.
- Quote cards and daily change metrics remain daily metrics regardless of chart range.
  Quote and history source/cache timestamps are shown separately.
- Stored 10-K dates can be overlaid. Intraday markers denote dates, not exact filing
  times. Neither the chart nor filing markers imply causation.
- Refresh manually or every 2, 5, or 15 minutes while the page is active and visible.
  Missing quotes, cached snapshots, and provider errors remain explicit; no sample
  prices or invented chart history are inserted.

## Use Data & sources

Open `/#sources`. View repository counts, filter stored filings by company or
extraction status, and inspect full provenance and extracted passages. The inventory
contains database records; the comparison catalog also includes bundled files.
Inspect opens the filing panel and scrolls it into view. Use **Verify extraction**
for source diagnostics, manual replacement, or automatic restoration. **Refresh from
EDGAR** explicitly confirms replacement of the stored extraction, including a manual
database override. Source changes invalidate the comparison workspace's cached source
inspection so the next comparison uses current text.

## Migration status

All four existing product pages have React implementations. The Python business logic,
Responses API integration, intraday market service, extraction pipeline, and evaluation
workflow are retained. Streamlit entry points, styling, UI-only dependencies, and
obsolete widget tests have been removed. React browser tests cover the replacement
workflows. A temporary public demo uses the local host through Cloudflare; permanent
cloud deployment remains separate. The current implementation is prepared on the contributor branch `DYC/main`.

Contract drafting and contract review are not existing project functions and are
outside this migration. This project remains a corporate disclosure analysis tool.
