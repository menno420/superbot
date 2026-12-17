# 2026-12-17 — Prohibited-word filter: inflections, edits, stretched letters

> **Status:** `complete`
> **Run type:** runtime bugfix · owner-reported live miss (screenshot, #general)

- **📊 Model:** opus-5 · low · runtime bugfix
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXXQ64xyuV7HM1Si4cQ](https://claude.ai/code/session_01QRypXXQ64xyuV7HM1Si4cQ) · "Prohibited words feature improvement"

## Previous-session review

`.sessions/2026-12-17-paragon-degree-v58.md` fixed paragon grounding; it did not touch
the cleanup cog.

## Order

Owner, live, with a screenshot of `tiktok` (banned) evading the filter: "I need the
prohibited words feature to be improved."

## Root causes (measured against the screenshot)

1. **Inflections passed.** Patterns were `\bword\b`, so a banned `tiktok` let
   `Tiktoks` through (`\b` fails after the `k`).
2. **Edits were never checked.** The message pipeline only sees new messages, so a
   clean message edited into `Tiktok` stayed up ("you can edit it into existence").
3. **Stretched letters** (`tiiiktok`) passed even in strict mode.

## What was done

- `utils/text_obfuscation.compile_word_pattern` — one shared matcher:
  `\bword(s|'s)?\b` (plural/possessive only). A word configured with a trailing `*`
  (`fuck*`) also matches every longer form (`fucking`, `fucker`) — explicit, per word,
  because blanket suffixes delete real words (`spic` → `spices`, `cum` → `cumin`).
  Strict pass: a letter may be stretched (`tiiiktok`), but each run must be its exact
  length or a deliberate 3+ stretch, so `good` never trips `god`; runs compile to one
  quantifier (no `x+x+x+` backtracking). Leading boundary unchanged: `therapist` never
  trips `rapist`; `Toktik` / `Teektok` are different words and still pass.
- Live filter, strict pass and `!cleanuphistory prohibited` all use it.
- `on_raw_message_edit` re-runs the word filter on edits (raw event, so messages sent
  before the last restart are covered). Prefixed commands keep the create path's
  exemption; command policy is not re-run on edits.
- Word-filter decision/delete moved to `cogs/cleanup/word_filter.py` to keep the cog
  under the 800-LOC invariant.
- Tests: inflections, boundaries, elongation, combined evasion, edit flow (cached,
  uncached, unchanged, bot). One old test asserted `badwording` survives — updated to
  a non-inflection partial (`badwordification`), since that survival was the bug.

## Review

Codex round 1 (head `2593a0a`): 4 findings, all fixed in `ec6de1c`; round 2 at `ec6de1c`: no findings — P1 elongation ReDoS
(`xxx` × long near-miss), P2 `spic`→`spices` suffix hits, P2 `good`→`god` elongation
hit, P2 edited commands losing their exemption. Each has a regression test.

## Verification

`pytest tests/unit` → 13846 passed + the export test after re-export (one run: 1 failed — dashboard command-help drift from the `!word add` docstring — fixed by re-export, 188 passed on the affected suites). `ruff format --check` / `ruff check` on
the changed runtime files clean.

## 💡 Session idea

Log every prohibited-word deletion's matched *form* (raw token vs configured word) to
`mod_logs`, so the owner can see which evasions are being tried and whether a new
pattern class needs a rule — today only "Prohibited word match" is recorded.

## Not done / owner calls

- Whether strict (anti-evasion) mode is ON in this guild was not read; `Tikt0k`-style
  digit swaps are only caught with it on (`!word` panel → strict toggle).
