# Detecting Emerging Risks in Corporate SEC Filings Using Text Mining

The Streamlit explorer and research agent compare the *Risk Factors* (Item 1A) sections of two consecutive
annual Form 10-K filings of the same company. Readers can start with the six bundled filings
from Apple, NVIDIA and Intel, or look up another SEC-listed issuer by name or ticker.
Each flagged passage links back to the filing. A separate monitor displays market quotes
and historical prices alongside filing dates for timeline context.

This is **disclosure analysis**. The tool does not predict stock prices, and a change in
disclosure wording does not prove a change in actual business risk. All labels are
preliminary heuristic flags for human review; **no threshold has been validated and no
accuracy figures exist yet.**

Team: Jiajun Gao (coordination, semantic matching, change detection, integration) ·
Yingcheng Deng (data collection, preprocessing) · Sihan Wang (risk categorisation,
evaluation) · Zhenhan Zhao (interface, application testing).

## Install and run

Use Python 3.11 and an environment with the packages below. The bundled Explorer and TF-IDF comparison work offline. Live filing discovery requires an SEC contact identity. The AI agent also requires an OpenAI API key and a tool-calling model available to your account.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

To try the bundled data immediately, run `python -m streamlit run app.py`, select **10-K Risk Diff Explorer**, choose **TF-IDF cosine (baseline)** and press **Compare filings**. This path works without credentials or a database server.

### Database and credentials

For MySQL 8, create an empty database and an application user using an administrative connection. This example assumes the app and database run on the same machine. Choose a password locally and use the same value in your private `.env`.

```sql
CREATE DATABASE riskdiff CHARACTER SET utf8mb4;
CREATE USER 'riskdiff'@'localhost' IDENTIFIED BY 'replace-with-your-own-password';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, INDEX, REFERENCES ON riskdiff.* TO 'riskdiff'@'localhost';
```

Set `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`, `MYSQL_PASSWORD`, and `MYSQL_DATABASE` in `.env`. The application creates its seven tables on connection. Administrators can also create them with [sql/schema.sql](sql/schema.sql). For local SQLite, set `RISKDIFF_DATABASE_URL=sqlite:///data/cache/riskdiff.sqlite3` and launch from the repository root. SQLite uses the same repository and query paths. If the configured database is unreachable, the bundled Explorer still works and the status view offers connection guidance.

Set `SEC_USER_AGENT` to your name and contact email. Set `LLM_API_KEY` and `LLM_MODEL` for the agent. Keep `.env` local. The agent sends your question, recent chat context and retrieved evidence to OpenAI. Completed queries, tool traces and replies are logged in the configured database. OpenAI API usage is billed by the provider.

After editing `.env`, start or restart the app from the repository root with `python -m streamlit run app.py`. Open **Database & Cache Status** to confirm which backend is connected.

### Using the four views

- **10-K Risk Diff Explorer.** Compare the bundled issuers immediately or open **Find a company on EDGAR** to look up a ticker or name and store the latest two original 10-Ks. Review extraction previews and warnings, choose alignment settings, then compare or export. For newly discovered issuers the FY label uses the year of the period-end date. The SEC period end and filing date are displayed separately.
- **Live AI SEC Agent.** Select **Microsoft filings and quote** to request a comparison of Microsoft’s latest two 10-Ks and a dated quote. Expand **Tool execution trace** to see where the filing metadata, passages, comparison and quote came from. Under **Cited passages**, review the preliminary label, paragraph ID, filing date and SEC source for each side of a revision. The five declared tools cover company resolution, filing retrieval, comparison, stored keyword search, and market data. The model has no SQL execution tool.
- **Stock Price Monitor.** Start with the database companies, add a ticker, and select 1M through 2Y of daily history. The monitor supports manual refresh and a timed refresh while the view is open. Quotes carry a source timestamp and available currency. Filing-date markers provide timeline context only.
- **Database & Cache Status.** Inspect counts, individual filings, extraction methods and warnings. Refresh downloads the selected SEC document and re-extracts Item 1A. Changed paragraphs invalidate comparisons that used them.

The SEC ticker directory is cached for 24 hours and submissions for 15 minutes. The app checks accession numbers before downloading documents and reuses comparisons with matching source paragraphs and settings. When EDGAR is unavailable, stored filings are identified as such. Market data uses a two-minute cache and retains the original timestamp on fallback. The first embedding comparison downloads MiniLM (about 90 MB). TF-IDF needs no model download.

