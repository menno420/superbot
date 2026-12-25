# 2026-12-25 — The monitor says which check failed

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · bug fix
- **📍 Venue:** owner laptop (Windows), the Discord app as the owner and Chrome as an ordinary member

## Done

- The monitor switched between Healthy and Degraded all day and only said "Consistency". It names the check now.
- Seen live: an adventure on a second server with AI and one without (B6), no false outage message (D2), and an
  adventure where the bot may not make threads. The channel permission changed for that is back as it was.
- Results are in the [test round](../docs/planning/test-round-plan-2026-12-24.md).

## ⟲ Previous-session review

The monitor was built to hide raw findings, which is right, but it also hid the name of the check. Nobody could act on it.

## 💡 Session idea

Count a broken channel choice for the last hour instead of since the start, so Degraded ends when the cause is gone.
