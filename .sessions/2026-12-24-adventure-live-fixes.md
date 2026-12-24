# 2026-12-24 — adventures: played live, and what that found

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · bug fix
- **📍 Venue:** owner laptop (Windows)

## Order

*"test yourself in discord either in the desktop app or the chrome extension, both are logged in."* Follow-up of
`2026-12-24-adventure-engine.md` (#2573).

## Done

- Played live with one and with two accounts. The list is in `docs/subsystems/adventure.md`, "Seen live".
- Two findings of the Codex review of #2573, both real: a refused edit of the invitation was never tried again,
  and a double press on **Post the invitation** could post two.
- Wording found by playing: an old page kept its clock and "Waiting for", "helped by the the guardian's true
  name", "are playing" for one player, and "Special move" where the name of the move says more.

## Checks

- A test for each behaviour fix; the two for the review findings fail on the old code.
- The adventure tests on memory and on a real Postgres.

## Context delta

- **Discovered by hand:** Discord's desktop app refuses background clicks on message buttons, so a second player
  needs full-screen control. A second browser profile would be quicker.

## ⚑ Self-initiated

Nothing beyond the order.

## 💡 Session idea

A **stale-text check** for painters: a test that turns a page and looks for words that are only true now ("ends",
"waiting", "your turn") on every message that lost its buttons. Other games with a clock can have the same flaw.

## ⟲ Previous-session review

It wrote "Results come in the folio" instead of claiming a live test it had not done, which made this follow-up
easy to find. It could have read its own old pages once in a fake Discord: that flaw needed no live server.
