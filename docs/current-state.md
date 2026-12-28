# SuperBot — Current State

> **Status:** `living-ledger` — what is true now, on one page. **Not binding: source code and merged PRs win.**
> **Last updated:** 2026-12-28. Everything older: [`current-state-archive.md`](current-state-archive.md).
>
> **▶ Next action:** the one ranked list in [`NEXT-TASKS.md`](NEXT-TASKS.md). No other page sets the order.
>
> **Last reconciliation pass:** PR #2793 (2026-12-28, band-#2790 — [record](../.sessions/2026-12-28-reconcile-2792.md)). Next boundary at PR 2820.

- **The bot is live and actively improved.** Work resumed on 2026-12-16 after a stop since July. See [service watch paths](operations/production-deployment.md). Nothing in this repo is frozen.
- **It is free for everyone** (Q-0190). A new feature is on by default when it stays silent until staff start it,
  otherwise off (Q-0278).
- **What it has and what is used:** 48 features, each with a verdict, in the
  [stock-take of 2026-12-24](audits/stock-take-2026-12-24.md). In 30 days 47 people wrote in its servers;
  18 people ever played a game. Command history begins with #2589.
- **Usage** records commands, routed controls, named jobs and provider attempts for 30 UTC days.
  The platform owner can use `/ai usage` or **Usage** in `!ai`. Members can check `/imagine usage`.
  See [coverage and gaps](operations/usage-meter.md) before comparing periods.
- **The website is online** since 2026-12-22, built from `botsite/` and `dashboard/`.
- **The rebuild (`superbot-next`) is parked.** Improve this repository incrementally. The separate scope question is `OQ-SUPERBOT-SUCCESSOR-SCOPE` in the
  [owner queue](https://github.com/menno420/fleet-manager/blob/main/docs/owner-queue.md).

## Stability baseline

Railway reported success for all three services at `a380946e` (#2747, History repair).
On 27 December #2749 (`7f26d240`) updated the panel and site. The worker build
was skipped. Recheck each service before acting. A deployment alone says nothing
about guild activation or acceptance. [Review evidence](../.sessions/2026-12-27-session-review.md)
separates live journeys from pending checks. Keep using the existing queue.
Open bugs: [`health/bug-book.md`](health/bug-book.md).

## In flight

Look at the open pull requests on GitHub; a list here would be wrong within the hour. Claude and Codex both work
on this repo, so check [claims](owner/claims/README.md) and relevant branch cards too.
An empty directory does not prove a task is free.

## Recently shipped

Band reconciled to PR #2793 on 2026-12-28. Older notes: [`current-state-archive.md`](current-state-archive.md).

- **Role menus across Discord and the website** (the first administration task, Q-0291): #2773 shows
  the real role menu, in one message, at every step; #2778 opens Role Menus in a single
  author-controlled message with private receipts; #2775 builds role menus on the website with the
  menu beside every choice; #2779 guides admins from Help or chat to one editable menu; #2789
  refreshes the signed-in server list from Discord and records role-menu acceptance; #2790 gives
  editors a clear exit and guards against losing unsaved changes; #2791 prevents overlapping edits
  from overwriting one menu; #2793 records the authenticated-dashboard limitation and verified role
  journeys.

- **Named word lists**: #2772 starts a list from a ready-made one; #2774 fixed a ready-made list
  being pickable twice in a row; #2771 recorded what was seen live of the named lists.

- **Forwarded content filters**: #2776 made every protection filter read a forwarded message with
  each server's own choices (BUG-0045 FIXED, one helper `utils/message_text.py`); #2777 extends the
  picture filter to forwarded pictures.

- #2766 punishes one message once even when it is edited during removal (BUG-0044 FIXED).

- **AI/vision**: #2768 staged everyday Haiku 5.5 with bounded tool responses and a tier-aware Usage
  Meter; #2769 keeps screenshot readings out of game fact lookups when pixels are present; #2767
  recovers failed Discord pictures and grounds drawing requests in available images (see
  [image analysis and redraws](operations/ai-image-generation.md#chat-vision-and-redraws)). Verify
  the deployed worker before assuming availability.

Through #2763 and earlier: [`current-state-archive.md`](current-state-archive.md). [Known matcher
regressions](health/bug-book.md) and [platform verification gaps](audits/platform-2026-12-28.md)
remain; deployment and guild activation are verified separately, not by a merge.

16 to 24 December 2026: swear jar, speech styles, giveaways, Bloons import, website, event sign-ups, quiz,
one leaderboard, trivia, duels, adventures, characters, skill trees, one fight engine, image generation,
an AI storyteller, owner monitoring, library updates.
For players: [`bot-changelog.md`](bot-changelog.md). Per session: [`../.sessions/`](../.sessions/README.md).

## Next candidates

Only in [`NEXT-TASKS.md`](NEXT-TASKS.md). Plans that can still be built: [`planning/README.md`](planning/README.md).

## Gates

- Costs money, calls an outside service or writes through the AI: ask the owner first (Q-0048).
- The AI storyteller in adventures is on in every server that has AI on (Q-0279); staff can turn it off. Raising a limit
  is his decision.
- Image moderation stays off at his request.

## Known UX follow-ups

In each feature's page under [`subsystems/`](subsystems/README.md).

## Off-limits

- No Redis or other outside store (ADR-001). Transient games may be lost (ADR-002). Interrupted quizzes cancel. Stored adventures can resume. See [recovery](subsystems/games.md#december-recovery-check).
- No paywalls, premium tiers or pay-to-win, ever (Q-0190).
- Do not reopen the rejected ideas in
  [`planning/superbot-ideas-lab-2026-06-05.md`](planning/superbot-ideas-lab-2026-06-05.md) §6.

## Where to read next

[`AGENT_ORIENTATION.md`](AGENT_ORIENTATION.md) has the reading route per kind of task.
