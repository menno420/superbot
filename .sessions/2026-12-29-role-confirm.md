# 29 December — Confirm the same role menu

> **Status:** `complete`
> **📊 Model:** gpt-6

## 📤 Run report

- **Did:** Check Discord and dashboard deletion and repost against the actual preview. Previously both actions could replace or delete a newer menu by ID. Share the existing worker reservation with saves.
- **Outcome:** Regression cases cover changed choices, title, post, overlap, cancellation and old dashboard clients. No migration. No live test in this round. Local combined run with #2861–#2863 on an isolated source overlay passed 326 tests with 12 skips. The first run exposed an incomplete fake guild in the cancellation test.
- **Shipped:** Codex review on 70ae6ef5 and 77288b2b found no major issues. Release subject to integration checks.
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** In isolated QA leave Delete open, edit or repost from the other surface, then confirm. Expect a refusal, current preview and intact post. Repeat in reverse. Confirm a fresh delete once.

## Context delta

- **Needed but not pointed to:** Both clients reach the same worker but formerly skipped its edit guard.
- **Pointed to but didn't need:** migrations.
- **Discovered by hand:** The menu ID alone survives repost.
- **Decisions made alone:** Include the post location and ordered options in the comparison.
- **Flagged for maintainer:** Reload older dashboard tabs before trying again.
- **Improvement:** Exercise contention with a suspended post.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 at submission |
| CI-red rounds | initial session gate pending review |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
