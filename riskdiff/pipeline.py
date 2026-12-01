"""Pipeline glue: filing -> extracted section -> paragraphs -> comparison."""
from __future__ import annotations

import json
import re
import math

from . import align, changes, config, extract, ingest, preprocess
from .io_utils import digest, write_json

EXTRACTION_VERSION = '2-source-checked'


def _paths(fid: str) -> dict:
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', fid):
        raise ValueError('Invalid filing ID.')
    return {
        "raw": config.RAW_DIR / f"{fid}.htm",
        "manual": config.MANUAL_DIR / f"{fid}.txt",
        "text": config.EXTRACTED_DIR / f"{fid}.txt",
        "paragraphs": config.EXTRACTED_DIR / f"{fid}.paragraphs.json",
        "meta": config.EXTRACTED_DIR / f"{fid}.extraction.json",
    }


def _source_signature(paths):
    source = paths['manual'] if paths['manual'].exists() else paths['raw']
    return {'kind': 'manual' if source == paths['manual'] else 'raw',
            'sha256': digest(source.read_bytes()) if source.exists() else None}


def manual_section(text: str) -> dict:
    """Diagnostics and blocks for Risk Factors text supplied by hand."""
    blocks = extract.text_to_blocks(text)
    chars = sum(len(b.text) for b in blocks)
    short = chars < config.MIN_SECTION_CHARS
    return {"status": "uncertain" if short else "manual", "method": "manual",
            "warnings": [f'Manual section is short ({chars} characters); verify it is the complete Risk Factors section.'] if short else [],
            "notes": ["Risk Factors text was supplied manually; automatic extraction was bypassed."],
            "blocks": blocks, "section_chars": chars, "doc_chars": None,
            "n_start_candidates": 0, "start_marker": "(manual)", "end_marker": "(manual)"}


def prepare_section(fid: str, result: dict) -> tuple[dict, list[dict]]:
    """Segment a section and attach the diagnostics shared by file and database storage."""
    result = result.copy()
    blocks = result.pop("blocks")
    paragraphs = preprocess.segment(blocks, fid)
    result["n_paragraphs"] = len(paragraphs)
    result["n_headings"] = sum(p_["kind"] == "heading" for p_ in paragraphs)
    result["start_preview"] = [b.text[:300] for b in blocks[:4]]
    result["end_preview"] = [b.text[:300] for b in blocks[-3:]]
    result["filing_id"] = fid
    result['extraction_version'] = EXTRACTION_VERSION
    result['paragraphs_sha256'] = digest(json.dumps(paragraphs, ensure_ascii=False, sort_keys=True))
    return result, paragraphs


def extract_and_store(fid: str) -> dict:
    """Extract Risk Factors for one filing and write text, paragraphs, and
    extraction diagnostics to data/extracted/. Manually supplied text in
    data/manual/<filing_id>.txt takes precedence over automatic extraction."""
    p = _paths(fid)
    config.EXTRACTED_DIR.mkdir(parents=True, exist_ok=True)
    if p["manual"].exists():
        result = manual_section(p["manual"].read_text(encoding="utf-8"))
    elif p["raw"].exists():
        result = extract.extract_risk_factors(extract.html_to_blocks(p["raw"].read_bytes()))
    else:
        result = {"status": "missing", "method": "none", "notes": [], "blocks": [],
                  "warnings": [f"Source filing not found at data/raw/{fid}.htm. "
                               f"Run `python scripts/fetch_filings.py`."],
                  "section_chars": 0, "doc_chars": None, "n_start_candidates": 0,
                  "start_marker": "", "end_marker": ""}

    blocks = result["blocks"]
    result, paragraphs = prepare_section(fid, result)
    result['source_signature'] = _source_signature(p)

    p["text"].write_text(extract.blocks_to_text(blocks), encoding="utf-8")
    write_json(p['paragraphs'], paragraphs, indent=1)
    write_json(p['meta'], result)
    return result


def load_extraction(fid: str, refresh: bool = False) -> tuple[dict, list[dict]]:
    """Return (extraction diagnostics, paragraphs), extracting on first use."""
    p = _paths(fid)
    if p['meta'].exists() and not refresh:
        meta = json.loads(p['meta'].read_text(encoding='utf-8'))
        refresh = (meta.get('extraction_version') != EXTRACTION_VERSION or
                   meta.get('source_signature') != _source_signature(p))
    if refresh or not (p["meta"].exists() and p["paragraphs"].exists()):
        extract_and_store(fid)
    meta = json.loads(p["meta"].read_text(encoding="utf-8"))
    paragraphs = json.loads(p["paragraphs"].read_text(encoding="utf-8"))
    if meta.get('paragraphs_sha256') != digest(json.dumps(paragraphs, ensure_ascii=False, sort_keys=True)):
        raise ValueError(f'{fid}: cached paragraphs were modified; re-extract before comparing.')
    return meta, paragraphs


