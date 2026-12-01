"""Backend commands; no changes to the existing Streamlit interface are required."""
import argparse
import json
from pathlib import Path
from . import pipeline, ingest, export
from .io_utils import write_json


def main():
    parser = argparse.ArgumentParser(description='SEC risk detection backend')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('list')
    commands.add_parser('repair-intel')
    compare = commands.add_parser('compare')
    compare.add_argument('--old', required=True)
    compare.add_argument('--new', required=True)
    compare.add_argument('--method', choices=['embeddings', 'tfidf', 'literal'], default='embeddings')
    compare.add_argument('--threshold', type=float)
    compare.add_argument('--out', type=Path, required=True)
    sample = commands.add_parser('prepare-annotations')
    sample.add_argument('--out', type=Path, required=True)
    sample.add_argument('--count', type=int, default=200)
    sample.add_argument('--seed', type=int, default=410)
    reconcile = commands.add_parser('reconcile')
    reconcile.add_argument('first', type=Path)
    reconcile.add_argument('second', type=Path)
    reconcile.add_argument('--manifest', type=Path, required=True)
    reconcile.add_argument('--out', type=Path, required=True)
    evaluate = commands.add_parser('evaluate')
    evaluate.add_argument('labels', type=Path)
    evaluate.add_argument('--manifest', type=Path, required=True)
    evaluate.add_argument('--split', choices=['tune', 'test'], default='test')
    evaluate.add_argument('--settings', type=Path)
    evaluate.add_argument('--out', type=Path, required=True)
    freeze = commands.add_parser('freeze-settings')
    freeze.add_argument('tune_report', type=Path)
    freeze.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == 'list':
            for record in ingest.filing_records():
                print(record['filing_id'], record['fiscal_period_end'], record['filing_date'])
        elif args.command == 'repair-intel':
            # Narrow repair: remove only the known erroneous one-sentence override.
            path = pipeline._paths('INTC_FY2024')['manual']
            if path.exists():
                if path.read_text(encoding='utf-8').strip() != 'We face intense competition across our product portfolio.':
                    raise ValueError('A different manual override exists; inspect it before removing it.')
                path.unlink()
            meta, paragraphs = pipeline.load_extraction('INTC_FY2024', refresh=True)
            print(json.dumps(meta, indent=2))
        elif args.command == 'compare':
            result = pipeline.compare_filings(args.old, args.new, method=args.method, threshold=args.threshold)
            args.out.parent.mkdir(parents=True, exist_ok=True)
            if args.out.suffix.lower() == '.csv':
                args.out.write_text(export.results_csv(result), encoding='utf-8-sig')
            else:
                write_json(args.out, result)
            print(json.dumps(result['counts'], indent=2))
        else:
            from . import evaluation
            if args.command == 'prepare-annotations':
                result = evaluation.prepare(args.out, args.count, args.seed)
            elif args.command == 'reconcile':
                result = evaluation.reconcile(args.first, args.second, args.manifest, args.out)
            elif args.command == 'freeze-settings':
                result = evaluation.freeze_settings(args.tune_report, args.out)
            else:
                settings = json.loads(args.settings.read_text(encoding='utf-8')) if args.settings else {}
                result = evaluation.evaluate(args.labels, args.manifest, args.out, args.split, settings)
            print(json.dumps(result, indent=2, ensure_ascii=False))
    except (ValueError, OSError, RuntimeError) as exc:
        parser.exit(1, f'Error: {exc}\n')


if __name__ == '__main__':
    main()
