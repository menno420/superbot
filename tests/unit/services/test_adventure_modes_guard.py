"""A level that became tamer while something was being made or was waiting."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from core.runtime.ai.image_contracts import GeneratedImage, ImageProfile, ImageRequest, ImageResult
from services import ai_gateway
from services.adventure import modes
from services.ai_gateway import PictureLevel

MADE = ImageResult("success", GeneratedImage(b"x", "image/jpeg", "m"))


@pytest.mark.parametrize("made_for,now,delivered", [
    (PictureLevel.BOLD, PictureLevel.BOLD, True),
    (PictureLevel.BOLD, PictureLevel.GENTLE, False),
    (PictureLevel.STANDARD, PictureLevel.BOLD, True),
    (PictureLevel.STANDARD, PictureLevel.GENTLE, False),
    (PictureLevel.GENTLE, RuntimeError, True),
    (PictureLevel.STANDARD, RuntimeError, False),
])
async def test_a_picture_is_checked_again_before_it_is_handed_over(monkeypatch, made_for, now, delivered):
    read = AsyncMock(return_value=now) if isinstance(now, PictureLevel) else AsyncMock(side_effect=now)
    monkeypatch.setattr(modes, "picture_level", read)
    monkeypatch.setattr(ai_gateway, "get_default_gateway", lambda: SimpleNamespace(
        execute_image=AsyncMock(return_value=MADE)))
    result = await ai_gateway.execute_image(
        ImageRequest(1, 10, 20, ImageProfile.QUICK, "x", level=made_for))
    assert (result.image is not None) == delivered


async def test_an_unreadable_choice_asks_for_the_strictest_picture(monkeypatch):
    monkeypatch.setattr(modes, "picture_level", AsyncMock(side_effect=RuntimeError))
    assert await modes.asked_picture_level(1, 2) is PictureLevel.GENTLE
    assert await modes.calm_picture_level(1) is PictureLevel.GENTLE
    monkeypatch.setattr(modes, "picture_level", AsyncMock(return_value=PictureLevel.BOLD))
    assert await modes.calm_picture_level(1) is PictureLevel.STANDARD
