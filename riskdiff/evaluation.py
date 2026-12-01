"""Blinded dual annotation and reproducible sampled-candidate evaluation.

Candidates are a stratified union of aligner outputs. The resulting metrics
measure complete pipeline outputs on sampled candidates, not exhaustive recall.
"""
import csv
import json
import math
import random
import importlib.metadata
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from sklearn.metrics import (accuracy_score, cohen_kappa_score, confusion_matrix,
                             precision_recall_fscore_support)

from . import align, changes, config, pipeline, ingest
from .enrichment import CATEGORY_NAMES, enrich
from .io_utils import digest, write_json

SOURCE_FIELDS = ['example_id', 'company', 'filing_pair', 'split', 'old_filing_id', 'new_filing_id',
                 'old_paragraph_id', 'new_paragraph_id', 'old_text', 'new_text']
HUMAN_FIELDS = ['label', 'category', 'categories', 'relevant', 'notes']
FIELDS = SOURCE_FIELDS + HUMAN_FIELDS
METHODS = ('embeddings', 'tfidf', 'literal')
POSITIVE = {changes.SUBSTANTIVE, changes.ADDITION, changes.DELETION}
NOT_SELECTED = 'Not selected by method'


def runtime_info():
    return {'embedding_model': config.EMBEDDING_MODEL, 'embedding_algorithm': 'token_chunks_weighted_v2',
            'embedding_revision': config.EMBEDDING_REVISION,
            'packages': {name: importlib.metadata.version(name) for name in
                         ('sentence-transformers', 'transformers', 'torch', 'scikit-learn', 'numpy')}}


def write_csv(path, rows, fields=FIELDS):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        if not set(FIELDS) <= set(reader.fieldnames or []):
            raise ValueError('Annotation file is missing required columns.')
        rows = list(reader)
    if not rows or len({r['example_id'] for r in rows}) != len(rows):
        raise ValueError('Annotation file is empty or contains duplicate IDs.')
    if any(any(value is None for value in r.values()) for r in rows):
        raise ValueError('Malformed CSV row; check quoting and missing cells.')
    return rows


def source_hash(row):
    return digest(json.dumps({key: row[key] for key in SOURCE_FIELDS}, sort_keys=True, ensure_ascii=False))


def corpus_pairs():
    groups = defaultdict(list)
    for rec in ingest.filing_records():
        if pipeline._paths(rec['filing_id'])['raw'].exists():
            groups[rec['ticker']].append(rec)
    pairs = []
    for ticker, records in sorted(groups.items()):
        records = sorted(records, key=lambda r: r['fiscal_period_end'])
        if len(records) >= 2:
            old, new = records[-2:]
            pairs.append((ticker, old['filing_id'], new['filing_id']))
    return pairs


