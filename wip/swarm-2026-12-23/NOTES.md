# Working notes of the issue batch, 2026-12-23

**Not for merging.** These files were only in a temporary container. They are the
repro, simulation, mutation and measurement scripts behind the commits on
`fix/swarm-issue-batch` (checked at 3da4871). They are unpolished, and most contain
absolute paths of that container (`/tmp/claude-0/...`). `ruff check .` fails on this
branch because of them.

| Folder | Content |
|---|---|
| `bin/` | test runner limits, `redcheck.sh` (are a commit's tests red without its fix?), its output, build of the test database |
| `em/` | batch and streaming EM: simulations, restarts, orientation, streaming alignment |
| `ingest/`, `review-ingest/` | streaming, dedup, fetch: repros by the author and by the reviewer |
| `align/` | alignment, giant event, negation, extraction |
| `consensus/` | consensus distance, mutation runs of the page check |
| `abtest/` | spec 004: partial-panel database, checks, review of the EM commits |
| `mutation/` | 97 one-line mutants and the results on development 7bd3f6e |
| `extension/` | 200 hand-labelled headlines and the scripts behind the precision numbers |

## Commit 69e69ef: own starting point for each EM restart

On branch `fix/em-restart-starting-points`, not merged. On development all restarts
give the same fit, because the first E-step overwrites the random start. 69e69ef fixes
that, but then picks the fit with the best log-likelihood.

The reviewer rejected it. The M-step does not maximise the likelihood that is tempered
by claim certainty, so with certainty 0.7 the best log-likelihood can be a noisier fit
(`abtest/rev/restarts.py`, `abtest/rev/realem.py`: 3 states change, rank correlation
0.80 between the first and the selected fit).

Which certainty applies depends on the pipeline:

- `load-us-headlines` then `align-cmd` (used for spec 004): 0.7 for every claim. The
  objection holds.
- with `extract` in between: 1.0 for 18,841 of 19,454 aligned claims. The objection is
  weak there.

Options: an exact M-step for tempered claims, or leave restarts without effect.

## Confirmed bugs that are not fixed

- Negation: "hasn't", "cannot", "never", "denies", "refuses" are not recognised. A
  headline with "no" or "not" is stored as "event did not happen", also for "Trump says
  no deal".
- "May" (the month) is read as a hedge. Time and location match inside other words. The
  atom extractor reads some nouns as verbs.
- The cap on block size in alignment can split identical wire copies.
- Giant event: the bonus of 0.1 for shared entities puts 49,878 of 51,111 headlines of a
  full run into one event. Proposed, not tried: give the bonus only for rare entities.
- `synth validate` passes a corpus that does not exist. A second `synth generate` fails
  on a UNIQUE constraint.
- `_simhash(None)` crashes.
- `publication_gate` in `infer/atomic_em.py` returns "published" with empty controls,
  which is the CLI default.
- `train-stream --reset` clears the source cursor, not the EM state.
- The caption "rising curve = model learning" in `viz/online_convergence.py` is false.
- `weight` in `_persist_run` is the same for every outlet.
- `_copy_db` in `experiments/e7_consensus.py` opens its source read-write. `copy_db` in
  `experiments/runner.py` does it read-only.
- Databases that streaming dedup had already split stay split until `dedup_cluster_id`
  is set to NULL and dedup is run again.
- A stream source without an ETag that is repaired later keeps raising the malformed
  error until `train-stream --reset`.
- Mutants that still survive: hedge weights and valence sign in `framing.py`, negation
  in `claims.py`, valence bias in the synthetic generator.

## Published numbers that need a correction

- E3b "AUC = 0.09" counts ties as losses. With half credit it is 0.44 (341 outlets,
  14,064 pairs, 9,880 ties). Places: `paper/PAPER.md`, `docs/paper.html`,
  `docs/results.html`, `docs/data/results.json`.
- E6 "rank 2" is a truncated mean rank of 2.8 and 2.6.
- E3 `inversion_flag: false` is wrong for an AUC below 0.5.
- Recovery after dedup fails for perturbed copies: rho 0.51 with 10 copies, -0.69 with 20.
- `docs/data/consensus_us.json` was made before the fixes. In a rerun the mean camp
  distances left / center / right went from 0.828 / 0.819 / 0.821 to 0.822 / 0.826 /
  0.838, the direction from 0.489 to 0.491, the split-half rho from 0.613 to 0.675.

## Not done

- Rerun of the A/B test with all 32 anchor outlets. The labels of 4 are missing here.
- Partial-panel check: repeated on the merged code, same result, 1 / 29 / 0
  (`abtest/partial_panel_rerun_a18a5c2.json`).
- The extension was never tried on the real Google News page. Its labels come from one
  language model, which also wrote the rules.

## Left out of this branch

Databases and the corpus snapshot (about 320 MB; the snapshot is on
GitHub as `corpus/us/headlines.csv.gz` at commit 702e1ae, same sha256), two lists with all 99,444 distinct headlines, copies of
source files, the agents' work instructions, screenshots, trial merges.
