"""The first quest: a few things a new hero does, one in each part of the world.

Nothing is stored and nothing is paid. Progress is read from what the games
already record (:mod:`utils.db.first_quest`), so members who played before the
quest existed find those steps done. A step is offered only where its game may be
used: not switched off for the server or this channel, and reachable by this
member. The screens are in :mod:`views.explore`.
"""

from __future__ import annotations

import logging
from collections.abc import Collection
from dataclasses import dataclass, replace
from typing import Any

import discord

from core.runtime import command_access
from core.runtime.permission_checks import member_has_perms_or_owner
from services import (
    character_service,
    command_reach,
    game_xp_service,
    governance_service,
)
from services.adventure import config as adventure_config
from services.governance_service import GovernanceContext
from services.world_registry import get_world_entries
from utils.characters import Character
from utils.db import first_quest as db

logger = logging.getLogger("bot.first_quest")

HERO = "hero"
MINE = "mine"
FISH = "fish"
CATCH = "catch"
FIGHT = "fight"

ADVENTURE = "adventure"
DEATHMATCH = "deathmatch"


@dataclass(frozen=True)
class Step:
    key: str
    feature: str  # the game that has to be on
    title: str
    button: str
    emoji: str
    how: str  # what to press once you are there
    done: bool = False


_STEPS = (
    Step(
        HERO,
        "mining",
        "Choose your hero",
        "Hero",
        "🧭",
        "press a character, then **Become**. The first choice is free.",
    ),
    Step(MINE, "mining", "Dig for ore", "Mine", "⛏️", "press an arrow to dig."),
    Step(
        FISH,
        "fishing",
        "Catch a fish",
        "Fish",
        "🎣",
        "press **Cast**, then reel it in when it bites.",
    ),
    Step(CATCH, "creature", "Catch a creature", "Catch", "🐾", "press **Catch**."),
)

_FIGHT_TITLE = "Finish a fight or an adventure"
_FIGHT_STEPS = {
    ADVENTURE: Step(
        FIGHT,
        ADVENTURE,
        _FIGHT_TITLE,
        "Adventure",
        "🗺️",
        "start a **New adventure** and play it to the end. Alone is fine.",
    ),
    DEATHMATCH: Step(
        FIGHT,
        DEATHMATCH,
        _FIGHT_TITLE,
        "Fight",
        "⚔️",
        "press **Start** and beat one opponent.",
    ),
}

#: The step that leads to a registered world, and that world's key.
PLACE_OF = {MINE: "mining", FISH: "fishing", CATCH: "creature", FIGHT: ADVENTURE}


@dataclass(frozen=True)
class Quest:
    steps: tuple[Step, ...]

    @property
    def done(self) -> int:
        return sum(step.done for step in self.steps)

    @property
    def next(self) -> Step | None:
        return next((step for step in self.steps if not step.done), None)

    def step(self, key: str) -> Step | None:
        return next((step for step in self.steps if step.key == key), None)


@dataclass(frozen=True)
class Scene:
    """What the Explore screen knows about one member in one place.

    ``None`` means it could not be read, never "nothing".
    """

    features: frozenset[str] | None  # the games that may be used here
    quest: Quest | None
    hero: Character | None
    chosen: bool  # whether they ever chose who to be
    level: int | None


def build_quest(
    done: Collection[str],
    features: Collection[str],
    *,
    places: Collection[str],
    fight: str | None,
) -> Quest:
    """The steps that can be offered: their game is on and its place exists."""
    steps = [
        step
        for step in _STEPS
        if step.feature in features
        and (step.key == HERO or PLACE_OF[step.key] in places)
    ]
    if (
        fight is not None
        and fight in features
        and (fight == DEATHMATCH or fight in places)
    ):
        steps.append(_FIGHT_STEPS[fight])
    return Quest(tuple(replace(step, done=step.key in done) for step in steps))


