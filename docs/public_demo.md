# Temporary public demo

The built React website and FastAPI are shared through a Cloudflare Quick Tunnel.
Visitors use a public HTTPS URL. The application, database, and model still run on
the host computer. No cloud account, domain, commit, or push is required. This is
temporary sharing, not a permanent cloud deployment.

For repeatable demonstrations, use the [isolated demo reset](demo_reset.md). It
preloads the bundled ten companies and twenty filings and restores them with
`scripts/reset_demo.ps1`, preserving the original database and an existing tunnel URL.

## Prepare

Install dependencies following [README](../README.md), then build:

```powershell
cd frontend
npm ci
npm run build
cd ..
```

Install `cloudflared` from the [official downloads](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/).
On Windows, put `cloudflared.exe` in the ignored `outputs/tools` directory, or on
PATH. This workspace's setup downloaded the official Windows binary and verified
its release SHA-256 digest.

Credentials remain in private `.env`; the browser does not receive them. Visitors
share the repository and can use research and source-management operations. This
public demo has no login or per-user database isolation.

## Update an existing Windows host

From the checkout used by the running API, switch to the reviewed branch and
rebuild the frontend with `npm --prefix frontend run build`. Run
`npm --prefix frontend ci` first if frontend dependencies are missing. The
full-text feature uses the existing Python and frontend dependencies.

Keep the host's existing `.env` and database. Set `SEC_USER_AGENT` to the project
name and a real contact email for live retrieval. For OpenAI chat, use
`LLM_API_KEY` and `LLM_MODEL`. For DeepSeek chat, set `LLM_PROVIDER=deepseek`,
`LLM_MODEL=deepseek-flash` and `DEEPSEEK_API_KEY`. On startup the app creates
`filing_documents` and `filing_passages`.
On a MySQL host where the app cannot create tables, an administrator can apply
the missing table definitions from `sql/schema.sql`. Older filings acquire their
full-text index on demand.

Stop the old API process, then use its original launch mode from the repository root:

| Existing database | Restart command |
| --- | --- |
| SQLite or MySQL selected in `.env` | `.\.venv\Scripts\python.exe -m uvicorn riskdiff.api:app --host 127.0.0.1 --port 8000` |
| Prepared demo under `data/cache/demo/current` | `.\.venv\Scripts\python.exe -m riskdiff.demo serve --port 8000` |

The demo `serve` command reopens its current data. The separate reset script
restores the original snapshot. An existing tunnel can stay connected to port
8000 during the API restart. Check `/api/health` for the expected database and
`/api/agent/status` for `available: true`, then open the Research assistant and
ask a company question to verify live retrieval and citations.

## Start on Windows

From the repository root, start FastAPI and keep it running:

```powershell
.\.venv\Scripts\python.exe -m uvicorn riskdiff.api:app --host 127.0.0.1 --port 8000
```

Reuse an existing server if it serves the current build at `http://127.0.0.1:8000/`.
In another terminal from the repository root:

```powershell
.\scripts\share_demo.ps1
```

The helper starts a hidden tunnel, prints the URL, and saves its PID and URL in
`outputs/public-demo.json`. Logs are in `outputs/public-demo.stderr.log`. Repeating
the command reuses the managed tunnel. Port 8000 serves both the built frontend and
API; Vite on port 5173 is unnecessary for this demo.

Open the URL and test a comparison, research question, chart ranges, and source
inspection. Keep the computer awake and connected. Browser histories/watchlists
are separate for each origin, so a new tunnel hostname has separate local history.

## Stop sharing

```powershell
.\scripts\share_demo.ps1 -Stop
```

This stops only the managed tunnel. Local services and data remain. Stop FastAPI
with Ctrl+C in its terminal when it is no longer needed. A restarted Quick Tunnel
gets a different URL; generate the final link near the demo and share that address.

On macOS/Linux, install `cloudflared`, start the API, then run:

```sh
cloudflared tunnel --no-autoupdate --protocol http2 --url http://127.0.0.1:8000
```

Stop the foreground tunnel with Ctrl+C. Quick Tunnels have no uptime guarantee and
do not support SSE; the assistant currently returns a completed response instead
of an SSE stream. See [Cloudflare documentation](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/).

## GitHub and permanent hosting

GitHub Pages can host React's built files but cannot run this Python backend.
GitHub Actions can deploy to another host; it is not the running web service.
This demo does not change GitHub or stop an independently hosted legacy app. A
future cloud deployment needs a Python/container runtime and persistent storage.
