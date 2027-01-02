# Adventure engine and AI Dungeon Master: the plan

> **Status:** `plan` — phase 1 is built, and of phase 2 (his yes: Q-0279, 2026-12-24) 2a, 2b and 2d; 2c is not; later phases start with his yes. **Horizon:** Now.
> **Source:** the owner's brainstorm with ChatGPT of 2026-12-24 (*Universal Adventure & AI Dungeon Master
> Engine*, input per Q-0120), checked against source at `6c2eb1df`.
> **How it works today:** [`../subsystems/adventure.md`](../subsystems/adventure.md).

## Private workshop experiment · January 2027

[Playable rehearsal and open decisions](adventure-workshop.md) · [Rules catalogue](adventure-catalogue.md). The experiment reuses the ordinary story resolver and does not change live phase status.

## The goal

Friends play a story together in Discord that feels alive, while the game stays fair. The AI Dungeon Master is
the owner's highest-regret-if-missing feature (owner-vision §25). It needs a game underneath that it cannot
break, so that game comes first.

## The foundation: five choices everything else rests on

1. **One rules core, without Discord, database or AI.** State, choices and dice go in; the next state and a list
   of events come out. Every later mode uses the same core.
2. **Stories are data.** A new story, theme or season is a file, checked by a program. No code per story.
3. **The database is the game; a message is a picture of it.** Every merge restarts the bot, so a game that lives
   in memory dies several times a day. Every choice is saved. This also makes slow, day-long play possible.
4. **A turn is the same everywhere:** everybody chooses once, then it is worked out. Alone, together, voting and
   fighting are one mechanism. Nobody waits for the person before them.
5. **Events are the only thing a storyteller sees.** The screens read them now, the AI reads the same list later.
   It can tell what happened, and it has no way to change it.

## What was changed from the brainstorm, and why

| Proposed | Decided | Why |
|---|---|---|
| Fight turns one after the other | everybody at the same time | with four people a round would take four waits |
| Sessions end at a restart (Q-0040 draft, ADR-002) | they go on | ADR-002 lets a feature choose this; see point 3 |
| Asynchronous play in phase 3 | in phase 1, as a pace | it came nearly free with stored turns |
| Generic adapters for mining, fishing, quiz | none yet | the story has mining and fishing as choices; an adapter waits for its first real user |
| Admin command and settings pages | one setting, and **More** on the message | nothing else needs configuring yet |
| Off by default (Q-0040) | the game is on, the AI was off at first, on since 2026-12-24 by his word | Q-0278: on when it is silent until somebody starts it; Q-0040 is about the AI |
| Game XP and coins | none | endings found are the reward; farming cannot exist |

## Phases

Each one is playable on its own. A phase starts after the owner has played the one before.

### 1. The first story — built

`!adventure`: invitation, four heroes, two paces, three levels, votes, rolls, fights, four endings, restart-proof.

### 2. The AI storyteller — built, except 2c (Q-0279)

