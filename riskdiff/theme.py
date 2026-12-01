"""Visual layer for the Streamlit app: one stylesheet plus small HTML builders.

Colours follow legal blackline conventions: struck-through red for removed text,
underlined green for inserted text. Every change label keeps one colour across the
counts, the change map and the passage cards, so the counts double as the legend.
"""
from __future__ import annotations

import html
from datetime import date, datetime

import streamlit as st

from . import changes

# label -> (css slug, colour)
LABELS = {
    changes.UNCHANGED: ("same", "#C9CDD4"),
    changes.MINOR: ("minor", "#8C93A0"),
    changes.SUBSTANTIVE: ("revised", "#B07A12"),
    changes.ADDITION: ("added", "#1E7A4C"),
    changes.DELETION: ("deleted", "#C23A2B"),
    changes.UNCERTAIN: ("review", "#6A4FB8"),
}
INK = "#1A1C22"
MUTED = "#5E6470"
RULE = "#D9DCD5"
FONT = "Schibsted Grotesk, Helvetica Neue, Arial, sans-serif"

_CSS = """
@import url('https://fonts.googleapis.com/css2?family=Schibsted+Grotesk:wght@400;500;600;700&family=Newsreader:ital,opsz,wght@0,6..72,400;0,6..72,500;1,6..72,400&display=swap');

:root {
  --rd-paper: #F3F4F1; --rd-surface: #FFFFFF; --rd-ink: #1A1C22; --rd-muted: #5E6470;
  --rd-faint: #8C93A0; --rd-rule: #D9DCD5; --rd-rule-soft: #E7E9E4;
  --rd-del: #C23A2B; --rd-del-bg: #FBE9E6; --rd-add: #1E7A4C; --rd-add-bg: #E3F2E9;
  --rd-rev: #B07A12; --rd-review: #6A4FB8; --rd-minor: #8C93A0; --rd-same: #C9CDD4;
  --rd-link: #1E4FD1;
  --rd-sans: 'Schibsted Grotesk', 'Helvetica Neue', Arial, sans-serif;
  --rd-serif: 'Newsreader', 'Iowan Old Style', Georgia, serif;
}

html, body, [data-testid="stAppViewContainer"], [data-testid="stSidebar"],
.stMarkdown, button, input, textarea, select { font-family: var(--rd-sans); }
[data-testid="stHeader"] { background: transparent; }
[data-testid="stMainBlockContainer"] { max-width: 1240px; padding-top: 2.6rem; }
a { color: var(--rd-link); text-underline-offset: .18em; }
::selection { background: #D8E2FB; }

/* --- sidebar ---------------------------------------------------------- */
.rd-brand { display: flex; align-items: center; gap: .55rem; margin: .2rem 0 .15rem; }
.rd-brand b { font-size: 1.22rem; font-weight: 700; letter-spacing: -.02em; color: var(--rd-ink); }
.rd-brand-sub { color: var(--rd-muted); font-size: .84rem; margin: 0 0 1.4rem; line-height: 1.4; }
[data-testid="stSidebar"] [data-testid="stRadio"] > label { display: none; }
[data-testid="stSidebar"] [data-testid="stElementContainer"]:has([data-testid="stRadio"]),
[data-testid="stSidebar"] [data-testid="stRadio"] { width: 100% !important; }
[data-testid="stSidebar"] [data-testid="stRadioGroup"] { display: flex; flex-direction: column; gap: 2px; width: 100%; }
[data-testid="stSidebar"] [data-testid="stRadioGroup"] > div { width: 100%; }
[data-testid="stSidebar"] [data-testid="stRadioOption"] {
  width: 100%; margin: 0; padding: .55rem .75rem; border-radius: 8px; cursor: pointer;
  transition: background .15s ease;
}
[data-testid="stSidebar"] [data-testid="stRadioOption"]:hover { background: var(--rd-paper); }
[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] { background: var(--rd-ink); }
[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] p { color: #fff; }
[data-testid="stSidebar"] [data-testid="stRadioOption"] > div > div:first-child { display: none; }
[data-testid="stSidebar"] [data-testid="stRadioOption"]:has(input:focus-visible):not(:hover) { outline: 2px solid var(--rd-link); outline-offset: 1px; }
[data-testid="stSidebar"] [data-testid="stRadio"] p { font-size: .95rem; font-weight: 500; }
[data-testid="stSidebar"] h2 { font-size: 1rem; font-weight: 600; letter-spacing: -.01em; padding-top: 1.1rem; }
[data-testid="stSidebar"] hr { margin: 1.1rem 0 .2rem; }

/* --- buttons ------------------------------------------------------------ */
.stButton > button, .stDownloadButton > button, [data-testid="stFormSubmitButton"] > button {
  font-weight: 600; letter-spacing: -.005em; transition: transform .12s ease, background .15s ease;
}
.stButton > button:active, [data-testid="stFormSubmitButton"] > button:active { transform: translateY(1px); }
button:focus-visible, [role="radio"]:focus-visible, input:focus-visible {
  outline: 2px solid var(--rd-link) !important; outline-offset: 2px;
}

/* --- page header ------------------------------------------------------------ */
.rd-hero { margin: 0 0 2rem; }
.rd-hero .rd-h1 {
  font-family: var(--rd-sans); font-size: clamp(2.5rem, 5.4vw, 4.4rem); line-height: 1; font-weight: 600;
  letter-spacing: -.035em; color: var(--rd-ink); margin: 0; padding: 0;
  display: flex; flex-wrap: wrap; align-items: baseline; gap: .1em .4em;
}
.rd-hero .rd-h1 small {
  font-size: .32em; font-weight: 600; letter-spacing: .01em; color: var(--rd-muted);
  border: 1.5px solid var(--rd-rule); border-radius: 999px; padding: .2em .65em; transform: translateY(-.55em);
}
.rd-hero .rd-lede { font-size: 1.16rem; line-height: 1.5; color: var(--rd-ink); max-width: 44rem; margin: .9rem 0 0; }
.rd-hero .rd-fine { font-size: .84rem; line-height: 1.5; color: var(--rd-muted); max-width: 44rem; margin: .6rem 0 0; }
.rd-page { margin: 0 0 1.6rem; }
.rd-page .rd-h1 { font-family: var(--rd-sans); font-size: clamp(2rem, 3.6vw, 2.9rem); font-weight: 600;
  letter-spacing: -.03em; line-height: 1.05; padding: 0; margin: 0; color: var(--rd-ink); }
.rd-page p { color: var(--rd-muted); font-size: 1.02rem; margin: .55rem 0 0; max-width: 44rem; line-height: 1.5; }

/* --- filing pair ------------------------------------------------------------ */
.rd-pair { margin-bottom: 1rem; display: grid; grid-template-columns: 1fr auto 1fr; align-items: stretch; gap: 0;
  background: var(--rd-surface); border: 1px solid var(--rd-rule); border-radius: 14px; overflow: hidden; }
.rd-slip { padding: 1.15rem 1.35rem 1.1rem; }
.rd-slip-role { font-size: .84rem; color: var(--rd-muted); font-weight: 500; }
.rd-slip-year { font-size: 2.1rem; font-weight: 600; letter-spacing: -.03em; line-height: 1.1; margin: .15rem 0 .8rem;
  color: var(--rd-ink); }
.rd-slip-year span { font-size: .9rem; font-weight: 500; color: var(--rd-muted); letter-spacing: 0; margin-left: .35rem; }
.rd-slip dl { display: grid; grid-template-columns: max-content 1fr; gap: .3rem 1.1rem; margin: 0; font-size: .9rem; }
.rd-slip dt { color: var(--rd-muted); font-weight: 400; }
.rd-slip dd { margin: 0; color: var(--rd-ink); overflow-wrap: anywhere; }
.rd-slip-links { display: flex; gap: 1.1rem; margin-top: .9rem; font-size: .9rem; font-weight: 500; }
.rd-pair-gap { display: flex; align-items: center; justify-content: center; width: 3.2rem;
  border-left: 1px solid var(--rd-rule-soft); border-right: 1px solid var(--rd-rule-soft); background: var(--rd-paper); }
.rd-pair-gap svg { color: var(--rd-muted); }

/* --- workflow steps ------------------------------------------------------- */
.rd-step { display: grid; grid-template-columns: 2rem 1fr; column-gap: .75rem; align-items: baseline;
  margin: 2.8rem 0 .9rem; }
.rd-step-n { display: inline-flex; width: 1.7rem; height: 1.7rem; border-radius: 50%; align-items: center;
  justify-content: center; background: var(--rd-ink); color: #fff; font-size: .85rem; font-weight: 600;
  transform: translateY(-.15rem); font-variant-numeric: tabular-nums; }
.rd-step .rd-h2 { font-family: var(--rd-sans); font-size: 1.45rem; font-weight: 600; letter-spacing: -.02em;
  margin: 0; padding: 0; color: var(--rd-ink); }
.rd-step p { grid-column: 2; margin: .3rem 0 0; color: var(--rd-muted); font-size: .95rem; max-width: 46rem; }

/* --- expanders ------------------------------------------------------------- */
[data-testid="stExpander"] details { background: var(--rd-surface); border-color: var(--rd-rule); border-radius: 12px; }
[data-testid="stExpander"] summary p { font-weight: 500; }
.rd-diag { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: .9rem 1.4rem;
  margin: .2rem 0 1rem; }
.rd-diag div { border-left: 2px solid var(--rd-rule); padding-left: .7rem; }
.rd-diag span { display: block; font-size: .8rem; color: var(--rd-muted); }
.rd-diag b { font-size: 1.05rem; font-weight: 600; overflow-wrap: anywhere; }
.rd-map-note + .rd-excerpt { margin-top: -.8rem; }
.rd-excerpt { font-family: var(--rd-serif); font-size: .98rem; line-height: 1.55; color: #33363D;
  border-left: 2px solid var(--rd-rule); padding: .1rem 0 .1rem .85rem; margin: .45rem 0; max-width: 75ch; }
.rd-excerpt-gap { color: var(--rd-faint); font-size: .85rem; margin: .7rem 0 .7rem .9rem; }

/* --- label counts (st.metric) --------------------------------------------- */
[class*="st-key-rdm-"] [data-testid="stMetric"] {
  background: var(--rd-surface); border: 1px solid var(--rd-rule); border-radius: 12px;
  padding: .85rem .95rem .7rem; position: relative; overflow: hidden; height: 7.4rem;
}
[class*="st-key-rdm-"] [data-testid="stMetric"] > div { display: flex; flex-direction: column;
  justify-content: space-between; height: 100%; }
[class*="st-key-rdm-"] [data-testid="stMetric"]::before {
  content: ""; position: absolute; left: 0; top: 0; right: 0; height: 4px; background: var(--rd-same);
}
.st-key-rdm-minor [data-testid="stMetric"]::before { background: var(--rd-minor); }
.st-key-rdm-revised [data-testid="stMetric"]::before { background: var(--rd-rev); }
.st-key-rdm-added [data-testid="stMetric"]::before { background: var(--rd-add); }
.st-key-rdm-deleted [data-testid="stMetric"]::before { background: var(--rd-del); }
.st-key-rdm-review [data-testid="stMetric"]::before { background: var(--rd-review); }
[class*="st-key-rdm-"] [data-testid="stMetricLabel"] p { font-size: .84rem; color: var(--rd-muted); line-height: 1.3;
  white-space: normal; }
[class*="st-key-rdm-"] [data-testid="stMetricValue"] { font-size: 2rem; font-weight: 600; letter-spacing: -.03em;
  font-variant-numeric: tabular-nums; }
.st-key-rdm-same [data-testid="stMetricValue"] { color: var(--rd-faint); }

/* --- change map (signature element) --------------------------------------- */
.rd-map { background: var(--rd-surface); border: 1px solid var(--rd-rule); border-radius: 14px;
  padding: 1.1rem 1.35rem 1rem; margin: 1rem 0 .4rem; }
.rd-map-row { display: grid; grid-template-columns: 7.5rem 1fr; column-gap: 1rem; }
.rd-map-name { font-weight: 600; font-size: 1rem; font-variant-numeric: tabular-nums; align-self: end;
  padding-bottom: .25rem; }
.rd-map-row.rd-new .rd-map-name { align-self: start; padding: .25rem 0 0; }
.rd-map-name span { display: block; font-weight: 400; font-size: .8rem; color: var(--rd-muted); }
.rd-strip { display: flex; gap: 1px; height: 64px; }
.rd-old .rd-strip { align-items: flex-end; }
.rd-new .rd-strip { align-items: flex-start; }
.rd-strip i { flex: 1 1 0; min-width: 1px; border-radius: 1px; background: var(--rd-same); }
.rd-old .rd-strip { border-bottom: 1px solid var(--rd-ink); padding-bottom: 2px; }
.rd-new .rd-strip { padding-top: 2px; }
.rd-strip i.same { background: var(--rd-same); } .rd-strip i.minor { background: var(--rd-minor); }
.rd-strip i.revised { background: var(--rd-rev); } .rd-strip i.added { background: var(--rd-add); }
.rd-strip i.deleted { background: var(--rd-del); } .rd-strip i.review { background: var(--rd-review); }
.rd-strip i:hover { filter: brightness(.82); }
.rd-map-axis { display: grid; grid-template-columns: 7.5rem 1fr; column-gap: 1rem; margin-top: .55rem; }
.rd-map-axis div { display: flex; justify-content: space-between; font-size: .8rem; color: var(--rd-muted); }
.rd-map-note { font-size: .86rem; line-height: 1.45; color: var(--rd-muted); margin: .45rem 0 1.4rem; }
@media (prefers-reduced-motion: no-preference) {
  .rd-strip i { animation: rd-grow .55s cubic-bezier(.2,.7,.2,1) both; animation-delay: calc(var(--d) * 1.6ms); }
  .rd-old .rd-strip i { transform-origin: bottom; } .rd-new .rd-strip i { transform-origin: top; }
  @keyframes rd-grow { from { transform: scaleY(0); } to { transform: scaleY(1); } }
}

/* --- passage cards -------------------------------------------------------- */
.rd-card { background: var(--rd-surface); border: 1px solid var(--rd-rule); border-radius: 14px;
  margin: 0 0 1rem; overflow: hidden; }
.rd-card-head { display: flex; flex-wrap: wrap; align-items: center; gap: .6rem 1rem; padding: .95rem 1.25rem .2rem; }
.rd-rank { font-size: 1.05rem; font-weight: 600; font-variant-numeric: tabular-nums; color: var(--rd-muted); min-width: 2.2rem; }
.rd-chip { display: inline-flex; align-items: center; gap: .45rem; font-size: .86rem; font-weight: 600;
  padding: .22rem .7rem .22rem .6rem; border-radius: 999px; background: var(--rd-paper); color: var(--rd-ink); }
.rd-chip::before { content: ""; width: .55rem; height: .55rem; border-radius: 50%; background: var(--c, var(--rd-same)); }
.rd-tag { font-size: .8rem; color: var(--rd-muted); border: 1px solid var(--rd-rule); border-radius: 999px;
  padding: .12rem .6rem; margin-left: -.5rem; }
.rd-stats { display: flex; flex-wrap: wrap; gap: .4rem 1.3rem; margin-left: auto; font-size: .86rem; color: var(--rd-muted); }
.rd-stats b { color: var(--rd-ink); font-weight: 600; margin-left: .3rem; }
.rd-meter { display: inline-block; width: 3.2rem; height: 5px; border-radius: 3px; background: var(--rd-rule-soft);
  vertical-align: middle; margin-left: .45rem; overflow: hidden; }
.rd-meter i { display: block; height: 100%; background: var(--rd-ink); border-radius: 3px; }
.rd-card .rd-why { font-size: .92rem; color: #3D414A; line-height: 1.5; margin: .35rem 1.25rem .95rem 4.45rem; max-width: 62rem; }
.rd-panes { display: grid; grid-template-columns: 1fr 1fr; border-top: 1px solid var(--rd-rule-soft); }
.rd-pane { padding: .9rem 1.25rem 1.15rem; min-width: 0; }
.rd-pane + .rd-pane { border-left: 1px solid var(--rd-rule-soft); }
.rd-pane-head { display: flex; flex-wrap: wrap; gap: .2rem .6rem; align-items: baseline; margin-bottom: .45rem; }
.rd-pane-head b { font-size: .9rem; font-weight: 600; }
.rd-pane-head span { font-size: .8rem; color: var(--rd-muted); overflow-wrap: anywhere; }
.rd-text { font-family: var(--rd-serif); font-size: 1.04rem; line-height: 1.62; color: var(--rd-ink);
  overflow-wrap: anywhere; max-width: 70ch; }
.rd-text.rd-heading { font-weight: 500; font-style: italic; }
.rd-empty { font-family: var(--rd-sans); font-size: .9rem; color: var(--rd-muted); line-height: 1.5;
  background: repeating-linear-gradient(135deg, transparent 0 7px, rgba(140,147,160,.08) 7px 8px);
  border-radius: 8px; padding: .8rem .9rem; }
.rd-del { color: var(--rd-del); background: var(--rd-del-bg); text-decoration: line-through;
  text-decoration-thickness: 1.5px; border-radius: 2px; padding: 0 1px; }
.rd-add { color: var(--rd-add); background: var(--rd-add-bg); text-decoration: underline double;
  text-underline-offset: .2em; border-radius: 2px; padding: 0 1px; }
.rd-key { display: flex; flex-wrap: wrap; gap: .4rem 1.4rem; font-size: .86rem; color: var(--rd-muted); margin: .4rem 0 1rem; }
.rd-key .rd-del, .rd-key .rd-add { font-family: var(--rd-serif); font-size: .98rem; }
.rd-summary { font-size: 1rem; margin: 1.4rem 0 .9rem; color: var(--rd-ink); }
.rd-summary span { color: var(--rd-muted); }

/* --- other views ------------------------------------------------------------ */
[data-testid="stChatMessage"] { background: var(--rd-surface); border: 1px solid var(--rd-rule-soft); border-radius: 14px; }
[data-testid="stMetric"] [data-testid="stMetricValue"] { font-variant-numeric: tabular-nums; letter-spacing: -.02em; }

@media (max-width: 760px) {
  .rd-pair { grid-template-columns: 1fr; }
  .rd-pair-gap { width: auto; height: 2.2rem; border: 0; border-top: 1px solid var(--rd-rule-soft);
    border-bottom: 1px solid var(--rd-rule-soft); }
  .rd-pair-gap svg { transform: rotate(90deg); }
  .rd-panes { grid-template-columns: 1fr; }
  .rd-pane + .rd-pane { border-left: 0; border-top: 1px solid var(--rd-rule-soft); }
  .rd-card .rd-why { margin-left: 1.25rem; }
  .rd-stats { margin-left: 0; }
  .rd-map-row, .rd-map-axis { grid-template-columns: 4.6rem 1fr; column-gap: .6rem; }
}
"""

