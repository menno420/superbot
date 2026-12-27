# Uwulock subsystem — folio

> **Status:** `living-ledger` (area index). Source + `docs/current-state.md` win.
> **Last updated:** 2026-12-22 (phrase engine, strength, panel and private preview); 2026-12-21 (built — owner-directed after reviewing another
> bot's uwulock feature; v2 speech styles and the whole-server lock the same day).

## What & where

Uwulock is a **timed uwu speech lock**: staff lock a member, and until the lock
ends every message that member sends is deleted and reposted in the lock's
**speech style** (uwu, pirate, gangster or Pig Latin) under their own name and avatar. The member cannot lift their own lock. When the lock
ends the bot posts a recap in the channel where it was added — how long it
lasted, how many messages were rewritten, and the most unhinged line.

- **DB:** `disbot/utils/db/uwulock.py` + migrations `disbot/migrations/105_uwulock_locks.sql`
  (`uwulock_locks`: deadline + recap counters, PK `guild_id, user_id`) and
  `107_uwulock_styles.sql` (`style TEXT NOT NULL DEFAULT 'uwu'`).
- **Service (the only write seam):** `disbot/services/uwulock_service.py` —
  `lock` / `unlock` / `end_all_if_off` / `record_relay` / `load_all`, plus the in-memory index the
  message hot path reads (`get_active`). Audits every lock/unlock and emits
  `uwulock.locked` / `uwulock.unlocked`.
- **Config read model:** `disbot/services/uwulock_config.py` over the `uwulock_*`
  KV settings (`disbot/utils/settings_keys/uwulock.py`); schema in
  `disbot/cogs/uwulock/schemas.py`.
- **Rewrite:** `disbot/utils/speech_styles.py` is the style registry (`STYLES`,
  `get_style`, `find_style`, `rewrite_scored(style, text, strength)`).
  `disbot/utils/speech_engine.py` does the talking for every style: one pass,
  longest phrase first, seeded by the text, no network. The word tables (`Voice`)
  live in `disbot/utils/piratify.py`, `gangsterify.py` and `uwuify.py`;
  Pig Latin is a rule (`piglatin.py`).
- **Relay:** `disbot/cogs/uwulock/relay.py` rewrites, `disbot/services/message_repost.py` reposts (shared) — webhook repost first, delete second;
  if the original can't be deleted or is already gone, the repost is taken back.
- **Panel:** `disbot/views/uwulock/panel.py` — **Try a style** (private, stores and
  locks nothing), who is locked and until when, ending a lock (staff), Settings
  (admins). Opened by `!speech`, `!speechlock`, `/speechlock list`, Help and Community.
- **Message stage:** `disbot/cogs/uwulock/stage.py` (`order=45`).
- **Cog:** `disbot/cogs/uwulock_cog.py` — commands, the member menu, expiry timers,
  the switch-off listener and the boot reconcile sweep; recap wording in
  `disbot/cogs/uwulock/recap.py`.

## Commands

People see **speechlock** since 2026-12-28 (owner). `uwulock` stays the inner name of files, settings, table, events and stage, so
nothing had to be moved, and `!uwulock` stays an alias. A slash command has no alias, so `/uwulock` is gone.

- `/speechlock add <member> [minutes] [style]` · `!speechlock add @member [minutes] [style]`
  — lock; with no style, the server's `default_style` (uwu unless changed).
- `/speechlock remove <member>` · `!speechlock remove @member` — end early (recap).
- `/speechlock list` · `!speechlock` · `!speech` — the panel.
- Typed length and style go in either order (`pirate 10`, `10 pirate`, `2h uwu`);
  a word that is not understood is refused with an example, never guessed
  (`disbot/cogs/uwulock/lock_words.py`).
- Member right-click → **Uwulock** — lock for the server's default length.
- `/speechlock server start [minutes] [style]` · `!speechlock server [minutes] [style]` —
  lock the **whole server** (Manage Server and Manage Messages — Discord shows
  `/speechlock` only to Manage Messages holders).
- `/speechlock server stop` · `!speechlock server stop` — end it early (recap).

## Rules & invariants (binding)

- **Styles** — `uwu` (default), `pirate`, `gangster`, `piglatin`. Pig Latin changes nearly every word, so it leaves
  "not", "don't", names and sad news as typed; `light` only takes words of four letters or more. Gangster is the
  1930s-movie-mobster register in plain spelling (slang swaps such as
  money→dough, police→the coppers); it never respells a real accent or dialect.
  A row with an unknown or missing style reads as uwu, so every v1 lock keeps
  working unchanged. A re-lock takes the new style. The recap names the style
  ("was pirate-locked"); uwu keeps the v1 wording.
- **Strength** — `uwulock_strength`: `light` (a few words), `standard` (default),
  `strong` (the full act; for uwu this is the v1 letter-for-letter rewrite). Read
  for each message, so a change also reaches running locks.
  From `standard` up, a sentence without a word to swap gets an opening or a
  closing line instead, so a lock always shows; short, sad and all-caps messages
  may stay as typed.
- **Meaning first** — the engine never touches links, code, mentions, e-mail
  addresses, commands, quotes or anything with a digit; numbers keep their unit;
  negations stay; a capital mid-sentence is read as a name; words with a second
  meaning ("right", "left", "stop", "wait", "no") change only when they stand
  alone or not at all; no closing joke after a question or sad news.
  `tests/unit/utils/test_speech_corpus.py` holds every style to this.
- **Whole-server lock** — one row under `SERVER_USER_ID` (0; no Discord account
  has id 0), so it reuses the deadline, expiry timer, boot sweep, recap counters
  and teardown. Every member's messages are rewritten except **staff** (Manage
  Messages in that channel), bots, and anyone whose permissions can't be read. A
  member's **own lock wins** (its style; its recap). It is not a member lock:
  `active_for_guild` leaves it out, so it never counts toward `max_locked`. Each
  channel has a **burst budget** (`RelayBudget`: 5 relays per 5 seconds, server
  lock only; a message the relay declines gives its slot back): past it, messages stay as written instead of hitting webhook rate
  limits. Its recap names no member and pings nobody (`AllowedMentions.none()`);
  the quoted line is only ever one written in the lock's own channel, where the
  recap posts. Audited against `guild:<id>`; events carry `scope="server"`.
