# Operations

## What this repo is

Infer latent truth from multi-outlet news coverage via statistical inference. It implements STAPLE (Simultaneous Truth and Performance Level Estimation, Warfield et al. 2004) and Dawid-Skene EM over US political headlines: it generates ground-truth-labeled synthetic corpora, validates them statistically, runs inference to estimate outlet reliability, bias and true event states, and exports results as static sites. The production site deploys from `main`; `development` accretes the real corpus daily via `fetch-us-news.yml` but is not deployed.

## CI

One minimal lane (`.github/workflows/ci.yml`): ruff lint and pytest on PRs and on development and main, plus the consensus regression check (`test_consensus.js`) and the extension rule tests (`extension/test/`). All of them block. Scheduled jobs: `fetch-us-news.yml` (daily corpus accrual on development only) and `pages.yml` (deploy `docs/` to GitHub Pages on main).

## Corpus store

The corpus lives in the Supabase table `headlines` (url primary key). Repo variable `CORPUS_STORE` picks the store: unset or `git` keeps committing `corpus/us/headlines.csv.gz` (and mirrors to Supabase if secrets exist); `supabase` upserts each run and uploads `fetch-latest.csv.gz` as an artifact. `supabase-backfill.yml` loads the gzip once. A snapshot is pinned in `corpus/us/SNAPSHOT.json`; loaders fall back to it when the gzip is absent. The gzip leaves history after the planned rewrite.

## Corpus freshness (git mode)

`corpus/us/headlines.csv.gz` accretes daily (cron `17 8 * * *`) on `development` via `.github/workflows/fetch-us-news.yml`. GDELT throttles; RSS and Google News publisher feeds are the working sources. The fetch only works from an Actions runner: Claude Code sandbox sessions are denied by the egress proxy (403 on CONNECT to every news host), so a session can rerun the pipeline over the committed corpus but cannot extend it. The production site was frozen as of 2026-06-13.

## Known issues

Recurring per-outlet silent fetch failures (axios, newsmax, reuters) are logged in `FETCH_REPORT.md` (spec-019 N4).