_MARK = ('<svg width="26" height="26" viewBox="0 0 26 26" aria-hidden="true">'
         '<rect x="2" y="5" width="22" height="4" rx="2" fill="#C9CDD4"/>'
         '<rect x="2" y="11" width="13" height="4" rx="2" fill="#1A1C22"/>'
         '<rect x="17" y="11" width="7" height="4" rx="2" fill="#C23A2B"/>'
         '<rect x="2" y="17" width="16" height="4" rx="2" fill="#1E7A4C"/></svg>')
_ARROW = ('<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
          'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>')


def esc(value) -> str:
    return html.escape("" if value is None else str(value))


def inject() -> None:
    st.markdown(f"<style>{_CSS}</style>", unsafe_allow_html=True)


def sidebar_brand() -> None:
    st.sidebar.markdown(
        f'<div class="rd-brand">{_MARK}<b>riskdiff</b></div>'
        '<p class="rd-brand-sub">Year-over-year changes in 10-K risk factors</p>',
        unsafe_allow_html=True)


def page_header(title: str, lede: str = "") -> None:
    st.markdown(f'<div class="rd-page"><div class="rd-h1" role="heading" aria-level="1">{esc(title)}</div>'
                + (f"<p>{esc(lede)}</p>" if lede else "") + "</div>", unsafe_allow_html=True)


