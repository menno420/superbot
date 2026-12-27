# 2026-12-25 — Lost bets, the full inventory and old buttons

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · bug fix
- **📍 Venue:** Windows laptop

Game bugs found by an audit; a second reviewer tried to disprove each one and could not. PR #2649.

- One open bet per player, channel and game (`WagerAlreadyOpenError`). A second bet overwrote the first row and its coins were
  gone, also without a double press: accept two challenges one after the other. Checked on a real Postgres with two bets at once.
- Accept, Decline and the timer claim a challenge once (`SettleOnceMixin`).
- `LeavesNewScreensAlone` (views/base.py) holds the check `BaseView` already had, for the three result screens that are no `BaseView`.
- The inventory opens with every kind of item, the vault names its price, the treasury has one way back.
- Blackjack asks whether a member wants challenges, and a sign-up from a private menu is public.
- Left for the owner: in a blackjack duel the second player sees the first one's result before choosing.
- Not yet tried in Discord.

## 💡 Session idea
A test that presses every "Accept" in the bot twice at the same moment, as `test_payouts_take_turns.py` does for payouts.

## ⟲ Previous-session review
The commands session (#2647) fixed the invisible blackjack challenge in the same hour this audit found it. Reading main again
before building saved doing it twice.
