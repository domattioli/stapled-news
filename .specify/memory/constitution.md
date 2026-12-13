# stapled-news Constitution

**Version**: 1.0.0 | **Ratified**: 2026-12-12 | **Last Amended**: 2026-12-12 | **Status**: Ratified

## Purpose

stapled-news treats news outlets as noisy raters of a hidden consensus and estimates both jointly (STAPLE, Dawid-Skene EM). It exports results as static sites. It is a research MVP. The principles below come from `README.md`, `AGENTS.md`, `docs/governance.md` and the CI workflows.

## Core Principles

### I. Synthetic recovery comes before real data

Real-data inference MUST NOT run unless the synthetic recovery verdict is PASS. `infer --synthetic` MUST require a corpus with status PASSED. Documentation MUST NOT be used to bypass either gate.

Rationale: a method that cannot recover seeded outlet reliability cannot be trusted on real headlines. The gates are enforced in code.

### II. Exports follow convergence

A run MUST export only when its status is `converged` and, for synthetic runs, recovery is PASS.

Rationale: an unconverged estimate published as a result misleads every reader of the site.

### III. Runs are reproducible

Synthetic generation MUST take an explicit seed and a config file under `configs/`. Documented expected results (for example `configs/synth-baseline.yml` with seed 42) MUST stay true when the code changes, or the documentation MUST change in the same pull request.

Rationale: the validated path is the synthetic one, and it is only evidence if others can rerun it.

### IV. CI is the merge check

A change MUST pass `ruff check .`, `pytest -q`, the consensus regression (`node test_consensus.js`) and the experiment smoke run in `.github/workflows/ci.yml`. A change that alters inference or export behavior MUST add or update a test.

Rationale: the hosted run is the shared, repeatable verdict.

### V. Corpus fetch runs on Actions only

The corpus fetch MUST run from an Actions runner, not from a Claude Code sandbox. Daily corpus accretion lands on `development`. Details are in `docs/operations.md`.

Rationale: the fetch does not work from a sandbox, and one scheduled path keeps the corpus history auditable.

### VI. Lite governance profile

This repo is a `lite`-profile DomI consumer: no `.domi-pin` and no sync-contract duty. DomI-wide rules MUST NOT be read as inherited pin duties. Issue and PR comments by Claude sessions MUST end with the `[model: ..., repo: ..., session: ...]` footer. Agent instructions live in `AGENTS.md`; a `CLAUDE.md` MUST NOT be added.

Rationale: `docs/governance.md` records the profile; the footer makes automated comments traceable.

## Governance

- **Authority**: this constitution guides `/speckit-*` phases. `AGENTS.md` and `docs/governance.md` win on conflict.
- **Amendment**: by pull request that updates the version and the Last Amended date.
- **Versioning**: MAJOR when a principle is removed or redefined, MINOR when one is added, PATCH for wording.
- **Compliance**: each plan lists every principle as pass, not applicable, or violated with a written justification.
