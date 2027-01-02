"""Regression cases for private setup and repeated checks."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
from discord.ui.view import ViewStore

from services.setup_advisor_review import CheckedChange, DraftReview
from views.setup import changes, final_review, picker, wizard_nav
from views.setup.sections import basics


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "saved,private,manage,show",
    [
        (None, False, False, False),
        (42, True, True, True),
        (43, True, True, False),
        (42, False, True, False),
        (42, True, False, False),
    ],
)
async def test_cleanup_only_in_verified_workspace(
    monkeypatch, saved, private, manage, show
):
    member = MagicMock(spec=discord.Member)
    channel = MagicMock(spec=discord.TextChannel, id=42)
    channel.permissions_for.return_value.manage_channels = manage
    session = SimpleNamespace(setup_channel_id=saved, setup_status="complete")
    monkeypatch.setattr(
        final_review.setup_session, "resume_session", AsyncMock(return_value=session)
    )
    monkeypatch.setattr(
        "services.setup_channel.workspace_is_private", lambda *_: private
    )
    view = await final_review._completion_controls(
        MagicMock(channel=channel), member.guild, member
    )
    assert bool(view.children) is show


@pytest.mark.asyncio
async def test_greeting_preparation_replaces_detail(monkeypatch):
    finish = AsyncMock(return_value=True)
    monkeypatch.setattr(picker, "finish_picker", finish)
    monkeypatch.setattr(basics.setup_draft, "append", AsyncMock())
    monkeypatch.setattr(basics.setup_session, "unmark_section_skipped", AsyncMock())
    follow = AsyncMock()
    monkeypatch.setattr(basics, "safe_followup", follow)
    i, view = MagicMock(), discord.ui.View()
    await basics._prepare(i, "welcome", [("welcome", "channel_id", "42")], picker=view)
    finish.assert_awaited_once_with(i, view)
    follow.assert_not_awaited()


def test_shared_permission_problem_explained_once():
    review = DraftReview(
        tuple(
            CheckedChange(title, "fails", "Needs Manage Channels")
            for title in ("Coins", "Staff")
        )
    )
    value = changes.checked_embed(review).fields[0].value
    assert "Coins" in value and "Staff" in value
    assert value.count("Needs Manage Channels") == 1


@pytest.mark.asyncio
async def test_same_step_remount_keeps_back():
    store = ViewStore(MagicMock())
    old, new = discord.ui.View(), discord.ui.View()
    for view in (old, new):
        view.add_item(wizard_nav._build_back_to_step_button(step_index=3))
        store.add_view(view, 42)
    old.stop()
    back = new.children[0]
    assert picker.step_for(new) == 3
    assert store._views[42][(back.type.value, back.custom_id)] is back
    new.stop()


@pytest.mark.asyncio
async def test_expired_picker_does_not_replace_the_live_screen(monkeypatch):
    parent = discord.ui.View()
    parent.add_item(wizard_nav._build_back_to_step_button(step_index=4))
    edit = AsyncMock()
    monkeypatch.setattr(picker, "safe_edit", edit)
    monkeypatch.setattr(picker, "safe_defer", AsyncMock(return_value=False))
    assert not await picker.show_picker(
        MagicMock(), parent=parent, view=discord.ui.View(), embed=discord.Embed()
    )
    edit.assert_not_awaited()
    assert not parent.is_finished()


def test_cleanup_levels_use_one_plain_description():
    from views.setup.sections import cleanup

    field = cleanup.build_cleanup_embed().fields[0].value
    for option in cleanup._level_options():
        assert option.description in field
        assert "=" not in option.description
        seconds = cleanup.LEVELS[option.value]["delete_after_seconds"]
        assert (f"{seconds} seconds" if seconds else "Keep all") in option.description


def test_long_destination_descriptions_never_end_mid_sentence():
    from views.setup.sections.channels import _channel_hint, _feature_name

    assert _feature_name("xp") == "XP"
    assert _feature_name("ai") == "AI"
    assert _channel_hint("Post level-ups here. " + "x" * 100) == "Post level-ups here."
    assert len(_channel_hint("x" * 110)) <= 100
