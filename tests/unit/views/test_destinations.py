"""``views.settings.destinations``: one opener for every way of getting to a panel."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from views.settings import destinations as d
from views.settings import domain_openers


def _interaction(admin: bool = True) -> MagicMock:
    i = MagicMock()
    i.user = SimpleNamespace(
        id=5, guild_permissions=discord.Permissions(administrator=admin)
    )
    i.guild = SimpleNamespace(id=1)
    return i


def test_every_named_setup_panel_has_an_opener():
    for name, opener in d._CONFIG_OPENERS.items():
        assert callable(getattr(domain_openers, opener)), name


@pytest.mark.asyncio
@pytest.mark.parametrize("dest", ["settings:karma", "config:help_desk"])
async def test_admin_panels_read_the_permission_at_the_click(dest):
    """Someone who lost admin since the list was drawn is refused."""
    with pytest.raises(d.DestinationError, match="admins"):
        await d.open_destination(_interaction(admin=False), dest)


@pytest.mark.asyncio
async def test_preferences_land_on_the_clickers_private_home():
    from services.my_superbot import Home
    from views.profile import MyHomeView

    i = _interaction(admin=False)
    i.user = MagicMock(spec=discord.Member, id=5, display_name="Ada", guild=i.guild)
    with (
        patch("services.my_superbot.gather", AsyncMock(return_value=Home())) as read,
        patch("views.profile.home.catalog", AsyncMock(return_value={})),
    ):
        _, view = await d.open_destination(i, "member:preferences")
    read.assert_awaited_once_with(i.user, {})
    assert isinstance(view, MyHomeView)
    labels = {getattr(child, "label", None) for child in view.children}
    assert {"Privacy & Data", "Customize", "My menu"} <= labels
    i.guild = None
    with pytest.raises(d.DestinationError):
        await d.open_destination(i, "member:preferences")


@pytest.mark.asyncio
async def test_member_panel_opens_without_admin(monkeypatch):
    monkeypatch.setattr(
        "services.governance_service.resolve_visibility",
        AsyncMock(return_value=SimpleNamespace(visible_subsystems={"xp"})),
    )
    page = (discord.Embed(), discord.ui.View())
    cog = SimpleNamespace(build_help_menu_view=AsyncMock(return_value=page))
    with patch(
        "views.settings.subsystem_view._resolve_cog_for_subsystem", return_value=cog
    ):
        assert await d.open_destination(_interaction(admin=False), "panel:xp") is page


@pytest.mark.asyncio
@pytest.mark.parametrize("dest", ["panel:gone", "nonsense", "config:nope", ""])
async def test_a_panel_that_is_gone_is_said_plainly(dest):
    with (
        patch(
            "views.settings.subsystem_view._resolve_cog_for_subsystem",
            return_value=None,
        ),
        pytest.raises(d.DestinationError) as caught,
    ):
        await d.open_destination(_interaction(), dest)
    assert "Error" not in str(caught.value) and str(caught.value).endswith(".")


@pytest.mark.asyncio
async def test_a_member_choice_opens_for_anyone():
    from cogs.help.schemas import HELP_LOOK
    from core.runtime import participation_schema
    from core.runtime.participation_schema import ParticipationSchema

    schema = ParticipationSchema(subsystem="help", preference_specs=(HELP_LOOK,))
    i = MagicMock(user=MagicMock(id=5), guild_id=1)
    with patch.object(participation_schema, "get_schema", return_value=schema):
        embed, _ = await d.open_destination(i, "member:help.home_look")
        assert "How Help looks for me" in embed.title
        with pytest.raises(d.DestinationError):
            await d.open_destination(i, "member:help.gone")
