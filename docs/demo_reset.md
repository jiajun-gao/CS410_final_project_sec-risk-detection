# Isolated demo data and one-command reset

The demo uses a separate SQLite database and separate copies of the bundled filing
files. It starts with ten companies, twenty annual reports, and 3,412 extracted
passages. Existing source warnings, including Intel FY2024's boundary warning, are
retained. The initial snapshot has no comparisons, market snapshots, or agent logs.

## Prepare or reset on Windows

Install the Python dependencies and build the React frontend as described in the
[README](../README.md). From the repository root, run:

```powershell
.\scripts\reset_demo.ps1
```

On the first run, the command creates and verifies an initial snapshot from the
bundled local files. No SEC download or model request is needed. It then:

1. Stops only this workspace's recognized API process on port 8000.
2. Archives the previous demo directory, if one exists.
3. Restores the initial database and source files, checking their SHA-256 hashes.
4. Starts the existing FastAPI application with the isolated demo storage.
5. Checks that the API returns ten companies and twenty filings, and reports its model.

The Cloudflare tunnel is not stopped or restarted, so an existing public URL stays
the same. Visitors may see a brief error while the API restarts. The command does
not create a tunnel if none is running; use `scripts/share_demo.ps1` separately.

Keep other demo browser tabs closed during a reset. Opening comparison or market
pages can immediately create new cached results or quotes, so activity counts may
increase after startup. New visitors share this demo database.

To create/verify the initial snapshot without stopping the API:

```powershell
.\scripts\reset_demo.ps1 -PrepareOnly
```

## Storage and preservation

All generated data is under the ignored `data/cache/demo` directory:

| Path | Purpose |
| --- | --- |
| `baseline/workspace.sqlite3` | Initial database with the bundled corpus |
| `baseline/data/` | Initial raw filings, extractions, and manifest |
| `baseline/snapshot.json` | Corpus inventory, table counts, and file hashes |
| `current/workspace.sqlite3` | Database used by the running demo |
| `current/data/` | Demo-only manual replacements, extractions, and caches |
| `backups/<timestamp>-<id>/` | Complete demo state retained before each reset |

The original database (normally `data/cache/riskdiff.sqlite3`), original filing
files, private `.env`, API key, model, and reasoning effort are not changed. The
demo launcher overrides only the database URL and data paths inside its own process.
Model settings still load from the private `.env` as before. Existing environment
variables take precedence, following the application's normal configuration rules.

The initial snapshot is created once and reused. If its hashes or database integrity
check fails, reset stops before changing the current demo. Previous demo directories
are retained rather than deleted; they can contain user questions and manual edits.
Do not commit snapshots, databases, backups, or logs. No Git operations are performed.

The reset command restores shared backend state, not visitors' private browser storage.
Use a new InPrivate/incognito session for a fresh chat list and market watchlist. A
page refresh alone does not erase those lists. Deleted browser chats also do not erase
server logs until the database is reset.

## Start an existing demo without resetting it

When port 8000 is free, run:

```powershell
.\.venv\Scripts\python.exe -m riskdiff.demo serve --port 8000
```

Use this demo entry point after changing model settings. Starting plain
`uvicorn riskdiff.api:app` instead returns to the normal database configured in `.env`.
To return to normal operation, stop the demo API and use the normal README startup
command. Neither action needs to restart a still-running Cloudflare tunnel.

For manual operation on macOS/Linux, use `.venv/bin/python -m riskdiff.demo prepare`,
stop the API, run `.venv/bin/python -m riskdiff.demo reset`, and start with
`.venv/bin/python -m riskdiff.demo serve`. The offline reset command refuses to run
while port 8000 is accepting connections. Never replace database files under a running
API. Check `outputs/demo-api.stderr.log` if the Windows launcher cannot start it.
