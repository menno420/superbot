# 2026-12-29 — Counted role menus

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to** — the delayed public refresh edits its original message directly.
- **Pointed to but didn't need** — schema changes.
- **Discovered by hand** — the live member handler checked the post but its trailing counter did not. Individually valid roster fields could exceed the aggregate embed limit.
- **Decisions made alone** — reserve space for all headings and share the remaining text budget across roles. Preserve totals and report omitted holders.
- **Flagged for maintainer** — a post already sent to Discord for editing can still race a move. No cross-service transaction is claimed.
- **Improvement** — change the target during an awaited options read in tests.
- **💡 Session idea** — a short private “includes everyone holding this role” caption can distinguish the roster from click history.
- **⟲ Previous-session review** — #2854 exercised old posts in the member path. Extend the repost checklist to verify pending cosmetic edits too.

## 📤 Run report

- **Did:** Check guild, channel, message and visibility after fetching options. Bound the complete roster. **Outcome:** submitted for coordinated integration.
- **Shipped:** #2862. GitHub connector only, branch discovery limited to returned matches. No live changes. CI owns automated results.
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** Coordinator verifies final checks and rollout. On a counted QA menu, pick then repost during the refresh delay. Check that the old post receives no new counts and the current roster arrives privately.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | Session gate held during implementation |
| Repo-rule trips | 0 |
| New ideas contributed | 1 |
| Ideas groomed | 0 |
