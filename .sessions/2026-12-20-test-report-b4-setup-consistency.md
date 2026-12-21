# 2026-12-20 — fresh-server test report, batch 4: setup consistency + duplicate log entries

> **Status:** `in-progress`
> **Run type:** runtime bugfix · owner-directed (unattended overnight)

- **📊 Model:** opus-5 · high · runtime bugfix
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXZbCchTkRD6TwHVYxM](https://claude.ai/code/session_01QRypXZbCchTkRD6TwHVYxM) · "SuperBot ChatGPT test issues"

## Order

Owner, session prompt, batch 4 of the 2026-12-20 fresh-server test: (11) one shared readiness
number for the setup screens; (12) setup should offer to create the Staff role, counters can be
on with nothing visible, voice channels missing from the counter picker; (13) duplicate audit
entries (one moderation action → two cards with different actors; one reaction-role grant/removal
→ two entries). Stacked on batch 3 (both touch `cogs/setup/_helpers.py`).

## What was found

- **"5 of 6" vs "Help desk on" — real.** Check my setup asks `setup_readiness` whether each
  essential's declared schema has a binding/non-default setting. The help desk keeps its config in
  its own ticket table and declares no schema, so it could never read as done.
- **"15% configured — more to do" next to "No configuration issues" — real.** Server Management's
  Setup badge showed the readiness *aggregate*: the share of every optional setting across ~40
  subsystems that differs from its default. Not a setup score; it can never reach "done".
- **`/setup-status` "in_progress · step depth" — by design but unlabelled.** It reports the
  *advanced editor's* session, not the guided wizard.
- **Duplicate moderation cards — real.** `moderation_service` emits `moderation.action_taken` and
  the generic `audit.action_recorded` with the same mutation id; `server_logging` renders both into
  the same channel (moderation card "Actor system", audit card "Actor `moderator`").
- **Duplicate role entries — real, for every role change.** `on_member_update` → `log_role_change`
  and `on_audit_log_entry_create` (`member_role_update`, with the actor) both post to the roles
  channel whenever the bot holds View Audit Log.
- **Counters picker — real.** The settings channel picker is text-only for every setting, while the
  counters' own hint recommends a locked voice channel. `!counters` showed "(unbound)" with no
  explanation.
- **No Staff role offer — real.** Both role steps only offered a picker.

## What was done

- New `services/setup_essentials.py`: the six essentials, each probed where its config lives (help
  desk via `ticket_service.get_config(...).is_set_up`), fail-safe. Rendered by Check my setup, the
  Server Management Setup badge ("5 of 6 essentials set up") and `/setup-status` (new Essentials
  field + footer saying the other fields describe the advanced editor). Overall line now reads
  "No problems found in what's set up".
- `server_logging.log_audit_event`: skips a moderation audit card when it would land in the same
  channel as that action's moderation card (`skipped_duplicate_moderation_audit`); a separately
  routed audit channel still gets it.
- `server_logging.log_role_change`: skipped when the bot can read the audit log (the audit entry
  logs the same change with the actor) — `event_skipped_audit_covered`.
- Channel picker offers voice/stage channels for counters; `!counters` explains when no channel is
  bound.
- Moderators and Help-desk setup steps: **Create a Staff role for me** (reuses a role named Staff,
  else creates one through the audited `RoleLifecycleService`).

## Decisions

- Role changes: prefer the audit-log copy (it names who did it) and drop the passive one only when
  View Audit Log is held; without it the passive log is the only source and stays.
- Moderation duplicates: deduplicate only same-channel; an owner who routed audit separately asked
  for that copy.
- Not done (possible third copy, not observed): SuperBot's own bans/kicks/timeouts also arrive as
  Discord audit-log entries (moderation category). Unverified here; left for the owner.

## Verification

Regression tests: `tests/unit/services/test_setup_essentials.py` (5), `test_server_management_hub.py`
(updated + 1), `test_server_logging_audit.py` (+2), `test_server_logging_events.py` (+2),
`tests/unit/views/setup/test_essential_setup.py` (+3), `tests/unit/views/test_counter_channel_picker.py` (4).
