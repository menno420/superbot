# 2026-12-21 — live test 3, batch 1: ticket transcripts and `#proof` permissions

> **Status:** `complete`
> **Run type:** owner-directed fix

- **📊 Model:** claude · high · runtime bugfix
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXYbLXWiVb3EqmWMeDH](https://claude.ai/code/session_01QRypXYbLXWiVb3EqmWMeDH) · "SuperBot P1 fixes from live test"

## Order

Owner: fix the findings from ChatGPT's third live test, P1s first, in three batches that follow
the report's "recommended next three fixes". This is batch 1, *"Privacy and permission
integrity"*.

About to:

1. warn, and ask for a confirm, when a ticket transcript log is a channel @everyone can read;
2. save `#proof`'s exact permissions when prize access is granted and put exactly that back
   when it ends.

## Done

- **Ticket transcripts warn and ask.** A transcript log that @everyone can read now shows a
  warning when it is picked, and saving it takes a second, deliberate click ("Go back" /
  "Use it anyway"). All three places that set it do this: the ticket config panel,
  `!ticketsetup @Role #channel` and the setup wizard's help-desk step. The report only named the
  panel. "Auto-create" also no longer sets a channel it failed to make private.
- **`#proof` gets its own permissions back.** A grant first saves the channel's exact overwrites
  and whether it was synced to its category (`proof_channel_snapshots`, migration 109); every way
  a session ends (`-prize`, the panel, a timer, a giveaway, the boot sweep) puts exactly that
  back. If the copy can't be saved, nothing is granted. A second winner during a session keeps
  the first copy. Grants and ends are serialised per server.
- **The prize panel moved to `views/proof_channel.py`**, only because the cog passed the
  800-line guard.

## Known limits

- During a session `#proof` is still winner-only: staff roles without Administrator don't see
  it until it ends (unchanged).
- A session that was already running when this deployed has no saved copy; it ends read-only for
  everyone, as before, and `-prize` now says so. A new grant over an untimed one is refused until
  staff end it.

## Verification

- `test_proof_session_restore.py`: 34 cases on a fake channel built from real discord.py
  objects, including three against real Postgres (concurrent grants, restart, clean-up). The three core
  cases fail on a610346.
- `test_public_transcript_confirm.py` plus the ticket, setup, giveaway and guild-lifecycle suites.
- Full suite on ec71e26: 14,597 passed, 0 failed. `check_architecture.py --mode strict` and mypy
  exit 0.
- Not tested in Discord itself: needs the next live test.

## Review

- **Codex round 1, on 20ee70f: four P1s, all real, all fixed**, each with a test. Three could have
  left a private `#proof` readable by everyone: a second `-prize` before the cache caught up, a
  leftover deadline row, and members dropped from the restore on any Discord error. The fourth
  saved an older session's winner as if they were the channel's own access.
- Added while fixing: a timer whose restore fails now tries again (1, 5, 15 minutes) instead of
  leaving the winner in until a restart.
- **Round 2, on ec71e26: no findings.** Asked for because the fixes rewrite the same
  privacy-critical code. No third round.

## 💡 Session idea

**Idea:** a guard test that lists every setter for a channel that receives private text and fails
when one doesn't go through `utils/channel_privacy`.
**Why:** the report named one of the three transcript setters; the other two were found by
reading, and a fourth would ship silently. Small, recorded here only.

## ⟲ Previous-session review

The swear-jar card ends with the exact list of what stays uncounted, which made it quick to
check that this batch leaves the jar alone. It also shows live-test findings keep arriving as
"works in the panel, not in the command form": a fix should start by listing every surface that
writes the same setting, which is what turned one finding into three here.
