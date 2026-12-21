# 2026-12-21 — live test 3, batch 2: switches that do what they say

> **Status:** `complete`
> **Run type:** owner-directed fix

- **📊 Model:** claude · high · runtime bugfix
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXYbLXWiVb3EqmWMeDH](https://claude.ai/code/session_01QRypXYbLXWiVb3EqmWMeDH) · "SuperBot P1 fixes from live test"

## Order

Owner: fix the findings from ChatGPT's third live test in three batches. This is batch 2,
*"Runtime control"*: uwulock off (P1), the 420 egg and the giveaway switch (P2).

About to:

1. make switching uwulock off stop it, including locks already running;
2. stop the 420 egg answering names, longer numbers and bot commands;
3. say, when giveaways are switched off, that running ones still finish.

## Done

- **Uwulock off means off.** The message stage now checks the switch for every message of a
  locked member, so nothing is rewritten from the moment it is off. Every way of switching it
  off (`!settings`, reset, the dashboard) also ends the running locks, member and server-wide,
  audited as `switched_off`, each with a recap that pings nobody. Adding a lock and switching
  off take the same per-server lock, so a lock can't slip in between. A server that is already
  off when the bot starts gets the same clean-up.
- **The 420 egg needs a real 420.** It no longer fires inside a name (`menno420`), a longer
  number (`1420`, `1,420`, `420.50`) or a bot command. `4:20`, `4:20pm`, "blaze it",
  `420blazeit` and `@bot … 420` still work.
- **Settings say what a switch leaves running.** Turning giveaways off replies with how many
  still run and how to cancel them; turning uwulock off replies with what it is ending.
  (`SettingSpec.change_note`, shown by the toggle and reset editors.)

## Decisions made alone

- **Off ends the locks** rather than pausing them: a paused lock would start rewriting someone
  again, by surprise, when the switch is turned back on. Asked the owner; easy to change.

## Verification

- `test_uwulock_off_switch.py`: 15 cases, one a race between adding a lock and switching off on
  real Postgres. That one fails when the switch is read outside the per-server lock.
- `test_settings_change_note.py`, new cases in `test_four_twenty_cog.py`.
- Full suite before the review fixes: 14,630 passed, 0 failed; after them, in CI on the final
  commit. `check_architecture.py --mode strict` and mypy exit 0.
- `parity/goldens/four_twenty/sweep_420.json` still records a 🍃 on `!420` itself, which no
  longer happens. The goldens are manual only and were not recaptured here.
- Not tested in Discord itself: needs the next live test.

## Review

- **Codex round 1, on dfa3e4e: three P2s, all real, all fixed**, each with a test that fails
  without its fix. All three needed the switch to flip twice, or an add, within milliseconds of
  the sweep: it could end locks added after uwulock was back on, drop a newer lock's timer, or
  miss a server's first lock when the bot-wide default was switched off.
- No second round: narrow races, each with its own test, and the owner asks for another round
  only when it is super important.

## 💡 Session idea

**Idea:** a test that walks every `enabled`-type setting and fails unless its feature either
reads the switch on its hot path or declares a `change_note`.
**Why:** uwulock and giveaways each checked their switch only when something *started*, which
no test could see. The registry already lists every switch. Recorded here only.

## ⟲ Previous-session review

Batch 1's card says which setters the report missed and how they were found. That habit paid off
again here: the report named `!settings` as the uwulock switch, and reset and the dashboard
write the same setting.