def step(number: int, title: str, note: str = "") -> None:
    st.markdown(f'<div class="rd-step"><span class="rd-step-n" aria-hidden="true">{number}</span><div class="rd-h2" role="heading" aria-level="2">{esc(title)}</div>'
                + (f"<p>{esc(note)}</p>" if note else "") + "</div>", unsafe_allow_html=True)


def fmt_date(value) -> str:
    if isinstance(value, (date, datetime)):
        d = value
    else:
        try:
            d = date.fromisoformat(str(value)[:10])
        except ValueError:
            return esc(value)
    return f"{d:%b} {d.day}, {d.year}"


def hero(company: str, ticker: str, old_rec: dict, new_rec: dict) -> None:
    same = old_rec["filing_id"] == new_rec["filing_id"]
    lede = ("Choose two different annual reports to compare." if same else
            f"What {company} changed in its Item 1A risk factors between the "
            f"{old_rec['fiscal_year']} and {new_rec['fiscal_year']} annual reports.")
    st.markdown(
        f'<header class="rd-hero"><div class="rd-h1" role="heading" aria-level="1">{esc(company)}<small>{esc(ticker)}</small></div>'
        f'<p class="rd-lede">{esc(lede)}</p>'
        '<p class="rd-fine">Labels are preliminary, unvalidated flags that point a reviewer at text worth '
        "reading. A wording change does not prove a change in business risk, and nothing here predicts "
        "stock prices.</p></header>", unsafe_allow_html=True)


