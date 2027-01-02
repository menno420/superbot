# Adventure rules at a glance

> **Status:** `reference` for stock Adventure and the isolated workshop experiment.
> Refresh the tables with `python tools/game_sim/adventure_catalogue.py`.
> [Plan](adventure-engine-plan-2026-12-24.md) · [Adventure](../subsystems/adventure.md)

## Reading a check

In stock Adventure, Might (Strength) covers force, Agility covers movement,
Wits covers analysis and Heart covers persuasion. The story chooses the skill.
Roll a d20 from the trained floor through 20, add class points (0–4),
rank bonuses, +2 per helper and +4 for a qualifying item. Meet or beat
the story target plus difficulty. Zero bonus still permits the roll.
A solo task below +2 and below a floor of 5 takes the lower of two rolls.
Second Chance can retry a miss once.

All six shared character stats use nonnegative training points, 100 per XP.
The character gives a starting level and learning rates. Going from level n
to n+1 costs 5n² + 50n + 100 XP, with no explicit level ceiling here.
Each mapped stat raises its die floor from 1 by one per three levels up to 10.
Magic instead adds 0–5 to specials at one per three levels. Luck has no direct
Adventure check. Outside Adventure, Heart adds two max HP per level.
Training lives on the member character. The journey snapshots die floors,
spell bonus, perks and up to three learned moves. Zero ranks add nothing.
The tables describe training sources, never an award from this preview.

**Workshop only.** Divide 100 whole points across the four checks. Any one
may receive 0–100. Each complete 25 gives +1 up to +4, including growth.
Zero means +0. Preserve raw points to retune later. A player unlock applies
independently to each character. Personal gains belong to one character.
Journey effects expire with play. Growth limits and zero semantics remain open.

## Reading a fight

HP runs from 0 (down) to the current maximum. Healing is capped there.
Maximum HP is class HP multiplied by the health perk factor, then rounded. Power is fixed by class.
A hit starts at 3.5 + power before modifiers. Base hero critical chance is
10%, increased by shared luck and critical perks. Hero armour caps at 60%.
Hit, trick, counter, special and healing percentages scale their own effects.
Weapons in the shared fighter model are sword, staff and bow. Adventure
uses class hit type and default weapon parameters. Damage kinds are force,
magic and cunning. Weakness multiplies damage by 1.30 and resistance by 0.85.

Enemy maximum HP is rounded after multiplying base HP by level factor,
1 + extra hero factor × additional party size (0–3), and 0.7 with a weakening
item. Damage adds the level shift. Base HP and damage are positive integers
(1–100 in these fixtures). Healing and scales are fractions from 0 to below
1 in the fixtures. Zero disables them. Their effectiveness is 40/70/90/100%
for 1/2/3/4 heroes. These values come from the story, with no training.
HP, rounds, shared rest, conditions and enemy intent persist in the journey.
Items are unique story keys held by the party until lost or the story ends.

Story actions are votes, tasks or combat choices. A director may insert a
side scene, enemy, find or nothing from the current menu. The standard foe
can Attack, Trick or Defend, spend a turn on `wind_up` and follow with
`big_hit`. Defend stops the big hit. Calm starts at zero and after two
ordinary attacks or tricks a wind-up is due. Trip cancels the telegraph.
The foe remembers the last non-copied special for Improvise. The fight ends
by round 16. A hero at zero rest can use any available special. Each use
sets one shared counter, ticking down on later ordinary rounds.

## Conditions and order

The party acts first. Within a side, healing precedes simultaneous hits,
then drain. A downed foe cannot retaliate. Poison ticks at round end before
expiry. Old durations decrease, then new statuses apply for three rounds.
A repeat refreshes the same key. Distinct modifiers multiply. Hostile
statuses require a damaging blow. Side buffs require the move to go through.
Starting another fight clears hero statuses and rest.

| Status key | Effect | Response |
|---|---|---|
| poison | Lose 5% maximum HP, rounded, at least 1 while standing | Second Wind clears it before the tick |
| weak | Confusion reduces outgoing hits by 30% | Second Wind or wait |
| strong | Bravery increases outgoing hits by 30% | Guard or wait |
| tough | Reduce incoming non-piercing hits by 30% | Weak Spot bypasses it |
| open | Stop regeneration and suppress scales for two further rounds | Hit a weakness, trip or poison to refresh |
| changed | One transition at or below half HP before regeneration, closing open | Read the new resistance and warning |

## Workshop effects

These are isolated experiments. A Heart check to distract needs 11
before difficulty. Once the Engine hears the call it expects the trick and
requires 15. Success lends +4 if the very next action is chaining the wheel
(Might, target 15). Chaining consumes the chain on success and prevents
pursuit on the following action. The wheel then comes free. This restriction
only affects movement. It leaves speech and ranged actions available where
offered. Escape targets the party at the exit. A free wheel and positive
steam block escape at a cost of one steam and 2 HP per hero (minimum 1). At zero steam the party can walk
out. The doors close after eight actions. Identical effects do not stack.
A written vent plan targets the engine with its pressure valve. Wits 15 drains all remaining steam. Phase prevents gripping the valve and physical chaining. Telekinesis lets a phased character
manipulate the chain and adds +2 once per scene. Overload adds +2 on the
first two rolls and costs 3 HP per further roll. Blinding, trapping, disarming,
exhaustion, bargaining and recruitment remain proposals here.

