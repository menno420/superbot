"""How often one build beats another in a duel, when both play as well as they can.

    python tools/game_sim/fight_sim.py                 # the numbers of the duels today
    python tools/game_sim/fight_sim.py builds          # every build against every build
    python tools/game_sim/fight_sim.py builds --tier all --duels 2000

Two steps, both on the real rules, so it cannot drift from the game:

1. **Think.** ``engine.play_round`` is run with scripted dice for every pair of
   moves, which gives the odds of a round. From those the best mix of moves for
   both players is worked out for every state (health of both, resting special
   moves), backwards from the last round.
2. **Measure.** Real ``Duel`` objects are played, both sides following that mix.
   Every percentage printed comes from this step, with its own seed.

Thinking rounds health to 15 steps and counts a critical hit as its average;
measuring does neither. Learned skill moves are left out: they are training,
not gear. The same seed gives the same numbers.

Added 2026-12-29 with staffs, bows and robes, to choose their rules (the scripts
that chose the older fight numbers were never in the repository). Unverified
beyond reproducing the numbers of 2026-12-24: compare a few results with the
game before trusting it far, and delete it if it proves unreliable.
"""

from __future__ import annotations

import argparse
import itertools
import os
import random
import statistics
import sys
from collections import Counter
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from operator import mul
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2] / "disbot"))

from services.duel_run import DuelRun  # noqa: E402
from services.fights import engine  # noqa: E402
from services.fights.duel import Duel, Duelist  # noqa: E402
from services.fights.moves import (  # noqa: E402
    ATTACK,
    DEFEND,
    IMPROVISE,
    MOVES,
    SPECIAL,
    TRICK,
)
from services.quiz.levels import LEVELS  # noqa: E402
from utils import equipment  # noqa: E402
from utils.characters import CHARACTERS, WANDERER  # noqa: E402

LEVELS_OF_HEALTH = 16  # 0 is down, 15 is unhurt
_RESTS = 4  # ready, or 1 to 3 rounds to wait
_SWEEPS = 24  # rounds looked ahead at most
_SETTLED = 0.002

#: The full sets: one piece of a tier in every fighting slot.
_FAMILIES = {
    equipment.WEAPON: "sword",
    equipment.SHIELD: "shield",
    equipment.HELMET: "helmet",
    equipment.CHESTPLATE: "chestplate",
    equipment.LEGGINGS: "leggings",
    equipment.BOOTS: "boots",
}
WEAPONS = ("sword", "staff", "bow")
BODIES = ("chestplate", "robe")


@dataclass(frozen=True)
class Build:
    """Somebody to fight with: a character and what they wear."""

    character: str = WANDERER
    tier: str = ""  # empty: no gear
    weapon: str = "sword"
    body: str = "chestplate"

    @property
    def label(self) -> str:
        if not self.tier:
            return f"{self.character}, no gear"
        return f"{self.character} {self.tier} {self.weapon}+{self.body}"

    def worn(self) -> dict[str, str]:
        if not self.tier:
            return {}
        families = _FAMILIES | {
            equipment.WEAPON: self.weapon,
            equipment.CHESTPLATE: self.body,
        }
        worn = {slot: f"{self.tier} {family}" for slot, family in families.items()}
        unknown = [name for name in worn.values() if not equipment.slot_for(name)]
        if unknown:
            raise ValueError(f"there is no {unknown[0]}")
        return worn

    def duelist(self, key: int) -> Duelist:
        stats = equipment.compute_stats(self.worn())
        return Duelist(key, self.label, self.character, stats)


# ---------------------------------------------------------------------- thinking


class _Script:
    """Dice that follow a path, to walk every way a round can go."""

    def __init__(self, path: list[int]) -> None:
        self.path = path
        self.sizes: list[int] = []
        self.weight = 1.0

    def _pick(self, values: list):
        at = len(self.sizes)
        self.sizes.append(len(values))
        self.weight /= len(values)
        return values[self.path[at] if at < len(self.path) else 0]

    def randint(self, a: int, b: int) -> int:
        return self._pick([round(a + (b - a) * q) for q in (1 / 6, 1 / 2, 5 / 6)])

    def choice(self, values: Sequence):
        return self._pick(list(values))

    def random(self) -> float:
        return 1.0  # never critical: the hit already holds the average


