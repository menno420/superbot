# 2026-12-21 — uwulock v2: lock the whole server

> **Status:** `complete`
> **Run type:** owner-directed feature

- **📊 Model:** opus-5 · high · feature build
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXUsnP57SPGnBFRq29v](https://claude.ai/code/session_01QRypXUsnP57SPGnBFRq29v) · "SuperBot review, swear jar, uwulock v2"

## Order

Owner, live: *"update the uwu lock so that it can lock a whole server and also lock people to
different kinds of things"*. Styles landed in the previous PR; this is the whole-server lock.

## Done

- **One row, no migration**: the server lock is a `uwulock_locks` row under
  `uwulock_service.SERVER_USER_ID` (0 — no Discord account has id 0). It reuses the persisted
  deadline, the expiry timer, the boot reconcile sweep, the recap counters and guild teardown.
  `lock_server` / `unlock_server` / `get_server_lock` in the service. `lock()` refuses the
  sentinel. Audited against `guild:<id>`; `uwulock.locked/unlocked` carry `scope`.
- **Not a member lock**: `active_for_guild` leaves it out, so it never counts toward
  `max_locked` and never shows as a member in the list.
- **Who is rewritten** (stage): every member, except staff (Manage Messages in that channel), bots,
  and anyone whose permissions can't be read. A member's **own lock wins**: its style, and its
  recap counts. Game channels and bot commands are skipped as before.
- **Burst budget** (`RelayBudget`, server lock only): 5 relays per channel per 5 seconds; past it
  a message stays as written. A personal lock is never limited. Idle channels are forgotten.
- **Recap**: "The whole server was pirate-locked for 10 minutes: 42 messages rewritten", sent with
  `AllowedMentions.none()`. The quoted line is only ever one written in the lock's own channel,
  where the recap posts (the same rule as v1).
- **Commands**: `/uwulock server start [minutes] [style]`, `/uwulock server stop`,
  `!uwulock server [minutes] [style]`, `!uwulock server stop` (Manage Server and Manage
  Messages, or the bot owner).
  The list shows a "🌐 Whole server" line first.

## Verification

- `tests/unit/cogs/test_uwulock_server.py` (20): the sentinel row, limit and list exclusion, the
  shared rules, the audit target, rewriting, the staff/bot/unreadable exemption, own lock wins,
  game channels, the burst budget (degrades and recovers; never limits a personal lock; a declined
  message gives its slot back; per channel; forgets idle channels), both permissions required, the recap wording and quoting, no pings at expiry, start/stop
  replies, the list, command registration, and a real-Postgres round trip.
- `test_uwulock.py` and `test_uwulock_styles.py` unchanged and passing: v1 single-member locks
  behave as before.
- Full gate on the branch: `check_quality.py --full` exit 0 (14439 passed; after the Codex fixes, 14441 passed), `check_architecture.py
  --mode strict` exit 0.

## Review

- **Codex round 1** (asked by hand at the flip head `51f3b31`; `do-not-automerge` applied before
  the flip): two **P2**s, both real, both fixed.
  1. *Manage Server holders can't see the subgroup*: Discord applies the parent `/uwulock`
     group's `default_permissions` (Manage Messages) to every subcommand. Making `/uwulock` visible
     to everyone would change v1, so the server lock now asks for **Manage Server and Manage
     Messages** (slash and prefix), and every doc says so. A test runs both checks.
  2. *Declined messages spent budget slots*: a message the relay leaves alone (unchanged text,
     attachments) now gives its slot back (`RelayBudget.release`), so the budget counts real
     relays only. A test sends eight declined messages and then gets a relay through.
- No round 2, by the owner's word; the fixes are covered by the two tests above.

## Close

Flipped `complete` after the full gate; the claim file is deleted in the same push. Merged by
hand on green once the Codex round has answered, and only after the styles deploy (sb #2497)
read healthy; this deploy is read the same way.

## 💡 Session idea

**Idea:** let `!settings` → Uwulock cap the whole-server lock's length separately (say 60
minutes) from the member lock's 1–1440.
**Why:** a day-long lock on one member is a joke; a day-long lock on a whole server is an outage
for everyone who isn't staff. Owner-pick only — recorded, not built.

## ⟲ Previous-session review

The styles session (sb #2497) passed Codex clean on round 1. Factoring the shared skeleton
(`rewrite_protected`) first and proving uwu byte-identical before adding styles is what made
that possible: there was no second copy of the protected-span logic to get wrong. What it could
have done better: its first long-text test used input that shrinks when rewritten, so it could
never reach the 2000-character rule. **Improvement:** a test of a limit must first show the
input crosses it.
