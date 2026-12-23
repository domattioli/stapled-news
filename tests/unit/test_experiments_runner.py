"""Unit tests for experiments package."""

import hashlib
import importlib
import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from stapled.db import connect
from stapled.experiments import __main__ as cli
from stapled.experiments import e1_recovery, runner
from stapled.experiments.runner import run_experiment


def test_manifest_append(tmp_path):
    """Test that manifest.json is created and appended correctly."""

    def dummy_fn(config, seed, out_dir):
        return {
            "outputs": [f"{out_dir}/output.txt"],
            "metrics": {"dummy_metric": 42},
        }

    # First run
    run_experiment("test_exp", dummy_fn, {"a": 1}, seed=42, out_dir=str(tmp_path))

    manifest_path = tmp_path / "manifest.json"
    assert manifest_path.exists()

    with open(manifest_path) as f:
        manifest = json.load(f)

    assert len(manifest) == 1
    assert manifest[0]["experiment"] == "test_exp"
    assert manifest[0]["seed"] == 42
    assert manifest[0]["metrics"] == {"dummy_metric": 42}
    assert "git_sha" in manifest[0]
    assert "config_hash" in manifest[0]
    assert "timestamp" in manifest[0]

    # Second run
    run_experiment("test_exp", dummy_fn, {"a": 2}, seed=43, out_dir=str(tmp_path))

    with open(manifest_path) as f:
        manifest = json.load(f)

    assert len(manifest) == 2
    assert manifest[1]["experiment"] == "test_exp"
    assert manifest[1]["seed"] == 43


def test_provenance_fields(tmp_path):
    """git_sha resolved from repo, git_dirty is bool, db_sha256 matches file bytes."""

    def dummy_fn(config, seed, out_dir):
        return {"outputs": [], "metrics": {}}

    db_file = tmp_path / "x.db"
    db_file.write_bytes(b"hello provenance" * 100000)

    entry = run_experiment("t", dummy_fn, {"db_path": str(db_file)}, seed=1, out_dir=str(tmp_path / "o"))
    assert entry["git_sha"] != "unknown"
    assert isinstance(entry["git_dirty"], bool)
    assert entry["db_sha256"] == hashlib.sha256(db_file.read_bytes()).hexdigest()

    entry2 = run_experiment("t", dummy_fn, {}, seed=1, out_dir=str(tmp_path / "o"))
    assert entry2["db_sha256"] is None
    entry3 = run_experiment("t", dummy_fn, {"db_path": str(tmp_path / "missing.db")}, seed=1,
                            out_dir=str(tmp_path / "o"))
    assert entry3["db_sha256"] is None


def test_main_accepts_e4_uci_and_rejects_unknown(tmp_path, monkeypatch):
    calls = []

    def fake_run_experiment(experiment_id, fn, config, seed, out_dir="results"):
        calls.append((experiment_id, fn, config, seed, out_dir))
        return {"seed": seed, "outputs": [], "git_sha": "abcdef012345", "config_hash": "0" * 64, "metrics": {}}

    monkeypatch.setattr(cli, "run_experiment", fake_run_experiment)

    cli.main(["e4_uci", "--db-path", "my.db", "--seed", "10", "--n-seeds", "2",
              "--out-dir", str(tmp_path)])
    assert [c[3] for c in calls] == [10, 11]
    assert calls[0][1] is cli.e4_external.run
    assert calls[0][2] == {"db_path": "my.db", "min_outlets": 2, "batch_size": 32,
                           "min_articles_per_outlet": 5, "min_obs": 3}
    assert calls[0][4].endswith("seed_10") and calls[1][4].endswith("seed_11")

    calls.clear()
    cli.main(["e4_uci", "--out-dir", str(tmp_path)])
    assert calls[0][2]["db_path"] == "uci.db"
    assert calls[0][4] == str(tmp_path)

    with pytest.raises(SystemExit) as exc:
        cli.main(["e99"])
    assert exc.value.code != 0


def test_config_hash_stable(tmp_path):
    """Test that same config produces same hash, different config produces different hash."""

    def dummy_fn(config, seed, out_dir):
        return {"outputs": [], "metrics": {}}

    config_a = {"x": 1, "y": 2}
    config_b = {"y": 2, "x": 1}  # Same but different order
    config_c = {"x": 1, "y": 3}  # Different value

    entry_a = run_experiment("test", dummy_fn, config_a, 42, out_dir=str(tmp_path))
    entry_b = run_experiment("test", dummy_fn, config_b, 42, out_dir=str(tmp_path))
    entry_c = run_experiment("test", dummy_fn, config_c, 42, out_dir=str(tmp_path))

    # a and b should have same hash (same content, different order)
    assert entry_a["config_hash"] == entry_b["config_hash"]

    # a and c should have different hash
    assert entry_a["config_hash"] != entry_c["config_hash"]


