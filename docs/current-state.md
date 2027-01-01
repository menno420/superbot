# SuperBot — Current State

> **Status:** `living-ledger` — what is true now, on one page. **Not binding: source code and merged PRs win.**
> **Last updated:** 2027-01-01. Everything older: [`current-state-archive.md`](current-state-archive.md).
>
> **▶ Next action:** the one ranked list in [`NEXT-TASKS.md`](NEXT-TASKS.md). No other page sets the order.
>
> **Last reconciliation pass:** PR #3001 (2027-01-01, band-#3000 — [record](../.sessions/2027-01-01-reconcile-3002.md)). Next boundary at PR 3030.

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
was skipped. On 30 December the role, Help, economy and RPS work was deployed under
**supervised acceptance** across the band-#2910 and band-#2940 passes (owner evidence on
[#2838](https://github.com/menno420/superbot/issues/2838)). The **QA34 supervised close**
(30 December, main `a0f6596c`) records the current serving revisions: worker `f6f5a9e5`
(#2935), dashboard `1f1c3983` (#2936), site unchanged `8364643a`. The later test- and
evidence-only merges **#2937, #2938, #2941 and the whole QA35 band (#2945–#2989) did not
deploy** — all three services stayed SKIPPED and `f44b6a2f` stays active. This is a deployment with supervised acceptance,
**not** READY certification — **roles remain PARTIAL** (role ownership stays blocked; grant
ownership conversion is future-pilot-only, after a migration and writer approval), and
Work XP role synchronization, first-time owner/delegated journeys, interrupted publication,
audit delivery, mobile, grant recovery and payout reliability stay open; cross-worker repost
protection is still experimental. Both Discord deliveries can still fail. No READY request.
Preserve incomplete grant ownership and the open acceptance items.
Recheck each service before acting. A deployment alone says nothing
about guild activation or acceptance. [Review evidence](../.sessions/2026-12-27-session-review.md)
separates live journeys from pending checks. Keep using the existing queue.
Open bugs: [`health/bug-book.md`](health/bug-book.md).

## In flight

Look at the open pull requests on GitHub; a list here would be wrong within the hour. Claude and Codex both work
on this repo, so check [claims](owner/claims/README.md) and relevant branch cards too.
An empty directory does not prove a task is free.

## Recently shipped

Band reconciled to PR #3001 on 2027-01-01. Older notes: [`current-state-archive.md`](current-state-archive.md).

- **Ideas for the next brainstorm:** [adventures, typed moves first](ideas/adventure-brainstorm-2027-01-01.md). Nothing in it is approved.
- **Adventure modes per channel and AI limits** (#3013, Q-0295, 1 January): `/adventuremode` also chooses for one channel, and lets the
  owner of the bot change how many AI stories and texts a server gets. Migration 145.
- **Adventure modes** (#3012, 1 January, Q-0294): admins choose with `/adventuremode` how rough AI stories (Gentle, Standard,
  Mature, Open) and pictures (Gentle, Standard, Bold) may get. Standard is the default and unchanged. Migration 144 adds
  `adventure_turns.told_mode`; the role stack (#3000) also has a 144 and needs another number.
- **Role checks after an expiry, dependencies** (#3009, 1 January): #2884 with #2783, #2785, #2786, #2787, #2788 and #2886.
  #3000 is not released: it stops removing the previous time tier, which is the default setting
  ([why](../.sessions/2027-01-01-release-remaining.md)).
- **Release of the held work** (#3008, 1 January): #2967, #2969, #2975, #2976, #2977, #2979, #2981, #2727, #2729 and
  #3007 in one worker restart. Coins and their audit row commit together, a bet is checked and settled in one step,
  failed matches refund, open panels re-check permissions, purges and XP gifts reach the staff log, and adventures
  have a private journal. No migration. The role stack (#3000, migration 144) is not in it.

- **Since the #2989 reconciliation** (#3001 only; the previous reconcile's own docs PR #2995
  also merged in this band): a single player-facing Adventure change, **live since 1 January**
  (Railway built the worker at `f2918e1e`, then at `32d9a6f9` for #3004, 16:49 UTC). No schema, migration or model change (additive event metadata only; old rolls
  keep their aggregate bonuses). The large QA37→QA44 verification/`verify/*` stack (#2960–#3000)
  and the AI-retirement drafts all stay **open, owner-held** — not part of this merged band.
  - **Adventure on small screens** (#3001): separates the adventure ending from its last skill
    check and shows who rolled, the target, and skill/teamwork/item bonuses; shows the other votes
    and explains ties; counts covered tasks, distinguishes combat from votes, and describes ready
    abilities, automatic defence and enemy-HP transitions; accounts for Second Chance in previews
    (including solo tasks with two dice). Roller selection, dice, combat, progression and saved-game
    version are unchanged. Narrow-width wrapping is an approximation; live mobile acceptance stays open.

- **Since the #2941 reconciliation** (#2945 + #2947 + #2953 + #2957–#2959 + #2989; no schema,
  migration or model change — a lone test fixture `.sql` only): the QA34→QA35 supervised
  role-menu and independent-grant (Q-0293) hardening continues, all **test- and evidence-only
  on disposable PostgreSQL — no production writer, conversion, deployment or READY claim**
  (serving revisions unchanged from the QA34 close; worker `f6f5a9e5`). Owner evidence on #2838.
  - **Role-menu and grant safety** (Q-0293): #2945 rehearses role creation before a new menu has
    a message or menu ID; #2953 preserves refused intake IDs in the disposable grant ledger and
    refuses an invalid expiry becoming an early release or an unknown revocation becoming a menu
    grant; #2959 rehearses role-writer evidence, delayed expiry and ambiguous settlement across
    nine producer categories, keeping sealed moderation state and requiring an independent clock
    with exact timer expiry. #2947 is a CI/review-only integration rehearsal combining the
    supervised worker candidates after QA34 (held; no release authorization).
  - **QA35 membership and evidence**: #2957 requires a verified membership instant for buttons,
    dropdowns and raw reactions and an exact join time before a temporary role, and reports
    registered provider names privately in Runtime reports; #2958 records the QA35 supervised
    game and progression evidence (mocked boundaries, not live acceptance).
  - **Image sizing**: #2989 checks image-request dimensions without counting multipart
    delimiters (a `/imagine` size-parse fix).

- **Since the #2913 reconciliation** (#2915 + #2917–#2938 + #2941; no schema, migration or model
  change): the QA32→QA34 supervised role-menu and grant safety hardening that continues the Q-0291
  role-menu build and the new independent-grant contract (Q-0293, [plan](planning/role-grants-2026-12-30.md)),
  plus RPS match isolation and economy receipt/XP fixes. **Deployed under supervised acceptance to the
  QA34 close** (30 December, main `a0f6596c`; owner evidence on #2838): serving worker `f6f5a9e5`
  (#2935), dashboard `1f1c3983` (#2936), site unchanged. **#2937/#2938/#2941 are test- and
  evidence-only and did not deploy** (all three services SKIPPED). This is **not** READY certification —
  roles remain PARTIAL and the acceptance items in the Stability baseline above stay open.
  - **Role-menu and repost safety**: #2917 offers a dashboard retry when the gateway has not yet found
    the server; #2918 keeps temporary role-expiry records when the Discord role cache is incomplete;
    #2920 matches delegated role-menu shortcut access to the Role Hub; #2929 guards interrupted reposts
    and overdue timers after a rejoin; #2931 rehearses legacy timer upgrade and recovery on disposable
    PostgreSQL; #2932 protects staff role changes and stale renewals and warns on incomplete repost
    cleanup; #2933 keeps mixed role outcomes under review after a target disappears; #2936 checks for the
    original role menu before recommending a dashboard repost; #2938 rehearses a shared repost reservation
    after worker loss (cross-worker protection stays experimental).
  - **Independent grants** (Q-0293): #2921 exercises independent grant decisions, #2924 renewal during
    expiry, #2927 binds a grant to one member and a fixed set of roles, #2934 records supervised expiry
    and grant-recovery evidence, #2937 requires atomic grant completion with a transaction and member
    export, #2941 rehearses generation-bound grants and single-use publication permits — all on disposable
    PostgreSQL, internal JSONB snapshots only, no production export or ownership conversion.
  - **RPS and economy**: #2915 orders RPS pending saves and cleanup before result delivery; #2919 stops
    overlapping RPS matches from erasing another match in the same channel; #2923 clears interrupted
    zero-stake RPS launches before readmission; #2925 exercises the skipped double-press suite; #2926 keeps
    a prefix rank card in sync with its own chat XP award; #2935 recovers private Work receipts after an
    unconfirmed paid-panel edit (Work XP role synchronization stays open). #2928 records QA33 acceptance
    results and remaining live checks.

- **Since the #2883 reconciliation** (#2892 + #2902 + #2903 + #2913; no schema, migration or model
  change): the QA30→QA31 supervised role-menu safety hardening that continues the Q-0291 role-menu
  build, plus Help routing and Blackjack click-time rechecks. **#2913 has since been deployed under
  supervised acceptance** (worker/panel `7109bcf4`; owner evidence on #2838) but is **not
  READY-certified** — role ownership stays blocked and acceptance items remain open (see the
  Stability baseline above); #2892/#2902/#2903 carry no separate live acceptance beyond that
  supervised release.
  - **Combined role identity and recovery** (#2892, folding #2888–#2901): ambiguous written grants,
    reaction bindings and role-deletion previews are refused; live role labels and duplicate picker
    choices resolve by ID, including uncounted posts; individual staff confirmations are re-checked
    against names and exact permission bits on Discord and the authenticated dashboard (removed choices
    drop out of the approval list; old dashboard tabs must reload); unsaved editor steps explain
    recovery and preserve Dutch/English draft options; time and XP rules stay tied to their saved role
    identity and refuse collisions, stale removals and ambiguous legacy writes (a zero-day rule and XP
    cannot share a storage row); observed staff-permission gains warn via an admin-only audit route with
    private diagnostics and no historical inference or public fallback; reposting an unlinked or moved
    menu requires fresh review through Copy; a reconnect invalidates stale editor state; registration is
    serialized per server in the worker. Owner directs keeping published choices active and selected
    **independent grants** (Q-0293).
  - **Standalone role fixes** (#2902 recheck role permissions and XP choices before saving; #2903 show
    role IDs for indistinguishable choices across picker pages).
  - **QA31 candidate** (#2913, folding #2904–#2912): missing-moderator placeholder warning; duplicate
    IDs, stale unlink and published staff-warning removal; role-menu dashboard shows staff permissions
    for existing choices; changed reaction bindings are preserved when a role link is removed;
    introductory Help routes to the guide while compound inventory requests are preserved; Dutch combined
    Help and English guide discovery; Blackjack admin access and Double Down eligibility are re-checked
    at click time (no payout-recovery or inter-worker fencing claim); independent grant receipts verified
    on disposable PostgreSQL before migration.

- **Since the #2854 reconciliation** (#2858 + the #2875 supervised release candidate; no schema change):
  - **AI model tiers** (#2858): models are chosen by three tiers — Quick (`gpt-6-luna` /
    `claude-haiku-5-5`), Smart (`gpt-6.2-sol` / `claude-sonnet-5-6`), Safety (`gpt-6-luna`, the two
    picture checks). New `AI_ROUTING_QUICK` / `AI_ROUTING_SMART` move a tier; existing
    `AI_ROUTING_<TASK>` vars still work (production chat and BTD6 stay on Claude). A variable or
    stored choice naming a retired model is answered by the tier's model without rewriting the
    stored value; `SETUP_ADVISOR_OPENAI_MODEL` removed (nothing used it). Live checks of each tier
    pending; no real call to the four models verified.
  - **QA29/QA30 supervised release candidate** (#2875, folding #2867–#2874, #2876–#2883):
    Help recognises audience/choice/role topics with template-retry and permission-loss previews;
    Discord and dashboard Save re-check the opened post revision; counted posts refresh across
    channels and gateway changes and share one reservation; public Help sends Balance/Work refusals
    privately and rank cards re-check visibility; role identity and promotions are protected and
    standalone XP is serialized; private Economy panels stay off shared posts; demo channels get
    their guild for the role-menu permission check (#2880); one game level crossing is counted when
    two games finish together (#2881); earned roles, economy logs and interrupted game turns are
    preserved across timeouts and reconnects (#2882); combined AI size, payout and binding checks
    restored (#2883). **Merged despite the candidate's release-hold language — the worker, panel
    and site are unchanged (ef504f50 / e82b7192); no live acceptance is claimed.** Append the
    per-PR live-test checklists to #2838 before any release clearance.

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
