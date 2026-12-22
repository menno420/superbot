"""Tests for cogs.starboard_cog helpers (idea B1 / PR 2).

The self-star discount needs the cog to know whether the message author is among
the ⭐ reactors. ``_author_starred`` answers that from a message's reaction list;
these tests pin its behaviour (found / not-found / wrong-emoji / API-failure →
fail-open) without a live Discord connection.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from cogs import starboard_cog
from cogs.starboard_cog import StarboardCog, _author_starred, _count_emoji
from services import starboard_service


class _Reaction:
    """Minimal stand-in for ``discord.Reaction`` with an async ``users()``."""

    def __init__(self, emoji: str, user_ids: list[int], *, raises=False, count=None):
        self.emoji = emoji
        self.count = count if count is not None else len(user_ids)
        self._user_ids = user_ids
        self._raises = raises

    def users(self):
        raises = self._raises
        user_ids = self._user_ids

        async def _gen():
            if raises:
                raise discord.HTTPException(
                    SimpleNamespace(status=500, reason="Server Error"),
                    "boom",
                )
            for uid in user_ids:
                yield SimpleNamespace(id=uid)

        return _gen()


def _message(author_id: int, reactions: list[_Reaction]) -> SimpleNamespace:
    return SimpleNamespace(author=SimpleNamespace(id=author_id), reactions=reactions)


def test_count_emoji_reads_the_matching_reaction():
    msg = _message(10, [_Reaction("⭐", [1, 2, 3], count=3), _Reaction("🔥", [9])])
    assert _count_emoji(msg, "⭐") == 3
    assert _count_emoji(msg, "💎") == 0


@pytest.mark.asyncio
async def test_author_starred_true_when_author_reacted():
    msg = _message(10, [_Reaction("⭐", [1, 10, 2])])
    assert await _author_starred(msg, "⭐") is True


@pytest.mark.asyncio
async def test_author_starred_false_when_author_absent():
    msg = _message(10, [_Reaction("⭐", [1, 2, 3])])
    assert await _author_starred(msg, "⭐") is False


@pytest.mark.asyncio
async def test_author_starred_ignores_other_emoji():
    msg = _message(10, [_Reaction("🔥", [10])])
    assert await _author_starred(msg, "⭐") is False


@pytest.mark.asyncio
async def test_author_starred_fails_open_on_api_error():
    msg = _message(10, [_Reaction("⭐", [10], raises=True)])
    assert await _author_starred(msg, "⭐") is False


def _board_cog(monkeypatch, *, may_flow: bool):
    """A cog whose board exists, with the audience check answering ``may_flow``."""
    old_post = SimpleNamespace(edit=AsyncMock(), delete=AsyncMock())
    board = MagicMock(spec=discord.TextChannel)
    board.send = AsyncMock(return_value=SimpleNamespace(id=900))
    board.fetch_message = AsyncMock(return_value=old_post)
    monkeypatch.setattr(starboard_cog, "content_may_flow", lambda _s, _b: may_flow)
    monkeypatch.setattr(starboard_cog, "_build_embed", lambda *_a: discord.Embed())
    monkeypatch.setattr(starboard_service, "record_post", AsyncMock())
    cog = StarboardCog(SimpleNamespace(get_channel=lambda _id: board))
    message = SimpleNamespace(id=5, channel=SimpleNamespace(mention="<#1>"))

    async def apply(action, posted_id=None):
        await cog._apply(
            SimpleNamespace(id=1),
            message,
            "⭐",
            starboard_service.StarboardOutcome(action, 7, posted_id, 3),
        )

    return board, old_post, apply


async def test_a_message_from_a_private_channel_never_reaches_the_board(monkeypatch):
    board, old_post, apply = _board_cog(monkeypatch, may_flow=False)

    await apply(starboard_service.POST)
    await apply(starboard_service.EDIT, 900)

    board.send.assert_not_awaited()
    old_post.edit.assert_not_awaited()
    starboard_service.record_post.assert_not_awaited()

    # Taking a post off the board shows nobody anything.
    await apply(starboard_service.DELETE, 900)
    old_post.delete.assert_awaited_once()


async def test_a_message_every_board_reader_can_see_is_posted(monkeypatch):
    board, _old_post, apply = _board_cog(monkeypatch, may_flow=True)

    await apply(starboard_service.POST)

    board.send.assert_awaited_once()
    starboard_service.record_post.assert_awaited_once()
