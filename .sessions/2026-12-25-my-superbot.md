# 2026-12-25 — My SuperBot

> **Status:** `in-progress`
> **Run type:** owner-directed

- Model: OpenAI GPT-6, Codex on Windows
- Previous-session review: #2630 isolates private settings. Members still had to know which feature owned a setting.
- Session idea: never make consent a completion goal. The old opt-in progress bar rewarded sharing.

## Changes and checks

See [member journeys](../docs/operations/member-experience.md). Existing settings and audit tables,
no migration. Default choices preserve all member categories and games. A worker rollback ignores
new choices. Retain the challenge check while anyone depends on the opt-out.

## Context delta

- Needed but not pointed to — Help projection and the distinction between private and shared game panels.
- Pointed to but unused — no need for a credential vault or new table.
- Discovered by hand — public games need a new shared challenge when started in a private menu.
- Improved — regression tests cover two accounts, server isolation, stale choices and failed saves.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | See GitHub for final status |
| CI-red rounds | 0 at submission |
| Repo-rule trips | 0 |
| New ideas contributed | 1 |
| Ideas groomed | 0 |
