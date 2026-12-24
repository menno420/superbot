"""Fair chance for everybody: dice, picks, coins and teams.

One place for the commands (``!roll``, ``!pick``, ``!flip``, ``!teams``) and for the
AI's ``roll_dice`` tool, so a number somebody sees always comes from the computer's
own random source and never from a language model.

Pure and stdlib-only. Every result carries ``line``, the text the bot shows.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass

MAX_DICE = 25
MAX_SIDE = 1_000_000
MAX_BONUS = 1_000_000
MAX_OPTIONS = 50
MAX_OPTION_LENGTH = 100

KEEP_ALL = "all"
KEEP_BEST = "best"
KEEP_WORST = "worst"

EXAMPLES = "`!roll d20`, `!roll 2d6+3`, `!roll 10-20` or `!roll d20 best`"

_SYSTEM = random.SystemRandom()

_DICE = re.compile(r"(\d*)\s*d\s*(\d+)")
_RANGE = re.compile(r"(-?\d+)\s*(?:-|–|\.\.|to)\s*(-?\d+)")
_BONUS = re.compile(r"([+-])\s*(\d+)$")
_KEEP = {
    "best": KEEP_BEST,
    "highest": KEEP_BEST,
    "advantage": KEEP_BEST,
    "adv": KEEP_BEST,
    "worst": KEEP_WORST,
    "lowest": KEEP_WORST,
    "disadvantage": KEEP_WORST,
    "dis": KEEP_WORST,
}


class DiceError(ValueError):
    """The request can't be rolled; the text is meant for the player."""


@dataclass(frozen=True)
class Dice:
    """What to roll: ``count`` numbers from ``low`` to ``high``, both included."""

    low: int = 1
    high: int = 6
    count: int = 1
    bonus: int = 0
    keep: str = KEEP_ALL

    def __post_init__(self) -> None:
        if not 1 <= self.count <= MAX_DICE:
            raise DiceError(f"I can roll 1 to {MAX_DICE} dice at a time.")
        if max(abs(self.low), abs(self.high)) > MAX_SIDE:
            raise DiceError(f"Numbers can go up to {MAX_SIDE:,}.")
        if self.high <= self.low:
            raise DiceError("The highest number must be above the lowest one.")
        if abs(self.bonus) > MAX_BONUS:
            raise DiceError(f"The bonus can be {MAX_BONUS:,} at most.")
        if self.keep not in (KEEP_ALL, KEEP_BEST, KEEP_WORST):
            raise DiceError("Keep all dice, the best one or the worst one.")
        if self.keep != KEEP_ALL and self.count < 2:
            object.__setattr__(self, "count", 2)

    @property
    def label(self) -> str:
        if self.low == 1:
            die = f"d{self.high}"
            many = f"{self.count}{die}" if self.count > 1 else die
        else:
            die = f"{self.low} to {self.high}"
            many = f"{self.count} × {die}" if self.count > 1 else die
        if self.keep != KEEP_ALL:
            many = f"{self.keep} of {self.count}, {die}"
        return many + (f" {self.bonus:+d}" if self.bonus else "")


@dataclass(frozen=True)
class Rolled:
    dice: Dice
    faces: tuple[int, ...]
    total: int

    @property
    def line(self) -> str:
        shown = ", ".join(map(str, self.faces))
        if len(self.faces) == 1 and not self.dice.bonus:
            return f"🎲 {self.dice.label}: **{self.total}**"
        return f"🎲 {self.dice.label}: {shown} → **{self.total}**"