def save_manual_text(fid: str, text: str) -> dict:
    if len(text.strip()) < config.MIN_SECTION_CHARS:
        raise ValueError('Manual text is too short for a complete Risk Factors section; nothing was saved.')
    config.MANUAL_DIR.mkdir(parents=True, exist_ok=True)
    _paths(fid)["manual"].write_text(text, encoding="utf-8")
    return extract_and_store(fid)


def clear_manual_text(fid: str) -> dict:
    path = _paths(fid)["manual"]
    if path.exists():
        path.unlink()
    return extract_and_store(fid)


def filing_meta(fid: str) -> dict:
    for rec in ingest.filing_records():
        if rec["filing_id"] == fid:
            return rec
    raise KeyError(fid)


def compare_paragraphs(old: list[dict], new: list[dict], method: str = "embeddings",
                       threshold: float | None = None, minor_max: float = config.MINOR_CHANGE_MAX,
                       escalate_cues: bool = True, old_id: str | None = None,
                       new_id: str | None = None, uncertain_band: float = config.UNCERTAIN_BAND) -> dict:
    """Align two paragraph lists and flag changes. Raises align.ModelUnavailable
    if the embedding model cannot be loaded."""
    if method not in config.DEFAULT_THRESHOLDS:
        raise ValueError(f'Unknown alignment method: {method}')
    if threshold is None:
        threshold = config.DEFAULT_THRESHOLDS[method]
    if not math.isfinite(threshold) or not 0 < threshold <= 1 or not math.isfinite(minor_max) or not 0 <= minor_max <= 1:
        raise ValueError('Threshold and minor-edit cutoff must be finite values in their valid ranges.')
    if not math.isfinite(uncertain_band) or not 0 <= uncertain_band <= 1:
        raise ValueError('Uncertainty band must be a finite value between zero and one.')
    if method == "embeddings":
        sim = align.embedding_similarity(old, new, old_id, new_id)
    elif method == "tfidf":
        sim = align.tfidf_similarity(old, new)
    elif method == 'literal':
        sim = align.literal_similarity(old, new)
        threshold = 1.0
    else:
        raise ValueError(f"Unknown alignment method: {method}")
    alignment = align.match_one_to_one(sim, old, new, threshold)
    rows = changes.build_results(old, new, alignment, threshold,
                                 minor_max=minor_max, escalate_cues=escalate_cues, uncertain_band=uncertain_band)
    from .enrichment import enrich
    for row in rows:
        row.update(enrich(row))
    counts = {label: 0 for label in changes.LABELS}
    for r in rows:
        counts[r["label"]] += 1
    return {"rows": rows, "counts": counts,
            "params": {"method": method, "threshold": threshold, "minor_max": minor_max,
                       "escalate_cues": escalate_cues,
                       "ambiguity_margin": config.AMBIGUITY_MARGIN,
                       "uncertain_band": uncertain_band,
                       "embedding_model": config.EMBEDDING_MODEL if method == "embeddings" else None,
                       "embedding_revision": config.EMBEDDING_REVISION if method == "embeddings" else None}}


def compare_filings(old_fid: str, new_fid: str, **kwargs) -> dict:
    old_record, new_record = filing_meta(old_fid), filing_meta(new_fid)
    if old_record['ticker'] != new_record['ticker'] or old_record['fiscal_period_end'] >= new_record['fiscal_period_end']:
        raise ValueError('Compare the same company with an earlier and a later period.')
    old_meta, old = load_extraction(old_fid)
    new_meta, new = load_extraction(new_fid)
    for fid, meta in [(old_fid, old_meta), (new_fid, new_meta)]:
        if meta['status'] in ('missing', 'failed') or meta['section_chars'] < config.MIN_SECTION_CHARS:
            raise ValueError(f'{fid}: incomplete or failed extraction; repair the source before comparing.')
    result = compare_paragraphs(old, new, old_id=old_fid, new_id=new_fid, **kwargs)
    result["old_filing"], result["new_filing"] = filing_meta(old_fid), filing_meta(new_fid)
    result['extractions'] = {'old': old_meta, 'new': new_meta}
    return result
