"""CLI interface for stapled-news."""

import json
import math
import sqlite3
import sys
from dataclasses import asdict
from pathlib import Path

import typer
import yaml

from stapled import __version__
from stapled.align.cluster import align
from stapled.align.embed_align import realign_all
from stapled.analyze.atomic_cli import (
    estimator_status_payload,
    evaluation_payload,
    extraction_payload,
    matching_payload,
    profile_payload,
    summary_payload,
)
from stapled.db import connect
from stapled.export.site import export_run
from stapled.extract.claims import extract_all_unextracted
from stapled.extract.framing import update_all_framing
from stapled.gates import GateError, assert_corpus_passed, assert_recovery_passed
from stapled.infer.align_incremental import align_incremental
from stapled.infer.em import run_em
from stapled.infer.model import RunConfig
from stapled.infer.online_em import OnlineEM
from stapled.ingest.csv_loader import (
    _get_or_create_outlet,
    _normalize_subject,
    _strip_reuters_dateline,
)
from stapled.ingest.csv_loader import (
    load_isot as load_isot_data,
)
from stapled.ingest.dedup import dedup_articles
from stapled.ingest.fakenewsnet import load_external_labels, load_fakenewsnet
from stapled.ingest.frontpages import load_frontpages
from stapled.ingest.stream import dedup_new_articles, iter_remote_lines
from stapled.ingest.uci import load_uci
from stapled.ingest.us_headlines import load_us_headlines
from stapled.recover.score import score as score_run
from stapled.synth.generator import generate as synth_generate
from stapled.synth.validate import validate as synth_validate
from stapled.viz.online_convergence import online_convergence, reliability_trajectory

app = typer.Typer()
synth_app = typer.Typer()
app.add_typer(synth_app, name="synth")
atomic_app = typer.Typer(help="Deterministic atomic-consensus stages.")
app.add_typer(atomic_app, name="atomic")


