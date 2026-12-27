# 2026-12-27 — The history page, with undo

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · low · feature build
- **📍 Venue:** owner laptop, with the owner.

## ⟲ Previous-session review

It gave a channel its own filter values and reported each save as JSON, which made putting one back simple. It added more settings
than one list in Discord can hold, and only the whole suite showed that. Improvement: run `tests/unit/views/test_settings_reach_all.py`
whenever a setting is added.

## What was done

- **Found first:** settings and the channels of features were stored with old value, new value, person and time. Features and filters
  per place, and blocked words, only left a line in the staff log. Where the AI answers left nothing.
- **One table**, `change_history`. The two older tables are copied into it once, so it does not start empty.
- **Undo** gives the old value to the owner of that choice, which asks for the rights again.
- **Changed since:** the page says what it is now and who did that. Agreeing counts only for what was shown.
- **Nobody had chosen** can come back too: `SettingsMutationPipeline.clear_value`.

## Context delta

- **Decisions made alone:** where the AI answers now also gives a line in the staff log, like every other choice.
- **Decisions made alone:** a channel that only the bot's owner chooses is shown, without Undo.
- **Known limit:** the Help menu, setup, tickets and roles are not in the history yet.

## 🛠 Friction → guard

`test_a_change_since_is_said_first_and_only_that_one_is_agreed_to`, `test_the_demo_and_a_real_server_have_the_page` (a name of the
page's frame broke the addresses), `test_a_change_is_kept_put_back_and_put_back_again` on a real database.

## 💡 Session idea

Put a whole evening back at once: choose a moment, see what that changes, and say yes.

## 📤 Run report

- **Did:** the above.
- **⚑ Self-initiated:** none
- **⚑ Owner decisions needed:** reply packs before or after the page for roles and channels
- **↪ Next:** what the owner answers to that.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
