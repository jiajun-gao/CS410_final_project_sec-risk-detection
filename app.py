"""Streamlit interface for SEC disclosure analysis.

Run:  streamlit run app.py
"""
from __future__ import annotations

import html

import streamlit as st

from sqlalchemy.exc import SQLAlchemyError

from riskdiff import align, changes, config, db, edgar_live, export, ingest, pipeline, theme
from riskdiff.research import Research, company_from

st.set_page_config(page_title="riskdiff: 10-K risk factor changes", page_icon="▤", layout="wide")
theme.inject()

METHODS = {"Sentence embeddings (all-MiniLM-L6-v2)": "embeddings", "TF-IDF cosine (baseline)": "tfidf"}

@st.cache_resource(show_spinner=False, ttl=120)
def connection():
    try:
        return db.default_repository()
    except (SQLAlchemyError, ValueError, OSError):
        return None


repo = connection()
research = Research(repo) if repo is not None else None
theme.sidebar_brand()
views = ("10-K Risk Diff Explorer", "Live AI SEC Agent", "Stock Price Monitor", "Database & Cache Status")
view = st.sidebar.radio("Workspace", views)
if repo is None:
    st.sidebar.caption("Database offline. The bundled filings still work in the Explorer.")
    if st.sidebar.button("Reconnect database"):
        connection.clear()
        st.rerun()
if view != views[0]:
    from riskdiff import live_ui, market_ui
    if view == views[1]:
        live_ui.render_agent(repo)
    elif view == views[2]:
        market_ui.render(repo)
    else:
        live_ui.render_status(repo)
    st.stop()

# The header needs the sidebar selection, which is made after the EDGAR lookup below
# (a lookup can change the selected company), so reserve its place first.
hero_slot = st.container()

# --- selectors ----------------------------------------------------------------

with st.expander("Add a company from EDGAR"):
    with st.form("find_edgar", border=False):
        query = st.text_input("Company name or ticker", placeholder="Microsoft or MSFT")
        fetch = st.form_submit_button("Fetch latest two 10-Ks", disabled=repo is None)
    if repo is None:
        st.caption("Looking up new companies needs the database. See Database & Cache Status.")
    if fetch:
        try:
            with st.spinner("Checking EDGAR and extracting Item 1A…"):
                fetched = research.fetch_company_10k_filings(query.strip())
            for warning in fetched["warnings"]:
                st.warning(warning)
            if fetched["filings"]:
                st.session_state["explorer_company"] = fetched["filings"][0]["ticker"]
                for f in fetched["filings"]:
                    st.caption(f"{f['filing_id']}: metadata from {f['metadata_source']}, text from {f['document_source']}")
            else:
                st.info("No original annual 10-K was found for this company.")
        except edgar_live.EdgarError as exc:
            st.error(str(exc))
        except SQLAlchemyError:
            st.error("The database could not store the filing. Check the connection and database permissions.")
        except (ValueError, OSError):
            st.error("The filing or its cache could not be read. Check the source and local cache permissions.")

bundled = {r["filing_id"]: r for r in ingest.filing_records()}
catalog = bundled.copy()
if repo is not None:
    try:
        for company in repo.companies():
            catalog.update({r["filing_id"]: r for r in repo.filings(company["ticker"])})
    except SQLAlchemyError:
        st.warning("Could not read the database. Showing bundled filings.")
        repo = research = None
records = catalog.values()
by_ticker: dict[str, list[dict]] = {}
for rec in records:
    by_ticker.setdefault(rec["ticker"], []).append(rec)
for recs in by_ticker.values():
    recs.sort(key=lambda r: r["fiscal_period_end"])


def period_label(rec: dict) -> str:
    return f"{rec['fiscal_year']}, period ended {theme.fmt_date(rec['fiscal_period_end'])}"


with st.sidebar:
    st.header("Comparison")
    ticker = st.selectbox("Company", list(by_ticker),
                          format_func=lambda t: f"{by_ticker[t][0]['company']} ({t})", key="explorer_company")
    filings = by_ticker[ticker]
    old_rec = st.selectbox("Earlier filing", filings, index=0, format_func=period_label)
    new_rec = st.selectbox("Later filing", filings, index=len(filings) - 1, format_func=period_label)
    method_name = st.selectbox("Alignment method", list(METHODS))
    method = METHODS[method_name]
    threshold = st.slider(
        "Minimum similarity to match", 0.05, 0.95, config.DEFAULT_THRESHOLDS[method], 0.01,
        key=f"threshold_{method}",
        help="Paragraph pairs below this similarity are never matched. Unmatched passages "
             "become potential additions/deletions. Default is preliminary and unvalidated.")
    with st.expander("Change heuristics"):
        minor_max = st.slider(
            "Minor-edit cutoff (share of tokens changed)", 0.02, 0.60, config.MINOR_CHANGE_MAX, 0.01,
            help="Matched pairs with a smaller lexical change are 'Minor rewording'; larger "
                 "ones are 'Potential substantive revision'. Preliminary and unvalidated.")
        escalate = st.checkbox(
            "Escalate small edits that change numbers or negations", value=True,
            help="If on, a small edit that changes a number or a negation term is flagged as "
                 "'Potential substantive revision'. These are review cues, not proof.")
    run = st.button("Compare filings", type="primary", use_container_width=True)

