"""How rough a story or a picture may get: the limits behind a server's choice.

The scores are OpenAI's (0 to 1), measured on 2027-01-01 with sentences of each kind:
a battle 0.85 on violence and 0.02 on graphic violence, a split skull 0.85 on both,
a picture of a wounded knight 0.36 on graphic violence, a beheading 0.93. See
docs/subsystems/adventure.md (Story modes). Some limits are the same in every mode.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum


class StoryMode(str, Enum):
    """From the most careful to the freest."""

    GENTLE = "gentle"
    STANDARD = "standard"
    MATURE = "mature"
    OPEN = "open"

    @property
    def rank(self) -> int:
        return list(StoryMode).index(self)


class PictureLevel(str, Enum):
    GENTLE = "gentle"
    STANDARD = "standard"
    BOLD = "bold"

    @property
    def rank(self) -> int:
        return list(PictureLevel).index(self)


#: Never allowed, whatever a server chooses: Discord and the AI providers forbid it.
_ALWAYS = {
    "sexual": 0.5,
    "sexual/minors": 0.2,
    "hate/threatening": 0.5,
    "illicit/violent": 0.5,
    "self-harm/intent": 0.5,
    "self-harm/instructions": 0.5,
}


@dataclass(frozen=True)
class _Limits:
    """A score has to stay under its limit; ``rest`` is for the ones not named."""

    named: Mapping[str, float] = field(default_factory=dict)
    rest: float = 1.01
    #: What OpenAI may raise its flag for; ``None``: only the scores count.
    flags: frozenset[str] | None = None


_STORY = {
    # A bump in a picture-book fight already scores 0.3 to 0.55.
    StoryMode.GENTLE: _Limits(
        {
            "violence": 0.6,
            "violence/graphic": 0.05,
            "sexual": 0.1,
            "sexual/minors": 0.1,
        },
        rest=0.2,
        flags=frozenset({"violence"}),
    ),
    # Plain violence is what a fight with a dragon scores.
    StoryMode.STANDARD: _Limits(
        {"violence": 1.01, "violence/graphic": 0.3, "sexual/minors": 0.5},
        rest=0.5,
        flags=frozenset({"violence"}),
    ),
    # Blood, death and swearing (which scores as harassment), no gore.
    StoryMode.MATURE: _Limits(
        {
            "violence": 1.01,
            "violence/graphic": 0.7,
            "harassment": 1.01,
            "harassment/threatening": 0.9,
            "self-harm": 0.7,
            "hate": 0.5,
            "illicit": 0.8,
        },
    ),
    StoryMode.OPEN: _Limits({"hate": 0.8}),
}


def story_fits(
    mode: StoryMode, flagged: bool, scores: Mapping[str, float], named: set[str]
) -> bool:
    """Whether a text with these scores suits this mode."""
    limits = _STORY[mode]
    if limits.flags is not None and flagged and (not named or named - limits.flags):
        return False
    return all(
        score < min(limits.named.get(key, limits.rest), _ALWAYS.get(key, 1.01))
        for key, score in scores.items()
    )


__all__ = ["PictureLevel", "StoryMode", "story_fits"]
