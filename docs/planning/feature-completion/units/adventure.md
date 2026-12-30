# Adventure — completion certificate

> **Status:** `living-ledger` — per-unit completion certificate; updated as the unit is assessed /
> certified. Source + merged PRs win. System: [`../README.md`](../README.md).

> **Unit:** `adventure` · **Type:** game · **Family:** games
> **State:** ◐ assessed · **Assessed:** 2026-12-24 · **Certified:** —
> Source: `disbot/cogs/adventure_cog.py` · `disbot/views/adventure/` · `disbot/services/adventure/` ·
> `disbot/services/adventure_service.py` · `disbot/utils/db/adventure.py` (migration 122) ·
> folio `docs/subsystems/adventure.md`

## 30 December · Held candidate [#2882](https://github.com/menno420/superbot/pull/2882)

[Cloud evidence](../../../../.sessions/2026-12-30-qa30-recovery.md) for #2875. Live assessment remains open.

Three- and four-player fixtures cover the deadline racing a final choice after an unavailable guild recovers. Check My adventures as both a waiting player and one who voted, then after a pause. Preserve the unresolved original Mountain party. Use a separate party for combat, recovery and reward checks.

## 29 December · Held [#2879](https://github.com/menno420/superbot/pull/2879) in review for #2875

Source, automated fixtures and independent peer review on the [combined code](https://github.com/menno420/superbot/commit/20d343de8af288a56e94d1106129b69275113e69). See [handoff](../../../../.sessions/2026-12-29-qa29-deep.md) for evidence boundaries. No new live verdict.

The locked begin path could request another pooled connection for party training or a cold generated story. A deterministic two-person fixture exposed that second acquisition path. Reusing the transaction removes that dependency. No real pool exhaustion or live party state was inferred. Publication now checks thread state and membership before reserving a lobby.

- [ ] Recover the original Warrior and Mage through the invitation, thread, journal and history first. Use a separate party to test a cold restart, permissions lost during posting, a final choice near timeout, missed turns, combat and rewards. Never replay a real save for evidence.

## 29 December 2026 · Branch evidence and pending live checks

On d71d52fc two people joined The Sleeping Mountain as Warrior and Mage. The start is unknown. A separate worker deployment happened later. Inspect invitation, thread, My adventures and history before any new action.

[Candidate #2875](https://github.com/menno420/superbot/pull/2875) exercises those heroes with a changed vote, simulated restart and tie on memory and disposable PostgreSQL. Verify the waiting list, changed choice and explanation of a split outcome in Discord. Check cooperative contributions, combat, pause, recovery, completion and replay against the journal and rewards. Do not infer the original party status from fixtures.

Assessment remains open. See the [supervised handoff](../../../../.sessions/2026-12-29-qa29-cloud.md) and [live checklist](https://github.com/menno420/superbot/issues/2838).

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

## 29 December · [Cloud audit #2878](https://github.com/menno420/superbot/pull/2878)

1cb2cbb4 and 7e2937ca. A simulated simultaneous join of two lobbies filled four slots against a limit of three. Both joins now take the existing invitation lock before counting. A hero change does not consume another slot. The RPG database job now includes the button journeys. Check My adventures after leaving, changing heroes and competing for the last seat in disposable games only. Do not disturb the original party.

Source and fixture evidence only. See the [session](../../../../.sessions/2026-12-29-qa29-cloud-audit.md) for review and the held candidate for exact CI. Live verification and owner assessment remain open.

## 30 December · Cloud regression checks

[Candidate evidence](../../../../.sessions/2026-12-30-qa30-probes.md) · No live acceptance or status change. Synthetic three-player combat exercises interrupted training, duplicate final votes, rollback, restart and delivery failure. Check journal and active versus paused clocks when the last standing hero departs. Use a separate party for live acceptance.
