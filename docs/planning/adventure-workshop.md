# Last stop · Adventure workshop rehearsal

> **Status:** `reference` · offline experiment for the [Adventure plan](adventure-engine-plan-2026-12-24.md).
> [Rules and creatures](adventure-catalogue.md) · [Current live interfaces](../subsystems/adventure.md)

## Why this exists

Making a character should feel like the opening scene. Let the player invent the
laws, describe a source of power, challenge the referee's reading and keep editing
in private. Ask what the whole character can do under those laws. An ordinary
farmer may need no drawback. A ghost with no grip might still move iron by
ringing the bell that binds it. Ask why the bell works and when it stops.
Let a player make a case even for invincibility. Never invent a weakness to
force a fair fight. An elemental might draw on several sources at once and burn
itself up by holding them too long. Show exactly what the engine will enforce
before asking for consent. Preserve the rest as fiction.

In play, short scenes should reward an idea the buttons never anticipated.
A shouted distraction can make someone else's risky move possible. Show what
changed, why, and whose turn it is. The referee can know the group. The inspector
learns about a trick by hearing it. Difficulty may change tactics within real
capabilities. Leave space for allies, peaceful resolutions and decisive wins.

Questions 5–7 remain open. No permanent rule for zero stats, growth caps, power
tiers, invincibility, innate slots or guided, open and persistent worlds follows
from this rehearsal. Two innate powers is a proposal. Eight structured ability
examples in Concept is a serialization limit. A character can describe other
conditional powers in prose. No XP grants, roster migration, economy, authored
world editor or guild changes here.

## Five minutes in an isolated checkout

Use a fresh development checkout with the repository requirements installed.
In PowerShell, from a parent directory outside an active checkout, run

```powershell
git clone --branch codex/adventure-foundation-night --single-branch https://github.com/menno420/superbot.git adventure-preview
Set-Location adventure-preview
git rev-parse HEAD
git status --short
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
.\.venv\Scripts\python.exe -X utf8 tools/game_sim/workshop.py --demo
```

Compare HEAD with the held PR head. Use the same interpreter for these commands.
No token, network, Discord sign-in or database is needed for play. Setup time
depends on package downloads. Use synthetic text only on a shared terminal.

1. Run the demo. Ro distracts on 14 + 1 vs 11. Wisp rolls 9, adds 4 Might,
   4 from Ro and 2 for telekinesis against 15. Escape ends the scene with two
   steam left and no damage. The runner reloads a receipt after every action.
2. Run `python tools/game_sim/workshop.py` with that environment active. Press
   Enter through the defaults or describe a new character. Revise the explanation
   after the question. Press Enter to finish editing and y to pin. Player 1 is
   the farmer, player 2 is your creation. Both seats use the same local operator.
3. Type “I shout about an unpaid ticket”, “I chain the drive wheel to the emergency
   brake”, then “We flee through the exit”. Confirm each with y. Try h after the
   wheel locks. Decline a preview or try an ambiguous plan. No committed turn
   should change. Use 1, 2 and 3 for quick choices when available.
   Try “I vent the boiler through the pressure valve” as Ro in a fresh run.
   This written alternative has no numbered button. A Wits check of 15 empties
   the boiler. With the default seed Ro just makes it and Wisp can lead everyone out.
4. Compare `--demo --no-chain` (two pursuits cost four HP per hero)
   and `--demo --no-chain --dry` (walk out immediately).
   Try `--unavailable` for manual fallback. The automatic demo selects flee
   explicitly on failure. Try `--story` for a scripted opening with a choice
   between the locker and boiler, validated by the normal story reader.
5. Give Wisp phase alone. The ghost cannot grip the chain. For a different
   experiment choose overload and repeat shouts through the sixth turn.
   The third roll by that character costs 3 HP. No lasting account changes.

## What runs

The runner uses a keyword fixture and scripted interview and review. It cannot
judge an argument. During the demonstration, manual corrections are authoritative.
Only explicitly selected supported mechanics can affect play. The point mapping,
two alternating seats, 8-action deadline, 90-second preview expiry, +4 assistance,
once-per-scene lift and boiler costs are reversible experiments. Phase models
lack of grip only. A single distraction and a single restraint never add their
effects recursively. Other creatures are playable through the stock fight
resolver in the fixture tests. No general tactical planner is installed.

- `workshop.py` in the Adventure service extends Concept, Revision and Roster.
  One writer per private roster. The host supplies guild, actor and trusted
  progression receipts. A new review supersedes the old one. Pin the exact
  approved revision on entry. Shared unlocks and personal earnings remain
  separate from journey effects. Historical pins survive another approval.
- `encounter.py` compiles a confirmed plan into an Option, Check and Outcome
  for the ordinary rules.choose and rules.resolve functions. Existing heroes
  and stock balance never change. The rehearsal records the same turn, scene,
  choices and public events as the existing journal. The terminal prints only
  the final text event to avoid duplicating the roll and party vote lines.
  Replay binds seats, mechanics and a journal checksum. Store these receipts
  on the trusted host only. The checksum detects drift, it cannot authenticate
  uploads. No cross-process locking or durable public write path is implied.
- The live listener maps text to existing choices. The director chooses detours.
  The storyteller narrates resolved events, and inventor uses shapes, content
  checks, balancing and its own quota. Keep those gates. Only the scripted
  prologue and fake reasoning run here. The prologue accepts scene text on a
  fixed graph. It gives generated text no authority to create resources.
- `proposal.ask` takes the v1 envelope and an injected generator. It permits
  one generation per request. A live caller for `ask_in_game` would have to
  derive a fresh public projection from Game.revision with empty history,
  bind consent to the exact player, channel and text, and recheck all three.
  Local rehearsal revisions are different. Never forward the private workshop
  to that bridge. Only an active player's action is supported. A reservation
  counts even after refusal. Input and output moderation can make separate
  calls. One gateway invocation can have provider-specific behavior. No live
  budget, approval, model promotion or workshop quota is implied.

## Integration and rollback

From an isolated checkout containing both inspected changes run
`python tools/game_sim/adventure_partner.py`. The command requires the actual
imagination import. It checks a private question, proposed edit and ghost review, a failed generation,
three scripted actions, grounded narration and an invented reward refusal.
It then checks a scripted story through the partner's validator, normal parser
and simulation. Use branch `codex/adventure-night-combined` instead of the
foundation branch in the clone command for this check. All outputs are fakes.
On partner revision `90ea6bb30`, phase, telekinesis and overload can be reviewed
with source innate when explicitly offered. An unsupported build
must remain unapproved. The public action scene identifies the acting player in
entities with a local alias and the party side. The reserved target party never appears in that list. A missing package exits nonzero. The
ordinary workshop command remains independent. Before deployment, run both
test groups, verify current main, compare claims and inspect the combined
diff and CI on the exact candidate. Release the combined candidate once only.

The live launcher in #3011 has separate ownership. Main already contains the
journal and character prototype (#3007/#3008), modes (#3012) and per-channel
policy and quotas (#3013). Migration 145 is occupied. No new SQL or persistent
save version. No bot entry, flag or auto-merge. A later Discord integration
must go through adventure_service's transaction, membership and deadline
checks and journal, keep instant hero entry, and recheck consent and quota
before dispatch. Any worker release needs supervised approval. To discard
this rehearsal, close the preview process and set aside the draft. If later
released, verify active games and save compatibility before reverting the
combined change under supervision.