- **2a, it tells — built** ([how](../subsystems/adventure.md#the-ai-storyteller)). After a turn the AI rewrites the outcome from the events, the scene and the last few journal
  rows. The fixed text is shown first and replaced when the AI is done; when it is late, off or out of budget, the
  fixed text stays. It cannot delay or change a turn.
- **2b, it understands — built.** *"I use my rod to pull the lever"* becomes one of the options that are open now, or a
  learned move in a fight. The player sees the choice and confirms it; the rules roll. When nothing fits, there are the
  buttons. A free roll outside the choices is left out: nobody could say what it leads to.
- **2c, it directs.** Between scenes it chooses from an approved menu: a side scene, an enemy, a find.
- **2d, it invents — built** ([how](../subsystems/adventure.md#stories-by-the-ai)). New adventures with new places, enemies and pictures. Design [below](#design-of-2d-new-adventures).
- Limits: on by default since 2026-12-24, staff can turn it off, a cap per adventure and per server per day, through the existing AI gateway
  and budgets. Player text is quoted material for the AI, never an instruction. No chat is stored.
- Done when: a member plays a whole story with it on, the same story works with it off, and a test shows that no
  AI answer, however strange, can change health, items or the scene outside the menu.

#### Design of 2d: new adventures

**The idea.** The AI writes, the code builds. It never sends a story file: it fills in a form, and the code makes the
story file from that. So a dead end, a circle or an impossible number can't come out of it.

1. **A plan of the story, chosen by the code.** A few fixed shapes, each a row of scenes with what every scene is for:
   an opening with three or four ways, an obstacle, something to do together, a first fight, a rest, a last fight, a
   last choice, endings. The shape says which scene leads where, which choice gives an item and where that item helps.
2. **A form for the AI**, as strict JSON: title, places, texts, names, and for every choice a skill. Everything that is
   a number or a key is picked from a short list ("easy", "normal", "hard"; an enemy that is "tough", "quick" or
   "wild"; one of the emojis that Discord knows). The code turns those words into the numbers the written stories have.
3. **Three gates, before anybody sees it.** The text check (length, no links or mentions, and the safety check of
   2a), the story check every written story passes (`story.check`), and the simulator: hundreds of plays with one to
   four heroes must all end, reach every ending, and be won about as often as the written stories. When the last fight is
   too hard or too easy, the code changes the enemy's health within bounds and simulates again. What does not pass is
   thrown away, and the member reads that it did not work out.
4. **Kept per server.** An accepted story is a row in the database and never changes after that. It stands under
   the written ones in **New adventure**, marked as made by the AI. Staff can remove one. Its scenes get pictures the
   same way, from the same budget.

**The member** presses **Invent a story**, may type what it should be about (data for the AI, checked like its answer),
and goes on. It takes about a minute, and nothing waits for it.

**Limits:** three tries for each server per day and twelve kept stories, under the same switch as 2a and 2b.

**Moves with it:** the player of the simulator goes from `tools/game_sim/` to `services/adventure/`, because the bot
now needs it; the tool uses that one.

**Done when:** a story the AI made is played to an ending in the test server, and a test shows that a form filled with
nonsense gives a refused story or a playable one, never a broken game.

### 3. More to play

Two or three more stories in other settings; an endless dungeon with a record (`game_run_service`); a riddle scene
that takes its question from the quiz. Done when a new story needs no code.

### 4. Your own hero

A hero that is kept between stories, with what they did. Optionally a capped copy of your mining gear as a bonus
(`utils/mining/character.py`), read only: an adventure never takes or wears out real gear. Rewards in the shared
game XP under its daily cap, if the owner wants them.

### Character workshop · 1 January 2027

**Offline prototype.** `services/adventure/concept.py` and
`tests/unit/services/test_adventure_concept.py` exercise an owner-scoped roster.
A player confirms a specific draft, pins it to a seat, plays Night Express,
reloads private JSON and returns for the Mountain. A later edit cannot change
the first journey. The test uses the real rules with a stock class. No Discord
entry point, public biography, live storage, stat change or extra reward exists.

**Three ways in.** Keep the existing class buttons for instant play. Offer a
private guided form for name, background, allocation and limits. A conversational
option should fill the same draft one question at a time. Show changes before
confirmation. If a provider fails, keep the draft editable by hand. A public
prefix command can point to the private slash flow without quoting the draft.

**Power review.** Start by asking what the character does and why. A ghost can
pass through ordinary weapons. What stops it carrying a key? If the answer is
telekinesis, ask how many objects, at what distance, and what breaks concentration.
Review the combined abilities again if one cancels another's cost. Preserve
player text separately. Only an approved, typed rule with an explicit trigger,
target, duration, cost, exception and counter can affect the engine. A player
confirming a concept never authorizes immunity. The prototype deliberately
executes none of these proposals. Keep a basic action available in every scene.

**Equal budgets.** The prototype accepts exactly 100 whole percentage points
across Might, Agility, Wits and Heart, including 100/0/0/0 with a reason.
Zero investment still permits talking, voting and acting. Never add those
percentages to a d20. Four current classes total six skill points each. Wanderer
totals eight. Against target 12 with no other modifiers, +0 succeeds 45% of the
time and +4 succeeds 65%. On a solo cooperative task +0 falls to 20.25% under
the lower-of-two rule without training. Before setting any conversion, compare
extreme and balanced builds across party sizes, classes, training and difficulties
with fixed seeds. Menno decides the balance curve and how progression affects it.

**Persistence proposal.** Add separate PostgreSQL rows for the private owner
and guild roster, immutable revisions, the revision used by each adventure
seat and a unique completion per adventure and member. Use a composite foreign
key including guild and owner. Confirm with the expected revision under lock,
pin during the existing service transaction and record verified endings in the
same transaction as completion. Replays return the existing receipt. Leave
unlinked version 1 saves on their existing path. Do not call account character
selection to change seats, since it can charge coins or reset skills. Leave
training and XP with their current services. Reset HP, cooldowns, temporary
items, effects and position each adventure. No implicit cross-server copy.

**Before activation.** Include deletion, export, guild removal and retention
in the data inventory. Keep private notes and interviews out of logs and
model inputs by default. Separate authored backstory from confirmed milestones
and model suggestions. Retrieve only relevant, consented events with source
turn IDs. Exercise simultaneous confirmations, leave/rejoin, interrupted
completion, rollback and old saves in disposable PostgreSQL first. Require
migration approval before production. Decide on character limits, progression,
equipment and portability before enabling those features.

### 5. Team against team

Two parties in the same story, with equal heroes and the same dice, in their own private threads. First one to the
end wins. Needs private threads, a shared start and a tie rule; the rules core stays as it is.

### 6. The whole server

A raid that members prepare for by mining, fishing and quizzing, counted once per action from the scorebook.
After that: factions, settlements, a map. Those are products of their own and get their own plans; the shared map
stays deferred (Q-0182).

## Not planned

Permanent loss of a hero, paid advantages, AI that invents rewards or numbers, a second currency, a world that
runs while nobody plays.

## Checks for every phase

Whole story played by pressing the real buttons in a test, on memory and on Postgres; the simulation again after a
change of numbers; live in the test server with an ordinary member, including a restart.
