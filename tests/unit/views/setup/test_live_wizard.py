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
        "services.settings_resolution.resolve_setting",
        AsyncMock(return_value=SimpleNamespace(valid=True, value="")),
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
    owner.guild.get_role = lambda rid: SimpleNamespace(id=rid, guild=owner.guild)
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
        "services.settings_resolution.resolve_setting",
        AsyncMock(return_value=SimpleNamespace(valid=True, value="")),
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


def _row(slug, op):
    from services.setup_draft import DraftOperationRow

    return DraftOperationRow(1, 1, slug, "manual", None, None, "Test", op)


@pytest.mark.asyncio
async def test_ticket_and_final_step_count_only_real_changes(owner, monkeypatch):
    from views.setup import wizard

    sections = wizard._resolve_sections(None)
    ticket = next(s for s in sections if s.slug == "ticket")
    final = next(s for s in sections if s.slug == "final_review")
    monkeypatch.setattr("services.ticket_service.setup_issue", lambda *_: "")
    monkeypatch.setattr(
        "services.ticket_service.get_config",
        AsyncMock(
            return_value=SimpleNamespace(
                enabled=True, staff_role_id=12, log_channel_id=13
            )
        ),
    )
    saved = _row("ticket", choice(setup_choices.TICKET, "[12,13,false]"))
    changed = _row(
        "command_access",
        choice(setup_choices.COMMAND, '["disabled_except_bootstrap",[]]'),
    )
    rows = [saved, changed]
    snapshot = AsyncMock(
        return_value=SimpleNamespace(mode=None, allowed_channels=set())
    )
    monkeypatch.setattr("services.command_access_service.get_policy_snapshot", snapshot)
    step = await wizard._current_step_embed(
        owner.guild,
        session=None,
        section=ticket,
        step_index=0,
        total_steps=2,
        draft_rows=rows,
    )
    assert step.fields[0].name == "Already saved"
    assert "Nothing to apply" in step.fields[0].value
    snapshot.assert_not_awaited()
    review = await wizard._current_step_embed(
        owner.guild,
        session=None,
        section=final,
        step_index=1,
        total_steps=2,
        draft_rows=rows,
    )
    assert "1 change to check" in review.fields[0].value
    assert "1 already saved" in review.fields[0].value
    assert rows == [saved, changed]
    view = wizard.LinearWizardView(
        owner, session=None, sections=[ticket, final], step_index=1
    )
    jump = next(item for item in view.children if isinstance(item, discord.ui.Select))
    assert not any(option.default for option in jump.options)
    assert [option.value for option in jump.options] == ["0", "1"]
    assert sum(getattr(c, "label", None) == "Check changes" for c in view.children) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("failed_read", ["draft", "compare"])
async def test_step_read_failure_never_claims_empty_or_ready(
    owner, monkeypatch, failed_read
):
    from views.setup import wizard, wizard_nav

    section = next(s for s in wizard._resolve_sections(None) if s.slug == "ticket")
    monkeypatch.setattr(wizard, "_resolve_sections", lambda _: [section])
    rows = AsyncMock(
        return_value=[_row("ticket", choice(setup_choices.TICKET, "[12,13,false]"))]
    )
    if failed_read == "draft":
        rows.side_effect = RuntimeError("unavailable")
    monkeypatch.setattr("services.setup_draft.list_rows", rows)
    monkeypatch.setattr(
        "services.setup_change_text.describe_all",
        AsyncMock(side_effect=RuntimeError("unavailable")),
    )
    monkeypatch.setattr(wizard_nav, "safe_defer", AsyncMock(return_value=True))
    edit = AsyncMock(return_value=True)
    monkeypatch.setattr(wizard_nav, "safe_edit", edit)
    assert await wizard_nav.render_wizard_step(
        MagicMock(), guild=owner.guild, member=owner, session=None
    )
    embed = edit.await_args.kwargs["embed"]
    assert embed.fields[0].name == "Could not check your choices"
    rows.assert_awaited_once()


def test_advanced_choices_explain_skip_and_moderation():
    from views.setup.sections import cog_routing, moderation, roles

    section = cog_routing.REGISTRY.get(cog_routing.SLUG)
    assert "rules stay the same" in section.description_if_skipped
    moderation_text = str(moderation.build_moderation_embed().to_dict())
    assert "Apply" in moderation_text
    assert "set_setting" not in moderation_text
    assert "ADR-" not in moderation_text
    assert "N days" not in str(roles.build_roles_embed().to_dict())


@pytest.mark.asyncio
async def test_blocked_review_excludes_unchanged_and_recovers(owner):
    from services.setup_change_text import ChangeText
    from views.setup.changes import check_embed
    from views.setup.final_review import FinalReviewView

    blocked = ChangeText("Logs", "Staff", "none", "new", blocked="Manage Channels")
    same = ChangeText("Logs", "Logging", "on", "on", changes=False)
    rows = [MagicMock(), MagicMock()]
    texts = [blocked, same]
    view = FinalReviewView(owner, rows=rows, texts=texts)
    assert view._apply.disabled and not view._each.disabled
    assert "No changes can be applied" in check_embed(texts).title
    allowed = ChangeText("Logs", "Staff", "none", "new")
    for refreshed in ([allowed, same], [blocked, allowed]):
        assert not FinalReviewView(owner, rows=rows, texts=refreshed)._apply.disabled


@pytest.mark.asyncio
async def test_log_picker_shows_existing_channel_alternative(owner):
    from views.setup.sections import logging_presets

    owner.guild.me.guild_permissions = discord.Permissions.none()
    embed = await logging_presets._build_detail_embed(owner.guild)
    assert "Choose Custom" in embed.description
    assert "Manage Channels" in embed.description
