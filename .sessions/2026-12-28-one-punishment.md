# 2026-12-28 — One message is punished once

> **Status:** `in-progress`
> **Run type:** owner-directed

- **📊 Model:** opus-5.6 · low · bug fix
- **📍 Venue:** owner laptop, with the owner.

## What was done

- BUG-0044: a message that was edited while a filter removed it got two warnings and two log lines. Now one of each; details in
  the bug book. Reproduced offline, not seen live.
- Stands on #2763, which changes the same function. No setting, no migration.
