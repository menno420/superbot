# 2026-12-27 — Automatic filters: what the live test found

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · bug fix
- **📍 Venue:** owner laptop, a test server in Discord and the live control panel.

## ⟲ Previous-session review

Its tests asked whether a filter works where it is on. None asked what a member reads when it does. The live test showed at once
that the reason was wrong. Improvement: for a rule with a sentence for members, test the sentence together with the case.

## What was done

- **Spam across channels** counted messages that were all in one channel. It now needs two channels. This was so since July, and
  mattered more once Spam could be off for one channel.
- **The staff log** says in which channel a message was removed.
- **`!automod`:** a category is shown as one, and "same" names what it goes back to.

## Context delta

- **Seen live:** every message filter and blocked words, for the server, one channel, a category, a thread and after an edit;
  staff filtered and left alone; the three actions; a deleted channel; a member without rights. Pictures were not switched on.
- **Decisions made alone:** the filter gets milder for servers that use it. It now does what its name and text always said.

## 🛠 Friction → guard

`test_a_burst_in_one_channel_is_left_to_the_filter_for_one_channel`.

## 💡 Session idea

A choice for a channel that was deleted stays in the database, unseen. A small cleanup when a channel goes would keep it tidy.

## 📤 Run report

- **Did:** the above.
- **⚑ Self-initiated:** none
- **⚑ Owner decisions needed:** none
- **↪ Next:** the reply packs.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
