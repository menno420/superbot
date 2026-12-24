"""Opt-in integration seam for illustrations of published Adventure scenes.

The future painter calls this after committing and publishing a new scene,
not on every turn or on a player-controlled text event. No caller is wired
yet, and the separate Adventure image switch defaults off.
"""

from __future__ import annotations

from services import adventure_service, ai_gateway


def _shows(game: adventure_service.Game | None, guild_id: int, scene: str) -> bool:
    """Whether the players are in this scene and can see it.

    The revision says nothing here: it goes up with every choice of every
    player, while the scene and its picture stay the same.
    """
    return (
        game is not None
        and game.guild_id == guild_id
        and game.message_id is not None
        and game.scene is not None
        and game.scene.key == scene
        and game.shown_scene == scene
    )


async def illustrate_published_scene(
    *,
    adventure_id: int,
    guild_id: int,
    scene_key: str,
) -> ai_gateway.ImageResult:
    """Generate only from a persisted, already-visible scene.

    The painter owns dispatch only on scene changes, and attachment to the
    message that shows the scene now: a lost message is painted again, and the
    picture still fits it. This helper never mutates adventure state or posts.
    """
    game = await adventure_service.get(adventure_id)
    if game is None or game.scene is None or not _shows(game, guild_id, scene_key):
        return ai_gateway.ImageResult("stale_event")
    scene = game.scene
    prompt = (
        "Original illustrated fantasy tabletop adventure scene. "
        "Cinematic setting, atmosphere, visible characters and obstacles. "
        "No text, labels or graphic injury. Depict only the following revealed scene: "
        f"{scene.title}. {scene.text}"
    )
    result = await ai_gateway.execute_adventure_image(
        ai_gateway.AdventureImageRequest(
            guild_id=guild_id,
            run_id=adventure_id,
            scene=scene.key,
            slot="scene",
            prompt=prompt,
        ),
    )
    if result.image is not None:
        # The players may have moved on during the external call. Never return
        # old art to a painter that could attach it to the next scene.
        current = await adventure_service.get(adventure_id)
        if not _shows(current, guild_id, scene_key):
            return ai_gateway.ImageResult("stale_event")
    return result