def _slip(role: str, rec: dict) -> str:
    links = []
    if rec.get("source_url"):
        links.append(f'<a href="{esc(rec["source_url"])}" target="_blank" rel="noopener">SEC document</a>')
    if rec.get("index_url"):
        links.append(f'<a href="{esc(rec["index_url"])}" target="_blank" rel="noopener">Filing index</a>')
    return (f'<div class="rd-slip"><div class="rd-slip-role">{esc(role)}</div>'
            f'<div class="rd-slip-year">{esc(rec["fiscal_year"])}<span>Form {esc(rec.get("form", "10-K"))}</span></div>'
            f'<dl><dt>Period ended</dt><dd>{fmt_date(rec["fiscal_period_end"])}</dd>'
            f'<dt>Filed</dt><dd>{fmt_date(rec["filing_date"])}</dd>'
            f'<dt>Accession</dt><dd>{esc(rec.get("accession_number"))}</dd></dl>'
            f'<div class="rd-slip-links">{"".join(links)}</div></div>')


def filing_pair(old_rec: dict, new_rec: dict) -> None:
    st.markdown(f'<div class="rd-pair">{_slip("Earlier filing", old_rec)}'
                f'<div class="rd-pair-gap">{_ARROW}</div>{_slip("Later filing", new_rec)}</div>',
                unsafe_allow_html=True)


