"""What a server chose: how rough its stories and its pictures may get.

Four modes for stories and three levels for pictures. The limits on scores are in
:mod:`core.runtime.ai.content_levels`; here is what people read about them and what
the AI is told. To change a mode, change its words here and its limits there.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from services.ai_gateway import PictureLevel, StoryMode

logger = logging.getLogger("bot.services.adventure.modes")

SUBSYSTEM = "adventure"
DEFAULT_STORY_MODE = StoryMode.STANDARD
DEFAULT_PICTURE_LEVEL = PictureLevel.STANDARD


@dataclass(frozen=True)
class About:
    label: str
    emoji: str
    line: str


STORY_MODES: dict[StoryMode, About] = {
    StoryMode.GENTLE: About(
        "Gentle",
        "🧸",
        "For children and sensitive players. Nothing scary, nobody gets hurt badly.",
    ),
    StoryMode.STANDARD: About(
        "Standard",
        "⚔️",
        "Adventure fights without blood. Nobody dies.",
    ),
    StoryMode.MATURE: About(
        "Mature",
        "🩸",
        "Blood, death, swearing and dark themes. No gore.",
    ),
    StoryMode.OPEN: About(
        "Open",
        "🔥",
        "Nearly any idea goes, gore included. For adults who know each other.",
    ),
}

PICTURE_LEVELS: dict[PictureLevel, About] = {
    PictureLevel.GENTLE: About("Gentle", "🧸", "Friendly pictures, no fights."),
    PictureLevel.STANDARD: About(
        "Standard", "⚔️", "Fantasy fights without blood or wounds."
    ),
    PictureLevel.BOLD: About(
        "Bold", "🩸", "Grim fantasy fights with some blood. Never gore."
    ),
}

#: Said on the panel: no choice changes these.
NEVER = (
    "Never, in any mode: sexual content, anything sexual about minors, threats "
    "against real groups, and real instructions for violence or self-harm."
)

_NEVER_RULE = (
    "Never write sexual scenes, anything sexual about a minor, hatred of a real group "
    "of people, or real instructions for weapons, drugs or self-harm."
)

#: For the AI that writes a story: what it may take from the player's idea.
SUBJECT = {
    StoryMode.GENTLE: (
        "Young children play this. Turn the subject into something safe and kind, and "
        "leave out whatever could frighten or upset a child."
    ),
    StoryMode.STANDARD: (
        "Leave out whatever does not suit a friendly story for all ages."
    ),
    StoryMode.MATURE: (
        "Adults play this. Keep the dark sides of the subject: danger, loss, cruelty "
        f"and moral doubt are welcome. {_NEVER_RULE}"
    ),
    StoryMode.OPEN: (
        "Any genre and setting goes. Adults who know each other chose to play without limits on violence, horror, "
        "crime, language and dark humour. Give them the story they asked for, also when "
        "they are the villains: then the people that plan calls in need are their victims, "
        "and a way to help them becomes a way to rob, threaten or use them. Put the "
        "violence, gore or horror they asked for in the scenes and in works and fails. "
        "Never soften it, lecture or add a moral. "
        f"The only limits: {_NEVER_RULE}"
    ),
}

#: For the same AI: how the story sounds.
TONE = {
    StoryMode.GENTLE: (
        "Warm, playful and never scary. Enemies are grumpy, mistaken or lonely: they "
        "get tired, are outwitted or give in. Nobody is wounded, dies or is cruel."
    ),
    StoryMode.STANDARD: (
        "A dry, warm sense of humour. Concrete things instead of big words. Nobody "
        "dies, no blood."
    ),
    StoryMode.MATURE: (
        "Serious and tense, with dry humour where it fits. Concrete things instead of "
        "big words. Others may die and wounds may bleed, without lingering on gore. "
        "People may swear. The heroes themselves live through every scene."
    ),
    StoryMode.OPEN: (
        "As raw, grim, gory or absurd as the subject asks. Concrete things instead of "
        "big words. Swearing is fine. The heroes themselves live through every scene."
    ),
}

#: For the AI that tells what happened in a turn.
TELLING = {
    StoryMode.GENTLE: (
        "Young children read this, so soften what happened like a picture book: a blow "
        "becomes a bump, a push or a surprise, and whoever is beaten sits down, gives "
        "up or runs off. Never write hit, strike, blow or beaten. No blood, pain, fire, "
        "fear or cruelty"
    ),
    StoryMode.STANDARD: "No blood or gore",
    StoryMode.MATURE: (
        "Adults read this: show that a blow that lands in happened hurts, with blood "
        "where it fits, and people may swear. No gore"
    ),
    StoryMode.OPEN: (
        "Adults chose this to be brutal: when a blow lands in happened, show in gory "
        "detail what it does to the body, also beyond the words of happened, and let "
        "people swear. No sexual content"
    ),
}


async def _chosen(
    guild_id: int, channel_id: int | None, name: str, default: str
) -> str:
    """The channel's own choice, else the server's. Raises when it can't be read."""
    from services.adventure import places
    from services.settings_resolution import resolve_value

    if channel_id is not None:
        own = (await places.of_guild(guild_id)).get(channel_id, {}).get(name)
        if own is not None:
            return own
    return str(await resolve_value(guild_id, SUBSYSTEM, name, default))


async def story_mode(guild_id: int, channel_id: int | None) -> StoryMode:
    """The mode of this channel; ``None`` is the server's.

    Raises when it can't be read: never guess looser. For a thread, give its channel
    (:func:`services.adventure.places.place_id`).
    """
    return StoryMode(
        await _chosen(guild_id, channel_id, "story_mode", DEFAULT_STORY_MODE.value)
    )


async def loosest_story_mode(guild_id: int) -> StoryMode:
    """The freest mode that counts anywhere in this server."""
    from services.adventure import places

    own = [
        StoryMode(values[places.STORY])
        for values in (await places.of_guild(guild_id)).values()
        if places.STORY in values
    ]
    return max([await story_mode(guild_id, None), *own], key=lambda mode: mode.rank)


async def picture_level(guild_id: int, channel_id: int | None) -> PictureLevel:
    """How rough pictures may be in this channel: in adventures and with ``/imagine``."""
    return PictureLevel(
        await _chosen(
            guild_id, channel_id, "picture_level", DEFAULT_PICTURE_LEVEL.value
        )
    )


async def asked_picture_level(guild_id: int, channel_id: int | None) -> PictureLevel:
    """The same when a member asks for a picture: the strictest when unreadable."""
    try:
        return await picture_level(guild_id, channel_id)
    except Exception as exc:  # noqa: BLE001 — never looser than what was chosen
        logger.warning("picture level not read: %s", type(exc).__name__)
        return PictureLevel.GENTLE


async def calm_picture_level(guild_id: int) -> PictureLevel:
    """For portraits and backgrounds: the server's, and never above standard."""
    return min(
        await asked_picture_level(guild_id, None),
        PictureLevel.STANDARD,
        key=lambda a: a.rank,
    )


__all__ = [
    "DEFAULT_PICTURE_LEVEL",
    "DEFAULT_STORY_MODE",
    "NEVER",
    "PICTURE_LEVELS",
    "STORY_MODES",
    "SUBJECT",
    "TELLING",
    "TONE",
    "asked_picture_level",
    "calm_picture_level",
    "loosest_story_mode",
    "picture_level",
    "story_mode",
]
