# Adventure — folio

> **Status:** `living-ledger` (area index). Source + `docs/current-state.md` win.
> **Last updated:** 2027-01-01 (journal and character prototype). What comes next:
> [the plan](../planning/adventure-engine-plan-2026-12-24.md). Ideas to talk about, typed moves first:
> [brainstorm](../ideas/adventure-brainstorm-2027-01-01.md).

## Two-player Ticket Engine preview · migration 146

Use **/adventure → My characters** to edit a private server roster, discuss a concept,
review, confirm and select. For a free test leave powers blank and use manual review.
Only the three listed effects can run. Extra prose is fiction. Each AI submission
shares the draft or plan with the configured provider and uses the Adventure text
budget. Do not enter personal information. The party sees actions, not draft prose.
Both players open **Ticket Engine** in the same allowed channel. Invite, join,
preview and confirm. Use that menu again to pause, resume, or recover an expired
board. Invitations last 30 minutes. Games expire after 14 days of inactivity.
One table per channel. A new invitation replaces the last finished journal.
No XP, currency or training writes. **New adventure** still uses stock heroes.

The station uses the same Workshop, Encounter, rules.choose and rules.resolve
as the preview. Alternating moves use a separate receipt from stock simultaneous
votes. The station service locks the table, checks the generation and prior
receipt and verifies deterministic replay from pinned revisions before writing.
Pause or recovery invalidates old controls. Guild teardown removes rosters and
cascades to tables. Private event logs include discussion and revisions, retained
until removal. A roster stops accepting edits at 256 events or one million
serialized characters. This preview does not settle growth, zero, tiers or world
structure. Story and narration experiments remain offline. Stock stories retain
their existing director. No arbitrary AI effects or generated encounters.

Release after activity checks and approval only. Apply additive migration 146
through normal startup. To roll back, first stop new station play, check stock
save compatibility, then revert the worker and keep both tables. Recheck
the next migration number before integrating held branches.

## What & where

