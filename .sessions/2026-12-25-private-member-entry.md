# 2026-12-25 — Private member entry and shared results

> **Status:** `complete`
> **Run type:** owner-directed

- Model: OpenAI GPT-6, Codex on Windows
- Previous-session review: #2628 kept pictures on Back. A live free tie still printed the entire wallet.
- Session idea: check the audience of every rendered result, including images and zero-reward outcomes.

## Evidence and boundaries

In SuperBot Test 2026-12-21, MennoTest420 opened Help, searched for privacy, opened preferences
and found four entries. Leaderboard showed public alongside unset participation. An unrelated panel
refused a press. A fresh free RPS round tied and showed the balance. Existing wallet messages of both
accounts were readable. No real key was used. Source review found the shared myprofile card and the
public self-view exception for hidden XP. Do not reproduce either with sensitive live data.

## Changes and checks

Bind the launcher to its caller and server. Defer privately before loading the card. Route the member's
own public card to the same entry. Keep hidden level, rank and title off shared cards even for self.
Show solo RPS outcomes without a wallet read for a tie. Sanitize recognizable player keys before
Discord listeners, in edit/delete logs and AI history. Preserve moderation processing and the existing
BTD6 prefix cleanup. No migration. Existing posts, external copies and backups are unchanged.

85 focused cases passed including the launcher, guild mismatch, duplicate choices, image fallback,
log redaction and self visibility. Strict architecture and mypy passed. CI covers Linux integration.
Rollback by reverting the code, keeping private launchers in place if possible.

## Context delta

- Needed but not pointed to — the independent command listener and AI history refill.
- Pointed to but unused — no production database access required.
- Discovered by hand — even a tie showed the entire wallet.
- Improved — private opening and result boundaries now have regression tests.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 at submission |
| CI-red rounds | 3 including the session hold, missing usage row and generated references |
| Repo-rule trips | 2 |
| New ideas contributed | 1 |
| Ideas groomed | 0 |
