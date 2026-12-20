# 2026-12-20 — fresh-server test report, batch 1: log privacy

> **Status:** `complete`
> **Run type:** runtime bugfix · owner-directed (unattended overnight)

- **📊 Model:** opus-5 · high · runtime bugfix
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXZbCchTkRD6TwHVYxM](https://claude.ai/code/session_01QRypXZbCchTkRD6TwHVYxM) · "SuperBot ChatGPT test issues"

## Order

Owner, session prompt: fix the most important problems ChatGPT found testing SuperBot
end-to-end in a fresh server ("SuperBot Test 2026-12-20"). Privacy first. Batch 1:

1. Message edits/deletes in private channels leak into a log readable by more people;
   a command from a closed private ticket showed up in #server-log.
2. Setup-created #mod-log readable by @everyone; warn when an existing log channel is public.

## What was found (each finding traced in code before fixing)

- **Edit leak — real.** `server_logging.log_message_edit` / `log_message_delete` posted
  content to the routed log with no check of who can read the source channel.
- **Ticket command in #server-log — real, different root cause than it looked.**
  `bot1._maybe_cleanup_successful_command` deletes successful command messages;
  `on_message_delete` then logged the bot's own cleanup as a user deletion, content
  included, from inside the private ticket. "unknown" source = the deleted ticket channel.
- **Public #mod-log — real.** The setup log step, `ensure_log_channel` (auto-create) and
  `!logging create` all created channels with no permission overwrites.

## What was done

- `disbot/utils/channel_privacy.py`: `content_may_flow` (role sweep + members singled out by
  source denies + member overwrites on both channels; fails closed), `staff_only_overwrites`,
  `public_log_warning`.
- Message delete/edit logs redact content + attachment names when content may not flow.
- Bot command-cleanup deletions are not logged (`note_bot_cleanup`, bounded, consumed once).
- Bot-created log channels are staff-only (moderator role read-only) on all three paths.
- Setup log step + `!logging status` warn when a log channel is public.

## Decisions (unattended)

- Redact rather than skip — keeps who/where, hides what. Existing public log channels are
  warned about, not changed: the owner picked them.

## Verification

Full suite (pre-review head): 14062 passed, 1 failed (`test_no_raw_guild_lookups_outside_resolver`
— fixed: `resolve_role`), 49 skipped. After Codex round 1: targeted suites + runtime/invariants
green; ruff/mypy/check_architecture clean. Codex round 1 on `f384861`: two P1s on the
containment rule (role-level deny on a public source; source-only member deny) — both real,
both fixed with regression tests. Codex round 2 on `6270f62`: clean.

## 💡 Session idea

A `!privacy check` owner command that lists every channel the bot writes to (logs, transcripts,
announcements) with who can read it — the one view the test needed and had to fake with
"View Server As Role".

## ⟲ Previous-session review

`2026-12-20-counting-spaced-emoji` logged rejected counts with raw text — good diagnosability.
The same instinct was missing in the log layer: nothing ever asked "who can read this
destination". Improvement: privacy checks belong at the sink, which this PR adds.

## Not done / owner calls

- Existing public #mod-log / #server-log in the test server stay public until changed by hand
  (`!logging status` now names them).
