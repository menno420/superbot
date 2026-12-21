"""Tests for the CountingStage migration (§3.2).

Stage wrapper contract:
  - delete → short_circuit + deleted flags
  - no-delete → empty result
  - delegates to cog._process_counting_message
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from cogs.counting._stage import (
    COUNTING_STAGE_NAME,
    COUNTING_STAGE_ORDER,
    CountingStage,
)
from core.runtime.message_pipeline import MessagePipelineContext


class TestCountingStage:
    def test_metadata(self):
        stage = CountingStage(MagicMock())
        assert stage.name == COUNTING_STAGE_NAME == "counting"
        assert stage.order == COUNTING_STAGE_ORDER == 15

    @pytest.mark.asyncio
    async def test_delete_short_circuits(self):
        cog = MagicMock()
        cog._process_counting_message = AsyncMock(return_value=True)
        stage = CountingStage(cog)
        ctx = MessagePipelineContext(bot=MagicMock(), message=MagicMock())

        result = await stage.process(ctx)

        assert result.deleted is True
        assert result.short_circuit is True
        assert result.moderation_action is None

    @pytest.mark.asyncio
    async def test_no_delete_passes_through(self):
        cog = MagicMock()
        cog._process_counting_message = AsyncMock(return_value=False)
        stage = CountingStage(cog)
        ctx = MessagePipelineContext(bot=MagicMock(), message=MagicMock())

        result = await stage.process(ctx)

        assert result.deleted is False
        assert result.short_circuit is False

    @pytest.mark.asyncio
    async def test_delegates_message_to_cog(self):
        cog = MagicMock()
        cog._process_counting_message = AsyncMock(return_value=False)
        stage = CountingStage(cog)
        message = MagicMock()
        ctx = MessagePipelineContext(bot=MagicMock(), message=message)

        await stage.process(ctx)

        cog._process_counting_message.assert_awaited_once_with(message)


class TestCountingMarksGameChannel:
    """2026-12-20: the chat AI replied to the counting move `1`."""

    @pytest.mark.asyncio
    async def test_counting_channel_marked(self):
        cog = MagicMock()
        cog.is_counting_channel = MagicMock(return_value=True)
        cog._process_counting_message = AsyncMock(return_value=False)
        ctx = MessagePipelineContext(bot=MagicMock(), message=MagicMock())
        await CountingStage(cog).process(ctx)
        assert ctx.metadata["game_channel"] == "counting"

    @pytest.mark.asyncio
    async def test_other_channel_not_marked(self):
        cog = MagicMock()
        cog.is_counting_channel = MagicMock(return_value=False)
        cog._process_counting_message = AsyncMock(return_value=False)
        ctx = MessagePipelineContext(bot=MagicMock(), message=MagicMock())
        await CountingStage(cog).process(ctx)
        assert "game_channel" not in ctx.metadata

    def test_is_counting_channel_reads_count_data(self):
        from cogs.counting_cog import CountingCog

        cog = CountingCog.__new__(CountingCog)
        cog.count_data = {"99": {"channels": {"7": {}}}}
        msg = MagicMock()
        msg.guild.id = 99
        msg.channel.id = 7
        assert cog.is_counting_channel(msg) is True
        msg.channel.id = 8
        assert cog.is_counting_channel(msg) is False
