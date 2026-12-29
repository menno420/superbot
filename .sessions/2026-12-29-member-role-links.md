# 2026-12-29 — Help a member find role menus from !roles

> **Status:** `complete`
> **Run type:** manual

## Arc and checks

The coordinator reproduced a member reaching a generic suggestion to ask staff
despite a posted menu in the same channel. The role hub now offers Choose roles.
The shared directory builds a private answer limited to the current channel.
Staff editors and the server-wide private directory retain their existing scope.

Connector-only draft from 1057a8a5. The combined revision inherits #2831
at bd00c8cd including #2830 at b2ac487c. Check full CI including the focused hub tests.
Retest as an ordinary member on a newly opened hub, follow a menu link and confirm
the public hub never prints names or links. Check no history access, a missing
post, and a second channel. No production changes or live acceptance by this author.

## Context delta

- **Needed but not pointed to:** role_places already builds private jump links.
- **Pointed to but didn't need:** management editors.
- **Discovered by hand:** opening !roles builds a synchronous public embed.
- **Decisions made alone:** a read-only private answer after an explicit click.
- **Flagged for maintainer:** links reflect stored publication records. An externally
  deleted post can still be stale until its record is repaired.
- **🛠 Friction → guard:** tests for membership loss, hidden history, other channels,
  unpublished rows, mismatched guilds and public output.
- **📊 Model:** gpt-6

## 📤 Run report

- **Did:** member role discovery · **Outcome:** coordinated draft
- **Shipped:** candidate on `codex/member-role-links-29`
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** coordinator validates live discovery and role choice.
