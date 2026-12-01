"""Expand the pinned corpus to ten companies, then extract existing/downloaded data."""
import argparse
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from riskdiff import ingest, pipeline

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--as-of', default='2026-11-28')
    args = parser.parse_args()
    added = ingest.discover_additional_filings(args.as_of)
    print(f'Discovered {len(added)} additional filings.', flush=True)
    ingest.fetch_all()
    for record in ingest.filing_records():
        meta, paragraphs = pipeline.load_extraction(record['filing_id'])
        print(record['filing_id'], meta['status'], len(paragraphs), meta['warnings'], flush=True)
