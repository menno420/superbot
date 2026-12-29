# 2026-12-29 — AI settings and personality

> **Status:** `complete`
> **Run type:** owner-directed feature

- **📊 Model:** GPT-6
- **📍 Venue:** Codex Cloud and GitHub

## ↲ Previous-session review

[Chat wait](2026-12-29-chat-wait.md) covers the schema and the policy
projection. The existing Behavior menu paired tone with a reply rule.
Choosing a helpful preset could make a quiet channel answer every message.
Keep that option explicit and separate from Personality.

## What an operator sees

| Audience or task | Before | With this change |
| --- | --- | --- |
| New owner or administrator | Bot-wide service and provider counters, 13 AI buttons including Refresh | Server default, service warning, standard wait, pictures, style and six AI controls plus shared navigation |
| Returning administrator | Settings, Policy and Behavior overlapped | Server replies controls the master switch and mention mode. Places & permissions handles exceptions, role access and preview. Chat wait opens the existing numeric editor. |
| Delegated moderator without Administrator or ordinary member | No AI administration | Same gate. Use Help and personal image usage. A direct mention during cooldown gets ⏳ where reactions work. Other messages stay quiet. |
| Platform owner | Usage and Image budget were visible to admins who could not open them | Both remain on owner home only among admin audiences. Existing callbacks still check ownership. |
| Troubleshooting | Technical counters on home | Readiness and why-no-response are named on home. Advanced retains administrator diagnostics, provider and routing reports, tools, generic settings and image creation. |
| Dashboard | Channels changes reply mode only. Old instruction notes appeared live. | Clarifies the mode-only edit, points to Discord for personality and identifies historical notes. |

Prefix commands still launch a private configuration view. Slash and Help
use the same home. Public legacy anchors cannot expose member or policy details.
The picture switch governs understanding attachments. Generation allowances
and provider controls have separate access checks.

## Interpretation and caveats

- The gate is server-wide. For each of mode, level and wait, a channel
  choice wins over category and server. Zero is explicit. Role bypass still
  applies. The summary counts saved rules, not reachable channels.
- The resolver collects profiles in server, category and channel order.
  Playful, Professional and Brief use existing profiles. Removing a style
  clears just that binding. Undo can restore the prior custom profile while
  the panel is open. Replaced profiles remain stored. A previous profile
  may still influence answers if bound higher up.
- Session 01 draft #2810 at bf7d5f6 explicitly asks for compatible style
  and language preferences. An isolated overlay with its four service files
  passed the PostgreSQL prompt assembly test. Profiles remain untrusted data. Tone, length and language are not enforced.
  There is no new free-text or language editor. The old scalar cannot update
  the active profile. Combined presets explicitly change mode too.
- Session 04 (#2811) should consider showing the running value beside a differing
  scalar on generic editors, and making migration-only notes read-only.
  Server waits can differ from the displayed scalar after a historical
  insert or partial save. Refresh home to check the running policy.
- Parallel claims isolated instruction, memory, XP and role work. No shared
  registry, setup, role policy mutation, runtime stage or instruction change.
  Reconcile append-only telemetry and fresh exports before a release.

## Supervised acceptance after release approval

Use the [shared protocol](../docs/planning/feature-completion/acceptance.md).
Claim an isolated test server, aliases and controller slot. Record starting
values and revision. Use fake answers for cooldown and style checks. A paid
or live conversation needs separate authorization.

- [ ] Open `!ai`, `/aimenu` and Help as administrator. Check off, mentions,
  selected places and all messages. Reopen after each change. Compare home,
  readiness and the refresh action. Test a service outage only with fixtures.
- [ ] Repeat as owner, delegated moderator and member. Revoke admin while a
  form is open. Check private denials, old public buttons, owner usage,
  image budget, picture understanding and personal `/imagine usage`.
- [ ] Start with a new policy and a historical 30. Change pictures and
  mention mode. Confirm 15 and 30 respectively. Try server 43, category 0,
  channel 30, then clear the channel wait. Check the source, preview,
  role bypass, reset and the ⏳ reaction before expiry. No request on denial.
- [ ] Set a server style, category Brief, general Playful and support
  Professional. Check Why, remove, undo, a moved channel and stale editors.
  Confirm the actual ordered profiles. Keep a disabled channel quiet and its
  level and wait unchanged. Check a combined preset separately.
- [ ] Compare signed-in Channels and AI settings on desktop and phone.
  Change mode, choose Same as category, compare Discord and verify that
  style and limits survived. Check stale and foreign-server requests with
  fixtures. Demo changes are not persisted. Leave AI place History Undo off.
- [ ] Restore only the test changes after rereading the server. Check
  independent worker and panel revisions and record any residual changes.

## Context delta

- **Needed but not pointed to:** the menu labels and policy fields in migration 044.
- **Pointed to but didn't need:** live billing procedures.
- **Discovered by hand:** the older profile scalar and role-controlled usage buttons can mislead admins.
- **Decisions made alone:** three closed tone choices, separate combined presets, keep private configuration navigation.
- **Weak point:** actual model tone and live mobile rendering remain unverified.
- **Next actor:** release lead reviews the stack, supervised operator records evidence.

## 💡 Session idea

Show why a setting differs from its stored form beside the editor itself,
including the parent place and the effect of clearing it.

## 📋 Run report

- **Did:** simplified the Discord home and added profile-only edits using the scoped editor.
- **Outcome:** Cloud suite 19,614 passed, 236 skipped and two expected failures. Separately verified the last copy edit and new boundary and database tests. 2,292 combined checks, two aimenu parity replays, strict architecture and mypy passed. PostgreSQL 16 retained a disabled channel, level 7 and zero wait through style changes. The boundary test allows a reply at 15.00 seconds while a 30-second choice still waits. No live acceptance.
- **Owner decisions needed:** coordinated release authority and slot.
- **Rollback:** undo style changes before reverting the views. Reverting code alone keeps bound profiles.
- **Next:** review above checklist after integration. Keep funding drafts held.
