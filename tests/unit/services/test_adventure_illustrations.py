"""Prepare only published, non-stale Adventure events for the shared gateway."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from core.runtime.ai.image_contracts import GeneratedImage, ImageProfile, ImageResult
from services.adventure import illustrations


def game(**overrides):
    values = dict(
        guild_id=10, revision=3, shown=3, message_id=100, shown_scene="forest",
        scene=SimpleNamespace(key="forest", title="Forest", text="A misty woodland"),
        secret="Unrevealed boss",
    )
    values.update(overrides)
    return SimpleNamespace(**values)


@pytest.mark.parametrize("data", [
    None, game(guild_id=11),
    game(message_id=None), game(scene=None), game(shown_scene="cave"),
    game(scene=SimpleNamespace(key="cave", title="Cave", text="Dark")),
])
async def test_unpublished_or_wrong_scene_never_generates(monkeypatch, data):
    generate = AsyncMock()
    monkeypatch.setattr(illustrations.adventure_service, "get", AsyncMock(return_value=data))
    monkeypatch.setattr(illustrations.ai_gateway, "execute_adventure_image", generate)
    result = await illustrations.illustrate_published_scene(adventure_id=42, guild_id=10, scene_key="forest")
    assert result.status == "stale_event"
    generate.assert_not_awaited()


@pytest.mark.parametrize("latest,expected", [
    (game(), "success"),
    # Three players chose, the page was painted and had to be sent again.
    (game(revision=6, shown=5, message_id=101), "success"),
    (game(revision=6, scene=SimpleNamespace(key="cave", title="Cave", text="Dark")), "stale_event"),
    (game(shown_scene="cave", scene=SimpleNamespace(key="cave", title="Cave", text="Dark")), "stale_event"),
    (None, "stale_event"),
])
async def test_scene_prompt_and_stale_delivery(monkeypatch, latest, expected):
    generate = AsyncMock(return_value=ImageResult("success", GeneratedImage(b"pixels","image/jpeg","model")))
    monkeypatch.setattr(illustrations.adventure_service, "get", AsyncMock(side_effect=[game(),latest]))
    monkeypatch.setattr(illustrations.ai_gateway, "execute_adventure_image", generate)
    result = await illustrations.illustrate_published_scene(adventure_id=42, guild_id=10, scene_key="forest")
    req = generate.await_args.args[0]
    assert (req.run_id, req.scene, req.slot, req.profile) == (42,"forest","scene",ImageProfile.QUALITY)
    assert "A misty woodland" in req.prompt
    assert "Unrevealed boss" not in req.prompt
    assert result.status == expected
    assert (result.image is not None) == (expected == "success")


def test_every_scene_of_every_story_has_a_key_the_gateway_accepts():
    from core.runtime.ai.image_gateway import _KEY_PART
    from services.adventure.story import stories

    keys = [key for story in stories().values() for key in story.scenes]
    assert keys
    assert all(_KEY_PART.fullmatch(key) for key in keys)
