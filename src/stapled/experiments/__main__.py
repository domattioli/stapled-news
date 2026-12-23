"""Command-line interface for experiments."""

import argparse
import sys
from pathlib import Path

from stapled.experiments import (
    e1_recovery,
    e2_syndication,
    e3_isot,
    e3b_fnn,
    e4_external,
    e5_omission,
    e6_anchoring,
    e7_consensus,
)
from stapled.experiments.runner import run_experiment

# Input database of each experiment that reads one; e1 and e2 generate their own.
DEFAULT_DB = {
    "e3": "stream.db",
    "e3b": "fnn.db",
    "e4": "fnn.db",
    "e4_uci": "uci.db",
    "e5": "uci.db",
    "e6": "stream.db",
    "e7": "fp.db",
}
# More outer seeds give no independent replicates here.
SINGLE_RUN = {
    "e1": "it averages over seeds seed..seed+29 itself, so outer runs would share them",
    "e2": "it averages over seeds seed..seed+9 itself, so outer runs would share them",
    "e3": "it does not use the seed, so all runs would be equal",
    "e5": "it does not use the seed, so all runs would be equal",
}


def main(argv=None):
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(description="Run stapled-news experiments")
    parser.add_argument(
        "experiment",
        choices=["e1", "e2", "e3", "e3b", "e4", "e4_uci", "e5", "e6", "e7"],
        help="Experiment name",
    )
    parser.add_argument("--seed", type=int, default=42, help="Random seed (default 42)")
    parser.add_argument("--n-seeds", type=int, default=1, help="Run seeds seed..seed+N-1 (default 1)")
    parser.add_argument("--quick", action="store_true", help="Quick mode (2 seeds instead of 30)")
    parser.add_argument("--out-dir", default="results", help="Output directory (default: results)")
    parser.add_argument(
        "--db-path",
        default=None,
        help="Input DB (defaults: " + ", ".join(f"{e} {db}" for e, db in DEFAULT_DB.items()) + ")",
    )

    args = parser.parse_args(argv)
    if args.n_seeds < 1:
        parser.error("--n-seeds must be >= 1")
    if args.n_seeds > 1 and args.experiment in SINGLE_RUN:
        parser.error(f"--n-seeds > 1 is not valid for {args.experiment}: {SINGLE_RUN[args.experiment]}")
    if args.db_path and args.experiment not in DEFAULT_DB:
        parser.error(f"--db-path is not valid for {args.experiment}: it generates its own data")

    # Map experiment names to modules and functions
    experiment_map = {
        "e1": (e1_recovery, "run"),
        "e2": (e2_syndication, "run"),
        "e3": (e3_isot, "run"),
        "e3b": (e3b_fnn, "run"),
        "e4": (e4_external, "run"),
        "e4_uci": (e4_external, "run"),
        "e5": (e5_omission, "run"),
        "e6": (e6_anchoring, "run"),
        "e7": (e7_consensus, "run"),
    }

    if args.experiment not in experiment_map:
        print(f"Unknown experiment: {args.experiment}", file=sys.stderr)
        sys.exit(1)

    module, fn_name = experiment_map[args.experiment]
    fn = getattr(module, fn_name)

    # Build config
    if args.experiment == "e4_uci":
        config = {
            "db_path": args.db_path or DEFAULT_DB["e4_uci"],
            "min_outlets": 2,
            "batch_size": 32,
            "min_articles_per_outlet": 5,
            "min_obs": 3,
        }
    else:
        config = {
            "quick": args.quick,
        }
        if args.experiment in DEFAULT_DB:
            # Explicit, so that the manifest records the hash of the database that was read.
            config["db_path"] = args.db_path or DEFAULT_DB[args.experiment]

    for seed in range(args.seed, args.seed + args.n_seeds):
        out_dir = args.out_dir if args.n_seeds == 1 else str(Path(args.out_dir) / f"seed_{seed}")

        # Run experiment
        entry = run_experiment(args.experiment, fn, config, seed, out_dir=out_dir)

        # Print summary
        print(f"Experiment {args.experiment} completed")
        print(f"  Seed: {entry['seed']}")
        print(f"  Outputs: {len(entry['outputs'])} files")
        print(f"  Git SHA: {entry['git_sha'][:8]}")
        print(f"  Config hash: {entry['config_hash'][:8]}")
        if entry.get("metrics"):
            print(f"  Metrics: {entry['metrics']}")


if __name__ == "__main__":
    main()
