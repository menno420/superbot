"""XP and time rewards offered roles the bot can never give (2026-12-25)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from views.roles.time_roles_panel import TimeRolesPanel
from views.roles.xp_roles_panel import XpRolesPanel

PANELS = [XpRolesPanel, TimeRolesPanel]


def _role(rid: int, name: str, position: int, *, managed: bool = False):
    role = MagicMock(spec=discord.Role, id=rid, position=position, managed=managed)
    role.name = name
    role.is_default.return_value = name == "@everyone"
    return role


def _guild(manage_roles: bool = True):
    top = _role(50, "SuperBot", 5, managed=True)
    roles = [
        _role(1, "@everyone", 0),
        _role(2, "Server Booster", 1, managed=True),
        _role(3, "Regular", 2),
        top,
        _role(4, "Boss", 9),
    ]
    me = SimpleNamespace(
        top_role=top, guild_permissions=discord.Permissions(manage_roles=manage_roles)
    )
    guild = MagicMock(spec=discord.Guild, id=7, roles=roles, me=me)
    guild.get_role = {role.id: role for role in roles}.get
    return guild


async def _add(panel_cls, guild):
    panel = panel_cls(SimpleNamespace(guild=guild, author=MagicMock(id=1)))
    interaction = MagicMock(guild=guild)
    interaction.response.send_message = AsyncMock()
    await panel.add_btn.callback(interaction)
    return interaction.response.send_message.await_args


@pytest.mark.asyncio
@pytest.mark.parametrize("panel_cls", PANELS)
async def test_only_roles_the_bot_can_give_are_offered(panel_cls):
    sent = await _add(panel_cls, _guild())
    menu = next(c for c in sent.kwargs["view"].children if hasattr(c, "options"))
    assert [option.label for option in menu.options] == ["Regular"]
    assert "3 hidden" in sent.args[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("panel_cls", PANELS)
async def test_without_the_right_it_says_what_is_needed(panel_cls):
    sent = await _add(panel_cls, _guild(manage_roles=False))
    assert "Manage Roles" in sent.args[0]
    assert "view" not in sent.kwargs


@pytest.mark.asyncio
@pytest.mark.parametrize("panel_cls", PANELS)
async def test_a_saved_reward_the_bot_can_not_give_is_not_shown_as_working(panel_cls):
    rows = [
        {
            "role_name": name, "role_id": rid, "days_required": 3,
            "level_required": 5, "xp_auto_assign": True,
        }
        for rid, name in ((4, "Boss"), (3, "Regular"))
    ]
    with patch("utils.db.get_role_thresholds", new=AsyncMock(return_value=rows)):
        panel = panel_cls(SimpleNamespace(guild=_guild(), author=MagicMock(id=1)))
        text = (await panel.build_embed()).description
    boss = next(line for line in text.splitlines() if "Boss" in line)
    regular = next(line for line in text.splitlines() if "Regular" in line)
    assert boss.startswith("⚠️") and "can't give it" in boss and "✅" not in boss
    assert "can't give it" not in regular


@pytest.mark.asyncio
@pytest.mark.parametrize("panel_cls", PANELS)
async def test_unique_namesake_is_still_an_unlinked_reward(panel_cls):
    row = {
        "role_name": "Regular", "role_id": None, "days_required": 3,
        "level_required": 5, "xp_auto_assign": True,
    }
    with patch("utils.db.get_role_thresholds", new=AsyncMock(return_value=[row])):
        panel = panel_cls(SimpleNamespace(guild=_guild(), author=MagicMock(id=1)))
        embed = await panel.build_embed()
    assert "paused, no role ID" in embed.description
    assert "✅" not in embed.description
    guidance = embed.footer.text
    assert "Name only rules stay paused" in guidance
    assert "Time Roles" in guidance
    assert "Adding a role does not link an existing rule" in guidance
    assert "remove" not in guidance.lower()