def _every(run):
    """Every result of ``run(dice)`` with its chance."""
    paths: list[list[int]] = [[]]
    while paths:
        path = paths.pop()
        dice = _Script(path)
        result = run(dice)
        taken = path + [0] * (len(dice.sizes) - len(path))
        for at in range(len(path), len(dice.sizes)):
            paths += [taken[:at] + [other] for other in range(1, dice.sizes[at])]
        yield result, dice.weight


def _fighters(one: Duelist, two: Duelist) -> tuple[engine.Fighter, engine.Fighter]:
    pair = Duel(one, two).fighters  # as the game makes them
    for fighter in pair:
        fighter.hit *= 1 + 0.5 * fighter.critical  # a critical hit is half again
        fighter.critical = 0.0
    return pair


def _round_odds(one: Duelist, two: Duelist, first: str, second: str) -> Counter:
    """``{((heal, damage, drain), (heal, damage, drain)): chance}`` of one round."""

    def run(dice):
        pair = _fighters(one, two)
        for fighter in pair:  # hurt, so that nothing that heals is cut off
            fighter.health = round(fighter.most * 0.6)
        # Who improvises copies the other one; two of them get any move.
        seen = next(
            (f.special for f in pair if f.special not in ("", IMPROVISE)),
            "",
        )
        acts = {one.key: engine.act_of(first), two.key: engine.act_of(second)}
        dids = engine.play_round(pair, acts, dice, seen=seen)
        out = []
        for me, mine in zip(pair, dids, strict=True):
            drains = engine.SPECIALS.get(mine.special)
            drained = mine.healed if drains is not None and drains.drains else 0
            damage = sum(
                blow.amount
                for did in dids
                for blow in did.blows
                if blow.target == me.key
            ) + sum(blow.back for blow in mine.blows)
            out.append((mine.healed - drained, damage, drained))
        return tuple(out)

    odds: Counter = Counter()
    for result, chance in _every(run):
        odds[result] += chance
    return odds


def _rests(one: Duelist, two: Duelist, side: int, move: str) -> list[int]:
    """How long the special move rests after *move*, per rest before it."""
    after = []
    for before in range(_RESTS):
        pair = _fighters(one, two)
        pair[side].rest = before
        acts = {pair[side].key: engine.act_of(move)}
        engine.play_round(pair, acts, _Script([]))
        after.append(min(_RESTS - 1, pair[side].rest))
    return after


def _spot(health: float, most: int) -> tuple[tuple[int, float], ...]:
    """Health as steps of the grid, shared between the two nearest."""
    if health <= 0:
        return ((0, 1.0),)
    step = min(health, most) / most * (LEVELS_OF_HEALTH - 1)
    if step <= 1:
        return ((1, 1.0),)
    low = int(step)
    if step - low < 1e-9:
        return ((low, 1.0),)
    return ((low, low + 1 - step), (low + 1, step - low))


def _ahead(one: int, two: int) -> float:
    return 1.0 if one > two else 0.0 if one < two else 0.5


def _cell(odds: Counter, h1: int, h2: int, most: tuple[int, int]):
    """``(sure, spots, weights)``: the value of a round that starts at h1, h2."""
    top = LEVELS_OF_HEALTH - 1
    now = (h1 / top * most[0], h2 / top * most[1])
    sure = 0.0
    later: Counter = Counter()
    for result, chance in odds.items():
        left = []
        for (heal, damage, drain), health, full in zip(result, now, most, strict=True):
            after = min(full, health + heal) - damage
            if after > 0 and drain:
                after = min(full, after + drain)
            left.append(after)
        if left[0] <= 0 and left[1] <= 0:
            sure += chance * _ahead(h1, h2)
        elif left[0] <= 0:
            continue
        elif left[1] <= 0:
            sure += chance
        else:
            for a, wa in _spot(left[0], most[0]):
                for b, wb in _spot(left[1], most[1]):
                    later[a * LEVELS_OF_HEALTH + b] += chance * wa * wb
    return sure, tuple(later), tuple(later.values())


