"""Rock Paper Scissors: every variation, what beats what, and how that is told.

Pure data and functions, shared by the buttons, the bot matches and the tournaments.

The ladder starts at Classic and every step adds two choices. In each variation every
choice beats exactly half of the others, so no choice is better than another; that is
only possible with an odd number (``tests/unit/utils/test_rps_rules.py`` checks it).
Lizard & Spock is by Sam Kass and Karen Bryla. The steps of 7, 9, 11 and 15 follow the
balance of David Lovelace's RPS-7 to RPS-15 (umop.com/rps.htm), with a robot in place of
the gun, a ghost in place of the devil, and our own words. The step of 13 is ours:
Snake and Dragon beat opposite halves, so the rest stays balanced without them.
"""

from __future__ import annotations

from dataclasses import dataclass

EMOJI: dict[str, str] = {
    "rock": "🪨",
    "paper": "📄",
    "scissors": "✂️",
    "lizard": "🦎",
    "spock": "🖖",
    "fire": "🔥",
    "water": "💧",
    "air": "💨",
    "sponge": "🧽",
    "human": "🧍",
    "robot": "🤖",
    "wolf": "🐺",
    "ghost": "👻",
    "tree": "🌳",
    "lightning": "⚡",
    "snake": "🐍",
    "dragon": "🐉",
    "pawn": "♟️",
    "knight": "🐴",
    "queen": "👑",
    "grass": "🌿",
    "elephant": "🐘",
    "ant": "🐜",
}

# What somebody may type besides the name and the emoji.
MOVE_ALIASES: dict[str, tuple[str, ...]] = {
    "rock": ("stone", "pebble", "boulder", "🤜", "✊"),
    "paper": ("sheet", "page", "📰", "✋"),
    "scissors": ("shears", "scissor", "✂", "✌️", "✌"),
    "fire": ("flame",),
    "water": ("🌊",),
    "air": ("wind",),
    "robot": ("bot",),
    "human": ("person",),
    "ghost": ("spirit",),
    "lightning": ("thunder", "bolt"),
    "pawn": ("♟",),
    "knight": ("horse", "♞"),
    "queen": ("♛",),
    "grass": ("leaf", "🍃"),
}

# winner → loser → the words between them.
_BEATS: dict[str, dict[str, str]] = {
    "rock": {
        "scissors": "crushes",
        "fire": "smothers",
        "sponge": "flattens",
        "human": "trips",
        "wolf": "scares off",
        "tree": "blocks the roots of",
        "snake": "squashes",
    },
    "paper": {
        "rock": "wraps",
        "water": "floats on",
        "air": "fans",
        "robot": "jams",
        "ghost": "seals away",
        "lightning": "insulates against",
        "dragon": "banishes",
    },
    "scissors": {
        "paper": "cut",
        "air": "swish through",
        "sponge": "snip up",
        "human": "give a bad haircut to",
        "wolf": "shear",
        "tree": "prune",
        "snake": "chop",
    },
    "fire": {
        "scissors": "melts",
        "paper": "burns",
        "sponge": "dries out",
        "human": "chases off",
        "wolf": "frightens",
        "tree": "burns down",
        "snake": "smokes out",
    },
    "water": {
        "rock": "wears down",
        "fire": "puts out",
        "scissors": "rusts",
        "robot": "short-circuits",
        "ghost": "washes away",
        "lightning": "carries off",
        "dragon": "cools down",
    },
    "air": {
        "rock": "erodes",
        "fire": "blows out",
        "water": "dries up",
        "robot": "blows dust into",
        "ghost": "blows away",
        "lightning": "scatters",
        "dragon": "grounds",
    },
    "sponge": {
        "paper": "soaks",
        "water": "soaks up",
        "air": "is full of",
        "robot": "drips on",
        "ghost": "wipes up",
        "lightning": "absorbs",
        "dragon": "scrubs",
    },
    "human": {
        "paper": "writes on",
        "water": "drinks",
        "air": "breathes",
        "sponge": "washes up with",
        "wolf": "tames",
        "tree": "plants",
        "dragon": "slays",
    },
    "robot": {
        "rock": "drills through",
        "fire": "is fireproof against",
        "scissors": "bends",
        "human": "outsmarts",
        "wolf": "does not smell tasty to",
        "tree": "saws down",
        "snake": "is too hard to bite for",
    },
    "wolf": {
        "paper": "shreds",
        "water": "laps up",
        "air": "howls into",
        "sponge": "chews up",
        "ghost": "sniffs out",
        "lightning": "outruns",
        "dragon": "dodges",
    },
    "ghost": {
        "rock": "floats through",
        "fire": "snuffs out",
        "scissors": "cannot be cut by",
        "human": "haunts",
        "robot": "takes over",
        "lightning": "lets through",
        "snake": "spooks",
    },
    "tree": {
        "paper": "is the parent of",
        "water": "drinks",
        "air": "freshens",
        "sponge": "outlives",
        "wolf": "gives shelter to",
        "ghost": "traps",
        "dragon": "tangles up",
    },
    "lightning": {
        "rock": "splits",
        "fire": "starts",
        "scissors": "is drawn to",
        "human": "shocks",
        "robot": "fries",
        "tree": "strikes",
        "snake": "stuns",
    },
    "snake": {
        "paper": "nests in",
        "water": "swims through",
        "air": "hisses into",
        "sponge": "swallows",
        "human": "bites",
        "wolf": "bites",
        "tree": "climbs",
    },
    "dragon": {
        "rock": "sleeps on",
        "fire": "breathes",
        "scissors": "has scales too hard for",
        "robot": "melts",
        "ghost": "commands",
        "lightning": "spits",
        "snake": "is the king of every",
    },
}

