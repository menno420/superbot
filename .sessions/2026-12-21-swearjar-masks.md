# 2026-12-21 — swear jar: count censored spellings

> **Status:** `complete`
> **Run type:** owner-directed fix

- **📊 Model:** opus-5 · high · bug fix
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXUsnP57SPGnBFRq29v](https://claude.ai/code/session_01QRypXUsnP57SPGnBFRq29v) · "SuperBot review, swear jar, uwulock v2"

## Order

Owner, live, with a screenshot of `#general` (`fuck` got the 🫙; `f*ucks`, `f*uck`, `f*ck`
did not): *"swearjar needs improvement"* — *"why it blind"*.

**Second PR this session, stated reason:** independent revertability — a different subsystem
from the giveaways PR (sb #2499), asked for mid-session.

About to: count words with letters hidden behind `*` / `#` (and symbol swaps like `sh!t`) in
the swear jar only.

## Done

- **The jar counts censored spellings** — `count_masked` in `utils/text_obfuscation.py`, added
  to the plain count in `swearjar_service.count_swears` (still capped per message). A run of
  `*`/`#` hides 0..n letters, so `f*ck`, `f*uck`, `f*ucks`, `f**k`, `f***ing`, `sh*t`, `b*tch`,
  `a*****e`, `m*therf*cker` count, and so do symbol swaps like `sh!t`, `$h*t`, `5h1t`, `cr@p`.
- **False positives held back**: at least half the word stays visible (unless every star is
  one letter), the tail is only `s`/`es` for closed words, and a token needs two letters and an
  actual mask or swap — so `f*k`, `c*t`, `2*3=6`, `*important*`, `pass*word`, `cl*ss`, `gr*at`,
  `n*t`, `455`, `1t5` stay at zero. Plain words aren't counted twice; `*fuck*` (italics) is one.
- **Jar only**: the prohibited-word filter (which deletes messages) stays blind to masks.
- The "now has N swears" lines in the screenshot come from a separate swear-jar app, not
  SuperBot; not copied.

## Verification

- `tests/unit/cogs/test_swearjar.py`: 18 positive, 16 negative cases plus mixed text, italics,
  no double count, server words, code spans and the filter staying blind — 67 jar tests pass.
- Full gate `scripts/check_quality.py --full` exit 0 (14481 passed) on b7dfe55; main (with the
  giveaways merge) merged in afterwards, jar tests re-run.

## Review

- No Codex round: a jar-only counting change with no write path beyond the existing jar, and
  the owner's word was to request one only when super important. Verified by the cases above
  and the full gate.

Layer-2 handoff: recorded in the fleet-manager superbot thread.
