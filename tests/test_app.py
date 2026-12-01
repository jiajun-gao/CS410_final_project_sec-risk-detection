"""Exercise live discovery and database-backed comparison through Streamlit widgets."""
from pathlib import Path

from streamlit.testing.v1 import AppTest

from riskdiff import edgar_live, ingest


def test_explorer_fetch_select_compare_then_inspect(tmp_path, monkeypatch):
    monkeypatch.setenv("RISKDIFF_DATABASE_URL", f"sqlite:///{(tmp_path / 'explorer.db').as_posix()}")
    company = {"cik": "0000000999", "ticker": "NEW", "name": "New Issuer"}
    monkeypatch.setattr(edgar_live, "resolve_company", lambda query: company)
    filings = [{**rec, "filing_id": f"NEW_{i}", "ticker": "NEW", "cik": company["cik"],
                "company": company["name"], "accession_number": f"new-{i}", "metadata_source": "test EDGAR"}
               for i, rec in enumerate(ingest.filing_records()[:2])]
    monkeypatch.setattr(edgar_live, "list_filings", lambda *args, **kw: filings[::-1])
    def download(filing):
        phrase = "Supplier delays may affect us. " if filing["filing_id"] == "NEW_0" else "Tariffs may affect import costs. "
        return f"<div>Item 1A. Risk Factors</div><div>{phrase * 40}</div><div>Item 1B. Unresolved Staff Comments</div>".encode()
    monkeypatch.setattr(edgar_live, "download_filing", download)

    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=30).run()
    app.text_input[0].input("New Issuer")
    next(b for b in app.button if b.label == "Fetch latest two 10-Ks").click().run()
    assert not app.exception
    assert app.sidebar.selectbox[0].value == "NEW"
    app.sidebar.selectbox[3].select("TF-IDF cosine (baseline)").run()
    next(c for c in app.checkbox if c.label.startswith("I have checked")).check().run()
    next(b for b in app.button if b.label == "Compare filings").click().run()
    assert not app.exception and len(app.metric) == 6
    app.sidebar.radio[0].set_value("Database & Cache Status").run()
    assert not app.exception and {m.label: m.value for m in app.metric}["Comparisons"] == "1"
    assert any("short" in w.value.lower() for w in app.warning)
    app.sidebar.radio[0].set_value("Live AI SEC Agent").run()
    assert not app.exception and len(app.chat_input) == 1