def parse(text: str) -> Dice:
    """Read ``2d6+3``, ``10-20``, ``20``, ``d20 best``; empty is one normal die."""
    keep = KEEP_ALL
    words = []
    for word in text.lower().split():
        if word in _KEEP:
            keep = _KEEP[word]
        else:
            words.append(word)
    rest = " ".join(words)
    if len(rest) > 60:
        raise DiceError(f"I don't understand that roll. Try {EXAMPLES}.")
    if not rest:
        return Dice(keep=keep)
    if whole := _RANGE.fullmatch(rest):
        return Dice(int(whole[1]), int(whole[2]), keep=keep)
    if rest.isdecimal():
        return Dice(1, int(rest), keep=keep)
    bonus = 0
    if tail := _BONUS.search(rest):
        bonus = int(tail[1] + tail[2])
        rest = rest[: tail.start()].strip()
    if whole := _DICE.fullmatch(rest):
        return Dice(1, int(whole[2]), int(whole[1] or 1), bonus, keep)
    raise DiceError(f"I don't understand that roll. Try {EXAMPLES}.")


def roll(dice: Dice, rng: random.Random = _SYSTEM) -> Rolled:
    faces = tuple(rng.randint(dice.low, dice.high) for _ in range(dice.count))
    kept = {KEEP_BEST: max, KEEP_WORST: min}.get(dice.keep, sum)(faces)
    return Rolled(dice, faces, kept + dice.bonus)


def split_options(text: str) -> list[str]:
    """``a, b, c``, ``a or b``, one per line, or loose words."""
    parts = re.split(r"\s*[,\n|]\s*(?:or\s+)?", text.strip())
    if len(parts) < 2:
        parts = re.split(r"\s+or\s+", text.strip(), flags=re.IGNORECASE)
    if len(parts) < 2:
        parts = text.split()
    return clean_options(parts)


def clean_options(options: list[str]) -> list[str]:
    found = [" ".join(str(o).split())[:MAX_OPTION_LENGTH] for o in options]
    found = [o for o in found if o]
    if len(found) < 2:
        raise DiceError("Give me at least two things, with commas between them.")
    if len(found) > MAX_OPTIONS:
        raise DiceError(f"I can take {MAX_OPTIONS} things at most.")
    return found


def pick(options: list[str], rng: random.Random = _SYSTEM) -> tuple[str, str]:
    """One of *options* and the line to show."""
    options = clean_options(options)
    chosen = rng.choice(options)
    return chosen, f"🎯 Picked from {len(options)}: **{chosen}**"


def flip(rng: random.Random = _SYSTEM) -> tuple[str, str]:
    side = rng.choice(("Heads", "Tails"))
    return side, f"🪙 **{side}**"


def teams(
    options: list[str],
    count: int = 2,
    rng: random.Random = _SYSTEM,
) -> tuple[list[list[str]], str]:
    """Shuffle *options* into *count* teams whose sizes differ by one at most."""
    options = clean_options(options)
    if not 2 <= count <= len(options):
        raise DiceError("Every team needs somebody: make 2 teams or more.")
    rng.shuffle(options)
    made = [options[start::count] for start in range(count)]
    return made, "\n".join(
        f"👥 **Team {n}:** {', '.join(team)}" for n, team in enumerate(made, 1)
    )


# --- does somebody ask for chance? -----------------------------------------

_ASKS = re.compile(
    r"\b(?:roll|throw|gooi|rol)\b.{0,40}\b(?:\d*d\d+|dice|die|dobbelste\w+)\b"
    r"|\b(?:flip|toss)\b.{0,15}\bcoin\b|\bheads or tails\b|\bkop of munt\b"
    r"|\brandom (?:number|pick|choice|roll)\b|\bwillekeurig getal\b"
    r"|\b(?:pick|choose|kies)\b.{0,80}\b(?:at random|randomly|willekeurig)\b"
    r"|\b(?:random|randomly)\b.{0,20}\b(?:pick|choose|select)\b"
    r"|\brandom teams\b|\b(?:dice|die) decides?\b",
    re.IGNORECASE | re.DOTALL,
)
_ABOUT = re.compile(
    r"\b(?:how|why|chances?|odds|probability|average|explain|code|hoe|waarom|kans)\b",
    re.IGNORECASE,
)


def asks_for_chance(text: str) -> bool:
    """True for "roll a d20", False for "how do I roll a d20"."""
    return bool(_ASKS.search(text)) and not _ABOUT.search(text)
