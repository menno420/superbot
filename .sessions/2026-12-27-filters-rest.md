# 2026-12-27 — The rest of the automatic filters, and a staff log in plain words

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · low · feature build
- **📍 Venue:** owner laptop, with the owner.

## ⟲ Previous-session review

It put the owner's order for the website in the plan, with a list of what was only tested. That list made this session's live test
quick to plan. Improvement: say per line who can test it, because two of them need a second account.

## What was done

- **Live test first**, on the owner's test server with his test account. All of it did what the tests said.
- **The staff log** has plain words and a color per category. `services/change_words.py` turns a recorded change into words.
- **`!automod`** also changes what a filter does, its numbers, and whether staff are left alone.
- **One name:** Caps, everywhere.
- **Choices of a deleted channel** are dropped when it goes, and at the start of the bot for what was missed.

## Context delta

- **Discovered by hand:** a bot that is Administrator can always remove a message, so "could not remove" needs its other rights
  switched on and Administrator off for a moment. Both were put back.
- **Discovered by hand:** Discord shows an existing invite again instead of making a new one. Look at its uses before deleting it.
- **Fixed on the way:** the card for a bulk cleanup showed the channel as if it were a member.
- **Decisions made alone:** the number of a member stays on the card of a kick or a ban, because `!unban` asks for it.

## 🛠 Friction → guard

`test_the_names_of_settings_are_those_of_the_control_panel`, `test_one_filter_has_one_name`,
`test_every_filter_fits_on_the_screen_with_a_way_back`, `test_choices_of_deleted_channels_go`.

## 💡 Session idea

Let the history page use the same words as the staff log, so a change reads the same in both places.

## 📤 Run report

- **Did:** the above.
- **⚑ Self-initiated:** none
- **⚑ Owner decisions needed:** none
- **↪ Next:** actions and numbers per channel (he said yes, picture first), then history with undo.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
