# 2026-12-21 — giveaways for the prize channel

> **Status:** `complete`
> **Run type:** owner-directed feature

- **📊 Model:** opus-5 · high · feature build
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXUsnP57SPGnBFRq29v](https://claude.ai/code/session_01QRypXUsnP57SPGnBFRq29v) · "SuperBot review, swear jar, uwulock v2"

## Order

Owner, live: *"there is already a sort of givaway feature in the bot with the prize channel
thing, but it would be nice if it would be improved."* (His pick from the ranked feature list,
giveaways first.)

## Done

- **Giveaways in the proof_channel subsystem**, off by default (`giveaways_enabled`). Today's
  "giveaway" was the prize channel alone — staff name a winner, the winner gets `#proof`. Now:
  `/giveaway start` posts a giveaway with a persistent Enter button; at the end time the bot
  draws the winners at random, announces them (pinging only them) and grants them the proof
  channel for `giveaway_proof_minutes`. `end` / `reroll` / `cancel` / `list`; prefix `!giveaway`.
  Folio: `docs/subsystems/giveaways.md`.
- **Draw once**: ending, reading the entries, the draw and the winner write commit in one
  transaction (`end_and_draw`), guarded by `UPDATE … WHERE status='running'`, so the timer and a
  staff end race safely and a failed write leaves the giveaway running for the retry; entries
  take `FOR SHARE` on a running, unexpired row, so a click racing the draw is refused; rerolls
  are serialized; a per-giveaway lock keeps a count refresh from repainting an ended message. An
  unavailable server at the draw retries instead of ending without a draw. The boot sweep
  reschedules running giveaways (an overdue one is drawn at once).
- **Where the code lives**: `services/giveaway_service.py` (write seam; start/end/cancel/reroll
  audited), `utils/db/giveaways.py` + migration 108, `views/giveaways.py`, and
  `cogs/proof_channel/giveaways.py` — a mixin, because the cog passed the 800-line cap; the
  commands still belong to `ProofChannelCog` and file under `proof_channel`.
- **Prize-lock fixes**: (1) `+prize` / the panel's Grant after a `timedprize` left the old timer
  running, ending the new winner's session early — the single grant path `_grant` cancels it and
  clears its persisted deadline; (2) a cancelled timer's cleanup popped its replacement from
  `_timed_tasks`; (3) `timedprize` and the modal took 0 / negative / overflowing minutes.
- **Left as it was, on purpose**: lock/unlock still replace `#proof`'s overwrites wholesale (a
  staff-role overwrite there is wiped by `+prize`/`-prize`). Changing that changes who can see
  an "exclusive" session — the owner's call, not a side effect of this PR.

## Verification

- `tests/unit/cogs/test_giveaways.py`: 61 tests — the draw, validation, the cap, settings off,
  the buttons, end / race / no entries / grant off / retry, reroll, the cross-server guard,
  start, reconcile, the refresh lock, cancel, the three lock fixes, and a real-Postgres round
  trip (migration 108).
- Full gate: `scripts/check_quality.py --full` exit 0 (14509 passed, on bc03c43);
  `check_architecture.py --mode strict` exit 0; generated artifacts fresh.

## Review

- **Codex round 1** on fb406c8: 4 P2 — guild unavailable skipped the retry; end and winner
  write not atomic; concurrent rerolls could pick the same member; entries accepted after the
  deadline / racing the draw. All 4 `[conceded]` and fixed in bc03c43, each with a test (two on
  real Postgres), replies in the threads. **No round 2**: the owner's word was not to ask for
  another unless super important; the fixes are verified by the tests and the full gate. The
  flip commit carries only this card.

Layer-2 handoff: recorded in the fleet-manager superbot thread after the deploy is read.
