# SuperBot community direction and implementation review

> **Status:** `plan` · 27 December 2026 · Owner direction recorded. Review before implementation.

**The test for every change** is whether an unfamiliar person can find it, understand what will happen and enjoy using it without someone explaining the bot. A private group of friends should be able to keep SuperBot quiet and small. A community with dozens of channels should be able to run a persistent fantasy world using the same bot.

**Owner direction** below paraphrases Menno's answers. **Proposals** are examples and engineering recommendations from the discussion, open to revision. **Questions** need evidence or an owner decision. This document grants no rollout, data collection, migration or provider permission. [NEXT-TASKS](../NEXT-TASKS.md) alone ranks work. Start with the five existing communities, including older installations, and follow [test through SuperBot first](../operations/member-experience.md#test-through-superbot-first).

**28 December follow-up at `63179d87`.** The table and prompt below preserve the original review.
#2644, #2711, #2712, #2717 and #2720 merged. #2713 closed without merging. Use the
[plan index](README.md) to find implementation and acceptance gaps. In particular, keep
[role-based entry](../subsystems/new-member-start.md) separate from Welcome delivery.
A working local character does not establish permission to share progress across servers.

## What changed before this review

Snapshot of [main at 3f5e5c03](https://github.com/menno420/superbot/tree/3f5e5c035ffc383c5d22141b1aefa9f0d31a208e). Recheck every row. Merged code, enabled configuration and an observed working user journey are three different claims.

| Evidence | Implication |
|---|---|
| Merged [#2715](https://github.com/menno420/superbot/pull/2715) and [#2716](https://github.com/menno420/superbot/pull/2716) | Trace setup preview, local name suggestions, read-only review and plain-language panels before extending advice. |
| Merged [#2718](https://github.com/menno420/superbot/pull/2718) and [#2719](https://github.com/menno420/superbot/pull/2719) | The [feature cards](../../disbot/data/json/feature_cards.json) supply shared names, search words and stages. A stage alone does not enable a feature. [The changelog](../bot-changelog.md) supplies released news for Discord and the site. Reuse these sources. |
| Claude [#2720](https://github.com/menno420/superbot/pull/2720), open | Control panel login, cookie handling and documentation. Claude reports a Railway change. Verify the signed-in journey separately before calling it available. |
| Claude [#2644](https://github.com/menno420/superbot/pull/2644), open | Begin your adventure → character choice → Adventurer role → channel access, with preview and undo. Preserve this parallel work and the ordinary welcome path. |
| [#2711](https://github.com/menno420/superbot/pull/2711) and [#2712](https://github.com/menno420/superbot/pull/2712), open | Exact action access and safe fishing destinations. Check their base relationship and stale permissions before reusing guidance. |
| [#2713](https://github.com/menno420/superbot/pull/2713), open | Read its [audit](https://github.com/menno420/superbot/blob/codex/strategy-review-26/docs/audits/platform-2026-12-26.md) and proposed ranking as review material. Reconcile against newer work. |
| [#2717](https://github.com/menno420/superbot/pull/2717), open | [CI on b6c11292](https://github.com/menno420/superbot/actions/runs/52000125372) passed 18,292 tests and 65 PostgreSQL checks separately. The branch discards descriptions, gates one attempt on current consent and selected public names, and keeps deterministic advice. No live verification. Earlier main accepted cleaned descriptions. Verify the actual deployed boundary before relying on it. |

GitHub reported #2711, #2713 and #2717 non-mergeable at orientation. Inspect actual conflicts and branch dependencies again. Preserve Claude's newer sources when regenerating catalogues. Never infer deployment from an approved idea or a passing branch.

## 1. Management, discovery and configuration

**Owner direction.** AI should be convenient without becoming mandatory or privileged. Keep commands and button menus easy. The dashboard should support complete bot and server management as far as Discord allows. Start with common choices and offer details. Keep playing games and private member choices convenient within Discord.

**Proposal.** Compare outcomes for an owner, a delegated moderator and a member. For each task record discovery, current value and origin, defaults, required actor and bot permissions, available channels, preview, confirm, actual effect, verification and recovery. Flag actions that truly require Discord itself. Explain the missing permission, affected feature and smallest fix. Preserve reduced-permission use.

Trace existing feature cards, registered actions, subsystem schemas, settings resolution, channel slots, role rules, permission checks, setup operations, drafts and audit services. Reuse their owners. A display label cannot authorize a change. Each interface should reach the same server-side validation and execution. If a capability is missing, extend the smallest existing contract. Avoid a new master registry until a specific gap is proven.

**Example.** Start a welcome configuration on a phone, choose **Continue on dashboard**, authenticate, compare designs, save the same draft and finish in Discord. Check guild, actor, current access, expiry and draft revision on each handoff. Keep secrets and draft contents out of URLs. If another admin edited it, show the difference and require review. Reject stale actions without losing unrelated work.

## 2. Adaptive setup and ongoing recommendations

**Owner direction.** At installation or setup, ask a few short questions with prefilled choices and a custom answer. Remember useful information about the server and owner. Adapt questions, recommendations and feature availability to the community. AI should ask for missing context and suggest turning off irrelevant cogs.

**Proposed interview.** Allow multiple selections, skip, edit and reset. Explain why each answer matters. Stop once there is enough information for a useful recommendation.

| Prompt | Example answers | How it helps |
|---|---|---|
| What is this community for? | Friends, gaming, roleplay, social, creative, learning, professional, mixed, custom | Pick a starting layout, tone and suitable activities. |
| What should SuperBot help with? | Management, safety, events, engagement, games, progression, AI, custom | Prepare relevant groups of changes and hide irrelevant onboarding steps. |
| How involved should it be? | Only on request, occasional suggestions, proactive advice, approved routines | Set recommendation frequency and quiet hours. Permission to suggest never grants permission to execute. |
| How should it feel? | Relaxed, competitive, adventurous, organized, playful, custom | Offer theme and communication examples. Ask about experience or detail level only when useful. |

Separate shared guild goals, individual administrators' presentation preferences, observed usage, actual settings, pending recommendations and snoozed or dismissed suggestions. Define who may read and edit each, what survives an ownership transfer, and what is removed when a bot leaves. A new owner should be able to revisit old answers. Never overwrite an existing setup just because an answer changed.

A small group might prefer lightweight moderation, games and rare events. A large community might want delegated staff, logging and structured onboarding. Offer packages for essential management, moderation, engagement, adventures, competitive gaming, creative tools or events. Show dependencies, required permissions and consequences. Distinguish visible, hidden from navigation, paused, disabled with data preserved and explicitly removed. Check scheduled work, roles, data and recovery before changing a feature. Low activity alone is weak evidence, especially for safety, seasonal or emergency features.

**Example.** Frequent fishing and mining with no adventures might prompt an introduction. Offer **Show recommendation**, **Later** and **Don't suggest again**. Explain the evidence and respect a quiet server. Let owners preview each goal's before/after differences, deselect rows, see dependency effects and confirm each group. Recheck access and revision at execution. The authorized person retains control.

### AI knowledge and privacy

Follow [Awareness](superbot-awareness-2026-12-26.md), [AI configuration ownership](../ai-config-ownership.md) and the [website and AI plan](website-stages-ai-help-plan-2026-12-26.md). Build from local knowledge of registered features, permissions, effective settings, bindings and health. Explain actions, diagnose problems, recommend, then prepare. No new AI write path.

Custom answers are a requested input, **not consent to export free text**. Proposed default is structured local goals. If local interpretation is uncertain, ask the person to choose or correct the goal. Decide whether custom text needs retention at all. Preserve local usefulness with AI off. External advice must require a current preview, explicit selected public names and fresh authorization. Keep private resources, raw text, topics, role names and full snapshots out of prompts, retries, logs and telemetry. A new data category needs a separate decision. Unknown or dropped answers must be identified.

Test English and Dutch requests for finding a fishing channel, missing access, configuring moderation, private staff channels, personal XP announcements, broken welcomes and general improvements. Compare correctness, privacy, completion, latency and cost with deterministic advice. Use synthetic fixtures and fake transports first.

## 3. Visual setup and demonstration

**Owner direction.** Link from setup to a dashboard where owners can compare looks side by side. Show real screenshots and short videos of actions and settings on the website.

**Proposal.** Start with one welcome card and two themes using the same example data. Show desktop and mobile, preview buttons and text, reset, then confirm in the existing flow. Expand to banners, colors, profiles, leaderboards, XP notices, moderation messages, adventure screens and server panels within Discord's rendering limits. Consider minimal, gaming, fantasy, community, professional, creator and custom presets.

Use screenshots for appearance, captioned clips for procedures and interactive previews for consequences. Capture real renders from a synthetic community, remove identifiers and record the feature version. Prefer shared renderers and fixtures. Mark simulations and keep a refresh owner. Later let owners simulate joins, incidents, rewards and events without effects. A dedicated Showcase could connect welcome, community, adventure, arcade, creative, management and help areas after real-server journeys work. Keep demonstrations separate from live settings.

## 4. Health, roadmap and feedback

**Owner direction.** Make health and improvement information available in Discord and on the dashboard. Add planned work alongside the changelog, clearer web explanations and visuals, voting and a suggestion box reachable by command, menus, AI and website. Recognize casual comments about the bot.

**Proposal.** Keep three audiences distinct, even if they share navigation.

| Surface | Audience and content | Controls |
|---|---|---|
| Server health | Authorized staff see missing permissions, broken references, incomplete or legacy setup, conflicts, failed jobs, recent errors, unused features and activity. | Explain impact, offer the exact repair, retry or dismiss and verify. Never put private diagnostics in public news. |
| Product development | Members see released news, in development, planned, ideas, voting, known issues and public service status. | Extend `/whatsnew` and the website with related tabs. Link feature cards, state what is experimental and allow opt-in release updates. Keep proposals out of the release history. |
| Feedback | Bot feedback and, optionally, a separate local server suggestion board. | Use one intake flow with explicit destination, visibility, moderation, duplicate handling, status and withdrawal. |

Offer **More games**, **Improved moderation**, customization, AI, adventures, bugs and **Custom entry**. Add contextual buttons after a feature or error. If somebody says “Fishing would be better if I could trade rare fish”, propose a short editable idea and ask **Submit**, **Edit**, **Support similar idea** or **Cancel**. Do not silently log conversations. Exclude original transcripts, credentials and private context. Explain who sees a private submission and how anonymous public attribution differs from anonymity to moderators.

Before launch decide voting eligibility, duplicate votes across guilds, abuse limits, moderation, notification preferences, retention and status ownership. Votes inform priority alongside safety, reliability, accessibility, dependencies and effort. A vote promises no delivery date.

## 5. Personal customization, learning and rewards

**Owner direction.** Make help, menus, shortcuts and commands highly personal. Remember useful preferences, learn which defaults work and make usage rewarding through collectible colors, menu styles, banners and improved profile cards that people can show off.

**Proposal.** Extend My SuperBot and Privacy & Data. Inventory existing favorites, hidden games, layout, invitations, private delivery and profile controls before adding fields. For each preference define scope, precedence, visibility, reset, deletion, portability and what happens on leaving a guild. Server rules and permissions bound available actions. A hidden menu is a display choice. It cannot grant access or reveal hidden resources.

- A player might pin Continue adventure, fishing, mining, inventory, creatures and achievements. A moderator might pin reports, member lookup, health and frequent settings. Allow manual ordering, compact layouts, accessible text, reduced decoration, language, tone, notification and reminder preferences.
- Separate a personal alias such as `!bag`, a personal sequence such as `!daily` and a staff-owned response such as a rules panel. Resolve names predictably, reserve built-ins, handle collisions, validate arguments and recheck each action. Avoid arbitrary code or raw message replay.
- Earn an underwater theme by completing a regional fish collection or a volcanic border through mining. Consider titles, badges, nameplates, illustrated backgrounds, seasonal decorations, companions and inventory styles. Keep accessibility and basic controls available to everyone. Preview cosmetics privately and respect profile visibility when showing them off.
- Consider a private activity journal of first catches, rare finds, adventures, victories and seasonal memories. Shared anniversaries, milestones and yearly recaps need separate audience checks, including people mentioned in them.

**Learning proposal.** Distinguish declared preferences from local usage patterns and aggregate product analytics. Extend the [usage meter](../operations/usage-meter.md) where appropriate. Evaluate navigation paths, frequently paired features, abandoned steps, acceptance and dismissals, retention and commonly changed defaults. Prefer bounded counters, minimum reporting groups and retention limits. Avoid message histories and cross-server tracking by default. Allow inspection, correction, reset, deletion and opting out of optional learning. Test a new default on new setups, preserve explicit choices and measure whether completion improves.

## 6. Automation, roles and encounters

**Owner direction.** Support actions together or in sequence, command chaining, temporary and bonus roles, automatic events and random creature appearances in chat.

**Proposal.** Inspect the scheduler, role expiry, reward, event, recovery and command services first. Represent a routine as a trigger, conditions, ordered registered actions, optional waits or branches, result and recovery. Let Discord, dashboard and AI prepare the same definition. Show a dry run with affected resources, permission needs, schedule, limits and possible side effects before activation.

| Example | Sequence | Failure test |
|---|---|---|
| New member | Temporary newcomer role → private welcome → introductory menu → wait for onboarding → member role → remove owned temporary grant → starter reward | Rejoin, closed DMs or repeated completion must not duplicate grants or rewards. |
| Weekend fishing | Friday 18:00 local announcement → bonuses and rare fish → leaderboard → Sunday close → prizes, winner role and restore | Restart mid-event, daylight saving change, overlapping bonuses and staff edits during the event. |
| Personal daily shortcut | Collect eligible daily and farm rewards → show expeditions and quests → summary | Respect cooldowns, skip ineligible actions, require fresh decisions for purchases, wagers or sensitive changes. |
| Creature encounter | Eligible channel activity and chance → one encounter → approach, feed, observe or challenge → resolve or expire | Concurrent clicks, deleted channel, quiet hours, spam limits and reward replay. |

Temporary rewards could include a seven-day champion title, two-hour treasure bonus, birthday role, seasonal hero, event merchant or Adventurer access while participating. Track the source of each grant, pre-existing assignments, overlapping grants, hierarchy and expiry. Never remove an independently granted role on expiry. Decide which rewards are cosmetic and which affect balance.

Persist job state, timezone, owner and version. Check current actor authority, bot access, target and cost at each step, especially after delays. Prevent recursion, loops and trigger storms. Bound steps, fan-out and spending. Use idempotent rewards, cancellation, pause, recovery, safe retries, partial-result summaries and only reversible compensation. Make failures visible to authorized staff without recording sensitive payloads. An AI suggestion cannot start a routine on its own.

Keep conversation comfortable. Use eligible channels, activity thresholds, quiet hours, per-channel and guild cooldowns and participation controls. Consider season, region, recent quests, time and previous encounters. Avoid rewarding spam, storing chat text or compelling members to play.

## 7. A world shared on purpose

**Owner direction.** Let people turn Discord into an immersive RPG. Servers can stay independent, cooperate or battle. Both server and member choose whether characters and statistics travel. Joining a connected server must allow a fresh local character while sharing eligible statistics independently.

**Proposed policy.** Decide each operation separately. Require all applicable source, destination and member permissions. Check current audience and eligibility at use time. Unknowns deny only the affected sharing operation. The local game remains usable.

| Server choice | Member choice | Expected outcome |
|---|---|---|
| Import allowed by both realms | Bring eligible character | Offer a preview and explicit selection. Preserve existing local progress. |
| Import allowed, leaderboards allowed | Start fresh, share eligible scores | New local character, only opted-in scores published. |
| Import allowed, rankings allowed | Bring character, keep scores private | Eligible character, no public ranking. |
| Fresh starts required | Wants to import | Local start, explain the restriction. Decide export independently. |
| Source prohibits export or destination is isolated | Wants global play | No prohibited transfer or publication. No disclosure of private origin details. |
| Either party withdraws | Previously opted in | Stop future sharing, recheck cached views and pending jobs, apply a defined removal policy. |

Separate import, export, leaderboard publication, cosmetics, achievements, inventory, currency, cooperative events and battles. Define whether a character moves, is referenced or is copied before designing storage. Never silently combine balances. Test every allow/deny combination, revocation during transfer, concurrent imports, rollback, guild departure, deleted accounts and switching between multiple characters. Decide how historical results, already awarded prizes and backups are handled. Distinguish portable identity from guild-local saves and public display.

**Fairness proposal.** Compare isolated worlds with unrestricted local rules, connected worlds with compatible sharing agreements and standardized competitive worlds. Different XP rates, administrator grants, rare equipment and economies make unrestricted transfers exploitable. Start with local saves and low-risk cosmetics. Consider provenance, normalized competition, eligibility, anti-duplication, dispute handling and economic simulations before trade or portable power.

**Experience proposals.** Give realms regions, factions, lore, resources, quests and history. Fishing feeds settlements, mining builds infrastructure, farming supplies expeditions, quizzes unlock knowledge and creature encounters protect travelers. A harbour might need wood, stone, coins and fish, then unlock a location for everyone. Offer casual participation alongside story campaigns. Seasonal quests, creatures, decorations and competitions can reset independently of permanent progress.

Later explore cooperative bosses, alliances, trade, shared expeditions, creature migrations, global tournaments, community construction, territorial battles and diplomacy. Require voluntary entry, fair matchmaking, safe exit and no unsolicited cross-server messages. Reuse the [adventure engine](adventure-engine-plan-2026-12-24.md), [character work](characters-and-skills-plan-2026-12-24.md) and [server plan](superbot-server-plan-2026-12-25.md). Do not require RPG participation for ordinary communities.

## 8. How to decide what to build

This is a dependency hypothesis for the review, not another ranked backlog or a delivery commitment.

1. Reconcile open work and verify the privacy boundary, configuration ownership, command access and old-server recovery. Compare existing plans with the [owner wishes](owner-wishes-2026-12-25.md) and [visual plan](visual-experience-plan-2026-12-26.md).
2. Prove one management outcome across interfaces before generalizing. Welcome setup is a candidate if free of conflicts. Compare outcomes, navigation steps, time to completion, permission surprises and recoverability.
3. Use the same read paths to test server goals, adaptive setup, health and grouped advice. Prove the non-AI path first. Review whether shared action, preference and automation services already exist before proposing infrastructure.
4. Evaluate independent work on feedback, visual examples and personal layouts. Prove one reversible scheduled routine before command chains, temporary rewards and encounters. Keep one enjoyable gameplay path moving where ownership allows.
5. Establish local progression and a voluntary sharing policy early. Defer distributed economies and competition until consent, lifecycle and fairness tests pass. Use the Showcase to demonstrate verified journeys.

**Questions to settle after inspection**

- Which three questions change a useful recommendation? Which answers belong to a person versus the community? How should old answers expire?
- Which outcomes genuinely need native Discord? Which settings disagree across interfaces and who owns resolution?
- What can run unattended, under whose authority and what happens if that person leaves? Which steps always require a new confirmation?
- Which insights require collection beyond existing counters? Who moderates feedback and what is public by default?
- What travels first, how is consent withdrawn, and can a new local character publish only that realm's scores without linking other identities?

**Proposed release evidence.** Compare a fresh and a returning guild with synthetic public and private resources. Record access, before/after state and recovery in each interface. Exercise repeat clicks, deploy interruption, disabled AI, provider failures, no unauthorized requests or writes, and cross-guild isolation. Observe completion, denials, stale requests, retry outcomes and duplicate prevention without private payloads. Stage changes behind existing controls where available. Preserve old settings and saves. Specify rollback before any migration. Plan separately authorized live tests with an owner, delegated moderator and ordinary member.

## Continuation prompt

```text
Continue menno420/superbot with an evidence-based review before implementation.

Start with Fleet Manager's current boot/router and SuperBot entry. Then read SuperBot's working agreements, current state, NEXT-TASKS, planning index, active claims, recent session cards, open PRs and recent merges. Read PR #2721 and docs/planning/community-direction-2026-12-27.md in full. If absent from main, read it from codex/community-direction-27. Separate owner decisions, proposals and open questions.

Check what Claude is doing now, including #2644, #2718, #2719, #2720 and newer claims or branches. Check #2711, #2712, #2713 including its audit, and #2717. Inspect actual diffs, dependencies, conflicts and CI. Distinguish merged, deployed, enabled and live-verified behavior. Report what cannot be verified. Do not duplicate or overwrite another session's work.

Use an independent current checkout. Trace the existing services, schemas, registries, data ownership, permission checks, UI routes, tests and runtime consumers. Map every area of the plan to working, partial, duplicated, missing, blocked or unverified, with file and PR evidence. Compare Discord commands, menus, AI and dashboard outcomes for an owner, delegated moderator and ordinary member. Walk one real management task such as welcome setup end to end in source and synthetic tests. Include a returning server, reduced permissions, revocation, stale drafts and recovery.

Cover adaptive setup and server profiles, visual comparison and dashboard handoff, health, changelog, voting and feedback, personal commands and preferences, cosmetics and aggregate learning, automation and temporary roles, encounters, local RPG progression and optional cross-server sharing. Test the distinction between importing a character and sharing scores. Preserve private local advice, fresh consent, permission parity and useful non-AI routes.

Return a plain-language assessment, evidence matrix, Claude coordination map and dependency-ordered proposal for the next few days. Prioritize the five existing communities. Explain what to reuse, consolidate, defer or retire. Recommend one narrow first PR with exact files, behavior, migration or no-migration rationale, tests, observability, acceptance and rollback. Identify one safe parallel gameplay task only if independent. Ask only the owner questions that materially change the design.

Review and recommend first. Do not start implementation, change the ranked backlog, merge, deploy, alter live settings, use paid providers, touch Showcase or perform live Discord actions without separate authorization. Follow current claim, session PR, card, telemetry and release rules for any authorized repository edits.
```
