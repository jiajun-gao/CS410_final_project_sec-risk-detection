"""Run all ten filing pairs with all three methods; record operational checks.

This does not create or estimate human accuracy labels. Large comparison exports
go to outputs/ (ignored); the compact report can be kept with the documentation.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from riskdiff import evaluation, export, ingest, pipeline
from riskdiff.io_utils import digest, write_json


def validate(report_path, output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    records = ingest.load_manifest()['filings']
    report = {'checked_at_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'),
              'scope': 'Operational validation on real filings; no human accuracy evaluation.',
              'runtime': evaluation.runtime_info(), 'filings': [], 'comparisons': []}
    for record in records:
        fid = record['filing_id']
        if digest((ROOT/record['raw_path']).read_bytes()) != record['raw_sha256']:
            raise ValueError(fid+': raw source checksum mismatch')
        meta, paragraphs = pipeline.load_extraction(fid)
        if meta['section_chars'] < 15000 or not paragraphs or meta['status'] in ('missing', 'failed'):
            raise ValueError(fid+': incomplete extraction')
        report['filings'].append({key: meta[key] for key in ('filing_id', 'status', 'method', 'section_chars',
            'n_paragraphs', 'start_marker', 'end_marker', 'warnings', 'paragraphs_sha256')})
    for ticker, old_id, new_id in evaluation.corpus_pairs():
        for method in evaluation.METHODS:
            print(f'Validating {ticker}: {method}', flush=True)
            result = pipeline.compare_filings(old_id, new_id, method=method)
            for side, fid in [('old', old_id), ('new', new_id)]:
                actual = [r[side]['id'] for r in result['rows'] if r[side]]
                _, expected = pipeline.load_extraction(fid)
                if len(actual) != len(set(actual)) or set(actual) != {p['id'] for p in expected}:
                    raise ValueError(fid+': alignment dropped or duplicated a paragraph')
            for row in result['rows']:
                evidence = row['summary_evidence']
                source = row[evidence['side']]['text']
                expected = source[evidence['start']:evidence['end']] + ('…' if evidence['truncated'] else '')
                if row['summary'] != expected:
                    raise ValueError('Summary is not traceable to the source span')
            stem = f'{old_id}__{new_id}__{method}'
            write_json(output/(stem+'.json'), result)
            (output/(stem+'.csv')).write_text(export.results_csv(result), encoding='utf-8-sig')
            report['comparisons'].append({'company': ticker, 'old': old_id, 'new': new_id, 'method': method,
                'rows': len(result['rows']), 'counts': result['counts'], 'params': result['params'],
                'primary_categories': dict(Counter(r['risk_category'] for r in result['rows'])),
                'coverage_and_summary_spans_verified': True})
    report['totals'] = {'companies': len(evaluation.corpus_pairs()), 'filings': len(records),
        'paragraphs': sum(r['n_paragraphs'] for r in report['filings']), 'comparisons': len(report['comparisons'])}
    write_json(report_path, report)
    print(json.dumps(report['totals'], indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path, default=ROOT/'outputs/validation_results.json')
    parser.add_argument('--out', type=Path, default=ROOT/'outputs/comparisons')
    args = parser.parse_args()
    validate(args.report, args.out)
