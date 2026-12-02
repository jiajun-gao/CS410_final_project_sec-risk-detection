"""Transactional filing, comparison and quote storage for MySQL 8 and SQLite."""
from __future__ import annotations

import hashlib
import json
import os
from contextlib import contextmanager, nullcontext
from datetime import date, datetime, timezone
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.dialects import mysql, sqlite
from sqlalchemy.engine import Engine, URL

from . import config
from .enrichment import enrich

schema = sa.MetaData()
# Long paragraphs and original tool traces must survive a MySQL round-trip.
long_text = sa.Text().with_variant(mysql.LONGTEXT(), "mysql")
real = sa.Float().with_variant(mysql.DOUBLE(asdecimal=False), "mysql")
options = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"}
C = sa.Column
companies = sa.Table(
    "companies", schema, C("cik", sa.String(10), primary_key=True),
    C("ticker", sa.String(32), nullable=False, index=True),
    C("name", sa.String(300), nullable=False), C("updated_at", sa.DateTime, nullable=False),
    **options,
)
filings = sa.Table(
    "filings", schema, C("filing_id", sa.String(96), primary_key=True),
    C("cik", sa.String(10), sa.ForeignKey("companies.cik"), nullable=False),
    C("form", sa.String(16), nullable=False), C("fiscal_year", sa.String(16), nullable=False),
    C("fiscal_period_end", sa.Date, nullable=False), C("filing_date", sa.Date, nullable=False),
    C("accession_number", sa.String(24), nullable=False, unique=True),
    C("source_url", sa.Text, nullable=False), C("index_url", sa.Text, nullable=False),
    C("raw_sha256", sa.String(64)), C("extraction_status", sa.String(32), nullable=False),
    C("extraction_method", sa.String(64), nullable=False), C("section_chars", sa.Integer, nullable=False),
    C("n_paragraphs", sa.Integer, nullable=False), C("warnings_json", sa.JSON, nullable=False),
    C("details_json", sa.JSON, nullable=False), C("revision", sa.String(64), nullable=False),
    C("retrieved_at", sa.DateTime, nullable=False),
    sa.Index("ix_filings_cik_date", "cik", "filing_date"), **options,
)
paragraph_table = sa.Table(
    "paragraphs", schema, C("id", sa.String(120), primary_key=True),
    C("filing_id", sa.String(96), sa.ForeignKey("filings.filing_id", ondelete="CASCADE"), nullable=False),
    C("para_order", sa.Integer, nullable=False), C("kind", sa.String(16), nullable=False),
    C("section_name", long_text, nullable=False), C("heading", long_text, nullable=False),
    C("text", long_text, nullable=False), C("norm_text", long_text, nullable=False),
    C("content_hash", sa.String(64), nullable=False), C("n_words", sa.Integer, nullable=False),
    sa.UniqueConstraint("filing_id", "para_order"), **options,
)
filing_documents = sa.Table(
    "filing_documents", schema,
    C("filing_id", sa.String(96), sa.ForeignKey("filings.filing_id", ondelete="CASCADE"), primary_key=True),
    C("raw_gzip", sa.LargeBinary().with_variant(mysql.LONGBLOB(), "mysql"), nullable=False),
    C("raw_sha256", sa.String(64), nullable=False), C("index_version", sa.Integer, nullable=False),
    C("passage_count", sa.Integer, nullable=False), **options,
)
filing_passages = sa.Table(
    "filing_passages", schema,
    C("filing_id", sa.String(96), sa.ForeignKey("filing_documents.filing_id", ondelete="CASCADE"), primary_key=True),
    C("passage_id", sa.String(120), primary_key=True), C("position", sa.Integer, nullable=False),
    C("section", sa.String(255), nullable=False), C("text", long_text, nullable=False),
    sa.UniqueConstraint("filing_id", "position"), **options,
)
comparisons = sa.Table(
    "comparisons", schema, C("comparison_id", sa.String(64), primary_key=True),
    C("old_filing_id", sa.String(96), sa.ForeignKey("filings.filing_id", ondelete="CASCADE"), nullable=False),
    C("new_filing_id", sa.String(96), sa.ForeignKey("filings.filing_id", ondelete="CASCADE"), nullable=False),
    C("method", sa.String(32), nullable=False), C("threshold", real, nullable=False),
    C("minor_max", real, nullable=False), C("escalate_cues", sa.Boolean, nullable=False),
    C("counts_json", sa.JSON, nullable=False), C("settings_json", sa.JSON, nullable=False),
    C("created_at", sa.DateTime, nullable=False), **options,
)
change_rows = sa.Table(
    "change_rows", schema, C("id", sa.Integer, primary_key=True),
    C("comparison_id", sa.String(64), sa.ForeignKey("comparisons.comparison_id", ondelete="CASCADE"), nullable=False),
    C("rank_num", sa.Integer, nullable=False), C("label", sa.String(64), nullable=False),
    C("priority", real, nullable=False), C("similarity", real), C("change_ratio", real),
    C("number_cue", sa.Text, nullable=False), C("negation_cue", sa.Text, nullable=False),
    C("ambiguous", sa.Boolean, nullable=False), C("reason", long_text, nullable=False),
    C("old_paragraph_id", sa.String(120), sa.ForeignKey("paragraphs.id")),
    C("new_paragraph_id", sa.String(120), sa.ForeignKey("paragraphs.id")),
    C("nearest_id", sa.String(120)), C("nearest_similarity", real),
    sa.UniqueConstraint("comparison_id", "rank_num"), **options,
)
stock_snapshots = sa.Table(
    "stock_snapshots", schema, C("id", sa.Integer, primary_key=True),
    C("ticker", sa.String(32), nullable=False), C("price", real, nullable=False),
    C("change_abs", real), C("change_pct", real), C("volume", sa.BigInteger),
    C("market_cap", sa.BigInteger), C("currency", sa.String(16)),
    C("as_of_utc", sa.DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql"), nullable=False),
    sa.UniqueConstraint("ticker", "as_of_utc"), **options,
)
agent_logs = sa.Table(
    "agent_logs", schema, C("id", sa.Integer, primary_key=True),
    C("user_query", long_text, nullable=False), C("tools_called_json", sa.JSON, nullable=False),
    C("response_text", long_text, nullable=False), C("created_at", sa.DateTime, nullable=False), **options,
)


def _utc(value=None):
    if value is None:
        value = datetime.now(timezone.utc)
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo:
        value = value.astimezone(timezone.utc)
    return value.replace(tzinfo=None)


def _iso(value):
    return value.replace(tzinfo=timezone.utc).isoformat()


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _comparison_id(old_id, new_id, method, threshold, minor_max, escalate_cues):
    return _digest([old_id, new_id, method, float(threshold), float(minor_max), bool(escalate_cues),
                    config.AMBIGUITY_MARGIN, config.UNCERTAIN_BAND,
                    config.EMBEDDING_MODEL if method == "embeddings" else None])


_pnames = {"para_order": "order", "section_name": "section", "norm_text": "norm", "content_hash": "hash"}
_core_diag = {"status", "method", "warnings", "section_chars", "n_paragraphs"}


def _paragraphs(conn, fid):
    stmt = sa.select(paragraph_table).where(paragraph_table.c.filing_id == fid).order_by(paragraph_table.c.para_order)
    return [{_pnames.get(k, k): v for k, v in r.items()} for r in conn.execute(stmt).mappings()]


_filing_select = sa.select(filings, companies.c.ticker, companies.c.name.label("company")).join(companies)


def _filing(row):
    if row is None:
        return None
    item = dict(row)
    item.pop("details_json")
    for k in ("filing_date", "fiscal_period_end"):
        item[k] = item[k].isoformat()
    item["retrieved_at"] = _iso(item["retrieved_at"])
    return item


def _issuer_key(value):
    """Use the SEC identity for a numeric CIK; symbols can be shared over time."""
    query = str(value).strip()
    if query.isascii() and query.isdigit():
        return companies.c.cik == query.zfill(10)
    return companies.c.ticker == query.upper()


def _upsert(conn, table, values, keys):
    """Native upsert, with conflict keys composed exclusively from schema columns."""
    if conn.dialect.name == "sqlite":
        stmt = sqlite.insert(table).values(values)
        updates = {k: stmt.excluded[k] for k in values if k not in keys}
        stmt = stmt.on_conflict_do_update(index_elements=keys, set_=updates)
    else:
        stmt = mysql.insert(table).values(values)
        stmt = stmt.on_duplicate_key_update(**{k: stmt.inserted[k] for k in values if k not in keys})
    conn.execute(stmt)


class Repository:
    def __init__(self, engine: Engine):
        self.engine = engine
        self.backend = engine.dialect.name
        if self.backend not in {"mysql", "sqlite"}:
            raise ValueError("Configure a MySQL or SQLite database.")
        if self.backend == "sqlite":
            # Also applies to an engine whose first connection was opened by its caller.
            sa.event.listen(engine, "checkout", self._enable_foreign_keys)
        schema.create_all(engine)

    @staticmethod
    def _enable_foreign_keys(dbapi_connection, *_):
        dbapi_connection.execute("PRAGMA foreign_keys=ON").close()

    @contextmanager
    def _transaction(self, *, write=False):
        with self.engine.begin() as conn:
            # sqlite3's legacy transaction mode does not start a transaction for
            # SELECT. Explicit snapshots keep filings and paragraphs consistent.
            if self.backend == "sqlite" and not conn.connection.driver_connection.in_transaction:
                conn.exec_driver_sql("BEGIN IMMEDIATE" if write else "BEGIN")
            yield conn

    def companies(self):
        with self.engine.connect() as conn:
            stmt = sa.select(companies.c.cik, companies.c.ticker, companies.c.name).order_by(companies.c.ticker)
            return [dict(r) for r in conn.execute(stmt).mappings()]

    def resolve_stored(self, query):
        q = str(query).strip()
        condition = _issuer_key(q)
        if not (q.isascii() and q.isdigit()):
            condition = sa.or_(condition, sa.func.lower(companies.c.name) == q.lower())
        stmt = sa.select(companies.c.cik, companies.c.ticker, companies.c.name).where(condition)
        with self.engine.connect() as conn:
            matches = conn.execute(stmt.order_by(companies.c.cik).limit(5)).mappings().all()
        if len(matches) > 1:
            choices = ", ".join(f"{r['name']} ({r['cik']})" for r in matches)
            raise ValueError(f"Several stored issuers matched {q!r}. Specify a CIK: {choices}.")
        return dict(matches[0]) if matches else None

    def filings(self, ticker):
        stmt = _filing_select.where(_issuer_key(ticker)).order_by(
            filings.c.filing_date.desc(), filings.c.accession_number.desc())
        with self.engine.connect() as conn:
            return [_filing(r) for r in conn.execute(stmt).mappings()]

    def filing(self, fid):
        with self.engine.connect() as conn:
            return _filing(conn.execute(_filing_select.where(filings.c.filing_id == fid)).mappings().first())

    def extraction(self, fid):
        with self._transaction() as conn:
            rec = conn.execute(sa.select(filings).where(filings.c.filing_id == fid)).mappings().first()
            if rec is None:
                raise KeyError(fid)
            meta = dict(rec["details_json"], filing_id=fid, status=rec["extraction_status"],
                        method=rec["extraction_method"], warnings=rec["warnings_json"],
                        section_chars=rec["section_chars"], n_paragraphs=rec["n_paragraphs"])
            return meta, _paragraphs(conn, fid)

    def save_filing(self, company, filing, meta, paragraphs, *, connection=None):
        fid = filing["filing_id"]
        cik = str(company["cik"]).zfill(10)
        rows = [{c.name: p[_pnames.get(c.name, c.name)] for c in paragraph_table.columns}
                for p in paragraphs]
        if any(row["filing_id"] != fid for row in rows):
            raise ValueError("Paragraph belongs to a different filing.")
        revision = _digest(rows)
        values = {k: filing[k] for k in ("filing_id", "form", "fiscal_year", "accession_number",
                                          "source_url", "index_url")}
        values.update(cik=cik, revision=revision, raw_sha256=filing.get("raw_sha256"),
                      fiscal_period_end=date.fromisoformat(str(filing["fiscal_period_end"])),
                      filing_date=date.fromisoformat(str(filing["filing_date"])),
                      retrieved_at=_utc(filing.get("retrieved_at")), extraction_status=meta["status"],
                      extraction_method=meta["method"], section_chars=meta["section_chars"],
                      n_paragraphs=len(rows), warnings_json=meta.get("warnings", []),
                      details_json={k: v for k, v in meta.items() if k not in _core_diag and k != "filing_id"})
        with (nullcontext(connection) if connection is not None else self._transaction(write=True)) as conn:
            # The company upsert locks its row, serializing imports for the same issuer.
            _upsert(conn, companies, dict(cik=cik, ticker=company["ticker"].upper(),
                                          name=company["name"], updated_at=_utc()), ["cik"])
            previous = conn.execute(sa.select(filings.c.filing_id, filings.c.cik, filings.c.accession_number,
                                              filings.c.revision).where(sa.or_(
                filings.c.filing_id == fid, filings.c.accession_number == values["accession_number"]
            )).with_for_update()).mappings().all()
            if any((r["filing_id"], r["cik"], r["accession_number"]) != (fid, cik, values["accession_number"])
                   for r in previous):
                raise ValueError("This accession is already registered under a different filing identity.")
            _upsert(conn, filings, values, ["filing_id"])
            if not previous or previous[0]["revision"] != revision:
                conn.execute(comparisons.delete().where(sa.or_(comparisons.c.old_filing_id == fid,
                                                               comparisons.c.new_filing_id == fid)))
                conn.execute(paragraph_table.delete().where(paragraph_table.c.filing_id == fid))
                if rows:
                    conn.execute(paragraph_table.insert(), rows)

    def comparison(self, old_id, new_id, method, threshold, minor_max, escalate_cues):
        cid = _comparison_id(old_id, new_id, method, threshold, minor_max, escalate_cues)
        with self._transaction() as conn:
            summary = conn.execute(sa.select(comparisons).where(comparisons.c.comparison_id == cid)).mappings().first()
            if summary is None:
                return None
            filing_data = {fid: _filing(conn.execute(_filing_select.where(
                filings.c.filing_id == fid)).mappings().one()) for fid in (old_id, new_id)}
            passages = {p["id"]: p for fid in (old_id, new_id) for p in _paragraphs(conn, fid)}
            stmt = sa.select(change_rows).where(change_rows.c.comparison_id == cid).order_by(change_rows.c.rank_num)
            rows = []
            for r in conn.execute(stmt).mappings():
                row = {k: r[k] for k in ("label", "priority", "similarity", "change_ratio", "number_cue",
                                         "negation_cue", "ambiguous", "reason")}
                row.update(rank=r["rank_num"], old=passages.get(r["old_paragraph_id"]),
                           new=passages.get(r["new_paragraph_id"]))
                if r["nearest_similarity"] is not None:
                    row.update(nearest_similarity=r["nearest_similarity"], nearest_id=r["nearest_id"])
                # Categories and summaries are deterministic functions of the passage text,
                # so they are recomputed rather than stored.
                row.update(enrich(row))
                rows.append(row)
            params = {k: summary[k] for k in ("method", "threshold", "minor_max", "escalate_cues")}
            params.update(summary["settings_json"])
            return dict(comparison_id=cid, old_filing=filing_data[old_id], new_filing=filing_data[new_id],
                        params=params, counts=summary["counts_json"], rows=rows)

    def save_comparison(self, result):
        old, new = result["old_filing"], result["new_filing"]
        old_id, new_id = old["filing_id"], new["filing_id"]
        keys = ("method", "threshold", "minor_max", "escalate_cues")
        params = {k: result["params"][k] for k in keys}
        cid = _comparison_id(old_id, new_id, **params)
        with self._transaction(write=True) as conn:
            versions = dict(conn.execute(sa.select(filings.c.filing_id, filings.c.revision).where(
                filings.c.filing_id.in_([old_id, new_id])).order_by(filings.c.filing_id).with_for_update()).all())
            for side, filing in (("old", old), ("new", new)):
                fid = filing["filing_id"]
                # A pipeline result built from the original file-based API lacks
                # a revision. All its matched/unmatched rows cover the full input.
                revision = filing.get("revision")
                if revision is None:
                    inputs = sorted((r[side] for r in result["rows"] if r[side]), key=lambda p: p["order"])
                    revision = _digest([{c.name: p[_pnames.get(c.name, c.name)] for c in paragraph_table.columns}
                                        for p in inputs])
                if revision != versions.get(fid):
                    raise ValueError("The filing changed during comparison. Run the comparison again.")
            if conn.scalar(sa.select(comparisons.c.comparison_id).where(comparisons.c.comparison_id == cid)):
                return cid
            conn.execute(comparisons.insert().values(
                comparison_id=cid, old_filing_id=old_id, new_filing_id=new_id, **params,
                counts_json=result["counts"], created_at=_utc(),
                settings_json={k: v for k, v in result["params"].items() if k not in keys}))
            rows = []
            for r in result["rows"]:
                row = {k: r[k] for k in ("label", "priority", "similarity", "change_ratio", "number_cue",
                                          "negation_cue", "ambiguous", "reason")}
                rows.append(dict(row, comparison_id=cid, rank_num=r["rank"],
                                 old_paragraph_id=r["old"]["id"] if r["old"] else None,
                                 new_paragraph_id=r["new"]["id"] if r["new"] else None,
                                 nearest_id=r.get("nearest_id"), nearest_similarity=r.get("nearest_similarity")))
            if rows:
                conn.execute(change_rows.insert(), rows)
        return cid

    def search_changes(self, ticker, label=None, keyword=None, limit=10):
        """Bounded, read-only search of evidence from both sides of saved comparisons."""
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ValueError("Search limit must be between 1 and 100.")
        op, np = paragraph_table.alias("op"), paragraph_table.alias("np")
        of, nf = filings.alias("ofiling"), filings.alias("nfiling")
        rel = (change_rows.join(comparisons).join(of, of.c.filing_id == comparisons.c.old_filing_id)
               .join(nf, nf.c.filing_id == comparisons.c.new_filing_id).join(companies, companies.c.cik == nf.c.cik)
               .outerjoin(op, op.c.id == change_rows.c.old_paragraph_id)
               .outerjoin(np, np.c.id == change_rows.c.new_paragraph_id))
        fields = [change_rows.c.comparison_id, change_rows.c.rank_num.label("rank"), change_rows.c.label,
                  change_rows.c.reason, change_rows.c.priority]
        for side, f, p in (("old", of, op), ("new", nf, np)):
            fields.extend(col.label(side + "_" + key) for key, col in (
                ("paragraph_id", p.c.id), ("text", p.c.text), ("filing_id", f.c.filing_id),
                ("filing_date", f.c.filing_date), ("source_url", f.c.source_url)))
        stmt = sa.select(*fields).select_from(rel).where(_issuer_key(ticker))
        if label:
            stmt = stmt.where(change_rows.c.label == label)
        if keyword:
            stmt = stmt.where(sa.or_(op.c.text.icontains(keyword, autoescape=True),
                                     np.c.text.icontains(keyword, autoescape=True)))
        stmt = stmt.order_by(nf.c.filing_date.desc(), change_rows.c.priority.desc(),
                             change_rows.c.rank_num, change_rows.c.comparison_id).limit(limit)
        with self.engine.connect() as conn:
            hits = []
            for rec in conn.execute(stmt).mappings():
                hit = {key: rec[key] for key in ("comparison_id", "old_filing_id", "new_filing_id",
                                                     "rank", "label", "reason", "priority")}
                for side in ("old", "new"):
                    passage = {key: rec[side + "_" + key] for key in (
                        "paragraph_id", "text", "filing_id", "filing_date", "source_url")}
                    passage["filing_date"] = passage["filing_date"].isoformat()
                    hit[side] = passage if passage["paragraph_id"] else None
                hits.append(hit)
            return hits

    def save_snapshot(self, snapshot):
        fields = {k: snapshot.get(k) for k in ("price", "change_abs", "change_pct", "volume", "market_cap", "currency")}
        fields.update(ticker=snapshot["ticker"].upper(), as_of_utc=_utc(snapshot["as_of_utc"]))
        with self.engine.begin() as conn:
            _upsert(conn, stock_snapshots, fields, ["ticker", "as_of_utc"])

    def latest_snapshot(self, ticker):
        stmt = sa.select(stock_snapshots).where(stock_snapshots.c.ticker == ticker.upper()).order_by(
            stock_snapshots.c.as_of_utc.desc()).limit(1)
        with self.engine.connect() as conn:
            row = conn.execute(stmt).mappings().first()
            return dict(row, as_of_utc=_iso(row["as_of_utc"])) if row else None

    def log_agent(self, query, trace, response):
        with self.engine.begin() as conn:
            conn.execute(agent_logs.insert().values(user_query=query, tools_called_json=trace,
                                                   response_text=response, created_at=_utc()))

    def counts(self):
        with self._transaction() as conn:
            return {t.name: conn.scalar(sa.select(sa.func.count()).select_from(t)) for t in schema.tables.values()}


def default_repository():
    from dotenv import load_dotenv

    load_dotenv(config.ROOT / ".env")
    url = os.environ.get("RISKDIFF_DATABASE_URL") or URL.create(
        "mysql+pymysql", username=os.environ.get("MYSQL_USER", "riskdiff"),
        password=os.environ.get("MYSQL_PASSWORD", ""), host=os.environ.get("MYSQL_HOST", "localhost"),
        port=int(os.environ.get("MYSQL_PORT", "3306")), database=os.environ.get("MYSQL_DATABASE", "riskdiff"),
        query={"charset": "utf8mb4"})
    url = sa.engine.make_url(url)
    backend = url.get_backend_name()
    if backend == "sqlite" and url.database and url.database != ":memory:" and not url.query.get("uri"):
        Path(url.database).parent.mkdir(parents=True, exist_ok=True)
    connect_args = {"connect_timeout": 5} if backend == "mysql" else {}
    engine = sa.create_engine(url, pool_pre_ping=True, connect_args=connect_args, hide_parameters=True)
    try:
        return Repository(engine)
    except Exception:
        engine.dispose()
        raise
