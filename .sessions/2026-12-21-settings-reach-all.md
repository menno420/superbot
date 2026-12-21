# 2026-12-21 — !settings reaches every setting

> **Status:** `complete`
> **Run type:** UX consolidation · owner-directed (live)

- **📊 Model:** opus-5 · high · UX consolidation
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXZbCchTkRD6TwHVYxM](https://claude.ai/code/session_01QRypXZbCchTkRD6TwHVYxM) · "SuperBot ChatGPT test issues"

## Order

Owner, live, after the four 2026-12-20 test-report batches (sb #2482–#2485): *"there were multiple
ways to set different types of settings which were all only reachable from a select path, for
instance 'settings' itself did not cover all the settings."* Plus the report's "Two controls
sometimes point back at one another" and "terms like legacy_kv, scalar, schema, cog and guild ID
are exposed to owners".

## What was found

Mapped every subsystem schema (settings, channel/role slots, domain panels) against what `!settings`
actually exposed:

- **Not in `!settings` at all:** help desk setup (`!ticketsetup`), counting game, word chains (both
  allowlisted as "exempt" from the reachability rule), starboard (`!starboard`, no subsystem).
- **Listed but not changeable:** every channel/role slot (log channels, XP level-up channel, economy
  log, BTD6, proof channel, AI channels…) was shown read-only; changing one needed a feature command.
- **Loops:** the five settings-native features (security, welcome, automod, image moderation,
  counters) had summaries saying "Configure in !settings → X", while that Settings page's
  **Open Panel** button led straight back to the summary.
- **Panels only reachable by their own command:** XP config panel, Role hub, Help editor.
- **Jargon on owner-facing pages:** tier, schema key, `legacy_kv`, resource counters, "bindings".

## What was done

- **Channel & role slots are editable in Settings** (`views/settings/edit_binding.py`): a
  "Change a channel or role…" menu on each feature page opens a channel / role / member / category
  picker plus **Clear**. Writes go through `BindingMutationPipeline` (same authority check and audit
  row as the feature commands). Threads stay command-only.
- **Feature panels open from Settings:** `DomainPanelSpec` gained an `opener`; each feature page gets
  one named button per panel (Help desk setup, Counting game, Word chains, Starboard, XP config
  panel, Role hub, Help editor, Cleanup), with a Back button to the settings page.
- **New schemas** register ticket, counting, chain and community (starboard, registered by the
  Community cog) so they appear in the Settings dropdown; counting and chain are no longer reachability exceptions (only `channel`
  remains — admin actions, no settings).
- **Loops removed:** settings-native summaries carry a **⚙️ Change settings** button (admins only)
  that opens the Settings page directly; those pages no longer show Open Panel.
- **Owner-facing wording:** settings shown as "Humanized name — value", On/Off for switches,
  *(default)* marks, channel/role mentions; the hub header says what's there in plain words
  ("features you can configure · settings · channel & role slots"); "Missing bindings" became
  "Missing channels/roles"; friendly error text in place of exception names.

## Decisions

- `rpssettings` not added: it's in-memory only, so a Settings page would promise persistence it
  doesn't have.
- Threads excluded from the slot picker: a thread slot needs a parent-channel choice first; the
  feature commands already handle that.
- At most four panel buttons per page (row limit); a fifth logs a warning rather than silently
  slicing.

## Verification

- New `tests/unit/views/test_settings_reach_all.py` (29 tests): every declared opener resolves; every
  feature page builds within Discord's 25-component / 25-option limits; set / clear / unauthorized
  slot edits go through the pipeline; settings-native pages have no Open Panel; the ⚙️ button refuses
  non-admins.
- Updated invariants: domain-panel declarations, settings read-only allowlist, reachability
  exceptions.
- `check_quality.py --check-only` exit 0, `mypy disbot/` clean (896 files),
  `check_architecture.py --mode strict` exit 0. Full suite: 14161 passed, 49 skipped, exit 0 (first push); 14166 passed, exit 0 after the Codex fixes.

## Review

- **Codex round 1** (on 9f4bbb8) found two real issues. Both are fixed and covered by tests:
  1. Changing `xp.announce_channel` from the new picker didn't clear the cached XP config, so
     level-ups kept going to the old channel until the cache expired.
     `BindingMutationPipeline` now drops derived caches after every committed write
     (`_invalidate_derived_caches`). This covers every binding write path, the setup wizard
     included. The test fails with the call removed and passes with it.
  2. The ⚙️ Change settings button bypassed the `settings.manager_cog.enabled` kill switch. It now
     checks the same flag, failing closed. A test pins the flag name to `SettingsCog`'s.
- **Codex round 2** (on 11fc5bb, the fix head): clean, `has_any_findings: false`. 2 of 3 rounds used.
- **Gemini:** two attempts returned HTTP 503 (service unavailable). Not retried, since Codex
  answered both rounds.
- **Residue:** the new pickers, panel buttons and ⚙️ button are covered by unit tests only, not
  clicked in a live server yet.

## Re-check in "SuperBot Test 2026-12-20"

1. `!settings`: the dropdown lists Help desk, Counting, Word chains and Community.
2. `!settings` → XP: **Change a channel or role…** → pick a level-up channel. The confirmation
   names it, and the next level-up goes there immediately.
3. Same page: the **XP config panel** button opens the XP panel; **↩** returns.
4. `!settings` → Help desk: **Help desk setup** opens the ticket config panel.
5. `!security` (or `!welcome`, `!automod`, `!counters`): **⚙️ Change settings** opens the editable
   page. A non-admin gets a refusal.
6. On every page, setting names read as words (no `snake_case`, tier or key), switches show
   On/Off, and defaults are marked *(default)*.

## Close

Flipped `complete` after Codex round 2 came back clean. The merge and Railway deploy check are
recorded in the fleet-manager thread entry.