def diagnostics(meta: dict) -> None:
    share = (f"{meta['section_chars'] / meta['doc_chars']:.0%}" if meta.get("doc_chars") else "n/a")
    cells = [("Method", str(meta["method"]).replace("_", " ")), ("Section length", f"{meta['section_chars']:,} chars"),
             ("Share of filing", share),
             ("Passages", f"{meta['n_paragraphs']:,}"), ("Headings", f"{meta['n_headings']:,}")]
    st.markdown('<div class="rd-diag">' + "".join(
        f"<div><span>{esc(k)}</span><b>{esc(v)}</b></div>" for k, v in cells) + "</div>",
        unsafe_allow_html=True)


def excerpts(start: list[str], end: list[str], start_marker: str, end_marker: str) -> None:
    body = [f'<div class="rd-map-note">Starts at <b>{esc(start_marker)}</b></div>']
    body += [f'<div class="rd-excerpt">{esc(t)}{"…" if len(t) >= 300 else ""}</div>' for t in start]
    body.append('<div class="rd-excerpt-gap">…</div>')
    body += [f'<div class="rd-excerpt">{esc(t)}{"…" if len(t) >= 300 else ""}</div>' for t in end]
    body.append(f'<div class="rd-map-note">Ends before <b>{esc(end_marker)}</b></div>')
    st.markdown("".join(body), unsafe_allow_html=True)


