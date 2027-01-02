"""Wizard pickers must stay on the original message and retire old controls."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from views.setup import final_review, picker, wizard_nav
from views.setup.sections import channels, cleanup, cog_routing

pytestmark = pytest.mark.asyncio


def anchor():
    parent = discord.ui.View()
    parent.add_item(wizard_nav._build_back_to_step_button(step_index=6))
    return parent


@pytest.mark.parametrize("section", [cleanup, cog_routing])
@pytest.mark.parametrize("scope", ["category", "channel", "guild"])
async def test_nested_picker_preserves_step(monkeypatch, section, scope):
    edit = AsyncMock(return_value=True)
    monkeypatch.setattr(picker, "safe_edit", edit)
    i = MagicMock()
    parent = anchor()
    select = section._ScopeSelect()
    parent.add_item(select)
    select._values = [scope]
    await select.callback(i)
    child = edit.await_args.kwargs["view"]
    assert parent.is_finished()
    assert picker.step_for(child) == 6
    if scope != "guild":
        item = child.children[0]
        fake = SimpleNamespace(
            view=child, values=[SimpleNamespace(id=1, name="private")]
        )
        await type(item).callback(fake, i)
        assert child.is_finished()
        assert picker.step_for(edit.await_args.kwargs["view"]) == 6
        assert "private" not in edit.await_args.kwargs["embed"].title
    i.response.send_message.assert_not_called()


async def test_xp_picker_replaces_wizard_and_ignores_stale_click(monkeypatch):
    edit = AsyncMock(return_value=True)
    monkeypatch.setattr(picker, "safe_edit", edit)
    parent = anchor()
    i = MagicMock()
    channels._attach_binding_select(
        parent, [("xp", SimpleNamespace(name="level_up_channel", hint=""))], None
    )
    select = next(c for c in parent.children if isinstance(c, discord.ui.Select))
    select._values = [select.options[0].value]
    await select.callback(i)
    child = edit.await_args.kwargs["view"]
    assert picker.step_for(child) == 6
    assert "channel for channel" not in child.children[0].placeholder.lower()
    await select.callback(i)
    edit.assert_awaited_once()
    i.response.send_message.assert_not_called()


async def test_failed_edit_preserves_navigation(monkeypatch):
    parent = anchor()
    monkeypatch.setattr(picker, "safe_edit", AsyncMock(return_value=False))
    error = AsyncMock()
    monkeypatch.setattr(picker, "safe_followup", error)
    assert not await picker.show_picker(
        MagicMock(), parent=parent, view=discord.ui.View(), embed=discord.Embed()
    )
    assert not parent.is_finished()
    assert error.await_args.kwargs["ephemeral"]


@pytest.mark.parametrize("private", [True, False])
async def test_check_result_never_posts_diagnostics_publicly(monkeypatch, private):
    i = MagicMock()
    i.message.flags.ephemeral = private
    view = final_review.FinalReviewView(i.user)
    edit, follow = AsyncMock(return_value=True), AsyncMock()
    monkeypatch.setattr(final_review, "safe_edit", edit)
    monkeypatch.setattr(final_review, "safe_followup", follow)
    monkeypatch.setattr(final_review, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(
        final_review.setup_draft, "list_rows", AsyncMock(return_value=[])
    )
    monkeypatch.setattr("services.setup_advisor_review.review_draft", AsyncMock())
    monkeypatch.setattr(
        "views.setup.changes.checked_embed", MagicMock(return_value=discord.Embed())
    )
    await view._check_draft.callback(i)
    if private:
        assert edit.await_args.kwargs["view"].children[0].label == "Check changes"
        follow.assert_not_awaited()
    else:
        edit.assert_not_awaited()
        assert follow.await_args.kwargs["ephemeral"]


@pytest.mark.parametrize(
    "status,allowed",
    [
        ("complete", True),
        ("dismissed", True),
        ("in_progress", False),
        ("in_progress", True),
    ],
)
async def test_picker_rechecks_session_and_delegation(monkeypatch, status, allowed):
    i = MagicMock()
    i.user = MagicMock(spec=discord.Member, guild=i.guild)
    monkeypatch.setattr(
        picker.setup_session,
        "resume_session",
        AsyncMock(return_value=SimpleNamespace(setup_status=status)),
    )
    monkeypatch.setattr(
        picker.setup_access, "can_apply_setup", MagicMock(return_value=allowed)
    )
    monkeypatch.setattr(picker, "safe_followup", AsyncMock())
    parent = anchor()
    assert await picker.can_stage(i, parent) == (allowed and status == "in_progress")
    parent.stop()
    assert not await picker.can_stage(i, parent)


async def test_back_retires_nested_picker_only_on_success(monkeypatch):
    parent = anchor()
    i = MagicMock()
    i.user = MagicMock(spec=discord.Member)
    monkeypatch.setattr(
        wizard_nav, "render_wizard_step", AsyncMock(side_effect=[False, True])
    )
    monkeypatch.setattr(wizard_nav, "safe_followup", AsyncMock())
    await parent.children[0].callback(i)
    assert not parent.is_finished()
    await parent.children[0].callback(i)
    assert parent.is_finished()


async def test_manual_channel_choice_belongs_to_skip_and_clears_old_skip(monkeypatch):
    append = AsyncMock()
    unskip = AsyncMock()
    monkeypatch.setattr(channels.setup_draft, "append", append)
    monkeypatch.setattr(channels.setup_session, "mark_in_progress", AsyncMock())
    monkeypatch.setattr(channels.setup_session, "unmark_section_skipped", unskip)
    monkeypatch.setattr(channels, "finish_picker", AsyncMock(return_value=True))
    i = MagicMock()
    await channels._stage_channel_binding(
        i,
        subsystem="xp",
        binding_name="level_up_channel",
        target_id=12,
        target_name="#ranks",
        scan_match_id=None,
    )
    assert append.await_args.kwargs["section_slug"] == channels.SLUG
    assert append.await_args.kwargs["staging_kind"] == "manual"
    unskip.assert_awaited_once_with(i.guild.id, channels.SLUG)


async def test_real_discord_dispatch_keeps_nested_back_after_retiring_parent(
    monkeypatch,
):
    from discord.ui.view import ViewStore

    store = ViewStore(MagicMock())
    original = anchor()
    store.add_view(original, 42)

    async def edit(interaction, *, embed, view):
        store.add_view(view, 42)
        return True

    monkeypatch.setattr(picker, "safe_edit", edit)
    for _ in range(3):
        child = discord.ui.View()
        assert await picker.show_picker(
            MagicMock(), parent=original, view=child, embed=discord.Embed()
        )
        back = child.children[0]
        assert store._views[42][(back.type.value, back.custom_id)] is back
        assert picker.step_for(child) == 6
        original = child
    original.stop()


@pytest.mark.parametrize("acknowledged", [False, True])
async def test_channel_pick_acknowledges_before_reads_and_reports_failure_privately(
    monkeypatch, acknowledged
):
    i = MagicMock()
    i.user = MagicMock(spec=discord.Member, guild=i.guild)
    chosen = MagicMock(spec=discord.TextChannel)
    chosen.id, chosen.name = 12, "ranks"
    i.guild.get_channel.return_value = chosen
    select = channels._ChannelPickSelect(
        subsystem="xp", binding_name="level_up_channel", scan_match_id=None
    )
    select._values = [chosen]
    parent = anchor()
    parent.add_item(select)
    defer = AsyncMock(return_value=acknowledged)
    monkeypatch.setattr(channels, "safe_defer", defer)

    async def check_access(interaction, view):
        defer.assert_awaited_once_with(interaction)
        assert view is parent
        return True

    gate = AsyncMock(side_effect=check_access)
    monkeypatch.setattr(channels, "can_stage", gate)
    append = AsyncMock(side_effect=RuntimeError("unavailable"))
    monkeypatch.setattr(channels.setup_draft, "append", append)
    followup = AsyncMock()
    monkeypatch.setattr(channels, "safe_followup", followup)
    await select.callback(i)
    defer.assert_awaited_once_with(i)
    i.response.send_message.assert_not_called()
    if acknowledged:
        gate.assert_awaited_once()
        append.assert_awaited_once()
        followup.assert_awaited_once()
        assert followup.await_args.kwargs["ephemeral"]
        assert not parent.is_finished()
    else:
        i.guild.get_channel.assert_not_called()
        gate.assert_not_awaited()
        append.assert_not_awaited()
        followup.assert_not_awaited()
