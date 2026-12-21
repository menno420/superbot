# 2026-12-21 — re-test B2: settings read plainly; public logs are flagged when saved

> **Status:** `complete`
> **Run type:** owner-directed fix (continuation)

- **📊 Model:** opus-5 · high · runtime bugfix
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXVZLProfiQaEN9LmEQ](https://claude.ai/code/session_01QRypXVZLProfiQaEN9LmEQ) · "SuperBot Retest 2026-12-21 findings fixes"

## Order

Second batch of the 2026-12-21 re-test fixes. Owner: *"It should also review the settings and how
easily all settings can be found."*

About to do: warn when a log slot is set to a channel everyone can read (at save time, on the
Settings page and in Missing channels/roles), replace raw setting paths and internal terms on
owner-facing settings screens, and shorten the routes to prohibited words and the starboard.

## Found

- **Public log destinations (#6).** `channel_privacy` already had a public-channel test and a
  warning string, but nothing called them when a log slot was *saved*, nor on the Settings page.
  An owner could point the mod log at #general with no warning.
- **Jargon (#7).** Owner screens showed raw paths (`logging.mod_channel`), `current=`/repr values,
  "unbound", "process-local", "S5"/"S7" tags, "KV", "coercion", and feature keys instead of names.
- **Findability (#8).** Prohibited words were reachable only through Cleanup → a command. The
  Community description didn't name the Starboard. The Logging page showed the cleanup channel as
  "#mod-log" (the fallback) while Settings said "not set" — both true, and neither said so.

## Done

- `utils/channel_privacy.py`: `is_log_destination()` decides which slots are log slots (logging
  subsystem, or a binding name containing "log"/"transcript", never `public_*`);
  `MAKE_STAFF_ONLY_STEPS` gives the exact click path.
- Save time: `views/settings/edit_binding.py` appends the warning when a log slot is saved to a
  channel @everyone can read.
- Settings page: `subsystem_view._bindings_block` marks such a slot "⚠️ everyone can read this".
- Diagnostics: Missing channels & roles has a "⚠️ Log channels everyone can read" field.
- `views/settings/labels.py` (new): `setting_label()` / `plain_value()`. The edit modals, the reset
  button and the subsystem page use them in place of raw names and reprs.
- Missing channels/roles, Invalid settings and Needs setup are rewritten in plain words with
  feature display names.
- Logging page: "Sent to: …" routing line; cleanup shows "(not set — uses the mod channel)";
  "Logged since the last restart" replaces "Counters (process-local)".
- Hub descriptions for Administration, Community (now names Starboard), AI, Settings and Logging
  are rewritten for the owner, not for developers.
- Cleanup settings: a new first "Prohibited words" panel opens the same word menu as
  `!prohibitedwords` (`CleanupCog.build_word_menu` + `domain_openers.open_prohibited_words`).

## Decisions

- Warn, never block: a public log channel can be deliberate (a public audit channel). The save
  goes through and the warning names the fix.
- `public_*` bindings are excluded from the log test, so a channel meant to be public is never
  flagged.
- The word filter itself is untouched; only a second entry point to the existing menu was added.

## Verification

- `tests/unit/views/test_retest_b2_settings.py`: 9 tests. They cover the save-time warning, the
  Settings-page mark, the diagnostics field, the `public_*` exclusion, plain labels and the
  prohibited-words panel. Existing tests were updated where they asserted the old wording.
- `python3.10 scripts/check_architecture.py --mode strict`: exit 0.
- `python3.10 scripts/check_quality.py --full`: 14231 passed, 49 skipped, 2 xfailed, mypy clean.
  The first run failed only on ruff format (one string join) and import order; both were fixed
  before the push.

## Review

- **Codex round 1** (on 52ebbad): clean, `has_any_findings: false`. One round this PR.
- `do-not-automerge` was applied before this flip; the PR is merged by hand on green.

## Re-check in "SuperBot Test 2026-12-21"

1. `!settings` → Server Logging → set the Mod channel to #general: the save reply warns that
   everyone can read it and gives the click path to make it staff-only.
2. The Server Logging page marks that slot "⚠️ everyone can read this".
3. Settings → Missing channels & roles lists it under "⚠️ Log channels everyone can read".
4. Open any setting's edit form: no `subsystem.name` paths, no `current=`, no "unbound".
5. Settings → Cleanup → **Prohibited words** opens the word list.
6. The Community entry names the Starboard; the Logging page's cleanup line says
   "(not set — uses the mod channel)".

## Close

Flipped `complete` after the Codex verdict on 52ebbad; merge and Railway deploy recorded in the
fleet-manager thread.
