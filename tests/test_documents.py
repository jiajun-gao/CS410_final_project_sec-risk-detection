import gzip
import hashlib

import pytest
import sqlalchemy as sa

from riskdiff import db, documents, ingest


@pytest.fixture
def repo():
    return db.Repository(sa.create_engine("sqlite://"))


SAMPLE = b"""<html><body><p>Table of Contents</p>
<p>Item 1. Business 3</p><p>Item 1A. Risk Factors 7</p><p>Item 7. Management's Discussion and Analysis 11</p>
<p>Item 1. Business</p><p>Our foundries manufacture solar panels.</p>
<p>Item 1A. Risk Factors</p><p>Wildfire may damage plants.</p>
<p>Item 7. Management's Discussion and Analysis</p><p>Lower silicon prices improved gross margin.</p>
<table><tr><th>Gross margin</th><th>2025</th></tr><tr><td>Solar division</td><td>42%</td></tr></table>
</body></html>"""


def store_metadata(repo, raw, record=None, connection=None):
    record = dict(record or ingest.filing_records()[0], raw_sha256=hashlib.sha256(raw).hexdigest())
    company = dict(cik=record["cik"], ticker=record["ticker"], name=record["company"])
    repo.save_filing(company, record, dict(status="failed", method="none", section_chars=0), [],
                     connection=connection)
    return record


def test_archive_and_read_outside_risk_section(repo):
    record = store_metadata(repo, SAMPLE)
    fid = record["filing_id"]
    assert documents.document_status(repo, fid) == "unavailable"
    documents.archive_document(repo, record, SAMPLE)
    assert documents.has_document(repo, fid)
    assert documents.document_status(repo, fid) == "indexed"
    assert repo.extraction(fid)[1] == []
    with repo.engine.connect() as conn:
        zipped = conn.scalar(sa.select(db.filing_documents.c.raw_gzip))
        assert gzip.decompress(zipped) == SAMPLE
        passages = conn.execute(sa.select(db.filing_passages.c.text)).scalars().all()
        assert len(passages) == 3
    hit, = documents.search_passages(repo, [fid], "silicon")
    assert hit["section"].startswith("Item 7.")
    assert hit["filing_id"] == fid and hit["filing_date"] == record["filing_date"]
    assert hit["source_url"] == record["source_url"]
    assert "silicon" in hit["text"] and "42%" in hit["text"]
    assert documents.read_passage(repo, fid, hit["passage_id"]) == hit
    assert not documents.search_passages(repo, [fid], "doesnotexist")
    assert not documents.search_passages(repo, ["elsewhere"], "silicon")
    with pytest.raises(ValueError, match="No indexed passage"):
        documents.read_passage(repo, "elsewhere", hit["passage_id"])
    # Idempotent archive operations preserve passage IDs and leave the original risk extraction alone.
    documents.archive_document(repo, record, SAMPLE)
    assert documents.read_passage(repo, fid, hit["passage_id"]) == hit
    assert repo.counts()["filing_documents"] == 1


def test_empty_archive_and_upgrade_from_original(repo):
    raw = b"<html><body><script>not filing text</script></body></html>"
    record = store_metadata(repo, raw)
    fid = record["filing_id"]
    documents.archive_document(repo, record, raw)
    assert documents.has_document(repo, fid)
    assert documents.document_status(repo, fid) == "archived"
    with repo.engine.begin() as conn:
        conn.execute(db.filing_documents.update().values(index_version=0))
    assert documents.document_status(repo, fid, upgrade=True) == "archived"
    assert documents.search_passages(repo, [fid], "filing") == []
    record = store_metadata(repo, SAMPLE, record)
    assert not documents.has_document(repo, fid)
    documents.archive_document(repo, record, SAMPLE)
    with repo.engine.begin() as conn:
        conn.execute(db.filing_documents.update().values(index_version=0))
    assert documents.has_document(repo, fid)
    assert documents.document_status(repo, fid) == "indexed"


