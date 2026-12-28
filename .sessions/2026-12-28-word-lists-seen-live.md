# 2026-12-28 — Named word lists, seen live

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** opus-5.6 · low · docs only
- **📍 Venue:** owner laptop, two test servers in Discord and the live control panel.

## ⟲ Previous-session review

The card of the build said "shipped" while only tests had shown it. This card adds what was seen. Improvement: check before
planning a live test that the test account may do each step. MennoTest420 is no staff on SuperBot Test 2026-12-21.

## What was done

- Word lists (#2763) and the matcher repairs (#2762) tried live. Nothing had to be repaired. What was and was not seen is in step 3 of
  [the plan](../docs/planning/message-rules-words-and-styles-2026-12-27.md).
- The settings of both servers were put back and the test lists deleted.

## Context delta

- **Undo is only on the website**, for every kind of change. In Discord a list can be made, changed and deleted, not put back.
- **The line for the member** needs "Tell member". It was off on the test server, which first looked like a bug.
- **MennoTest420 owns** SuperBot UX Test A and B, so the website can be tested there without the owner's account.

## 🛠 Friction → guard

None: the wait was for a free test server, not for code.

## 💡 Session idea

The form for a list asks for the member's line even when "Tell member" is off. One sentence there would say that nobody reads it.

## 📤 Run report

- **Did:** the live test · **Outcome:** shipped
- **⚑ Self-initiated:** none
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **↪ Next:** ready-made sets (step 4 of the message rules plan).

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
