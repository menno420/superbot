# 2026-12-26 — One changelog for the bot and the website

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows). The website looked at locally, also at 375 pixels wide.

## ⟲ Previous-session review

The feature-cards session put names and stages in one place, and this step needed no copy of either. It ran the whole test
suite twice where the affected folders would have shown the same. Improvement: `check_quality.py` could offer the tests of
the changed files first, with the whole suite left to CI.

## What was done

Step 4 of [the plan](../docs/planning/website-stages-ai-help-plan-2026-12-26.md), as the owner chose it in Q-0286.

- **`docs/bot-changelog.md`** stays the one hand-written list. The line under a title now also says bot, website or both, and
  which features. All 63 entries of December have it; older ones may lack it.
- **Website:** a filter for bot and website next to the one for the kind of change, a mark on news for staff, the whole
  text, links to the features with their Trial label, and the latest news on the page of a feature.
- **`/whatsnew`:** the whole text and the names of the features. A post in a channel stays short. News for everyone about
  only the website is left out in Discord.

## Context delta

- **Discovered by hand:** only two entries had more than one paragraph, and one of them lost five points everywhere.
- **Decisions made alone:** the internal console keeps its four fields. The control panel counts as website.
- **Not covered:** `/whatsnew` was not pressed in Discord; tests check that every item fits.

## 🛠 Friction → guard

`test_changelog_labels.py` fails when a December entry says no place or feature, names an unknown one, or when the
committed data differs from the changelog.

## 💡 Session idea

A link to one news item (`#/changelog/2026-12-26-…`), so a post in a channel can lead to the whole text on the website.

## 📤 Run report

- **Did:** the above.
- **⚑ Self-initiated:** none
- **⚑ Owner decisions needed:** none
- **↪ Next:** step 5, the login of the control panel. It needs about 15 minutes of the owner.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
