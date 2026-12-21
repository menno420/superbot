"""Tests for the 420 easter-egg subsystem (PR #420).

Pins the two surfaces:

* ``FourTwentyStage`` — the passive message hook: matches 420/4:20/blaze
  it, ignores look-alikes (1420, 4200), is observe-only (never deletes /
  short-circuits), and self-rate-limits per channel.
* ``_FourTwentyPanelView`` — the ``!420`` panel: wisdom + fact buttons
  edit in place, overview returns.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from cogs.four_twenty_cog import (
    FOUR_TWENTY_STAGE_NAME,
    FOUR_TWENTY_STAGE_ORDER,
    FourTwentyStage,
    _FourTwentyPanelView,
)
from core.runtime.message_pipeline import MessagePipelineContext

# ---------------------------------------------------------------------------
# Trigger matching
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "420",
        "it's 4:20 somewhere",
        "4-20 baby",
        "blaze it",
        "BLAZE IT",
        "four twenty",
        "four-twenty",
        "lol 420 dude",
        "420!",
        "(420)",
        "see you at 4:20pm",
        "420blazeit",
        "<@99> what about 420?",
    ],
)
def test_trigger_matches(text):
    from cogs.four_twenty_cog import _TRIGGER_RE

    assert _TRIGGER_RE.search(text) is not None


@pytest.mark.parametrize(
    "text",
    [
        "1420",
        "4200",
        "the year 2042",
        "channel 14200",
        "hello world",
        "score is 42",
        "",
        # Live test 3 (2026-12-21): the owner's own username set it off.
        "menno420",
        "user_420",
        "420er",
        "thanks menno420!",
        "1,420 coins",
        "420.50",
        "420,000 xp",
        "trailblaze it",
        "blaze item",
        "twentyfour twentyone",
    ],
)
def test_trigger_rejects_lookalikes(text):
    from cogs.four_twenty_cog import _TRIGGER_RE

    assert _TRIGGER_RE.search(text) is None


# ---------------------------------------------------------------------------
# Stage behaviour
# ---------------------------------------------------------------------------


def _ctx(content: str, channel_id: int = 1):
    message = MagicMock()
    message.content = content
    message.add_reaction = AsyncMock()
    channel = MagicMock()
    channel.id = channel_id
    channel.send = AsyncMock()
    message.channel = channel
    bot = MagicMock()
    # Only these names are commands ("420 friends" is not one).
    bot.get_command = lambda name: MagicMock() if name in {"ban", "420"} else None
    return MessagePipelineContext(bot=bot, message=message), message


@pytest.mark.asyncio
async def test_stage_skips_bot_commands_but_not_mentions():
    import config

    stage = FourTwentyStage()
    for command in (f"{config.PREFIX}ban @someone 420 spam", f"{config.PREFIX}420"):
        ctx, message = _ctx(command)
        await stage.process(ctx)
        message.add_reaction.assert_not_awaited()
    # The skipped commands must not have used up the channel's cooldown.
    ctx, message = _ctx("<@99> 420?")
    with patch("cogs.four_twenty_cog.random.random", return_value=0.99):
        await stage.process(ctx)
    message.add_reaction.assert_awaited_once()


def test_stage_identity():
    stage = FourTwentyStage()
    assert stage.name == FOUR_TWENTY_STAGE_NAME
    assert stage.order == FOUR_TWENTY_STAGE_ORDER
    # Must run after the auto-mod / game tiers (10–30) so it never leafs a
    # message that's about to be deleted, but BEFORE the AI natural-language
    # stage (order=70), which short-circuits the pipeline on a bot mention.
    # That ordering is the whole fix for "@bot … 420" not getting a 🍃.
    assert 30 < stage.order < 70


def test_runs_before_ai_stage_so_mentions_still_get_leafed():
    """Regression guard: the AI natural-language stage short-circuits the
    pipeline on a bot mention, so the 🍃 stage MUST be ordered ahead of it
    or ``@bot … 420`` messages silently never fire. Pin the live order
    relationship against the AI stage itself, not a magic number.
    """
    from core.runtime.ai.natural_language_stage import STAGE_ORDER as AI_ORDER

    assert FOUR_TWENTY_STAGE_ORDER < AI_ORDER


@pytest.mark.asyncio
async def test_stage_reacts_on_match_and_is_observe_only():
    stage = FourTwentyStage()
    ctx, message = _ctx("420 friends")
    # Force the one-liner branch on so we can assert it routes to channel.send.
    with patch("cogs.four_twenty_cog.random.random", return_value=0.0):
        result = await stage.process(ctx)
    message.add_reaction.assert_awaited_once_with("🍃")
    message.channel.send.assert_awaited_once()
    # Never destructive, never short-circuits the pipeline.
    assert result.deleted is False
    assert result.short_circuit is False


@pytest.mark.asyncio
async def test_stage_reaction_only_when_random_high():
    stage = FourTwentyStage()
    ctx, message = _ctx("blaze it")
    with patch("cogs.four_twenty_cog.random.random", return_value=0.99):
        await stage.process(ctx)
    message.add_reaction.assert_awaited_once_with("🍃")
    message.channel.send.assert_not_awaited()  # quiet react, no one-liner


@pytest.mark.asyncio
async def test_stage_ignores_non_match():
    stage = FourTwentyStage()
    ctx, message = _ctx("just a normal message")
    result = await stage.process(ctx)
    message.add_reaction.assert_not_awaited()
    assert result.deleted is False and result.short_circuit is False


@pytest.mark.asyncio
async def test_stage_per_channel_cooldown():
    stage = FourTwentyStage()
    ctx1, m1 = _ctx("420", channel_id=7)
    ctx2, m2 = _ctx("420 again", channel_id=7)
    with patch("cogs.four_twenty_cog.random.random", return_value=0.99):
        await stage.process(ctx1)
        await stage.process(ctx2)  # same channel, within cooldown
    m1.add_reaction.assert_awaited_once()
    m2.add_reaction.assert_not_awaited()  # suppressed by cooldown


@pytest.mark.asyncio
async def test_stage_swallows_reaction_failure():
    stage = FourTwentyStage()
    ctx, message = _ctx("420")
    message.add_reaction = AsyncMock(
        side_effect=discord.HTTPException(MagicMock(), "boom")
    )
    # Must not raise — the egg can never break message handling.
    result = await stage.process(ctx)
    assert result.deleted is False and result.short_circuit is False


# ---------------------------------------------------------------------------
# Panel
# ---------------------------------------------------------------------------


def _panel():
    cog = MagicMock()
    cog._wisdom = ["stay leafy"]
    cog._facts = ["420 is the sum of four primes"]
    author = MagicMock()
    author.id = 1
    return _FourTwentyPanelView(author, cog)


async def _click(view, label: str, interaction) -> None:
    """Invoke a decorator-defined button callback the way discord.py does."""
    btn = next(
        c
        for c in view.children
        if isinstance(c, discord.ui.Button) and c.label == label
    )
    btn._view = view  # discord.py binds the parent view via Item._view
    await btn.callback(interaction)


@pytest.mark.asyncio
async def test_wisdom_button_edits_in_place():
    view = _panel()
    interaction = MagicMock()
    interaction.response.edit_message = AsyncMock()
    await _click(view, "🍃 Wisdom", interaction)
    interaction.response.edit_message.assert_awaited_once()
    embed = interaction.response.edit_message.await_args.kwargs["embed"]
    assert "stay leafy" in embed.description


@pytest.mark.asyncio
async def test_fact_button_edits_in_place():
    view = _panel()
    interaction = MagicMock()
    interaction.response.edit_message = AsyncMock()
    await _click(view, "🔢 420 Fact", interaction)
    interaction.response.edit_message.assert_awaited_once()
    embed = interaction.response.edit_message.await_args.kwargs["embed"]
    assert "four primes" in embed.description


@pytest.mark.asyncio
async def test_panel_handles_empty_pools_gracefully():
    cog = MagicMock()
    cog._wisdom = []
    cog._facts = []
    author = MagicMock()
    author.id = 1
    view = _FourTwentyPanelView(author, cog)
    interaction = MagicMock()
    interaction.response.edit_message = AsyncMock()
    await _click(view, "🍃 Wisdom", interaction)
    embed = interaction.response.edit_message.await_args.kwargs["embed"]
    assert "No wisdom available" in embed.description
