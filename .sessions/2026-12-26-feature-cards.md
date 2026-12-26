# 2026-12-26 — Feature cards, first version

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows). Both websites looked at locally, on made-up data.

## ⟲ Previous-session review

The plain-words session fixed the screens it had seen and left `/setup-hub` for later, in writing. It changed names screen by
screen; with the cards a name changes in one place. Improvement: before rewording several screens, ask where the word
should live.

## What was done

Step 3 of [the plan](../docs/planning/website-stages-ai-help-plan-2026-12-26.md).

- **`disbot/data/json/feature_cards.json`**: 48 cards with name, emoji, section, stage, text, the command to begin with and
  search words. The registry takes its name, emoji and description from it, the exporter gives it to both websites. The
  names that were in the registry, in `guide.json` and in `plain_settings.json` are gone from there.
- **Names** as the owner chose them (Q-0286), also in the titles and buttons of the bot's own screens.
- **Website:** four sections, a Trial label with the reason, and trial parts. Old section links still work. A feature that
  waits for the owner's signature has no stage there.
- **Panel:** the same names and the Trial label. **Help and search:** the same names, "Trial" behind the text, and Dutch and
  old names as search words.
- **Nothing is switched on or off.** What a stage does is step 8.

## Context delta

- **Needed but not pointed to:** a feature can also be a menu. "Card games" stays the title of the menu with Blackjack and
  Poker; the feature is called Poker. The card has a `menu` for that.
- **Decisions made alone:** Raid protection got 🚨, because it shared 🛡️ with Automatic filters; Giveaways 🎉 and Member
  counts 🔢 as in the panel.
- **Weak point:** the registry's `category` still exists beside the card's section. The bot uses it for lists and colours.
- **Not covered:** running text may still say karma or deathmatch, and commands keep their names.

## 🛠 Friction → guard

`tests/unit/utils/test_feature_cards.py` fails when a feature has no card, when a card begins with a command that does not
exist (six of the first 48 did), when a screen title uses an old name, or when a website has other cards than the bot.

## 💡 Session idea

Let `/whatsnew` and the site show "Poker is now Ready" by itself: compare the stages in `feature_cards.json` with those of
the last release when the changelog is exported.

## 📤 Run report

- **Did:** the above. No setting, right or switch changed.
- **⚑ Self-initiated:** none
- **⚑ Owner decisions needed:** signing features as Ready can begin; nothing waits for it.
- **↪ Next:** step 4, the changelog.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
