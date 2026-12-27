# 2026-12-27 — One switch per feature

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows). The page looked at locally, also at 375 pixels wide.

## ⟲ Previous-session review

The session that opened the panel tried it on a real server and noticed there that switches disagreed; the demo hardly showed
it. Improvement: look at a new panel page with a real server's choices, not only with the demo's.

## What was done

Step 6 of [the plan](../docs/planning/website-stages-ai-help-plan-2026-12-26.md). The owner agreed how it behaves: switch it on,
say what is missing, and offer Fix it.

- **One list** on the server page: features by section, each with one switch and its settings. Before there were two lists.
- **One place in the bot**, `services/feature_switch.py`: which setting is a feature's switch, and what a press writes. An old
  "off" for the commands goes when somebody switches the feature on.
- **What really happens:** filters, the log, Welcome and Member counts went on while the second switch said Off. The list now
  says On, and that the commands are off.
- **No stored choice changes** until somebody presses a switch.

## Context delta

- **Discovered by hand:** eleven features have a main setting (Giveaways too), and `STAGE_FEATURES` leaves protection out on
  purpose, so the routing never stopped it.
- **Decisions made alone:** a feature that nobody touched and that misses a channel says "not finished" in its row, but is not
  in "Needs your attention". Switching off changes the setting only, so its commands stay in Help.
- **Not covered:** Discord's own settings pages keep their wording. "Features per channel" there is a different choice.

## 🛠 Friction → guard

`test_no_feature_gets_a_second_switch_again` fails when a new feature has a main setting that the list does not know.

## 💡 Session idea

The Channels page could show the same "not finished" line for a channel type whose feature is off for the whole server.

## 📤 Run report

- **Did:** the above.
- **⚑ Self-initiated:** none
- **⚑ Owner decisions needed:** none
- **↪ Next:** step 7, history and undo; the owner's reply packs need his choices first.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
