"""2026-12-20: counters could be on with nothing visible, and the channel
picker hid the voice channels the counters' own hint recommends."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import discord

from views.settings.edit_channel import ChannelSettingSelectView, channel_types_for


def test_counter_picker_offers_voice_channels():
    kinds = channel_types_for("counters")
    assert discord.ChannelType.voice in kinds
    assert discord.ChannelType.text in kinds


def test_other_pickers_stay_text_only():
    assert channel_types_for("logging") == [discord.ChannelType.text]


def test_view_uses_the_subsystem_channel_kinds():
    view = ChannelSettingSelectView("counters", "total_channel")
    select = next(c for c in view.children if isinstance(c, discord.ui.ChannelSelect))
    assert discord.ChannelType.voice in select.channel_types


def test_counters_embed_explains_when_nothing_is_bound():
    from cogs.counters_cog import CountersCog
    from services import counter_config

    policy = SimpleNamespace(
        enabled=True,
        total_channel_id=None,
        humans_channel_id=None,
        bots_channel_id=None,
        total_template="👥 {count}",
        humans_template="🧑 {count}",
        bots_template="🤖 {count}",
    )
    counts = MagicMock()
    counts.for_kind.return_value = 2
    with patch("cogs.counters_cog.counter_service.compute_counts", return_value=counts):
        embed = CountersCog._policy_embed(MagicMock(), policy)
    assert "No counter channel picked yet" in embed.description
    assert counter_config.KIND_TOTAL  # module import sanity