def metric_key(label: str) -> str:
    return f"rdm-{LABELS[label][0]}"


def _ticks(rows: list[dict], side: str) -> tuple[str, int]:
    placed = sorted((r for r in rows if r[side]), key=lambda r: r[side]["order"])
    out = []
    for i, r in enumerate(placed):
        slug = LABELS[r["label"]][0]
        height = 14 if r["label"] == changes.UNCHANGED else round(22 + 78 * r["priority"])
        tip = f"#{r['rank']} {r['label']}: {r[side]['text'][:90]}"
        out.append(f'<i class="{slug}" style="height:{min(height, 100)}%;--d:{i}" title="{esc(tip)}"></i>')
    return "".join(out), len(placed)


def change_map(result: dict) -> None:
    rows = result["rows"]
    old_ticks, n_old = _ticks(rows, "old")
    new_ticks, n_new = _ticks(rows, "new")
    old_fy, new_fy = result["old_filing"]["fiscal_year"], result["new_filing"]["fiscal_year"]
    st.markdown(
        '<div class="rd-map" role="img" aria-label="Change map: every passage of both filings in document order, '
        'coloured by change label, taller bars have higher review priority">'
        f'<div class="rd-map-row rd-old"><div class="rd-map-name">{esc(old_fy)}<span>{n_old} passages</span></div>'
        f'<div class="rd-strip">{old_ticks}</div></div>'
        f'<div class="rd-map-row rd-new"><div class="rd-map-name">{esc(new_fy)}<span>{n_new} passages</span></div>'
        f'<div class="rd-strip">{new_ticks}</div></div>'
        '<div class="rd-map-axis"><span></span><div><span>Start of Item 1A</span><span>End of Item 1A</span></div></div>'
        "</div>"
        '<div class="rd-map-note">Each bar is one passage in document order. Colour is the change label above; '
        "taller bars rank higher for review. Hover a bar to preview it.</div>",
        unsafe_allow_html=True)


