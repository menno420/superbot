"""Regressions from the review of the single setup wizard."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from views.setup import resume
from views.setup.sections import basics


@pytest.mark.asyncio
async def test_an_open_quick_setup_gets_a_working_button():
    message = MagicMock(edit=AsyncMock())
    channel = MagicMock(spec=discord.TextChannel)
    channel.fetch_message = AsyncMock(return_value=message)
    guild = MagicMock(id=1)
    guild.get_channel.return_value = channel
    session = SimpleNamespace(essential_message_id=5, setup_channel_id=6)
    with (
        patch("services.setup_session.resume_session", AsyncMock(return_value=session)),
        patch("services.setup_session.clear_essential_anchor", AsyncMock()) as clear,
    ):
        await resume.revive_quick_setup(guild)
    assert isinstance(message.edit.await_args.kwargs["view"], resume.WizardResumeView)
    clear.assert_awaited_once_with(1)


@pytest.mark.asyncio
async def test_staff_creation_is_only_prepared():
    interaction = MagicMock(guild_id=1)
    with (
        patch.object(basics, "_may_change", AsyncMock(return_value=True)),
        patch.object(basics, "_prepare", AsyncMock()) as prepare,
        patch(
            "services.role_lifecycle_service.RoleLifecycleService.apply", AsyncMock()
        ) as create,
    ):
        await basics._CreateStaff().callback(interaction)
    prepare.assert_awaited_once_with(
        interaction, "staff", [("moderation", "moderator_role", "new Staff role")]
    )
    create.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_starter_set_keeps_a_choice_that_is_only_prepared():
    row = SimpleNamespace(
        section_slug="xp",
        op=SimpleNamespace(kind="set_setting", subsystem="xp", setting_name="xp_min"),
    )
    with (
        patch("services.setup_draft.list_rows", AsyncMock(return_value=[row])),
        patch(
            "services.settings_resolution.resolve_setting",
            AsyncMock(return_value=None),
        ),
    ):
        assert ("xp", "xp_min") in await basics._chosen_settings(1)
