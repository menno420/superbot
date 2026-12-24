# Characters, skills, fights and dice

> **Status:** `plan`, 2026-12-24. Approved by the owner in chat the same day (Q-0280). Folio:
> [adventure](../subsystems/adventure.md). Draft drawings and the measuring scripts are on the owner's laptop
> (`Hub/records/superbot-characters-2026-12-24`).

## Measured before the start

| What | Result |
|---|---|
| Only attacking against somebody who defends a third of the time | wins 80% |
| Two equal players, the one who starts | wins 71% |
| No gear against a full bronze set, or against Menno's gear | wins 0% |
| A full gear set one tier lower | wins about 1% |
| Adventure on Normal with four of the same hero | last fight won 97 to 100% |
| Adventure on Hard | four healers 60%, all others 98 to 100% |
| `!roll d20` | no answer |
| AI, ten rolls of a d20, asked twice | both times ten different numbers (chance about 1 in 230): made up |

Bugs: points in the Combat skill do nothing in duels, although the screen says so. `!character` and `!gear` leave
skill points out of the totals. `!gear` without gear points to the Workshop but has no button for it.
Unspent points are only visible on the Skills screen.

## Six stats

| Stat | Trained by | Used for |
|---|---|---|
| Strength | mining, duels | heavy hits, breaking things |
| Agility | fishing, quick games | dodging, climbing, sneaking |
| Wits | quiz, crafting, word games | puzzles, spotting weak points |
| Magic | creature battles, exploring | spells, sealed things |
| Heart | farm, catching creatures | health, healing, talking |
| Luck | finds and records | critical hits, better loot |

Adventures train the stat that you roll with. No coin game gives XP. The daily limit per game stays.

## Five characters

| | Starts with | Learns faster | Learns slower | Own move |
|---|---|---|---|---|
| Wanderer | nothing | see below | nothing | Improvise: copy the last move of a teammate |
| Warrior | Strength 3, Heart 2 | Strength x1.5, Heart x1.25 | Magic x0.75 | Shield wall |
| Scout | Agility 3, Luck 2 | Agility x1.5, Luck x1.25 | Heart x0.75 | Trip |
| Mage | Magic 3, Wits 2 | Magic x1.5, Wits x1.25 | Strength x0.75 | Fireball |
| Healer | Heart 3, Magic 2 | Heart x1.5, Magic x1.25 | Agility x0.75 | Mend |

The Wanderer gets 30% extra of all XP, spread over the other five stats. Simulated, 120 XP a day, mostly one game:

| After | Character: best stat / all together | Wanderer: best stat / all together |
|---|---|---|
| 1 month | 9 / 16 | 7 / 18 |
| 3 months | 14 / 30 | 12 / 38 |
| 1 year | 25 / 59 | 22 / 73 |

Everybody can master every stat. Changing character: first time free, then coins; stats stay.

## Skill trees

One tree per stat, in three rings (level 1, 10 and 20 of that stat). A level gives a point for that tree; a global
level gives a point for any tree. Every skill does something in a small game **and** in an adventure or fight.
Own moves belong to the character. You can learn everything, but take **four moves** into a fight or adventure:
that keeps choices and teams interesting for somebody who has everything.

## One fight engine

For duels, endless runs and adventures: rules without Discord, both sides choose at the same time.
- Attack, Defend and moves beat each other in turn, and big hits are announced.
- Armour takes a share of the damage, never a fixed amount, so nobody is without a chance.
- Hits are physical, magic or trick; enemies are strong against one and weak against another.
- Ranked duels with equal gear, free duels with your own.
- Creature battles keep their own element rules and share only the dice.

## Teams

Every obstacle has a good way for one or two stats and a costly way for the others: lost health, a detour or a
harder fight. Never a dead end. Four warriors get past a rune door, but it hurts. An enemy that heals itself
needs a big hit, poison or a trick, so four healers need a plan.

## The randomizer

One source of chance for all games, a command and an AI tool.
- `!roll`, `!roll 2d6+3`, `!roll 10-20`, best of two, worst of two, `!pick`, `!flip`, `!teams`.
- The bot rolls and shows the range and the result itself. The AI only gets the outcome.
- For fun the AI may choose any range. In a game it chooses the stat and easy, normal or hard; the code takes the
  range from your real stats, so nobody can talk the AI into a better one.

