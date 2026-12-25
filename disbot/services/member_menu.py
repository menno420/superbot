"""Private menu choices live in one audited, per-member, per-server preference."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from core.runtime.participation_schema import PreferenceSpec, PreferenceValueType
from services.help_projection import HelpProjection
from services.participation_mutation import ParticipationMutationPipeline
from utils.db import user_participation as storage
from utils.hub_registry import get_hub
from utils.subsystem_registry import SUBSYSTEMS
from utils.user_config_accessors import preference_key

MENU = PreferenceSpec(
    name="shortcuts",
    description="Favorites and hidden menus",
    value_type=PreferenceValueType.MENU,
    default={},
)
WALLET = PreferenceSpec(
    name="share_wallet",
    description="Let others check my coin total with !balance",
    value_type=PreferenceValueType.ENUM,
    default="private",
    allowed_values=("private", "share"),
    value_labels=("Only me", "Let other members look up my total"),
)
INVITES = PreferenceSpec(
    name="rps_invites",
    description="Allow Rock Paper Scissors challenges",
    value_type=PreferenceValueType.ENUM,
    default="allow",
    allowed_values=("allow", "stop"),
    value_labels=("Accept invitations", "Stop new invitations"),
)
DUELS = PreferenceSpec(
    name="duel_invites",
    description="Allow Deathmatch challenges and rematches",
    value_type=PreferenceValueType.ENUM,
    default="allow",
    allowed_values=("allow", "stop"),
    value_labels=("Accept invitations", "Stop new invitations"),
)
CREATURE_INVITES = PreferenceSpec(
    name="creature_invites",
    description="Allow creature battle challenges and rematches",
    value_type=PreferenceValueType.ENUM,
    default="allow",
    allowed_values=("allow", "stop"),
    value_labels=("Accept invitations", "Stop new invitations"),
)
_LOCKS = tuple(asyncio.Lock() for _ in range(64))


@dataclass(frozen=True)
class Choices:
    hidden: tuple[str, ...] = ()
    pins: tuple[str, ...] = ()

    @classmethod
    def parse(cls, raw: object) -> Choices:
        if not isinstance(raw, dict):
            return cls()

        def keys(field: str) -> tuple[str, ...]:
            values = raw.get(field)
            if not isinstance(values, list):
                return ()
            return tuple(dict.fromkeys(k for k in values if isinstance(k, str)))

        hidden = keys("hidden")
        return cls(hidden, tuple(k for k in keys("pins") if k not in hidden)[:5])


def available(projection: HelpProjection) -> dict[str, str]:
    """Only member destinations. Never use a saved key as authority."""
    result = {}
    for hub in projection.visible_hubs():
        definition = get_hub(hub.key)
        if definition and definition.minimum_tier == "user":
            result["hub:" + hub.key] = hub.display_name
    if "hub:games" in result:
        for key, meta in SUBSYSTEMS.items():
            if meta.get(
                "parent_hub"
            ) != "games" or not projection.is_subsystem_advertised(key):
                continue
            item = projection.subsystem_presentation(key)
            if item and meta.get("visibility_tier", "user") == "user":
                result["game:" + key] = item.display_name
    return result


async def choices(member: int, guild: int) -> Choices:
    row = await storage.get_preference(member, guild, preference_key("help", MENU.name))
    return Choices.parse(row["value"] if row else None)


async def announces_levels(member: int, guild: int) -> bool:
    """Check at delivery, including redraws of the five recent Spotlight entries."""
    row = await storage.get_preference(
        member, guild, preference_key("xp", "level_posts")
    )
    return row is None or row["value"] == "show"


async def shares_wallet(member: int, guild: int) -> bool:
    try:
        row = await storage.get_preference(
            member, guild, preference_key("help", WALLET.name)
        )
    except Exception:
        return False
    return row is not None and row["value"] == "share"


async def allows_challenges(
    member: int, guild: int, *, game: PreferenceSpec = INVITES
) -> bool:
    try:
        row = await storage.get_preference(
            member, guild, preference_key("help", game.name)
        )
        return row is None or row["value"] == "allow"
    except Exception:
        return False


async def change(
    member: int, guild: int, action: str, key: str, options: dict[str, str]
) -> bool:
    """Explicit, idempotent actions. Serialize read/modify/write on the sole worker."""
    if action != "reset" and key not in options:
        raise ValueError("This option is no longer available here.")
    async with _LOCKS[hash((member, guild)) % len(_LOCKS)]:
        current = await choices(member, guild)
        hidden, pins = list(current.hidden), list(current.pins)
        if action == "reset":
            hidden, pins = [], []
        elif action == "hide":
            if key not in hidden:
                hidden.append(key)
            pins = [k for k in pins if k != key]
        elif action == "restore":
            hidden = [k for k in hidden if k != key]
        elif action == "pin":
            if key not in pins:
                if len(pins) >= 5:
                    raise ValueError("Unpin a favorite first. You can pin five.")
                pins.append(key)
            hidden = [k for k in hidden if k != key]
        elif action == "unpin":
            pins = [k for k in pins if k != key]
        else:
            raise ValueError("Reopen My SuperBot to choose again.")
        if current == Choices(tuple(hidden), tuple(pins)) and action != "reset":
            return False
        pipeline = ParticipationMutationPipeline()
        name = preference_key("help", MENU.name)
        if hidden or pins:
            await pipeline.set_preference(
                user_id=member,
                guild_id=guild,
                key=name,
                actor_id=member,
                value={"hidden": hidden, "pins": pins},
            )
        else:
            await pipeline.clear_preference(
                user_id=member, guild_id=guild, key=name, actor_id=member
            )
        return current != Choices(tuple(hidden), tuple(pins))
