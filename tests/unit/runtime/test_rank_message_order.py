"""A prefix rank read must not overtake its own passive XP award."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from cogs import xp_cog
from core.runtime import message_pipeline as pipeline


@pytest.mark.asyncio
@pytest.mark.parametrize("command_first", [True, False])
async def test_rank_reads_after_own_reward(monkeypatch, command_first):
    message = SimpleNamespace(id=81, author=SimpleNamespace(bot=False, id=1), guild=SimpleNamespace(id=2))
    ctx = SimpleNamespace(message=message, author=message.author, guild=message.guild, send=AsyncMock())
    level = 4
    observed = []

    async def award(ctx):
        nonlocal level
        await asyncio.sleep(0)
        level = 5
        return pipeline.StageResult()

    async def render(*args, **kwargs):
        observed.append(level)
        return MagicMock(), None

    monkeypatch.setattr(pipeline, "_STAGES", [SimpleNamespace(name="xp", process=award)])
    monkeypatch.setattr(pipeline, "_stages_turned_off", AsyncMock(return_value=frozenset()))
    monkeypatch.setattr(xp_cog.score_service, "hidden_members", AsyncMock(return_value=set()))
    monkeypatch.setattr(xp_cog, "get_provider", lambda _: None)
    monkeypatch.setattr(xp_cog, "_RankView", MagicMock())
    monkeypatch.setattr(xp_cog, "build_rank_response", render)
    tasks = [xp_cog.XpCog.rank.callback(None, ctx), pipeline.dispatch(MagicMock(), message)]
    await asyncio.gather(*(tasks if command_first else reversed(tasks)))
    assert observed == [5]


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["disabled", "filtered", "error", "cancelled", "slow_tail"])
async def test_rank_waiter_does_not_depend_on_later_stages(monkeypatch, reason):
    msg = SimpleNamespace(id=82, author=SimpleNamespace(bot=False, id=1), guild=SimpleNamespace(id=2))
    stop = asyncio.Event()
    entered = asyncio.Event()

    async def before(ctx):
        return pipeline.StageResult(short_circuit=reason == "filtered")

    async def xp(ctx):
        if reason == "error":
            raise ValueError("fixture")
        if reason == "cancelled":
            entered.set()
            await stop.wait()
        return pipeline.StageResult()

    async def tail(ctx):
        entered.set()
        await stop.wait()
        return pipeline.StageResult()

    stages = [SimpleNamespace(name=name, process=fn)
              for name, fn in (("cleanup", before), ("xp", xp), ("tail", tail))]
    monkeypatch.setattr(pipeline, "_STAGES", stages)
    off = frozenset({"xp"}) if reason == "disabled" else frozenset()
    monkeypatch.setattr(pipeline, "_stages_turned_off", AsyncMock(return_value=off))
    work = asyncio.create_task(pipeline.dispatch(MagicMock(), msg))
    try:
        if reason == "filtered":
            await work
        else:
            await asyncio.wait_for(entered.wait(), 1)
        if reason == "cancelled":
            assert await pipeline.wait_for_chat_xp(SimpleNamespace(id=83))
            reader = asyncio.create_task(pipeline.wait_for_chat_xp(msg))
            await asyncio.sleep(0)
            await asyncio.sleep(0)
            assert not reader.done()
            work.cancel()
            assert await asyncio.wait_for(reader, 1)
        else:
            assert await asyncio.wait_for(pipeline.wait_for_chat_xp(msg), 1)
    finally:
        stop.set()
        await asyncio.gather(work, return_exceptions=True)
    assert id(msg) not in pipeline._XP_PENDING
