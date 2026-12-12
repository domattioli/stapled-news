# Governance profile

This repo is a `lite`-profile DomI consumer (roster and profiles: DomI `specs/domi-constitution.md` Article I, ADR 013). It carries AGENTS.md, the canonical label set, and one minimal CI lane. It has no `.domi-pin` and no sync-contract obligation. Upgrading to the `full` profile is a roster change in DomI, not an ad-hoc local decision.

Labels follow DomI's canonical `.github/labels.yml`. Repo-local labels are allowed but must be documented in AGENTS.md.

Work lands on `development`; `main` is production. Promotion is one rolling draft PR `development` to `main`, and the operator merges it (no auto-merge). Production site (main, GitHub Pages) reflects the last promotion merge; the operator controls promotion cadence (DQ-4 queue item).

DomI skills are declared in `.claude/skills.manifest.json` (write-like-scientist); `skills/sync-from-domi/scripts/link_skills.sh` links them as untracked symlinks.