def _pane(fy: str, par: dict | None, body_html: str | None, missing: str) -> str:
    if par is None:
        return (f'<div class="rd-pane"><div class="rd-pane-head"><b>{esc(fy)}</b></div>'
                f'<div class="rd-empty">{esc(missing)}</div></div>')
    context = " › ".join(x for x in (par["section"], par["heading"]) if x)
    is_heading = par["kind"] == "heading"
    head = f'<b>{esc(fy)}</b><span>{esc(par["id"])}{" (heading)" if is_heading else ""}</span>'
    if context:
        head += f'<span>Under {esc(context[:160])}</span>'
    cls = "rd-text rd-heading" if is_heading else "rd-text"
    return f'<div class="rd-pane"><div class="rd-pane-head">{head}</div><div class="{cls}">{body_html}</div></div>'


def passage_card(r: dict, old_fy: str, new_fy: str, old_html: str | None, new_html: str | None) -> None:
    slug, colour = LABELS[r["label"]]
    stats = [f'<span>Priority<b>{r["priority"]:.2f}</b><span class="rd-meter"><i style="width:{r["priority"]:.0%}"></i></span></span>']
    if r["similarity"] is not None:
        stats.append(f'<span>Similarity<b>{r["similarity"]:.2f}</b></span>')
    else:
        stats.append("<span>Unmatched</span>")
    if r["change_ratio"] is not None:
        stats.append(f'<span>Tokens changed<b>{r["change_ratio"]:.0%}</b></span>')
    tags = "".join(f'<span class="rd-tag">{esc(c.replace("_", " "))}</span>'
                   for c in r.get("risk_categories", []) if c != "other")
    old_pane = _pane(old_fy, r["old"], old_html,
                     "Nothing in the earlier filing was matched to this passage. It may be new, "
                     "or its counterpart fell below the matching threshold.")
    new_pane = _pane(new_fy, r["new"], new_html,
                     "Nothing in the later filing was matched to this passage. It may have been removed, "
                     "or its counterpart fell below the matching threshold.")
    st.markdown(
        f'<article class="rd-card"><div class="rd-card-head"><span class="rd-rank">{r["rank"]}</span>'
        f'<span class="rd-chip" style="--c:{colour}">{esc(r["label"])}</span>'
        f'{tags}<div class="rd-stats">{"".join(stats)}</div></div>'
        f'<div class="rd-why">{esc(r["reason"])}</div>'
        f'<div class="rd-panes">{old_pane}{new_pane}</div></article>', unsafe_allow_html=True)


def diff_key() -> None:
    st.markdown('<div class="rd-key"><span><span class="rd-del">struck in red</span> only in the earlier passage</span>'
                '<span><span class="rd-add">underlined in green</span> only in the later passage</span>'
                "<span>The filing on SEC.gov is the authoritative text.</span></div>",
                unsafe_allow_html=True)


def plotly_layout(fig, height: int = 420):
    fig.update_layout(
        height=height, margin={"t": 30, "b": 40, "l": 10, "r": 10},
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font={"family": FONT, "color": INK, "size": 13},
        hoverlabel={"font": {"family": FONT}, "bgcolor": "#FFFFFF", "bordercolor": RULE},
        xaxis={"gridcolor": "#E7E9E4", "linecolor": RULE, "zeroline": False},
        yaxis={"gridcolor": "#E7E9E4", "linecolor": RULE, "zeroline": False, "side": "right"},
    )
    return fig