```powershell
python -m pytest -q
python scripts/smoke_test_app.py
python scripts/fetch_filings.py              # reconstitute the bundled documents/extractions
python scripts/build_annotation_sample.py    # regenerate the 20 candidates
```

## Bundled filings and extraction results

Source: SEC EDGAR (public). Machine-readable copy with URLs, retrieval times, sizes, and
SHA-256 hashes: [data/manifest.json](data/manifest.json). These were the two most recent
10-Ks for each company on 2026-11-15. Fiscal period and filing date are recorded
separately because the three fiscal calendars differ, so "FY2025" does not mean the same
months for each company.

| Filing ID | Company | Fiscal period ended | Filed | Accession no. |
| --- | --- | --- | --- | --- |
| AAPL_FY2025 | Apple Inc. | 2025-09-27 | 2025-10-31 | 0000320193-25-000079 |
| AAPL_FY2026 | Apple Inc. | 2026-09-26 | 2026-11-03 | 0000320193-26-000026 |
| NVDA_FY2025 | NVIDIA Corporation | 2025-01-26 | 2025-02-26 | 0001045810-25-000023 |
| NVDA_FY2026 | NVIDIA Corporation | 2026-01-25 | 2026-02-25 | 0001045810-26-000021 |
| INTC_FY2024 | Intel Corporation | 2024-12-28 | 2025-01-31 | 0000050863-25-000009 |
| INTC_FY2025 | Intel Corporation | 2025-12-27 | 2026-01-23 | 0000050863-26-000011 |

Each company is compared only with its own previous annual report. There is no
cross-company matching.

Extraction results on these filings (after artifact removal):

| Filing | Method | Section length | Paragraphs (headings) |
| --- | --- | --- | --- |
| AAPL_FY2025 | Item 1A heading | 67,524 chars | 106 (32) |
| AAPL_FY2026 | Item 1A heading | 85,920 chars | 121 (33) |
| NVDA_FY2025 | Item 1A heading | 110,212 chars | 212 (33) |
| NVDA_FY2026 | Item 1A heading | 114,248 chars | 227 (34) |
| INTC_FY2024 | "Risk Factors" heading fallback | 101,482 chars | 162 (24) |
| INTC_FY2025 | "Risk Factors" heading fallback | 95,874 chars | 156 (22) |

Intel's 10-K has no "Item 1A" heading in the body (it uses its own layout plus a
cross-reference index), so the fallback is used and the app always shows a warning and
asks for confirmation. We checked the Intel start and end boundaries by hand for both
years; they were correct.

## Project layout

```
app.py                      Streamlit interface
.streamlit/config.toml      theme colours and fonts
riskdiff/
  config.py                 scope (companies, filings), paths, all heuristic defaults
  ingest.py, edgar_live.py  bundled downloads, live SEC discovery and metadata cache
  db.py, research.py        SQL repository and shared research operations
  agent.py, live_ui.py      OpenAI tools, citations and database inspection
  market.py, market_ui.py   quotes, snapshots, watchlist and filing timeline
  extract.py                HTML -> text blocks, Item 1A location, warnings
  preprocess.py             paragraph segmentation, IDs, normalisation, heading context
  align.py                  embeddings (cached), TF-IDF, one-to-one matching
  changes.py                change labels, review cues, review priority, word diff
  export.py                 CSV/JSON export, annotation template, candidate sampling
  pipeline.py               glue between the stages
  theme.py                  stylesheet, change map and passage-card rendering
scripts/                    fetch_filings, build_annotation_sample, smoke_test_app
tests/                      pipeline, EDGAR, SQL, agent, market and Streamlit tests
sql/schema.sql              standalone MySQL 8 schema
data/raw/                   original filing HTML        data/extracted/  extracted text, paragraphs, diagnostics
data/manual/                manually supplied text      data/cache/      model vectors and EDGAR metadata
annotation/                 guidelines, blank template, 20 candidate examples
docs/evaluation_plan.md     plan for the ~200-example evaluation (not run)
```

## Pipeline

