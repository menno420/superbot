"""Opt-in integration seam for illustrations of published Adventure scenes.

The future painter calls this after committing and publishing a new scene,
not on every turn or on a player-controlled text event. No caller is wired
yet, and the separate Adventure image switch defaults off.
"""

from __future__ import annotations

from services import adventure_service, ai_gateway


async def illustrate_published_scene(
    *,
    adventure_id: int,
    guild_id: int,
    revision: int,
) -> ai_gateway.ImageResult:
    """Generate only from a persisted, already-visible scene at this revision.

    The painter owns dispatch only on scene changes and attachment to the
    same game/channel. This helper never mutates adventure state or posts.
    """
    game = await adventure_service.get(adventure_id)
    if (
        game is None
        or game.guild_id != guild_id
        or game.revision != revision
        or game.shown != revision
        or game.message_id is None
        or game.scene is None
        or game.shown_scene != game.scene.key
    ):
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
            revision=revision,
            slot="scene",
            prompt=prompt,
        ),
    )
    if result.image is not None:
        # A player may have moved on during the external call. Never return
        # old art to a painter that could attach it to the newer scene.
        current = await adventure_service.get(adventure_id)
        if (
            current is None
            or current.guild_id != guild_id
            or current.revision != revision
            or current.shown != revision
            or current.message_id != game.message_id
        ):
            return ai_gateway.ImageResult("stale_event")
    return result
