# SuperBot — Current State

> **Status:** `living-ledger` — what is true now, on one page. **Not binding: source code and merged PRs win.**
> **Last updated:** 2026-12-29. Everything older: [`current-state-archive.md`](current-state-archive.md).
>
> **▶ Next action:** the one ranked list in [`NEXT-TASKS.md`](NEXT-TASKS.md). No other page sets the order.
>
> **Last reconciliation pass:** PR #2854 (2026-12-29, band-#2850 — [record](../.sessions/2026-12-29-reconcile-2855.md)). Next boundary at PR 2880.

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

Band reconciled to PR #2854 on 2026-12-29. Older notes: [`current-state-archive.md`](current-state-archive.md).

- **Since the #2830 integration** (#2839–#2854, no schema change beyond the quiz-maker migration):
  - **Model retirement** (#2844): text answers moved off the OpenAI models retiring 14 January
    (`gpt-4o-mini`, `gpt-4o`, `gpt-4.1`, `gpt-4.1-mini`). OpenAI defaults, the fallback default and the
    setup advisor are `gpt-6-luna`; a stored or forced retiring model is answered by Luna without
    rewriting the stored value. The held AI drafts still reconcile against this before landing.
  - **Quiz maker for members** (#2843 plan, #2849 step 1): a server's own quizzes, staff-approved,
    restricted to chosen channels, with no member- or AI-supplied code executed (migration 144).
  - **Role forms** (#2854): current role forms stay usable and superseded controls are refused —
    retained listeners are ignored only when the current source, controls and navigation tracker
    all match; wrong-source, public, superseded and missing-control cases are covered. Live retest
    pending; adds to the Q-0291 role-menu build below.
  - **Workflow** (#2839, Q-0292): important PRs get a Codex review before the session card closes;
    each merge appends a live-testing checklist to #2838; `do-not-automerge` stays only as the
    owner's emergency brake.

- **Overnight integration** (one release candidate, #2830, combining #2807–#2829; no schema change;
  excludes the held funding, retirement and AI-SQL drafts). Check the worker, panel and site
  separately before assuming any of this is live — a merge is not a deployment.

  - **Chat and AI**: #2807 defaults AI conversation to 15 seconds without resetting existing servers;
    #2808 keeps chat speakers, replies and image delivery distinct in short-term memory; #2810 gives
    concise introductions and permission-aware activity suggestions; #2811 reviews configuration and
    clarifies XP level-up destinations; #2813 shows effective AI server settings and separates
    personality from reply permissions; #2827 drops stale AI history scans after edits and deletions.
  - **Setup, onboarding and privacy**: #2814 rechecks setup before applying and avoids duplicate
    Welcome messages; #2816 rechecks private member choices, shared wallets and reminder audiences.
  - **Monitoring**: #2815 shows missing worker tasks, late schedules and partial Usage periods privately.
  - **Games recovery and earnings**: #2817 recovers game stakes once and keeps pending reminders and
    giveaway timers; #2819 commits daily and work rewards with cooldowns and progression; #2825
    cancels blackjack tournaments when no hand is delivered; #2829 finishes blackjack rounds after
    failed notices and voids incomplete paid games.
  - **RPG**: #2820 finishes fights with staffs, bows and robes and a re-runnable balance simulator;
    #2821 gives a hero record of deeds, titles and next actions on the Character screen; #2822 makes
    Explore the RPG front door and gives a new hero a first quest; #2823 lets the AI Dungeon Master
    direct the adventure from a story menu; #2826 coordinates RPG equipment, hero records and the
    first quest with real PostgreSQL checks; #2828 binds Dungeon Master requests to the displayed
    scene and preserves saved adventures. Never downgrade a new adventure save to an incompatible
    reader; the storyteller setting disables direction on a compatible worker.

- **Role menus finished across Discord and the website** (first administration task, Q-0291):
  #2795/#2797–#2801 confirmed live chat revision and publication, concurrent-edit refusal, Help
  re-entry after discard and private expiry after a restart; #2802 recorded supervised acceptance
  through the Help return fix; #2803 protects role forms, supports draft revisions and guides
  delegated moderators; #2804 routed coordinated acceptance through existing feature evidence; #2805
  routes explicit edits to an active draft; #2806 lets moderators clear a leftover reaction mode and
  shows only usable roles. Unsaved work does not resume; owner sign-off stays open.

[Known matcher regressions](health/bug-book.md) and [platform verification gaps](audits/platform-2026-12-28.md)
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
