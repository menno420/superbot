# 2026-12-27 — The history page, reviewed and repaired

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · low · runtime bugfix
- **📍 Venue:** owner laptop, with the owner.

## ⟲ Previous-session review

It built the history page with every test green, and said itself that nothing was seen live. The page failed on every server with a
past: its database test only used rows that the new code had written. Improvement: a migration that copies rows needs a test that
reads those rows back through the page.

## What was done

- **The page opens.** The connection already turns JSONB into Python values and back. The first version did it twice, so copied rows
  could not be read. Migration 140 takes the extra layer off what was saved since.
- **"Changed again since, by …" names the right person.** Features, filters and the AI of one channel share a target.
- **An emptied text or list** goes back without a question about a change that nobody made.
- **Protection:** an undo on the website can not switch it off for one channel, like the Channels page.
- **A switch saved under the name of a cog** is found under its feature.
- **One odd row** is left out and logged; it does not take the page away.

## Context delta

- **Decisions made alone:** none that change how it works for the owner.
- **Known limit:** an undo looks first and saves then. Somebody who saves in the same few milliseconds is overwritten without a
  question; that change is in the history and can be put back.

## 🛠 Friction → guard

`test_what_was_there_before_can_be_read` (migration 139 on a real database), `test_values_with_an_extra_layer_are_made_plain_once`,
`test_who_changed_it_since_is_asked_for_the_same_choice`, `test_an_undo_does_not_switch_protection_off_for_a_channel`.

## 💡 Session idea

A small check after every deploy that opens each page of the control panel for a test server and says which one fails.

## 📤 Run report

- **Did:** the above.
- **⚑ Self-initiated:** none
- **⚑ Owner decisions needed:** none; the owner asked for message rules next (Q-0290)
- **↪ Next:** see it live, then `docs/planning/message-rules-words-and-styles-2026-12-27.md`.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
