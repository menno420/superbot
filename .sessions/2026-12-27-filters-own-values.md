# 2026-12-27 — A filter's own action and numbers per channel

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · low · feature build
- **📍 Venue:** owner laptop, with the owner.

## ⟲ Previous-session review

It put the staff log in plain words and asked the owner the two questions that were left. The words module was ready for this change
within a few lines. Improvement: its first full test run found a rule about looking up channels that a run of
`tests/unit/runtime/test_guild_resources_invariant.py` would have shown at once.

## What was done

- **Per place:** an action and numbers of its own for a channel or category, on the website and in `!automod`. Same rule as every
  choice per channel: the nearest one wins.
- **The line for the member:** a server's own words per filter, and a switch for all of them.
- **One audit line** per save, as JSON, so that the history page can put it back.

## Context delta

- **Decisions made alone:** Spam across channels and Repeated messages keep the server's numbers everywhere; the owner saw that in the
  question. The own seconds of a channel count for Spam only.
- **Decisions made alone:** when the own values can not be read, the server's values count. A filter must not stop for its exceptions.
- **Known limit:** the text is the same in the whole server.

## 🛠 Friction → guard

`test_the_own_seconds_count_for_spam_only`, `test_the_page_finds_the_nearest_value_the_bot_finds`,
`test_nothing_is_written_when_nothing_differs_or_one_value_is_wrong`.

## 💡 Session idea

Let the filters page show how often each filter did something this week, so numbers are chosen from facts.

## 📤 Run report

- **Did:** the above.
- **⚑ Self-initiated:** none
- **⚑ Owner decisions needed:** none
- **↪ Next:** history with undo.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
