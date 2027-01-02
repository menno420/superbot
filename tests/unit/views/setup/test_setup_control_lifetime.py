"""Exercise dispatch, not just the callback after discord.py has checked it."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
from discord.ui.view import ViewStore

from views.setup import controls

pytestmark = pytest.mark.asyncio


def _member(guild=10, user=11):
    member = MagicMock(spec=discord.Member, id=user)
    member.guild.id = guild
    return member


def _screen(member):
    view = discord.ui.View()
    apply = discord.ui.Button(label="Apply", custom_id="setup_final_review:apply")
    apply.callback = AsyncMock()
    view.add_item(apply)
    controls.track(view, member)
    return view, apply


async def test_old_apply_cannot_dispatch_to_the_replacement_on_the_same_message():
    member = _member()
    old, stale = _screen(member)
    store = ViewStore(MagicMock())
    store.add_view(old, 42)
    controls.retire(member.guild.id)
    fresh, current = _screen(member)
    store.add_view(fresh, 42)
    interaction = MagicMock(user=member)
    interaction.message.id = 42
    interaction.response.send_message = AsyncMock()
    store.dispatch_view(stale.type.value, stale.custom_id, interaction)
    await asyncio.sleep(0)
    stale.callback.assert_not_awaited()
    current.callback.assert_not_awaited()
    assert interaction.response.send_message.await_args.kwargs["ephemeral"]
    old.stop()
    store.dispatch_view(current.type.value, current.custom_id, interaction)
    await asyncio.sleep(0)
    current.callback.assert_awaited_once()
    fresh.stop()


async def test_reopening_retires_nested_controls_only_for_this_owner_and_guild():
    first, _ = _screen(_member())
    delegate, _ = _screen(_member(user=12))
    other, _ = _screen(_member(guild=13))
    picker = discord.ui.View()
    modal = discord.ui.Modal(title="Time tier")
    controls.inherit(first, picker)
    controls.inherit(picker, modal)
    controls.retire(10, 11)
    late = discord.ui.View()
    controls.inherit(first, late)
    interaction = MagicMock()
    interaction.response.send_message = AsyncMock()
    for control in (first, picker, modal, late):
        assert not await control.interaction_check(interaction)
    assert await delegate.interaction_check(interaction)
    assert await other.interaction_check(interaction)
    controls.retire(10)
    assert not await delegate.interaction_check(interaction)
    assert await other.interaction_check(interaction)


@pytest.mark.parametrize("count,failed", [(0, False), (1, False), (1, True)])
async def test_only_successful_reset_retires_review(monkeypatch, count, failed):
    from cogs.setup_cog import SetupCog
    from services import setup_access, setup_draft, setup_session
    from views.setup.final_review import FinalReviewView

    member = _member()
    interaction = MagicMock(user=member, guild=member.guild)
    interaction.response.send_message = AsyncMock()
    view = FinalReviewView(member, on_back=AsyncMock())
    cog = SetupCog(MagicMock())
    monkeypatch.setattr(setup_session, "resume_session", AsyncMock())
    monkeypatch.setattr(setup_access, "can_apply_setup", lambda *_: True)
    monkeypatch.setattr(setup_draft, "count", AsyncMock(return_value=count))
    clear = AsyncMock(side_effect=RuntimeError() if failed else None)
    monkeypatch.setattr(setup_draft, "clear", clear)
    await cog.setup_reset_slash.callback(cog, interaction)
    assert await view.interaction_check(interaction) is failed
    assert clear.await_count == count
