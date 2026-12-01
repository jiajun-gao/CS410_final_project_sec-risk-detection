# Implementation reference

All module paths below are relative to `riskdiff/`. For installation and usage, see
[README](../README.md). For annotation and metrics, see [evaluation methodology](evaluation_plan.md).


1. **Ingest/extract** (`ingest.py`, `extract.py`): flatten HTML blocks, find Item 1A
   past the table of contents, remove page artifacts and flag fallback boundaries.
2. **Preprocess** (`preprocess.py`): retain original text, headings and positional IDs;
   normalize Unicode and spacing while preserving numbers and negation.
3. **Align** (`align.py`): exact matches first, then greedy one-to-one cosine matching.
   MiniLM embeds all token chunks and takes a token-weighted normalized mean, avoiding
   truncation to the first 256 tokens. Cache identity includes text hashes, model
   revision, library version and algorithm. TF-IDF uses full-pair unigram/bigram
   vectors. Literal comparison matches only identical normalized paragraphs, leaving
   all others as additions/deletions; it uses neither embeddings nor TF-IDF.
4. **Detect changes** (`changes.py`): lexical edit ratio, number/negation cues and
   ambiguity produce six labels: Unchanged, Minor rewording, Potential substantive
   revision, Potential addition, Potential deletion, Uncertain match / needs review.
   Defaults are 0.60/0.30 matching thresholds, 0.15 minor-edit cutoff and 0.10 uncertainty
   band. They remain unvalidated. High similarity does not establish unchanged meaning.
5. **Categorize/summarize** (`enrichment.py`): keyword evidence supports six overlapping
   risk categories plus `other`. The primary category has the most distinct keyword
   hits (alphabetical tie-break). Extractive summaries quote a source sentence,
   preferring the least familiar new sentence for revisions, with exact character
   spans. Deletions use old text; excerpts over 420 characters are visibly truncated.
6. **Rank/export** (`changes.py`, `export.py`): preserve the teammate's word diff and
   transparent review priority, adding category and summary fields to backend exports.
7. **Evaluate** (`evaluation.py`): blinded sampling, company-level separation, independent
   annotation, reconciliation, settings frozen after tuning, and each method's actual
   pipeline outputs projected onto the common candidate sample.

Review priority is not financial severity. Its bases are 0.70 addition/deletion, 0.50
uncertain, 0.40 substantive, 0.05 minor, 0 unchanged. Add 0.40 × lexical edit ratio for
matches or up to 0.20 for unmatched length, 0.10 per number/negation cue and 0.05 for
ambiguity, capped at 1. Unchanged always scores zero.

## Data integrity and limitations

Extraction records include source signatures and paragraph fingerprints. Source changes
trigger re-extraction; modified paragraph caches are rejected. Short manual sections
are rejected before saving, and incomplete sections cannot be compared. The
15,000-character minimum is a heuristic for this large-company corpus.

One-to-one alignment does not represent splits or merges. Section and paragraph
boundaries are heuristic; Intel uses a flagged fallback heading. Keyword categories,
number/negation cues and extractive summaries require contextual review. Chunk averaging
retains the full input but can lose relationships between chunks.
