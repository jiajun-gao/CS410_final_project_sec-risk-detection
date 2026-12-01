"""Streamlit views for agent conversations and the filing repository."""
from __future__ import annotations

import streamlit as st
from sqlalchemy.exc import SQLAlchemyError

from . import edgar_live, research, theme


_PROMPTS = {
    "Microsoft filings and quote": "Analyze Microsoft's latest two 10-K risk factor disclosures "
                                   "and show its current stock price separately.",
    "Tesla additions": "Compare Tesla's latest two 10-K filings and cite potential additions to Item 1A.",
    "AMD supply chain": "Search AMD's stored changes for passages mentioning supply chain.",
}
_DATABASE_HELP = ("The database connection is unavailable. Check the MySQL service and the "
                  "MYSQL settings in .env, or select the SQLite configuration in the README.")


def _show_reply(entry):
    for warning in entry.get("warnings", []):
        st.warning(warning)
    st.markdown(entry["content"])
    for quote in entry.get("quotes", []):
        st.markdown("**Market quote**")
        st.metric(quote["ticker"], f"{quote['price']:,.2f} {quote['currency'] or ''}")
        st.caption(f"As of {quote['as_of_utc']} ({quote['as_of_basis']}). Source: {quote['source']}, {quote['cache']}.")
    evidence = entry.get("evidence", [])
    if evidence:
        with st.expander(f"Cited passages ({len(evidence)})"):
            for row in evidence:
                slug, colour = theme.LABELS.get(row["label"], ("same", "#C9CDD4"))
                st.markdown(f'<span class="rd-chip" style="--c:{colour}">{theme.esc(row["label"])}</span>',
                            unsafe_allow_html=True)
                for side in ("old", "new"):
                    passage = row.get(side)
                    if passage:
                        st.caption(f"{'Earlier' if side == 'old' else 'Later'} filing, filed "
                                   f"{theme.fmt_date(passage['filing_date'])}, {passage['paragraph_id']}")
                        st.markdown(f'<div class="rd-excerpt">{theme.esc(passage["text"])}</div>',
                                    unsafe_allow_html=True)
                        st.markdown(f"[Read the SEC filing]({passage['source_url']})")
    trace = entry.get("trace", [])
    if trace:
        with st.expander(f"Tool execution trace ({len(trace)})"):
            for step in trace:
                st.json(step)


def render_agent(repo):
    theme.page_header("Ask the filings",
                      "Ask about changes in a company's Item 1A risk factors. Every finding cites the passage "
                      "it came from, so open the citations to read the disclosure itself.")
    if repo is None:
        st.error(_DATABASE_HELP)
        return
    messages = st.session_state.setdefault("sec_agent_conversation", [])
    prompt = None
    for column, (label, question) in zip(st.columns(len(_PROMPTS)), _PROMPTS.items()):
        if column.button(label, key=f"sec_prompt_{label}", use_container_width=True):
            prompt = question
    for message in messages:
        with st.chat_message(message["role"]):
            if message["role"] == "assistant":
                _show_reply(message)
            else:
                st.write(message["content"])
    query = st.chat_input("Ask about a company's 10-K disclosures", key="sec_agent_query") or prompt
    if not query or not query.strip():
        return
    query = query.strip()
    history = [{"role": m["role"], "content": m["content"]} for m in messages]
    messages.append({"role": "user", "content": query})
    with st.chat_message("user"):
        st.write(query)
    with st.chat_message("assistant"):
        try:
            from .agent import run_agent

            with st.spinner("Checking disclosure evidence…"):
                answer = run_agent(query, repo, history=history)
            reply = {"role": "assistant", "content": answer["response"],
                     "evidence": answer["evidence"], "trace": answer["trace"],
                     "warnings": answer["warnings"], "quotes": answer.get("quotes", [])}
        except SQLAlchemyError:
            reply = {"role": "assistant", "content": _DATABASE_HELP}
        except (edgar_live.EdgarError, ValueError) as exc:
            reply = {"role": "assistant", "content": str(exc)}
        except ImportError:
            reply = {"role": "assistant", "content": "Install the agent dependencies from requirements.txt "
                     "in the Python environment running Streamlit, then retry."}
        except Exception:
            reply = {"role": "assistant", "content": "The research request could not be completed. "
                     "Check the configured LLM service and try again."}
        messages.append(reply)
        _show_reply(reply)


