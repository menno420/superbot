# SuperBot — Current State

> **Status:** `living-ledger` — what is true now, on one page. **Not binding: source code and merged PRs win.**
> **Last updated:** 2026-12-28. Everything older: [`current-state-archive.md`](current-state-archive.md).
>
> **▶ Next action:** the one ranked list in [`NEXT-TASKS.md`](NEXT-TASKS.md). No other page sets the order.
>
> **Last reconciliation pass:** PR #2763 (2026-12-28, band-#2760 — [record](../.sessions/2026-12-28-reconcile-2764.md)). Next boundary at PR 2790.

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

- #2763 added named word lists with their own channels and action (migrations 141–142), with
  guarded undo, as the owner decided.

- #2762 repaired the word matcher: invisible-only messages, disguised stars and spaced-out words
  behind other text now match (BUG-0040–0042 FIXED, root). See [bug-book](health/bug-book.md).

- #2761 guards History restores against intervening saves. Filters now opens History for Undo.
  See [the dashboard guide](../dashboard/README.md#the-history-page) for the AI place exception and acceptance limits.

- Docs housekeeping (no bot behavior changed): #2757 recorded the catch-up through #2756 and
  aligned contributor routes; #2758 captured the #2755 four-PR reconciliation collision as a
  guard idea (Q-0089); #2759 recorded the out-of-order #2753 (speechlock) merge in the ledger.

- #2752 restored shared navigation and rebuilt context packs. #2754 consolidated the queue,
  archived earlier owner decisions and recorded four open bugs. #2756 corrected five idea badges
  and refreshed the generated feeds. No bot behavior changed.
- #2753 renamed uwulock to **speechlock** (four styles; `!uwulock` stays an alias, stored names
  unchanged) and made failed-picture errors name the failing step. Merged out of number order
  (after #2756), so recorded here.

Through #2751 on main. [Platform review](audits/platform-2026-12-28.md) covers verification gaps.
#2750 shared word matching and reposts, #2751 Pig Latin. [Known matcher regressions](health/bug-book.md)
remain. Deployment and guild activation were not checked in this review.

28 December, #2767. [Image analysis and redraws](operations/ai-image-generation.md#chat-vision-and-redraws)
use scoped Discord references, explicit avatar consent and the existing Quick and Quality paths.
Verify the deployed worker and [acceptance evidence](https://github.com/menno420/superbot/pull/2767)
before assuming availability. Preserve the vision gates when integrating the held AI candidate.

27 December: setup consent and recovery, role renewal, fishing guidance, channel
filter rules, staff logs, private and public game panel navigation and administrator History with undo.
The [AI operator guide](operations/ai-operator-handoff.md) distinguishes experiments
from the deployed routes. Check migration numbers before integrating new work.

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
