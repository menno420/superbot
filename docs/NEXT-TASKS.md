# SuperBot — next tasks

> **Status:** `living-ledger` — what comes next for the live bot, in order. True as of **2026-12-24**.
> **Not binding — source code + merged PRs win.** What is true right now:
> [`current-state.md`](current-state.md). What each session did: [`../.sessions/`](../.sessions/README.md).

The bot is live and actively improved. The owner's question list lives in one place, the estate's
[owner queue](https://github.com/menno420/fleet-manager/blob/main/docs/owner-queue.md); this page
names the entry instead of copying it.

## Next, in order

1. **Use the bot the way an ordinary member and a new owner do, and fix what is wrong.** Nearly every live
   test was done as the server owner. Two things have never been seen live: what a member **without** staff
   rights can see and do, and what a brand-new server gets when the bot joins (the defaults of Q-0278). Go
   through the menus and commands of each group in `!help`, not only the ones that changed last. The screens
   of #2501 to #2504 belong in it. **Half done on 2026-12-23:** results per group, and what is still open, are in
   [the session card](../.sessions/2026-12-23-member-panels.md). The brand-new server is not started.
2. **Turn each kind of bug the live tests found into a test over the whole bot**, so the next one of that
   kind fails in CI: a switch that is read only when something is created, private text posted in a channel
   everyone can read, a settings screen that does not show what is stored, and an answer that says
   something does not exist while it is only left out of a list (#2542).
3. **The next feature is the owner's pick.** AFK, birthdays or autoresponders are ranked and not started:
   `OQ-SUPERBOT-LIVE-PICKS` (A). On 2026-12-23 he picked the quiz: it is built, with planned
   and repeating quizzes and a knockout mode ([`subsystems/quiz.md`](subsystems/quiz.md)). He then asked for one
   leaderboard system for the whole bot: step 1 of 4 is built, the rest is planned in
   [`subsystems/leaderboard.md`](subsystems/leaderboard.md). On 2026-12-24 he asked for
   adventures: the first story is live ([`subsystems/adventure.md`](subsystems/adventure.md)); the AI storyteller
   waits for his answer to Q-0279. Until he picks more, nothing else new is built. On or off by default follows
   Q-0278: on when it stays silent until staff choose a channel or start something, otherwise off.
4. **Finish features before adding more.** Each feature's page in
   [`subsystems/`](subsystems/README.md) lists its own next candidates; the buildable plans are in
   [`planning/README.md`](planning/README.md).

**Usage follow-up (PR #2589).** Compare seven UTC days of observed activity with existing
diagnostics, especially direct panel callbacks, missing provider units and any writer gaps.
Follow the [coverage matrix](operations/usage-meter.md#next-coverage-work) alongside new-server testing.

**Texts:** what a command does is written once, in `disbot/data/json/command_texts.json`. `!help`, the `/` menu
and the website all read it. A new command gets a line there; then run `scripts/export_dashboard_data.py`.

## Waiting on the owner

- `OQ-SUPERBOT-LIVE-PICKS`: small choices about the live bot. Each has a default already in effect.
- `OQ-SUPERBOT-SUCCESSOR-SCOPE`: whether the successor is for one server or for many. Its design
  waits on this; the live bot does not.

## Parked

- The dependabot pull requests: left open on purpose, not abandoned work.
- Image moderation: left off at the owner's request.

---

## History: the 2026-07-17 list

*Kept as it was written, when the repo was frozen as a reference for the `superbot-next` rebuild.
That freeze is over and the rebuild is parked. Do not work from this list; item 1's web-write
endpoint is still an owner decision if it ever comes back.*

Context: the Claude Code Projects EAP goes **read-only Tue 2026-07-21**; the owner is
**winding down** the autonomous coordinator→worker apparatus and will **recreate the Projects**
with better coordination. (The mid-July "permission-classifier freeze" belief did not hold —
agents merge their own green PRs normally; see `current-state.md`.) These are the highest-value
next steps to pick up in the re-created project.

### Ranked next steps (2026-07-17)

1. **(Owner call — mineverse FLAG 2, the HMAC-signed mining WRITE endpoint.)** The prior
   attempt **PR #2061 was closed unmerged on 2026-07-17** (it carried a real merge conflict with
   `main` and a live web-write endpoint is an owner deploy-safety decision, so it was retired
   rather than rebased-and-held). FLAG 1 (#2058, the READ relay) is already merged and dormant. If
   the WRITE endpoint is still wanted, it reopens as **fresh work off the current `main`** (not by
   reviving the stale draft): re-port the executor, then take the **owner go/no-go** on activating a
   live web-write endpoint. If go: set `MINING_WRITE_SHARED_SECRET` + `MINING_WRITE_GUILD_ALLOWLIST`
   on Railway and the matching secret + `MINING_WRITE_ENDPOINT` on the mineverse web host.
   Owner-gated for deploy safety (Q-0193).

2. **Finish the `superbot-next` rebuild cutover, using superbot as the frozen oracle.**
   status.md reports 51/51 parity rows ported and CUT-1 done; drive the write-parity stack +
   energy-core integration to green and schedule the **CUT-3 token swap** under the reversible
   shadow-first path (N=7d rollback, reverse-import valve). Plan of record:
   [`planning/rebuild-canonical-plan-2026-07-06.md`](planning/rebuild-canonical-plan-2026-07-06.md)
   · design spec [`planning/rebuild-design-spec-2026-07-02.md`](planning/rebuild-design-spec-2026-07-02.md).

3. **Curate the backlog into one ranked set + archive the historical scaffolding.**
   Triage `docs/ideas/` (~248 files) + the live `docs/planning/` product designs into a short
   ranked list, and move the ~60 `docs/planning/reconciliation-pass-*.md` band logs and the
   dated `round3-*` / fleet-dispatch order docs out of the active planning surface into an
   archive subdir (updating their inbound links so `check_docs --strict` stays green).

4. **Complete the autonomy-apparatus wind-down (machinery teardown).**
   This PR corrected the *doctrine* in `.claude/CLAUDE.md` (merge doctrine, `silence = consent`,
   the boot-triad "no special limitations" rider, the born-red gate framing) and bannered the
   dead docs. The **machinery teardown** is deferred to the full wind-down when the Projects are
   recreated: retire `scripts/check_session_gate.py` + the `.sessions/` born-red mandate, and the
   autonomous-babysitting workflows (`reconciliation-trigger`, `codex-final-review`,
   `pr-auto-update`, `ci-rerun-watchdog`, `pr-conflict-guard`, and the control-plane
   `control/inbox.md` ORDER bus + `docs/owner/claims/` lane apparatus). **Keep
   `auto-merge-enabler.yml`** — it is the *working* server-side land-path (findings §7), retire it
   only as the last step of a full wind-down, never while autonomous PRs still flow.

5. **Refresh the remaining stale status surfaces.**
   This PR rewrote the `docs/current-state.md` top banner. `control/status.md` and
   `control/inbox.md` are bannered retired; when the Projects are recreated, replace the whole
   `control/` heartbeat + ORDER-bus apparatus with the new coordination model rather than
   patching it.

6. **(Product, when capacity returns) ship one user-facing feature from the game-design backlog.**
   The product runtime has idled behind fleet/EAP meta-work. Candidates already designed:
   casino/poker ([`planning/casino-poker-design-2026-06-22.md`](planning/casino-poker-design-2026-06-22.md)),
   creature sim ([`planning/creature-game-design-and-sim-2026-06-20.md`](planning/creature-game-design-and-sim-2026-06-20.md)),
   fishing open-world ([`planning/fishing-minigame-design-2026-06-22.md`](planning/fishing-minigame-design-2026-06-22.md)),
   giveaway/karma ([`planning/giveaway-system-plan-2026-06-23.md`](planning/giveaway-system-plan-2026-06-23.md) ·
   [`planning/karma-reputation-plan-2026-06-22.md`](planning/karma-reputation-plan-2026-06-22.md)).
   Note: only pursue if the owner re-opens product work — the standing posture is oracle-freeze.
