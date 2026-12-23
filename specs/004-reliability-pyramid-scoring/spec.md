# Spec 004: Reliability-weighted pyramid scoring — feasibility test

**Status:** spike result, NOT a feature spec for implementation. Outcome: undetermined, no validated improvement (see Results). Re-scoped after an adversarial review (Luna, GPT-5.6) found the original single-event proof-of-concept invalid. See `.claude/handoffs/2026-09-07-stapled-pyramid-headline.md` in `agents_Inc` for full prior-session narrative.

## Motivation

`stapled-news`'s Dawid-Skene EM (`src/stapled/infer/em.py`) estimates per-outlet reliability and a binary per-event true state, but produces no synthesized text, no per-claim evidence, and no ranking of candidate headlines. The Pyramid method (Nenkova & Passonneau, 2004) extracts atomic claims and weights each by source count. Both weight by corroboration; neither alone distinguishes corroboration from correctness. The question: does replacing naive source-count weighting with EM-estimated reliability weighting produce a **validated** improvement, not just a **different** score?

## Why the original PoC didn't answer this

A prior session hand-built one micro-PoC: 15 headlines about one event (Maine's 2026 Senate nomination), 6 keyword-matched "SCUs," fed as 6 fake independent binary "events" into `_run_em_single`. Adversarial review found 5 issues, all structural, not implementation bugs:

1. **No anchor** — no gold labels, so EM's binary state can arbitrarily flip which label means "true" (label-switching).
2. **Absence-as-denial** — `obs = 1 if fn(headline) else 0` coded "doesn't mention this claim" as "asserts it's false." Dawid-Skene's binary model reads 0 as an active false claim, not silence.
3. **Circularity** — outlet reliability was estimated from the very SCU-assertion pattern it was then used to reweight.
4. **No ground truth** — two schemes producing different scores (0.65 vs 0.70) proves the scores differ, not that either is more accurate.
5. **SCU independence violated** — the 6 "SCUs" were causally entangled facts about one event, not independent binary items.

## Test design (this spec's actual contribution)

Re-ran the comparison against the design flaws directly, using the real pipeline and the full corpus instead of a hand-built PoC. Script: `scripts/ab_test_reliability_pyramid.py`.

Terminology: this spec says **reference panel** for the held-out outlets. PR #40 called them the "anchor panel", but `CONTEXT.md` reserves **Anchor** for truth values from fact-check datasets and states that a single Outlet is never an Anchor. The JSON keys (`anchor_label`, `n_anchor`, ...) keep the old word only so that the committed result file stays readable.

| Finding | How this test addresses it |
|---|---|
| 1. No anchor | Outlets with an independent MBFC `fact: high` rating (`outlet_external_label`, loaded via `load-external-labels`, sourced outside this corpus) form a held-out reference panel. Panel outlets are excluded from reliability fitting entirely; their assertions are read only as the validation target. This gives an external target, not an Anchor. |
| 2. Absence-as-denial | Uses the real `claim`/`article`/`event` tables via the same query shape as `em._load_claims_by_event(is_real=True)`: a row exists only if that outlet actually made that claim. Silence is therefore never coded as 0. The 0/1 value itself is still keyword-coded, see Limitations. |
| 3. Circularity | Outlet reliability is fit via `_run_em_single` on a 70% **train** split of real events (panel outlets excluded from the fit). Scoring happens only on the disjoint 30% **test** split, using non-anchor outlets' claims — the weights are never fit on the data they're then used to score. |
| 4. No ground truth | Each scheme's test-side score (built only from non-anchor outlets) is compared against the reference panel's own majority assertion for that same event — an externally sourced signal neither scheme's weights were fit on. This is a proxy-ground-truth test (see Limitations), not a truth oracle, but it is an independent target, which finding 4 says a valid test needs. "External" does not mean statistically independent: syndicated copy can put the same headline on both sides. |
| 5. SCU independence | Units of analysis are the pipeline's real aligned events (`align-cmd`: TF-IDF + entity clustering over the full 37k-article corpus), not hand-picked sub-claims of one story. |

Unit of analysis note: the real extraction pipeline (`src/stapled/extract/claims.py`) currently produces one `occurred`/`not-occurred` claim per article per aligned event, not multiple decomposed sub-claims per article. So "SCU" in this test maps to **one real-world event**, not a further decomposition of a single story into atomic facts the way classic Pyramid scoring does within one summary. That's a narrower unit than the original PoC's per-story SCU pyramid — see Limitations.

## Method

The numbers in Results come from the PR #40 version of the script (commit 5e4b197). The current script contains the corrections listed under "Corrections after review". It cannot regenerate those numbers here, because the full MBFC label file is not in this repository.

1. `load-us-headlines` (37,358 articles, 323 outlets) (this step also creates one claim per article) → `align-cmd` (4,276 real events).
2. `load-external-labels` → 859 MBFC ratings; join on outlet domain gives 32 outlets in-corpus with `fact: high`.
3. Filter to events with ≥3 distinct outlets and ≥1 panel outlet (395 of 4,276).
4. Split events 70/30 (seed 42) into train/test. This is one split, not cross-validation.
5. Fit EM (`_run_em_single`, 5 restarts, best log-likelihood, non-degenerate) on train events, panel outlets excluded → per-outlet reliability = mean(sensitivity, specificity).
6. Per test event: `naive_score` = mean observation across the articles of non-panel outlets; `reliability_score` = reliability-weighted mean across the same articles, with weight 0.5 for an outlet that has no train claim; `anchor_label` = majority observation among the articles of panel outlets (excluded from step 5 entirely). The article votes, as in the batch EM (`src/stapled/infer/em.py`); syndicated copies are not collapsed.
7. Compare both scores to `anchor_label` via MAE and thresholded accuracy.

## Analysis plan for the contested-event interval (issue #41)

This section was written and committed before either analysis below was run.

**Primary analysis.** Input: the committed PR #40 `per_event` rows, unchanged. Subgroup: contested events, `0 < naive_score < 1`. Statistic: the mean of `d = |naive_score - anchor_label| - |reliability_score - anchor_label|`, so a positive value favours reliability weighting. Interval: paired percentile bootstrap, 95%, 20,000 resamples of events, seed 42 (`scripts/bootstrap_contested_mae.py`).

| Outcome | Meaning |
|---|---|
| Interval wholly above zero | On this split and this panel, reliability weighting has a lower error on contested events. It is a conditional benefit on a proxy, not a general one. |
| Interval contains zero | Undetermined. "No validated improvement" stands, but equivalence is not shown either. |
| Interval wholly below zero | Reliability weighting has a higher error on contested events of this split. |

Checks, which do not replace the primary interval: the BCa interval and a two-sided sign-flip p-value (the subgroup is small and skewed), the leave-one-out range of the mean, the same analysis over all events, and the mean of d by panel label. The last one matters because the panel label is mostly 1: a scheme that only pushes scores towards 1 gains on label-1 events and loses on label-0 events. If a check disagrees with the primary interval, the result is reported as fragile.

The interval treats the events as the only source of randomness. It does not cover the choice of split seed, the fitted weights or the panel.

**Partial-panel sensitivity check (28 of 32 anchor outlets), not a rerun of PR #40.** The MBFC label file is not in this repository, so a full rerun is not possible here. Two committed result files, `results/e4_external.csv` and `results/e4_external_fnn.csv`, carry MBFC ratings for the outlets that passed the filters of experiment E4. The missing panel outlets are therefore not missing at random, and they act as ordinary outlets in this check. Fixed in advance:

- Corpus: snapshot `headlines-2026-11-18.csv.gz`, rows with seendate up to and including 2026-08-13. This keeps 37,385 articles from 321 outlets; PR #40 reports 37,358 and 323. The cutoff is not tuned further.
- Statistic: the primary statistic above, once per split seed, for the 30 split seeds 42 to 71, with the current script.
- Report: all seeds, the distribution of the mean, and the shares of seeds whose interval lies above zero, below zero, or contains zero.
- Reading: "stable benefit" needs at least half of the intervals above zero and none below; "stable harm" is the mirror image; anything else is undetermined. All seeds split the same events, so they are not independent samples and their shares are not a significance level.

The committed PR #40 rows stay the primary evidence for issue #41, whatever this check shows.

## Results

269 train events (258 non-anchor outlets), 116 test events scored against the reference panel:

| Metric | Naive count | Reliability-weighted | Constant prediction of 1 |
|---|---|---|---|
| MAE vs. panel | 0.0671 | 0.0644 | 0.0690 |
| Accuracy vs. panel, a score of 0.5 counts as 1 (PR #40 rule) | 0.9569 | 0.9569 | 0.9310 |
| Accuracy vs. panel, a score of 0.5 earns half credit | 0.9483 | 0.9569 | 0.9310 |

The panel says 1 on 108 of 116 events, so most of the accuracy is base rate. The accuracy tie depends on the tie rule: naive scoring lands on exactly 0.5 on two events, both labelled 1. On 91 of 116 events the outlets are unanimous and both schemes give the same score.

Full output: `results_us/ab_test_reliability_pyramid.json` (byte-identical to PR #40).

### Interval on the contested-event gap (issue #41)

Primary analysis on the committed PR #40 rows, output in `results_us/bootstrap_contested_mae.json`. Positive values favour reliability weighting.

| Quantity | Contested events | All events |
|---|---|---|
| Events | 25 | 116 |
| Mean improvement in absolute error | 0.0125 | 0.0027 |
| 95% percentile bootstrap interval | -0.0059 to 0.0317 | -0.0013 to 0.0071 |
| 95% BCa interval (check) | -0.0048 to 0.0330 | -0.0009 to 0.0077 |
| Sign-flip p-value (check) | 0.22 | 0.22 |
| Improved / worsened / tied | 13 / 12 / 0 | 13 / 12 / 91 |
| Leave-one-out range of the mean | 0.0071 to 0.0170 | 0.0015 to 0.0036 |

The interval contains zero and both checks agree with it. No single event decides this: the mean stays positive whichever event is left out. The median improvement is 0.0030, a quarter of the mean, so a few events carry most of the gap. The largest gain (0.14) is an event with two non-panel articles, where weighting only breaks a 1-1 tie. The mean is similar on the 4 label-0 events (0.016) and the 21 label-1 events (0.012), so the gap is not only a push towards the majority label; four events are too few to say more.

### Partial-panel sensitivity check (28 of 32 anchor outlets), not a rerun of PR #40

Output in `results_us/partial_panel_sensitivity.json`. One deviation from the plan, which cannot change a number: each split ran one EM restart instead of five, because all five were byte-identical on seed 42. To reproduce, keep the snapshot rows with seendate up to 2026-08-13 in `cut.csv`, then:

```
stapled load-us-headlines --path cut.csv --db partial.db
stapled align-cmd --db partial.db
python scripts/ab_test_reliability_pyramid.py --db partial.db --out OUT.json --n-splits 30 --restarts 1 \
  --panel-csv results/e4_external.csv results/e4_external_fnn.csv
```

The rebuilt corpus gives 4,262 events (PR #40: 4,276), of which 367 are eligible under the corrected rule and 378 under the PR #40 rule (PR #40: 395).

| Quantity over 30 split seeds | Value |
|---|---|
| Intervals above zero / containing zero / below zero | 1 / 29 / 0 |
| Mean improvement: minimum, quartiles, maximum | -0.0223, -0.0018, 0.0048, 0.0085, 0.0149 |
| Seeds with a positive mean | 21 |
| Contested events per split | 13 to 25 |
| Distinct contested events over all seeds | 66, each in 8.8 splits on average |

The EM code changed after this run (log-space likelihood, orientation of the two classes by claims). A repeat with the new code on the same database gave the same counts, 1 / 29 / 0 and 21 positive means, and every value in the table is the same at the digits shown.

By the rule fixed in advance this is undetermined. The sign of the mean changes with the split seed, and the PR #40 mean of 0.0125 lies in the upper quarter of this distribution. In 25 of the 30 splits a constant prediction of 1 has a lower MAE than either scheme.

**Verdict: undetermined, with no validated improvement.** On this split and this panel the data fit both a small loss and a moderate gain from reliability weighting. The earlier wording, that the two schemes "are not meaningfully different", claimed more than the test shows: it did not establish equivalence. The opposite claim, a real benefit on contested events, is not supported either. Equal thresholded accuracy says little here, because 91 of 116 events are unanimous and give both schemes the same score.

Read together with the 4,276-vs-395 filter drop: of 4,276 real events, only 395 (9.2%) had both enough outlet coverage and any panel-outlet coverage at all — panel coverage is the binding constraint, not corpus size. A different or larger panel could change this result.

## Limitations

- **Proxy ground truth, not truth.** "The reference panel says X" is an independently-sourced signal, not a metaphysical truth oracle — MBFC's `fact: high` label is itself a human editorial judgment about outlets, not events. Treat the reported accuracy/MAE numbers as "agreement with a trusted-outlet panel," not "correctness."
- **SCU granularity is event-level, not sub-event.** This test validates reliability-weighting at the same granularity `stapled-news`'s EM already operates at (one binary claim per event). It does not test the original ambition — weighting sub-claims *within* one story to synthesize a single reliability-aware headline — because the extraction pipeline doesn't yet decompose one event into multiple atomic sub-claims. That remains unbuilt and untested.
- **The observation is a negation-word flag.** `us_headlines.py` stores `not-occurred` when a headline contains a word such as "no", "not", "rejects" or "fake". "Trump says no deal" becomes 0 although it reports the event. Both the scores and the panel label inherit this coding, so the test measures agreement on negation wording as much as agreement on events.
- **Shared copy.** Wire outlets can sit in the panel while other outlets republish their headlines. The panel is external to the weights, but not independent of the scored headlines. No dedup step was run. In the rebuilt corpus, 155 of 367 eligible events have an identical headline on the panel side and the non-panel side, and in 185 events at least one outlet votes more than once.
- **Reference panel is small and US/English-language MBFC-rated only** (32 outlets, 9.2% event coverage) — results may not generalize to outlets or event types outside that overlap.
- **EM restarts, degeneracy and class orientation**: the script keeps the best log-likelihood among non-degenerate fits and raises if every fit is degenerate. A non-converged fit is not discarded; its status is reported. The 5 restarts give byte-identical fits, because the first E-step overwrites the random starting posteriors, so restart selection protects against nothing in this build. The EM oriented its two classes only by mean reliability ≥ 0.5 when these numbers were made. It now swaps them only if less than half of the certainty-weighted claims agree with the inferred state. The script reports how often the fitted states agree with the train majority, so that a switched solution is visible.
- **Scope of the interval.** The bootstrap resamples events only. It holds the split seed, the fitted weights and the panel fixed, so the true uncertainty is larger. The partial-panel check shows the split-seed part: the mean ranges from -0.022 to 0.015.
- **Low power.** The contested subgroup has 25 events, and 13 of them have a single panel article as their label. If the observed mean and spread were the true ones, about 120 contested events would be needed for 80% power.
- **The partial panel is a selected panel.** The committed E4 files list only outlets that passed E4's filters, so the 4 missing outlets are not missing at random. Their names cannot be recovered from the committed files. In this check they count as ordinary outlets.
- **Weights are weakly separated.** In the partial-panel check the mean fitted reliability is 0.53 to 0.56, close to the 0.5 at which the EM flips its classes. The fitted states still agree with the train majority on 96% to 99% of events, so no split was switched. Between 5 and 40 test outlets per split have no train claim and get the default weight 0.5.
- Reliability is a single point estimate (mean of sensitivity and specificity) per outlet; its own uncertainty is not propagated.

## Recommendation

Do not implement reliability-weighted pyramid scoring as a shipped feature on the strength of this result: the interval contains zero. If revisited: (a) grow the reference panel (more MBFC-rated outlets, or a second independent rating source) until there are enough contested events for a decisive interval, (b) collapse syndicated copies and replace the negation-word flag before the comparison, and (c) build genuine within-event sub-claim (SCU) decomposition in `extract/claims.py` before attempting the original per-story pyramid comparison — the event-level test here is a necessary precursor, not a substitute for that.

## Corrections after review

Defects found in the PR #40 script and fixed in the current one:

| Defect in PR #40 | Correction |
|---|---|
| "At least 2 non-anchor" counted articles, so one outlet with two articles passed as corroboration | Counts distinct non-panel outlets, before the split |
| A tied panel was labelled 1 | A tied panel gives no label; the event is dropped and counted |
| A score of exactly 0.5 counted as a prediction of 1 | Half credit |
| Default weight for unseen outlets was applied silently | Unseen outlets are counted per event and per split; the weight stays 0.5 |
| A new run overwrote the committed result | `--out` is required and must not exist |
| No base rate reported | MAE of a constant prediction of 1 is in the summary |

The committed rows do not say how many of the 116 events have only one distinct non-panel outlet or a tied panel, because they store article counts only.

## Provenance

`stapled-news`: https://github.com/domattioli/stapled-news. Pyramid method: Nenkova & Passonneau (2004), HLT-NAACL. MBFC labels: `mbfc_acl2020` source in `src/stapled/ingest/fakenewsnet.py`, already used for this purpose in `src/stapled/experiments/e4_external.py`. Original PoC and adversarial review: `.claude/handoffs/2026-09-07-stapled-pyramid-headline.md` (`agents_Inc` repo).
