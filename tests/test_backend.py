"""Regression and evaluation contract tests. Synthetic labels are test fixtures only."""
import csv
import json
from copy import deepcopy

import numpy as np
import pytest

from riskdiff import align, changes, config, enrichment, evaluation as ev, export, extract, ingest, pipeline, preprocess
from riskdiff.io_utils import write_json


def paragraphs(texts, fid):
    return preprocess.segment([extract.Block(t, styled=False) for t in texts], fid)


@pytest.fixture
def isolated_data(tmp_path, monkeypatch):
    for name, child in [('DATA_DIR', ''), ('RAW_DIR', 'raw'), ('MANUAL_DIR', 'manual'),
                        ('EXTRACTED_DIR', 'extracted'), ('CACHE_DIR', 'cache')]:
        target = tmp_path / child
        target.mkdir(exist_ok=True)
        monkeypatch.setattr(config, name, target)
    monkeypatch.setattr(config, 'MANIFEST_PATH', tmp_path/'manifest.json')
    return tmp_path


def test_intel_regression_uses_complete_raw_section():
    meta, ps = pipeline.load_extraction('INTC_FY2024')
    assert not pipeline._paths('INTC_FY2024')['manual'].exists()
    assert meta['source_signature']['kind'] == 'raw'
    assert len(ps) == 162 and meta['section_chars'] == 101482
    assert meta['status'] == 'uncertain' and meta['warnings']
    assert len(next(p['text'] for p in ps if p['text'].startswith('We face intense competition'))) > 500


def test_short_override_rejected_and_existing_bad_override_blocked(isolated_data, monkeypatch):
    with pytest.raises(ValueError, match='too short'):
        pipeline.save_manual_text('OLD', 'One sentence.')
    assert not pipeline._paths('OLD')['manual'].exists()
    pipeline._paths('OLD')['manual'].write_text('One sentence.', encoding='utf-8')
    meta, _ = pipeline.load_extraction('OLD')
    assert meta['status'] == 'uncertain' and meta['warnings']
    monkeypatch.setattr(pipeline, 'filing_meta', lambda f: {'ticker': 'SYN', 'fiscal_period_end': '2024' if f == 'OLD' else '2025'})
    with pytest.raises(ValueError, match='incomplete'):
        pipeline.compare_filings('OLD', 'NEW', method='literal')


def test_source_change_invalidates_cache_and_tampering_is_rejected(isolated_data):
    manual = pipeline._paths('SYN')['manual']
    manual.write_text('First source.', encoding='utf-8')
    meta_a, _ = pipeline.load_extraction('SYN')
    manual.write_text('Changed source.', encoding='utf-8')
    meta_b, ps = pipeline.load_extraction('SYN')
    assert meta_a['source_signature'] != meta_b['source_signature']
    assert ps[0]['text'] == 'Changed source.'
    ps[0]['text'] = 'Corrupted cached text'
    write_json(pipeline._paths('SYN')['paragraphs'], ps)
    with pytest.raises(ValueError, match='cached paragraphs'):
        pipeline.load_extraction('SYN')


@pytest.mark.parametrize('old,new', [('AAPL_FY2025', 'INTC_FY2025'), ('INTC_FY2025', 'INTC_FY2024')])
def test_invalid_comparisons_rejected(old, new):
    with pytest.raises(ValueError, match='same company'):
        pipeline.compare_filings(old, new)


