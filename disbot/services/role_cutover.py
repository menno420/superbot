"""One worker-wide fence for every legacy role writer.

The immutable routing table is deliberately empty. Never hot-switch a guild
while its old worker or timers can still write. A held guild has no fallback,
even for members who haven't enrolled. Only trusted ingress can supply an
original XP envelope. Never mint one here from today's membership.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from types import MappingProxyType
from typing import TYPE_CHECKING
from uuid import NAMESPACE_URL, uuid5

if TYPE_CHECKING:
    from services.role_menu_grants import MenuPort, MenuRead
    from services.xp_service import XpIntake

PAUSED = (
    "Role changes are paused for this server. Ask a moderator to check "
    "the role ownership rollout before trying again."
)

# None is a full stop. A reader must return the original, immutable envelope
# by Discord event ID. The transaction still has to authenticate and spend it.
_Routes = Mapping[int, Callable[[int], "XpIntake | MenuEnvelope | None"] | None]
_ROUTES: _Routes = MappingProxyType({})


def legacy_blocked(guild_id: int) -> bool:
    return guild_id in _ROUTES


def xp_envelope(
    guild_id: int,
    user_id: int,
    joined: datetime | None,
    discord_id: int,
    source: str,
) -> XpIntake | None:
    """Refuse missing and rebound events, including an edited job selection."""
    from services.xp_service import XpIntake

    reader = _ROUTES.get(guild_id)
    if (
        reader is None
        or type(guild_id) is not int
        or type(user_id) is not int
        or not 0 < guild_id < 2**63
        or not 0 < user_id < 2**63
        or type(discord_id) is not int
        or not 0 < discord_id < 2**64
        or type(joined) is not datetime
        or joined.tzinfo is not timezone.utc
        or joined.fold
    ):
        return None
    original = reader(discord_id)
    if isinstance(original, MenuEnvelope):
        return None
    if (
        type(original) is not XpIntake
        or type(original.discord_id) is not int
        or original.discord_id != discord_id
        or type(original.guild_id) is not int
        or type(original.user_id) is not int
        or type(original.amount) is not int
        or original.amount <= 0
        or type(original.joined_at) is not datetime
        or original.joined_at.tzinfo is not timezone.utc
        or original.joined_at.fold
        or original.event != uuid5(NAMESPACE_URL, f"discord:xp:{discord_id}")
        or original.guild_id != guild_id
        or original.user_id != user_id
        or original.source != source
        or original.joined_at != joined
    ):
        return None
    return original


def require_xp_route(guild_id: int, intake: XpIntake | None) -> None:
    """Check the same trusted in-memory binding even for non-UI callers."""
    from services.xp_service import XpIntake

    if not legacy_blocked(guild_id) and intake is None:
        return
    if (
        type(intake) is not XpIntake
        or xp_envelope(
            guild_id, intake.user_id, intake.joined_at, intake.discord_id, intake.source
        )
        is not intake
    ):
        raise ValueError(PAUSED)


@dataclass(frozen=True)
class MenuEnvelope:
    """Trusted ingress freezes the raw controls as well as the derived choice."""

    original: MenuRead
    port: MenuPort
    clicked: int | None
    selected: tuple[int, ...]


def menu_envelope(
    guild_id: int,
    user_id: int,
    joined: datetime | None,
    discord_id: int | None,
    menu_id: int,
    channel_id: int | None,
    message_id: int | None,
    clicked: int | None,
    selected: tuple[int, ...],
) -> MenuEnvelope | None:
    """Bind the submitted controls to the original source, never to role presence."""
    from services.role_menu_grants import _valid

    ids = (guild_id, user_id, menu_id, channel_id, message_id, discord_id, *selected)
    if (
        any(type(n) is not int or not 0 < n < 2**63 for n in ids)
        or discord_id is None
        or type(joined) is not datetime
        or joined.tzinfo is not timezone.utc
        or joined.fold
        or len(selected) > 25
        or len(set(selected)) != len(selected)
        or (clicked is not None and (type(clicked) is not int or selected))
    ):
        return None
    reader = _ROUTES.get(guild_id)
    bound = reader(discord_id) if reader is not None else None
    if (
        type(bound) is not MenuEnvelope
        or type(bound.clicked) is not type(clicked)
        or bound.clicked != clicked
        or type(bound.selected) is not tuple
        or any(type(n) is not int for n in bound.selected)
        or bound.selected != selected
        or not _valid(bound.original)
    ):
        return None
    menu = bound.original.selection
    options = {s.target.role_id for s in menu.options}
    if (
        menu.event != uuid5(NAMESPACE_URL, f"discord:menu:{discord_id}")
        or menu.style != ("dropdown" if clicked is None else "button")
        or menu.source.key != str(menu_id)
        or menu.actor_id != user_id
        or menu.channel_id != channel_id
        or menu.message_id != message_id
        or any(
            s.target.guild_id != guild_id or s.target.joined_at != joined
            for s in menu.options
        )
        or len(options) != len(menu.options)
    ):
        return None
    if clicked is None:
        desired = set(selected)
    else:
        if clicked not in options:
            return None
        own = {s.target.role_id for s in menu.options if menu.source in s.sources}
        if menu.verify_only:
            desired = own | {clicked}
        elif menu.exclusive and clicked not in own:
            desired = {clicked}
        else:
            desired = own ^ {clicked}
    if (
        desired != menu.chosen
        or not desired <= options
        or (menu.exclusive and len(desired) > 1)
    ):
        return None
    return bound
