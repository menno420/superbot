# 2026-12-26 — Action guidance

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** GPT-6 · Codex
- **📍 Venue:** Windows isolated source and GitHub

## ⟲ Previous-session review

#2708 confirmed. On c3556da0 the 525-entry catalog had zero native permission annotations. Manage Server saw !ban. Ban Members and Manage Roles alone were classified as ordinary users.

## What was done

The prefix projection in services/action_access.py shares command admission, reach, routing, overlay, governance, native or configured moderation and hierarchy checks. Both AI readers use it. A ban without a target is conditional. A native grant blocked later by moderation visibility gets an explanation only when the action itself is in scope. Guides now checks the same moderation grant. Guild ownership never establishes global standing.

Coverage is deliberately bounded. Role management uses !roles and the panel's Manage Roles predicate. Help and Task Finder already use panel action scope, while Settings has separate writer checks. The registry entry rolemenu differs from the loaded roles command. The moderation menu asks Moderate Members or its warn capability, while warn and modlogs ask Manage Roles or their respective capabilities. Guides still starts with subsystem visibility. Unsupported role and moderation routes, including slash, are omitted from AI recommendations. Other features still use existing tier filtering. Metadata describes native alternatives, never authority.

Tests booted real extensions and compared both AI paths with checks using synthetic actors, policy substitutions and fresh grant changes. No provider, token, community or Showcase changes. The runtime snapshot was reconstructed from a Git archive and verified GitHub blobs. Related tests were refreshed separately.

## Context delta

- **Needed but not pointed to:** Public prefix feedback must account for everyone who can read the reply.
- **Pointed to but didn't need:** Live communities and external providers.
- **Discovered by hand:** Prefix admission, action predicates and before-invoke visibility can disagree.
- **Decisions made alone:** Conservative denial on unknown evidence. No writer or execution changes to expand rights.
- **Weak point:** Offline evidence with synthetic members and mocked storage. No live acceptance.

## 💡 Session idea

Add a loaded comparison table for each action showing the first disagreement between discovery and the runtime guards.

## 📤 Run report

- **Did:** 647 focused passes.
- **Shipped:** #2711 for review only. No merge or deployment.
- **Run type:** manual
- **⚑ Owner decisions needed:** Review before release.
- **⚑ Owner manual steps:** None for testing.
- **↪ Next:** Verify destinations, then align Help, Guides, Finder, Settings and click-time checks without granting wider execution. Setup follows per #2708.

## Follow-up on 27 December (Claude · opus-5.6), after the owner's yes to merge

Merged with main and corrected in review. Commands the check can't judge yet were hidden from everybody, also from the owner:
14 of them, such as `!createrole`. Administrators keep them now. A member hears "only for staff" again, not "no command for this".
Member lookups go through `guild_resources`, and the refusal probe replaces the capability check where it lives now. Two new
assertions in `test_guides_are_true.py` guard both answers. Seen on the way and not changed: "create a role" ranks `!create` first.

## 📊 Telemetry

| Metric | Value |
|---|---|
| Focused passes | 647 |
| Live mutations | 0 |
| New ideas contributed | 1 |
| Ideas groomed | 0 |

