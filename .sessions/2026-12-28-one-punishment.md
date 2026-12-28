# 2026-12-28 — One message is punished once

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** opus-5.6 · low · bug fix
- **📍 Venue:** owner laptop, with the owner.

## ⟲ Previous-session review

The matcher session and the word lists session started on the same function without knowing it; reading the other checkout showed it
in time. Improvement: push the claim file before the first edit, because an unpushed branch is invisible to everybody else.

## What was done

- BUG-0044: a message that was edited while a filter removed it got two warnings and two log lines. Now one of each; details in
  the bug book. Reproduced offline, not seen live.
- An independent review found that several waiting events all acted after a failed removal. Only one tries again now.
- Opened after #2763, which changed the same function. No setting, no migration.

## Context delta

- **Decision made alone:** a second event waits for the first removal instead of giving up, so a failed removal can be tried again.
- **Not changed:** a member who deletes their own message just before the bot does still gets the log line and the warning.

## 🛠 Friction → guard

The tests hold two overlapping events, a removal that fails, and one that is stopped halfway.

## 💡 Session idea

Count in the health view how often a second event was held back, to see whether this happens in the real servers at all.

## 📤 Run report

- **Did:** one punishment per message · **Outcome:** shipped
- **⚑ Self-initiated:** found in the message flow review the owner asked for
- **⚑ Owner decisions needed:** filter forwarded messages too (BUG-0045)
- **⚑ Owner manual steps:** none
- **↪ Next:** BUG-0045 after a yes; then step 4 of the message rules plan, which also needs a yes.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
