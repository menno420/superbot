# 2026-12-30 — QA31 role expiry recovery

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** discord.py resolves Member.roles against the guild cache even after a REST fetch.
- **Pointed to but didn't need:** No migration or backfill for cache recovery.
- **Discovered by hand:** Missing role entries discarded the timer without confirmation.
- **Decisions made alone:** Share one lazy role list per sweep. Retain timers when confirmation fails.
- **Flagged for maintainer:** Independent grant ownership remains open.
- **🛠 Friction → guard:** Exercise role loss during a member fetch as well as a cold cache.

## 📤 Run report

- **Did:** Reproduced five isolated failures and verified five passes on Python 3.10 with mocked I/O. Codex clear at 54559254d6. **Outcome:** partial
- **Shipped:** #2918 prepared. No release at review.
- **Run type:** manual
- **⚑ Owner decisions needed:** Supervised worker release after final CI and preflight
- **⚑ Owner manual steps:** None for repository tests
- **↪ Next:** Verify a disposable timer with denied removal and restored access. Record live evidence on #2838. No READY.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 1 |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
