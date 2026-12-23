"""Tests for the command line interface: exit codes, JSON output, streaming."""

import json
import sqlite3

import pytest
from typer.testing import CliRunner

from stapled import cli
from stapled.db import connect

BODY = "Congress passed a new budget on Monday after a long debate. " * 5


def _run(*args):
    """Run a command with --json. Returns (exit code, parsed output)."""
    result = CliRunner().invoke(cli.app, [*args, "--json"])
    lines = result.stdout.strip().splitlines()
    assert len(lines) == 1, f"expected one JSON object, got: {result.stdout!r}"
    return result.exit_code, json.loads(lines[0], parse_constant=_reject_constant)


def _reject_constant(name):
    raise ValueError(f"{name} is not valid JSON")


@pytest.fixture
def db(tmp_path):
    return str(tmp_path / "test.db")


@pytest.fixture
def stream(monkeypatch):
    """Replace the download with given batches of rows."""

    def install(*batches):
        monkeypatch.setattr(cli, "iter_remote_lines", lambda *_args: iter(batches))

    return install


def _row(i, outlet="outlet-a", body=BODY):
    return {"outlet": outlet, "title": f"Budget story {i}", "body": body, "url": f"http://ex.com/{i}"}


def test_train_stream_leaves_other_articles_alone(db, stream):
    """Articles outside the batch get no claims: train-stream would never align them."""
    conn = connect(db)
    conn.execute("INSERT INTO outlet (id, name) VALUES (1, 'other')")
    conn.execute(
        "INSERT INTO article (id, outlet_id, url, title, body) VALUES (1, 1, 'u', 'Old story', ?)", (BODY,)
    )
    conn.commit()
    stream([_row(1), _row(2, outlet="outlet-b")])

    exit_code, output = _run("train-stream", "--source", "http://ex.com/x.csv", "--db", db)

    assert exit_code == 0, output
    assert not conn.execute("SELECT 1 FROM claim WHERE article_id = 1").fetchone()
    assert output["data"]["new_claims"] > 0
    unaligned = conn.execute("SELECT COUNT(*) FROM claim WHERE event_id IS NULL").fetchone()[0]
    assert unaligned == 0


def test_train_stream_batch_larger_than_sqlite_variable_limit(db, stream, monkeypatch):
    """A batch may hold more articles than SQLite allows bound parameters."""

    def connect_with_low_limit(path):
        conn = connect(path)
        conn.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 20)
        return conn

    monkeypatch.setattr(cli, "connect", connect_with_low_limit)
    # These bind parameters of their own and are tested on their own.
    for name in ("dedup_new_articles", "align_incremental"):
        monkeypatch.setattr(cli, name, lambda *_args: {"events_created": 0, "claims_aligned": 0})
    stream([_row(i) for i in range(30)])

    exit_code, output = _run("train-stream", "--source", "http://ex.com/x.csv", "--db", db)

    assert exit_code == 0, output["errors"]
    assert connect(db).execute("SELECT COUNT(DISTINCT article_id) FROM claim").fetchone()[0] == 30


@pytest.mark.parametrize(
    "args",
    [
        ("infer", "--real"),
        ("infer", "--synthetic", "--corpus", "1"),
        ("score", "--run", "1"),
        ("export", "--run", "1", "--out", "unused"),
    ],
    ids=["infer-real", "infer-synthetic", "score", "export"],
)
def test_blocked_gate_reports_once_with_exit_code_2(db, tmp_path, monkeypatch, args):
    monkeypatch.chdir(tmp_path)
    conn = connect(db)
    conn.execute("INSERT INTO corpus (id, seed, params_json) VALUES (1, 1, '{}')")
    conn.execute("INSERT INTO inference_run (id, corpus_id, status) VALUES (1, 1, 'failed')")
    conn.commit()

    exit_code, output = _run(*args, "--db", db)

    assert exit_code == 2
    assert output["exit_code"] == 2
    assert output["ok"] is False
    assert len(output["errors"]) == 1


def test_corpus_gate_names_the_command_to_run(db):
    conn = connect(db)
    conn.execute("INSERT INTO corpus (id, seed, params_json) VALUES (7, 1, '{}')")
    conn.commit()

    _, output = _run("infer", "--synthetic", "--corpus", "7", "--db", db)

    assert "stapled synth validate --corpus 7" in output["errors"][0]


def test_infer_refuses_event_ids(db):
    """Ignoring the option would report a result for all events as one for the selected events."""
    conn = connect(db)
    conn.execute("INSERT INTO corpus (id, seed, params_json) VALUES (1, 1, '{}')")
    conn.execute("INSERT INTO inference_run (id, corpus_id, status) VALUES (1, 1, 'converged')")
    conn.execute("INSERT INTO recovery_report (run_id, corpus_id, verdict) VALUES (1, 1, 'PASS')")
    conn.execute("INSERT INTO event (id, label) VALUES (1, 'a'), (2, 'b')")
    for outlet in (1, 2):
        conn.execute("INSERT INTO outlet (id, name) VALUES (?, ?)", (outlet, f"outlet-{outlet}"))
        for event in (1, 2):
            article = 10 * outlet + event
            conn.execute(
                "INSERT INTO article (id, outlet_id, url, title) VALUES (?, ?, ?, 't')",
                (article, outlet, f"u{article}"),
            )
            conn.execute(
                "INSERT INTO claim (article_id, event_id, action, certainty) VALUES (?, ?, 'occurred', 0.9)",
                (article, event),
            )
    conn.commit()

    exit_code, output = _run("infer", "--real", "--event-ids", "1", "--db", db)

    assert exit_code == 1
    assert "--event-ids" in output["errors"][0]
    assert conn.execute("SELECT COUNT(*) FROM inference_run").fetchone()[0] == 1
    # The same command without the option works.
    assert _run("infer", "--real", "--db", db)[0] == 0


