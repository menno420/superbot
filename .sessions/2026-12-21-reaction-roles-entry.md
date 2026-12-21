# 2026-12-21 — reaction roles without a message ID; transcript shows names

> **Status:** `complete`
> **Run type:** owner-directed fix (live)

- **📊 Model:** opus-5 · high · runtime bugfix
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXZbCchTkRD6TwHVYxM](https://claude.ai/code/session_01QRypXZbCchTkRD6TwHVYxM) · "SuperBot ChatGPT test issues"

## Order

Owner, live, 2026-12-21: *"I didn't test the role things yet myself. If there's anything about it
in the report please work on that too."* The 2026-12-20 fresh-server report's role items:
`!reactionroles` unknown; `!reactroles` alone → "Missing argument: message_id"; "Reaction Roles
needed a message ID. There was no visible shortcut to pick a target message"; recommendation 5
"Include message-context actions for reaction roles"; ticket transcript "first line showed a raw
role mention".

## What was found

- `!reactroles` required `message_id emoji role`; the panel (Role Hub → 💬 Reaction Roles) already
  had message pickers (📍 Most recent / 📜 Pick recent / 🆕 New message / 🔢 By ID) but nothing
  pointed there from the command.
- No message context actions existed anywhere in the bot.
- `ticket_service.build_transcript` wrote `msg.content`, so the bot's opening line carried
  `<@&staff_role_id>`; the transcript is read as a .txt file outside Discord, where mentions don't
  render.

## What was done

- `!reactionroles` added as an alias of `!reactroles`.
- `!reactroles` without all three arguments opens the Reaction Roles panel; with some arguments it
  adds a one-line note explaining the full form. Full arguments behave as before.
- New message action **Apps → Add reaction role** (Manage Roles; Discord hides it from others and
  the callback re-checks): the clicked message becomes the target and the usual emoji → role flow
  opens. Registered in `RoleCog.cog_load`, removed in `cog_unload`; the startup auto-sync adds it
  to Discord because the command-path set changes.
- Transcripts use `clean_content` (`@Staff`, `@name`, `#channel`).

## Decisions

- Partial arguments open the panel rather than guessing: a role name that fails to convert would
  otherwise silently fall through.
- The panel code lives in `views/roles/reaction_panel.py`; `role_cog.py` stays under the 800-line cap
  (798).

## Verification

- New `tests/unit/views/test_reaction_roles_entry.py` (13 tests) covers:
  - the alias;
  - no or partial arguments opening the panel, with and without the note;
  - full arguments still binding;
  - the panel send;
  - the context-menu shape (message type, guild-only, Manage Roles default);
  - the modal opening on the clicked message;
  - refusals without Manage Roles and outside a server;
  - `cog_load` registering the menu and `cog_unload` removing it;
  - transcript mentions rendered as names.
- Full suite: 14179 passed, 49 skipped, exit 0. `check_quality.py --check-only` exit 0;
  `mypy disbot/` clean; `check_architecture.py --mode strict` exit 0. Dashboard and botsite data
  re-exported (alias and description).

## Review

- **Codex round 1** (on 9588701): clean, `has_any_findings: false`. 1 of 3 rounds used.
- **Gemini (free key, `gemini-3.6-flash`)** on the full `disbot/` diff: no findings.
- **Residue:** the context menu is tested only through its builder and callback. Discord-side
  registration is confirmed only by the startup auto-sync log line after deploy.

## Re-check in "SuperBot Test 2026-12-20"

1. `!reactionroles` opens the Reaction Roles panel (so does `!reactroles` alone).
2. `!reactroles 123` (an ID only) opens the panel with a note explaining the full form.
3. Right-click "React with ⭐ for Events" → **Apps → Add reaction role** → type ⭐ → pick Events.
   The bot seeds ⭐; reacting grants Events.
4. As a member without Manage Roles, the action isn't offered, and invoking it is refused.
5. Close a ticket: the transcript's first line reads `@Staff`, not `<@&…>`.

## Close

Flipped `complete` after the Codex verdict. The merge and Railway deploy check are recorded in the
fleet-manager thread entry.
