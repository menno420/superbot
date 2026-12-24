# Adventure — completion certificate

> **Status:** `living-ledger` — per-unit completion certificate; updated as the unit is assessed /
> certified. Source + merged PRs win. System: [`../README.md`](../README.md).

> **Unit:** `adventure` · **Type:** game · **Family:** games
> **State:** ◐ assessed · **Assessed:** 2026-12-24 · **Certified:** —
> Source: `disbot/cogs/adventure_cog.py` · `disbot/views/adventure/` · `disbot/services/adventure/` ·
> `disbot/services/adventure_service.py` · `disbot/utils/db/adventure.py` (migration 122) ·
> folio `docs/subsystems/adventure.md`

## Rubric (game)

- [x] **Core promise delivered** — one story with four endings, for one to four people.
- [ ] **Every best-in-class sub-option exists** — not built: the AI storyteller, more stories, teams.
- [x] **Fair** — every number comes from the rules and the bot's dice; the odds are shown before you choose.
- [x] **Settles once** — a turn is one transaction with one journal row.
- [x] **Survives a restart** — the whole state is stored after every choice.
- [x] **Panel and routes** — `!adventure`, `/adventure`, Help hook, Games hub child, Explore hub.
- [x] **Authority** — ending somebody else's adventure needs Manage Channels.
- [x] **No pings** — only the party, once, at the start.
- [x] **Behavior tests** — `tests/unit/cogs/test_adventure.py`, `tests/unit/services/test_adventure_rules.py`.
- [x] **Live walkthrough recorded** — folio, "Seen live" (2026-12-24, one and two players).
- [ ] **Owner ✔** — pending.
