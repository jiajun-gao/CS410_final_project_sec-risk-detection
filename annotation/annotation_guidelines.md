# Independent annotation instructions — formal batch 1

Each of two teammates independently labels all 200 rows in their own CSV. Do not view
the other annotator's judgments, model outputs, priorities or sampling manifest until
both passes are complete. The old 20-row pilot is not the evaluation batch.

Read `old_text` and `new_text`. Use the IDs to consult the complete corresponding
`data/extracted/<filing_id>.txt` or `.paragraphs.json` when necessary. Especially for
one-sided candidates, check whether the other filing contains equivalent disclosure.
Text missing from the row does not prove text missing from the filing.

## Fields to fill

Edit only `label`, `category`, `categories`, `relevant`, `notes`. Keep all source text,
IDs, company, filing pair and split unchanged; do not remove or duplicate rows. Save
as UTF-8 CSV, preserving quoted multiline text. All 200 judgments are required for
reconciliation; the coordinator later evaluates tune and test separately.

Choose exactly one `label`, using the exact spelling:

| Label | Human decision |
| --- | --- |
| Unchanged | Same disclosure, apart from whitespace/typographic normalization |
| Minor rewording | Corresponding passages express the same risk substance with editorial changes |
| Potential substantive revision | A meaningful change to exposure, mechanism, conditions, scope or consequences |
| Potential addition | A risk disclosure newly present, with no equivalent in the old section |
| Potential deletion | A disclosure removed, with no equivalent remaining in the new section |
| Uncertain match / needs review | Wrong/unclear correspondence, a false unmatched candidate, split/merge or insufficient context |

Do not treat every numeric change as substantive. A fiscal-year rollover may be
editorial; a changed dependence percentage may be material. Negation changes require
reading context. Substantial paraphrase can preserve meaning. Conversely, a small edit
can change meaning. Label disclosure, not predicted investment performance.

For a one-sided candidate with an equivalent elsewhere, use `Uncertain match / needs
review` and cite the counterpart ID in `notes`; do not call it a true addition/deletion.
For incorrectly paired passages, use the same uncertainty label and explain the mismatch.

Choose a primary `category`, based on the new passage, or old passage for deletion:

| Value | Scope |
| --- | --- |
| cybersecurity | Security breaches, attacks, ransomware, unauthorized access |
| regulatory | Laws, compliance, litigation, sanctions, export controls |
| supply_chain | Suppliers, manufacturing, logistics, materials and capacity |
| competition | Competitors, substitution, market share and pricing pressure |
| financial_condition | Liquidity, debt, financing, credit and cash-flow constraints |
| macroeconomic | Broad economic/geopolitical conditions, currency, inflation, tariffs |
| other | None of the six categories fits |

For multi-topic passages, put all applicable values in `categories`, separated by
semicolons, including the primary category. Pick the primary based on the main subject,
not keyword counts. A blank `categories` means only the primary category. `other`
cannot be combined with another category. Use context rather than the model's rules.

Set `relevant=1` when this candidate contains a substantive disclosure change worth
prioritized human review; use `0` for unchanged/editorial text, false unmatched cases
and unresolvable comparisons. Relevance is not financial severity. Explain borderline
decisions in `notes`. Record `split/merge` and counterpart IDs when appropriate.

## Reconciliation

After both independent passes, the coordinator runs the `reconcile` command in README.
It calculates agreement before discussion and preserves both original judgments.
Discuss disagreements in `consensus.csv`; fill final human fields, explain the decision
in notes and set `adjudication=resolved`. Do not edit `annotator_a` or `annotator_b`.
Rows already marked `agreed` need no change. The evaluator rejects unresolved or blank
judgments. Keep test-company judgments hidden from the person choosing parameters
until the tuning configuration is frozen.
