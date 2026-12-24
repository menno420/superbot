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
from services.adventure.story import Scene
from services.ai_gateway import GeneratedImage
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


def _prompt(scene: Scene) -> str:
    """Only what the players can read: nothing the story still hides."""
    return (
        "Original illustrated fantasy tabletop adventure scene. "
        "Cinematic setting, atmosphere, visible characters and obstacles. "
        "No text, labels or graphic injury. Depict only the following revealed scene: "
        f"{scene.title}. {scene.text}"
    )


def _fingerprint(scene: Scene) -> str:
    return hashlib.sha256(_prompt(scene).encode()).hexdigest()


async def _read(story_key: str, scene: Scene) -> GeneratedImage | None:
    try:
        row = await asyncio.wait_for(
            db.get(story_key, scene.key, _fingerprint(scene)), 3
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
    return await _read(game.story_key, game.scene)


async def make(adventure_id: int, scene_key: str) -> GeneratedImage | None:
    """Have a picture made for a scene that is on show, and keep it for everybody.

    It is kept also when the players moved on meanwhile: the next group gets it.
    """
    game = await adventure_service.get(adventure_id)
    if game is None or game.scene is None or not shows(game, scene_key):
        return None
    if not ai_gateway.adventure_images_admitted(game.guild_id):
        return None
    scene, story_key = game.scene, game.story_key
    fingerprint = _fingerprint(scene)
    # Two groups in the same scene: the second waits and finds the first one's.
    async with _locks.setdefault((story_key, scene_key), asyncio.Lock()):
        if (story_key, scene_key, fingerprint) in _refused:
            return None
        picture = await _read(story_key, scene)
        if picture is not None:
            return picture
        result = await ai_gateway.execute_adventure_image(
            ai_gateway.AdventureImageRequest(
                guild_id=game.guild_id,
                run_id=adventure_id,
                scene=scene_key,
                slot="scene",
                prompt=_prompt(scene),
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
                story=story_key,
                scene=scene_key,
                fingerprint=fingerprint,
                mime=result.image.mime,
                model=result.image.model,
                image=result.image.data,
            )
        except Exception as exc:  # noqa: BLE001 — this group can still have it
            logger.warning("adventure picture not kept: %s", type(exc).__name__)
        return result.image


__all__ = ["make", "shows", "stored"]
