# Riskdiff design system

Riskdiff is a corporate disclosure research workspace with four React pages:
disclosure comparison, research assistant, market monitor, and Data & sources.
Contract drafting, compliance verdicts, and invented accuracy metrics are outside
scope. All interface copy is English.

## Architecture

`frontend/src/App.tsx` owns navigation and disclosure comparison. The other pages
load on first visit and retain state when hidden. FastAPI calls existing Python
research services. The legacy Streamlit presentation layer has been removed.

## Tokens

Tokens live in `frontend/src/styles.css`; page layouts live in
`frontend/src/workspace-pages.css`.

| Role | Token / value |
| --- | --- |
| Canvas | `--canvas`: #EDF2F8 |
| Surface | `--surface`: #FFFFFF |
| Primary brand | `--navy`: #13233E |
| Primary text | `--ink`: #17243A |
| Secondary text | `--muted`: #596980 |
| Accent | `--accent`: #5862C9 |
| Selected surface | `--accent-soft`: #EEF0FC |
| Border | `--line`: rgba(15, 23, 42, 0.085) |
| Card radius | `--radius`: 16px |
| Depth | `--shadow`, `--shadow-raised`: layered soft shadows |
| Focus | `--focus`: an indigo halo with a visible outline |

The canvas stays blue-gray; white identifies content cards and documents. Inter
controls and Newsreader headings/document text are bundled locally. Numbers use
tabular figures. Status badges combine text and a dot on a tinted surface. Change
colors describe wording differences, not verified financial or legal severity.

## Interaction and accessibility

The header is sticky and translucent. Cards and buttons have restrained hover
transitions; reduced-motion preferences disable nonessential movement. Controls
have explicit focus, disabled, loading, and error states. Native dialogs retain
focus and restore it to the opener. Long tables scroll within their containers.

At narrow widths, navigation becomes a drawer, documents and prompt cards stack,
conversation history becomes a compact rail, and metrics use two columns. Backend
data is never replaced with illustrative figures to improve appearance.

Run `npm run test:e2e` from `frontend` with the API and Vite running. Tests cover
real disclosure exports, source review, conversations, market range semantics,
responsive layouts, and axe accessibility scans. See [React workspace](react_workspace.md).
