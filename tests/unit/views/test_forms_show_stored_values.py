"""Settings forms open on what the server has (2026-12-22).

Each of these forms saves every field, and an empty one clears or resets it. They
opened blank, so changing one value threw the others away.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, PropertyMock, patch

import discord
import pytest

GUILD = SimpleNamespace(id=1)


def _interaction():
    interaction = MagicMock()
    interaction.guild = GUILD
    interaction.response.send_modal = AsyncMock()
    return interaction


def _defaults(interaction) -> list[str | None]:
    form = interaction.response.send_modal.await_args.args[0]
    return [item.default for item in form.children]


async def _pick(select: discord.ui.Item, picked) -> list[str | None]:
    interaction = _interaction()
    with patch.object(type(select), "values", new_callable=PropertyMock) as values:
        values.return_value = [picked]
        await select.callback(interaction)
    return _defaults(interaction)


@pytest.mark.parametrize("scope", ["channel", "category"])
async def test_ai_channel_and_category_rules(scope):
    from views.ai.policy import category_view, channel_view

    select = {
        "channel": channel_view._ChannelPickSelect,
        "category": category_view._CategoryPickSelect,
    }[scope]()
    picked = SimpleNamespace(id=5, name="general")
    row = {"mode": "mention_only", "min_level": 0, "cooldown_seconds": 45}
    with (
        patch("core.runtime.guild_resources.resolve_channel", return_value=picked),
        patch(f"utils.db.ai.get_{scope}_policy", AsyncMock(return_value=row)) as read,
    ):
        assert await _pick(select, picked) == ["mention_only", "0", "45"]
        read.assert_awaited_once_with(1, 5)
        read.return_value = None  # nothing stored yet
        assert await _pick(select, picked) == [None, None, None]


async def test_ai_role_rule():
    from views.ai.policy.role_view import _RolePickSelect

    picked = SimpleNamespace(id=5, name="Staff")
    rows = [
        {"role_id": 4, "decision": "deny", "min_level_override": 9, "bypass_cooldown": False},
        {"role_id": 5, "decision": "allow", "min_level_override": 2, "bypass_cooldown": True},
    ]
    with (
        patch("core.runtime.guild_resources.resolve_role", return_value=picked),
        patch("utils.db.ai.list_role_policies", AsyncMock(return_value=rows)),
    ):
        assert await _pick(_RolePickSelect(), picked) == ["allow", "2", "yes"]


async def test_xp_configuration():
    from views.xp import config_panel

    view = config_panel.XpConfigView(SimpleNamespace(author=SimpleNamespace(id=9), guild=GUILD))
    announce = SimpleNamespace(value="77")
    with (
        patch.object(config_panel, "_guild_xp_settings", AsyncMock(return_value=(5, 9, 90))),
        patch.object(
            config_panel, "get_xp_announce_channel", AsyncMock(return_value=announce)
        ),
    ):
        for button, shown in (
            (view.btn_xp_range, ["5", "9"]),
            (view.btn_cooldown, ["90"]),
            (view.btn_channel, ["77"]),
        ):
            interaction = _interaction()
            await button.callback(interaction)
            assert _defaults(interaction) == shown


@pytest.mark.parametrize(
    ("row", "days", "level"),
    [
        (
            {"days_required": 30, "level_required": 25, "xp_auto_assign": False},
            ["30"],
            ["25", "no"],  # a paused reward stays paused
        ),
        # A level-only reward shares the table and stores 0 days.
        (
            {"days_required": 0, "level_required": 25, "xp_auto_assign": True},
            [None],
            ["25", "yes"],
        ),
        ({}, [None], [None, None]),
    ],
)
def test_role_reward_forms(row, days, level):
    from views.roles.time_roles_panel import TimeDaysModal
    from views.roles.xp_roles_panel import XpLevelModal

    role = SimpleNamespace(id=5, name="Regular")
    assert [i.default for i in TimeDaysModal(MagicMock(), role, row).children] == days
    assert [i.default for i in XpLevelModal(MagicMock(), role, row).children] == level


async def test_a_role_rule_is_found_by_id_then_by_name():
    from services import role_automation

    rows = [
        {"role_id": 6, "role_name": "Regular", "days_required": 1},
        {"role_id": 5, "role_name": "Old name", "days_required": 2},
        {"role_id": None, "role_name": "Legacy", "days_required": 3},
    ]
    with patch("utils.db.roles.get_role_thresholds", AsyncMock(return_value=rows)):
        for role_id, name, days in ((5, "Regular", 2), (8, "Legacy", 3), (9, "New", None)):
            role = SimpleNamespace(id=role_id, name=name)
            found = await role_automation.stored_threshold(1, role)
            assert found.get("days_required") == days


async def test_help_name_and_description():
    from views.help import editor

    view = editor.HelpEntityEditorView(SimpleNamespace(id=9), 1, "subsystem", "xp")
    row = SimpleNamespace(display_name="Levels", description="Chat and climb")
    overlay = SimpleNamespace(get=lambda *_key: row)
    with patch.object(editor, "get_guild_help_overlay", AsyncMock(return_value=overlay)):
        for button, shown in (
            (view.rename_btn, "Levels"),
            (view.redescribe_btn, "Chat and climb"),
        ):
            interaction = _interaction()
            await button.callback(interaction)
            assert _defaults(interaction) == [shown]
