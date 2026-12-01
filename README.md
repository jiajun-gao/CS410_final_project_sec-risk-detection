# SEC Risk Disclosure Comparison

Compare the **Risk Factors (Item 1A)** sections of two consecutive annual SEC 10-K
filings from the same company. The tool aligns paragraphs, highlights wording changes,
flags potential additions/deletions/revisions, and exports risk categories and
extractive summaries with links back to the source text.

Use the Streamlit application to inspect comparisons, or the command line to generate
CSV/JSON results and run the annotation/evaluation workflow. The included corpus has
20 filings from 10 companies: AAPL, NVDA, INTC, MSFT, AMZN, JPM, JNJ, XOM, WMT and CAT.

## Requirements

| Requirement | Details |
| --- | --- |
| Python | 3.10 or newer; tested with Python 3.12.14 on Windows |
| Git | For cloning this repository |
| Compute | CPU supported; no GPU required |
| Network | Needed to install dependencies and download MiniLM on its first use |
| Accounts / keys | No paid API or API key required; a real contact email is required only for SEC downloads |

The existing filings are included, so SEC access is not needed for the supplied
examples. After dependencies and the embedding model are cached, comparisons can run
offline. TF-IDF and literal comparison do not download an embedding model.

## Installation

For the backend version currently under review, clone the development branch from
the contributor fork and enter its directory:

```text
git clone --branch DYC/410-final-project https://github.com/Yingcheng-Deng/CS410_final_project_sec-risk-detection.git
cd CS410_final_project_sec-risk-detection
```

The upstream project is
[jiajun-gao/CS410_final_project_sec-risk-detection](https://github.com/jiajun-gao/CS410_final_project_sec-risk-detection).
After this branch is merged, the same installation steps apply to upstream `main`.

On **Windows PowerShell**:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:PYTHONIOENCODING = "utf-8"
```

On **macOS / Linux** (installation commands; this release was tested on Windows):

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export PYTHONIOENCODING=utf-8
```

`requirements.txt` lists the project dependencies. To reproduce the tested Windows /
Python 3.12 package versions, install `requirements-lock.txt` **instead**. Use the
standard requirements file on other platforms.

If PowerShell blocks activation, activation is not required: replace `python` below
with `.venv\Scripts\python.exe`, starting with
`.venv\Scripts\python.exe -m pip install -r requirements.txt`.

## Use the web application

```text
python -m streamlit run app.py
```

Open the local URL printed by Streamlit, normally `http://localhost:8501`.

1. Choose a company, an older filing and a newer filing.
2. Choose sentence embeddings or TF-IDF. Start with the default thresholds.
3. Inspect **Extraction check**, including section boundaries and previews. Intel
   uses a custom-layout fallback, so read and confirm its extraction warning.
4. Select **Compare filings**. Inspect counts, filter change labels and open passages
   to see original text, word-level differences and reasons for review.
5. Download CSV or JSON results. Follow the source links to view the original filings.

The first embedding comparison downloads the pinned `all-MiniLM-L6-v2` model from
Hugging Face and may take longer. Choose TF-IDF if the model cannot be downloaded.
The literal baseline and annotation/evaluation commands are available through the CLI.
Risk categories and source-grounded summaries are included in exports; the current UI
has no dedicated category or summary controls.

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

## Verification and troubleshooting

```text
python -m pytest -q
python scripts/validate_corpus.py --report outputs/validation_results.json
python scripts/smoke_test_app.py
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

## Documentation and project files

- [Implementation reference](docs/implementation.md): processing stages and defaults.
- [Evaluation methodology](docs/evaluation_plan.md) and [annotation guidelines](annotation/annotation_guidelines.md).
- [Team handoff / development progress (中文)](docs/team_handoff.md).
- `riskdiff/`: backend; `app.py`: Streamlit application; `scripts/`: data and validation commands.
- `data/raw/` and `data/extracted/`: reproducible public filing corpus; `annotation/batch1/`: formal labeling batch.

Virtual environments, embedding caches, credentials and generated `outputs/` are local
files and should not be committed. The original 20-example annotation pilot remains
separate from the formal 200-example batch.