def test_e1_quick_runs(tmp_path):
    """Test e1 experiment with quick mode (2 seeds)."""

    # Create minimal synth config in temp dir
    synth_config_path = tmp_path / "synth.yml"
    synth_config_path.write_text(
        """
outlets:
  - name: "outlet-1"
    reliability: 0.8
    bias: 0.0
    calibration: 1.0
  - name: "outlet-2"
    reliability: 0.7
    bias: 0.1
    calibration: 0.9
  - name: "outlet-3"
    reliability: 0.6
    bias: -0.1
    calibration: 1.1

n_events: 10
articles_per_event_per_outlet: 1
"""
    )

    config = {
        "quick": True,
        "synth_config_path": str(synth_config_path),
    }

    out_dir = tmp_path / "e1_output"
    entry = run_experiment("e1", e1_recovery.run, config, seed=42, out_dir=str(out_dir))

    # Check CSV exists
    csv_path = out_dir / "e1_recovery.csv"
    assert csv_path.exists()

    # Parse CSV
    with open(csv_path) as f:
        lines = f.readlines()

    assert lines[0].strip() == "seed,method,rho"
    # 2 seeds × 5 methods = 10 rows + header
    assert len(lines) == 11

    # Check each row is valid
    for line in lines[1:]:
        parts = line.strip().split(",")
        assert len(parts) == 3
        seed_idx = int(parts[0])
        method = parts[1]
        rho = float(parts[2])

        assert 0 <= seed_idx < 2
        assert method in ["online_em_dedup", "online_em_nodedup", "majority", "weighted_majority", "batch_ds"]
        assert -1 <= rho <= 1

    # Check PNG exists
    png_path = out_dir / "e1_recovery.png"
    assert png_path.exists()
    assert png_path.stat().st_size > 0

    # Check manifest
    manifest_path = out_dir / "manifest.json"
    assert manifest_path.exists()

    with open(manifest_path) as f:
        manifest = json.load(f)

    assert len(manifest) == 1
    assert manifest[0]["experiment"] == "e1"

    # Check metrics
    metrics = entry["metrics"]
    assert "mean_rho" in metrics
    assert "ci95" in metrics
    assert "gate_rho_ge_0.8" in metrics

    assert "online_em_dedup" in metrics["mean_rho"]
    online_em_dedup_mean = metrics["mean_rho"]["online_em_dedup"]
    assert isinstance(online_em_dedup_mean, float)
    assert -1 <= online_em_dedup_mean <= 1


@pytest.mark.parametrize("module", ["e3_isot", "e3b_fnn", "e4_external", "e5_omission", "e6_anchoring"])
def test_experiments_read_commits_that_are_still_in_the_wal(tmp_path, monkeypatch, module):
    """A writer holds the database open: its commits live in "<db>-wal", not in the main file."""
    experiment = importlib.import_module(f"stapled.experiments.{module}")
    db_path = str(tmp_path / "live.db")
    writer = connect(db_path)
    writer.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    writer.executemany("INSERT INTO outlet (name, is_synthetic) VALUES (?, 0)", [(f"o{i}",) for i in range(50)])
    writer.commit()

    class Stop(Exception):
        pass

    def count_outlets(path):
        copy = connect(path)
        n = copy.execute("SELECT COUNT(*) FROM outlet").fetchone()[0]
        copy.close()
        raise Stop(n)

    monkeypatch.setattr(experiment, "connect", count_outlets)
    with pytest.raises(Stop) as seen:
        experiment.run({"db_path": db_path}, seed=1, out_dir=str(tmp_path / "out"))
    writer.close()
    assert seen.value.args == (50,)


def _database_with_commits_in_the_wal(path):
    writer = connect(str(path))
    writer.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    writer.executemany("INSERT INTO outlet (name, is_synthetic) VALUES (?, 0)", [(f"o{i}",) for i in range(50)])
    writer.commit()
    return writer


def _count_outlets(path):
    with closing(sqlite3.connect(path)) as conn:
        return conn.execute("SELECT COUNT(*) FROM outlet").fetchone()[0]


