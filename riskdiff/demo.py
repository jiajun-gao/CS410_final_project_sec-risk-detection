"""Isolated, reproducible demo storage; never rewrite the normal workspace or .env."""
from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
from uuid import uuid4

import sqlalchemy as sa

from . import config, db, ingest, pipeline
from .research import Research

DEMO_ROOT = config.ROOT / "data" / "cache" / "demo"
EMPTY_TABLES = ("comparisons", "change_rows", "stock_snapshots", "agent_logs")
# Format 1 snapshots predate the optional full-text archive. Keep their inventory
# readable before opening the live copy (which creates any missing tables).
SNAPSHOT_TABLES = ("companies", "filings", "paragraphs", *EMPTY_TABLES)


def checked(root: Path, path: Path) -> Path:
    """Reject links, junctions, and paths outside the exact managed directory."""
    root, path = root.absolute(), path.absolute()
    if root.resolve() != root or path.resolve() != path or not path.is_relative_to(root):
        raise ValueError("Demo paths must stay inside the managed directory without links or junctions.")
    return path


@contextmanager
def data_scope(directory: Path):
    """Scope file-based extraction and provider caches to this demo process only."""
    values = {
        "DATA_DIR": directory, "RAW_DIR": directory / "raw",
        "EXTRACTED_DIR": directory / "extracted", "MANUAL_DIR": directory / "manual",
        "CACHE_DIR": directory / "cache", "MANIFEST_PATH": directory / "manifest.json",
    }
    previous = {key: getattr(config, key) for key in values}
    try:
        for key, value in values.items():
            setattr(config, key, value)
        yield
    finally:
        for key, value in previous.items():
            setattr(config, key, value)