def _matrix(game: list[list[float]]) -> tuple[float, list[float], list[float]]:
    """``(value, mine, theirs)`` of a zero-sum game; rows want it high."""
    rows, columns = len(game), len(game[0])
    floors = [min(row) for row in game]
    ceilings = [max(row[j] for row in game) for j in range(columns)]
    low, high = max(floors), min(ceilings)
    if high - low < 1e-9:  # one best move for both
        mine, theirs = [0.0] * rows, [0.0] * columns
        mine[floors.index(low)] = 1.0
        theirs[ceilings.index(high)] = 1.0
        return low, mine, theirs
    # The simplex method on "as much as possible of x, with (game + 1) x <= 1".
    width = columns + rows + 1
    table = [[0.0] * width for _ in range(rows)]
    for i, row in enumerate(game):
        table[i][:columns] = [value + 1.0 for value in row]
        table[i][columns + i] = 1.0
        table[i][-1] = 1.0
    goal = [-1.0] * columns + [0.0] * (rows + 1)
    basis = [columns + i for i in range(rows)]
    for _ in range(60):
        enter = min(range(width - 1), key=goal.__getitem__)
        if goal[enter] >= -1e-9:
            break
        leave, ratio = -1, 0.0
        for i in range(rows):
            if table[i][enter] > 1e-9:
                here = table[i][-1] / table[i][enter]
                if leave < 0 or here < ratio - 1e-12:
                    leave, ratio = i, here
        pivot = table[leave][enter]
        table[leave] = [value / pivot for value in table[leave]]
        for i in range(rows):
            if i != leave and table[i][enter]:
                factor = table[i][enter]
                table[i] = [
                    a - factor * b for a, b in zip(table[i], table[leave], strict=True)
                ]
        factor = goal[enter]
        goal = [a - factor * b for a, b in zip(goal, table[leave], strict=True)]
        basis[leave] = enter
    total = goal[-1]
    mine = [max(0.0, goal[columns + i]) / total for i in range(rows)]
    theirs = [0.0] * columns
    for i, column in enumerate(basis):
        if column < columns:
            theirs[column] = max(0.0, table[i][-1]) / total
    return 1.0 / total - 1.0, mine, theirs


@dataclass
class Plan:
    """The best mix per state ``(health, health, rest, rest)``."""

    value: float  # the first one's share of the wins, as thought
    states: dict[tuple[int, int, int, int], tuple[tuple, list, tuple, list]]


