"""Disclosure research operations shared by the HTTP API and the agent's tools."""
from __future__ import annotations

import hashlib
from threading import Lock
from datetime import datetime, timezone

from . import changes, config, documents, edgar_live, extract, ingest, pipeline


# Coalesce overlapping downloads in the local API process. SQL constraints and
# transactions also protect the archive when separate processes import a filing.
_filing_locks = tuple(Lock() for _ in range(32))


def company_from(filing):
    return {"cik": filing["cik"], "ticker": filing["ticker"], "name": filing["company"]}


class Research:
    def __init__(self, repo):
        self.repo = repo

    def resolve_company(self, query: str):
        query = query.strip()
        if query.isascii() and query.isdigit():
            known = self.repo.resolve_stored(query)
            if known:
                return {**known, "metadata_source": self.repo.backend}
        try:
            return edgar_live.resolve_company(query)
        except edgar_live.CompanyMatchError:
            # An old symbol or company name may now identify a different issuer.
            # Let EDGAR's definitive miss or ambiguity reach the caller.
            raise
        except edgar_live.EdgarError:
            known = self.repo.resolve_stored(query)
            if known:
                return {**known, "metadata_source": self.repo.backend}
            for ticker, entry in config.COMPANIES.items():
                if query.strip().casefold() in {ticker.casefold(), entry["name"].casefold(), entry["cik"]}:
                    return {**entry, "ticker": ticker, "metadata_source": "bundled SEC filing"}
            raise

    def store_document(self, company, filing, raw):
        blocks = extract.html_to_blocks(raw)
        section = extract.extract_risk_factors(blocks)
        meta, paragraphs = pipeline.prepare_section(filing["filing_id"], section)
        updated = {**filing, "raw_sha256": hashlib.sha256(raw).hexdigest(),
                   "retrieved_at": datetime.now(timezone.utc).isoformat()}
        if not paragraphs or meta["status"] == "failed":
            previous = self.repo.filing(filing["filing_id"])
            if previous and previous["n_paragraphs"]:
                raise edgar_live.EdgarError(
                    f"Refresh could not extract Item 1A from {filing['filing_id']}. "
                    "The previous extraction is still available. " + " ".join(meta["warnings"]))
        with self.repo._transaction(write=True) as conn:
            self.repo.save_filing(company, updated, meta, paragraphs, connection=conn)
            documents.archive_document(self.repo, updated, raw, blocks=blocks, connection=conn)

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
            records = self.repo.filings(issuer["cik"])[:count]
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

    def sync_filings(self, ticker, count=1, refresh=True, period_start=None, period_end=None):
        """Check the requested filing window and ensure each primary document is searchable."""
        if type(count) is not int or not 1 <= count <= 10:
            raise ValueError("Request between 1 and 10 annual filings.")
        edgar_live.validate_period(period_start, period_end)
        company = self.resolve_company(ticker)
        issuer = self.repo.resolve_stored(company["cik"]) or company
        bundled = {r["accession_number"]: r for r in ingest.filing_records() if r["cik"] == company["cik"]}
        warnings, checked_at = [], None
        try:
            records = edgar_live.list_filings(company, count, refresh, period_start=period_start, period_end=period_end)
            if refresh:
                checked_at = datetime.now(timezone.utc).isoformat()
        except edgar_live.EdgarError as exc:
            local = {**bundled, **{r["accession_number"]: r for r in self.repo.filings(issuer["cik"])}}
            if not local:
                raise
            records = sorted((r for r in local.values() if r["form"] == "10-K" and
                              edgar_live.in_period(r, period_start, period_end)),
                             key=lambda r: (r["filing_date"], r["accession_number"]), reverse=True)[:count]
            warnings.append(f"EDGAR could not verify the requested period. Showing locally available filings. {exc}")

        filings = []
        for rec in records:
            fid = rec["filing_id"]
            try:
                with _filing_locks[hash(fid) % len(_filing_locks)]:
                    source, status = self._ensure_archive(issuer, rec, bundled.get(rec["accession_number"]))
                if status != "indexed":
                    warnings.append(f"{fid} has no searchable passages.")
            except (edgar_live.EdgarError, ValueError, OSError) as exc:
                source, status = "unavailable", "unavailable"
                warnings.append(f"{fid}: {exc}")
            filing = self.repo.filing(fid) or rec
            filings.append({**filing, "document_status": status, "document_source": source,
                            "metadata_source": rec.get("metadata_source", "local filing inventory"),
                            "warnings_json": filing.get("warnings_json", [])})
        if not records:
            warnings.append("No original 10-K was found in the requested fiscal period range.")
        return {"company": company, "filings": filings, "edgar_checked_at": checked_at, "warnings": warnings}

    def _ensure_archive(self, issuer, rec, bundled):
        fid = rec["filing_id"]
        status = documents.document_status(self.repo, fid, upgrade=True)
        if status != "unavailable":
            return self.repo.backend, status
        stored = self.repo.filing(fid)
        if bundled and (path := config.RAW_DIR / f"{bundled['filing_id']}.htm").is_file():
            raw, source = path.read_bytes(), "bundled SEC filing"
            if not stored:
                self.import_bundled(bundled)
                stored = self.repo.filing(fid)
        else:
            raw, source = edgar_live.download_filing(rec), "live EDGAR"
        if stored:
            # Backfill without replacing any manually reviewed Item 1A extraction.
            documents.archive_document(self.repo, stored, raw)
        else:
            self.store_document(issuer, rec, raw)
        return source, documents.document_status(self.repo, fid)

    def _company_for_stored_filings(self, query):
        # Historical symbols and names may no longer exist in EDGAR's live directory.
        return self.repo.resolve_stored(query) or self.resolve_company(query)

    def _check_research_filings(self, ticker, filing_ids):
        if not isinstance(filing_ids, list) or not 1 <= len(filing_ids) <= 10:
            raise ValueError("Select between 1 and 10 synchronized filings.")
        # A citation identifies a specific stored filing. Local lookups and
        # index upgrades should also work while EDGAR is unavailable.
        company = self._company_for_stored_filings(ticker)
        for fid in filing_ids:
            filing = self.repo.filing(fid)
            if not filing or filing["cik"] != company["cik"]:
                raise ValueError("Each selected filing must belong to the requested company.")
            if documents.document_status(self.repo, fid, upgrade=True) != "indexed":
                raise ValueError(f"Synchronize the full text of {fid} before reading it.")

    def search_filing_passages(self, ticker, query, filing_ids, limit=8):
        self._check_research_filings(ticker, filing_ids)
        passages = documents.search_passages(self.repo, filing_ids, query, limit)
        return {"passages": passages, "source": self.repo.backend,
                "warnings": [] if passages else ["No matching passages were found."]}

    def read_filing_passage(self, ticker, filing_id, passage_id):
        self._check_research_filings(ticker, [filing_id])
        passage = documents.read_passage(self.repo, filing_id, passage_id)
        return {"passages": [passage], "source": self.repo.backend, "warnings": []}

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
        warnings, sources = [], []
        if not old_filing_id or not new_filing_id:
            fetched = self.fetch_company_10k_filings(ticker, 2)
            company = fetched["company"]
            filings = fetched["filings"]
            if len(filings) < 2:
                raise ValueError("Two annual 10-K filings are required to compare Item 1A.")
            old_filing_id = old_filing_id or filings[1]["filing_id"]
            new_filing_id = new_filing_id or filings[0]["filing_id"]
            warnings.extend(fetched["warnings"])
            sources = [{k: f[k] for k in ("filing_id", "metadata_source", "document_source")} for f in filings]
        else:
            company = self._company_for_stored_filings(ticker)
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
        company = self._company_for_stored_filings(ticker)
        rows = self.repo.search_changes(company["cik"], label, keyword, limit)
        warnings = []
        ids = {row[key] for row in rows for key in ("old_filing_id", "new_filing_id")}
        for fid in sorted(ids):
            warnings.extend(f"{fid}: {w}" for w in self.repo.filing(fid)["warnings_json"])
        return {"changes": rows, "source": self.repo.backend, "warnings": warnings}
