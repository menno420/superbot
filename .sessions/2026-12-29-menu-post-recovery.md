# 2026-12-29 — Recover a role menu after its post is deleted

> **Status:** `complete`
> **Run type:** manual

## Arc and checks

On 727bc251 the member directory, staff editor, dashboard and startup rebind
all trust the posted message ID. No listener detached an externally deleted
post. The coordinator assigned that recovery independently of temporary
roles and member selection. Connector only. No live changes by this author.

A raw delete or bulk delete now clears only matching publication pointers
in the same guild and channel. The existing message and guild indexes support
one conditional update per event. The saved menu, options, roles and grants
stay intact. A delayed delete cannot detach a newer post. During a save,
Discord Unknown Message also repairs a missed event. No guess on a forbidden
response, unknown channel or transient error. Neither path reposts automatically.

Check CI for the disposable PostgreSQL suite, the event listeners and the
staff, member and dashboard projections. For supervised QA, remove one
disposable post in Discord, reopen the directory and dashboard, confirm
the saved choices, then use Post it again and verify the replacement link.
Check a late event against a replacement in the same channel.

## Context delta

- **Needed but not pointed to:** the posted ID is nullable and independent of the saved options.
- **Pointed to but didn't need:** no migration or separate dashboard state.
- **Discovered by hand:** unposted menus already support reposting.
- **Decisions made alone:** no message fetch on every directory read.
- **Flagged for maintainer:** offline deletes can stay stale until a save detects Unknown Message. Old rendered links cannot be recalled.
- **🛠 Friction → guard:** exercise the real PostgreSQL update in CI, including wrong scope and delayed duplicate events.
- **📊 Model:** gpt-6

## 📤 Run report

- **Did:** repaired stale publication state · **Outcome:** coordinated candidate
- **Shipped:** draft on `codex/menu-post-recovery-29`
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** coordinator checks combined CI and the supervised repost journey.