1. **Ingestion.** The bundled corpus keeps original filing HTML in `data/raw/` with a manifest.
   Live lookup resolves the name or ticker to a CIK and checks the issuer’s SEC submissions for original
   10-Ks. It reuses stored filings by accession and sends newly downloaded documents to the same
   extractor. The database stores the source URL, raw document hash, extraction diagnostics and paragraphs.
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
   (cached per filing in `data/cache/`) or from TF-IDF vectors (unigrams and bigrams,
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

## Demonstration walkthrough

1. `streamlit run app.py`. Company **NVIDIA**, old FY2025, new FY2026, embeddings, default
   threshold. Read out the fiscal period end and filing date of each filing.
2. Open **Extraction check**: start marker "Item 1A. Risk Factors", end marker "Item 1B",
   section length, first and last passages. Point out the note that the table-of-contents
   entry was skipped.
3. Press **Compare filings**. Show the counts by label, then the ranked list. Open a
   top-ranked item and show the side-by-side text, word-level highlighting, similarity,
   and the "Why flagged" line. Follow the SEC.gov link to the source.
4. Filter to **Potential addition** to show the empty-state explanation on the old side,
   then to **Minor rewording** to show small edits.
5. Switch the alignment method to **TF-IDF**, compare again, and note how the counts move.
   Lower or raise the threshold to show how additions/deletions trade off against matches.
6. Select **Intel** to show the extraction warning, the confirmation checkbox, and the
   manual-text override.
7. Download the CSV, and open `annotation/annotation_candidates.csv`.

Topics the team intends to examine in the results - AI-related competition and demand,
semiconductor supply and manufacturing, export restrictions, cybersecurity, regulation,
supplier and customer dependence - are things to look for, not findings. Report a change
only when the filing text shown in the tool supports it.

## Verification

**37 automated tests passed**, including all 17 original pipeline tests and the real MiniLM alignment check. The tests exercise extraction boundaries, paragraph matching, export, EDGAR lookup, cache reuse, database transactions, agent tool dispatch, market-data fallback and the Streamlit workflow.

| Check | Verified result |
| --- | --- |
| Bundled Explorer | The Apple comparison completed with both embeddings and TF-IDF, including with MySQL offline. |
| MySQL 8.4 | Both automatic table creation and the standalone schema were exercised. Six filings, 984 paragraphs and 183 Intel TF-IDF change rows survived a database round-trip. |
| Stock monitor | A live MSFT request returned 64 daily bars for the three-month view. Its timestamped quote was saved to SQLite and read back. |
| EDGAR and OpenAI | Mocked services exercised filing retrieval, extraction, comparison, citations and tool errors. A combined live Microsoft run remains unverified and requires a configured SEC contact and OpenAI credentials. |
| Intel repair and annotation sample | Re-extracting FY2024 from the original HTML yielded 162 passages. The regenerated 20-example sample includes all six preliminary labels for each of the three bundled companies. |

These checks establish software behavior. Measuring how accurately the labels identify disclosure changes requires a human-annotated evaluation set. See the [evaluation plan](docs/evaluation_plan.md).

## Known limitations

- **Splits and merges are not properly supported.** Matching is strictly one-to-one. If a
  paragraph is split in two, one half matches and the other appears as a "Potential
  addition" (the reason text says when a close passage was already taken). Reordered and
  restructured sections inflate additions and deletions the same way.
- Thresholds, cutoffs, and priority weights are hand-set and unvalidated.
- The labels measure wording change. A one-word edit can matter and a full rewrite may
  not; the number and negation cues are crude and noisy.
- MiniLM truncates input at 256 word pieces, so long paragraphs are embedded from their
  opening only. TF-IDF sees the whole paragraph but not paraphrase.
- Greedy matching is not globally optimal.
- Extraction is rule-based and tuned on three filers. Intel needs the fallback path.
  Paragraphs split by a page break at a sentence boundary cannot be detected and stay
  split. Heading detection depends on inline styling. Tables inside the section are
  flattened to one line per row.
- Paragraph IDs are positional: stable for a given extraction, but they change if the
  extraction rules change.
- The bundled evaluation corpus covers three technology companies. Live discovery expands coverage; extraction and label quality have not been validated across all issuers.

## Remaining research and deployment work

- [ ] Expand the manually evaluated corpus to about 10 companies
- [ ] Form 10-Q support
- [ ] Management's Discussion and Analysis extraction
- [ ] Robust split/merge and many-to-many alignment
- [ ] Full automated risk categorisation
- [ ] Model fine-tuning
- [ ] Completed ~200-example annotation
- [ ] Formal evaluation and performance claims (plan: `docs/evaluation_plan.md`)
- [ ] Production deployment and account management
