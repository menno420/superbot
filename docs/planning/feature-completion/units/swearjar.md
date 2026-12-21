# Swear jar — completion certificate

> **Status:** `living-ledger` — per-unit completion certificate; updated as the unit is assessed /
> certified. Source + merged PRs win. System: [`../README.md`](../README.md).

> **Unit:** `swearjar` · **Type:** server-fn · **Family:** community
> **State:** ◐ assessed · **Assessed:** 2026-12-21 · **Certified:** —
> Source: `disbot/cogs/swearjar_cog.py` (commands, Help hook) · `disbot/cogs/swearjar/`
> (`schemas.py`, `stage.py`) · `disbot/services/swearjar_service.py` · `disbot/services/swearjar_config.py`
> · `disbot/utils/db/swearjar.py` (migration 106) · `utils.text_obfuscation.count_word_hits` · folio
> `docs/subsystems/swearjar.md`

> Built 2026-12-21 at the owner's request ("different features like the swear jar"). Counts each
> member's swearing per server, reacts 🫙, optional coin fine. Off by default per server. The other
> bot it was modelled on ("SwearJar" on top.gg) could not be opened (403); designed from the owner's
> intent.

## Rubric (server function)

### A. Functional completeness
- [x] **Core promise delivered** — counting stage, `/swearjar show|reset`, `!swearjar`.
- [ ] **Every best-in-class sub-option exists** — deferred: per-word stats, a weekly "swear of the
      week" post, spending the jar's coins (pay-out / donate to the treasury).
- [x] **Failure modes honest** — jar off shows a footer saying where to turn it on; a failed fine or
      reaction never loses the count.
- [x] **Restart-safe** — every count is a DB row; nothing lives only in memory.

### B. Reachability & UI
- [ ] **A command panel exists** — jar embed only (no interactive panel).
- [x] **Reachable every natural way** — slash, prefix, Help hook, Community hub child.

### D. Authority & safety
- [x] **Authority** — reset needs Manage Server (or bot owner); show is open.
- [x] **Mutations through a seam** — `swearjar_service.record/reset`; reset audited; fines through
      `economy_service.debit`.
- [x] **No pings / no quoting** — `AllowedMentions.none()`; only counts are shown.

### E. Configuration
- [x] `SWEARJAR_CONFIG_SCHEMA` — `enabled` (off), `use_default_words` (on), `extra_words`, `fine`
      (0–1000, 0), `react` (on).

### G. Tests & evidence
- [x] **Behavior tests** — `tests/unit/cogs/test_swearjar.py`.
- [ ] **Live walkthrough recorded** — pending.
- [ ] **Owner ✔** — pending.

## Punch-list
1. Live walkthrough in a test server (turn on → swear → 🫙 → `/swearjar` → reset).
2. Owner: which words count (built-in list vs only your own) and whether to fine coins.