def test_train_stream_rejects_unknown_kind(db, stream):
    """An unknown kind used to skip every row, and the cursor moved past them for good."""
    stream([{"title": "Budget story", "text": BODY, "subject": "politics"}])

    exit_code, output = _run("train-stream", "--source", "s", "--kind", "True", "--db", db)

    assert exit_code == 1
    assert "--kind" in output["errors"][0]
    assert _run("train-stream", "--source", "s", "--kind", "true", "--db", db)[0] == 0
    assert connect(db).execute("SELECT COUNT(*) FROM article").fetchone()[0] == 1


def test_train_stream_reports_rows_as_rows(db, stream):
    stream([_row(1), _row(2)], [_row(3)])

    _, output = _run("train-stream", "--source", "s", "--db", db)

    assert output["data"]["total_rows"] == 3
    assert output["data"]["batches_processed"] == 2
    assert "source_bytes" not in output["data"]


@pytest.mark.parametrize("url", [{}, {"url": ""}], ids=["no-url-column", "empty-url"])
def test_train_stream_keeps_articles_with_similar_titles(db, stream, url):
    """Without a URL the title identifies the article, so the whole title has to count."""
    stem = "Attorney general asks state supreme court to reverse ruling "
    stream([{"title": stem + end, "text": BODY, **url} for end in ("on convictions", "on elections")])

    _run("train-stream", "--source", "s", "--db", db)

    assert connect(db).execute("SELECT COUNT(*) FROM article").fetchone()[0] == 2


def test_score_json_stays_valid_when_rank_correlation_is_undefined(db):
    """Equal estimates for every outlet have no ranking, so the correlation is NaN."""
    conn = connect(db)
    conn.execute(
        "INSERT INTO corpus (id, seed, params_json, validation_status) VALUES (1, 1, '{}', 'PASSED')"
    )
    conn.execute("INSERT INTO inference_run (id, corpus_id, status) VALUES (1, 1, 'converged')")
    conn.execute("INSERT INTO event (id, corpus_id, label, true_state) VALUES (1, 1, 'e', 1)")
    conn.execute("INSERT INTO run_event_result (run_id, event_id, inferred_state) VALUES (1, 1, 1)")
    for outlet, reliability in ((1, 0.9), (2, 0.6), (3, 0.3)):
        conn.execute("INSERT INTO outlet (id, name) VALUES (?, ?)", (outlet, f"outlet-{outlet}"))
        conn.execute(
            "INSERT INTO outlet_truth (corpus_id, outlet_id, reliability) VALUES (1, ?, ?)", (outlet, reliability)
        )
        conn.execute(
            "INSERT INTO run_outlet_result (run_id, outlet_id, est_reliability) VALUES (1, ?, 0.7)", (outlet,)
        )
    conn.commit()

    exit_code, output = _run("score", "--run", "1", "--db", db)

    assert exit_code == 3
    assert output["data"]["verdict"] == "FAIL"
    assert output["data"]["reliability_rank_corr"] is None


def test_status_of_empty_database_counts_zero(db):
    result = CliRunner().invoke(cli.app, ["status", "--db", db])

    assert result.exit_code == 0
    table = dict(line.split("|", 1) for line in result.stderr.splitlines() if "|" in line)
    values = {key.strip(): value.strip() for key, value in table.items()}
    assert values["Total corpora"] == "0"
    assert values["Passed corpora"] == "0"
    assert values["Recovery gate"] == "BLOCKED"


@pytest.mark.parametrize(
    "args",
    [
        ("match", "{bad", "--event-id", "e", "--aspect", "a"),
        ("summarize", "{bad"),
        ("profile", "--outlet", "o", "--family", "f", "{}", "{bad"),
        ("evaluate", "--pilot", "1", "--heldout", "1", "--adjudicated", "1", "{bad"),
        ("estimator", "--primary-improvement", "0.1", "{bad"),
        ("reproduce", "{bad"),
    ],
    ids=lambda args: args[0],
)
def test_atomic_commands_refuse_malformed_json(args):
    result = CliRunner().invoke(cli.app, ["atomic", *args])

    assert result.exit_code == 2
    assert result.stderr.startswith("refused: ")
    assert result.stdout == ""


@pytest.mark.parametrize("command", [("match", "--event-id", "e", "--aspect", "a"), ("summarize",)])
def test_atomic_commands_read_extract_output(command):
    """The help text promises that match takes what extract prints."""
    extracted = CliRunner().invoke(cli.app, ["atomic", "extract", "Senate passes bill", "--json"])
    name, *options = command

    result = CliRunner().invoke(cli.app, ["atomic", name, *options, extracted.stdout])

    assert result.exit_code == 0, result.stderr
    assert json.loads(result.stdout)