def test_literal_is_independent_and_one_to_one(monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError('Literal baseline called a vector method')
    monkeypatch.setattr(align, 'embedding_similarity', forbidden)
    monkeypatch.setattr(align, 'tfidf_similarity', forbidden)
    result = pipeline.compare_paragraphs(paragraphs(['Same.', 'Same.', 'Old.'], 'O'),
                                        paragraphs(['Same.', 'New.'], 'N'), method='literal')
    assert result['counts'][changes.UNCHANGED] == 1
    assert result['counts'][changes.DELETION] == 2
    assert result['counts'][changes.ADDITION] == 1


def test_categories_and_summary_are_grounded():
    old = 'We operate in the U.S. and serve customers worldwide. Our systems support daily operations.'
    added = 'Cybersecurity incidents and export controls may disrupt our business and suppliers.'
    new = old+' '+added
    row = enrichment.enrich({'old': {'text': old}, 'new': {'text': new}, 'label': changes.SUBSTANTIVE})
    assert set(row['risk_categories']) == {'cybersecurity', 'regulatory', 'supply_chain'}
    assert row['summary'] == added
    evidence = row['summary_evidence']
    assert new[evidence['start']:evidence['end']] == row['summary']
    assert enrichment.categorize('We depend on key employees.')['risk_category'] == 'other'
    summary = enrichment.summarize('', 'Costs rose 12.5% in the U.S. last year. Second sentence.', changes.ADDITION)
    assert summary['summary'] == 'Costs rose 12.5% in the U.S. last year.'
    deleted = enrichment.summarize('A long passage about competition. '*30, '', changes.DELETION, max_chars=10)
    assert deleted['summary_evidence']['side'] == 'old'
    assert deleted['summary_evidence']['truncated'] and len(deleted['summary']) == 11


def test_real_embedding_sees_long_paragraph_tail_and_invalidates_cache(isolated_data):
    prefix = 'Our business operates worldwide and serves many customers. '*55
    a = paragraphs([prefix+'We face cybersecurity breaches and ransomware attacks. '*40], 'LONG')
    b = paragraphs([prefix+'Manufacturing depends on scarce raw materials and suppliers. '*40], 'LONG')
    try:
        va = align.embed_paragraphs(a, 'LONG')
        vb = align.embed_paragraphs(b, 'LONG')
    except align.ModelUnavailable as exc:
        pytest.skip(str(exc))
    assert va.shape == vb.shape == (1, 384)
    assert not np.allclose(va, vb, atol=1e-4)
    np.testing.assert_allclose(np.linalg.norm(vb, axis=1), 1, atol=1e-6)
    np.testing.assert_array_equal(vb, align.embed_paragraphs(b, 'LONG'))


@pytest.fixture
def labelled_batch(tmp_path, monkeypatch):
    rows = []
    for index, (company, split, label) in enumerate([
        ('AAA', 'tune', changes.SUBSTANTIVE), ('AAA', 'tune', changes.MINOR),
        ('BBB', 'test', changes.ADDITION), ('BBB', 'test', changes.UNCHANGED)]):
        row = dict.fromkeys(ev.FIELDS, '')
        row.update(example_id=str(index), company=company, filing_pair=company+'_O__'+company+'_N', split=split,
                   old_filing_id=company+'_O', new_filing_id=company+'_N',
                   old_paragraph_id='p'+str(index), new_paragraph_id='q'+str(index),
                   old_text='Old synthetic source.', new_text='New synthetic source.', label=label,
                   category='competition', categories='competition', relevant=str(int(label in ev.POSITIVE)))
        rows.append(row)
    manifest = {'examples': {r['example_id']: ev.source_hash(r) for r in rows}, 'scope': 'synthetic test fixture',
                'filing_fingerprints': {'AAA_O': 'fingerprint'}}
    monkeypatch.setattr(pipeline, 'load_extraction', lambda fid: ({'paragraphs_sha256': 'fingerprint'}, []))
    ev.write_csv(tmp_path/'a.csv', rows)
    ev.write_csv(tmp_path/'b.csv', rows)
    write_json(tmp_path/'manifest.json', manifest)
    return tmp_path, rows, manifest


def test_annotations_reject_changes_duplicates_missing_labels_and_leakage(labelled_batch):
    path, rows, manifest = labelled_batch
    altered = deepcopy(rows)
    altered[0]['new_text'] += ' altered'
    with pytest.raises(ValueError, match='changed after sampling'):
        ev.validate_sources(altered, manifest)
    altered = deepcopy(rows)
    altered[1]['split'] = 'test'
    altered_manifest = {**manifest, 'examples': {r['example_id']: ev.source_hash(r) for r in altered}}
    with pytest.raises(ValueError, match='Leakage'):
        ev.validate_sources(altered, altered_manifest)
    ev.write_csv(path/'duplicate.csv', rows+[rows[0]])
    with pytest.raises(ValueError, match='duplicate'):
        ev.read_csv(path/'duplicate.csv')
    with pytest.raises(ValueError, match='missing/invalid'):
        ev.validate_labels({**rows[0], 'label': ''})
    manifest['filing_fingerprints']['AAA_O'] = 'different'
    with pytest.raises(ValueError, match='extraction changed'):
        ev.validate_sources(rows, manifest)


def test_dual_annotation_reconciliation_and_unresolved_refusal(labelled_batch):
    path, rows, _ = labelled_batch
    second = deepcopy(rows)
    second[0]['label'] = changes.UNCERTAIN
    ev.write_csv(path/'b.csv', second)
    report = ev.reconcile(path/'a.csv', path/'b.csv', path/'manifest.json', path/'consensus.csv')
    assert report['disagreements'] == 1 and report['label_agreement'] == .75
    consensus = ev.read_csv(path/'consensus.csv')
    assert consensus[0]['adjudication'] == 'needs_review' and consensus[0]['label'] == ''
    assert json.loads(consensus[0]['annotator_a'])['label'] == changes.SUBSTANTIVE
    with pytest.raises(ValueError, match='missing/invalid'):
        ev.evaluate(path/'consensus.csv', path/'manifest.json', path/'metrics.json', split='tune')
    assert not (path/'metrics.json').exists()
    with pytest.raises(ValueError, match='already exists'):
        ev.reconcile(path/'a.csv', path/'b.csv', path/'manifest.json', path/'consensus.csv')


def test_metrics_match_hand_computed_fixture(labelled_batch):
    _, rows, _ = labelled_batch
    labels = [changes.SUBSTANTIVE, changes.SUBSTANTIVE, ev.NOT_SELECTED, changes.UNCHANGED]
    predictions = {r['example_id']: {'label': label, 'risk_category': 'competition',
                   'risk_categories': ['competition'], 'priority': 1-index/10, 'selected': label != ev.NOT_SELECTED}
                   for index, (r, label) in enumerate(zip(rows, labels))}
    score = ev.score_predictions(rows, predictions)
    # Two gold positives; one true positive, one false positive, one false negative.
    assert score['substantive_precision'] == score['substantive_recall'] == score['substantive_f1'] == .5
    assert score['primary_category_accuracy'] == 1
    assert sum(map(sum, score['confusion_matrix'])) == 4
    assert score['confusion_matrix'][3][6] == 1
    assert score['precision_at_k']['5']['by_pair']['BBB_O__BBB_N']['denominator'] == 1


def test_evaluate_requires_consensus_then_runs_only_requested_split(labelled_batch, monkeypatch):
    path, rows, _ = labelled_batch
    with pytest.raises(ValueError, match='reconciled consensus'):
        ev.evaluate(path/'a.csv', path/'manifest.json', path/'metrics.json', split='tune')
    ev.reconcile(path/'a.csv', path/'b.csv', path/'manifest.json', path/'consensus.csv')
    seen = []
    def predictions(selected, method, settings):
        seen.append((method, {r['company'] for r in selected}))
        return {r['example_id']: {'label': r['label'], 'risk_category': r['category'],
            'risk_categories': [r['category']], 'priority': 1, 'selected': True} for r in selected}
    monkeypatch.setattr(ev, 'predict_candidates', predictions)
    ev.evaluate(path/'consensus.csv', path/'manifest.json', path/'tune.json', split='tune')
    frozen = ev.freeze_settings(path/'tune.json', path/'frozen.json')
    seen.clear()
    report = ev.evaluate(path/'consensus.csv', path/'manifest.json', path/'metrics.json', split='test', settings=frozen)
    assert len(seen) == 3 and all(companies == {'BBB'} for _, companies in seen)
    assert report['examples'] == 2 and len(report['labels_sha256']) == 64
    assert set(report['methods']) == set(ev.METHODS)
    with pytest.raises(ValueError, match='requires settings frozen'):
        ev.evaluate(path/'consensus.csv', path/'manifest.json', path/'bad.json', split='test')
    with pytest.raises(ValueError, match='already exist'):
        ev.freeze_settings(path/'tune.json', path/'frozen.json')


def test_prediction_uses_actual_method_alignment_not_given_candidate(monkeypatch):
    old = paragraphs(['Our suppliers could disrupt manufacturing operations.'], 'O')
    new = paragraphs(['Our suppliers may disrupt manufacturing operations.'], 'N')
    monkeypatch.setattr(pipeline, 'load_extraction', lambda fid: ({}, old if fid == 'O' else new))
    def full_pipeline(old_id, new_id, **kwargs):
        return pipeline.compare_paragraphs(old, new, **kwargs)
    monkeypatch.setattr(pipeline, 'compare_filings', full_pipeline)
    row = {'example_id': 'x', 'filing_pair': 'O__N', 'old_filing_id': 'O', 'new_filing_id': 'N',
           'old_paragraph_id': old[0]['id'], 'new_paragraph_id': new[0]['id']}
    literal = ev.predict_candidates([row], 'literal', ev._settings({}))['x']
    lexical = ev.predict_candidates([row], 'tfidf', ev._settings({}))['x']
    assert literal['label'] == ev.NOT_SELECTED and not literal['selected']
    assert lexical['label'] == changes.MINOR and lexical['selected']


def test_sampling_blinded_deterministic_and_protects_existing_work(tmp_path, monkeypatch):
    monkeypatch.setattr(ev, 'corpus_pairs', lambda: [('AAA', 'AAA_O', 'AAA_N'), ('BBB', 'BBB_O', 'BBB_N')])
    monkeypatch.setattr(pipeline, 'load_extraction', lambda fid: ({'paragraphs_sha256': fid}, []))
    def compare(old, new, method):
        return pipeline.compare_paragraphs(paragraphs(['Our suppliers may disrupt global manufacturing operations at any time.'], old),
            paragraphs(['Cybersecurity incidents may compromise confidential customer information and cause losses.'], new), method='literal')
    monkeypatch.setattr(pipeline, 'compare_filings', compare)
    ev.prepare(tmp_path/'one', count=4)
    ev.prepare(tmp_path/'two', count=4)
    assert (tmp_path/'one/annotator_a.csv').read_bytes() == (tmp_path/'two/annotator_a.csv').read_bytes()
    rows = ev.read_csv(tmp_path/'one/annotator_a.csv')
    assert len(rows) == 4 and {r['split'] for r in rows} == {'tune', 'test'}
    assert all(not r[f] for r in rows for f in ev.HUMAN_FIELDS)
    assert 'predicted_label' not in rows[0]
    with pytest.raises(ValueError, match='not empty'):
        ev.prepare(tmp_path/'one', count=4)


def test_enriched_exports_round_trip():
    result = pipeline.compare_paragraphs([], paragraphs(['Cybersecurity incidents threaten our systems.'], 'N'), method='literal')
    result.update(old_filing={'ticker': 'SYN', 'filing_id': 'O', 'source_url': 'https://example.invalid/o'},
                  new_filing={'ticker': 'SYN', 'filing_id': 'N', 'source_url': 'https://example.invalid/n'})
    flat = list(csv.DictReader(export.results_csv(result).splitlines()))[0]
    assert flat['risk_category'] == 'cybersecurity'
    assert json.loads(flat['summary_evidence'])['side'] == 'new'
    assert json.loads(export.results_json(result))['results'][0]['summary'] == flat['summary']


@pytest.mark.parametrize('settings', [{'tfidf_threshold': 0}, {'minor_max': float('nan')}, {'escalate_cues': 'false'}, {'unknown': 1}])
def test_invalid_evaluation_settings_fail(settings):
    with pytest.raises(ValueError):
        ev._settings(settings)


def test_complete_annotation_to_evaluation_on_synthetic_corpus(isolated_data, monkeypatch):
    """Exercise real extraction, alignment, reconciliation and metrics together."""
    monkeypatch.setattr(config, 'MIN_SECTION_CHARS', 10)
    pairs = [('AAA', 'AAA_O', 'AAA_N'), ('BBB', 'BBB_O', 'BBB_N')]
    monkeypatch.setattr(ev, 'corpus_pairs', lambda: pairs)
    monkeypatch.setattr(pipeline, 'filing_meta', lambda fid: {'ticker': fid[:3], 'filing_id': fid,
        'fiscal_period_end': '2024-12-31' if fid.endswith('_O') else '2025-12-31'})
    common = 'Our supply chain depends on reliable deliveries of raw materials from qualified suppliers.'
    old = 'Our largest supplier accounted for 13% of total component purchases, and losing it would disrupt operations.'
    new = old.replace('13%', '24%')
    for _, old_id, new_id in pairs:
        pipeline.save_manual_text(old_id, common+'\n\n'+old)
        pipeline.save_manual_text(new_id, common+'\n\n'+new)
    batch = isolated_data/'batch'
    try:
        ev.prepare(batch, count=8)
    except align.ModelUnavailable as exc:
        pytest.skip(str(exc))
    rows = ev.read_csv(batch/'annotator_a.csv')
    for row in rows:
        if not row['old_text'] or not row['new_text']:
            label = changes.UNCERTAIN  # synthetic source has a known counterpart
        elif row['old_text'] == row['new_text']:
            label = changes.UNCHANGED
        else:
            label = changes.SUBSTANTIVE  # synthetic concentration change, 13% -> 24%
        row.update(label=label, category='supply_chain', categories='supply_chain',
                   relevant=str(int(label == changes.SUBSTANTIVE)), notes='Synthetic unit-test fixture only.')
    ev.write_csv(batch/'annotator_a.csv', rows)
    ev.write_csv(batch/'annotator_b.csv', rows)
    agreement = ev.reconcile(batch/'annotator_a.csv', batch/'annotator_b.csv', batch/'manifest.json', batch/'consensus.csv')
    assert agreement['cohen_kappa'] == 1
    ev.evaluate(batch/'consensus.csv', batch/'manifest.json', batch/'tune.json', split='tune')
    frozen = ev.freeze_settings(batch/'tune.json', batch/'frozen.json')
    report = ev.evaluate(batch/'consensus.csv', batch/'manifest.json', batch/'test.json', settings=frozen)
    assert report['examples'] == 4
    assert report['methods']['tfidf']['substantive_f1'] == 1
    assert report['methods']['embeddings']['substantive_f1'] == 1
    assert report['methods']['literal']['substantive_f1'] == 0
    assert report['methods']['literal']['confusion_matrix'][2][6] == 1
