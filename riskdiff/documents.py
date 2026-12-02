"""Archive SEC primary documents and retrieve citable passages from selected filings."""
from __future__ import annotations

import gzip
import hashlib
import math
import re
from collections import Counter
from contextlib import nullcontext

import sqlalchemy as sa

from . import db, extract


INDEX_VERSION = 2
PASSAGE_CHARS = 1450
_ITEM = re.compile(r"^(?:part\s+(?:iii|ii|iv|i)\b[\s.:—–-]*)?item\s*(\d{1,2}\s*[a-c]?)\b[\s.:—–-]*(.*)$", re.I)
_TOC_PAGE = re.compile(r"(?:\s+|\.{2,})\d{1,3}(?:\s*[-–—]\s*\d{1,3})?\s*$")
_ANNUAL = {
    "1": "Business", "1A": "Risk Factors", "1B": "Unresolved Staff Comments",
    "1C": "Cybersecurity", "2": "Properties", "3": "Legal Proceedings",
    "4": "Mine Safety Disclosures", "5": "Market for Registrant’s Common Equity",
    "6": "Item 6", "7": "Management’s Discussion and Analysis",
    "7A": "Quantitative and Qualitative Disclosures About Market Risk",
    "8": "Financial Statements and Supplementary Data",
    "9": "Changes in and Disagreements with Accountants",
    "9A": "Controls and Procedures", "9B": "Other Information",
    "9C": "Disclosure Regarding Foreign Jurisdictions That Prevent Inspections",
    "10": "Directors, Executive Officers and Corporate Governance",
    "11": "Executive Compensation", "12": "Security Ownership",
    "13": "Certain Relationships and Related Transactions",
    "14": "Principal Accountant Fees and Services", "15": "Exhibits", "16": "Form 10-K Summary",
}
_WORD = re.compile(r"[^\W_]+", re.UNICODE)
_STOP = set("a about an and are as at be by did does for from how in is it of on or that the their to was were what which with".split())


def _title_key(text):
    return " ".join(_WORD.findall(text.lower().replace("’", "'")))


_TITLE_ITEMS = {_title_key(title): number for number, title in _ANNUAL.items()}
_TITLE_ITEMS.update({
    "management s discussion and analysis of financial condition and results of operations": "7",
    "management discussion and analysis of financial condition and results of operations": "7",
})
# Filers using a cross-reference index may organize the report under their own
# headings. Keep the printed title when no single numbered Item is evident.
_CUSTOM_TITLES = {"our business", "our strategy", "other key information",
                  "financial statements and supplemental details", "forward looking statements",
                  "form 10 k cross reference index", "signatures"}
# Some issuers append a financial section after the numbered Items. Retain the
# printed headings there without assigning the supplemental material an Item.
_FINANCIAL_TITLES = {"financial section", "audited financial statements",
                     "consolidated financial statements", "notes to consolidated financial statements",
                     "management s discussion and analysis",
                     "management s discussion and analysis of financial condition and results of operations"}


def _heading(text, annual):
    """Recognize short Item headings, without treating references in prose as headings."""
    if len(text) > 220:
        return None
    title = text.strip()
    match = _ITEM.match(title)
    if match:
        number = match[1].replace(" ", "").upper()
        tail = match[2].strip(" .:\t—–-")
        if tail and re.match(r"(?:of|in|and|or|is|to|above|below)\b", tail, re.I):
            return None
        if annual and number in _ANNUAL:
            standard = _ANNUAL[number]
            label = "Item " + number
            return label if standard == label else f"{label}. {standard}"
        return f"Item {number}. {tail}" if tail else f"Item {number}"
    if annual:
        number = _TITLE_ITEMS.get(_title_key(title))
        if number:
            return f"Item {number}. {_ANNUAL[number]}"
    return None


