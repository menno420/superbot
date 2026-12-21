# 2026-12-21 — uwulock v2: speech styles (uwu, pirate, gangster)

> **Status:** `in-progress`
> **Run type:** owner-directed feature

- **📊 Model:** opus-5 · high · feature build
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXUsnP57SPGnBFRq29v](https://claude.ai/code/session_01QRypXUsnP57SPGnBFRq29v) · "SuperBot review, swear jar, uwulock v2"

## Order

Owner, live: *"update the uwu lock so that it can lock a whole server and also lock people to
different kinds of things, like for example make people talk like pirates or gangsters"*. This PR
is the second half (styles); the whole-server lock is the next PR.

## Done

- **Style registry** `utils/speech_styles.py`: `uwu` (default), `pirate`, `gangster`. Each has a
  label, an emoji, the recap wording and a pure `rewrite`. An unknown or missing key reads as uwu,
  so every v1 lock row keeps working.
- **One skeleton for all styles**: `uwuify.rewrite_protected` now holds the protected-span split
  (links, code, mentions, emoji, timestamps) and the 2000-character rule. `uwuify_scored` delegates
  to it and produces **byte-identical** output to v1 (checked across samples and seeds).
- **Pirate** (`utils/piratify.py`): word swaps (hello→ahoy, you→ye, the→th', money→doubloons, …),
  dropped g on `-ing` words longer than four letters, and an occasional "Arrr!".
- **Gangster** (`utils/gangsterify.py`): the 1930s movie-mobster register, as the owner's brief
  asked. Slang swaps only (money→dough, police→the coppers, boss→big cheese, "See?"). It never
  respells a real accent or dialect; a test pins that.
- **Lock style**: migration **107** adds `uwulock_locks.style` (`DEFAULT 'uwu'`). `lock()` takes
  `style`, falls back to the server's new `default_style` setting, and refuses an unknown style
  before anything is written. A re-lock takes the new style.
- **Commands**: `/uwulock add <member> [minutes] [style]` (choices) and
  `!uwulock add @member [minutes] [style]`. The list shows each lock's style emoji. The recap says
  "was pirate-locked"; uwu keeps the v1 wording.
- The relay design is unchanged: webhook send first, then delete, `AllowedMentions.none()`.

## Verification

- `tests/unit/cogs/test_uwulock_styles.py` (25): registry and fallback, each rewriter, protected
  spans for every style, the 2000-character rule, determinism, case kept on swaps, the
  no-dialect pin, the `default_style` setting, style stored / defaulted / refused, relay and stage
  pass the style, recap wording, and a real-Postgres round trip (a v1-shaped row reads as uwu; a
  re-lock stores the new style).
- `tests/unit/cogs/test_uwulock.py` unchanged and passing: v1 single-member locks behave as before.