def test_scope_and_refresh_do_not_mix_sources(repo):
    first = store_metadata(repo, SAMPLE)
    second = store_metadata(repo, b"<body>New text without the old passages</body>", ingest.filing_records()[1])
    documents.archive_document(repo, first, SAMPLE)
    with pytest.raises(ValueError, match="hash"):
        documents.archive_document(repo, second, SAMPLE)
    assert not documents.has_document(repo, second["filing_id"])
    scoped = documents.search_passages(repo, [first["filing_id"]], "Item 1")
    assert [s["section"] for s in scoped] == ["Item 1. Business"]
    assert documents.search_passages(repo, [first["filing_id"]], "Item 1A silicon") == []
    with pytest.raises(ValueError):
        documents.search_passages(repo, [first["filing_id"]], "silicon", limit=999)


def test_metadata_and_archive_share_atomic_transaction(repo):
    record = ingest.filing_records()[0]
    with pytest.raises(RuntimeError):
        with repo._transaction(write=True) as conn:
            record = store_metadata(repo, SAMPLE, record, connection=conn)
            documents.archive_document(repo, record, SAMPLE, connection=conn)
            raise RuntimeError("simulated transaction failure")
    assert repo.filing(record["filing_id"]) is None
    assert repo.counts()["filing_passages"] == 0


def test_custom_report_headings_and_cross_reference_table(repo):
    raw = b"""<body><p>Exhibits 110</p><p>Risk Factors 37</p>
    <h2><b>Our Business</b></h2><p>Our fabs use ultraviolet lithography.</p>
    <h2><b>Financial Statements and Supplemental Details</b></h2>
    <p>Exhibits 110</p><p>Amortization totaled $12 million.</p>
    <h2><b>Form 10-K Cross-Reference Index</b></h2><p>Item 1. Business</p>
    <p>For descriptions of products see pages 3-5.</p></body>"""
    record = store_metadata(repo, raw)
    documents.archive_document(repo, record, raw)
    ids = [record["filing_id"]]
    assert documents.search_passages(repo, ids, "lithography")[0]["section"] == "Our Business"
    assert documents.search_passages(repo, ids, "amortization")[0]["section"] == "Financial Statements and Supplemental Details"
    assert documents.search_passages(repo, ids, "descriptions")[0]["section"] == "Form 10-K Cross-Reference Index"


def test_numbered_items_keep_nested_headings_and_split_titles():
    raw = b"""<body><p>Item 1. Business 4-9</p><p>Item 7. Management's Discussion and Analysis 31-39</p>
    <h2>Item 1.</h2><h2><b>Business</b></h2><h3><b>Other Information</b></h3>
    <p>Competition in retail.</p>
    <h2>Item 7.</h2><h2><b>Management's Discussion and Analysis</b></h2>
    <h3><i>Risk Factors</i></h3><p>Changes in operating results.</p>
    <h2>Item 8. Financial Statements</h2><h3><b>Legal Proceedings</b></h3>
    <p>A contingency is included in the financial statements.</p>
    <h2>Item 15. Exhibits</h2><h2><b>Financial Section</b></h2>
    <p>Supplemental report text.</p></body>"""
    sections = documents._section_blocks(documents.extract.html_to_blocks(raw), "10-K")
    blocks = {text: section for section, text in sections}
    assert blocks["Competition in retail."] == "Item 1. Business"
    assert blocks["Changes in operating results."].startswith("Item 7.")
    assert blocks["A contingency is included in the financial statements."].startswith("Item 8.")
    assert blocks["Legal Proceedings"].startswith("Item 8.")
    assert blocks["Supplemental report text."] == "Financial Section"


def test_unnumbered_report_ignores_page_ranges_in_numbered_contents():
    raw = b"""<body><p>Item 1. Business 4-9</p><p>Item 7. Management's Discussion and Analysis 31-39</p>
    <h2><b>Our Business</b></h2><p>Chip production.</p>
    <h2><b>Management's Discussion and Analysis</b></h2><p>Net sales grew.</p></body>"""
    chunks = list(documents._chunks(documents.extract.html_to_blocks(raw), "10-K"))
    assert [(s.split(".")[0], t) for s, t in chunks] == [
        ("Our Business", "Chip production."), ("Item 7", "Net sales grew.")]
