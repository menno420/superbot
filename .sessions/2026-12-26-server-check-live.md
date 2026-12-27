# 2026-12-26 — the new setup screens, seen live

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · bug fix
- **📍 Venue:** Discord desktop as owner, Chrome as test member, Showcase server only

## ⟲ Previous-session review

The build session tested that the fix button goes to the problem, with a spam filter as the only example. The first real
server had another problem first. Improvement: test a "go and fix it" button once for every kind of problem.

## What was done

Looked at #2700 and #2701 live without applying anything. Fixed what it showed: a missing permission is explained instead
of opening settings, the channel card adds up the categories it cannot draw, and level-up messages are called that.

## Context delta

- **Discovered by hand:** `discord://-/channels/<server>/<channel>` opens a channel in the desktop app.
- **Not covered:** applying the draft, a partial failure, a phone.

## 💡 Session idea

Let a server owner run the check for a permission before granting it: "what would work if I allow this?"

## 📤 Run report

- **Did:** live check and four small fixes.
- **⚑ Self-initiated:** none
- **↪ Next:** row 5, What's new.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
