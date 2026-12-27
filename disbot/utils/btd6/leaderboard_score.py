"""Race and boss scores as a player reads them in the game.

Ninja Kiwi sends a race time in milliseconds and a boss result in parts (tier,
cash, time). The leaderboard browser (views) and the typed command (cogs) share
this one formatter.
"""

from __future__ import annotations

from typing import Any

# The moment a run was sent in; not part of the result.
_NOT_A_RESULT = "Time after event start"


def _clock(milliseconds: int) -> str:
    """``121833`` → ``2:01.83``, from an hour up ``1:02:03.45``."""
    hundredths = milliseconds // 10
    seconds, hundredths = divmod(hundredths, 100)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}.{hundredths:02d}"
    return f"{minutes}:{seconds:02d}.{hundredths:02d}"


def _part(part: Any) -> str:
    if not isinstance(part, dict) or part.get("name") == _NOT_A_RESULT:
        return ""
    score = part.get("score")
    if not isinstance(score, int):
        return ""
    name = str(part.get("name") or "").strip()
    if part.get("type") == "time":
        return _clock(score)
    if name == "Boss Tier":
        return f"Tier {score}"
    if name == "Least Cash":
        return f"${score:,} spent"
    return f"{name} {score:,}".strip()


def format_score(event_kind: str, score: int | None, score_parts: Any) -> str:
    """The result of one row, or ``""`` when there is none."""
    parts = [text for text in map(_part, score_parts or ()) if text]
    if parts:
        return " · ".join(parts)
    if score is None:
        return ""
    return _clock(score) if event_kind == "race" else f"Tier {score}"


__all__ = ["format_score"]
