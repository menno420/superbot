# 2026-12-21 — live test 3, batch 1: ticket transcripts and `#proof` permissions

> **Status:** `in-progress`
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
- A session that was already running when this deployed has no saved copy; it ends read-only,
  as before.

## Verification

- `test_proof_session_restore.py`: 24 cases on a fake channel built from real discord.py
  objects, including two against real Postgres (concurrent grants, restart). The three core
  cases fail on a610346.
- `test_public_transcript_confirm.py` plus the ticket, setup, giveaway and guild-lifecycle suites.
- `check_architecture.py --mode strict` and mypy exit 0; full suite result in the PR.
- Not tested in Discord itself: needs the next live test.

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
