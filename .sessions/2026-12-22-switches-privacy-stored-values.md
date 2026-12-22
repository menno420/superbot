# 2026-12-22 — switches that switch off, private text that stays private, forms that show what is stored

> **Status:** `complete`
> **Run type:** owner-directed fixes and tests

- **📊 Model:** claude · high · runtime bugfix
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXXLN6VBJ5djgAyRq4r](https://claude.ai/code/session_01QRypXXLN6VBJ5djgAyRq4r) · "SuperBot and repo order continuation"

## Order

Owner, step 4 of fleet-manager's `docs/prompts/2026-12-22-superbot-and-repo-order-continuation.md`:
*"Turn the bug classes the live tests keep finding into tests; fix what they uncover."*

## Done

Three tests, each asking one question of the whole bot, and what they found.

- **Does the "enabled" switch stop the feature?** (`tests/unit/invariants/test_enabled_switches.py`)
  - **The AI switch only stopped chat replies.** Setup suggestions and the BTD6 explanations never
    looked at it, though its help text promises "no AI feature runs". The gateway every AI request goes
    through now checks it, and a switch it cannot read counts as off. Setup then uses the built-in rules.
  - Seven help texts now say what keeps running when their switch is off.
- **Can everyone read the channel this private text goes to?**
  (`tests/unit/invariants/test_private_text_destinations.py`)
  - **The starboard copied messages out of private channels.** Three stars on a ticket or staff message
    posted its text and picture on the public board. It now posts only what every board reader could
    already see, and says so where it is set up. An old channel permission for someone who left the
    server no longer makes that check refuse a public channel.
  - The security alert channel gives the same "everyone can read this" warning as the log channels.
- **Does the form open on what is stored?**
  (`tests/unit/invariants/test_forms_open_on_stored_values.py`)
  - **Running setup again undid choices.** "Where can people use commands?" opened on "Anywhere", so
    saving it untouched lifted a server's channel limit. The spam step switched the caps filter back on.
    All eight steps now read what the server has.
  - **Fourteen pop-up forms opened blank.** Changing an AI channel rule's mode dropped its level and
    cooldown; changing a paused level reward switched it on again. They now open on the stored values.

## Verification

- `check_quality.py --full` and `check_architecture.py --mode strict` exit 0.
- Each new test was checked against the old behaviour: undoing the uwulock, AI and welcome gates fails it.
- All eight setup steps were opened against a real Postgres holding a configured server.
- Codex reviewed `993e323c` and found one thing: the opt-in AI quality runs (`tests/evals/`) named a
  made-up server, so the new switch check answered them with nothing. They now ask for no server, and
  the live replay stands in for a server with AI on. Two tests hold that. No second round: the fix is in
  tests only.
- **Not clicked through in Discord.**

## 💡 Session idea

The three tables name code, so they can say "checked here" about a check that is wrong. The next step is
one test server fixture with everything configured, on which every switch is turned off and every event
is fired: the switch test then runs the feature instead of reading it.

## ⟲ Previous-session review

#2502 made the uwulock switch stop what it says it stops, the one feature the live test had named.
Asking the same question of all 37 switches found the AI one.
