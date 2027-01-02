"""The everyday wizard steps prepare real settings and respect authority."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from services.setup_starters import SERVER_TYPES, XP_NAMES, starter_changes
from views.setup.sections import basics


def _interaction(*, owner: bool = True):
    member = MagicMock(spec=discord.Member)
    member.id = 99 if owner else 7
    member.guild = SimpleNamespace(id=1, owner_id=99)
    member.guild_permissions = SimpleNamespace(administrator=False)
    interaction = MagicMock(user=member, guild_id=1)
    interaction.response.defer = AsyncMock()
    interaction.response.is_done = MagicMock(return_value=True)
    interaction.followup.send = AsyncMock()
    return interaction


def _all_settings() -> set[tuple[str, str]]:
    from services import setup_starters

    names = {(s, n) for p in setup_starters.SERVER_TYPES for s, n, _ in p.settings}
    names |= {("automod", key) for key, _ in setup_starters.SPAM_FILTERS}
    names |= {("xp", name) for name in XP_NAMES}
    names |= {("welcome", n) for n in ("channel", "entry_role", "join_enabled", "enabled")}
    names.add(("moderation", "moderator_role"))
    names |= {("logging", n) for n, _ in setup_starters.LOG_ACTIVITY}
    names.add(("logging", "enabled"))
    return names


@pytest.mark.parametrize(("subsystem", "name"), sorted(_all_settings()))
def test_every_prepared_change_is_a_declared_setting(subsystem, name):
    import importlib

    from core.runtime.subsystem_schema import get_schema

    for module in ("automod", "logging", "moderation", "welcome", "xp"):
        cog = importlib.import_module(f"cogs.{module}.schemas")
        register = getattr(cog, "register_schemas", None)
        if get_schema(module) is None and register is not None:
            register()
    schema = get_schema(subsystem)
    assert schema is not None
    assert name in {spec.name for spec in schema.settings}


def test_a_starter_set_leaves_own_choices_alone():
    preset = next(p for p in SERVER_TYPES if p.key == "gaming")
    chosen = {("automod", "spam_enabled"), ("xp", "xp_min")}
    changes = starter_changes(preset, chosen)
    assert ("automod", "spam_enabled", True) not in changes
    assert not [row for row in changes if row[0] == "xp"]
    assert ("automod", "enabled", True) in changes


@pytest.mark.asyncio
async def test_a_member_without_authority_prepares_nothing():
    interaction = _interaction(owner=False)
    with (
        patch("services.setup_session.resume_session", AsyncMock(return_value=None)),
        patch("services.setup_draft.append", new_callable=AsyncMock) as append,
    ):
        select = basics._XpSelect()
        select._values = ["active"]
        await select.callback(interaction)
    append.assert_not_awaited()
    assert "owner" in str(interaction.followup.send.await_args)


@pytest.mark.asyncio
async def test_xp_speed_is_prepared_not_applied():
    interaction = _interaction()
    with (
        patch("services.setup_session.resume_session", AsyncMock(return_value=None)),
        patch("services.setup_session.unmark_section_skipped", AsyncMock()),
        patch("services.setup_draft.append", new_callable=AsyncMock) as append,
    ):
        select = basics._XpSelect()
        select._values = ["active"]
        await select.callback(interaction)
    ops = [call.args[0] for call in append.await_args_list]
    assert [(op.kind, op.setting_name, op.value) for op in ops] == [
        ("set_setting", "xp_min", 20),
        ("set_setting", "xp_max", 40),
        ("set_setting", "xp_cooldown", 30),
    ]
    assert {call.kwargs["section_slug"] for call in append.await_args_list} == {"xp"}


def test_the_wizard_has_the_tool_buttons():
    import views.setup.sections  # noqa: F401
    from services.setup_sections import REGISTRY
    from views.setup.wizard import LinearWizardView

    member = _interaction().user
    for depth in ("quick", "standard", "advanced"):
        sections = REGISTRY.for_depth(depth)
        view = LinearWizardView(member, session=None, sections=sections, step_index=0)
        labels = {getattr(item, "label", None) for item in view.children}
        assert {"Check my setup", "More to set up", "Check permissions"} <= labels
        assert {"welcome", "spam", "staff", "server_type"} <= {s.slug for s in sections}
