# 2026-12-21 — live test 3, batch 3: configuration that agrees with itself

> **Status:** `complete`
> **Run type:** owner-directed fix

- **📊 Model:** claude · high · runtime bugfix
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXYbLXWiVb3EqmWMeDH](https://claude.ai/code/session_01QRypXYbLXWiVb3EqmWMeDH) · "SuperBot P1 fixes from live test"

## Order

Owner: fix the findings from ChatGPT's third live test in three batches. This is batch 3,
*"Configuration consistency"* (all P2): time roles against Diagnostics, the Word Chain manager
after a delete, the setup wizard on a server that is already set up, and the reaction-role
message picker.

About to: make each screen show what the bot actually uses.

## Done

- **Time Roles lists the roles the engine uses.** XP-only rewards share the table with a day
  count of 0, so "Ocean" showed at "0 day(s)" here and was missing from Diagnostics. The panel,
  Diagnostics and the engine now ask one function (`role_automation.is_time_tier`).
- **A role with both rules says how they combine:** "30 days **or** level 10, whichever comes
  first" in Time Roles, "or after 30 days in the server" in XP Roles.
- **Found on the way:** a *paused* XP reward counted as a time role from day 0, so the next role
  check would have handed it to every member. It is now left alone. A role that is also a level
  reward, paused or not, is never taken away for lack of days.
- **The Word Chain manager refreshes** after deleting a chain and after setting or clearing a
  limit, the way creating one already did.
- **The setup wizard shows what is already set up.** The log step starts from the current
  channels and activity switches; the help-desk step from the current staff role and transcript
  channel. Before, saving made a second `#mod-log` / `#server-log` pair, and "Save chat logs to:
  none" hid a transcript channel that stayed in use. If that channel is public, saving now asks.
- **The recent-message picker names embed messages** by title, else author, text or first field,
  instead of "[embed]".

## Known limits

- Nothing in the bot can clear a transcript channel once set, only change it: the wizard, the
  ticket panel and `!ticketsetup` all skip an empty choice (unchanged; reported to the owner).
- Only the log and help-desk steps are filled in; the report named those two.

## Verification

- `test_live_test_3_configuration.py`, `test_setup_shows_saved_config.py` (one case on real
  Postgres), new cases in `test_reaction_panel_message_picker.py`.
- Full suite: 14,664 passed, 0 failed. `check_architecture.py --mode strict` and mypy exit 0.
- Not tested in Discord itself: needs the next live test.

## Review

- **Codex round 1, on e7ee1db: no major issues.** Asked to look at role granting and at what
  running setup again can save.
- **Codex also ran on `01651ec`** (the finished card), unasked: no major issues. *(Corrected
  2026-12-22: this line first said there was no second round.)*

## 💡 Session idea

**Idea:** render every configuration panel twice in tests, once from an empty server and once
from a fully set-up one, and fail when a set-up value isn't on the screen.
**Why:** the wizard, Time Roles and Word Chain bugs were all the same shape: a screen that did
not show stored state. Recorded here only.

## ⟲ Previous-session review

Batch 2 fixed switches that were only read when something started. This batch is the display
side of the same problem: the stored value was right and the screen was not.
