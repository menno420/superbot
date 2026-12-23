# 2026-12-23 — `!help ban` finds the command

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · high · bugfix
- **📍 Venue:** owner laptop (Windows)

## Done

- `!help <command>` answers for the 48 public commands that the help lists leave out, such as `!ban`,
  `!warn` and `!sell`. It used to say "No command or category named `ban` found".
- The lists stay as short as they were; maintenance and disabled commands stay unknown.

## Open

- Nothing.

## Enders

- **💡 Session idea:** suggest the nearest command name when somebody makes a typing mistake.
- **⟲ Previous-session review:** the live test of the shared texts found this, no unit test did.

## Context delta

- **Discovered by hand:** `hidden=True` meant both "not in the lists" and "does not exist".