def _finite(value):
    """Replace NaN and infinity by None: they are not valid JSON."""
    if isinstance(value, dict):
        return {key: _finite(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_finite(item) for item in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


class CLIOutput:
    """Helper for JSON/human output."""

    def __init__(self, json_mode: bool = False):
        self.json_mode = json_mode
        self.data = {}
        self.errors = []

    def set_data(self, **kwargs):
        self.data.update(kwargs)

    def add_error(self, msg: str):
        self.errors.append(msg)

    def print_table(self, rows: list[dict], columns: list[str], title: str = ""):
        """Print a human-readable table."""
        if self.json_mode:
            return
        if title:
            print(f"\n{title}", file=sys.stderr)
        if not rows:
            print("  (no results)", file=sys.stderr)
            return
        # Simple table format
        col_widths = {
            col: max(len(col), max((len(str(r.get(col, ""))) for r in rows), default=0))
            for col in columns
        }
        header = "  " + " | ".join(col.ljust(col_widths[col]) for col in columns)
        print(header, file=sys.stderr)
        print("  " + "-" * (len(header) - 2), file=sys.stderr)
        for row in rows:
            cells = [str(row.get(col, "")).ljust(col_widths[col]) for col in columns]
            print("  " + " | ".join(cells), file=sys.stderr)

    def output(self, command: str, exit_code: int = 0):
        """Print final output."""
        if self.json_mode:
            output = {
                "command": command,
                "ok": exit_code == 0,
                "exit_code": exit_code,
                "data": _finite(self.data),
                "errors": self.errors,
            }
            print(json.dumps(output))
        if exit_code != 0:
            for error in self.errors:
                print(f"Error: {error}", file=sys.stderr)


def _parse_json(text: str):
    """Decode a JSON argument; malformed input is refused with exit code 2."""
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        print(f"refused: {error}", file=sys.stderr)
        raise typer.Exit(code=2)


def _parse_atoms(text: str) -> list[dict]:
    """Decode atom JSON: the {"atoms": [...]} object printed by atomic extract, or the bare list."""
    data = _parse_json(text)
    return data["atoms"] if isinstance(data, dict) and "atoms" in data else data


@atomic_app.command("extract")
def atomic_extract_cmd(
    headline: str = typer.Argument(..., help="One English headline"),
    json_output: bool = typer.Option(False, "--json", help="Emit machine-readable atoms"),
):
    """Extract v1 atoms; unsupported grammar exits non-zero with an abstention reason."""
    payload = extraction_payload(headline)
    data = json.loads(payload)
    refused = any(atom["abstention_reason"] for atom in data["atoms"])
    if json_output:
        print(payload)
    else:
        print(data)
    if refused:
        raise typer.Exit(code=2)


@atomic_app.command("match")
def atomic_match_cmd(
    atoms_json: str = typer.Argument(..., help="Atom JSON emitted by atomic extract"),
    event_id: str = typer.Option(..., "--event-id"),
    aspect: str = typer.Option(..., "--aspect"),
):
    """Match only explicit event/aspect-scoped occurrences."""
    try:
        print(matching_payload(_parse_atoms(atoms_json), event_id, aspect))
    except ValueError as error:
        print(f"refused: {error}", file=sys.stderr)
        raise typer.Exit(code=2)


@atomic_app.command("summarize")
def atomic_summarize_cmd(atoms_json: str = typer.Argument(..., help="Scoped atom JSON")):
    """Group scoped non-abstained occurrences into deterministic SCUs."""
    try:
        print(summary_payload(_parse_atoms(atoms_json)))
    except ValueError as error:
        print(f"refused: {error}", file=sys.stderr)
        raise typer.Exit(code=2)


@atomic_app.command("profile")
def atomic_profile_cmd(
    outlet: str = typer.Option(..., "--outlet"),
    family: str = typer.Option(..., "--family"),
    observations_json: str = typer.Argument(...),
    classifications_json: str = typer.Argument(...),
):
    """Render an event-specific descriptive coverage profile, not a quality score."""
    try:
        print(profile_payload(outlet, family, _parse_json(observations_json), _parse_json(classifications_json)))
    except ValueError as error:
        print(f"refused: {error}", file=sys.stderr)
        raise typer.Exit(code=2)


@atomic_app.command("evaluate")
def atomic_evaluate_cmd(pilot: int = typer.Option(...), heldout: int = typer.Option(...), adjudicated: int = typer.Option(...), metrics_json: str = typer.Argument("{}")):
    """Report evaluation only; insufficient held-out adjudication stays inconclusive."""
    print(evaluation_payload(pilot, heldout, adjudicated, _parse_json(metrics_json)))


@atomic_app.command("estimator")
def atomic_estimator_cmd(primary_improvement: float = typer.Option(...), controls_json: str = typer.Argument("[]"), adjudicated: int = typer.Option(0)):
    """Gate experimental categorical output; no held-out evidence means withheld."""
    print(estimator_status_payload(primary_improvement, _parse_json(controls_json), adjudicated))


@atomic_app.command("annotate")
def atomic_annotate_cmd(
    input_path: str = typer.Option(..., "--input", help="JSONL or CSV of headlines"),
    write_prompt: str = typer.Option(..., "--write-prompt", help="Prompt file to write; multi-batch runs get .NNN suffixes"),
    batch_size: int = typer.Option(20, "--batch-size"),
):
    """Write Fable annotation prompts for manual dispatch; this command calls no model itself."""
    from stapled.analyze.atomic_annotate import (
        AnnotationError,
        batches,
        build_annotation_prompt,
        load_items,
    )

    try:
        items = load_items(input_path)
        groups = list(batches(items, batch_size))
    except (AnnotationError, OSError, json.JSONDecodeError) as error:
        print(f"refused: {error}", file=sys.stderr)
        raise typer.Exit(code=2)
    target = Path(write_prompt)
    written = []
    for index, batch in enumerate(groups):
        prompt_path = target if len(groups) == 1 else target.with_suffix(f".{index:03d}{target.suffix}")
        batch_path = prompt_path.with_suffix(prompt_path.suffix + ".batch.json")
        prompt_path.write_text(build_annotation_prompt(batch), encoding="utf-8")
        batch_path.write_text(json.dumps(list(batch), ensure_ascii=False), encoding="utf-8")
        written.append({"prompt": str(prompt_path), "batch": str(batch_path), "headlines": len(batch)})
    print(json.dumps({"batches": written}, sort_keys=True))


@atomic_app.command("ingest-annotations")
def atomic_ingest_annotations_cmd(
    raw: str = typer.Option(..., "--raw", help="Fable reply: a bare JSON array"),
    batch: str = typer.Option(..., "--batch", help="Batch JSON written by atomic annotate"),
    output: str = typer.Option(..., "--output"),
    model_name: str = typer.Option("fable", "--model-name"),
):
    """Validate and provenance-tag a pasted-back reply; output is model-generated, not ground truth."""
    from stapled.analyze.atomic_annotate import (
        ANNOTATOR_VERSION,
        SOURCE_TAG,
        AnnotationError,
        parse_annotation_response,
        prompt_hash,
    )

    try:
        items = json.loads(Path(batch).read_text(encoding="utf-8"))
        atoms = parse_annotation_response(Path(raw).read_text(encoding="utf-8"), items, model_name)
    except (AnnotationError, OSError, json.JSONDecodeError) as error:
        print(f"refused: {error}", file=sys.stderr)
        raise typer.Exit(code=2)
    payload = {
        "source": SOURCE_TAG,
        "annotator_model": model_name,
        "annotator_version": ANNOTATOR_VERSION,
        "prompt_hash": prompt_hash(),
        "annotations": [{**asdict(atom), "span": list(atom.span)} for atom in atoms],
    }
    Path(output).write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
    print(json.dumps({"output": output, "annotations": len(atoms), "source": SOURCE_TAG}, sort_keys=True))


@atomic_app.command("reproduce")
def atomic_reproduce_cmd(payload_json: str = typer.Argument(...)):
    """Return canonical semantic hash for a supplied frozen analysis payload."""
    from stapled.analyze.atomic_run import semantic_hash
    print(json.dumps({"semantic_hash": semantic_hash(_parse_json(payload_json))}, sort_keys=True))


def _handle_gate_error(err: GateError, out: CLIOutput, command: str) -> int:
    """Handle GateError and return exit code."""
    out.add_error(str(err))
    out.output(command, exit_code=2)
    raise typer.Exit(code=2)


@app.command()
def status(db: str = typer.Option("./stapled.db", help="Path to database")):
    """Show database and gate status."""
    out = CLIOutput()
    try:
        conn = connect(db)

        # Corpus summary
        cursor = conn.execute(
            "SELECT COUNT(*), COUNT(CASE WHEN validation_status='PASSED' THEN 1 END) "
            "FROM corpus"
        )
        total_corpora, passed_corpora = cursor.fetchone()

        # Run summary
        cursor = conn.execute(
            "SELECT status, COUNT(*) FROM inference_run GROUP BY status"
        )
        run_summary = {row[0]: row[1] for row in cursor.fetchall()}

        # Recovery gate
        cursor = conn.execute(
            "SELECT COUNT(*) FROM recovery_report WHERE verdict='PASS'"
        )
        passing_recovery = cursor.fetchone()[0]

        # Streaming status
        cursor = conn.execute(
            "SELECT COUNT(*) FROM source_cursor WHERE done = 0"
        )
        active_sources = cursor.fetchone()[0]

        cursor = conn.execute(
            "SELECT COUNT(*) FROM source_cursor"
        )
        total_sources = cursor.fetchone()[0]

        # EM state and batches
        cursor = conn.execute(
            "SELECT batches_seen FROM em_state WHERE id = 1"
        )
        em_row = cursor.fetchone()
        batches_seen = em_row[0] if em_row else 0
        em_state_exists = em_row is not None

        # Outlet reliabilities from most recent batch
        cursor = conn.execute(
            """SELECT outlet_id, reliability FROM reliability_snapshot
               WHERE batch = (SELECT MAX(batch) FROM reliability_snapshot)
               ORDER BY reliability DESC LIMIT 5"""
        )
        top_outlets = [
            {"outlet_id": row[0], "reliability": f"{row[1]:.3f}"}
            for row in cursor.fetchall()
        ]

        out.set_data(
            corpora_total=total_corpora,
            corpora_passed=passed_corpora,
            runs_summary=run_summary,
            recovery_gate_passed=passing_recovery > 0,
            active_sources=active_sources,
            total_sources=total_sources,
            batches_seen=batches_seen,
            em_state_initialized=em_state_exists,
            top_outlets=top_outlets,
        )

        rows = [
            {"key": "Total corpora", "value": str(total_corpora)},
            {"key": "Passed corpora", "value": str(passed_corpora)},
            {"key": "Inference runs", "value": json.dumps(run_summary)},
            {"key": "Recovery gate", "value": "PASS" if passing_recovery > 0 else "BLOCKED"},
            {"key": "Active sources", "value": f"{active_sources}/{total_sources}"},
            {"key": "Batches processed", "value": str(batches_seen)},
            {"key": "EM state", "value": "INITIALIZED" if em_state_exists else "PENDING"},
            {"key": "Top outlets", "value": json.dumps(top_outlets)},
        ]
        out.print_table(rows, ["key", "value"], "Database Status")
        out.output("status", exit_code=0)

    except Exception as e:  # noqa: BLE001 - CLI boundary: report any failure and exit non-zero
        out.add_error(str(e))
        out.output("status", exit_code=1)
        raise typer.Exit(code=1)


@synth_app.command("generate")
def synth_generate_cmd(
    config: str = typer.Option(..., help="Path to config YAML"),
    seed: int = typer.Option(42, help="RNG seed"),
    db: str = typer.Option("./stapled.db", help="Path to database"),
    json_output: bool = typer.Option(False, "--json", help="JSON output"),
):
    """Generate synthetic corpus."""
    out = CLIOutput(json_mode=json_output)
    try:
        config_path = Path(config)
        if not config_path.exists():
            raise FileNotFoundError(f"Config not found: {config}")

        config_data = yaml.safe_load(config_path.read_text())
        conn = connect(db)
        corpus_id = synth_generate(conn, config_data, seed)

        out.set_data(corpus_id=corpus_id)
        out.print_table([{"corpus_id": corpus_id}], ["corpus_id"], "Synthetic Corpus Generated")
        out.output("synth generate", exit_code=0)

    except Exception as e:  # noqa: BLE001 - CLI boundary: report any failure and exit non-zero
        out.add_error(str(e))
        out.output("synth generate", exit_code=1)
        raise typer.Exit(code=1)


@synth_app.command("validate")
def synth_validate_cmd(
    corpus: int = typer.Option(..., help="Corpus ID"),
    db: str = typer.Option("./stapled.db", help="Path to database"),
    json_output: bool = typer.Option(False, "--json", help="JSON output"),
):
    """Validate synthetic corpus."""
    out = CLIOutput(json_mode=json_output)
    try:
        conn = connect(db)
        report = synth_validate(conn, corpus)

        out.set_data(report=report)
        rows = [
            {"check": c["name"], "passed": "YES" if c["passed"] else "NO", "detail": c["detail"]}
            for c in report["checks"]
        ]
        out.print_table(rows, ["check", "passed", "detail"], "Validation Report")

        exit_code = 0 if report["status"] == "PASSED" else 3
        out.output("synth validate", exit_code=exit_code)
        raise typer.Exit(code=exit_code)

    except typer.Exit:
        raise
    except Exception as e:  # noqa: BLE001 - CLI boundary: report any failure and exit non-zero
        out.add_error(str(e))
        out.output("synth validate", exit_code=1)
        raise typer.Exit(code=1)


@app.command()
def load_isot(
    true_csv: str = typer.Option(..., "--true-csv", help="Path to True.csv"),
    fake_csv: str = typer.Option(..., "--fake-csv", help="Path to Fake.csv"),
    limit: int | None = typer.Option(None, "--limit", help="Limit per outlet"),
    db: str = typer.Option("./stapled.db", help="Path to database"),
    json_output: bool = typer.Option(False, "--json", help="JSON output"),
):
    """Load ISOT dataset (Reuters + fake outlets)."""
    out = CLIOutput(json_mode=json_output)
    try:
        conn = connect(db)
        counts = load_isot_data(conn, true_csv, fake_csv, limit_per_outlet=limit)

        out.set_data(**counts)
        rows = [
            {"metric": "Articles loaded", "value": str(counts["articles_loaded"])},
            {"metric": "Articles skipped", "value": str(counts["articles_skipped"])},
            {"metric": "Outlets created", "value": str(counts["outlets_created"])},
        ]
        out.print_table(rows, ["metric", "value"], "ISOT Load Complete")
        out.output("load_isot", exit_code=0)

    except Exception as e:  # noqa: BLE001 - CLI boundary: report any failure and exit non-zero
        out.add_error(str(e))
        out.output("load_isot", exit_code=1)
        raise typer.Exit(code=1)


@app.command("load-fakenewsnet")
def load_fakenewsnet_cmd(
    batch_bytes: int = typer.Option(262144, "--batch-bytes", help="Batch size in bytes"),
    limit: int | None = typer.Option(None, "--limit", help="Limit per source"),
    datasets: str | None = typer.Option(None, "--datasets", help="Comma-separated dataset names"),
    db: str = typer.Option("./stapled.db", help="Path to database"),
    json_output: bool = typer.Option(False, "--json", help="JSON output"),
):
    """Load FakeNewsNet dataset with streaming."""
    out = CLIOutput(json_mode=json_output)
    try:
        conn = connect(db)
        datasets_list = None
        if datasets:
            datasets_list = [d.strip() for d in datasets.split(",")]

        counts = load_fakenewsnet(conn, batch_bytes=batch_bytes, limit=limit, datasets=datasets_list)

        out.set_data(**{k: v for k, v in counts.items() if k != "per_dataset"})
        rows = [
            {"metric": "Articles loaded", "value": str(counts["articles_loaded"])},
            {"metric": "Outlets created", "value": str(counts["outlets_created"])},
            {"metric": "Labels written", "value": str(counts["labels_written"])},
        ]
        out.print_table(rows, ["metric", "value"], "FakeNewsNet Load Complete")
        out.output("load-fakenewsnet", exit_code=0)

    except Exception as e:  # noqa: BLE001 - CLI boundary: report any failure and exit non-zero
        out.add_error(str(e))
        out.output("load-fakenewsnet", exit_code=1)
        raise typer.Exit(code=1)


@app.command("load-uci")
def load_uci_cmd(
    batch_bytes: int = typer.Option(524288, "--batch-bytes", help="Batch size in bytes"),
    limit: int | None = typer.Option(None, "--limit", help="Limit per source"),
    categories: str | None = typer.Option(None, "--categories", help="Comma-separated categories (b,t,e,m)"),
    db: str = typer.Option("./stapled.db", help="Path to database"),
    json_output: bool = typer.Option(False, "--json", help="JSON output"),
):
    """Load UCI News Aggregator dataset with streaming."""
    out = CLIOutput(json_mode=json_output)
    try:
        conn = connect(db)
        categories_list = None
        if categories:
            categories_list = {c.strip() for c in categories.split(",")}

        counts = load_uci(conn, batch_bytes=batch_bytes, limit=limit, categories=categories_list)

        out.set_data(**counts)
        rows = [
            {"metric": "Articles loaded", "value": str(counts["articles_loaded"])},
            {"metric": "Outlets created", "value": str(counts["outlets_created"])},
            {"metric": "Events created", "value": str(counts["events_created"])},
            {"metric": "Labels written", "value": str(counts["labels_written"])},
            {"metric": "Skipped", "value": str(counts["skipped"])},
        ]
        out.print_table(rows, ["metric", "value"], "UCI Load Complete")
        out.output("load-uci", exit_code=0)

    except Exception as e:  # noqa: BLE001 - CLI boundary: report any failure and exit non-zero
        out.add_error(str(e))
        out.output("load-uci", exit_code=1)
        raise typer.Exit(code=1)


@app.command("load-external-labels")
def load_external_labels_cmd(
    db: str = typer.Option("./stapled.db", help="Path to database"),
    json_output: bool = typer.Option(False, "--json", help="JSON output"),
):
    """Load external outlet labels (MBFC)."""
    out = CLIOutput(json_mode=json_output)
    try:
        conn = connect(db)
        count = load_external_labels(conn)

        out.set_data(labels_loaded=count)
        rows = [{"labels_loaded": str(count)}]
        out.print_table(rows, ["labels_loaded"], "External Labels Load Complete")
        out.output("load-external-labels", exit_code=0)

    except Exception as e:  # noqa: BLE001 - CLI boundary: report any failure and exit non-zero
        out.add_error(str(e))
        out.output("load-external-labels", exit_code=1)
        raise typer.Exit(code=1)


@app.command()
def dedup(
    db: str = typer.Option("./stapled.db", help="Path to database"),
    json_output: bool = typer.Option(False, "--json", help="JSON output"),
):
    """Run near-duplicate detection."""
    out = CLIOutput(json_mode=json_output)
    try:
        conn = connect(db)
        n_clusters = dedup_articles(conn)

        out.set_data(dedup_clusters=n_clusters)
        rows = [{"dedup_clusters": n_clusters}]
        out.print_table(rows, ["dedup_clusters"], "Dedup Complete")
        out.output("dedup", exit_code=0)

    except Exception as e:  # noqa: BLE001 - CLI boundary: report any failure and exit non-zero
        out.add_error(str(e))
        out.output("dedup", exit_code=1)
        raise typer.Exit(code=1)


@app.command()
def extract(
    db: str = typer.Option("./stapled.db", help="Path to database"),
    json_output: bool = typer.Option(False, "--json", help="JSON output"),
):
    """Extract claims from articles."""
    out = CLIOutput(json_mode=json_output)
    try:
        conn = connect(db)
        counts = extract_all_unextracted(conn)

        # Update framing
        framing_counts = update_all_framing(conn)

        out.set_data(**counts, **framing_counts)
        rows = [
            {"metric": "Articles processed", "value": str(counts["articles_processed"])},
            {"metric": "Claims created", "value": str(counts["claims_created"])},
            {"metric": "Claims framed", "value": str(framing_counts["claims_updated"])},
        ]
        out.print_table(rows, ["metric", "value"], "Extraction Complete")
        out.output("extract", exit_code=0)

    except Exception as e:  # noqa: BLE001 - CLI boundary: report any failure and exit non-zero
        out.add_error(str(e))
        out.output("extract", exit_code=1)
        raise typer.Exit(code=1)


@app.command()
def align_cmd(
    db: str = typer.Option("./stapled.db", help="Path to database"),
    json_output: bool = typer.Option(False, "--json", help="JSON output"),
):
    """Align claims into events."""
    out = CLIOutput(json_mode=json_output)
    try:
        conn = connect(db)
        stats = align(conn)

        out.set_data(**stats)
        rows = [
            {"metric": "Events created", "value": str(stats["events_created"])},
            {"metric": "Claims aligned", "value": str(stats["claims_aligned"])},
            {"metric": "Claims unaligned", "value": str(stats["claims_unaligned"])},
        ]
        out.print_table(rows, ["metric", "value"], "Alignment Complete")
        out.output("align", exit_code=0)

    except Exception as e:  # noqa: BLE001 - CLI boundary: report any failure and exit non-zero
        out.add_error(str(e))
        out.output("align", exit_code=1)
        raise typer.Exit(code=1)


@app.command("realign-embed")
def realign_embed_cmd(
    db: str = typer.Option("./stapled.db", help="Path to database"),
    threshold: float = typer.Option(0.5, "--threshold", help="Similarity threshold"),
    max_block_size: int = typer.Option(
        0,
        "--max-block-size",
        help="Skip non-discriminative entity blocks larger than this (0 = no cap). "
        "Keeps candidate-pair generation tractable on large corpora.",
    ),
    json_output: bool = typer.Option(False, "--json", help="JSON output"),
):
    """Realign claims into events using enhanced TF-IDF + entity boosting."""
    out = CLIOutput(json_mode=json_output)
    try:
        conn = connect(db)
        stats = realign_all(
            conn,
            similarity_threshold=threshold,
            entity_mode="boost",
            max_block_size=max_block_size,
        )

        out.set_data(**stats)
        rows = [
            {"metric": "Claims total", "value": str(stats["claims_total"])},
            {"metric": "Clusters (multi)", "value": str(stats["clusters_multi"])},
            {"metric": "Events created", "value": str(stats["events_created"])},
            {"metric": "Claims in multi", "value": str(stats["claims_in_multi"])},
            {"metric": "Multi-outlet events", "value": str(stats["multi_outlet_events"])},
        ]
        out.print_table(rows, ["metric", "value"], "Enhanced Realignment Complete")
        out.output("realign-embed", exit_code=0)

    except Exception as e:  # noqa: BLE001 - CLI boundary: report any failure and exit non-zero
        out.add_error(str(e))
        out.output("realign-embed", exit_code=1)
        raise typer.Exit(code=1)


@app.command()
def infer(
    synthetic: bool = typer.Option(False, "--synthetic", help="Synthetic corpus mode"),
    real: bool = typer.Option(False, "--real", help="Real-data mode"),
    corpus: int | None = typer.Option(None, help="Corpus ID (synthetic mode)"),
    event_ids: str | None = typer.Option(None, help="Not supported yet; refused if given"),
    db: str = typer.Option("./stapled.db", help="Path to database"),
    json_output: bool = typer.Option(False, "--json", help="JSON output"),
):
    """Run EM inference."""
    out = CLIOutput(json_mode=json_output)
    try:
        if not (synthetic or real):
            raise ValueError("Must specify --synthetic or --real")
        if synthetic and real:
            raise ValueError("Cannot specify both --synthetic and --real")
        if event_ids is not None:
            raise ValueError("--event-ids is not supported yet: inference always uses every event")

        conn = connect(db)

        if synthetic:
            if corpus is None:
                raise ValueError("--corpus required for synthetic mode")
            assert_corpus_passed(conn, corpus)
            config = RunConfig()
            run_id = run_em(conn, corpus, config, is_real=False)
        else:
            # Real mode requires recovery gate
            assert_recovery_passed(conn)
            config = RunConfig()
            run_id = run_em(conn, None, config, is_real=True)

        out.set_data(run_id=run_id)
        out.print_table([{"run_id": run_id}], ["run_id"], "Inference Complete")
        out.output("infer", exit_code=0)

    except GateError as e:
        _handle_gate_error(e, out, "infer")
    except Exception as e:  # noqa: BLE001 - CLI boundary: report any failure and exit non-zero
        out.add_error(str(e))
        out.output("infer", exit_code=1)
        raise typer.Exit(code=1)




@app.command()
def score(
    run: int = typer.Option(..., help="Run ID"),
    db: str = typer.Option("./stapled.db", help="Path to database"),
    json_output: bool = typer.Option(False, "--json", help="JSON output"),
):
    """Score a synthetic run."""
    out = CLIOutput(json_mode=json_output)
    try:
        conn = connect(db)
        result = score_run(conn, run)

        out.set_data(**result)
        rows = [
            {"metric": "State Accuracy", "value": f"{result['state_accuracy']:.3f}"},
            {"metric": "Rank Correlation", "value": f"{result['reliability_rank_corr']:.3f}"},
            {"metric": "Verdict", "value": result["verdict"]},
        ]
        out.print_table(rows, ["metric", "value"], "Recovery Score")

        exit_code = 0 if result["verdict"] == "PASS" else 3
        out.output("score", exit_code=exit_code)
        raise typer.Exit(code=exit_code)

    except typer.Exit:
        raise
    except GateError as e:
        _handle_gate_error(e, out, "score")
    except Exception as e:  # noqa: BLE001 - CLI boundary: report any failure and exit non-zero
        out.add_error(str(e))
        out.output("score", exit_code=1)
        raise typer.Exit(code=1)


@app.command()
def export(
    run: int = typer.Option(..., help="Run ID"),
    out_dir: str = typer.Option(..., "--out", help="Output directory"),
    db: str = typer.Option("./stapled.db", help="Path to database"),
    json_output: bool = typer.Option(False, "--json", help="JSON output"),
):
    """Export run to static site."""
    out = CLIOutput(json_mode=json_output)
    try:
        conn = connect(db)
        export_run(conn, run, out_dir)

        out.set_data(output_dir=out_dir)
        out.print_table([{"file": "index.html"}, {"file": "run.html"}, {"file": "run.json"}],
                        ["file"], "Exported Files")
        out.output("export", exit_code=0)

    except GateError as e:
        _handle_gate_error(e, out, "export")
    except Exception as e:  # noqa: BLE001 - CLI boundary: report any failure and exit non-zero
        out.add_error(str(e))
        out.output("export", exit_code=1)
        raise typer.Exit(code=1)


@app.command()
def train_stream(
    source: str = typer.Option(..., "--source", help="Remote CSV URL"),
    kind: str = typer.Option("true", "--kind", help="true|fake"),
    batch_mb: int = typer.Option(10, "--batch-mb", help="Batch size in MB"),
    max_batches: int | None = typer.Option(
        None, "--max-batches", help="Max batches to process"
    ),
    limit_per_outlet: int | None = typer.Option(
        None, "--limit-per-outlet", help="Limit per outlet"
    ),
    reset: bool = typer.Option(False, "--reset", help="Reset stream cursor"),
    dedup_voting: bool = typer.Option(True, "--dedup-voting/--no-dedup-voting", help="Count near-duplicate article clusters as one fractional vote"),
    db: str = typer.Option("./stapled.db", help="Path to database"),
    json_output: bool = typer.Option(False, "--json", help="JSON output"),
):
    """Train online EM on streaming remote CSV."""
    out = CLIOutput(json_mode=json_output)
    try:
        if kind not in ("true", "fake"):
            raise ValueError(f"--kind must be 'true' or 'fake', got '{kind}'")

        conn = connect(db)

        # Reset cursor if requested
        if reset:
            conn.execute("DELETE FROM source_cursor WHERE source_url = ?", (source,))
            conn.commit()

        # Initialize online EM lazily (after first batch insert)
        em = None
        outlet_ids = None

        # Stream and process batches
        batch_bytes = batch_mb * 1024 * 1024
        batch_count = 0
        total_rows = 0
        online_ll_trace = []
        new_events_count = 0
        new_claims_count = 0

        for batch_rows in iter_remote_lines(source, batch_bytes, conn):
            if max_batches and batch_count >= max_batches:
                break

            batch_count += 1
            total_rows += len(batch_rows)

            # Load articles from batch rows
            # Handle both custom (outlet field) and ISOT format (subject → outlet mapping for fake)
            article_ids = []
            for row in batch_rows:
                # Use 'text' field if body not present (ISOT format)
                body_text = row.get("body") or row.get("text", "")
                title = row.get("title", "")

                # Skip if missing critical fields or body too short
                if not title or not body_text or len(body_text) < 200:
                    continue

                # Get or create outlet based on kind
                outlet_name = row.get("outlet")
                if outlet_name:
                    # Custom outlet field: get-or-create with that name
                    outlet_id = _get_or_create_outlet(
                        conn, outlet_name, feed_url=None, is_synthetic=0
                    )
                elif kind == "true":
                    # Reuters: get-or-create 'reuters'
                    outlet_id = _get_or_create_outlet(
                        conn, "reuters", feed_url=None, is_synthetic=0
                    )
                    # Strip Reuters dateline from body
                    body_text = _strip_reuters_dateline(body_text)
                else:
                    # Fake news: derive outlet name from subject
                    subject = row.get("subject", "news")
                    outlet_name = _normalize_subject(subject)
                    outlet_id = _get_or_create_outlet(
                        conn, outlet_name, feed_url=None, is_synthetic=0
                    )

                # For ISOT, use the whole title as URL if no explicit URL
                url = row.get("url") or f"http://example.com/{outlet_id}/{title.replace(' ', '_')}"

                # Check if article already exists
                try:
                    cursor = conn.execute(
                        "SELECT id FROM article WHERE outlet_id = ? AND url = ?",
                        (outlet_id, url),
                    )
                    existing = cursor.fetchone()
                    if existing:
                        article_ids.append(existing[0])
                        continue

                    cursor = conn.execute(
                        """INSERT INTO article (outlet_id, corpus_id, url, title, body, ingest_status)
                           VALUES (?, NULL, ?, ?, ?, 'ok')""",
                        (outlet_id, url, title, body_text),
                    )
                    article_ids.append(cursor.lastrowid)
                except sqlite3.IntegrityError:
                    # Skip on constraint violation
                    continue

            if not article_ids:
                continue

            conn.commit()

            # Dedup and extract
            dedup_new_articles(conn, article_ids)
            extract_all_unextracted(conn, article_ids)
            update_all_framing(conn, article_ids)

            # Get newly created claim IDs. One JSON parameter instead of one per
            # article: SQLite allows 32,766 bound parameters.
            cursor = conn.execute(
                "SELECT id FROM claim WHERE article_id IN (SELECT value FROM json_each(?))",
                (json.dumps(article_ids),),
            )
            new_claim_ids = [row[0] for row in cursor.fetchall()]

            # Align incremental
            if new_claim_ids:
                align_stats = align_incremental(conn, new_claim_ids)
                new_events_count += align_stats["events_created"]
                new_claims_count += align_stats["claims_aligned"]

            # Lazy-initialize OnlineEM after first batch with articles
            if em is None:
                cursor = conn.execute("SELECT DISTINCT id FROM outlet ORDER BY id")
                outlet_ids = [row[0] for row in cursor.fetchall()]
                if not outlet_ids:
                    raise ValueError("No outlets in database. Load data first (load_isot, load_real, etc.)")
                em = OnlineEM(outlet_ids, tolerance=1e-5, conn=conn, dedup_voting=dedup_voting)

            # Get events with claims (no corpus_id)
            cursor = conn.execute(
                """SELECT DISTINCT e.id FROM event e
                   JOIN claim c ON e.id = c.event_id
                   WHERE e.corpus_id IS NULL"""
            )
            event_ids = [row[0] for row in cursor.fetchall()]

            if event_ids:
                # E-step (loads from DB)
                result = em.e_step_batch(event_ids)
                batch_stats = result["batch_stats"]
                batch_ll = result["batch_ll"]

                batch_stats["ll"] = batch_ll
                online_ll_trace.append(batch_ll)

                # Accumulate with Robbins-Monro
                em.accumulate(batch_stats, batch_count - 1)

        # Get top 3 outlets by reliability
        top_3_outlets = []
        if em is not None:
            params = em.params()
            top_3_outlets = sorted(
                [(o, params[o]["reliability"]) for o in outlet_ids],
                key=lambda x: x[1],
                reverse=True,
            )[:3]

        out.set_data(
            total_rows=total_rows,
            batches_processed=batch_count,
            new_events=new_events_count,
            new_claims=new_claims_count,
            final_ll=float(online_ll_trace[-1]) if online_ll_trace else 0.0,
            top_outlets=[{"outlet_id": o, "reliability": float(r)} for o, r in top_3_outlets],
        )

        rows = [
            {"metric": "Batches processed", "value": str(batch_count)},
            {"metric": "Total rows", "value": str(total_rows)},
            {"metric": "New events", "value": str(new_events_count)},
            {"metric": "New claims", "value": str(new_claims_count)},
            {
                "metric": "Final LL",
                "value": (
                    f"{online_ll_trace[-1]:.2f}" if online_ll_trace else "N/A"
                ),
            },
        ]
        out.print_table(rows, ["metric", "value"], "Online EM Streaming Complete")
        out.output("train_stream", exit_code=0)

    except Exception as e:  # noqa: BLE001 - CLI boundary: report any failure and exit non-zero
        out.add_error(str(e))
        out.output("train_stream", exit_code=1)
        raise typer.Exit(code=1)


@app.command()
def train_report(
    out_dir: str = typer.Option("./docs", help="Output directory for report"),
    db: str = typer.Option("./stapled.db", help="Path to database"),
    json_output: bool = typer.Option(False, "--json", help="JSON output"),
):
    """Generate streaming EM training report with convergence + reliability charts."""
    out = CLIOutput(json_mode=json_output)
    try:
        conn = connect(db)

        # Generate convergence + reliability trajectory PNGs
        convergence_path = online_convergence(conn, out_dir)
        trajectory_path = reliability_trajectory(conn, out_dir)

        # Create output directory
        out_path = Path(out_dir)
        out_path.mkdir(parents=True, exist_ok=True)

        # Generate HTML report embedding both PNGs
        html_file = out_path / "stream.html"
        html_content = _generate_training_report(convergence_path, trajectory_path, conn)
        html_file.write_text(html_content)

        out.set_data(
            report_path=str(html_file),
            convergence_chart=convergence_path,
            trajectory_chart=trajectory_path,
        )
        rows = [
            {"file": "stream.html"},
            {"file": "convergence chart"},
            {"file": "trajectory chart"},
        ]
        out.print_table(rows, ["file"], "Training Report Generated")
        out.output("train_report", exit_code=0)

    except Exception as e:  # noqa: BLE001 - CLI boundary: report any failure and exit non-zero
        out.add_error(str(e))
        out.output("train_report", exit_code=1)
        raise typer.Exit(code=1)


def _generate_training_report(
    convergence_path: str | None,
    trajectory_path: str | None = None,
    conn=None,
) -> str:
    """Generate HTML report for streaming EM training."""
    # Pull training stats from DB if available
    stats_rows = ""
    if conn is not None:
        try:
            for src, rows_n, done in conn.execute(
                "SELECT source_url, rows_ingested, done FROM source_cursor"
            ):
                name = src.rsplit("/", 1)[-1]
                status = "complete" if done else "in progress"
                stats_rows += f"<tr><td>{name}</td><td>{rows_n:,}</td><td>{status}</td></tr>"
            n_articles = conn.execute("SELECT COUNT(*) FROM article").fetchone()[0]
            n_outlets = conn.execute("SELECT COUNT(*) FROM outlet").fetchone()[0]
            n_events = conn.execute("SELECT COUNT(*) FROM event").fetchone()[0]
            n_claims = conn.execute("SELECT COUNT(*) FROM claim").fetchone()[0]
            stats_rows += (
                f"<tr><td>articles</td><td>{n_articles:,}</td><td>—</td></tr>"
                f"<tr><td>outlets</td><td>{n_outlets:,}</td><td>—</td></tr>"
                f"<tr><td>events</td><td>{n_events:,}</td><td>—</td></tr>"
                f"<tr><td>claims</td><td>{n_claims:,}</td><td>—</td></tr>"
            )
        except Exception:  # noqa: BLE001, S110 - CLI boundary: report any failure and exit non-zero
            pass

    stats_section = ""
    if stats_rows:
        stats_section = f"""
        <div class="chart-section">
            <h2>Training Data</h2>
            <table style="width:100%;border-collapse:collapse;">
                <tr><th align="left">source / metric</th><th align="left">rows</th><th align="left">status</th></tr>
                {stats_rows}
            </table>
        </div>
        """

    chart_section = ""
    if convergence_path:
        chart_section += f"""
        <div class="chart-section">
            <h2>Convergence Analysis</h2>
            <figure>
                <img src="{convergence_path}" alt="Online EM convergence" style="max-width:100%;">
                <figcaption>Per-batch log-likelihood during streaming training — flattening curve means the model stopped learning new structure.</figcaption>
            </figure>
        </div>
        """
    if trajectory_path:
        chart_section += f"""
        <div class="chart-section">
            <h2>Outlet Consensus-Agreement Trajectory</h2>
            <figure>
                <img src="{trajectory_path}" alt="Consensus-agreement trajectory" style="max-width:100%;">
                <figcaption>Per-outlet consensus-agreement estimate after each training batch — stable lines indicate converged parameters.</figcaption>
            </figure>
        </div>
        """

    chart_section = stats_section + chart_section + """
        <p style="background:#fff3cd;border-left:4px solid #ffc107;padding:12px 16px;margin:16px 0;font-size:0.9em;">
        Note: This model measures consensus among outlets, not objective truth.
        Outlets dominating coverage may outrank factual but minority voices.
        Treat consensus-agreement scores as a starting point for investigation, not final verdicts.</p>
        """

    html = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>Streaming EM Training Report</title>
    <style>
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
            margin: 20px;
            background: #f5f5f5;
            color: #333;
        }}
        .container {{
            max-width: 900px;
            margin: 0 auto;
            background: white;
            padding: 30px;
            border-radius: 4px;
            box-shadow: 0 1px 3px rgba(0,0,0,0.1);
        }}
        h1 {{
            color: #222;
            border-bottom: 2px solid #ddd;
            padding-bottom: 10px;
        }}
        .chart-section {{
            margin: 30px 0;
            padding: 20px;
            background: #f9f9f9;
            border-radius: 4px;
        }}
        a {{
            color: #1f77b4;
            text-decoration: none;
        }}
        a:hover {{
            text-decoration: underline;
        }}
    </style>