All six individuals below are invented game content. The Ticket Engine's
combat row comes directly from The Night Express. The other five can enter
standard fights as Enemy records. Their motives, sensory channels and
limitations provide scene context. They confer no extra combat powers.
Archetypes supply a check profile only. The encounter owns observed events,
steam and current conditions. A sense alone never implies knowledge.

<!-- registry tables -->

## Training

| Stat | Trained by | Check | Other use |
|---|---|---|---|
| Strength | mine, harvest, duel, duel_win | Might | +1 damage and mining power per 5 levels |
| Agility | fish | Agility | better rolls in adventures |
| Wits | craft, quick_craft, repair, quiz | Wits | better rolls in adventures |
| Magic | explore, battle_win | — | stronger special moves |
| Heart | collect_eggs, catch | Heart | more health in duels |
| Luck | explore, depth_record, fish | — | +1 luck per 5 levels |

## Hero classes

| Class | HP | Power | Type | Special | Might | Agility | Wits | Heart |
|---|---:|---:|---|---|---:|---:|---:|---:|
| Warrior | 34 | 4 | force | guard | 4 | 1 | 0 | 1 |
| Scout | 28 | 4 | force | trip | 1 | 4 | 1 | 0 |
| Mage | 25 | 3 | magic | fireball | 0 | 1 | 4 | 1 |
| Healer | 30 | 4 | magic | mend | 1 | 0 | 1 | 4 |
| Wanderer | 33 | 4 | force | improvise | 2 | 2 | 2 | 2 |

## Skill tree contributions

Maximum from all relevant ranks before equipment or combat caps.

- `hit` hits 7% harder
- `armour` 6% less damage
- `health` 14% more health
- `critical` +6% critical hits
- `tricks` tricks 22% harder
- `counter` hitting back 22% harder
- `specials` special moves 18% harder
- `healing` healing 18% stronger
- `second_chance` 30% of your failed rolls get a second try
- `roll_might` +3 on Might rolls
- `roll_agility` +3 on Agility rolls
- `roll_wits` +3 on Wits rolls
- `roll_heart` +3 on Heart rolls

## Combat actions

| Action | Effect | Shared rest in rounds |
|---|---|---:|
| Attack (`attack`) | a normal hit; it beats a Trick | — |
| Defend (`defend`) | a normal hit does little and you hit back, and a big hit does nothing | — |
| Trick (`trick`) | gets past who defends; fails against who attacks you | — |
| Special move (`special`) | the move of your character | — |
| Shield wall (`guard`) | nobody on your side is hurt this round, and a small hit | 3 |
| Trip (`trip`) | a small hit, and the enemy loses its turn | 3 |
| Fireball (`fireball`) | a very hard hit, but Defend stops it | 3 |
| Mend (`mend`) | everybody on your side gets health back | 3 |
| Improvise (`improvise`) | the last special move somebody made, or a random one | 3 |
| Heavy blow (`heavy_blow`) | a hard hit; Defend stops half of it | 3 |
| Stone skin (`stone_skin`) | a small hit, and your side is hurt 30% less for 3 rounds | 3 |
| Sidestep (`sidestep`) | nothing hits you this round, and a small hit | 3 |
| Poison blade (`poison_blade`) | a small hit, and poison for 3 rounds | 3 |
| Weak spot (`weak_spot`) | a good hit that no guard or armour helps against | 3 |
| Confuse (`confuse`) | a small hit, and the enemy hits 30% softer for 3 rounds | 3 |
| Drain (`drain`) | a normal hit, and you get that much health | 3 |
| Lightning (`lightning`) | anything from a tap to a huge hit | 3 |
| Second wind (`second_wind`) | you get a lot of health back, and poison and confusion are gone | 3 |
| Courage (`courage`) | a small hit, and your side hits 30% harder for 3 rounds | 3 |
| Coin toss (`coin_toss`) | heads: a huge hit; tails: nothing | 3 |
| Lucky charm (`lucky_charm`) | a normal hit, and your special moves rest only 1 round | 1 |

## Difficulty

| Level | Target shift | HP factor | Damage shift | Extra hero factor |
|---|---:|---:|---:|---:|
| Easy | -2 | 0.8 | -1 | 1.15 |
| Normal | +0 | 1.1 | +0 | 1.15 |
| Hard | +2 | 1.45 | +2 | 1.15 |
| Legend | +4 | 2.4 | +6 | 2.4 |

## Story resources and enemies

### The Lost City of Aethermoor

