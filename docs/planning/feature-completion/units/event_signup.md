# Event sign-ups — completion certificate

> **Status:** `living-ledger` — per-unit completion certificate; updated as the unit is assessed /
> certified. Source + merged PRs win. System: [`../README.md`](../README.md).

> **Unit:** `event_signup` · **Type:** server-fn · **Family:** community
> **State:** ◐ assessed · **Assessed:** 2026-12-23 · **Certified:** —
> Source: `disbot/cogs/event_signup_cog.py` · `disbot/views/event_signups.py` ·
> `disbot/services/event_signup_service.py` · `disbot/services/event_signup_config.py` ·
> `disbot/utils/db/event_signups.py` (migration 113) · folio `docs/subsystems/event-signups.md`

## Rubric (server function)

- [x] **Core promise delivered** — answer buttons, a live count per answer, the Bloons forecast.
- [ ] **Every best-in-class sub-option exists** — not built: typed times, reminders, a waiting list.
- [x] **Failure modes honest** — a closed sign-up says so; a deleted message closes its sign-up.
- [x] **Restart-safe** — answers are rows, the buttons have static ids, closing times are rescheduled.
- [x] **Panel and routes** — `!signup` panel, `/signup`, Help hook, Community hub child.
- [x] **Authority** — posting and closing need Manage Channels; names only for the organiser and staff.
- [x] **Mutations through a seam** — `event_signup_service`; opening and closing are audited.
- [x] **No pings** — `AllowedMentions.none()`.
- [x] **Behavior tests** — `tests/unit/cogs/test_event_signups.py`.
- [ ] **Live walkthrough recorded** — pending.
- [ ] **Owner ✔** — pending.

## Punch-list
1. Live walkthrough in the test server: post, answer, change, see names, close, restart.
2. Owner: is 50% right for somebody who plays partly?