</head>
<body>
    <div class="container">
        <h1>Streaming EM Training Report</h1>
        <p>Generated using online Dawid-Skene EM with Robbins-Monro step sizes.</p>
        {chart_section}
    </div>
</body>
</html>"""
    return html


@app.command("load-frontpages")
def load_frontpages_cmd(
    repo: str = typer.Option("/tmp/fp2026", "--repo", help="Path to frontpage-archive-2026 git clone"),
    since: str | None = typer.Option(None, "--since", help="ISO-8601 date filter (earliest)"),
    until: str | None = typer.Option(None, "--until", help="ISO-8601 date filter (latest)"),
    limit_commits: int | None = typer.Option(None, "--limit-commits", help="Max commits to process"),
    db: str = typer.Option("./stapled.db", help="Path to database"),
    json_output: bool = typer.Option(False, "--json", help="JSON output"),
):
    """Load frontpage-archive-2026 German news corpus."""
    out = CLIOutput(json_mode=json_output)
    try:
        conn = connect(db)
        counts = load_frontpages(conn, repo_path=repo, since=since, until=until, limit_commits=limit_commits)

        out.set_data(**counts)
        rows = [
            {"metric": "Commits processed", "value": str(counts["commits_processed"])},
            {"metric": "Articles new", "value": str(counts["articles_new"])},
            {"metric": "Articles updated", "value": str(counts["articles_updated"])},
            {"metric": "Title variants", "value": str(counts["title_variant_updates"])},
            {"metric": "Outlets", "value": str(counts["outlets"])},
            {"metric": "Skipped", "value": str(counts["skipped"])},
        ]
        out.print_table(rows, ["metric", "value"], "Frontpages Load Complete")
        out.output("load-frontpages", exit_code=0)

    except Exception as e:  # noqa: BLE001 - CLI boundary: report any failure and exit non-zero
        out.add_error(str(e))
        out.output("load-frontpages", exit_code=1)
        raise typer.Exit(code=1)


@app.command("load-us-headlines")
def load_us_headlines_cmd(
    path: str = typer.Option("corpus/us/headlines.csv.gz", "--path", help="Path to CSV or CSV.gz file"),
    min_outlet_articles: int = typer.Option(20, "--min-outlet-articles", help="Minimum articles per domain"),
    db: str = typer.Option("./stapled.db", help="Path to database"),
    json_output: bool = typer.Option(False, "--json", help="JSON output"),
):
    """Load US headlines CSV corpus."""
    out = CLIOutput(json_mode=json_output)
    try:
        conn = connect(db)
        counts = load_us_headlines(conn, path=path, min_outlet_articles=min_outlet_articles)

        out.set_data(**counts)
        rows = [
            {"metric": "Rows read", "value": str(counts["rows_read"])},
            {"metric": "Articles new", "value": str(counts["articles_new"])},
            {"metric": "Articles existing", "value": str(counts["articles_existing"])},
            {"metric": "Outlets kept", "value": str(counts["outlets_kept"])},
            {"metric": "Outlets dropped", "value": str(counts["outlets_dropped"])},
            {"metric": "Skipped", "value": str(counts["skipped"])},
        ]
        out.print_table(rows, ["metric", "value"], "US Headlines Load Complete")
        out.output("load-us-headlines", exit_code=0)

    except Exception as e:  # noqa: BLE001 - CLI boundary: report any failure and exit non-zero
        out.add_error(str(e))
        out.output("load-us-headlines", exit_code=1)
        raise typer.Exit(code=1)


@app.callback()
def main(version: bool = typer.Option(None, "--version", help="Show version")):
    """Stapled-news: infer latent truth from multi-outlet coverage."""
    if version:
        print(f"stapled-news {__version__}")
        raise typer.Exit()


if __name__ == "__main__":
    app()
