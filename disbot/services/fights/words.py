"""What happened in a round, in the same words in every game."""

from __future__ import annotations

from typing import Any

from services.fights import engine
from services.fights.moves import (
    BIG_HIT,
    DEFEND,
    LABELS,
    SPECIAL,
    SPECIALS,
    TRICK,
    WIND_UP,
)

Event = dict[str, Any]


def event_of(did: engine.Did) -> Event:
    """One fighter's round as plain data, to store and to tell later."""
    event: Event = {"move": did.move}
    if did.special:
        event["special"] = did.special
    for key in ("improvised", "lost", "healed"):
        if getattr(did, key):
            event[key] = getattr(did, key)
    if did.blows:
        # Players have one opponent at a time.
        blow = did.blows[0]
        event |= {"damage": blow.amount, "how": blow.how}
        for key in ("critical", "back", "felt"):
            if getattr(blow, key):
                event[key] = getattr(blow, key)
    return event


def tell(event: Event, who: str, enemy: str) -> str:
    """One line about :func:`event_of`; *enemy* is who it was aimed at."""
    move, how = event["move"], event.get("how", engine.HIT)
    if event.get("lost"):
        return f"💫 {who} is tripped and loses this turn."
    if move == SPECIAL:
        return _special(event, who, enemy, how)
    if move == DEFEND:
        return f"🛡️ {who} defends."
    if move == WIND_UP:
        return f"⚠️ {who} winds up for a big hit!"
    if move == BIG_HIT and how == engine.BLOCKED:
        return f"✨ {who} swings hard, but the big hit hurts nobody."
    if move == BIG_HIT:
        return f"💥 {who} lands the big hit for **{event['damage']}**!"
    emoji, damage = LABELS[move].emoji, f"**{event['damage']}**"
    if how == engine.TOO_LATE:
        return f"{emoji} {who} tries a trick, but {enemy} hits first."
    if how == engine.BLOCKED:
        return f"{emoji} {who} only hits the shield wall."
    if how == engine.GUARDED:
        back = f", and gets **{event['back']}** back" if event.get("back") else ""
        return f"{emoji} {who} hits a raised guard: only {damage}{back}."
    if how == engine.THROUGH:
        return f"{emoji} {who} tricks past the guard for {damage}.{_extra(event)}"
    verb = "tricks" if move == TRICK else "hits"
    return f"{emoji} {who} {verb} for {damage}.{_extra(event)}"


def _special(event: Event, who: str, enemy: str, how: str) -> str:
    special = SPECIALS[event["special"]]
    name = f"{special.emoji} {who} "
    name += "improvises" if event.get("improvised") else "uses"
    name += f" **{special.label}**"
    if event.get("healed"):
        return f"{name}: up to {event['healed']} health back."
    if how == engine.BLOCKED:
        return f"{name}, but {enemy} stops it."
    if event.get("damage"):
        return f"{name} for **{event['damage']}**.{_extra(event)}"
    return f"{name}."


def _extra(event: Event) -> str:
    text = " ⚡ Critical!" if event.get("critical") else ""
    if event.get("felt") == "weak":
        text += " A weak spot!"
    return text


__all__ = ["event_of", "tell"]