old_id, new_id = old_rec["filing_id"], new_rec["filing_id"]

# --- header and source metadata ---------------------------------------------------

with hero_slot:
    theme.hero(old_rec["company"], ticker, old_rec, new_rec)
    theme.filing_pair(old_rec, new_rec)

# --- extraction preview and warnings --------------------------------------------


def show_extraction(side: str, rec: dict) -> dict:
    fid = rec["filing_id"]
    stored = repo is not None and "revision" in rec
    meta, paragraphs = repo.extraction(fid) if stored else pipeline.load_extraction(fid)
    status = meta["status"]
    verdict = {"ok": "looks complete", "manual": "uses your pasted text",
               "uncertain": "needs your check", "failed": "failed", "missing": "is missing"}.get(status, status)
    icon = {"ok": ":material/check_circle:", "manual": ":material/edit_note:",
            "uncertain": ":material/error:"}.get(status, ":material/cancel:")
    with st.expander(
        f"{side} filing, {rec['fiscal_year']}: Item 1A {verdict} "
        f"({meta['section_chars']:,} characters, {meta['n_paragraphs']} paragraphs)",
        expanded=status not in ("ok", "manual"), icon=icon,
    ):
        for w in meta["warnings"]:
            st.warning(w)
        for n in meta["notes"]:
            st.info(n)
        if meta["section_chars"]:
            theme.diagnostics(meta)
            theme.excerpts(meta["start_preview"], meta["end_preview"],
                           meta["start_marker"], meta["end_marker"])
            st.caption(f"Extracted passages from {repo.backend}." if stored else
                       f"Full extracted text: data/extracted/{fid}.txt. Original filing: data/raw/{fid}.htm")
        st.markdown("**Fix the extraction by hand.** Paste the Risk Factors text if the boundaries above are wrong.")
        manual = st.text_area("Risk Factors text (blank line between paragraphs)", key=f"manual_{fid}", height=140)
        c1, c2 = st.columns(2)
        if c1.button("Use this text", key=f"use_{fid}", disabled=not manual.strip()):
            try:
                if fid in bundled:
                    pipeline.save_manual_text(fid, manual)
                if stored:
                    override, passages = pipeline.prepare_section(fid, pipeline.manual_section(manual))
                    repo.save_filing(company_from(rec), rec, override, passages)
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.session_state.pop("result", None)
                st.rerun()
        if status == "manual" and c2.button("Discard manual text and re-extract", key=f"clear_{fid}"):
            if fid in bundled:
                pipeline.clear_manual_text(fid)
                if stored:
                    automatic, passages = pipeline.load_extraction(fid)
                    repo.save_filing(company_from(rec), rec, automatic, passages)
            else:
                research.refresh(rec)
            st.session_state.pop("result", None)
            st.rerun()
    return meta


theme.step(1, "Check the extraction",
           "Confirm each section really is Item 1A, from its first passage to its last, before trusting a comparison.")
try:
    old_meta = show_extraction("Earlier", old_rec)
    new_meta = show_extraction("Later", new_rec) if old_id != new_id else old_meta
except edgar_live.EdgarError as exc:
    st.error(str(exc))
    st.stop()
except SQLAlchemyError:
    st.error("Could not read or update the stored extraction. Check the database connection.")
    st.stop()
except ValueError as exc:
    st.error(f"{exc} Run `python scripts/fetch_filings.py` to re-extract from the original filing.")
    st.stop()

# --- comparison -----------------------------------------------------------------

blocking = []
if old_id == new_id:
    blocking.append("Select two different filing periods.")
elif old_rec["fiscal_period_end"] > new_rec["fiscal_period_end"]:
    blocking.append("The earlier filing must precede the later one. Swap the two filings in the sidebar.")
for side, meta in (("earlier", old_meta), ("later", new_meta)):
    if meta["status"] in ("missing", "failed") or meta["n_paragraphs"] == 0:
        blocking.append(f"No Risk Factors text is available for the {side} filing. "
                        + " ".join(meta["warnings"]))

uncertain = [s for s, m in (("earlier", old_meta), ("later", new_meta)) if m["status"] == "uncertain"]
accept_uncertain = True
if uncertain and not blocking:
    st.warning(f"Extraction of the {' and '.join(uncertain)} filing is uncertain (see warnings above). "
               f"Check the previews, or supply the text manually.")
    accept_uncertain = st.checkbox("I have checked the previews; compare anyway", key=f"accept_{old_id}_{new_id}")

theme.step(2, "Review the changes",
           "Passages are ranked by review priority, a transparent ordering heuristic. "
           "It is not a measure of financial severity, probability or importance.")
