"""A picture for each scene of a story: made once, then shown to every group.

The painter asks for a stored picture when it posts a scene and never waits for a
new one. When there is none it has one made afterwards and adds it. Everything here
answers ``None`` when there is no picture, for whatever reason: the story goes on.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging

from services import adventure_service, ai_gateway
from services.adventure.looks import DEFAULT_LOOK, LOOKS
from services.adventure.modes import picture_level
from services.adventure.story import Scene, Story
from services.ai_gateway import GeneratedImage, PictureLevel, StoryMode
from utils.db import adventure_pictures as db

logger = logging.getLogger("bot.services.adventure.illustrations")

_locks: dict[tuple[str, str], asyncio.Lock] = {}
# Scenes the safety check refused; asking again would only cost another image.
_refused: set[tuple[str, str, str]] = set()


def shows(game: adventure_service.Game | None, scene_key: str) -> bool:
    """Whether the players are in this scene and can see it.

    The revision says nothing here: it goes up with every choice of every player,
    while the scene and its picture stay the same.
    """
    return (
        game is not None
        and game.message_id is not None
        and game.scene is not None
        and game.scene.key == scene_key
        and game.shown_scene == scene_key
    )


_WORDS = {
    PictureLevel.GENTLE: (
        "A friendly scene for young children. Everybody is safe and nobody fights. "
        "No text or labels."
    ),
    PictureLevel.STANDARD: (
        "A scene from a fantasy tabletop adventure. No text, labels or graphic injury."
    ),
    PictureLevel.BOLD: (
        "A scene from a grim fantasy tabletop adventure for adults. Scars, dirt and a "
        "little blood are fine. No text, labels, gore or severed limbs."
    ),
}


def _level_for(story: Story, scene: Scene, allowed: PictureLevel) -> PictureLevel:
    """Bold only where it shows: a calm scene keeps the picture it has already."""
    grim = scene.look == "dark" or story.mode.rank >= StoryMode.MATURE.rank
    if allowed is PictureLevel.BOLD and not grim:
        return PictureLevel.STANDARD
    return allowed


def _kept_as(story_key: str, level: PictureLevel) -> str:
    """Each level keeps its own pictures, so servers never get each other's."""
    return story_key if level is PictureLevel.STANDARD else f"{story_key}:{level.value}"


def _prompt(scene: Scene, level: PictureLevel = PictureLevel.STANDARD) -> str:
    """Only what the players can read: nothing the story still hides."""
    look = LOOKS[DEFAULT_LOOK if level is PictureLevel.GENTLE else scene.look]
    return f"{look} {_WORDS[level]} Show only this: " + (
        scene.picture or f"{scene.title}. {scene.text}"
    )


def _fingerprint(scene: Scene, level: PictureLevel) -> str:
    return hashlib.sha256(_prompt(scene, level).encode()).hexdigest()


async def _read(
    story_key: str, scene: Scene, level: PictureLevel
) -> GeneratedImage | None:
    try:
        row = await asyncio.wait_for(
            db.get(_kept_as(story_key, level), scene.key, _fingerprint(scene, level)),
            3,
        )
    except Exception as exc:  # noqa: BLE001 — a scene is posted without its picture
        logger.warning("adventure picture not read: %s", type(exc).__name__)
        return None
    if row is None:
        return None
    return GeneratedImage(bytes(row["image"]), row["mime"], row["model"])


async def stored(game: adventure_service.Game) -> GeneratedImage | None:
    """The picture of the scene a game is in, when there is one already."""
    if game.scene is None or not ai_gateway.adventure_images_admitted(game.guild_id):
        return None
    level = await level_of(game)
    if level is None:
        return None
    return await _read(game.story_key, game.scene, level)


async def level_of(game: adventure_service.Game) -> PictureLevel | None:
    """``None`` when the server's choice can't be read: no picture, no guess."""
    if game.story is None or game.scene is None:
        return None
    try:
        allowed = await asyncio.wait_for(picture_level(game.guild_id, game.place_id), 3)
    except Exception as exc:  # noqa: BLE001 — a scene is posted without its picture
        logger.warning("picture level not read: %s", type(exc).__name__)
        return None
    return _level_for(game.story, game.scene, allowed)


async def make(adventure_id: int, scene_key: str) -> GeneratedImage | None:
    """Have a picture made for a scene that is on show, and keep it for everybody.

    It is kept also when the players moved on meanwhile: the next group gets it.
    """
    game = await adventure_service.get(adventure_id)
    if game is None or game.scene is None or not shows(game, scene_key):
        return None
    if not ai_gateway.adventure_images_admitted(game.guild_id):
        return None
    level = await level_of(game)
    if level is None:
        return None
    scene, story_key = game.scene, game.story_key
    fingerprint = _fingerprint(scene, level)
    # Two groups in the same scene: the second waits and finds the first one's.
    async with _locks.setdefault((story_key, scene_key), asyncio.Lock()):
        if (story_key, scene_key, fingerprint) in _refused:
            return None
        picture = await _read(story_key, scene, level)
        if picture is not None:
            # The wait for another group can outlast the server's choice.
            now = await level_of(game)
            return picture if now is not None and level.rank <= now.rank else None
        result = await ai_gateway.execute_adventure_image(
            ai_gateway.AdventureImageRequest(
                guild_id=game.guild_id,
                channel_id=game.place_id,
                run_id=adventure_id,
                scene=scene_key,
                # Another level is another picture, not the same one asked twice.
                slot="scene"
                if level is PictureLevel.STANDARD
                else f"scene-{level.value}",
                prompt=_prompt(scene, level),
                level=level,
            ),
        )
        if result.status == "blocked":
            _refused.add((story_key, scene_key, fingerprint))
        if result.image is None:
            logger.info(
                "no adventure picture for %s/%s: %s",
                story_key,
                scene_key,
                result.status,
            )
            return None
        try:
            await db.put(
                story=_kept_as(story_key, level),
                scene=scene_key,
                fingerprint=fingerprint,
                mime=result.image.mime,
                model=result.image.model,
                image=result.image.data,
            )
        except Exception as exc:  # noqa: BLE001 — this group can still have it
            logger.warning("adventure picture not kept: %s", type(exc).__name__)
        return result.image


__all__ = ["level_of", "make", "shows", "stored"]