| Needed on a d20 | 1-20 | 5-20 | 10-20 | best of two |
|---|---|---|---|---|
| 11 | 50% | 62% | 91% | 75% |
| 14 | 35% | 44% | 64% | 58% |
| 17 | 20% | 25% | 36% | 36% |

10-20 is very strong, so it is the reward for a master: every 3 levels of a stat raise the lowest number by one, up to 10.

## Order

1. The randomizer, and the Combat skill counting in duels.
2. Characters, stats and the new gear card. Existing XP becomes stats, gear stays, spent points come back.
3. The fight engine.
4. The skill trees.
5. Obstacles and enemies that need a mixed team; staffs, bows and robes.

## Built (2026-12-24)

Steps 1 and 2. What differs from the text above:

- **Mining, Fortune and Crafting points did nothing either**, like Combat. They count now, with gentle effects
  (`rewards.extra_multiplier`), so mining income does not run away.
- **Spent skill points stay where they are** until step 4 replaces the old branches; then everybody gets them back.
- In an adventure you still pick any hero. Your trained stats come along with you: a better lowest roll for
  Strength, Agility, Wits and Heart, and stronger special moves for Magic (`rules.begin`).
- Improvise copies the last special move of a friend in this fight; without an example it is a random one.
  A lone Wanderer wins the last fight about as often as a Warrior (93% on Normal, 56% on Hard).
- Duels between members and adventures give game XP, under the same daily limit per game.

## Built: the fight engine (2026-12-24)

Step 3, in `services/fights`. The numbers come from calculating perfect play between two equal duelists.

| What | Before | Now |
|---|---|---|
| Best mix of Attack, Defend, Trick for two perfect players | only Attack | 47%, 28%, 25% |
| Advantage of who starts | 71% wins | none, both choose at once |
| A full gear set one tier lower | wins about 1% | wins about 42% |
| No gear against full diamond | wins 0% | wins about 7% |
| Two different characters against each other, perfect play | not possible | 44 to 56%, Healer against Warrior 61% |
| Endless run, half of the good players beat | 13, 10, 7 | 13, 10, 7 |
| Alone in the last fight on Hard, good play | 49 to 66% | 78 to 89% |

- The challenged member picks an equal duel (leaderboard) or one with own gear (gear wears, no leaderboard).
- Enemies in stories may have `weak` and `strong`: `force`, `magic` or `cunning`.
- An enemy shows its big hit and its guard; some of its normal turns are tricks, so only defending loses.
- Gear damage, armour and health in a duel are shares: every point helps a little less than the one before it.
- Not in this step: choosing four moves to take along (skill trees) and teams of members against each other. The
  engine already takes any number of fighters per side.

## Built: the skill trees (2026-12-24)

Step 4, in `utils/skill_trees.py` and `services/skill_service.py`: 36 skills, 12 of them special moves. Simulated
with 1200 to 1500 duels per number, 300 stories.

| What | Result |
|---|---|
| A learned move against the moves of the characters | wins 46 to 53% |
| All of one first ring against nothing learned | wins 53% |
| All six first rings (42 points) | wins 68% |
| Everything (72 points, about a year) with full Magic | wins 92%, like a diamond set |
| Alone in the last fight on Hard, nothing or everything learned | 43%, 81% |

- **Four moves** means the move of your character and three learned ones. Attack, Defend and Trick are always there:
  without one of them a fight has no answer to something.
- All special moves rest together. That keeps a beginner's one move worth using.
- Equal duels and endless runs stay equal: no skills and no learned moves.
- The first ring has a move as well, because level 10 takes about a month.
- The points of the old four branches came back. Titles for a full branch belong to a full tree now.
- Not in this step: enemies and obstacles that need certain skills. A party that learned everything wins every fight
  on Normal, so step 5 needs stronger enemies.

## Built: mixed teams (2026-12-24)

Step 5, without the staffs, bows and robes: tasks that a party does together, enemies that heal or have scales
until somebody finds the answer, a boss that changes its weak side, the level Legend, and a second story that
uses all of it (The Sleeping Mountain). Numbers and rules are in the [folio](../subsystems/adventure.md).

- Heroes stay a free choice per adventure, so a group can always make a mixed team.
- Alone you meet a small part of an enemy's healing and scales: one person can't have every answer.
- Aethermoor did not change. It is the easy first story.
- Left of the plan: staffs, bows and robes.
