# 2026-12-22 — the Bloons import looks at the events people play now

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · high · bug
- **📍 Venue:** owner laptop (Windows)

## Order

Owner: fix the hourly failure of the races and bosses import (`parse_exception`).

## Cause

The index pages were fine. The API lists events weeks ahead, newest first, and the import looked closer at the
first three to five of them: all still to come. Their leaderboards answer "No Scores Available", which counted as
a failure and stored the page each time. The event running now was sixth in the list, so its leaderboard and its
rules were never fetched. The same order kept the running odyssey out.

## Done

- What runs now goes first, then what is closest to now. Leaderboards only for events that have begun.
- "No Scores Available" is an empty leaderboard, not a failure. Any other refusal still fails, with its reason.
- The log line names the page that failed and why.
- Run against the real API: 24 pages for races, bosses and odyssey, none failed.
