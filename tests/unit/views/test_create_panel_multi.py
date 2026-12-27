"""Tests for the multi-name channel-create panel (audit P1-10).

``_CreateSubView`` adopted ``views.selectors.MultiSelect`` for the name
picker: an admin can pick several preset names and add custom names, all
created under one chosen category in a single pass.  These tests pin:

- the name picker is a MultiSelect (presets), category stays single;
- preset selections + custom-modal entries compose into ``all_names``
  (de-duplicated, order preserved);
- "Create Channel" requires at least one name;
- create loops over every name under the one category and partitions the
  outcome into created / renamed / permission-denied / failed.

NB: ``create_btn`` calls ``restore_parent_or_send_fresh`` twice — first
with the *result* embed, then with the manager-panel embed — so tests
capture every embed and assert against the first (the result).
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from services.lifecycle import PARTIAL, SUCCESS
from services.lifecycle.contracts import LifecycleResult, StepResult


def _name_select(view) -> discord.ui.Select:
    """The windowed name multi-select (placeholder distinguishes it from category)."""
    return next(
        c
        for c in view.children
        if isinstance(c, discord.ui.Select) and "name" in (c.placeholder or "").lower()
    )


def _category_select(view) -> discord.ui.Select:
    """The windowed category single-select (placeholder distinguishes it)."""
    return next(
        c
        for c in view.children
        if isinstance(c, discord.ui.Select)
        and "categor" in (c.placeholder or "").lower()
    )


def _lifecycle_result(steps, outcome):
    return LifecycleResult(
        mutation_id="m1",
        guild_id=1,
        domain="channel",
        operation="create",
        outcome=outcome,
        reversibility="compensatable",
        steps=tuple(steps),
    )


def _made_channel(name):
    ch = MagicMock()
    ch.mention = f"#{name}"
    ch.name = name
    return ch


def _build_view():
    from views.channels.create_panel import _CreateSubView

    ctx = MagicMock()
    ctx.author = MagicMock()
    ctx.author.id = 1
    ctx.guild = MagicMock()
    ctx.guild.categories = []
    return _CreateSubView(ctx, manager_message=None)


async def _click(view, label: str, interaction) -> None:
    btn = next(
        c
        for c in view.children
        if isinstance(c, discord.ui.Button) and c.label == label
    )
    btn._view = view
    await btn.callback(interaction)


def test_name_picker_is_multiselect_category_single():
    view = _build_view()
    assert _name_select(view).min_values == 0  # custom-only allowed
    # category stays single-select
    assert _category_select(view).max_values == 1


@pytest.mark.asyncio
async def test_preset_and_custom_names_compose_dedup():
    view = _build_view()
    interaction = MagicMock()
    interaction.response.edit_message = AsyncMock()
    await view._on_names_selected(interaction, ["general", "random"])
    # custom modal appends; "general" duplicate is dropped
    view.custom_names = ["general", "my-team"]
    assert view.all_names == ["general", "random", "my-team"]


@pytest.mark.asyncio
async def test_create_requires_at_least_one_name():
    view = _build_view()
    interaction = MagicMock()
    interaction.response.send_message = AsyncMock()
    await _click(view, "Create Channel", interaction)
    interaction.response.send_message.assert_awaited_once()
    assert "at least one" in interaction.response.send_message.await_args.args[0]


@pytest.mark.asyncio
async def test_create_makes_every_channel_under_one_category():
    view = _build_view()
    view.selected_presets = ["alpha", "beta"]
    view.chosen_cat = "Community"

    interaction = MagicMock()
    chans = {1: _made_channel("alpha"), 2: _made_channel("beta")}
    interaction.guild = MagicMock()
    interaction.guild.get_channel.side_effect = lambda cid: chans.get(cid)
    interaction.channel = MagicMock()

    result = _lifecycle_result(
        [StepResult(1, "alpha", True), StepResult(2, "beta", True)],
        SUCCESS,
    )
    svc = MagicMock()
    svc.create_channels = AsyncMock(return_value=result)
    embeds: list[discord.Embed] = []

    async def _restore(*, parent_message, channel, embed, view, interaction):  # noqa: ARG001
        embeds.append(embed)
        return MagicMock()

    with (
        patch("views.channels.create_panel.safe_defer", AsyncMock(return_value=True)),
        patch(
            "views.channels.create_panel.ChannelLifecycleService",
            return_value=svc,
        ),
        patch(
            "views.channels.create_panel.restore_parent_or_send_fresh",
            AsyncMock(side_effect=_restore),
        ),
        patch("views.channels.create_panel.asyncio.sleep", AsyncMock()),
    ):
        await _click(view, "Create Channel", interaction)

    # Creation routes through the audited lifecycle seam (P0-4 PR 2).
    assert svc.create_channels.await_args.args[1] == ["alpha", "beta"]
    assert svc.create_channels.await_args.kwargs["category_name"] == "Community"
    # First restore call carries the result embed (second is the manager panel).
    field_text = " ".join(f.value for f in embeds[0].fields)
    assert "#alpha" in field_text and "#beta" in field_text


@pytest.mark.asyncio
async def test_create_partitions_partial_failures():
    view = _build_view()
    view.selected_presets = ["ok", "denied", "boom"]

    interaction = MagicMock()
    interaction.followup.send = AsyncMock()
    chans = {1: _made_channel("ok")}
    interaction.guild = MagicMock()
    interaction.guild.get_channel.side_effect = lambda cid: chans.get(cid)
    interaction.channel = MagicMock()

    result = _lifecycle_result(
        [
            StepResult(1, "ok", True),
            StepResult(0, "denied", False, "missing permission"),
            StepResult(0, "boom", False, "Discord: boom"),
        ],
        PARTIAL,
    )
    svc = MagicMock()
    svc.create_channels = AsyncMock(return_value=result)
    embeds: list[discord.Embed] = []

    async def _restore(*, parent_message, channel, embed, view, interaction):  # noqa: ARG001
        embeds.append(embed)
        return MagicMock()

    with (
        patch("views.channels.create_panel.safe_defer", AsyncMock(return_value=True)),
        patch(
            "views.channels.create_panel.ChannelLifecycleService",
            return_value=svc,
        ),
        patch(
            "views.channels.create_panel.restore_parent_or_send_fresh",
            AsyncMock(side_effect=_restore),
        ),
        patch("views.channels.create_panel.asyncio.sleep", AsyncMock()),
    ):
        await _click(view, "Create Channel", interaction)

    fields = {f.name: f.value for f in embeds[0].fields}
    joined = " || ".join(f"{k}={v}" for k, v in fields.items())
    assert "#ok" in joined
    assert "denied" in joined  # permission-denied bucket
    assert "boom" in joined  # failed bucket


@pytest.mark.asyncio
async def test_custom_modal_appends_without_duplicates():
    from views.channels.create_panel import _CustomNameModal

    view = _build_view()
    view.custom_names = ["existing"]
    view.manager_message = None

    modal = _CustomNameModal(view)
    assert modal.channel_name.default == "existing"
    modal.channel_name = MagicMock()
    modal.channel_name.value = "existing\nMy Channel\nMY CHANNEL\ngame night"
    modal.category = MagicMock(value="Activities")
    interaction = MagicMock()

    with (
        patch("views.channels.create_panel.safe_defer", AsyncMock(return_value=True)),
        patch("views.channels.create_panel.restore_parent_or_send_fresh", AsyncMock()),
    ):
        await modal.on_submit(interaction)
    assert view.custom_names == ["existing", "my-channel", "game-night"]
    assert view.chosen_cat == "Activities"
    assert "no privacy lock" in view.build_embed().fields[1].value

    # normalised + appended
    assert "my-channel" in view.custom_names
    assert view.custom_names.count("existing") == 1


@pytest.mark.asyncio
async def test_batch_refuses_stale_category_then_skips_existing_and_blocks_replay():
    view = _build_view()
    view._categories = {"Staff": 55}
    view.chosen_cat = "Staff"
    view.custom_names = ["alpha", "beta"]
    i = MagicMock()
    i.response.send_message = AsyncMock()
    i.guild.categories = []
    i.guild.get_channel.return_value = _made_channel("beta")
    with patch("views.channels.create_panel.ChannelLifecycleService") as service:
        await _click(view, "Create Channel", i)
        service.assert_not_called()
        cat = MagicMock(id=55)
        cat.name = "Staff"
        i.guild.categories = [cat]
        existing = MagicMock(category_id=55)
        existing.name = "alpha"
        i.guild.text_channels = [existing]
        i.guild.channels = [cat, existing]
        i.user.guild_permissions = discord.Permissions.none()
        await _click(view, "Create Channel", i)
        service.assert_not_called()
        i.user.guild_permissions = discord.Permissions(administrator=True)
        create = AsyncMock(
            return_value=_lifecycle_result([StepResult(2, "beta", True)], SUCCESS)
        )
        service.return_value.create_channels = create
        with (
            patch(
                "views.channels.create_panel.safe_defer", AsyncMock(return_value=True)
            ),
            patch(
                "views.channels.create_panel.restore_parent_or_send_fresh", AsyncMock()
            ),
            patch("views.channels.create_panel.asyncio.sleep", AsyncMock()),
        ):
            await _click(view, "Create Channel", i)
            await _click(view, "Create Channel", i)
        create.assert_awaited_once()
        assert create.await_args.args[1] == ["beta"]
        assert create.await_args.kwargs["category_id"] == 55
        assert create.await_args.kwargs["category_name"] is None


@pytest.mark.asyncio
async def test_batch_rejects_long_name_before_mutating_preview():
    from views.channels.create_panel import _CustomNameModal

    view = _build_view()
    view.custom_names = ["preserved"]
    modal = _CustomNameModal(view)
    modal.channel_name = MagicMock(value="alpha\n" + "x" * 101)
    i = MagicMock()
    i.response.send_message = AsyncMock()
    await modal.on_submit(i)
    assert view.custom_names == ["preserved"]
    assert i.response.send_message.await_args.kwargs["ephemeral"]
