"""Protect the real workspace while preparing and resetting demo storage."""
import hashlib
import os
from pathlib import Path
import shutil
import socket

import pytest
import sqlalchemy as sa

from riskdiff import config, db, demo
from riskdiff.research import Research


@pytest.fixture(scope="module")
def initial(tmp_path_factory):
    root = tmp_path_factory.mktemp("initial-demo")
    original_data = config.DATA_DIR
    source = config.ROOT / "data" / "extracted" / "INTC_FY2024.paragraphs.json"
    original_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    manifest = demo.prepare(root)
    assert manifest["counts"] == {
        "companies": 10, "filings": 20, "paragraphs": 3412, "comparisons": 0,
        "change_rows": 0, "stock_snapshots": 0, "agent_logs": 0,
    }
    assert config.DATA_DIR == original_data
    assert hashlib.sha256(source.read_bytes()).hexdigest() == original_hash
    assert demo.prepare(root) == manifest
    return root


@pytest.fixture
def prepared(initial, tmp_path):
    root = tmp_path / "demo"
    shutil.copytree(initial / "baseline", root / "baseline")
    return root


def test_initial_snapshot_preserves_provenance_and_intel_warning(initial):
    engine = sa.create_engine(sa.URL.create("sqlite", database=str(initial / "baseline/workspace.sqlite3")))
    try:
        repository = db.Repository(engine)
        intel = repository.filing("INTC_FY2024")
        assert intel["n_paragraphs"] == 162
        assert intel["warnings_json"]
        assert intel["source_url"].startswith("https://www.sec.gov/")
        assert len(intel["raw_sha256"]) == 64
    finally:
        engine.dispose()


def test_reset_archives_activity_and_source_edits(prepared):
    demo.reset(prepared)
    current = prepared / "current"
    engine = sa.create_engine(sa.URL.create("sqlite", database=str(current / "workspace.sqlite3")))
    try:
        repository = db.Repository(engine)
        repository.log_agent("Demo question", [], "Demo answer")
        repository.save_snapshot({"ticker": "AAPL", "price": 200, "currency": "USD",
                                  "as_of_utc": "2026-12-01T12:00:00+00:00"})
        filings = sorted(repository.filings("AAPL"), key=lambda f: f["fiscal_period_end"])
        Research(repository).compare(filings[0], filings[1], "tfidf", 0.3, 0.15, True)
    finally:
        engine.dispose()
    manual = current / "data/manual/INTC_FY2024.txt"
    manual.parent.mkdir()
    manual.write_text("A demo-only manual replacement.", encoding="utf-8")
    extracted = current / "data/extracted/INTC_FY2024.txt"
    extracted.write_text("Edited demo content.", encoding="utf-8")
    result = demo.reset(prepared)
    assert demo.database_counts(current / "workspace.sqlite3") == result["counts"]
    assert not manual.exists()
    assert demo.hashes(current) == demo.verify(prepared)["files"]
    backup = Path(result["backup"])
    assert demo.database_counts(backup / "workspace.sqlite3")["agent_logs"] == 1
    assert demo.database_counts(backup / "workspace.sqlite3")["stock_snapshots"] == 1
    assert demo.database_counts(backup / "workspace.sqlite3")["comparisons"] == 1
    assert (backup / "data/manual/INTC_FY2024.txt").read_text() == "A demo-only manual replacement."


def test_corrupt_snapshot_does_not_change_current_demo(prepared):
    demo.reset(prepared)
    before = demo.hashes(prepared / "current")
    with (prepared / "baseline/workspace.sqlite3").open("ab") as stream:
        stream.write(b"invalid snapshot")
    with pytest.raises(ValueError, match="snapshot has changed"):
        demo.reset(prepared)
    assert demo.hashes(prepared / "current") == before
    assert not (prepared / "backups").exists()


def test_failed_install_restores_previous_demo(prepared, monkeypatch):
    demo.reset(prepared)
    current = prepared / "current"
    (current / "previous-demo.txt").write_text("Keep this state.", encoding="utf-8")
    before = demo.hashes(current)
    original = Path.rename

    def fail_install(self, target):
        if self.name.startswith("restore-") and Path(target) == current:
            raise OSError("Simulated installation failure")
        return original(self, target)

    monkeypatch.setattr(Path, "rename", fail_install)
    with pytest.raises(OSError, match="installation failure"):
        demo.reset(prepared)
    assert demo.hashes(current) == before


def test_serve_isolates_data_and_preserves_model_configuration(prepared, monkeypatch):
    import uvicorn
    demo.reset(prepared)
    monkeypatch.setenv("RISKDIFF_DATABASE_URL", "sqlite:///original.sqlite3")
    monkeypatch.setenv("LLM_MODEL", "test-configured-model")
    monkeypatch.setenv("LLM_REASONING_EFFORT", "medium")
    original_data = config.DATA_DIR

    def inspect_server(app, **kwargs):
        assert kwargs == {"host": "127.0.0.1", "port": 8123}
        assert config.DATA_DIR == prepared / "current/data"
        assert config.MANUAL_DIR == prepared / "current/data/manual"
        assert config.EXTRACTED_DIR == prepared / "current/data/extracted"
        assert config.CACHE_DIR == prepared / "current/data/cache"
        assert sa.make_url(os.environ["RISKDIFF_DATABASE_URL"]).database == str(prepared / "current/workspace.sqlite3")
        assert os.environ["LLM_MODEL"] == "test-configured-model"
        assert os.environ["LLM_REASONING_EFFORT"] == "medium"

    monkeypatch.setattr(uvicorn, "run", inspect_server)
    demo.serve(8123, prepared)
    assert config.DATA_DIR == original_data
    assert os.environ["RISKDIFF_DATABASE_URL"] == "sqlite:///original.sqlite3"


def test_outside_paths_are_rejected(tmp_path):
    with pytest.raises(ValueError, match="inside the managed directory"):
        demo.checked(tmp_path / "demo", tmp_path / "original.sqlite3")
    with pytest.raises(ValueError, match="inside the managed directory"):
        demo.checked(tmp_path, tmp_path / "demo/../original.sqlite3")


def test_running_api_prevents_offline_reset():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        with pytest.raises(ValueError, match="Stop the API"):
            demo.require_stopped(listener.getsockname()[1])
