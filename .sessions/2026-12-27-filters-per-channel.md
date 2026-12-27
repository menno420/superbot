# 2026-12-27 — Automatic filters per channel

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows). The page walked through locally, also at 375 pixels wide.

## ⟲ Previous-session review

The session that planned this read the gaps in the code and said they were never tried. That made the first step clear: two
tests that failed. Improvement: a plan that names a gap can name the test for it too.

## What was done

Part 1 of [the plan](../docs/planning/filters-per-channel-and-reply-packs-2026-12-27.md). The owner said yes to a picture of the
page before it was built.

- **One answer** for the bot, the website and `!automod`: `services/message_filters.py`. Channel, then category, then server;
  a thread follows its channel.
- **The filters page** on the website and a panel behind `!automod`, for the message filters, blocked words and pictures.
- **What a filter does:** remove and warn, remove only, or only tell staff (`services/filter_actions.py`).
- **Edits** go through the message pipeline, so one edit is never punished by two filters.
- The member sees for ten seconds why a message went.

## Context delta

- **Discovered by hand:** choices per place needed no new table: `command_routing_policy` takes any name, and its readers only
  had to stop seeing the ones under `filter:`. The word filter kept its list in memory, so the website could not have changed it.
- **Decisions made alone:** staff are left alone only where the filters are switched on for the first time. The filters that look
  across channels do not count a channel where they are off. Pictures keep "remove and warn": their levels belong to the packs.
- **Not covered:** `!settings` in Discord still has the list "Channels the filters skip", next to the panel.

## 🛠 Friction → guard

`test_filters_page.py` compares the page with the bot on 300 random servers, and `test_a_channel_type_never_touches_a_filter`
fails when a ready-made type could switch protection off.

## 💡 Session idea

A "try a message" box on the filters page: type a text, pick a channel, and see which filter would catch it.

## 📤 Run report

- **Did:** the above.
- **⚑ Self-initiated:** none
- **⚑ Owner decisions needed:** none
- **↪ Next:** the reply packs, part 2 of the plan.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
