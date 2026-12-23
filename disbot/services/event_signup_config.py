"""Event sign-ups — the answer sets, the limits, and the completion forecast.

Pure: nothing here talks to Discord or the database.

**The Bloons TD 6 Social Season numbers.** A team can collect at most 175,000
stars (the last team reward). One player can earn 15,000: each of the two
phases has five categories of five goals worth 40 + 80 + 180 + 400 + 800. A
team has 15 places. So twelve players who do everything finish the event.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

SUBSYSTEM = "event_signup"
SIGNUP_EMOJI = "\U0001f4cb"  # 📋

MIN_OPTIONS = 2
MAX_OPTIONS = 5  # one Discord button row
MAX_LABEL_LEN = 60
MAX_TITLE_LEN = 120
MAX_DETAILS_LEN = 800
MAX_OPEN_PER_GUILD = 25
MIN_OPEN_SECONDS = 60
MAX_OPEN_SECONDS = 60 * 86400

SOCIAL_SEASON_TITLE = "Bloons TD 6 Social Season: are you playing?"
SOCIAL_SEASON_TOTAL = 175_000
SOCIAL_SEASON_EACH = 15_000
SOCIAL_SEASON_TEAM = 15
# How much of the 15,000 somebody who plays "partly" is expected to collect.
DEFAULT_PARTLY_PERCENT = 50


@dataclass(frozen=True)
class SignupOption:
    """One answer. ``share`` = percent of a player's goal it stands for."""

    label: str
    emoji: str | None = None
    share: int = 0


@dataclass(frozen=True)
class Goal:
    """What the team can reach, what one player can add, how many can play."""

    total: int
    each: int
    team_size: int


@dataclass(frozen=True)
class Forecast:
    """How far the current answers would bring the team."""

    expected: int  # capped at the goal's total
    percent: int  # rounded down, so 100 means it is really reached
    playing: int  # everybody who said they play, also past the team size
    free_places: int
    more_full_players: int  # extra full players needed for 100%; 0 = none


SOCIAL_SEASON_GOAL = Goal(
    total=SOCIAL_SEASON_TOTAL,
    each=SOCIAL_SEASON_EACH,
    team_size=SOCIAL_SEASON_TEAM,
)

DEFAULT_OPTIONS: tuple[SignupOption, ...] = (
    SignupOption("I'm in", "✅"),
    SignupOption("Maybe", "🤔"),
    SignupOption("Can't make it", "❌"),
)


def social_season_options(
    partly_percent: int = DEFAULT_PARTLY_PERCENT,
) -> tuple[SignupOption, ...]:
    """The ready-made answers for a Bloons TD 6 Social Season."""
    return (
        SignupOption("Playing, going for 100%", "⭐", 100),
        SignupOption("Playing, but only partly", "🎈", partly_percent),
        SignupOption("Not playing", "❌"),
        SignupOption("I can give up my place", "🤝"),
    )


def forecast(
    options: Sequence[SignupOption],
    counts: Sequence[int],
    goal: Goal,
) -> Forecast:
    """How much of ``goal`` the answers in ``counts`` are expected to reach.

    Only as many players count as the team has places, the most active first.
    """
    shares = sorted(
        (
            option.share
            for option, count in zip(options, counts, strict=True)
            for _ in range(count)
            if option.share > 0
        ),
        reverse=True,
    )
    in_team = shares[: goal.team_size]
    raw = goal.each * sum(in_team) // 100
    expected = min(raw, goal.total)
    missing = goal.total - expected
    return Forecast(
        expected=expected,
        percent=expected * 100 // goal.total,
        playing=len(shares),
        free_places=max(0, goal.team_size - len(shares)),
        more_full_players=-(-missing // goal.each),
    )


def tally(option_count: int, option_indexes: Iterable[int]) -> list[int]:
    """How many times each answer was given."""
    counts = [0] * option_count
    for index in option_indexes:
        if 0 <= index < option_count:
            counts[index] += 1
    return counts
