# 2026-12-22 — finished plans to the archive, and folders that say what they are for

> **Status:** `complete`
> **Run type:** owner-directed docs

- **📊 Model:** claude · high · mechanical refactor
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXXLN6VBJ5djgAyRq4r](https://claude.ai/code/session_01QRypXXLN6VBJ5djgAyRq4r) · "SuperBot and repo order continuation"

## Order

Owner: things in *"a more logical place"*; files may move. This is the superbot half of step 3 in
fleet-manager's `docs/prompts/2026-12-22-superbot-and-repo-order-continuation.md`.

## Done

- **93 finished plans moved** from `docs/planning/` to `docs/archive/planning/` with fleet-manager's
  `tools/archive_move.py`, which rewrote over a thousand mentions. No stubs were left behind.
- **Seven finished plans stay**, because files under `disbot/` name them and editing those restarts the
  live bot. `docs/planning/README.md` lists them.
- **The rule changed with it.** `docs/planning/README.md` and `docs/archive/README.md` used to say a
  finished plan stays in place; they now say it moves, and with which tool.
- **`docs/eap-closeout-walkthrough-2026-07-14.md` moved to `docs/eap/`**, beside the rest of that record.
- **Eleven folders got a front page** saying what belongs there and what does not: `docs/`, five folders
  below it, `scripts/`, `tests/`, `tools/`, `data/` and `architecture_rules/`. None in `disbot/`.
- **`check_sector_next_freshness.py` would have gone blind**: it looked for finished plans only through
  links into `docs/planning/`. It now also flags a "Next" item that points into the archive.
- **The session gate can tell a moved link from an overwritten log.** It held this PR because old session
  files changed. `check_session_gate.py` and `check_session_slug_unique.py` now skip a card in which only
  the folder of a named file changed. Any other edit still counts, a new card is always inspected, and
  one that says `in-progress` always holds (Codex found that last case).

## Verification

`check_quality.py --full` and `check_architecture.py --mode strict` exit 0. The plan checkers give the
same findings as on `main`. No file under `disbot/`, so the live bot does not restart.

## 💡 Session idea

**Idea:** a checker that recognises a finished plan by its folder instead of its badge.
**Why:** the badge was the only signal while finished plans stayed in place. Now the folder says the same,
and the two can disagree.

## ⟲ Previous-session review

The front-page PR (#2505) landed green, and its deploy was skipped, as a docs-only change should be.
