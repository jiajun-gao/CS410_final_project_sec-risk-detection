# Reproducible evaluation workflow

Implementation status (2026-11-28): software and a 200-example blank annotation batch
are ready. Real human labels and effectiveness results are **not yet available**.

## Population, sampling and splits

The corpus comprises ten companies, each with consecutive annual 10-K Risk Factors
sections. For each company, run embeddings, TF-IDF and literal comparison on the full
filings. Deduplicate the union of candidate edges `(old paragraph ID, new paragraph ID)`,
where either side can be empty. Skip candidates whose longer side has fewer than eight
words. Within each company, randomize label strata and draw round-robin across strata;
draw round-robin across companies until 200 examples are selected. For an edge produced
by several methods, its first method's label defines its stratum. The manifest retains
all emitting methods and that stratum for auditing.

Seed 410 creates 20 samples per company. Tuning companies are AMZN, INTC and WMT (60
examples); test companies are AAPL, CAT, JNJ, JPM, MSFT, NVDA and XOM (140). Splitting
companies before sampling prevents filing and boilerplate leakage across the two sets.

This is a stratified candidate sample, not prevalence-weighted random text. An error
that no method proposed cannot be discovered from this sample alone. Recall is
sample-relative, and the report must not call it exhaustive disclosure recall.

## Independent annotation and reconciliation

Each annotator receives a separate CSV with full original passages and IDs, but no
model predictions or priority. Only the coordinator sees `manifest.json` while the
independent pass is underway. Use `annotation/annotation_guidelines.md`. Look up full
extracted sections when deciding whether an unmatched passage has a counterpart.

Fill `label`, `category`, optional multi-label `categories`, `relevant` (0/1), and
`notes`. Source columns are immutable. Source-row hashes and filing fingerprints
reject edited inputs, dropped/duplicate IDs, changed extractions and split leakage.

Run `reconcile` as shown in README. It preserves both original judgments and writes
`consensus.agreement.json`. Agreement is reported before adjudication. Cohen's kappa
uses change labels; it is null when both annotators use a single identical label.
Any disagreement in label, category set, primary category or relevance produces a
blank final judgment with `adjudication=needs_review`. Discuss, fill the final human
fields, retain the original annotator columns, and mark `adjudication=resolved`.
Rows where both agree retain `adjudication=agreed`. Unresolved/blank rows cannot be
evaluated. No code generates human ground truth.

## Tuning and test protocol

Start from `config/evaluation_defaults.json`. Evaluate only `--split tune` while
choosing matching thresholds, minor-edit cutoff, uncertainty band and cue escalation.
For example, compare embedding thresholds 0.55/0.60/0.65 and TF-IDF 0.25/0.30/0.35,
keeping a written record of every configuration and its tune report. Select by tuning
substantive F1, break ties by precision, and inspect tuning-only errors. These grids
are suggestions, not validated settings or a claim that tuning was performed.

Use `freeze-settings` on the chosen tune report. The saved configuration records its
settings, the annotation-manifest hash, the tune-report hash, companies and runtime.
Test evaluation requires a frozen configuration for that manifest. Keep test labels
and reports away from the person tuning until the choice is frozen. The tool does not
prevent people reading files or running a test twice; following this protocol remains
a team responsibility. If the data or extraction changes, create and review a new
annotation batch rather than editing the manifest to conceal the change.

## What is actually scored

Each method independently processes the **full filing pair**, including its own
one-to-one alignment and unmatched passages. TF-IDF fits on the full pair, never only
on sampled passages. The evaluator looks up the sampled edge in that method's output.
If absent, prediction is `Not selected by method`: a negative/abstention for binary
change detection, and a separate confusion-matrix column. It never supplies another
method's gold or predicted alignment to a classifier. Literal comparison therefore
emits identical pairs and unmatched additions/deletions; it does not borrow semantic
matches to label revisions.

- **Substantive precision/recall/F1:** positives are substantive revision, addition
  and deletion. Other labels and nonselection are negative. Report positive support
  and predicted-positive counts. Zero-denominator precision/recall is reported as zero.
- **Label metrics:** per-label precision/recall/F1/support and macro-F1 over the six
  human labels, including zero-support labels as zero. The 7×7 confusion matrix
  includes nonselection; its gold nonselection row is empty. Row order is in JSON.
- **Categories:** primary-category accuracy; multi-label per-category and macro F1
  over six risk categories plus `other`. Category inference uses the new passage,
  or old for deletion, independent of whether the edge was selected. This evaluates
  a shared component; equal category results across methods are expected.
- **Ranking:** among sampled edges emitted by each method, sort by its review
  priority, with example ID breaking ties. Precision@5/10/20 uses the actual selected
  denominator `min(k, available samples)` and the human `relevant` field. Empty sets
  get null, and are omitted from the macro average with `defined_pairs` reported.
  This is **sampled-candidate Precision@k**, not the top k of the full filing output.
- Report these metrics overall and per company. Preserve split, settings, package
  versions, pinned model revision, annotation hash and manifest hash with results.

For false additions/deletions, annotators may find a corresponding passage outside
the candidate. They should use `Uncertain match / needs review` and cite the other
paragraph in notes. Wrong paired correspondences use the same label. Human uncertainty
and confirmed mismatch consequently share a class; discuss this limitation and count
split/merge examples from notes during error analysis.

## Reporting checklist

State 60 tune / 140 test examples, company allocation, actual labeled counts, agreement,
chosen configuration, metrics for all three methods and per-company differences.
Inspect false positives/negatives, number-only edits, long paragraphs, uncertain
alignment, split/merge cases and category disagreements. Describe category/summary
heuristics, sample selection bias and non-exhaustive recall. Summary quality is not
given an automatic semantic-accuracy score: source-span checks verify traceability,
and the team should qualitatively review whether the chosen excerpts are useful.

Operational results in `validation_results.json` and unit-test metrics establish that
the implementation runs and computes known examples correctly. They are not human
effectiveness evidence. Keep the old 20-example pilot separate from this formal batch.
