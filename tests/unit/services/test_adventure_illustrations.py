"""One picture for each scene: made once, kept, and never in the way of the story."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from core.runtime.ai.image_contracts import GeneratedImage, ImageProfile, ImageResult
from services.adventure import illustrations as art

FOREST = SimpleNamespace(key="forest", title="Forest", text="A misty woodland")
CAVE = SimpleNamespace(key="cave", title="Cave", text="Dark")
PICTURE = GeneratedImage(b"pixels", "image/jpeg", "model")


def game(**overrides):
    values = dict(
        id=42, guild_id=10, revision=3, shown=3, message_id=100, story_key="tale",
        shown_scene="forest", scene=FOREST, secret="Unrevealed boss",
    )
    values.update(overrides)
    return SimpleNamespace(**values)


@pytest.fixture
def world(monkeypatch):
    kept = {}

    async def get(story, scene, fingerprint):
        return kept.get((story, scene, fingerprint))

    async def put(*, story, scene, fingerprint, mime, model, image):
        kept[story, scene, fingerprint] = {"mime": mime, "model": model, "image": image}

    generate = AsyncMock(return_value=ImageResult("success", PICTURE))
    monkeypatch.setattr(art, "_locks", {})
    monkeypatch.setattr(art, "_refused", set())
    monkeypatch.setattr(art.db, "get", get)
    monkeypatch.setattr(art.db, "put", put)
    monkeypatch.setattr(art.ai_gateway, "adventure_images_admitted", lambda guild: guild == 10)
    monkeypatch.setattr(art.ai_gateway, "execute_adventure_image", generate)
    monkeypatch.setattr(art.adventure_service, "get", AsyncMock(return_value=game()))
    return SimpleNamespace(kept=kept, generate=generate, get=art.adventure_service.get)


@pytest.mark.parametrize("data", [
    None, game(message_id=None), game(scene=None), game(shown_scene="cave"), game(scene=CAVE),
    game(guild_id=11),
])
async def test_a_scene_nobody_sees_or_a_switch_that_is_off_makes_nothing(world, data):
    world.get.return_value = data
    assert await art.make(42, "forest") is None
    world.generate.assert_not_awaited()


async def test_made_once_and_then_for_every_group(world):
    assert await art.stored(game()) is None
    # Choices raise the revision; the scene is what counts.
    world.get.return_value = game(revision=9, shown=8)
    assert await art.make(42, "forest") == PICTURE
    request = world.generate.await_args.args[0]
    assert (request.run_id, request.scene, request.slot) == (42, "forest", "scene")
    assert request.profile is ImageProfile.QUALITY
    assert "A misty woodland" in request.prompt and "Unrevealed boss" not in request.prompt
    assert await art.stored(game(id=43)) == PICTURE
    assert await art.make(43, "forest") == PICTURE
    world.generate.assert_awaited_once()


async def test_two_groups_at_the_same_moment_cost_one_picture(world):
    async def slowly(_request):
        await asyncio.sleep(0.01)
        return ImageResult("success", PICTURE)

    world.generate.side_effect = slowly
    assert await asyncio.gather(art.make(42, "forest"), art.make(43, "forest")) == [PICTURE, PICTURE]
    world.generate.assert_awaited_once()


async def test_changed_words_get_a_new_picture(world):
    await art.make(42, "forest")
    changed = SimpleNamespace(key="forest", title="Forest", text="It burned down")
    assert await art.stored(game(scene=changed)) is None


async def test_a_refused_scene_is_not_tried_again_but_a_failure_is(world):
    world.generate.return_value = ImageResult("unavailable")
    assert await art.make(42, "forest") is None
    world.generate.return_value = ImageResult("blocked")
    assert await art.make(43, "forest") is None
    assert await art.make(44, "forest") is None
    assert world.generate.await_count == 2


async def test_the_switch_hides_kept_pictures_too(world):
    await art.make(42, "forest")
    assert await art.stored(game(guild_id=11)) is None


async def test_a_database_that_is_away_only_costs_the_picture(world, monkeypatch):
    monkeypatch.setattr(art.db, "get", AsyncMock(side_effect=RuntimeError("down")))
    monkeypatch.setattr(art.db, "put", AsyncMock(side_effect=RuntimeError("down")))
    assert await art.stored(game()) is None
    assert await art.make(42, "forest") == PICTURE


def test_every_scene_of_every_story_has_a_key_and_a_prompt_the_gateway_accepts():
    from core.runtime.ai.image_contracts import MAX_PROMPT_CHARS
    from core.runtime.ai.image_gateway import _KEY_PART
    from services.adventure.story import stories

    scenes = [scene for story in stories().values() for scene in story.scenes.values()]
    assert scenes
    assert all(_KEY_PART.fullmatch(scene.key) for scene in scenes)
    assert all(len(art._prompt(scene)) <= MAX_PROMPT_CHARS for scene in scenes)
