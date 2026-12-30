# 2026-12-30 — Share one tournament registration slot

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** The active flag is shared by RPS and Blackjack. Each cog keeps its own live registry.
- **Pointed to but didn't need:** No production fixtures or database access.
- **Discovered by hand:** RPS read the flag and then awaited default fee resolution. A concurrent Blackjack launch could slip in and lose the flag. Both startup sweeps could erase fresh registrations.
- **Decisions made alone:** Serialize the flag check and write per guild in the single worker. Release before sending to Discord. Preserve the existing flag schema and payment timing.
- **Flagged for maintainer:** Multiple active workers would need database arbitration. A lost flag-write acknowledgement can still leave a stale flag. Unknown channel creation responses require inspection.
- **🛠 Friction → guard:** Exercise both admission orders, interrupted waits, delayed fee resolution, startup overlap and transport errors. Recover known seats and use the existing cancellation path. Independent review and integrated CI pending.

## 📤 Run report

- **Did:** Prepared registration changes against 6153294a. **Outcome:** partial
- **Shipped:** No production change. Component for #2892 only.
- **Run type:** `manual`
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** Independent review and exact revision checks before release clearance.