def _section_blocks(blocks, form):
    annual = form in {"10-K", "10-K/A"}
    body = [b for b in blocks if b.text.strip() and not extract.is_page_artifact(b.text)]
    lines = [b.text.strip() for b in body]
    headings = []
    in_cross_references = False
    active_item = None
    for index, text in enumerate(lines):
        title = _title_key(text)
        styled_heading = extract.is_heading(body[index])
        boundary = title in {"form 10 k cross reference index", "signatures"}
        if title in _CUSTOM_TITLES and styled_heading and (boundary or active_item is None):
            in_cross_references = title == "form 10 k cross reference index"
            headings.append((index, text, False))
            continue
        if in_cross_references:
            continue
        if active_item in {"15", "16"} and styled_heading and title in _FINANCIAL_TITLES:
            headings.append((index, text, False))
            continue
        without_page = _TOC_PAGE.sub("", text)
        section = _heading(without_page, annual)
        if without_page != text and section:
            # Contents rows and running page headers can repeat real Item titles.
            headings.append((index, section, True))
        elif section := _heading(text, annual):
            numbered = _ITEM.match(text)
            if numbered:
                active_item = numbered[1].replace(" ", "").upper()
                headings.append((index, section, False))
            elif styled_heading and active_item is None:
                # "Legal Proceedings" inside a numbered Item 8 is a subheading,
                # while the same title may open a section in an unnumbered report.
                headings.append((index, section, False))

    # A plain-text TOC can contain the same headings, without page references.
    # A duplicate followed immediately by another heading has no section body.
    marks = {}
    seen = set()
    next_heading = len(lines)
    for index, section, toc_row in reversed(headings):
        marks[index] = None if toc_row or (section in seen and next_heading == index + 1) else section
        next_heading = index
        seen.add(section)

    section = "Filing text"
    for index, text in enumerate(lines):
        if index in marks:
            if marks[index]:
                section = marks[index]
            continue
        yield section, text


def _chunks(blocks, form):
    # Keep adjacent headings, table rows, and narrative together within each Item.
    section = None
    text = ""
    for next_section, block in _section_blocks(blocks, form):
        if text and (section != next_section or len(text) + len(block) + 1 > PASSAGE_CHARS):
            yield section, text
            text = ""
        section = next_section
        while len(block) > PASSAGE_CHARS:
            boundary = block.rfind(" ", 0, PASSAGE_CHARS + 1)
            if boundary <= 0:
                boundary = PASSAGE_CHARS
            yield section, block[:boundary]
            block = block[boundary:].lstrip()
        text = f"{text}\n{block}" if text else block
    if text:
        yield section, text


def document_status(repo, fid: str) -> str:
    """A current index can validly contain zero passages (the original is still archived)."""
    doc = db.filing_documents
    stmt = sa.select(doc.c.passage_count).select_from(doc.join(db.filings)).where(
        doc.c.filing_id == fid, doc.c.index_version == INDEX_VERSION,
        sa.or_(db.filings.c.raw_sha256.is_(None), db.filings.c.raw_sha256 == doc.c.raw_sha256),
    )
    with repo.engine.connect() as conn:
        count = conn.execute(stmt).scalar_one_or_none()
    if count is None:
        return "unavailable"
    return "indexed" if count else "archived"


def has_document(repo, fid: str) -> bool:
    if document_status(repo, fid) != "unavailable":
        return True
    # Migrate an older index on first use, working from the archived source.
    doc, f = db.filing_documents, db.filings
    stmt = sa.select(f.c.form, doc.c.raw_gzip).select_from(doc.join(f)).where(
        doc.c.filing_id == fid, doc.c.index_version != INDEX_VERSION,
        sa.or_(f.c.raw_sha256.is_(None), f.c.raw_sha256 == doc.c.raw_sha256),
    )
    with repo.engine.connect() as conn:
        previous = conn.execute(stmt).first()
    if previous is None:
        return False
    archive_document(repo, {"filing_id": fid, "form": previous.form}, gzip.decompress(previous.raw_gzip))
    return True


