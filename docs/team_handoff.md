# Team handoff and remaining work

Updated December 1, 2026. Implementation branch: `DYC/main` in the team repository.
See [README](../README.md) for setup and [implementation](implementation.md) for the
analysis pipeline. This supersedes the November 28 handoff.

## Existing team foundation

The teammate's prototype supplied SEC extraction, MiniLM/TF-IDF alignment,
one-to-one change detection, ranking, and exports. Later teammate work added live
EDGAR lookup, the database, research agent, and market monitor. Arbitrary company
lookup was already available; the ten bundled companies are not a product limit.

## Completed work

- Restored Intel FY2024 from an incorrect one-sentence manual override to 162 passages
  and 101,482 characters, retaining its extraction boundary warning.
- Expanded the reproducible corpus to ten companies, twenty filings, and 3,412
  passages, with URLs, dates, hashes, and discovery provenance.
- Added full-section validation, cache checks, chunked long-paragraph embeddings,
  a literal baseline, risk categories, and traceable extractive summaries.
- Prepared 200 annotation candidates: 60 tuning and 140 test examples, split by
  company. Added reconciliation, agreement statistics, parameter freezing, and
  three-method evaluation. Human annotation remains incomplete.
- Migrated the existing agent to OpenAI Responses, preserving tool contracts,
  call IDs, reasoning replay, and configurable model/effort.
- Added 1D/1W market history with UTC timestamps, independent intraday caches,
  original fallback timestamps, and unchanged daily quote metrics.
- Replaced the frontend with React + TypeScript and a FastAPI adapter. All four
  pages include citations, conversations, charts, source inspection/repair,
  exports, and responsive layouts.
- Removed the obsolete Streamlit entry point, views, styles, configuration,
  UI-only dependencies, and widget tests. Playwright covers the replacement UI;
  Python backend tests and existing data/private configuration remain.
- Prepared temporary public access through Cloudflare Quick Tunnel. The app still
  runs on the host computer; stopping the tunnel takes the link offline. See
  [public demo setup](public_demo.md). No permanent cloud host is configured.
- Added isolated demo snapshots and one-command reset, preserving the normal
  database, source files, and private model configuration. See [demo reset](demo_reset.md).
- Added progressive disclosure to the comparison page: six summaries per page,
  a wide source-comparison drawer, keyboard navigation, highlight toggle, copy
  feedback, and removable Ask AI context. Classic view remains available for an
  immediate return to the original layout. Matching, exports, source inspection,
  and all backend interfaces are unchanged. See [comparison views](disclosure_preview.txt).

## Verification and interpretation

The corpus validator ran ten company pairs with three methods and checked source
hashes, paragraph coverage, and summary offsets. Historical results are in
[validation_results.json](validation_results.json). Browser checks cover actual
Apple/Intel data, exports, source warnings, chat retry/history, market ranges,
offline states, keyboard behavior, and desktop/mobile layouts.

The last complete Python run passed 98 tests, including demo isolation/reset tests.
This frontend-only update does not change Python services or dependencies. The React
suite has 32 passing browser tests, including ten progressive-disclosure cases.
TypeScript/Vite build and formatting checks pass. Earlier public tunnel
checks completed a real comparison, a research request, a source-library load, and
a market chart without browser errors.

Tests and synthetic labels verify behavior, not real-data accuracy. Do not report
validated precision, recall, or F1 before annotation and evaluation are complete.
Sampled recall and ranking precision concern the selected candidate set, not
exhaustive filing-level recall or the complete ranked output.

## Required remaining work

1. Two annotators independently complete their blank CSVs in `annotation/batch1`.
   Keep the sampling manifest with the coordinator during independent annotation.
2. Reconcile and adjudicate disagreements, retaining original labels and statistics.
3. Tune only on AMZN, INTC, and WMT; freeze settings before testing the other seven
   companies. Never substitute model predictions for human labels.
4. Compare all methods and analyze extraction, split/merge, category, and wording
   errors. Follow the [evaluation plan](evaluation_plan.md).
5. Review and submit code/documentation, record the tutorial, and update TextData
   with repository/video links. Add `#report` after both submissions are complete.

Form 10-Q, MD&A, many-to-many alignment, fine-tuning, and generated summaries remain
outside required scope. The November 15 progress report is historical; verify its
claims before reusing it for a submission.

## Repository hygiene

Keep source, tests, configuration examples, public SEC filings, extracted data,
and blank annotation files. Do not commit private configuration, virtual
environments, database files, model caches, tunnel binaries, bundles, screenshots,
or tunnel logs/state. These runtime artifacts stay ignored.
