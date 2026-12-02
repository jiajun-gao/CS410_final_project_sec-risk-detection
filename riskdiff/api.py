"""Local HTTP adapter for the React disclosure workspace.

Business rules remain in Research, pipeline, changes, and export. Run from the
repository root: python -m uvicorn riskdiff.api:app --host 127.0.0.1 --port 8000
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
from html.parser import HTMLParser
import json
import logging
import os
from threading import RLock
from typing import Literal
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import SQLAlchemyError

from . import align, changes, config, db, edgar_live, export, ingest, market, pipeline
from .research import Research, company_from

logger = logging.getLogger(__name__)


class ComparisonRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    old_filing_id: str = Field(min_length=1, max_length=100)
    new_filing_id: str = Field(min_length=1, max_length=100)
    method: Literal["embeddings", "tfidf", "literal"] = "tfidf"
    threshold: float | None = Field(default=None, gt=0, le=1, allow_inf_nan=False)
    minor_max: float = Field(default=config.MINOR_CHANGE_MAX, ge=0, le=1, allow_inf_nan=False)
    escalate_cues: bool = True
    accept_uncertain: bool = False
    old_revision: str | None = None
    new_revision: str | None = None


class CompanyRequest(BaseModel):
    query: str = Field(min_length=1, max_length=200)


class FilingSyncRequest(BaseModel):
    ticker: str = Field(min_length=1, max_length=160)
    count: int = Field(default=1, ge=1, le=10)
    refresh: bool = True
    period_start: str | None = None
    period_end: str | None = None


class PassageSearchRequest(BaseModel):
    ticker: str = Field(min_length=1, max_length=160)
    filing_ids: list[str] = Field(min_length=1, max_length=10)
    query: str = Field(min_length=1, max_length=500)
    limit: int = Field(default=8, ge=1, le=20)


class ManualRequest(BaseModel):
    text: str = Field(min_length=config.MIN_SECTION_CHARS, max_length=2_000_000)


class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=8000)


class AgentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=8000)
    history: list[HistoryMessage] = Field(default_factory=list, max_length=8)


class MarketRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tickers: list[str] = Field(min_length=1, max_length=50)
    period: Literal["1d", "1w", "1m", "3m", "6m", "1y", "2y"] = "1y"
    refresh: bool = False


class DiffParts(HTMLParser):
    """Convert the existing escaped redline into text-only React render data."""
    def __init__(self, markup):
        super().__init__(convert_charrefs=True)
        self.changed = False
        self.parts = []
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        self.changed = tag == "span"

    def handle_endtag(self, tag):
        self.changed = False

    def handle_data(self, data):
        self.parts.append({"text": data, "changed": self.changed})


def create_app(repository_factory=db.default_repository):
    @asynccontextmanager
    async def lifespan(application):
        try:
            application.state.repo = repository_factory()
        except (SQLAlchemyError, ValueError, OSError):
            application.state.repo = None
        yield
        if application.state.repo is not None:
            application.state.repo.engine.dispose()

    application = FastAPI(title="Riskdiff Disclosure API", version="0.1.0", lifespan=lifespan)
    lock = RLock()

    @application.middleware("http")
    async def local_origin(request: Request, call_next):
        # This local-only adapter has no authentication. Do not let unrelated
        # websites trigger local downloads, comparisons, or source mutations.
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD", "OPTIONS") and origin:
            parsed = urlparse(origin)
            allowed = {str(request.base_url).rstrip("/"), "http://127.0.0.1:5173", "http://localhost:5173"}
            if origin not in allowed or parsed.scheme not in {"http", "https"}:
                return JSONResponse(status_code=403, content={"detail": "This origin cannot modify the local workspace."})
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @application.exception_handler(SQLAlchemyError)
    async def database_error(request, exc):
        return JSONResponse(status_code=503, content={"detail": "The database is unavailable. Check the local database configuration and restart the API."})

    @application.exception_handler(edgar_live.EdgarError)
    async def edgar_error(request, exc):
        return JSONResponse(status_code=502, content={"detail": str(exc)})

    @application.exception_handler(align.ModelUnavailable)
    async def model_error(request, exc):
        return JSONResponse(status_code=503, content={"detail": "The embedding model is unavailable. Choose TF-IDF or install the configured MiniLM model."})

    @application.exception_handler(ValueError)
    async def invalid_data(request, exc):
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @application.exception_handler(Exception)
    async def unexpected_error(request, exc):
        logger.error("Disclosure API request failed (%s)", type(exc).__name__)
        return JSONResponse(status_code=500, content={"detail": "The request could not be completed. Check the local source files and API service."})

    def repo():
        return application.state.repo

    def bundled():
        return {r["filing_id"]: r for r in ingest.filing_records()}

    def filing(fid):
        stored = repo().filing(fid) if repo() is not None else None
        record = stored or bundled().get(fid)
        if record is None:
            raise HTTPException(404, "Filing not found in this workspace.")
        return record

    def extraction(fid):
        record = filing(fid)
        if "revision" in record and repo() is not None:
            meta, paragraphs = repo().extraction(fid)
            source = repo().backend
        else:
            meta, paragraphs = pipeline.load_extraction(fid)
            source = "bundled filing"
        revision = sha256(json.dumps([meta, paragraphs], sort_keys=True).encode()).hexdigest()
        return {"filing": record, "meta": meta, "paragraphs": paragraphs,
                "source": source, "revision": revision}

    @application.get("/api/health")
    def health():
        return {"status": "ok", "database": repo().backend if repo() is not None else None}

    @application.post("/api/database/reconnect")
    def reconnect():
        with lock:
            try:
                replacement = repository_factory()
            except (SQLAlchemyError, ValueError, OSError):
                raise HTTPException(503, "Could not reconnect. Check the database service and local configuration.") from None
            previous = repo()
            application.state.repo = replacement
            if previous is not None and previous is not replacement:
                previous.engine.dispose()
            return health()

    @application.get("/api/agent/status")
    def agent_status():
        configured = bool(os.getenv("LLM_API_KEY"))
        return {"available": configured and repo() is not None,
                "configured": configured, "database": repo().backend if repo() is not None else None,
                "model": os.getenv("LLM_MODEL", "gpt-6-luna")}

    @application.post("/api/agent/messages")
    def agent_message(payload: AgentRequest):
        if repo() is None:
            raise HTTPException(503, "The research assistant needs a database connection. Reconnect from Data & sources.")
        from .agent import run_agent
        return run_agent(payload.query, repo(), history=[entry.model_dump() for entry in payload.history])

    def document_research():
        if repo() is None:
            raise HTTPException(503, "A database connection is required for full-text filing research.")
        return Research(repo())

    @application.post("/api/research/filings/sync")
    def sync_filings(payload: FilingSyncRequest):
        return document_research().sync_filings(**payload.model_dump())

    @application.post("/api/research/passages/search")
    def search_passages(payload: PassageSearchRequest):
        return document_research().search_filing_passages(**payload.model_dump())

    @application.get("/api/research/filings/{filing_id}/passages/{passage_id}")
    def read_passage(filing_id: str, passage_id: str, ticker: str):
        return document_research().read_filing_passage(ticker, filing_id, passage_id)

    @application.post("/api/market/quotes")
    def market_quotes(payload: MarketRequest):
        symbols = list(dict.fromkeys(market.normalize_ticker(symbol) for symbol in payload.tickers))
        repository = repo()
        def fetch(symbol):
            try:
                return symbol, market.get_stock_price(symbol, payload.period, repo=repository, refresh=payload.refresh), None
            except (market.MarketError, ValueError) as exc:
                return symbol, None, str(exc)
        # The existing market service owns rate-limited caches and per-symbol locks.
        with ThreadPoolExecutor(max_workers=min(4, len(symbols))) as pool:
            results = list(pool.map(fetch, symbols))
        quotes = [quote for _, quote, _ in results if quote is not None]
        errors = [{"ticker": symbol, "message": error} for symbol, _, error in results if error]
        filings, warnings = {}, []
        if repository is not None:
            try:
                filings = {symbol: repository.filings(symbol) for symbol in symbols}
            except SQLAlchemyError:
                warnings.append("Stored filing dates are unavailable. Quotes are still shown.")
        else:
            warnings.append("Database offline. Market quotes can be viewed, but snapshots are not saved.")
        return {"quotes": quotes, "errors": errors, "filings": filings, "warnings": warnings}

    @application.get("/api/data/status")
    def data_status():
        if repo() is None:
            return {"database": None, "counts": {}, "companies": [], "filings": []}
        companies = repo().companies()
        return {"database": repo().backend, "counts": repo().counts(), "companies": companies,
                "filings": [filing for company in companies for filing in repo().filings(company["ticker"])]}

    @application.post("/api/filings/{fid}/refresh")
    def refresh_filing(fid: str):
        if repo() is None:
            raise HTTPException(503, "Refreshing a filing requires a database connection.")
        with lock:
            record = repo().filing(fid)
            if record is None:
                raise HTTPException(404, "This filing has not been stored in the database.")
            Research(repo()).refresh(record)
            return extraction(fid)

    @application.get("/api/catalog")
    def catalog():
        records = bundled()
        warnings = []
        backend = None
        if repo() is not None:
            try:
                for company in repo().companies():
                    records.update({r["filing_id"]: r for r in repo().filings(company["ticker"])})
                backend = repo().backend
            except SQLAlchemyError:
                warnings.append("The database could not be read. Bundled filings are shown; restart the API after reconnecting.")
        else:
            warnings.append("Database offline. Bundled comparisons are available; adding companies requires a database.")
        companies = {}
        for rec in sorted(records.values(), key=lambda r: (r["ticker"], r["fiscal_period_end"])):
            entry = companies.setdefault(rec["ticker"], {"ticker": rec["ticker"], "name": rec["company"],
                                                       "cik": rec["cik"], "filings": []})
            entry["filings"].append(rec)
        return {"companies": list(companies.values()), "database": backend, "warnings": warnings,
                "defaults": {"thresholds": config.DEFAULT_THRESHOLDS, "minor_max": config.MINOR_CHANGE_MAX}}

    @application.get("/api/filings/{fid}/extraction")
    def get_extraction(fid: str):
        with lock:
            return extraction(fid)

    @application.post("/api/companies/fetch")
    def fetch_company(payload: CompanyRequest):
        if repo() is None:
            raise HTTPException(503, "Adding a company requires a connected database. Configure SQLite or MySQL and restart the API.")
        if not payload.query.strip():
            raise HTTPException(422, "Enter a company name, ticker, or CIK.")
        with lock:
            return Research(repo()).fetch_company_10k_filings(payload.query.strip(), 2)

    @application.put("/api/filings/{fid}/extraction")
    def save_manual(fid: str, payload: ManualRequest):
        with lock:
            record = filing(fid)
            if len(payload.text.strip()) < config.MIN_SECTION_CHARS:
                raise HTTPException(422, "The replacement must contain the complete Risk Factors section (at least 15,000 characters).")
            if fid in bundled():
                pipeline.save_manual_text(fid, payload.text)
            if repo() is not None and "revision" in record:
                meta, paragraphs = pipeline.prepare_section(fid, pipeline.manual_section(payload.text))
                repo().save_filing(company_from(record), record, meta, paragraphs)
            return extraction(fid)

    @application.post("/api/filings/{fid}/restore")
    def restore_extraction(fid: str):
        with lock:
            record = filing(fid)
            if fid in bundled():
                pipeline.clear_manual_text(fid)
                if repo() is not None and "revision" in record:
                    meta, paragraphs = pipeline.load_extraction(fid)
                    repo().save_filing(company_from(record), record, meta, paragraphs)
            elif repo() is not None:
                Research(repo()).refresh(record)
            return extraction(fid)

    @application.post("/api/comparisons")
    def compare(payload: ComparisonRequest):
        with lock:
            old, new = filing(payload.old_filing_id), filing(payload.new_filing_id)
            if old["cik"] != new["cik"] or old["fiscal_period_end"] >= new["fiscal_period_end"]:
                raise HTTPException(422, "Choose two filings from the same company, with the earlier period first.")
            earlier, later = extraction(old["filing_id"]), extraction(new["filing_id"])
            for actual, expected in [(earlier, payload.old_revision), (later, payload.new_revision)]:
                if expected and actual["revision"] != expected:
                    raise HTTPException(409, "The source text has changed. Reload the source diagnostics before comparing.")
                if actual["meta"]["status"] in {"missing", "failed"} or not actual["paragraphs"]:
                    raise HTTPException(422, "A filing has no usable Risk Factors text. Repair its extraction before comparing.")
                if actual["meta"]["status"] == "uncertain" and not payload.accept_uncertain:
                    raise HTTPException(409, "Review the uncertain source extraction and acknowledge it before comparing.")
            threshold = payload.threshold if payload.threshold is not None else config.DEFAULT_THRESHOLDS[payload.method]
            if payload.method == "literal":
                threshold = 1.0
            if repo() is None:
                result = pipeline.compare_filings(old["filing_id"], new["filing_id"], method=payload.method,
                                                 threshold=threshold, minor_max=payload.minor_max,
                                                 escalate_cues=payload.escalate_cues)
                source = "computed from bundled filings"
            else:
                research = Research(repo())
                for record in (old, new):
                    if record["filing_id"] in bundled():
                        research.import_bundled(record)
                result, source = research.compare(repo().filing(old["filing_id"]), repo().filing(new["filing_id"]),
                                                  payload.method, threshold, payload.minor_max, payload.escalate_cues)
            result = {**result, "extractions": {"old": earlier["meta"], "new": later["meta"]}}
            exports = {"csv": export.results_csv(result), "json": export.results_json(result)}
            rows = []
            for row in result["rows"]:
                old_text, new_text = (row["old"] or {}).get("text", ""), (row["new"] or {}).get("text", "")
                old_html, new_html = changes.diff_html(old_text, new_text)
                rows.append({**row, "diff": {"old": DiffParts(old_html).parts, "new": DiffParts(new_html).parts}})
            return {"result": {**result, "rows": rows}, "source": source, "exports": exports,
                    "generated_at": datetime.now(timezone.utc).isoformat()}

    # The API can serve the built frontend without a second server. Vite proxies
    # /api in development; no broad cross-origin access is needed in either mode.
    dist = config.ROOT / "frontend" / "dist"
    if (dist / "assets").is_dir():
        application.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @application.get("/favicon.svg", include_in_schema=False)
    def favicon():
        return FileResponse(config.ROOT / "frontend" / "public" / "favicon.svg")

    @application.get("/", include_in_schema=False)
    def index():
        if not (dist / "index.html").is_file():
            raise HTTPException(404, "Build the React frontend with npm run build, or use the Vite development server.")
        return FileResponse(dist / "index.html")

    return application


app = create_app()