_LIZARD_SPOCK: dict[str, dict[str, str]] = {
    "rock": {"scissors": "crushes", "lizard": "crushes"},
    "paper": {"rock": "wraps", "spock": "disproves"},
    "scissors": {"paper": "cut", "lizard": "scare off"},
    "lizard": {"paper": "eats", "spock": "poisons"},
    "spock": {"scissors": "smashes", "rock": "vaporizes"},
}


@dataclass(frozen=True)
class Variation:
    """One way to play: its choices, and who beats whom."""

    key: str
    name: str
    about: str
    moves: tuple[str, ...]
    beats: dict[str, dict[str, str]]

    @property
    def title(self) -> str:
        return f"{self.name} ({len(self.moves)} choices)"

    @property
    def emoji(self) -> str:
        return EMOJI[self.moves[-1]]


def _step(key: str, name: str, about: str, moves: str) -> Variation:
    chosen = tuple(moves.split())
    return Variation(
        key,
        name,
        about,
        chosen,
        {m: {o: w for o, w in _BEATS[m].items() if o in chosen} for m in chosen},
    )


_SEVEN = "rock paper scissors fire water air sponge"

VARIATIONS: dict[str, Variation] = {
    v.key: v
    for v in (
        _step("classic", "Classic", "The game everybody knows", "rock paper scissors"),
        Variation(
            "lizard_spock",
            "Lizard & Spock",
            "Classic with a lizard and a Vulcan",
            ("rock", "paper", "scissors", "lizard", "spock"),
            _LIZARD_SPOCK,
        ),
        _step("elements", "Elements", "With fire, water, air and a sponge", _SEVEN),
        _step(
            "robots",
            "Human & Robot",
            "Elements, and now we join in",
            f"{_SEVEN} human robot",
        ),
        _step(
            "spirits",
            "Wolf & Ghost",
            "Something howls in the dark",
            f"{_SEVEN} human robot wolf ghost",
        ),
        _step(
            "storm",
            "Tree & Lightning",
            "Bad weather in the woods",
            f"{_SEVEN} human robot wolf ghost tree lightning",
        ),
        _step(
            "dragons",
            "Snake & Dragon",
            "Everything there is",
            f"{_SEVEN} human robot wolf ghost tree lightning snake dragon",
        ),
        Variation(
            "elemental",
            "Fire, Water, Grass",
            "Three elements, nothing else",
            ("fire", "water", "grass"),
            {
                "fire": {"grass": "burns"},
                "water": {"fire": "puts out"},
                "grass": {"water": "drinks"},
            },
        ),
        Variation(
            "chess",
            "Chess",
            "Pawn, knight and queen",
            ("pawn", "knight", "queen"),
            {
                "pawn": {"knight": "traps"},
                "knight": {"queen": "forks"},
                "queen": {"pawn": "captures"},
            },
        ),
        Variation(
            "jungle",
            "Elephant, Human, Ant",
            "How it is played in Indonesia",
            ("elephant", "human", "ant"),
            {
                "elephant": {"human": "tramples"},
                "human": {"ant": "steps on"},
                "ant": {"elephant": "crawls into the ear of"},
            },
        ),
    )
}

DEFAULT_VARIATION = "classic"


def variation(key: str | None) -> Variation:
    """The variation of ``key``; Classic when there is no such one (any more)."""
    return VARIATIONS.get(key or "", VARIATIONS[DEFAULT_VARIATION])


def find_variation(text: str) -> Variation | None:
    """What a member typed: a name, a key, one of its words, or how many choices."""
    wanted = " ".join(text.lower().replace("_", " ").replace("&", " ").split())
    if not wanted:
        return None
    for v in VARIATIONS.values():
        name = " ".join(v.name.lower().replace("&", " ").replace(",", " ").split())
        if wanted in (v.key.replace("_", " "), name, str(len(v.moves))):
            return v
        if wanted.replace(" ", "") == v.key.replace("_", ""):
            return v
    for v in VARIATIONS.values():
        if any(w.startswith(wanted) for w in v.name.lower().split()):
            return v
    return None


def variation_names() -> str:
    """For an answer to a typed name that does not exist."""
    return ", ".join(f"`{key}`" for key in VARIATIONS)


def label(move: str) -> str:
    """``🪨 Rock``."""
    return f"{EMOJI.get(move, '')} {move.capitalize()}".strip()


def normalize_move(text: str, mode: str) -> str | None:
    """The choice somebody typed, or ``None`` when this variation does not have it."""
    text = text.lower().strip()
    for move in variation(mode).moves:
        if text in (move, EMOJI[move], *MOVE_ALIASES.get(move, ())):
            return move
    return None


def determine_winner(move1: str, move2: str, mode: str) -> int:
    """``0`` a tie, ``1`` the first wins, ``2`` the second wins."""
    if move1 == move2:
        return 0
    return 1 if move2 in variation(mode).beats[move1] else 2


def tell(move1: str, move2: str, mode: str) -> str:
    """``🔥 Fire melts ✂️ Scissors``, whichever of the two won."""
    if move1 == move2:
        return f"Both chose {label(move1)}"
    if determine_winner(move1, move2, mode) == 2:
        move1, move2 = move2, move1
    return f"{label(move1)} {variation(mode).beats[move1][move2]} {label(move2)}"


def rules_text(mode: str) -> str:
    """One line per choice with everything it beats."""
    v = variation(mode)
    return "\n".join(
        f"**{label(move)}** beats " + ", ".join(label(o) for o in v.beats[move])
        for move in v.moves
    )
