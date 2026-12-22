# Uwulock — completion certificate

> **Status:** `living-ledger` — per-unit completion certificate; updated as the unit is assessed /
> certified. Source + merged PRs win. System: [`../README.md`](../README.md).

> **Unit:** `uwulock` · **Type:** server-fn · **Family:** community
> **State:** ◐ assessed · **Assessed:** 2026-12-21 · **Certified:** —
> Source: `disbot/cogs/uwulock_cog.py` (commands, member menu, expiry timers, boot sweep, Help hook) ·
> `disbot/cogs/uwulock/` (`schemas.py`, `relay.py`, `stage.py`) · `disbot/services/uwulock_service.py`
> (audited lock seam) · `disbot/services/uwulock_config.py` · `disbot/utils/db/uwulock.py` (migration
> 105, `style` 107) · `disbot/utils/speech_styles.py` (+ `uwuify.py`, `piratify.py`, `gangsterify.py`) ·
> folio `docs/subsystems/uwulock.md`

> Built 2026-12-21 at the owner's request after reviewing another bot's uwulock. Staff lock a member
> for a set time; each of their messages is reposted in uwu speak under their name (webhook relay,
> send-then-delete), the member cannot lift their own lock, and a recap (time, message count, most
> unhinged line) posts when it ends. Off by default per server.

## Rubric (server function)

### A. Functional completeness
- [x] **Core promise delivered** — `/uwulock add|remove|list`, `!uwulock`, member menu **Uwulock**.
- [x] **Speech styles (v2, 2026-12-21)** — uwu / pirate / gangster per lock, a server default style;
      v1 rows read as uwu.
- [x] **Whole-server lock (v2, 2026-12-21)** — `/uwulock server start|stop`, `!uwulock server [stop]`
      (Manage Server + Manage Messages); staff and bots exempt; a member's own lock wins; per-channel burst budget.
- [ ] **Every best-in-class sub-option exists** — strength levels shipped 2026-12-22; deferred: random "roulette" mode,
      re-uploading attachments on locked messages, relaying edits.
- [x] **Failure modes honest** — disabled server, limit reached, bad length, bot target, self-unlock and
      missing channel permissions each give a plain message; a failed webhook send keeps the original.
- [x] **Restart-safe** — persisted deadline + boot reconcile (ends overdue locks with the recap).

### B. Reachability & UI
- [x] **A command panel exists** — `views/uwulock/panel.py` (try a style privately, end a lock, settings).
- [x] **Reachable every natural way** — slash, prefix, member right-click, Help hook, Community hub child.

### D. Authority & safety
- [x] **Authority** — Manage Messages (or bot owner) for add/remove/menu, re-checked at the callback;
      self-unlock refused in the service before anything changes.
- [x] **Mutations through an audited seam** — `uwulock_service.lock/unlock` emit `audit.action_recorded`
      and `uwulock.locked/unlocked`.
- [x] **No pings** — reposts use `AllowedMentions.none()`.

### E. Configuration
- [x] `UWULOCK_CONFIG_SCHEMA` — `enabled` (off), `default_minutes` (1–1440, 10), `max_locked` (1–25, 10),
      `default_style` (uwu / pirate / gangster, uwu), `strength` (light / standard / strong, standard).

### G. Tests & evidence
- [x] **Behavior tests** — `tests/unit/cogs/test_uwulock.py` (rewrite, service rules, relay order and
      permissions, stage skips, recap, timers, boot sweep, message-log skip) and
      `tests/unit/cogs/test_uwulock_styles.py` (style registry, each rewriter, protected spans, the
      2000-character rule, style stored / defaulted / refused, relay and stage pass the style, recap
      wording, a real-Postgres round trip of migration 107) and
      `tests/unit/cogs/test_uwulock_server.py` (the sentinel row, limit and list, rules, audit target,
      staff/bot exemption, own lock wins, the burst budget, recap without pings, list, commands, a
      real-Postgres round trip).
- [ ] **Live walkthrough recorded** — pending.
- [ ] **Owner ✔** — pending.

## Punch-list
1. Live walkthrough in a test server (lock → messages relayed → recap on expiry and on remove).
2. Owner sign-off; decide on roulette mode / attachment re-upload.
