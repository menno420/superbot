"""One worker-wide fence for every legacy role writer.

The immutable routing table is deliberately empty. Never hot-switch a guild
while its old worker or timers can still write. A held guild has no fallback,
even for members who haven't enrolled. Only trusted ingress can supply an
original XP envelope. Never mint one here from today's membership.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime
from types import MappingProxyType
from typing import TYPE_CHECKING
from uuid import NAMESPACE_URL, uuid5

if TYPE_CHECKING:
    from services.xp_service import XpIntake

PAUSED = (
    "Role changes are paused for this server. Ask a moderator to check "
    "the role ownership rollout before trying again."
)

# None is a full stop. A reader must return the original, immutable envelope
# by Discord event ID. The transaction still has to authenticate and spend it.
_Routes = Mapping[int, Callable[[int], "XpIntake | None"] | None]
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
        or type(discord_id) is not int
        or not 0 < discord_id < 2**64
        or type(joined) is not datetime
        or joined.utcoffset() is None
    ):
        return None
    original = reader(discord_id)
    if (
        type(original) is not XpIntake
        or original.event != uuid5(NAMESPACE_URL, f"discord:xp:{discord_id}")
        or original.guild_id != guild_id
        or original.user_id != user_id
        or original.source != source
        or original.joined_at != joined
    ):
        return None
    return original
