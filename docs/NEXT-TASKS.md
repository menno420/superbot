# SuperBot — next tasks

> **Status:** `living-ledger` — the only work order, reviewed 2 January 2027 against #3030 (band-#3030 reconciliation); the order below stands. The QA34→QA35 band (#2945–#2989) is verification and evidence for the role-menu build and the Q-0293 [role-grants plan](planning/role-grants-2026-12-30.md) already queued, not new scope. Backlog depth is well over the 30-PR cadence (nine-row queue + the 14-Jan model-retirement deadline + the planning docs), so no thin-backlog flag.
> [Current state](current-state.md) records delivery. [Roadmap](roadmap.md) explains scope and dependencies.
> Check [claims](owner/claims/README.md), open PRs and main before taking the highest available task.

## Immediate order

**First administration task (28 December, Q-0291).** The [role-menu](planning/feature-completion/units/role.md)
**build shipped** (#2773 preview in every step · #2778 one author-controlled message · #2775 website menus
beside each choice · #2779 Help/chat guidance · #2789 server-list refresh and acceptance · #2790 editor exit and
unsaved-change guard · #2791 overlapping edits no longer overwrite one menu · #2793 authenticated-dashboard
limitation and verified role journeys recorded). Owner sign-in and the two-way Discord and mobile
dashboard edit passed on the same message, including stale saves in both directions. Live chat revision and publication, concurrent edit refusal, Help re-entry after discard,
and private expiry after a restart passed (#2795, #2797–#2801). Unsaved work does not resume.
Title and dropdown follow-ups passed on #2805. The orphaned mode reset passed on #2806.
After revocation, New message, unlink and mode changes were privately refused in live QA.
Pick recent and By ID also refused revoked access. External deletion and repost passed on #2854.
Keep first-use, rapid navigation on stale clients and owner sign-off open. Use the resulting journey as the reference for the
[website plan](planning/website-stages-ai-help-plan-2026-12-26.md).
Keep urgent reliability fixes and model retirement moving independently.

**Overnight integration shipped (29 December, #2830).** Chat/AI (#2807, #2808, #2810, #2811, #2813, #2827), setup and
privacy (#2814, #2816), monitoring (#2815), game recovery and earnings (#2817, #2819, #2825, #2829)
and RPG (#2820–#2823, #2826, #2828) shipped together without a schema change.
Worker, panel and site were verified at 32328d49. See [live checks and remaining cases](../.sessions/2026-12-29-coordinator.md).
No whole feature has been certified READY. Do not downgrade a new adventure save to an incompatible reader; the
storyteller setting disables Dungeon Master direction on a compatible worker. The held funding,
retirement and AI-SQL drafts (open PRs #2809/#2812/#2818/#2770/#2760/#2740/#2733–#2735) stay separate.

Keep the five communities working. Fix confirmed defects first. Combine supervised testing with fixes
and [test through SuperBot first](operations/member-experience.md#test-through-superbot-first).
Only use an authorized test server and accounts. A release needs its own authority.

| Order | Work | Evidence to bring back |
|---|---|---|
| 1 | Word matching **repaired** (#2762, BUG-0040–0042 FIXED) and named lists extended (#2771/#2772/#2774). Remaining is evidence, not building. | Compare empty views, normalized stems and embedded words across live moderation, cleanup and jar counts. Retain the long-list speed check. |
| 2 | Finish the [filter checks](planning/filters-per-channel-and-reply-packs-2026-12-27.md) and [History](planning/website-stages-ai-help-plan-2026-12-26.md#the-order-he-chose-on-27-december) safety work. | Staff defaults, foreign-server actor log and signed-in mobile view. Verify #2761 in isolated QA with two editors after deployment. Keep AI place Undo off until its policy writer supports the same transaction check. Verify an old row after migration 140, revoked access, and one uncoached undo. Leave external image review off. |
| 3 | Continue [message rules](planning/message-rules-words-and-styles-2026-12-27.md) from the first unclaimed, approved step. | Steps 1–2 and named lists (#2771/#2772/#2774) are built. Test Pig Latin with protected text and a denied repost. Presets, AI drafts and translation remain proposals. Approval for steps 1–2 alone does not authorize later steps. |
| 4 | Follow Q-0289 for the website. Start with roles and channels, then scheduled posts, then copying settings. | [Design and order](planning/website-stages-ai-help-plan-2026-12-26.md). Compare an ordinary choice and advanced detail with Discord. No broader scope on either surface. |
| 5 | Verify [new and returning setup](planning/test-round-plan-2026-12-24.md) including Welcome draft [#2729](https://github.com/menno420/superbot/pull/2729) under its release hold. | Compare pending, saved and active values, real join, missing permissions, partial save and restart. Preserve existing channels, disabled choices and committed rows. |
| 6 | Retest [discovery](audits/discovery-2026-12-26.md) and [member privacy](operations/member-experience.md). | Search with Manage Roles alone (#2675), revoke it on an old panel. Compare public prefix and private slash Back actions (#2743/#2746), cross-account denial, wallet, inventory, invitations, notification privacy and OAK recovery. Check private report delivery before changing overwrites. |
| 7 | Extend [Awareness](planning/superbot-awareness-2026-12-26.md) only from verified command guidance and safe links into setup. | Reduced permissions, hidden channels, audience, fresh consent and revocation. Show only previewed public structure and selected names. Keep a complete manual route. |
| 8 | Verify [usage and diagnostics](operations/usage-meter.md) against actual outcomes. | Compare 25–31 December once seven UTC days are complete. Include direct panels, job retries and provider attempts. Use a real outage record if available. Do not induce one. |
| 9 | Exercise three-player quiz, poker and adventure, then [character entry](subsystems/new-member-start.md) on the future [showcase](planning/superbot-server-plan-2026-12-25.md). | Check elimination, side pots, interrupted play, one reward and returning membership before quests, new equipment or opening the server. |

**Deadline alongside this queue (14 January, model retirement).** Text answers moved off the retiring OpenAI
models: defaults are `gpt-6-luna`, and a stored or configured retiring model is answered by it. Still open:
live checks of Luna (chat, a tool question, setup suggestions, a portrait and a fantasy fight). Both picture
questions moved to Luna after their measurement. The held drafts (#2740, #2733–#2735, #2812, #2834, #2836) stay
held; reconcile them with this change before any of them lands. No paid trials, sharing change or vendor switch follows from this.

**Why rows 3 and 4 are separate.** Q-0290 requested investigation. Placing further list work before roles
is an inference. If approval or ownership is unclear, advance the next available task. Q-0289 places
reply packs after History and leaves their position relative to roles open.

**Texts:** what a command does is written once, in `disbot/data/json/command_texts.json`. `!help`, the `/` menu
and the website all read it. A new command gets a line there; then run `scripts/export_dashboard_data.py`.

## Waiting on the owner

In the estate's [owner queue](https://github.com/menno420/fleet-manager/blob/main/docs/owner-queue.md):

- `OQ-SUPERBOT-LIVE-PICKS`: small choices about the live bot. Each has a default already in effect.
- `OQ-SUPERBOT-SUCCESSOR-SCOPE`: is a *successor* for one server or for many? His answer above is about the live
  bot. Nothing on this list waits for it.

## Not on the list, on purpose

- Moving servers over from other bots, a public listing, server against server: not needed for 10 to 20 servers.
- Leaderboard step 2 (Bloons numbers): off the list on 2026-12-25 for the Channels page; saved as
  [an idea](ideas/leaderboard-bloons-step-2-2026-12-25.md).
- Image moderation: off at the owner's request. More Project Moon: two people used it.
- The plans under "Parked" in [`planning/README.md`](planning/README.md).

The list of July: [`archive/next-tasks-2026-07-17.md`](archive/next-tasks-2026-07-17.md).