async def open_features(interaction: Any) -> frozenset[str] | None:
    """The games this member may use where this screen is.

    A private screen follows the server's choices only; a public one follows the
    channel's too (``GovernanceContext.from_interaction``). ``None`` when that
    could not be checked: then nothing is offered.
    """
    try:
        context = GovernanceContext.from_interaction(interaction)
        channel = interaction.channel
        decision = await command_access.preview_command_access(
            command_access.CommandAccessContext(
                guild_id=interaction.guild_id,
                channel_id=getattr(channel, "id", None),
                user_id=interaction.user.id,
                command_name=None,
                invocation_type="slash",
                is_guild_operator=False,
                is_bot_owner=False,
                is_dm=interaction.guild_id is None,
                reach="private" if context.channel_id is None else None,
            ),
        )
        if not decision.allowed:
            return frozenset()
        visible = await governance_service.resolve_visibility(context)
        return frozenset(visible.visible_subsystems)
    except Exception:  # noqa: BLE001 — an unreadable choice must not offer a game
        logger.warning("first quest: could not check the games here", exc_info=True)
        return None


async def _can_start_adventure(interaction: Any) -> bool:
    """Whether "New adventure" would work for this member in this channel.

    The same questions as ``views.adventure.menu.post_lobby`` asks, so that the
    step never leads to a refusal.
    """
    guild, channel, member = interaction.guild, interaction.channel, interaction.user
    if guild is None or not hasattr(channel, "permissions_for"):
        return False
    try:
        if not (
            member_has_perms_or_owner(member, manage_channels=True)
            or await adventure_config.members_can_start(guild.id)
        ):
            return False
        if await command_reach.public_refusal(ADVENTURE, channel, member) is not None:
            return False
        mine = channel.permissions_for(guild.me)
        can_send = (
            mine.send_messages_in_threads
            if isinstance(channel, discord.Thread)
            else mine.send_messages
        )
        return bool(mine.view_channel and can_send and mine.embed_links)
    except Exception:  # noqa: BLE001 — the duel is the way that always works
        logger.warning("first quest: adventure check failed", exc_info=True)
        return False


async def _done(guild_id: int, user_id: int) -> frozenset[str] | None:
    try:
        return await db.steps_done(user_id, guild_id)
    except Exception:  # noqa: BLE001 — the screen still opens
        logger.warning("first quest: progress could not be read", exc_info=True)
        return None


async def _hero(guild_id: int, user_id: int) -> Character | None:
    try:
        return (await character_service.sheet(guild_id, user_id)).character
    except Exception:  # noqa: BLE001
        logger.warning("first quest: hero could not be read", exc_info=True)
        return None


async def _level(guild_id: int, user_id: int) -> int | None:
    try:
        identity = await game_xp_service.world_identity(guild_id, user_id)
        return identity.global_level
    except Exception:  # noqa: BLE001
        logger.warning("first quest: level could not be read", exc_info=True)
        return None


async def look(interaction: Any) -> Scene:
    """Everything the Explore screen says about this member, read now.

    Only for a server: there are no heroes in direct messages.
    """
    guild_id, user_id = interaction.guild_id, interaction.user.id
    features = await open_features(interaction)
    done = await _done(guild_id, user_id)
    quest = None
    if features is not None and done is not None:
        places = {entry.key for entry in get_world_entries()}
        fight = None
        if ADVENTURE in features and ADVENTURE in places:
            if await _can_start_adventure(interaction):
                fight = ADVENTURE
        if fight is None and DEATHMATCH in features:
            fight = DEATHMATCH
        quest = build_quest(done, features, places=places, fight=fight)
    return Scene(
        features=features,
        quest=quest,
        hero=await _hero(guild_id, user_id),
        chosen=done is not None and HERO in done,
        level=await _level(guild_id, user_id),
    )


__all__ = [
    "ADVENTURE",
    "CATCH",
    "DEATHMATCH",
    "FIGHT",
    "FISH",
    "HERO",
    "MINE",
    "PLACE_OF",
    "Quest",
    "Scene",
    "Step",
    "build_quest",
    "look",
    "open_features",
]