def prepare(output, count=200, seed=410):
    output = Path(output)
    if count < 2:
        raise ValueError('Request at least two annotation examples.')
    if output.exists() and any(output.iterdir()):
        raise ValueError('Output directory is not empty; choose a new batch to preserve annotations.')
    pairs = corpus_pairs()
    if len(pairs) < 2:
        raise ValueError('At least two companies with two filings each are needed for held-out evaluation.')
    rng = random.Random(seed)
    companies = [p[0] for p in pairs]
    rng.shuffle(companies)
    tuning = set(companies[:max(1, len(companies)//3)])
    pools, provenance, fingerprints = {}, {}, {}
    for ticker, old_id, new_id in pairs:
        print(f'Preparing candidates: {ticker}', flush=True)
        for fid in (old_id, new_id):
            meta, _ = pipeline.load_extraction(fid)
            fingerprints[fid] = meta['paragraphs_sha256']
        candidates = {}
        for method in METHODS:
            result = pipeline.compare_filings(old_id, new_id, method=method)
            for candidate in result['rows']:
                old, new = candidate['old'], candidate['new']
                key = ((old or {}).get('id', ''), (new or {}).get('id', ''))
                if max((old or {}).get('n_words', 0), (new or {}).get('n_words', 0)) < 8:
                    continue
                if key not in candidates:
                    candidates[key] = {'row': candidate, 'methods': []}
                candidates[key]['methods'].append(method)
        buckets = defaultdict(list)
        pair_id = old_id+'__'+new_id
        for (old_pid, new_pid), candidate in candidates.items():
            row = dict.fromkeys(FIELDS, '')
            change = candidate['row']
            example_id = digest(pair_id+'|'+old_pid+'|'+new_pid)[:20]
            row.update(example_id=example_id, company=ticker, filing_pair=pair_id,
                       split='tune' if ticker in tuning else 'test', old_filing_id=old_id, new_filing_id=new_id,
                       old_paragraph_id=old_pid, new_paragraph_id=new_pid,
                       old_text=(change['old'] or {}).get('text', ''), new_text=(change['new'] or {}).get('text', ''))
            buckets[change['label']].append(row)
            provenance[example_id] = {'methods': candidate['methods'], 'stratum': change['label']}
        for bucket in buckets.values():
            rng.shuffle(bucket)
        pool = []
        while any(buckets.values()):
            for label in changes.LABELS:
                if buckets[label]:
                    pool.append(buckets[label].pop())
        pools[ticker] = pool
    selected = []
    while len(selected) < count and any(pools.values()):
        for ticker in companies:
            if pools[ticker] and len(selected) < count:
                selected.append(pools[ticker].pop(0))
    if len(selected) != count:
        raise ValueError(f'Only {len(selected)} usable candidates available; requested {count}.')
    if {r['split'] for r in selected} != {'tune', 'test'}:
        raise ValueError('Both tune and test must contain sampled examples.')
    rng.shuffle(selected)
    manifest = {'version': 1, 'seed': seed, 'count': len(selected), 'source_fields': SOURCE_FIELDS,
                'scope': 'Complete pipeline predictions projected onto a stratified candidate union; recall is sample-relative, not exhaustive.',
                'sampling_settings': _settings({}), 'runtime': runtime_info(),
                'tune_companies': sorted(tuning), 'test_companies': sorted(set(companies)-tuning),
                'filing_fingerprints': fingerprints, 'examples': {r['example_id']: source_hash(r) for r in selected},
                'provenance': {r['example_id']: provenance[r['example_id']] for r in selected}}
    output.mkdir(parents=True, exist_ok=True)
    write_csv(output/'annotator_a.csv', selected)
    write_csv(output/'annotator_b.csv', selected)
    write_json(output/'manifest.json', manifest)
    return {k: v for k, v in manifest.items() if k not in ('examples', 'provenance', 'filing_fingerprints')}


def validate_sources(rows, manifest, check_corpus=True):
    if {r['example_id'] for r in rows} != set(manifest['examples']):
        raise ValueError('Annotation IDs differ from the manifest. Do not drop or duplicate examples.')
    splits = {}
    for row in rows:
        if source_hash(row) != manifest['examples'][row['example_id']]:
            raise ValueError(f"{row['example_id']}: source text, IDs or split changed after sampling.")
        if row['split'] not in ('tune', 'test'):
            raise ValueError('Unknown split.')
        for key in (row['company'], row['old_filing_id'], row['new_filing_id']):
            if key in splits and splits[key] != row['split']:
                raise ValueError('Leakage: a company or filing crosses tune/test splits.')
            splits[key] = row['split']
    if check_corpus:
        for fid, expected in manifest['filing_fingerprints'].items():
            actual, _ = pipeline.load_extraction(fid)
            if actual['paragraphs_sha256'] != expected:
                raise ValueError(f'{fid}: extraction changed since sampling; annotations must be reviewed against a new manifest.')


def validate_labels(row):
    if row['label'] not in changes.LABELS:
        raise ValueError(f"{row['example_id']}: missing/invalid change label.")
    if row['category'] not in CATEGORY_NAMES:
        raise ValueError(f"{row['example_id']}: missing/invalid primary risk category.")
    if row['relevant'] not in ('0', '1'):
        raise ValueError(f"{row['example_id']}: relevant must be 0 or 1.")
    cats = {c.strip() for c in row['categories'].split(';') if c.strip()} or {row['category']}
    if not cats <= set(CATEGORY_NAMES) or row['category'] not in cats or ('other' in cats and len(cats) > 1):
        raise ValueError(f"{row['example_id']}: invalid multi-label categories.")
    return tuple(sorted(cats))


def reconcile(first, second, manifest_path, output):
    output = Path(output)
    if output.exists():
        raise ValueError('Consensus output already exists; choose a new name.')
    manifest = json.loads(Path(manifest_path).read_text(encoding='utf-8'))
    a, b = read_csv(first), read_csv(second)
    validate_sources(a, manifest)
    validate_sources(b, manifest)
    lookup = {r['example_id']: r for r in b}
    result, differences = [], 0
    for row in a:
        other = lookup[row['example_id']]
        cats_a, cats_b = validate_labels(row), validate_labels(other)
        agreed = (all(row[f] == other[f] for f in ('label', 'category', 'relevant')) and cats_a == cats_b)
        differences += not agreed
        result.append({**row, **({} if agreed else {f: '' for f in HUMAN_FIELDS}),
                       'annotator_a': json.dumps({f: row[f] for f in HUMAN_FIELDS}, ensure_ascii=False),
                       'annotator_b': json.dumps({f: other[f] for f in HUMAN_FIELDS}, ensure_ascii=False),
                       'adjudication': 'agreed' if agreed else 'needs_review'})
    write_csv(output, result, FIELDS+['annotator_a', 'annotator_b', 'adjudication'])
    labels_a = [r['label'] for r in a]
    labels_b = [lookup[r['example_id']]['label'] for r in a]
    if len(set(labels_a+labels_b)) == 1:
        kappa = None
    else:
        value = float(cohen_kappa_score(labels_a, labels_b))
        kappa = value if math.isfinite(value) else None
    report = {'examples': len(a), 'disagreements': differences,
              'label_agreement': sum(x == y for x, y in zip(labels_a, labels_b))/len(a), 'cohen_kappa': kappa}
    write_json(output.with_suffix('.agreement.json'), report)
    return report


def _settings(overrides):
    values = {'embeddings_threshold': 0.60, 'tfidf_threshold': 0.30, 'minor_max': 0.15,
              'uncertain_band': 0.10, 'escalate_cues': True}
    if set(overrides) - set(values):
        raise ValueError('Unknown evaluation setting.')
    values.update(overrides)
    for key, value in values.items():
        if key == 'escalate_cues':
            if not isinstance(value, bool):
                raise ValueError('escalate_cues must be boolean.')
        elif isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value) or not 0 <= value <= 1:
            raise ValueError(f'Invalid setting: {key}')
    if values['embeddings_threshold'] == 0 or values['tfidf_threshold'] == 0:
        raise ValueError('Matching thresholds must be positive.')
    return values


def predict_candidates(rows, method, settings):
    """Run each full pipeline independently, then project onto the sampled edges.

    An edge absent from a method's output is an explicit abstention/negative;
    it is never passed to the classifier as if that method had aligned it.
    """
    if method not in METHODS:
        raise ValueError('Unknown method.')
    groups = defaultdict(list)
    for row in rows:
        groups[row['filing_pair']].append(row)
    predictions = {}
    for group in groups.values():
        _, old = pipeline.load_extraction(group[0]['old_filing_id'])
        _, new = pipeline.load_extraction(group[0]['new_filing_id'])
        oi, ni = {p['id']: p for p in old}, {p['id']: p for p in new}
        result = pipeline.compare_filings(group[0]['old_filing_id'], group[0]['new_filing_id'], method=method,
            threshold=settings.get(method+'_threshold', 1.0), minor_max=settings['minor_max'],
            uncertain_band=settings['uncertain_band'], escalate_cues=settings['escalate_cues'])
        edges = {((r['old'] or {}).get('id', ''), (r['new'] or {}).get('id', '')): r for r in result['rows']}
        for row in group:
            key = row['old_paragraph_id'], row['new_paragraph_id']
            if key in edges:
                candidate = {**edges[key], 'selected': True}
            else:
                candidate = {'label': NOT_SELECTED, 'old': oi.get(key[0]), 'new': ni.get(key[1]),
                             'priority': 0.0, 'selected': False}
                candidate.update(enrich(candidate))
            predictions[row['example_id']] = candidate
    return predictions


def score_predictions(rows, predictions):
    truth = [r['label'] for r in rows]
    predicted = [predictions[r['example_id']]['label'] for r in rows]
    binary_true, binary_pred = [x in POSITIVE for x in truth], [x in POSITIVE for x in predicted]
    precision, recall, f1, _ = precision_recall_fscore_support(binary_true, binary_pred, average='binary', zero_division=0)
    per_class = precision_recall_fscore_support(truth, predicted, labels=changes.LABELS, zero_division=0)
    true_cats = [set(validate_labels(r)) for r in rows]
    pred_cats = [set(predictions[r['example_id']]['risk_categories']) for r in rows]
    y_true = [[c in cats for c in CATEGORY_NAMES] for cats in true_cats]
    y_pred = [[c in cats for c in CATEGORY_NAMES] for cats in pred_cats]
    cat_scores = precision_recall_fscore_support(y_true, y_pred, zero_division=0)
    groups = defaultdict(list)
    for row in rows:
        groups[row['filing_pair']].append(row)
    ranking = {}
    for k in (5, 10, 20):
        by_pair = {}
        for pair_id, group in groups.items():
            emitted = [r for r in group if predictions[r['example_id']].get('selected', True)]
            ranked = sorted(emitted, key=lambda r: (-predictions[r['example_id']]['priority'], r['example_id']))[:k]
            by_pair[pair_id] = {'denominator': len(ranked), 'precision': sum(int(r['relevant']) for r in ranked)/len(ranked) if ranked else None}
        defined = [v['precision'] for v in by_pair.values() if v['precision'] is not None]
        ranking[str(k)] = {'macro_precision': float(np.mean(defined)) if defined else None,
                           'defined_pairs': len(defined), 'by_pair': by_pair}
    return {'substantive_precision': float(precision), 'substantive_recall': float(recall), 'substantive_f1': float(f1),
            'positive_support': sum(binary_true), 'predicted_positive': sum(binary_pred),
            'macro_f1_six_labels': float(np.mean(per_class[2])),
            'label_scores': {label: {'precision': float(per_class[0][i]), 'recall': float(per_class[1][i]),
                                   'f1': float(per_class[2][i]), 'support': int(per_class[3][i])} for i, label in enumerate(changes.LABELS)},
            'emitted_sample_candidates': sum(p != NOT_SELECTED for p in predicted),
            'confusion_matrix': confusion_matrix(truth, predicted, labels=changes.LABELS+[NOT_SELECTED]).tolist(),
            'primary_category_accuracy': float(accuracy_score([r['category'] for r in rows], [predictions[r['example_id']]['risk_category'] for r in rows])),
            'category_macro_f1': float(np.mean(cat_scores[2])),
            'category_scores': {c: {'precision': float(cat_scores[0][i]), 'recall': float(cat_scores[1][i]),
                                   'f1': float(cat_scores[2][i]), 'support': int(cat_scores[3][i])} for i, c in enumerate(CATEGORY_NAMES)},
            'precision_at_k': ranking}


def evaluate(labels, manifest_path, output, split='test', settings=None):
    if split not in ('tune', 'test'):
        raise ValueError('Choose tune or test.')
    manifest_bytes = Path(manifest_path).read_bytes()
    supplied = settings or {}
    frozen = None
    if split == 'test':
        if supplied.get('kind') != 'frozen_evaluation_settings' or supplied.get('manifest_sha256') != digest(manifest_bytes):
            raise ValueError('Test evaluation requires settings frozen from a tune report for this manifest; use freeze-settings.')
        frozen = supplied
        settings = _settings(supplied['settings'])
    else:
        settings = _settings(supplied)
    manifest = json.loads(manifest_bytes)
    all_rows = read_csv(labels)
    validate_sources(all_rows, manifest)
    selected = [row for row in all_rows if row['split'] == split]
    if not selected:
        raise ValueError('Selected split is empty.')
    for row in selected:
        validate_labels(row)
        if row.get('adjudication') not in ('agreed', 'resolved') or not row.get('annotator_a') or not row.get('annotator_b'):
            raise ValueError('Use a reconciled consensus file and resolve every disagreement first.')
    report = {'split': split, 'examples': len(selected), 'companies': sorted({r['company'] for r in selected}),
              'scope': manifest['scope'], 'ranking_scope': 'Precision@k within sampled candidates, not the full filing population.',
              'category_scope': 'Identical category component shared across methods.',
              'manifest_sha256': digest(manifest_bytes), 'labels_sha256': digest(Path(labels).read_bytes()),
              'settings': settings, 'frozen_settings': frozen, 'runtime': runtime_info(),
              'label_order': changes.LABELS+[NOT_SELECTED], 'category_order': CATEGORY_NAMES, 'methods': {}}
    for method in METHODS:
        predictions = predict_candidates(selected, method, settings)
        report['methods'][method] = score_predictions(selected, predictions)
        report['methods'][method]['by_company'] = {company: score_predictions(
            [r for r in selected if r['company'] == company], predictions) for company in report['companies']}
    write_json(output, report)
    return report


def freeze_settings(tune_report, output):
    """Freeze the selected tuning run before opening the held-out test results."""
    output = Path(output)
    if output.exists():
        raise ValueError('Frozen settings already exist; choose a new name.')
    source = Path(tune_report).read_bytes()
    report = json.loads(source)
    if report.get('split') != 'tune' or not report.get('examples') or set(report.get('methods', {})) != set(METHODS):
        raise ValueError('Use a completed tuning evaluation report.')
    frozen = {'kind': 'frozen_evaluation_settings', 'settings': _settings(report['settings']),
              'manifest_sha256': report['manifest_sha256'], 'tune_report_sha256': digest(source),
              'tune_companies': report['companies'], 'runtime': report['runtime']}
    write_json(output, frozen)
    return frozen