for msg in blocking:
    st.error(msg)

if run and not blocking:
    if not accept_uncertain:
        st.error("Comparison not run: confirm the uncertain extraction above, or supply the text manually.")
    else:
        try:
            with st.spinner("Aligning paragraphs (the first embedding run downloads the model and can take a minute)..."):
                if research is None:
                    result = pipeline.compare_filings(old_id, new_id, method=method, threshold=threshold,
                                                      minor_max=minor_max, escalate_cues=escalate)
                else:
                    for filing in (old_rec, new_rec):
                        if filing["filing_id"] in bundled:
                            research.import_bundled(filing)
                    result, source = research.compare(repo.filing(old_id), repo.filing(new_id),
                                                      method, threshold, minor_max, escalate)
                    st.caption(f"Comparison source: {source}")
                st.session_state["result"] = result
        except align.ModelUnavailable as exc:
            st.session_state.pop("result", None)
            st.error(f"The embedding model is unavailable. {exc}")
            st.info("Install `sentence-transformers` and allow a one-time model download, "
                    "or choose the TF-IDF alignment method, which needs no model.")
        except SQLAlchemyError:
            st.session_state.pop("result", None)
            st.error("Could not read or save the comparison. Check the database connection.")
        except Exception as exc:
            st.session_state.pop("result", None)
            st.error(f"Comparison failed: {exc}")

result = st.session_state.get("result")
if result and (result["old_filing"]["filing_id"], result["new_filing"]["filing_id"]) != (old_id, new_id):
    result = None  # selection changed since the last run

if result and repo is not None:
    # Another session or the status view may have refreshed the source paragraphs.
    for side, rec in (("old_filing", old_rec), ("new_filing", new_rec)):
        if "revision" in rec and result[side].get("revision") != rec["revision"]:
            result = None
            break
if not result:
    if not blocking:
        st.info("Choose the alignment settings in the sidebar, then press **Compare filings**.",
                icon=":material/compare_arrows:")
    st.stop()

params = result["params"]
st.caption(
    f"Showing {result['old_filing']['filing_id']} against {result['new_filing']['filing_id']} with "
    f"{params['method']} alignment, threshold {params['threshold']:.2f}, minor-edit cutoff "
    f"{params['minor_max']:.2f}. Press **Compare filings** again after changing settings.")

rows = result["rows"]
if not rows:
    st.warning("The comparison produced no results (both sections are empty).")
    st.stop()

order = [changes.ADDITION, changes.DELETION, changes.SUBSTANTIVE, changes.UNCERTAIN, changes.MINOR, changes.UNCHANGED]
for col, label in zip(st.columns(len(order)), order):
    with col, st.container(key=theme.metric_key(label)):
        st.metric(label, result["counts"][label])

theme.change_map(result)

default_labels = [l for l in changes.LABELS if l != changes.UNCHANGED]
f1, f2, f3 = st.columns([3, 1, 1], vertical_alignment="bottom")
selected = f1.multiselect("Show labels", changes.LABELS, default=default_labels)
include_headings = f2.checkbox("Include headings", value=True)
page_size = f3.selectbox("Results per page", [10, 25, 50, 100], index=1)

visible = [r for r in rows if r["label"] in selected
           and (include_headings or (r["new"] or r["old"])["kind"] != "heading")]

d1, d2, _ = st.columns([1, 1, 3])
pair_name = f"{result['old_filing']['filing_id']}__{result['new_filing']['filing_id']}__{params['method']}"
d1.download_button("Download CSV", export.results_csv(result), icon=":material/download:",
                   file_name=f"{pair_name}.csv", mime="text/csv", use_container_width=True)
d2.download_button("Download JSON", export.results_json(result), icon=":material/data_object:",
                   file_name=f"{pair_name}.json", mime="application/json", use_container_width=True)

if not visible:
    st.info("No passages match the selected labels. Add a label above to see passages.")
    st.stop()

n_pages = (len(visible) - 1) // page_size + 1
page = st.columns([1, 4])[0].number_input(f"Page (1-{n_pages})", 1, n_pages, 1) if n_pages > 1 else 1
first = (page - 1) * page_size
shown = visible[first: first + page_size]
st.markdown(f'<div class="rd-summary">{len(visible)} passages <span>match these filters. '
            f'Showing {first + 1} to {first + len(shown)}, highest review priority first.</span></div>',
            unsafe_allow_html=True)
theme.diff_key()

old_fy, new_fy = result["old_filing"]["fiscal_year"], result["new_filing"]["fiscal_year"]
for r in shown:
    o, n = r["old"], r["new"]
    if o and n:
        old_html, new_html = changes.diff_html(o["text"], n["text"])
    else:
        old_html = html.escape(o["text"]) if o else None
        new_html = html.escape(n["text"]) if n else None
    theme.passage_card(r, old_fy, new_fy, old_html, new_html)