- **Off by default** (`uwulock_enabled`); lengths 1–1440 minutes (default 10);
  at most `uwulock_max_locked` members at once (default 10, max 25).
- **Off means off** — the stage reads `uwulock_enabled` for every message from a
  locked member, so nothing is rewritten once it is off. The cog hears
  `settings.changed` (so any writer: `!settings`, reset, the dashboard) and ends
  every running lock in the server through `uwulock_service.end_all_if_off`,
  audited as `switched_off`, each with a recap that pings nobody. It reads the
  switch and deletes under the per-guild lock that adding one takes, so no lock
  slips in while it is being switched off, and none added after it is back on is
  touched. The boot sweep does the same for a server that is already off.
- **No escape** — `unlock` raises `SelfUnlockError` when the actor is the locked
  member; nothing changes in that case.
- **Bots cannot be locked** (cog check).
- **Restart-safe** — the deadline is persisted; the boot sweep ends overdue locks
  (with the recap) and reschedules the rest.
- **What is rewritten** — plain text only. Attachments, stickers, polls, forwarded
  messages, real bot commands, counting and word-chain channels, and text the rewrite would not change
  are left exactly as written. Reposts never ping anyone. A repost of a
  reply starts with a small link to the message it answers.
- **Pipeline order** — after auto-mod (a banned word is removed, not reposted) and
  after XP (the member still earns XP for what they wrote); short-circuits once
  the original is deleted, so later stages (the AI reply) skip it.
- **Message log** — the relay's own deletes are skipped by the message log
  (`message_repost.was_reposted`), so the log is not flooded.
- **Permissions** — the bot needs Manage Messages + Manage Webhooks in a channel;
  without them that channel's messages stay as written and `add` says so.