def archive_document(repo, filing, raw: bytes, *, blocks=None, connection=None) -> None:
    """Persist the primary document and replace its passage index in one transaction."""
    fid = filing["filing_id"]
    digest = hashlib.sha256(raw).hexdigest()
    if blocks is None:
        blocks = extract.html_to_blocks(raw)
    rows = []
    for position, (section, text) in enumerate(_chunks(blocks, filing["form"])):
        content_hash = hashlib.sha256((fid + "\n" + section + "\n" + text).encode()).hexdigest()[:16]
        passage_id = f"p{position}-{content_hash}"
        rows.append(dict(filing_id=fid, position=position, passage_id=passage_id, section=section, text=text))

    values = dict(filing_id=fid, raw_sha256=digest, raw_gzip=gzip.compress(raw, compresslevel=5, mtime=0),
                  index_version=INDEX_VERSION, passage_count=len(rows))
    with (nullcontext(connection) if connection is not None else repo._transaction(write=True)) as conn:
        stored = conn.execute(sa.select(db.filings.c.raw_sha256).where(
            db.filings.c.filing_id == fid).with_for_update()).one_or_none()
        if stored is None:
            raise ValueError(f"Unknown filing {fid}.")
        if stored.raw_sha256 and stored.raw_sha256 != digest:
            raise ValueError("This filing's source hash has changed. Refresh before archiving.")
        db._upsert(conn, db.filing_documents, values, ["filing_id"])
        passages = db.filing_passages
        conn.execute(passages.delete().where(passages.c.filing_id == fid))
        if rows:
            conn.execute(passages.insert(), rows)


def _passages():
    doc, p, f = db.filing_documents, db.filing_passages, db.filings
    return sa.select(p.c.filing_id, p.c.passage_id, p.c.section, p.c.text, f.c.filing_date, f.c.source_url
                     ).select_from(p.join(doc).join(f)).where(
        doc.c.index_version == INDEX_VERSION,
        sa.or_(f.c.raw_sha256.is_(None), f.c.raw_sha256 == doc.c.raw_sha256),
    )


def _evidence(row):
    return {**row, "filing_date": row["filing_date"].isoformat()}


def read_passage(repo, filing_id: str, passage_id: str) -> dict:
    p = db.filing_passages
    with repo.engine.connect() as conn:
        row = conn.execute(_passages().where(p.c.filing_id == filing_id, p.c.passage_id == passage_id)).mappings().first()
    if row is None:
        raise ValueError(f"No indexed passage {passage_id} in filing {filing_id}.")
    return _evidence(row)


def _terms(text):
    for token in _WORD.findall(text.casefold()):
        if token in _STOP:
            continue
        if len(token) > 4 and token.endswith("ies"):
            token = token[:-3] + "y"
        elif len(token) > 3 and token.endswith("s") and not token.endswith(("ss", "us", "is")):
            token = token[:-1]
        yield token


def search_passages(repo, filing_ids, query: str, limit: int = 8) -> list[dict]:
    """Rank grounded passages with frequency, rarity and section-heading matches."""
    if not isinstance(query, str) or not query.strip() or len(query) > 2000:
        raise ValueError("Enter a short search query (up to 2000 characters).")
    if type(limit) is not int or not 1 <= limit <= 30:
        raise ValueError("Passage limit must be between 1 and 30.")
    ids = list(dict.fromkeys(filing_ids))
    item_numbers = {number.upper() for number in re.findall(r"\bitem\s*(\d{1,2}[a-c]?)\b", query, re.I)}
    terms = set(_terms(query)) - {number.lower() for number in item_numbers}
    if item_numbers:
        terms.discard("item")
    if not ids or not (terms or item_numbers):
        return []
    p = db.filing_passages
    stmt = _passages().where(p.c.filing_id.in_(ids)).order_by(p.c.filing_id, p.c.position)
    hits, doc_freq = [], Counter()
    count = 0
    with repo.engine.connect() as conn:
        for row in conn.execute(stmt).mappings():
            if item_numbers:
                number = _ITEM.match(row["section"])
                if not number or number[1].strip().upper() not in item_numbers:
                    continue
            count += 1
            matched = Counter(t for t in _terms(row["text"]) if t in terms)
            for term in terms.intersection(_terms(row["section"])):
                matched[term] += 2
            if matched or not terms:
                hits.append((row, matched))
                doc_freq.update(matched.keys())

    def score(hit):
        _, matched = hit
        return sum((1 + math.log(freq)) * math.log1p((count + 1) / (doc_freq[t] + 1))
                   for t, freq in matched.items())
    hits.sort(key=score, reverse=True)
    return [_evidence(row) for row, _ in hits[:limit]]
