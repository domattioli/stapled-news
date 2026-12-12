# AGENTS.md — stapled-news

`lite`-profile DomI consumer: no `.domi-pin`, no sync-contract obligation. This is not a full consumer, so do not read DomI-wide rules as inherited pin duties. Profile detail: `docs/governance.md`.

Statistical inference (STAPLE, Dawid-Skene EM) over multi-outlet US political headlines, exported as static sites. Repo purpose, CI, corpus store and freshness, known issues: `docs/operations.md`.

## Conventions

- Issue and PR comments by Claude sessions end with the `[model: …, repo: …, session: …]` footer.
- Labels follow DomI's canonical `.github/labels.yml`; repo-local labels are allowed but documented in `docs/governance.md`.
- The corpus fetch only works from an Actions runner, not from a Claude Code sandbox (`docs/operations.md`).
- Do not add a CLAUDE.md.
