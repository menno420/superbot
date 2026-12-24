# Adventure — folio

> **Status:** `living-ledger` (area index). Source + `docs/current-state.md` win.
> **Last updated:** 2026-12-24 (built that day, owner-directed). What comes next:
> [the plan](../planning/adventure-engine-plan-2026-12-24.md).

## What & where

| Part | File | Knows |
|---|---|---|
| Stories | `disbot/data/adventure/*.json`, read and checked by `services/adventure/story.py` | text and odds |
| Heroes | `services/adventure/heroes.py` | one row per hero |
| One adventure | `services/adventure/state.py` | a value that goes to JSON and back |
| **Rules** | `services/adventure/rules.py` | all dice, damage and decisions; no Discord, no database |
| Rows | `services/adventure_service.py` (the only write seam), `utils/db/adventure.py`, migration 122 | locks and transactions |
| Look | `views/adventure/render.py` | a stored game becomes an embed and buttons |
| Messages | `views/adventure/painter.py` | brings Discord up to date with what is stored |
| Presses | `views/adventure/presses.py`, `views/adventure/menu.py` | who pressed what |
| Clock | `disbot/cogs/adventure_cog.py` | ends turns, repaints what is behind |

## How a turn goes

1. A button's id holds the adventure, the turn and the choice (`adventure:pick:12:5:fish`). The interaction
   router brings it in, so it works the same after a restart.
2. The service locks the row, checks player, turn and choice, and notes it.
3. When everybody chose (or time is up) the rules work the turn out into **events**. State, journal row and
   new deadline are saved in one transaction.
4. The painter shows it. When Discord refuses, the clock tries again: a message is never a second roll.

## Add a story

One JSON file in `disbot/data/adventure/`. Copy the shape of `aethermoor.json`. A scene has options, a fight or an
ending. `story.check` refuses a dead end, a circle, an unknown name and a text that is too long; a test plays
every story 360 times at random to an ending. Then run `python tools/game_sim/adventure_sim.py` for the odds.

- Everything somebody can have or know is an **item**. Items open options (`needs`), help a roll
  (`helped_by`, +4) and weaken an enemy (`weakened_by`).
- Changing a story that people are playing is safe: an adventure whose place is gone stops with a clear text.

**What players bring along:** their trained stats, read once when the story begins (`services/character_service.py`,
`utils/characters.py`): a better lowest roll and stronger special moves. Every roll and move trains them.
Their skills and learned moves come too (`state.Trained`, `utils/skill_trees.py`). The buttons under a fight are for
everybody, so **Special move** opens a private choice for who learned more moves (`views/games/fight_screen.py`).

**A new hero** is one row; a new special move also needs its effect in `services/fights/engine.py`. **A new kind of event**
needs its line in `EVENT_LINES`.

## The rules in short

- Everybody chooses at the same time, once per turn. Most votes win; the dice decide a tie.
- A roll is a d20 plus the best hero's skill, +2 for everybody else who chose it, +4 for the right item.
  Easy lowers the target by 2, Hard raises it by 2.
- Fights use the shared engine (`services/fights`, see the games folio). The enemy shows a big hit on everybody
  (Defend, Shield wall and Trip stop it) and shows when it raises its guard (only a Trick gets past).
  Its other turns are attacks or hidden tricks. `weak` and `strong` in the story: `force`, `magic` or `cunning`.
- Losing a fight leads to another part of the story. Nobody can lose a hero, items or coins.
- *Together now* is 3 minutes per turn, *Take your time* a day. Who is away is skipped; in a fight they defend.
  When nobody chooses, the adventure pauses for up to 14 days.
- Ten adventures per server, three per member. An invitation stays open for 30 minutes.

## Balance (2026-12-24, simulated, last fight won)

| Party | Normal, thinking | Normal, only attacking | Hard, thinking |
|---|---|---|---|
| one hero | 98 to 100% | 18 to 44% | 78 to 89% |
| two to four | 100% | 26 to 55% | 98 to 100% |

Only defending wins 1 to 5% on Normal, pressing at random 21 to 87%.

## Seen live (2026-12-24, test server, two accounts)

- `!adventure`, `/adventure`, My adventures, the invitation, Begin without a hero and Begin by somebody else (refused).
- Alone: a whole story with a fight to an ending, then Play again. Nobody chose for three minutes: paused.
- With two: a tie, a changed vote, the +2 for choosing the same, items that helped later, Shield wall and Fireball.
- Found and fixed: a turned page kept "This turn ends" and "Waiting for", "helped by the the", "are playing" for one.
- Never seen live: three or four players, a server where the bot may not make threads.

## Not stored

Chat messages. The journal (`adventure_turns`) holds choices and events only.
