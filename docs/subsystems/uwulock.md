# Uwulock subsystem — folio

> **Status:** `living-ledger` (area index). Source + `docs/current-state.md` win.
> **Last updated:** 2026-12-21 (built — owner-directed after reviewing another
> bot's uwulock feature).

## What & where

Uwulock is a **timed uwu speech lock**: staff lock a member, and until the lock
ends every message that member sends is deleted and reposted in uwu speak under
their own name and avatar. The member cannot lift their own lock. When the lock
ends the bot posts a recap in the channel where it was added — how long it
lasted, how many messages were rewritten, and the most unhinged line.

- **DB:** `disbot/utils/db/uwulock.py` + migration `disbot/migrations/105_uwulock_locks.sql`
  (`uwulock_locks`: deadline + recap counters, PK `guild_id, user_id`).
- **Service (the only write seam):** `disbot/services/uwulock_service.py` —
  `lock` / `unlock` / `record_relay` / `load_all`, plus the in-memory index the
  message hot path reads (`get_active`). Audits every lock/unlock and emits
  `uwulock.locked` / `uwulock.unlocked`.
- **Config read model:** `disbot/services/uwulock_config.py` over the `uwulock_*`
  KV settings (`disbot/utils/settings_keys/uwulock.py`); schema in
  `disbot/cogs/uwulock/schemas.py`.
- **Rewrite:** `disbot/utils/uwuify.py` (pure; leaves links, code, mentions,
  emoji and timestamps untouched).
- **Relay:** `disbot/cogs/uwulock/relay.py` — webhook repost first, delete second.
- **Message stage:** `disbot/cogs/uwulock/stage.py` (`order=45`).
- **Cog:** `disbot/cogs/uwulock_cog.py` — commands, the member menu, expiry timers
  and the boot reconcile sweep.

## Commands

- `/uwulock add <member> [minutes]` · `!uwulock add @member [minutes]` — lock.
- `/uwulock remove <member>` · `!uwulock remove @member` — end early (recap).
- `/uwulock list` · `!uwulock` — who is locked and when it ends.
- Member right-click → **Uwulock** — lock for the server's default length.

## Rules & invariants (binding)

- **Off by default** (`uwulock_enabled`); lengths 1–1440 minutes (default 10);
  at most `uwulock_max_locked` members at once (default 10, max 25).
- **No escape** — `unlock` raises `SelfUnlockError` when the actor is the locked
  member; nothing changes in that case.
- **Bots cannot be locked** (cog check).
- **Restart-safe** — the deadline is persisted; the boot sweep ends overdue locks
  (with the recap) and reschedules the rest.
- **What is rewritten** — plain text only. Attachments, stickers, polls, real bot
  commands, counting and word-chain channels, and text the rewrite would not change
  are left exactly as written. Reposts never ping anyone.
- **Pipeline order** — after auto-mod (a banned word is removed, not reposted) and
  after XP (the member still earns XP for what they wrote); short-circuits once
  the original is deleted, so later stages (the AI reply) skip it.
- **Message log** — the relay's own deletes are skipped by the message log
  (`uwulock_service.was_relayed`), so the log is not flooded.
- **Permissions** — the bot needs Manage Messages + Manage Webhooks in a channel;
  without them that channel's messages stay as written and `add` says so.