def think(one: Duelist, two: Duelist, moves: Sequence[str] = MOVES) -> Plan:
    """Work out the best mix for both, backwards from the last round."""
    n = LEVELS_OF_HEALTH
    most = tuple(f.most for f in _fighters(one, two))
    odds = {(a, b): _round_odds(one, two, a, b) for a in moves for b in moves}
    nexts = [{move: _rests(one, two, side, move) for move in moves} for side in (0, 1)]
    cells = {
        (h1, h2): {pair: _cell(odds[pair], h1, h2, most) for pair in odds}
        for h1 in range(1, n)
        for h2 in range(1, n)
    }
    waits = sorted(
        {r for side in nexts for after in side.values() for r in after} | {0},
    )
    rests = [(r1, r2) for r1 in waits for r2 in waits]
    start = (n - 1) * n + (n - 1)
    value = {rest: [_ahead(h // n, h % n) for h in range(n * n)] for rest in rests}
    states: dict = {}
    before = 0.5
    for sweep in range(_SWEEPS):
        new = {rest: list(table) for rest, table in value.items()}
        for r1, r2 in rests:
            mine = tuple(m for m in moves if m != SPECIAL or not r1)
            theirs = tuple(m for m in moves if m != SPECIAL or not r2)
            tables = [
                [(value[(nexts[0][a][r1], nexts[1][b][r2])], (a, b)) for b in theirs]
                for a in mine
            ]
            out = new[(r1, r2)]
            for (h1, h2), here in cells.items():
                game = []
                for row in tables:
                    line = []
                    for table, pair in row:
                        sure, spots, weights = here[pair]
                        line.append(
                            sure
                            + sum(map(mul, weights, map(table.__getitem__, spots))),
                        )
                    game.append(line)
                worth, x, y = _matrix(game)
                out[h1 * n + h2] = worth
                states[(h1, h2, r1, r2)] = (mine, x, theirs, y)
        value = new
        now = value[(0, 0)][start]
        if sweep >= 11 and abs(now - before) < _SETTLED:
            break
        before = now
    return Plan(value[(0, 0)][start], states)


# --------------------------------------------------------------------- measuring


@dataclass
class Result:
    wins: float  # the first one's share, a draw counts half
    thought: float
    rounds: float
    moves: Counter  # what both chose, when everything was possible


def _step(fighter: engine.Fighter, dice: random.Random) -> int:
    spots = _spot(fighter.health, fighter.most)
    if len(spots) == 1:
        return spots[0][0]
    return spots[0][0] if dice.random() < spots[0][1] else spots[1][0]


def measure(
    one: Duelist,
    two: Duelist,
    plan: Plan,
    duels: int,
    seed: int = 1,
) -> Result:
    """Play real duels, both following *plan*."""
    dice = random.Random(seed)
    won, rounds, chosen = 0.0, 0, Counter()
    for _ in range(duels):
        duel = Duel(one, two, dice=dice)
        first, second = duel.fighters
        while not duel.is_over:
            state = (
                _step(first, dice),
                _step(second, dice),
                first.rest,
                second.rest,
            )
            mine, x, theirs, y = plan.states[state]
            a = dice.choices(mine, x)[0]
            b = dice.choices(theirs, y)[0]
            if not first.rest and not second.rest:
                chosen.update((a, b))
            duel.choose(one.key, a)
            duel.choose(two.key, b)
            duel.play()
            rounds += 1
        won += 0.5 if duel.winner is None else duel.winner == one.key
    return Result(won / duels, plan.value, rounds / duels, chosen)


def fight(one: Build, two: Build, duels: int, moves=MOVES, seed: int = 1) -> Result:
    a, b = one.duelist(1), two.duelist(2)
    return measure(a, b, think(a, b, moves), duels, seed)


def _job(job: tuple[Build, Build, int, tuple[str, ...]]) -> Result:
    return fight(*job)


def many(pairs: Sequence[tuple[Build, Build]], duels: int, moves=MOVES) -> list[Result]:
    jobs = [(one, two, duels, tuple(moves)) for one, two in pairs]
    with ProcessPoolExecutor(os.cpu_count()) as pool:
        return list(pool.map(_job, jobs))


# ----------------------------------------------------------------------- reports


def _mix(chosen: Counter, moves: Sequence[str]) -> str:
    total = sum(chosen.values())
    return ", ".join(f"{move} {100 * chosen[move] / total:.0f}%" for move in moves)


def good_runs(level, runs: int = 600) -> list[int]:
    """How far players get who react to what the bot shows."""
    beaten = []
    for seed in range(runs):
        run, dice = DuelRun(level), random.Random(seed)
        while not run.is_over:
            duel = run.duel(Duelist(1, "You", "mage"), 2)
            duel.dice = dice
            while not duel.is_over:
                move = ATTACK
                if run.mood.winding_up:
                    move = DEFEND
                elif run.mood.guarding:
                    move = TRICK
                elif not duel.fighters[0].rest:
                    move = SPECIAL
                run.turn(duel, move)
            run.settle(won=duel.winner == 1)
        beaten.append(run.beaten)
    return beaten


def today(duels: int) -> None:
    basic = (ATTACK, DEFEND, TRICK)
    plain = fight(Build(), Build(), duels, basic)
    print("Two perfect players without special moves:")
    print(f"  {_mix(plain.moves, basic)}; the first wins {plain.wins:.0%}")

    tiers = equipment.TIER_ORDER
    gaps = [
        (Build(tier=low), Build(tier=high))
        for low, high in zip(tiers, tiers[1:], strict=False)
    ]
    gaps.append((Build(), Build(tier="diamond")))
    print("\nFull sword sets, both Wanderers:")
    for (low, high), result in zip(gaps, many(gaps, duels), strict=True):
        print(f"  {low.label:34} against {high.label:40} wins {result.wins:.0%}")

    heroes = list(itertools.combinations(CHARACTERS, 2))
    pairs = [(Build(one), Build(two)) for one, two in heroes]
    print("\nTwo characters without gear:")
    for (one, two), result in zip(heroes, many(pairs, duels), strict=True):
        print(f"  {one:9} against {two:9} wins {result.wins:.0%}")

    print("\nEndless run, half of the players who watch the bot beat at least:")
    for level in LEVELS.values():
        print(f"  {level.label:7}{statistics.median(good_runs(level)):g}")


def _gear_name(build: Build) -> str:
    return f"{build.weapon}+{build.body}"


def builds(tiers: Sequence[str], duels: int, characters: Sequence[str]) -> int:
    """Every build against every other one of its tier; the number outside 40-60."""
    worst = 0
    for tier in tiers:
        made = [
            Build(character, tier, weapon, body)
            for character in characters
            for weapon in WEAPONS
            for body in BODIES
        ]
        pairs = list(itertools.combinations(made, 2))
        results = many(pairs, duels)
        outside = [
            (one, two, r.wins)
            for (one, two), r in zip(pairs, results, strict=True)
            if not 0.40 <= r.wins <= 0.60
        ]
        worst = max(worst, len(outside))
        print(f"\n=== {tier}: {len(made)} builds, {len(pairs)} pairs ===")

        print("Same character on both sides, how often the row beats the column")
        names = [_gear_name(b) for b in made[: len(WEAPONS) * len(BODIES)]]
        shares: dict[tuple[str, str], list[float]] = {}
        for (one, two), result in zip(pairs, results, strict=True):
            if one.character == two.character:
                a, b = _gear_name(one), _gear_name(two)
                shares.setdefault((a, b), []).append(result.wins)
                shares.setdefault((b, a), []).append(1 - result.wins)
        print(" " * 18 + "".join(f"{name:>18}" for name in names))
        for row in names:
            cells = []
            for column in names:
                values = shares.get((row, column))
                cells.append(
                    f"{min(values):.0%}-{max(values):.0%}" if values else "-",
                )
            print(f"{row:18}" + "".join(f"{cell:>18}" for cell in cells))

        print("Each build against all builds of all characters: mean, lowest, highest")
        for build in made:
            mine = [
                r.wins if one == build else 1 - r.wins
                for (one, two), r in zip(pairs, results, strict=True)
                if build in (one, two)
            ]
            print(
                f"  {build.label:44}{statistics.mean(mine):4.0%}"
                f"{min(mine):6.0%}{max(mine):6.0%}",
            )
        print(f"Outside 40-60%: {len(outside)} of {len(pairs)}")
        for one, two, wins in sorted(outside, key=lambda o: -abs(o[2] - 0.5)):
            winner, loser, share = (
                (one, two, wins) if wins > 0.5 else (two, one, 1 - wins)
            )
            print(f"  {winner.label} beats {loser.label}: {share:.0%}")
    return worst


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("what", nargs="?", default="today", choices=("today", "builds"))
    parser.add_argument("--duels", type=int, default=2000, help="duels per pair")
    parser.add_argument(
        "--tier",
        default="silver",
        choices=(*equipment.TIER_ORDER, "all"),
    )
    parser.add_argument("--character", action="append", choices=tuple(CHARACTERS))
    args = parser.parse_args()
    if args.what == "today":
        today(args.duels)
        return
    tiers = equipment.TIER_ORDER if args.tier == "all" else (args.tier,)
    builds(tiers, args.duels, args.character or tuple(CHARACTERS))


if __name__ == "__main__":
    main()
