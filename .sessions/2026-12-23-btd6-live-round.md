# 2026-12-23 — Bloons answers: what the live test found

> **Status:** `complete`
> **Run type:** owner-directed fix

- **📊 Model:** claude · opus-5.6 · high · fix
- **📍 Venue:** owner laptop (Windows)

## Done

- 32 questions asked live after PR #2531. Farm income, paragon requirements, boss time, DDTs and lists
  were right. The misses are in `docs/health/bug-book.md` (BUG-0033) and fixed here.
- Fixed answers: price of any crosspath, range, what is known about DPS, most and least expensive
  upgrades, one game mode, the best farm, the cash of a round, the current and next event.
- The events page shows running events, and the next one of each kind apart.
- Corrected Bloons data goes live at boot (Q-0277).
- `!aireview resolve` takes several numbers.

## Open

- A second live round, and the list of features to switch on by default.

## Enders

- **💡 Session idea:** a nightly run of the wide question set against the fixed answers, so a data
  refresh that changes an answer shows up as a diff.
- **⟲ Previous-session review:** PR #2531 was called done before its data was served. The drift warning
  in the boot log said so; read the first boot log before the first live question.

## Context delta

- **Discovered by hand:** the AI cooldown is 30 seconds per member per server and was silent.