def _inspect_filing(repo, filing):
    if st.button("Refresh filing from EDGAR", key=f"refresh_db_{filing['filing_id']}",
                 help="Download the primary document and re-extract its risk factors."):
        try:
            with st.spinner("Downloading and extracting the SEC filing…"):
                research.Research(repo).refresh(filing)
            st.session_state.pop("result", None)
            st.session_state["filing_refreshed"] = filing["filing_id"]
            st.rerun()
        except edgar_live.EdgarError as exc:
            st.error(str(exc))
        except SQLAlchemyError:
            st.error(_DATABASE_HELP)
        except Exception:
            st.error("The filing refresh failed. Review the SEC source document and retry.")
    meta, paragraphs = repo.extraction(filing["filing_id"])
    for warning in meta["warnings"]:
        st.warning(warning)
    for note in meta.get("notes", []):
        st.info(note)
    st.caption(f"Filed {theme.fmt_date(filing['filing_date'])}, period ended "
               f"{theme.fmt_date(filing['fiscal_period_end'])}, accession {filing['accession_number']}")
    st.markdown(f"[Primary SEC filing]({filing['source_url']}) &nbsp; [Filing index]({filing['index_url']})")
    st.markdown(f"Extraction status **{meta['status']}**")
    theme.diagnostics(meta)
    st.caption(f"Retrieved {filing['retrieved_at']}")
    if filing.get("raw_sha256"):
        st.caption(f"Raw document SHA-256: {filing['raw_sha256']}")
    if paragraphs:
        with st.expander("Inspect extracted passages"):
            ids = {p["id"]: p for p in paragraphs}
            selected = st.selectbox("Paragraph ID", list(ids), key=f"db_p_{filing['filing_id']}")
            st.markdown(f'<div class="rd-excerpt">{theme.esc(ids[selected]["text"])}</div>',
                        unsafe_allow_html=True)


def render_status(repo):
    theme.page_header("Database and cache",
                      "What is stored, where it came from, and how each filing's Item 1A was extracted.")
    if repo is None:
        st.error(_DATABASE_HELP)
        return
    try:
        counts = repo.counts()
        backend = {"mysql": "MySQL", "sqlite": "SQLite"}[repo.backend]
        st.success(f"Connected to {backend}")
        refreshed = st.session_state.pop("filing_refreshed", None)
        if refreshed:
            st.success(f"Refreshed {refreshed} from EDGAR.")
        for col, key in zip(st.columns(4), ("companies", "filings", "comparisons", "stock_snapshots")):
            col.metric(key.replace("_", " ").capitalize(), f"{counts[key]:,}")
        companies = {c["ticker"]: c for c in repo.companies()}
        if not companies:
            st.info("Fetch a company's filings in the Explorer or ask the agent to compare two 10-Ks.")
            return
        st.subheader("Inspect a filing")
        ticker = st.selectbox("Stored company", list(companies), key="db_inspect_company",
                              format_func=lambda t: f"{companies[t]['name']} ({t})")
        filings = {f["filing_id"]: f for f in repo.filings(ticker)}
        if not filings:
            st.info("This company has no stored filings.")
            return
        selected = st.selectbox("Stored filing", list(filings), key=f"db_inspect_{ticker}",
                                format_func=lambda fid: f"{fid}, filed {theme.fmt_date(filings[fid]['filing_date'])}")
        _inspect_filing(repo, filings[selected])
    except SQLAlchemyError:
        st.error(_DATABASE_HELP)