Items — Muddy map (`map`), Ferryman's whistle (`whistle`), Broken seal (`rune`), Bronze key (`key`), Glowing crystal (`crystal`), The guardian's true name (`name`), Jar of plums (`plums`)

- Drowned Watchman (`drowned`) · 26 HP · 5 damage · weak to magic · strong against — · heals 0% · scales 0%.
- Stone Guardian (`guardian`) · 46 HP · 6 damage · weak to cunning · strong against force · heals 0% · scales 0%.
- Bog Light (`wisp`) · 12 HP · 3 damage · weak to magic · strong against — · heals 0% · scales 0%.
- Helmet Crab (`crab`) · 12 HP · 3 damage · weak to force · strong against — · heals 0% · scales 0%.

### The Sleeping Mountain

Items — Smith's hammer (`hammer`), Sketch of the tunnels (`sketch`), The miners' logbook (`logbook`), Old lullaby (`song`), Miner's lamp (`lamp`), Breath of frost (`frost`), Whole lullaby (`lullaby`), Tin of tea (`tea`)

- Moss Giant (`moss`) · 30 HP · 5 damage · weak to magic · strong against — · heals 8% · scales 0%.
- Ember Dragon (`dragon`) · 46 HP · 6 damage · weak to magic · strong against force · heals 0% · scales 45%. At half HP weak to force, strong against magic.
- Angry Goat (`goat`) · 8 HP · 4 damage · weak to cunning · strong against — · heals 0% · scales 0%.
- Soot Imp (`imp`) · 8 HP · 4 damage · weak to magic · strong against — · heals 0% · scales 0%.

### The Night Express

Items — Rubber galoshes (`galoshes`), Page from the timetable (`timetable`), Sugar lumps (`sugar`), Long-spouted oil can (`oil`), Yellow ticket from 1981 (`stub`)

- Dining Car Swan (`swan`) · 26 HP · 5 damage · weak to cunning · strong against — · heals 0% · scales 0%.
- Self-Folding Bunk (`bunk`) · 16 HP · 3 damage · weak to force · strong against — · heals 0% · scales 0%.
- Hamper of Pigeons (`pigeons`) · 16 HP · 3 damage · weak to magic · strong against — · heals 0% · scales 0%.
- Ticket Engine (`engine`) · 45 HP · 6 damage · weak to cunning · strong against force · heals 0% · scales 0%.

## Invented individuals

### Ticket Engine (`engine`)

Literal automaton, steam inspector. Its last unpaid fare cost the driver a week's wages. **Goal** — Inspect every fare before the train stops.

Warrior checks · 45 HP · 6 damage · weak to cunning · strong against force · heals 0% · scales 0% · steam 2 · hearing, sight · immune to nothing listed.

**Warning** — The Engine raises both punches over its head. Steam whistles from its ears. **Counterplay** — A chained wheel stops pursuit. The boiler cannot refill here.

### Briar (`wolf`)

Protective wolf, injured sentry. A snare cut her paw while she dragged a cub clear. **Goal** — Keep strangers out of the den.

Scout checks · 18 HP · 4 damage · weak to cunning · strong against — · heals 0% · scales 0% · steam 0 · scent, hearing, sight · immune to nothing listed.

**Warning** — Briar crouches on three paws. **Counterplay** — She cannot give chase far. Leave the cub a path to safety.

### Mara (`guard`)

Wary human, bridge watch. The old bridge collapsed during her first watch. **Goal** — Bring the last refugees across.

Warrior checks · 30 HP · 5 damage · weak to magic · strong against force · heals 0% · scales 0% · steam 0 · hearing, sight · immune to nothing listed.

**Warning** — Mara braces her lance. **Counterplay** — She must stay by the winch. Help with the crossing.

### Vell (`vampire`)

Curious vampire, ink drinker. The library erased him from its rolls. **Goal** — Recover the stolen record of his name.

Mage checks · 36 HP · 6 damage · weak to force · strong against magic · heals 8% · scales 0% · steam 0 · hearing, vibration · immune to nothing listed.

**Warning** — The ink around Vell boils. **Counterplay** — A hard blow spills his ink and stops regeneration.

### Kiln (`elemental`)

Restless fire and tide, confluence elemental. The furnace cracked and let the sea in. **Goal** — Keep the glassworks warm through winter.

Wanderer checks · 38 HP · 6 damage · weak to cunning · strong against — · heals 0% · scales 25% · steam 0 · vibration, sight · immune to nothing listed.

**Warning** — Four currents knot together. **Counterplay** — Sustained overload consumes its core. Break the rhythm.

### Linn (`ghost`)

Patient ghost, platform echo. She used to ring the bell at midnight. **Goal** — Lead the lost to the last train.

Healer checks · 23 HP · 4 damage · weak to magic · strong against force · heals 0% · scales 0% · steam 0 · hearing, sight · immune to immobilize.

**Warning** — The station lights flicker. **Counterplay** — No grip without telekinesis. Follow the sound of the bell.