def hashes(directory: Path) -> dict[str, str]:
    result = {}
    for path in sorted(directory.rglob("*")):
        checked(directory, path)
        if path.is_file() and path != directory / "snapshot.json":
            result[path.relative_to(directory).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def database_counts(path: Path) -> dict[str, int]:
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("The demo database failed its integrity check.")
        if conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("The demo database has invalid foreign keys.")
        # Identifiers come exclusively from the application's fixed schema.
        return {name: conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
                for name in SNAPSHOT_TABLES}


def verify(root: Path = DEMO_ROOT) -> dict:
    baseline = checked(root, root / "baseline")
    checked(root, baseline / "snapshot.json")
    manifest = json.loads((baseline / "snapshot.json").read_text(encoding="utf-8"))
    if manifest.get("format") != 1 or manifest.get("files") != hashes(baseline):
        raise ValueError("The initial snapshot has changed. It will not be used for a reset.")
    counts = database_counts(baseline / "workspace.sqlite3")
    if (counts != manifest.get("counts") or counts["companies"] != 10 or counts["filings"] != 20
            or any(counts[table] for table in EMPTY_TABLES)):
        raise ValueError("The initial snapshot must contain ten companies, twenty filings, and no activity.")
    return manifest


def prepare(root: Path = DEMO_ROOT) -> dict:
    """Create the baseline once, using bundled local filings and no network calls."""
    checked(root, root).mkdir(parents=True, exist_ok=True)
    baseline = checked(root, root / "baseline")
    if baseline.exists():
        return verify(root)
    stage = checked(root, root / ("prepare-" + uuid4().hex))
    stage.mkdir()
    data = stage / "data"
    (data / "raw").mkdir(parents=True)
    (data / "extracted").mkdir()
    source = config.ROOT / "data"
    shutil.copy2(source / "manifest.json", data / "manifest.json")
    with data_scope(data):
        records = ingest.filing_records()
        source_records = {r["filing_id"]: r for r in ingest.load_manifest()["filings"]}
        tickers = sorted({record["ticker"] for record in records})
        if len(tickers) != 10 or len(records) != 20:
            raise ValueError("Expected the bundled ten-company, twenty-filing corpus.")
        for record in records:
            fid = record["filing_id"]
            # Validate the identifier before using it in a filesystem path.
            pipeline._paths(fid)
            raw = source / "raw" / f"{fid}.htm"
            if hashlib.sha256(raw.read_bytes()).hexdigest() != source_records[fid].get("raw_sha256"):
                raise ValueError(f"The bundled source checksum does not match for {fid}.")
            shutil.copy2(raw, data / "raw" / raw.name)
            for suffix in (".txt", ".paragraphs.json", ".extraction.json"):
                extracted = source / "extracted" / (fid + suffix)
                if extracted.exists():
                    shutil.copy2(extracted, data / "extracted" / extracted.name)
        engine = sa.create_engine(sa.URL.create("sqlite", database=str(stage / "workspace.sqlite3")))
        try:
            repository = db.Repository(engine)
            research = Research(repository)
            for record in records:
                # Manual overrides are deliberately absent in the isolated baseline.
                research.import_bundled(record)
            counts = database_counts(stage / "workspace.sqlite3")
        finally:
            engine.dispose()
    manifest = {
        "format": 1, "created_at": datetime.now(timezone.utc).isoformat(),
        "tickers": tickers, "filing_ids": sorted(r["filing_id"] for r in records),
        "counts": counts, "files": hashes(stage),
    }
    (stage / "snapshot.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    checked(root, stage).rename(checked(root, baseline))
    return verify(root)


def require_stopped(port: int):
    with socket.socket() as sock:
        sock.settimeout(1)
        if sock.connect_ex(("127.0.0.1", port)) == 0:
            raise ValueError(f"Stop the API on port {port} before restoring demo files.")


def reset(root: Path = DEMO_ROOT) -> dict:
    """Restore an offline demo and retain the previous directory as a full backup."""
    manifest = verify(root)
    current = checked(root, root / "current")
    stage = checked(root, root / ("restore-" + uuid4().hex))
    shutil.copytree(checked(root, root / "baseline"), stage)
    if hashes(stage) != manifest["files"]:
        raise ValueError("The restored copy did not match the snapshot; the current demo was not changed.")
    backup = None
    if current.exists():
        # Check the entire source tree before moving it, including manual edits.
        hashes(current)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup = checked(root, root / "backups" / (stamp + "-" + uuid4().hex[:8]))
        backup.parent.mkdir(exist_ok=True)
        checked(root, current).rename(backup)
    try:
        checked(root, stage).rename(current)
    except OSError:
        if backup is not None:
            checked(root, backup).rename(checked(root, current))
        raise
    return {"counts": manifest["counts"], "backup": str(backup) if backup else None,
            "database": str(current / "workspace.sqlite3")}


def serve(port: int = 8000, root: Path = DEMO_ROOT):
    """Launch the existing API with isolated storage and unchanged model settings."""
    verify(root)
    current = checked(root, root / "current")
    database_counts(checked(root, current / "workspace.sqlite3"))
    previous = os.environ.get("RISKDIFF_DATABASE_URL")
    os.environ["RISKDIFF_DATABASE_URL"] = sa.URL.create(
        "sqlite", database=str(current / "workspace.sqlite3")).render_as_string(hide_password=False)
    try:
        with data_scope(checked(root, current / "data")):
            import uvicorn
            from .api import create_app
            uvicorn.run(create_app(), host="127.0.0.1", port=port)
    finally:
        if previous is None:
            os.environ.pop("RISKDIFF_DATABASE_URL", None)
        else:
            os.environ["RISKDIFF_DATABASE_URL"] = previous


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "verify", "reset", "serve"))
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    checked(config.ROOT, DEMO_ROOT)
    try:
        if args.action == "serve":
            serve(args.port)
            return
        if args.action == "reset":
            require_stopped(args.port)
            result = reset()
        else:
            result = prepare() if args.action == "prepare" else verify()
            result = {key: result[key] for key in ("created_at", "tickers", "counts")}
        print(json.dumps(result, indent=2))
    except (ValueError, OSError, sa.exc.SQLAlchemyError, sqlite3.Error) as exc:
        parser.exit(1, f"Demo operation failed: {exc}\n")


if __name__ == "__main__":
    main()
