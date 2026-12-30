# 2026-12-30 — Synchronize member-facing role names

> **Status:** `complete`

## Change and verification

The coordinator observed a renamed role retain its prior button label after a count refresh. Published labels and private rosters now follow the saved role ID. The saved editor revision stays intact. A replacement with the same name is a different target. Names that collide in a button's width carry the role ID. The existing per-guild debounce and per-post reservation handle renames and deletion alongside counts. Recovery checks all posted menus.

Read-only comparison confirmed the original publisher stored a name snapshot while the old refresh replaced only the embed. Added regression tests for renamed buttons, an uncounted dropdown, private roster, duplicate prefixes and deleted targets. GitHub connector only. Check the latest CI and independent review on #2889 before integration. No local execution or live verification by this session. Independent review found a rename could arrive before message linkage. Recheck labels after send and repost, and repair delayed cache arrivals on role creation. A third role named like a suffixed duplicate must also stay distinct. Added a delayed-send regression and collision fixture. No migrations or shared QA resources. Claims checked via indexed search, visible branches and PRs, which cannot exclude unpublished work. The adjacent role command work uses separate cog methods.

## Context delta

- **Previous session review:** The recovery card correctly separates publication from delivery. Reuse its same-message check for renamed roles.
- **Needed but not pointed to:** Counter updates have their own presentation path.
- **Pointed to but didn't need:** No release operations for this branch.
- **Discovered by hand:** The editor compares IDs and emoji, while its revision hash includes stored option labels.
- **Decisions made alone:** Leave saved labels untouched and render current names at presentation time.
- **Flagged for maintainer:** A Discord edit failure can delay updates until a subsequent rename or reconnect. Check both clients after an authorized release.
- **🛠 Friction → guard:** Exercise a role rename and member change in one window and assert that the original ID remains actionable.
- **Grooming and new idea:** Extend the shared count scenario to name changes. A future diagnostics check could report stale controls when a post is already fetched, without a new polling loop.
- **📊 Model:** gpt-6

## 📤 Run report

- **Did:** Corrected stale menu names · **Outcome:** partial
- **Shipped:** #2889 staged for coordinated review
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** Coordinator to verify integration, release clearance and live checks on the original posts.
