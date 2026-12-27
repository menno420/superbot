# 2026-12-27 — The website and the control panel, read as a visitor

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · low · bug fix
- **📍 Venue:** owner laptop, the live website and control panel.

## ⟲ Previous-session review

It changed the words of one page after the owner misread a button. He then asked for the same look at the whole site. Reading
every page as somebody who does not know the bot found eight things that tests had not. Improvement: do this walk after each
larger change of the site, not once a year.

## What was done

- **Search in the panel** finds the filters by the names of what is on their page.
- **Setup, Your staff:** the choice that the text speaks about is there now.
- **The AI setting** showed "deterministic" as chosen when nobody had chosen. It now says "The bot's usual choice".
- **Trials** are marked on the Games page and on the page of a game.
- **`/commands`, `/features`, `/changelog`, `/status`** lead to the visitor site. Their templates and tests are gone.
- **The Help menu list** tells a whole menu from a feature, and leaves UX Lab out.
- **`!automod`** is described as it is now; the demo link of the filters opens their own page.
- **Wording:** "None: …" where somebody picks None, and "staff are".

## Context delta

- **Discovered by hand:** `ai_default_provider` has an `unset_label` in the bot; `/control/settings/current` does not send it,
  so the website took the default of the setting for the choice. `plain_settings.json` now carries the words under `""`.
- **Decisions made alone:** the four old pages were kept as a fallback without JavaScript. The owner said yes to sending people
  on, so that fallback is gone.

## 🛠 Friction → guard

`test_a_choice_never_shows_a_builders_word`, `test_an_ai_nobody_chose_is_not_shown_as_a_choice`,
`test_a_search_in_the_panel_finds_the_filters`, `test_an_old_page_leads_to_the_same_page_of_today`.

## 💡 Session idea

The website cannot put the AI setting back to "The bot's usual choice" once somebody chose; Discord can. Let the control API
clear a setting.

## 📤 Run report

- **Did:** the above.
- **⚑ Self-initiated:** none
- **⚑ Owner decisions needed:** opening the "Report a problem" form needs a database (hosting).
- **↪ Next:** the rest of the filters list.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
