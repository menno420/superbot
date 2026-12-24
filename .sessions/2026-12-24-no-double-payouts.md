# 2026-12-24 — the test round, part A: no double payouts

> **Status:** `complete`
> **Run type:** owner-directed test round

- **📊 Model:** claude · opus-5.6 · low · runtime
- **📍 Venue:** owner laptop (Windows), fresh clone, throwaway local Postgres

## Done

- Shown first in a test on a real database: two presses at once paid twice for eggs and ore, charged twice for one hen,
  vault level or rod, and `!pay` five times at once made 100 coins out of nothing.
- `utils/member_turns.py`: `@one_at_a_time` lets one member do one thing at a time. On every farm, mining, fishing and
  creature action that writes.
- `services/earning_service.py`: the daily and a job, once, for the command and the button (they were two copies).
- `economy_service.debit` and `transfer` decide and take in one statement.
- Blackjack alone: the stake is taken at the deal, given back after a restart, and time running out means you stand.
  Before, walking away or giving your coins to a friend halfway made a lost hand free.
- Blackjack duel: a hand no longer also pays against the dealer, on top of the pot.
- Rock, paper, scissors: one press plays, and only while the bet is still in your wallet.

## Checks

- `tests/unit/services/test_two_presses_at_once.py` on Postgres, `tests/unit/invariants/test_payouts_take_turns.py` over
  the whole bot, the full unit suite, mypy, `check_quality.py --check-only`, architecture strict.
- The Postgres tests are skipped in CI, which has no database. The invariant test does run there.

## Left open

- Trying it live in #qa-proof. The chicken farm's rewards come next.

## Context delta

- **Discovered by hand:** the pool has ten connections, so a database lock that is held while the action asks for more
  connections could block the bot. There is only one bot process, so a lock in the process is enough.

## Decisions made alone

- When the time of a blackjack hand is up you stand, instead of losing the stake.

## 🛠 Friction → guard

A payout that forgets its turn now fails `test_payouts_take_turns.py`, also when a button moves coins by itself.

## 💡 Session idea

A Postgres in CI, so the row tests stop being skipped there: these bugs were invisible to 15,000 tests with mocks.

## ⟲ Previous-session review

It read the farm mistake in the source and wrote down "look for the same shape in other payouts". That line found the
other eight. Improvement: write such a line for every kind of bug, not only the bug.

## 📤 Run report

- **Did:** every payout pays once · **Outcome:** shipped
- **Shipped:** #2610
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** a chicken farm that is worth playing, then the rest of the test round