| Part | File | Knows |
|---|---|---|
| Stories | `disbot/data/adventure/*.json`, read and checked by `services/adventure/story.py` | text and odds |
| Heroes | `services/adventure/heroes.py` | one row per hero |
| Levels | `services/adventure/levels.py` | Easy, Normal, Hard and Legend: one row each |
| One adventure | `services/adventure/state.py` | a value that goes to JSON and back |
| **Rules** | `services/adventure/rules.py` | all dice, damage and decisions; no Discord, no database |
| Rows | `services/adventure_service.py` (the only write seam), `utils/db/adventure.py`, migration 122 | locks and transactions |
| Look | `views/adventure/render.py` | a stored game becomes an embed and buttons |
| Messages | `views/adventure/painter.py` | brings Discord up to date with what is stored |
| Pictures | `services/adventure/illustrations.py`, `utils/db/adventure_pictures.py`, migration 126 | one picture for each scene, made once; [how](../operations/ai-image-generation.md#pictures-in-adventures) |
| AI storyteller | `services/adventure/storyteller.py`, migration 128 | tells a turn in its own words; [below](#the-ai-storyteller) |
| AI Dungeon Master | `services/adventure/director.py`, `recall.py` | picks from a scene's menu; [below](#the-dungeon-master) |
| AI stories | `services/adventure/inventor.py`, `shapes.py`, `simulation.py`, `library.py`, migration 129 | writes, builds, tries out and keeps a new story; [below](#stories-by-the-ai) |
| Presses | `views/adventure/presses.py`, `views/adventure/menu.py` | who pressed what |
| Clock | `disbot/cogs/adventure_cog.py` | ends turns, repaints what is behind |

## Reading back a game

On updated game messages, **Journal** opens a private snapshot for current
party members in that game channel or thread. Earlier and Later page through
completed turns. Reopen for updates. Scenes use the current story catalog.
An old turn cannot reconstruct every unchosen option. The journal never reads
pending ballots into the recap. The original game buttons still control play.

**My moves & more** shows the special move's next usable combat round. Learned
specials share the same wait. The party ending counts actual roll assistance,
checks, support casts and weakness hits. A cast does not establish how many
HP it saved. Damage totals can include overkill.

Typed actions use the visible scene and up to eight carried item labels.
A proposed choice still needs confirmation. Missing or ambiguous matches
leave buttons available. The storyteller falls back to written events on a
repeated reply or a verbatim preview of five or more words. This check cannot
detect every contradiction or paraphrase. No new AI call is required.

## How a turn goes

1. A button's id holds the adventure, the turn and the choice (`adventure:pick:12:5:fish`). The interaction
   router brings it in, so it works the same after a restart.
2. The service locks the row, checks player, turn and choice, and notes it.
3. When everybody chose (or time is up) the rules work the turn out into **events**. State, journal row and
   new deadline are saved in one transaction.
4. The painter shows it. When Discord refuses, the clock tries again: a message is never a second roll.

## The AI storyteller

After a turn the page is there at once with the written text. The painter then has the turn told
(`Painter._retell`), and when the words come while that turn is still on show, they take the place of the written
text. The rolls, damage and items under it are always the game's own lines.

- **It can't change anything.** It gets the lines the players read, the place, how the heroes are doing, the last
  two texts and what the party did before (`recall.so_far`: up to 8 turns from the journal), and gives back text.
  Members' names and ids are never sent: heroes are "the Mage".
- **As a Dungeon Master** it may tie back to one of those earlier deeds when it bears on the moment. Only the prompt
  holds it to that; no code checks that a memory is true.
- **Three switches:** the bot's (`AI_ENABLED`, and `AI_TASK_ADVENTURE_TELL_ENABLED=false` to stop only this), the
  server's AI switch (`!ai`) and **ai_storyteller** in the adventure settings. That one is on by default since
  2026-12-24 (the owner: "it should be available on all servers"), so a server that has AI on has it; staff can turn it off.
- **Two limits:** 60 calls for one adventure and 200 for one server on one day (UTC), counted before the call.
  The owner can change them [for one server](#ai-limits).
- **Not shown:** an answer with a digit in it (numbers are the game's) or a link, one the safety check refuses or can't
  check, and one that takes more than 20 seconds. Markup and mentions are taken out, half a sentence is cut off.
  How much the check allows is the server's [story mode](#story-modes-and-picture-levels).
- **Cost, measured 2026-12-24** with `gpt-4o-mini`: about $0.00016 for a turn, $0.003 for a story of 20 turns, 2 seconds
  for an answer. The limit of one server is then about $0.03 a day.

**Typing what you do.** With the same switch there is **Say what you do** under a turn. The AI gets the choices that are
open and the typed words, and answers with the key of one choice or "none" (`services/adventure/listener.py`,
`views/adventure/saying.py`). The player confirms it, then it goes the way of a press. Typed text is not stored or logged.
It counts for the same limits and costs about $0.00006. Measured 2026-12-24: 20 sentences, English and Dutch, each
twice: every one right or "none", except that a bare order to choose an allowed move is followed.

## Story modes and picture levels

**For the whole server or for one channel.** A channel's own choice comes first, a thread follows its channel, and without
one the server's counts (`services/adventure/places.py`, migration 145). `place_id` says which channel counts; a game keeps it
in `adventures.mode_channel_id`. Stories show only where the mode allows them. Portraits and server backgrounds follow the
server. A choice of Open in one channel asks once more too.

Admins choose with `!adventuremode` / `/adventuremode` (or `!settings`): `services/adventure/modes.py` has the words,
`core/runtime/ai/content_levels.py` the limits. Owner, Q-0294.

| Story mode | For | What the AI may write |
|---|---|---|
| Gentle | children, sensitive players | picture-book bumps, nothing scary |
| **Standard** (as before) | everybody | fights without blood, nobody dies |
| Mature | adults | blood, death, swearing, dark themes, no gore |
| Open | adults who know each other | nearly anything, gore included; asks the admin once more |

- **It works in three places:** the instructions for the writer (`inventor`), those for the storyteller, and the limit of
  the safety check over the idea, every text of a story and every told turn. Typed moves only pick a button, as before.
- **In no mode:** sexual content, anything sexual about minors, threats against real groups, real instructions for violence or
  self-harm. The AI provider can refuse more by itself; then no story comes, or the written text stays.
- **A story keeps its mode.** One that is rougher than the server's mode now is hidden and can't be started (admins can remove it in the panel); a running one
  goes on and is told in the new mode. The three written stories are the same in every mode.
- **Pictures** have their own choice, also for `/imagine`: Gentle (no fights), Standard (as before), Bold (some blood on
  make-believe fights, never gore). Portraits and server backgrounds never go above Standard. Each level keeps its own
  pictures; Bold only makes new ones for dark scenes and mature stories.
- **Choosing a stricter mode works at once:** an open invitation for a rougher story can't begin, words told in a rougher
  mode are hidden (`adventure_turns.told_mode`, migration 144), a picture that was being made is not delivered, and the one on
  a fight's page is replaced at the next repaint. Messages that are already in the channel stay as they are.
- **When the choice can't be read** nothing is told or pictured: never a guess that is too loose.
- **Measured 2027-01-01** (text only): gore scores 0.78 to 0.93 on graphic violence, a wounded knight 0.36 to 0.40. In each
  of Gentle, Mature and Open real stories were written, kept and passed the simulator. The bold question passed 23 of 24 fights and refused 39
  of 39 others three times out of three (`scripts/measure_fight_check.py --bold`). No picture was made in that test.

### AI limits

Only the owner of the bot sees **AI limits** in the same panel, because the AI costs him money (Q-0295). One server can get other
numbers than the usual ones in `config.py`: new stories a day (3), stories kept (12, at most 20), AI texts for one adventure (60)
and for the server a day (200). 0 switches that off. `services/adventure/limits.py`, table `adventure_ai_limits`. Pictures have
their own budget, [set for the whole bot](../operations/ai-image-generation.md#changing-the-budget).

## The Dungeon Master

A scene can have a menu in its story file (`between`): what may happen after it, before the next scene. An entry is a
**side scene**, an **enemy** or a **find**, and **nothing** is always allowed. The AI picks one by its title.

- **When:** after the page of a scene is on show, while the party is still choosing. So it can't delay or change a
  turn. When the answer is not there by the time the party leaves, nothing is put in.
- **What it gets:** the place, the heroes (never members), what they carry, the lines of `recall.so_far` (earlier
  choices from the journal) and the menu.
- **What it can do:** only store that title with the adventure (`adventure_service.keep_plan`, `rules.plan`). The
  find's health and items, and the enemy's numbers, are the story file's.
- **Off, late, over budget, nonsense:** the written story, exactly as before.
- **Same switches and limits** as the storyteller (task `adventure.tell`), so one adventure's 60 calls are shared.
- A detour adds turns, and every roll and move trains as usual (under the daily soft cap of game XP).
- **Stories by the AI have no menus yet.**

**In the story file.** A detour is a scene like any other whose every outcome goes to `"onward"`: on to where the
party was going. It is on exactly one menu and nothing else leads to it. At most three entries; no menu right before
an ending. `needs` shows an entry only to a party with that item. A find can give items and up to 8 health; one
that would only give what the party already has is left out.
`story.check` refuses anything else. Check the odds with `python tools/game_sim/adventure_sim.py 200 --menus`.

**An added fight costs health the last fight will miss.** Keep a detour enemy small: at health 10 and damage 5 the two
in the mountain took up to 14 points off a weak party's odds against the dragon. The `hardest` column of `--menus` does
not try every combination (a side scene that heals can hide the cost), so after changing a detour enemy also check the
pair of fights alone, as `test_the_mountain_stays_winnable_after_both_added_fights` does.

### Recover a running game after disabling the director

If a release needs to stop making new choices, disable the existing storyteller
switch for the affected server. This also pauses new narration. A request already
in flight may finish. Keep the menu-aware worker, state reader and all three story
files in place. A stored choice still applies on departure and a detour still
returns to its recorded destination. Check the party can resume and complete
the game with no further direction.

Do not deploy the pre-menu worker over these saves. It cannot interpret
`planned`, `onward`, detour scenes or The Night Express. If a binary fix is
needed, keep those readers, rules and stories and disable scheduling of new
direction on that compatible revision. Never rewrite a saved party to fit an
older build. Before release, run the director and menu tests with a disposable
PostgreSQL database, then check an actual suspended party in QA.

## Stories by the AI

With the same switch there is **Invent a story** under **New adventure**, for whoever may start one. The AI fills in a
form; code turns it into a story in the format below. So the AI never sets a number, a key or where a scene leads.

- **`shapes.py`** has two fixed shapes, a journey and a company, and the form. The AI picks words such as "hard" or
  "tough"; the code has the numbers. A text that names one of the form's own keys is refused. A choice whose words use
  the item that helps it is offered only to who has that item.
- **Nobody sees it before it passed** the safety check over every text, `story.check` and the simulator
  (`simulation.py`, the same player as the tool). About 360 plays for each strength of the last enemy, which gets up to 10 per cent
  weaker or stronger each time: at least 85% won on Normal by the weakest party, 55 to 95% alone on Hard, every ending
  reached. What does not pass is thrown away and the member is told so.
- **Kept for that server only** (`library.py`, `adventure_stories`), never changed after that. Staff can remove one,
  not while somebody plays it. Its scenes get pictures from the same budget as the others.
- **Limits:** three tries for one server on one day and twelve kept stories.
- **Cost, measured 2026-12-24** with `gpt-5.4-mini`: about $0.011 for a story, 16 seconds to write. In the end
  8 of 8 passed. `gpt-4o-mini` costs a tenth of that, but its stories were dull and 1 in 4 was refused.

## Add a story

One JSON file in `disbot/data/adventure/`. Copy the shape of `aethermoor.json`. A scene has options, a fight or an
ending, or tasks to do together. `story.check` refuses a dead end, a circle, an unknown name and a text that is too long; a test plays
every story 360 times at random to an ending. Then run `python tools/game_sim/adventure_sim.py` for the odds.

- Everything somebody can have or know is an **item**. Items open options (`needs`), help a roll
  (`helped_by`, +4) and weaken an enemy (`weakened_by`).
- **Pictures** follow the scene. `look` names one of the looks in `services/adventure/looks.py` (`storybook`, `dark`;
  a new one is one line there): once for the story, and again on a scene that needs another. Storybook for calm, funny
  and friendly scenes, dark for big fights and dangerous places. `picture` says what must be visible. Use it when the
  text compares ("like a cat" gives a dragon cat ears) and name everything (no wings unless you say so), but nothing
  that the players do not know yet. Without it the title and text are used.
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

- **Together:** everybody takes a different task at the same time, one task per skill. Two on one task leave one
  undone. Who is alone at something they are not good at (less than +2, die not trained to 5) rolls twice and keeps
  the lower one. With three or more tasks one may go wrong; each one that does costs everybody health. Alone you
  pick one task.
- **Enemies with an answer:** `heals` and `scales` work until somebody hits the weak side, poisons or trips it; then it
  is open for two rounds. Hitting back while defending counts too. A party of one meets 40% of it, two 70%, three 90%. `half` gives another weak side below
  half of its health.
- **Legend** is for a team that learned many skills. Losing costs nothing there either.

## Mixed teams (2026-12-24, simulated, The Sleeping Mountain, dragon beaten)

| Party | Hard, nothing learned | Legend, first rings | Legend, everything |
|---|---|---|---|
| one of each | 100% | 58% | 95% |
| four of the same | 5 to 49% | 0 to 44% | 60 to 95% |
| one hero | 73 to 93% | 35 to 47% | 88 to 96% |

The bridge on Normal goes well for 75% of mixed teams and 20 to 25% of four of the same (Wanderers 60%). Again:
`python tools/game_sim/adventure_sim.py 100`.

## Balance (2026-12-24, simulated, last fight of Aethermoor won)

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
- The Sleeping Mountain alone, as a Warrior: a task he is bad at, the giant healing, the dragon changing halfway and
  opening, an ending. Not yet live: tasks with two or more players, Legend.
- The AI storyteller, alone: a story told to its ending, also through a restart of the bot; typed choices in Dutch and
  English, a learned move by typing, and a text that tried to trick the AI (nothing happened, nobody pinged); a story
  made by the AI, with its pictures, played to an ending; a second one, about a Dutch subject, accepted but not played.
- Found and fixed: companions for a hero who plays alone, an enemy told as hitting back while it only prepared, and
  choices with an item that the player did not have.
- Never seen live: three or four players, a server where the bot may not make threads. Of the storyteller: two or more
  players, a reached limit, an AI that fails during a story, removing an AI story, and a second server where it is on
  only because of the default.

## Not stored

Chat messages. The journal (`adventure_turns`) holds the visited scene, choices, resolved events and optional narration.

## Ticket Engine playtest · 2027-01-02

Use **/adventure → My characters → Create character**. Enter four numbers in Might, Agility, Wits, Heart order totalling 100. Leave rules blank for free manual review. For a ghost, explain its limits, discuss an exception, edit the draft and request AI review. Check the rules before **Confirm & select**.

Both players select independently. In the same channel, open **/adventure → Ticket Engine** to invite or join. Wait for the updated board before acting. Each proposal needs confirmation. If the panel expires or Discord reports an interaction failure, reopen Ticket Engine and resume. Check the journal before retrying. A failed lift spends the charge. When steam reaches zero, escape together.

The two-account release test covered private creation, discussion, correction, review, written plans, quick actions, pause, recovery and a five-turn escape. A reference to an existing distraction was mistaken for a second move. The follow-up shares only the public engine condition with the interpreter. Recheck this interpretation after deployment. Safety checks still fail closed and a timeout can consume a text allowance even before generation.
