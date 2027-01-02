# 2027-01-02 — Log preset screen keeps Back to step

> **Status:** `complete`
> **📊 Model:** Claude

A tester lost "Back to step" after picking a log preset; the screen also named a Check changes button it
did not have and used internal wording. Owner: "Fix it now" (all three, check other screens).

## Decisions made alone

- The preset buttons change colour in place; the view is no longer rebuilt.
- Inside the wizard the screen has no Cancel: "Back to step" is the way out.
- The reply carries its own Check changes button.

## Verification

- Setup and shared-log tests, ruff, mypy, architecture and consistency checks pass.
- Searched `disbot/views/setup` for `clear_items()`: only this screen and the main wizard view, which
  builds its own Back.

## Context delta

- Needed but not pointed to: `wizard_nav.render_step_detail` adds Back to the section's view.
- 🛠 Friction → guard: the new test holds that picking a preset keeps every button.
- ⚑ Self-initiated: none.

## ⟲ Previous-session review

PR #3027 walked the setup without pressing through a Choose screen, so this was missed.

## 📤 Run report

- Did: fixed the log preset screen.
- Outcome: this PR.
- Run type: owner-directed, live.
- ⚑ Owner decisions needed: none.
- ⚑ Owner manual steps: none.
- ⚑ Self-initiated: none.
- ↪ Next: live check on the test server.

💡 Session idea: a test that opens every step's detail view and presses each button, asserting Back stays.