def test_copy_db_survives_a_checkpoint_while_it_copies(tmp_path, monkeypatch):
    """A file-by-file copy reads the old main file, then a log that the checkpoint has emptied."""
    writer = _database_with_commits_in_the_wal(tmp_path / "live.db")
    copy_file = shutil.copy

    def copy_then_checkpoint(src, dst):
        copy_file(src, dst)
        writer.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    monkeypatch.setattr(shutil, "copy", copy_then_checkpoint)
    runner.copy_db(str(tmp_path / "live.db"), str(tmp_path / "copy.db"))
    writer.close()
    assert _count_outlets(tmp_path / "copy.db") == 50


def test_copy_db_does_not_change_its_input(tmp_path):
    """The log of a writer that was killed is read, but not folded into the input file."""
    writer = _database_with_commits_in_the_wal(tmp_path / "live.db")
    killed = tmp_path / "killed #1.db"
    for suffix in ("", "-wal"):
        shutil.copy(tmp_path / f"live.db{suffix}", f"{killed}{suffix}")
    writer.close()
    before = [Path(f"{killed}{suffix}").read_bytes() for suffix in ("", "-wal")]
    runner.copy_db(str(killed), str(tmp_path / "copy.db"))
    assert _count_outlets(tmp_path / "copy.db") == 50
    assert [Path(f"{killed}{suffix}").read_bytes() for suffix in ("", "-wal")] == before


def test_copy_db_reports_a_missing_input(tmp_path):
    with pytest.raises(FileNotFoundError):
        runner.copy_db(str(tmp_path / "missing.db"), str(tmp_path / "copy.db"))
    assert list(tmp_path.iterdir()) == []


def test_provenance_describes_the_state_before_the_run(tmp_path, monkeypatch):
    """The run writes tracked result files; that must not mark the code as dirty."""
    out_dir = tmp_path / "results"
    db_file = tmp_path / "in.db"
    db_file.write_bytes(b"before")

    def fake_git(cmd, **kwargs):
        if cmd[1] == "status":
            return b"?? results/table.csv\n" if (out_dir / "table.csv").exists() else b""
        return b"abc123\n"

    def experiment(config, seed, out):
        (out_dir / "table.csv").write_text("x")
        db_file.write_bytes(b"after")
        return {"outputs": [], "metrics": {}}

    monkeypatch.setattr(runner.subprocess, "check_output", fake_git)
    entry = run_experiment("t", experiment, {"db_path": str(db_file)}, seed=1, out_dir=str(out_dir))
    assert entry["git_dirty"] is False
    assert entry["db_sha256"] == hashlib.sha256(b"before").hexdigest()


@pytest.fixture
def cli_calls(monkeypatch):
    """Replace run_experiment in the CLI and record (experiment, config, seed)."""
    calls = []

    def fake_run_experiment(experiment_id, fn, config, seed, out_dir="results"):
        calls.append((experiment_id, config, seed))
        return {"seed": seed, "outputs": [], "git_sha": "abcdef012345", "config_hash": "0" * 64, "metrics": {}}

    monkeypatch.setattr(cli, "run_experiment", fake_run_experiment)
    return calls


@pytest.mark.parametrize(
    ("experiment", "default_db"),
    [("e3", "stream.db"), ("e3b", "fnn.db"), ("e4", "fnn.db"), ("e5", "uci.db"), ("e6", "stream.db"), ("e7", "fp.db")],
)
def test_cli_passes_the_database_to_every_experiment_that_reads_one(cli_calls, experiment, default_db):
    cli.main([experiment, "--db-path", "my.db"])
    cli.main([experiment])
    assert [config["db_path"] for _, config, _ in cli_calls] == ["my.db", default_db]


@pytest.mark.parametrize("args", [["e1", "--db-path", "my.db"], ["e2", "--db-path", "my.db"]])
def test_cli_refuses_a_database_that_would_be_ignored(cli_calls, args):
    with pytest.raises(SystemExit):
        cli.main(args)
    assert cli_calls == []


@pytest.mark.parametrize("experiment", ["e1", "e2", "e3", "e5"])
def test_cli_refuses_outer_seeds_that_are_not_independent_replicates(cli_calls, experiment):
    with pytest.raises(SystemExit):
        cli.main([experiment, "--n-seeds", "2"])
    assert cli_calls == []
    cli.main([experiment, "--seed", "7"])
    assert [seed for _, _, seed in cli_calls] == [7]
