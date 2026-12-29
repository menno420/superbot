"""What happened in a round, in the same words in every game."""

from __future__ import annotations

from typing import Any

from services.fights import engine
from services.fights.moves import (
    ATTACK,
    BIG_HIT,
    DEFEND,
    LABELS,
    SPECIAL,
    SPECIALS,
    STATUSES,
    SWORD,
    TRICK,
    WEAPONS,
    WIND_UP,
)

Event = dict[str, Any]

# How each weapon sounds: an Attack that lands, and one into a raised guard.
_STRIKES = {
    "sword": ("slashes {enemy}", "strikes a raised guard"),
    "staff": ("blasts {enemy}", "'s spell burns through the guard"),
    "bow": ("shoots {enemy}", "'s arrow hits the guard"),
}


def event_of(did: engine.Did) -> Event:
    """One fighter's round as plain data, to store and to tell later."""
    event: Event = {"move": did.move}
    if did.special:
        event["special"] = did.special
    for key in ("improvised", "lost", "healed", "poison"):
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
    """One line about :func:`event_of`; *enemy* is who it was aimed at.

    A second line when poison took something from *who*.
    """
    line = _tell(event, who, enemy)
    if event.get("poison"):
        line += f"\n☠️ Poison takes **{event['poison']}** from {who}."
    return line


def _tell(event: Event, who: str, enemy: str) -> str:
    move, how = event["move"], event.get("how", engine.HIT)
    if event.get("lost"):
        return f"💫 {who} is tripped and loses this turn."
    if move == SPECIAL:
        return _special(event, who, enemy, how)
    if move == DEFEND:
        if event.get("charged"):
            return f"🛡️ {who} guards and gathers power."
        return f"🛡️ {who} raises a guard."
    if move == WIND_UP:
        return f"⚠️ {who} winds up for a big hit!"
    if move == BIG_HIT and how == engine.BLOCKED:
        return f"✨ {who} swings hard, but the big hit hurts nobody."
    if move == BIG_HIT:
        return f"💥 {who} lands the big hit for **{event['damage']}**!"
    weapon = WEAPONS[event.get("weapon", SWORD.key)]
    emoji = weapon.emoji if move == ATTACK else LABELS[move].emoji
    damage = f"**{event['damage']}**"
    if how == engine.TOO_LATE:
        return f"{emoji} {who} goes for a trick, but {enemy} is quicker."
    if how == engine.BLOCKED:
        return f"{emoji} {who} can't reach {enemy} this round."
    if how == engine.GRAZED:
        return f"{weapon.emoji} {who} looses a snap shot on the move: {damage}."
    if how == engine.THROUGH:
        return f"{emoji} {who} slips past the guard for {damage}.{_extra(event)}"
    strike, guarded = _STRIKES[weapon.key]
    if how == engine.GUARDED:
        back = f", and takes **{event['back']}** back" if event.get("back") else ""
        gap = "" if guarded.startswith("'") else " "
        return f"{emoji} {who}{gap}{guarded}: only {damage}{back}."
    if move == TRICK:
        return f"{emoji} {who} fools {enemy} for {damage}.{_extra(event)}"
    return f"{emoji} {who} {strike.format(enemy=enemy)} for {damage}.{_extra(event)}"


def _special(event: Event, who: str, enemy: str, how: str) -> str:
    special = SPECIALS[event["special"]]
    name = f"{special.emoji} {who} "
    name += "improvises" if event.get("improvised") else "uses"
    name += f" **{special.label}**"
    if how == engine.BLOCKED:
        return f"{name}, but {enemy} stops it."
    if how == engine.MISSED:
        return f"{name}: bad luck, nothing happens."
    if special.drains and event.get("damage"):
        got = event.get("healed", 0)
        return f"{name} for **{event['damage']}** and gets {got} health back."
    if event.get("healed"):
        return f"{name}: up to {event['healed']} health back."
    if event.get("damage"):
        text = f"{name} for **{event['damage']}**.{_extra(event)}"
        if special.puts:
            text += f" {enemy[0].upper()}{enemy[1:]} is {STATUSES[special.puts][1]}."
        if special.gives:
            text += f" Their side is {STATUSES[special.gives][1]}."
        return text
    return f"{name}."


def _extra(event: Event) -> str:
    text = " ⚡ Critical!" if event.get("critical") else ""
    if event.get("felt") == "weak":
        text += " A weak spot!"
    return text


__all__ = ["event_of", "tell"]
