# SuperBot — Current State

> **Status:** `living-ledger` — what is true now, on one page. **Not binding: source code and merged PRs win.**
> **Last updated:** 2026-12-26. Everything older: [`current-state-archive.md`](current-state-archive.md).
>
> **▶ Next action:** the one ranked list in [`NEXT-TASKS.md`](NEXT-TASKS.md). No other page sets the order.
>
> **Last reconciliation pass:** PR #2393 (2026-08-10, band-#2370 — record in
> [`.sessions/2026-08-10-reconcile.md`](../.sessions/2026-08-10-reconcile.md)). The routine has not run since.

- **The bot is live and actively improved.** Work resumed on 2026-12-16 after a stop since July. A merge that
  changes `disbot/` restarts it within minutes. Nothing in this repo is frozen.
- **It is free for everyone** (Q-0190). A new feature is on by default when it stays silent until staff start it,
  otherwise off (Q-0278).
- **What it has and what is used:** 48 features, each with a verdict, in the
  [stock-take of 2026-12-24](audits/stock-take-2026-12-24.md). In 30 days 47 people wrote in its servers;
  18 people ever played a game. Command history begins with #2589.
- **Usage** records commands, routed controls, named jobs and provider attempts for 30 UTC days.
  Owners can use `/ai usage` or **Usage** in `!ai`. Members can check `/imagine usage`.
  See [coverage and gaps](operations/usage-meter.md) before comparing periods.
- **The website is online** since 2026-12-22, built from `botsite/` and `dashboard/`.
- **The rebuild (`superbot-next`) is parked.** A successor waits on `OQ-SUPERBOT-SUCCESSOR-SCOPE` in the
  [owner queue](https://github.com/menno420/fleet-manager/blob/main/docs/owner-queue.md).

## Stability baseline

The [26 December review](audits/platform-2026-12-26.md) checked worker and panel at b5004989. The demo and deployed panel are distinct from signed-in management. OAuth and the panel control token were absent from the production panel's variable names. The scheduled-post clock defaults off and its flag was absent. The worker's separate jobs have their own gates.

[Showcase](audits/showcase-2026-12-26.md) included a fresh server, joiner, private tickets, events, fishing recovery and a solo adventure. Keep that QA server and seven draft actions intact. Real groups of three or more, returning communities, live enforcement and signed-in settings parity still need proof. Do not send unreviewed server structure to external setup advice.

Open bugs: [`health/bug-book.md`](health/bug-book.md).

## In flight

Look at the open pull requests on GitHub; a list here would be wrong within the hour. Claude and Codex both work
on this repo, so check [`owner/claims/`](owner/claims/README.md) too.

## Recently shipped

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

- No Redis or other outside store (ADR-001). Games other than quiz and adventures may be lost at a restart (ADR-002).
- No paywalls, premium tiers or pay-to-win, ever (Q-0190).
- Do not reopen the rejected ideas in
  [`planning/superbot-ideas-lab-2026-06-05.md`](planning/superbot-ideas-lab-2026-06-05.md) §6.

## Where to read next

[`AGENT_ORIENTATION.md`](AGENT_ORIENTATION.md) has the reading route per kind of task.
