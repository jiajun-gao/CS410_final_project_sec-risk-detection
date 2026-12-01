# Progress Report

**Project:** Detecting Emerging Risks in Corporate SEC Filings Using Text Mining
**Team:** Jiajun Gao (coordinator), Yingcheng Deng, Sihan Wang, Zhenhan Zhao
**Repository:** https://github.com/jiajun-gao/CS410_final_project_sec-risk-detection
**Date:** November 15, 2026

## Summary

We have a working prototype that compares the Risk Factors sections of consecutive
10-K filings and shows the changes interactively. Its change labels come from hand-set
thresholds and have not been evaluated; evaluation is the main work of the second half.

The tool analyses disclosure text. It does not predict stock prices or claim that a
wording change proves a change in actual risk.

**Scope change:** we now study three technology companies (Apple, NVIDIA, Intel) and
dropped Microsoft and Walmart, so the same disclosure topics can be followed across all
filings.

## 1. Progress made so far

- **Data:** six 10-K filings from SEC EDGAR, the two most recent for each company
  (Apple FY2025–FY2026, NVIDIA FY2025–FY2026, Intel FY2024–FY2025).
- **Extraction:** Item 1A is located in the filing HTML, skipping the table-of-contents
  entry and removing page artifacts. All six sections were checked by hand. Uncertain
  extractions trigger a warning and allow manually supplied text.
- **Alignment:** old and new paragraphs are paired one-to-one by cosine similarity,
  using sentence embeddings (all-MiniLM-L6-v2) or a TF-IDF baseline.
- **Change detection:** each result is labelled Unchanged, Minor rewording, Potential
  substantive revision, Potential addition, Potential deletion, or Uncertain match, and
  ranked by a simple review-priority score with a stated reason.
- **Interface:** a Streamlit app with side-by-side passages, word-level highlighting,
  label filters, source links, and CSV/JSON export.
- **Evaluation preparation:** annotation guidelines, a template, and 20 candidate
  examples. No human labels yet.
- **Testing:** 17 automated checks pass on synthetic examples; all three real filing
  pairs run end to end.

Preliminary output (embeddings, default threshold; unvalidated flags, not findings):

| Filing pair | Unchanged | Minor | Substantive | Addition | Deletion | Uncertain |
| --- | --- | --- | --- | --- | --- | --- |
| Apple FY2025 → FY2026 | 40 | 29 | 27 | 18 | 3 | 7 |
| NVIDIA FY2025 → FY2026 | 155 | 24 | 20 | 22 | 7 | 6 |
| Intel FY2024 → FY2025 | 54 | 52 | 30 | 15 | 21 | 5 |

## 2. Remaining tasks

1. Annotate about 200 passage pairs with two annotators and report precision, recall,
   F1, and Precision@k, tuning and testing on separate filing pairs.
2. Support paragraphs that are split, merged, or moved between filings.
3. Add automatic risk categorisation and evaluate it.
4. Expand to about 10 companies; add Form 10-Q and MD&A sections.
5. Final report and presentation.

## 3. Challenges

- **Filing layouts differ.** Intel's 10-K has no "Item 1A" heading in the body, so we
  added a fallback and a confirmation step. New companies will need the same checking.
- **One-to-one matching misreads restructured text.** A split paragraph shows up as one
  match plus one "addition", which inflates addition and deletion counts.
- **Wording change is not meaning change.** A single added "not" can matter more than a
  full rewrite, and our number and negation cues are noisy.
- **No ground truth exists.** We must build the evaluation set ourselves, and three
  companies are too few to hold out whole filing pairs for testing.
