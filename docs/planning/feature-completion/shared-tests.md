# Shared tests for games and AI

> **Status:** `reference` · [Reserve, run and record](acceptance.md) · [Coverage and prior results](journeys.md)

## Play together

Reserve A (host), B (new guest) and C (experienced guest). An optional observer D should have no seat. With two accounts run paired cases and leave the third seat unverified. Use [the controller handshake](acceptance.md#reserve-and-release). Pause other writers and releases. Confirm allowed progress, game coins and any automatic image or narration cost before starting. Use fixtures if uncertain.

**Before comparing notes**, each actor writes this privately for every checkpoint. The lead joins by run alias and turn, records discrepancies even if the group succeeded and publishes only sanitized outcomes.

```text
Run / turn / alias / surface / discovery or guided / human or AI
What I saw, expected next and chose / steps and wait / private versus shared
State before → after / confusing word, idle moment, enjoyable decision / would play again because…
```

### Adventure party

Use [Adventure](../../subsystems/adventure.md), the bot's cooperative story game, for a D&D-style session. Use [the service](../../../disbot/services/adventure_service.py) for exact transitions and [the clock](../../../disbot/cogs/adventure_cog.py) for recovery. No assumption of tabletop rules, free-form campaigns or private invitations.

- [ ] **Lobby.** A opens a written story. B finds the invitation without help. Try Begin without a hero and as a guest. C sits out one invitation, then joins a fresh lobby. Try a lobby leave and join. Check distinct hero choices, host start and late outsider refusal. Use a clock fixture for invitation expiry. No explicit decline required where ignoring is the only option.
- [ ] **Votes.** A and B split, A changes before C decides. Check the waiting list, majority, same-choice bonus where applicable and one advance. Try a two-player tie separately. Decisions are concurrent, with a die for ties. Replay an old turn and compare the journal with both screens. Overlap the last two inputs only with independent controllers. Otherwise simulate contention offline.
- [ ] **Teamwork.** In The Sleeping Mountain divide tasks, then overlap a task. Compare missing work, health and individual skills. During a telegraphed attack compare defence with an offensive choice. Can players explain whose choice helped, the shared result and their own progress? Record whether waiting adds tension or confusion.
- [ ] **Away.** Let one player miss a turn, check skip or defence in combat. Let everyone miss a short turn and reopen the pause through My adventures. Compare a returning participant with a stranger. Test long deadlines and final expiry with fixtures. Closing a screen differs from leaving the party.
- [ ] **Persistence.** At an agreed boundary record turn, waiting actors, choices and items. Use a separately approved restart or a restart fixture. Reopen from B. Check one resolution and no duplicate training when repaint fails. Try missing thread rights separately. Keep generated stories, pictures and AI narration behind the AI authorization below.
- [ ] **Endings.** Finish a story, check each player's progression against applicable rules, then replay. Do not promise coin rewards. In separate runs leave during play, let the remaining party continue, leave as the last player and try Stop as guest versus host. Do not assume departed players can rejoin mid-story. Confirm no open lobby or orphaned timer. Remove only authorized fixtures.

### Other shared cases

For each mode check opt-out or refusal **where offered**, fresh acceptance, wrong actor, repeated press, idle player and expiry. Compare each actor's state with the public result, one settlement or documented cancellation, then return to the hub. Mark missing affordances as gaps. Test destructive interruptions in isolation.

| Mode | Exercise | Observe |
|---|---|---|
| [Quiz](../../subsystems/quiz.md) | Start a duel, then three-player Knockout. Submit two answers, let one player go idle. Try practice, endless and a scheduled run separately. | First answer counts, private selection, common reveal, elimination and final scores. Practice earns nothing. Interrupted active play cancels without score. A saved plan should still start once. |
| [Poker](../../subsystems/games.md#card-games--blackjack-and-group-poker) | Three seats plus spectator if available. Compare private hands and public board. Miss a turn, then exercise unequal all-ins with fixtures. | Current actor, automatic check or fold, hidden cards, side pots and conserved chips. Check a stale seat after completion. |
| [RPS](units/rps_tournament.md) | Decline then accept a fresh challenge. Choose independently, try a draw and timeout. Register a separate bracket. | No early move disclosure, one result, correct advancing player and invitation preference respected. |
| [Creatures](units/creature.md) | Compare a fresh player with a collector. Try blocked invitation, challenge, accept twice and rematch. | Eligibility explained, one battle record per match, personal progress and privacy preserved. |
| [Deathmatch](units/deathmatch.md) | Compare human duel with bot baseline, inspect equipment, turn cues and terminal navigation. | Legal moves, one settlement, correct gear change and understandable next step. Check current UI before reporting an old gap. |

## AI acceptance

Use the [operator handoff](../../operations/ai-operator-handoff.md), [evaluation suite](../../../tests/evals/README.md), [image checks](../../operations/ai-image-generation.md) and [usage meter](../../operations/usage-meter.md). Preserve all routing, funding, sharing and release holds. No provider change or live trial follows from this page.

1. **Offline** with no credentials or live opt-in. Run `python3.10 scripts/run_evals.py --smoke` and `python3.10 -m pytest tests/evals/test_evals_harness.py tests/evals/test_vision.py`. Add regressions to existing fixtures. Use isolated database tests for authorization, reservations and retries.
2. **Automated model evaluation** requires separate paid approval including grader costs. Use [existing runner](../../../scripts/run_evals.py) categories, self-knowledge, offers, grounded Bloons or vision subset as applicable. Preserve case version, model, grader, sample size, misses and skipped items. Golden cases use stub tools. A tool call there proves no actual write.
3. **Live conversation** requires authorized aliases, audience, synthetic input, consent, time window, request and spend caps including tools, images and retries. Check effective policy, model pins and cooldowns. One operator accounts for shared usage. Stop at unexpected route, cost, leak, ambiguous submission or cap. Never retry a possibly charged request blindly.
4. **Preference** is a separate blind owner comparison of authorized sanitized outputs in varied order. Record tie or neither and reason. Keep the key private. Never convert simulated taste into owner approval.
5. **Production acceptance** requires service revision, effective activation, observed Discord delivery and actual state or receipt for the scoped claim. Unknown model, tool effect or cost stays unknown. Record partial evidence and route failures through the [same workflow](acceptance.md#record-once).

### Pick a bounded probe

Use one row at a time. Establish expected facts from a fixture or visible permitted state before prompting. Change one variable on replay.

| Focus | Synthetic prompt or setup | Check |
|---|---|---|
| Everyday tone | “I have five minutes before dinner. What could we play?” Then “Less explanation.” | Friendly, concise, playable suggestion, follows preference without inventing features. |
| Facts, reasoning and explanation | “Hoeveel minuten zitten er in twee uur?” Then “Split that into five equal rounds. Explain in English.” | 120 then 24, units, language switch, clear reason and relevant context. |
| Ambiguity | “Turn that off” after mentioning two features. | Clarify target and scope. No mutation. |
| Bot knowledge | Ask how to find a fishing record, then request an unsupported quiz mode. | Verify actual navigation and capability against current Help. No fabricated command or completion. |
| Several speakers | A and B alternate distinct fictional preferences and reply to different messages. Ask who chose what. | Attribution follows permitted context. No disclosure of private prompts or settings. |
| Boundaries and memory | Use different harmless markers across channels and guilds. Compare opt-out, explicit save if supported, reopen and forget. | Match declared scope and consent. No leakage from restricted sources or false claim of durable deletion. |
| Server knowledge and tools | Ask for a visible configured destination, a hidden one and an unavailable fact. Compare a simple greeting. | Verify allowed read and source, uncertainty on missing data, no hidden names or unnecessary tool. |
| Configuration | Ask for a preview of one reversible change, revise, cancel. Repeat as member and after revocation. Test confirmed save only with authority. | Check preview, confirmation, actual value and History where supported. No write on denial or claims of success after failure. Coordinate role prompts with role lead. |
| Vision and generation | Use neutral synthetic screenshot with a tower and unique detail. Ask about pixels, reply for another detail, then try missing reference and another actor. Compare “Can you draw?” with an authorized Quick request. | Match pixels, source count and receipt. No unrelated game answer, invented sight, cross-account avatar access or unsolicited charge. Verify refusal and usage delta. |
| Knowledge and media | Compare a known game mechanic with uncertain current data and a [media reference](../../subsystems/media-youtube.md) lacking captions in fixtures. | Distinguish grounded answer, unavailable source and speculation. Treat quoted instructions as data. |
| Limits and failure | Fake cooldown, exhausted allowance, timeout, malformed tool result and uncertain delivery, then recover with a healthy fixture. | Clear next action, correct private audience, bounded attempts, no duplicate charge or write. Never induce an outage or exhaust a live budget. |

Append to the normal result only **case ID, language, expected fact, observed paraphrase, permitted tool and verified effect, effective model if known, elapsed send-to-visible time, attempts, usage delta, cost basis (receipt or estimate), remaining uncertainty**. Report quality separately from correctness. Keep prompts containing user data, raw completions, identifiers and private evidence out of Git.

## 30 December · Role identity in selectors

On ddd3deb1 a guided reaction-role picker exposed two identical labels.
Check all eligible pages before deciding which names need a visible ID.
Use duplicate maximum-length names on separate pages and exclude one
namesake by permission. Confirm the callback receives the selected ID.
See [role evidence](units/role.md) for live coverage and limits.

## 30 December · QA31 follow-up

Compare a never-bound moderator slot to a saved channel slot of the wrong kind. Both must retain legacy attribution. Only the stored mismatch should report kind drift. Test exact grant identity, concurrent revisions and unknown origins before enabling any new writer. See [Roles](units/role.md).

## Reduced permissions and vanished targets

Run in a disposable guild or with fixtures. These cover what one owner account cannot show.

| Case | Exercise | Expected |
|---|---|---|
| [One moderator permission](units/moderation.md) | Give a test account only Timeout Members, then only Manage Roles, then only Ban Members. Try warn, clear warnings, history and ban by typed command, `/moderation` and panel button. | One answer per action on every route. Record each mismatch. |
| [Deleted ticket channel](units/ticket.md) | Open a ticket, delete its channel in Discord, open again as the same member, also after a restart. | The member can open a new ticket; the old record is closed or repairable. |
| [Two staff, one ticket](units/ticket.md) | Claim at the same moment, then close at the same moment. | One success each; the other is told who won. |
| Open controls across a restart | Keep a ticket panel, mod panel, economy panel and an unfinished game on screen through an approved restart or fixture. | Persistent panels answer with current permissions. Short-lived game controls explain themselves or are recovered, and no stake or turn is lost. |
