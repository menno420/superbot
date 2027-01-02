"""Regressions from the January 2 setup walkthrough."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from services import setup_choices, setup_operations
from services.setup_change_text import describe_all
from views.setup.sections import basics


@pytest.mark.asyncio
@pytest.mark.parametrize("admin", [False, True])
async def test_unconfigured_command_channels(monkeypatch, admin):
    guild = SimpleNamespace(
        id=12,
        me=SimpleNamespace(guild_permissions=SimpleNamespace(administrator=admin)),
    )
    monkeypatch.setattr(
        "services.command_access_service.get_policy_snapshot",
        AsyncMock(
            return_value=SimpleNamespace(mode=None, allowed_channels=frozenset())
        ),
    )
    embed = await basics._command_embed(guild)
    assert "Anywhere" in embed.fields[0].value


def choice(key, raw):
    return setup_operations.SetupOperation(
        kind="set_setting", subsystem=key[0], setting_name=key[1], value=raw
    )


@pytest.fixture
def owner(monkeypatch):
    guild = MagicMock(id=42, owner_id=99, roles=[], text_channels=[])
    member = MagicMock(spec=discord.Member, id=99, guild=guild)
    monkeypatch.setattr(
        "services.setup_session.resume_session", AsyncMock(return_value=None)
    )
    monkeypatch.setattr("services.setup_access.can_apply_setup", lambda *_: True)
    monkeypatch.setattr(
        "services.command_access_service.get_policy_snapshot",
        AsyncMock(return_value=SimpleNamespace(mode=None, allowed_channels=set())),
    )
    return member


@pytest.mark.asyncio
async def test_command_choice_requires_apply_and_live_access(owner, monkeypatch):
    save = AsyncMock()
    monkeypatch.setattr("services.command_access_service.set_policy", save)
    append = AsyncMock()
    monkeypatch.setattr("services.setup_draft.append", append)
    monkeypatch.setattr("services.setup_session.unmark_section_skipped", AsyncMock())
    monkeypatch.setattr(basics, "safe_followup", AsyncMock())
    owner.guild.get_channel.return_value = MagicMock(spec=discord.TextChannel)
    await basics._save_commands(
        MagicMock(user=owner, guild_id=42), "selected_channels", [55]
    )
    op = append.await_args.args[0]
    same = choice(setup_choices.COMMAND, '["all_channels", []]')
    unchanged, changed = await describe_all([same, op], guild=owner.guild)
    assert not unchanged.changes
    assert changed.changes
    assert "<#55>" in changed.after
    assert "Anywhere" in changed.now
    save.assert_not_awaited()
    result = await setup_operations.apply_operations(
        [op], guild=owner.guild, actor=owner
    )
    assert result.applied
    save.assert_awaited_once()
    assert save.await_args.kwargs["channel_ids"] == [55]
    owner.guild.get_channel.return_value = None
    assert (
        await setup_operations.apply_operations([op], guild=owner.guild, actor=owner)
    ).failed
    owner.guild.get_channel.return_value = MagicMock(spec=discord.TextChannel)
    monkeypatch.setattr("services.setup_access.can_apply_setup", lambda *_: False)
    assert (
        await setup_operations.apply_operations([op], guild=owner.guild, actor=owner)
    ).failed
    save.assert_awaited_once()


@pytest.mark.asyncio
async def test_ticket_log_never_created_before_apply(owner, monkeypatch):
    from views.tickets.config_panel import open_ticket_config_panel

    create = AsyncMock(return_value=SimpleNamespace(success=True, channel_id=86))
    update = AsyncMock(return_value=SimpleNamespace(success=True))
    monkeypatch.setattr(
        "services.ticket_service.get_config", AsyncMock(return_value=None)
    )
    monkeypatch.setattr("services.ticket_service.setup_issue", lambda *_: "")
    monkeypatch.setattr("services.ticket_mutation.create_log_channel", create)
    monkeypatch.setattr("services.ticket_mutation.update_config", update)
    monkeypatch.setattr(
        "services.setup_capabilities.assess", lambda *_: SimpleNamespace(available=True)
    )
    monkeypatch.setattr(
        "core.runtime.permission_checks.member_has_perms_or_owner",
        lambda *_a, **_k: True,
    )
    monkeypatch.setattr(basics, "_may_change", AsyncMock(return_value=True))
    prepare = AsyncMock()
    monkeypatch.setattr(basics, "_prepare", prepare)
    _, panel = await open_ticket_config_panel(owner, guild=owner.guild, wizard=True)
    panel.staff_role_id = 123
    click = MagicMock(user=owner, guild=owner.guild)
    click.response.edit_message = AsyncMock()
    await panel.autocreate_log.callback(click)
    await panel.enable.callback(click)
    raw = prepare.await_args.args[2][0][2]
    op = choice(setup_choices.TICKET, raw)
    (text,) = await describe_all([op], guild=owner.guild)
    assert "private" in text.after
    assert text.creates
    create.assert_not_awaited()
    update.assert_not_awaited()
    owner.guild.text_channels = [SimpleNamespace(name="ticket-transcripts")]
    assert (
        await setup_operations.apply_operations([op], guild=owner.guild, actor=owner)
    ).failed
    create.assert_not_awaited()
    owner.guild.text_channels = []
    assert (
        await setup_operations.apply_operations([op], guild=owner.guild, actor=owner)
    ).applied
    create.assert_awaited_once_with(owner.guild, 99, staff_role_id=123, bind=False)
    assert update.await_args.kwargs["log_channel_id"] == 86


@pytest.mark.asyncio
async def test_existing_staff_blocks_duplicate_creation(owner, monkeypatch):
    monkeypatch.setattr(
        "services.settings_resolution.resolve_setting", AsyncMock(return_value=None)
    )
    create = AsyncMock()
    monkeypatch.setattr(
        "services.role_lifecycle_service.RoleLifecycleService.apply", create
    )
    owner.guild.roles = [SimpleNamespace(name="STAFF")]
    op = choice(setup_choices.STAFF, setup_choices.NEW_STAFF)
    (text,) = await describe_all([op], guild=owner.guild)
    assert "already exists" in text.blocked
    assert (
        await setup_operations.apply_operations([op], guild=owner.guild, actor=owner)
    ).failed
    create.assert_not_awaited()


@pytest.mark.asyncio
async def test_one_by_one_skips_saved_choices_both_ways(owner):
    from services.setup_change_text import ChangeText
    from views.setup.final_review import OneByOneView

    rows = [SimpleNamespace(id=i) for i in range(5)]
    texts = [
        ChangeText(
            group="Server", title=str(i), now="Off", after="On", changes=i in (1, 3)
        )
        for i in range(5)
    ]
    view = OneByOneView(owner, rows=rows, texts=texts)
    assert view.at == 1
    click = MagicMock()
    click.response.edit_message = AsyncMock()
    await view._next.callback(click)
    second = click.response.edit_message.await_args.kwargs["view"]
    assert second.at == 3
    assert second._next.disabled
    await second._previous.callback(click)
    assert click.response.edit_message.await_args.kwargs["view"].at == 1


@pytest.mark.asyncio
async def test_staff_is_created_then_bound_on_apply(owner, monkeypatch):
    create = AsyncMock(
        return_value=SimpleNamespace(applied=[SimpleNamespace(target_id=45)])
    )
    save = AsyncMock(return_value=SimpleNamespace(mutation_id=100))
    monkeypatch.setattr(
        "services.role_lifecycle_service.RoleLifecycleService.apply", create
    )
    monkeypatch.setattr(
        "services.settings_mutation.SettingsMutationPipeline.set_value", save
    )
    monkeypatch.setattr("services.settings_mutation.save_warning", lambda *_: "")
    monkeypatch.setattr(
        "services.settings_resolution.resolve_setting", AsyncMock(return_value=None)
    )
    monkeypatch.setattr(
        "services.setup_capabilities.assess", lambda *_: SimpleNamespace(available=True)
    )
    op = choice(setup_choices.STAFF, setup_choices.NEW_STAFF)
    (text,) = await describe_all([op], guild=owner.guild)
    assert text.creates
    assert not text.blocked
    create.assert_not_awaited()
    save.assert_not_awaited()
    assert (
        await setup_operations.apply_operations([op], guild=owner.guild, actor=owner)
    ).applied
    create.assert_awaited_once()
    assert save.await_args.args[3] == "45"
