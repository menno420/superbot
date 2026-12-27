# 2026-12-27 — Message rules: the map and a recommendation

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** opus-5.6 · low · investigation
- **📍 Venue:** owner laptop, with the owner.

## ⟲ Previous-session review

Its plan had a good first table, checked in the code. It missed that `!cleanuphistory` only does the exact pass, and that long lists
make the bot wait. Improvement: measure a hot path before planning more work on it.

## What was done

The map of every place that matches, removes or reposts messages, Discord's present AutoMod limits, costs, a recommendation and an
order, in `docs/planning/message-rules-words-and-styles-2026-12-27.md`. A picture went to the owner in chat. No code changed.

## Context delta

- **Discovered by hand:** strict matching takes about 0.3 seconds per message with 1,000 words, because the pattern caches overflow.
- **Decisions made alone:** none that change how it works; the recommendation waits for the owner's yes.
- **Known limit:** costs are estimates, and the timing comes from one laptop.

## 🛠 Friction → guard

None shipped. Step 1 should bring a test that a list of 1,000 words stays fast.

## 💡 Session idea

A meter for each message stage that warns when one takes longer than 50 ms, so a slow list shows before members notice.

## 📤 Run report

- **Did:** mapped message handling and wrote a recommendation · **Outcome:** shipped
- **Shipped:** documentation only
- **⚑ Self-initiated:** none
- **⚑ Owner decisions needed:** a yes to the picture, and to the cost before any paid AI call
- **⚑ Owner manual steps:** none
- **↪ Next:** after his yes, step 1 of the order in the plan.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
