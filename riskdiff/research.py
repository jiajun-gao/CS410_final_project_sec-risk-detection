"""Disclosure research operations shared by the HTTP API and the agent's tools."""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from . import changes, config, edgar_live, extract, ingest, pipeline


def company_from(filing):
    return {"cik": filing["cik"], "ticker": filing["ticker"], "name": filing["company"]}


class Research:
    def __init__(self, repo):
        self.repo = repo

    def resolve_company(self, query: str):
        known = self.repo.resolve_stored(query)
        if known:
            return {**known, "metadata_source": self.repo.backend}
        return edgar_live.resolve_company(query)

    def store_document(self, company, filing, raw):
        section = extract.extract_risk_factors(extract.html_to_blocks(raw))
        meta, paragraphs = pipeline.prepare_section(filing["filing_id"], section)
        updated = {**filing, "raw_sha256": hashlib.sha256(raw).hexdigest(),
                   "retrieved_at": datetime.now(timezone.utc).isoformat()}
        if not paragraphs or meta["status"] == "failed":
            previous = self.repo.filing(filing["filing_id"])
            if previous and previous["n_paragraphs"]:
                raise edgar_live.EdgarError(
                    f"Refresh could not extract Item 1A from {filing['filing_id']}. "
                    "The previous extraction is still available. " + " ".join(meta["warnings"]))
        self.repo.save_filing(company, updated, meta, paragraphs)

    def import_bundled(self, filing):
        fid = filing["filing_id"]
        if self.repo.filing(fid):
            return
        manifest = next((r for r in ingest.load_manifest().get("filings", [])
                         if r["filing_id"] == fid), {})
        meta, paragraphs = pipeline.load_extraction(fid)
        self.repo.save_filing(company_from(filing), {**manifest, **filing}, meta, paragraphs)

    def fetch_company_10k_filings(self, ticker: str, count: int = 2):
        company = self.resolve_company(ticker)
        # Issuers may have several traded share classes but only one 10-K per accession.
        issuer = self.repo.resolve_stored(company["cik"]) or company
        warnings = []
        try:
            records = edgar_live.list_filings(company, count=count)
        except edgar_live.EdgarError as exc:
            records = self.repo.filings(issuer["ticker"])[:count]
            if not records:
                raise
            warnings.append(f"EDGAR could not confirm the latest filings. Showing stored filings. {exc}")
        bundled = {r["accession_number"]: r for r in ingest.filing_records()}
        filings = []
        for rec in records:
            fid = rec["filing_id"]
            stored = self.repo.filing(fid)
            source = self.repo.backend
            if not stored:
                local = bundled.get(rec["accession_number"])
                if local and (config.RAW_DIR / f"{fid}.htm").is_file():
                    self.import_bundled(local)
                    source = "bundled SEC filing"
                else:
                    self.store_document(issuer, rec, edgar_live.download_filing(rec))
                    source = "live EDGAR"
                stored = self.repo.filing(fid)
            filings.append({**stored, "document_source": source,
                            "metadata_source": rec.get("metadata_source", self.repo.backend)})
        return {"company": company, "filings": filings, "warnings": warnings}

    def refresh(self, filing):
        raw = edgar_live.download_filing(filing)
        self.store_document(company_from(filing), filing, raw)
        return self.repo.filing(filing["filing_id"])

    def compare(self, old, new, method, threshold, minor_max, escalate_cues):
        if old["cik"] != new["cik"] or old["fiscal_period_end"] >= new["fiscal_period_end"]:
            raise ValueError("Select two filings from one company with distinct periods, oldest first.")
        for filing in (old, new):
            if not filing["n_paragraphs"] or filing["extraction_status"] in ("failed", "missing"):
                raise ValueError(f"No usable Item 1A text in {filing['filing_id']}. "
                                 + " ".join(filing["warnings_json"]))
        old_id, new_id = old["filing_id"], new["filing_id"]
        cached = self.repo.comparison(old_id, new_id, method, threshold, minor_max, escalate_cues)
        if cached is not None:
            return cached, self.repo.backend
        result = pipeline.compare_paragraphs(
            self.repo.extraction(old_id)[1], self.repo.extraction(new_id)[1],
            method=method, threshold=threshold, minor_max=minor_max,
            escalate_cues=escalate_cues, old_id=old_id, new_id=new_id)
        result.update(old_filing=old, new_filing=new)
        self.repo.save_comparison(result)
        return result, "computed"

    def compare_risk_factors(self, ticker, old_filing_id=None, new_filing_id=None,
                             method="embeddings", threshold=None):
        company = self.resolve_company(ticker)
        warnings, sources = [], []
        if not old_filing_id or not new_filing_id:
            fetched = self.fetch_company_10k_filings(company["ticker"], 2)
            filings = fetched["filings"]
            if len(filings) < 2:
                raise ValueError("Two annual 10-K filings are required to compare Item 1A.")
            old_filing_id = old_filing_id or filings[1]["filing_id"]
            new_filing_id = new_filing_id or filings[0]["filing_id"]
            warnings.extend(fetched["warnings"])
            sources = [{k: f[k] for k in ("filing_id", "metadata_source", "document_source")} for f in filings]
        old, new = self.repo.filing(old_filing_id), self.repo.filing(new_filing_id)
        if not old or not new or any(f["cik"] != company["cik"] for f in (old, new)):
            raise ValueError("The selected filings must both belong to the resolved company.")
        if threshold is None:
            threshold = config.DEFAULT_THRESHOLDS[method]
        result, cache = self.compare(old, new, method, threshold, config.MINOR_CHANGE_MAX, True)
        # Keep all three substantive categories represented in the evidence sent to the model.
        selected = []
        for label in (changes.SUBSTANTIVE, changes.ADDITION, changes.DELETION):
            selected.extend([r for r in result["rows"] if r["label"] == label][:3])
        if not selected:
            selected = result["rows"][:3]
        evidence = []
        for row in sorted(selected, key=lambda r: r["rank"]):
            entry = {k: row[k] for k in ("rank", "label", "priority", "reason")}
            for side, filing in (("old", old), ("new", new)):
                p = row[side]
                entry[side] = None if not p else {
                    "paragraph_id": p["id"], "text": p["text"][:1800], "filing_id": filing["filing_id"],
                    "filing_date": filing["filing_date"], "source_url": filing["source_url"]}
            evidence.append(entry)
        for filing in (old, new):
            warnings.extend(f"{filing['filing_id']}: {w}" for w in filing["warnings_json"])
        return {"ticker": company["ticker"], "counts": result["counts"], "params": result["params"],
                "old_filing_id": old_filing_id, "new_filing_id": new_filing_id, "changes": evidence,
                "source": cache, "filing_sources": sources, "warnings": warnings}

    def search_stored_changes(self, ticker, label=None, keyword=None, limit=10):
        company = self.resolve_company(ticker)
        issuer = self.repo.resolve_stored(company["cik"]) or company
        rows = self.repo.search_changes(issuer["ticker"], label, keyword, limit)
        warnings = []
        ids = {row[key] for row in rows for key in ("old_filing_id", "new_filing_id")}
        for fid in sorted(ids):
            warnings.extend(f"{fid}: {w}" for w in self.repo.filing(fid)["warnings_json"])
        return {"changes": rows, "source": self.repo.backend, "warnings": warnings}
