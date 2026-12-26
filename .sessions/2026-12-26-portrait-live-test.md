# 2026-12-26 — Portrait trial, seen live

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · live test and bug fix
- **📍 Venue:** owner laptop (Windows)

## ⟲ Previous-session review

It fixed the page for a server without AI, and asked the owner before changing that server. Improvement: the tests for a
report looked at the next card, never at the one somebody was looking at.

## What was done

The [portrait trial](../docs/operations/ai-image-generation.md#portraits-for-member-cards-trial) from start to finish in
the Showcase server. One flaw: the bot said the portrait was hidden while the reported card still showed it. That card is
drawn again now.

## Context delta

- **Discovered by hand:** a posted card is a picture in a message; no later choice changes it.
- **Decisions made alone:** three pictures were enough of the five allowed; the AI there went back to off.
- **Weak point:** the repaired report has tests but was not seen live; that needs the AI on again.

## 💡 Session idea

Let staff delete the reported card's message from the staff view.

## 📤 Run report

- **Did:** live test, one fix.
- **⚑ Self-initiated:** none
- **↪ Next:** the owner decides whether portraits open to other servers.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
