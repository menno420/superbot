"""Use the real wizard dispatcher and replace only external reads and writes."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from services import setup_choices as choices
from services.setup_change_text import describe_all
from services.setup_operations import (
    SetupOperation,
    apply_operations,
    preflight_operations,
)

pytestmark = pytest.mark.asyncio


def choice(key, value):
    return SetupOperation("set_setting", key[0], setting_name=key[1], value=value)


@pytest.fixture
def server():
    guild = MagicMock(id=42, text_channels=[], roles=[])
    actor = SimpleNamespace(id=12, guild=guild)
    guild.owner_id = actor.id
    with (
        patch("services.setup_session.resume_session", AsyncMock(return_value=None)),
        patch("services.setup_access.can_apply_setup", return_value=True) as access,
        patch(
            "services.setup_capabilities.assess",
            return_value=SimpleNamespace(available=True),
        ),
        patch(
            "core.runtime.permission_checks.member_has_perms_or_owner",
            return_value=True,
        ),
    ):
        yield guild, actor, access


@pytest.mark.parametrize("bad", ['["selected_channels",[3,3]]', "bad json", None])
async def test_bad_draft_does_not_break_remaining_review(server, bad):
    guild, _, _ = server
    ops = [choice(choices.COMMAND, bad), choice(choices.COMMAND, '["all_channels",[]]')]
    with patch(
        "services.command_access_service.get_policy_snapshot",
        AsyncMock(return_value=SimpleNamespace(mode=None)),
    ):
        broken, valid = await describe_all(ops, guild)
    assert broken.read_failed and broken.blocked
    assert not valid.read_failed and not valid.changes


async def test_read_failure_is_unknown_and_does_not_expose_exception(server):
    guild, _, _ = server
    op = choice(choices.TICKET, "[12,null,false]")
    with patch(
        "services.ticket_service.get_config",
        AsyncMock(side_effect=RuntimeError("private")),
    ):
        (entry,) = await preflight_operations([op], guild=guild)
    assert entry.read_error == "RuntimeError"
    assert entry.current.kind == entry.proposed.kind == "unknown"
    assert entry.would_change and entry.blocked and "private" not in entry.blocked


@pytest.mark.parametrize("resolution", [None, SimpleNamespace(valid=False, value="")])
async def test_unreadable_moderator_role_never_creates_staff(server, resolution):
    guild, actor, _ = server
    op = choice(choices.STAFF, choices.NEW_STAFF)
    with (
        patch(
            "services.settings_resolution.resolve_setting",
            AsyncMock(return_value=resolution),
        ),
        patch(
            "services.role_lifecycle_service.RoleLifecycleService.apply", AsyncMock()
        ) as create,
    ):
        (entry,) = await preflight_operations([op], guild=guild)
        result = await apply_operations([op], guild=guild, actor=actor)
    assert entry.read_error and result.failed
    create.assert_not_awaited()


@pytest.mark.parametrize("target", [42, 99])
async def test_deleted_or_everyone_staff_target_never_saves(server, target):
    guild, actor, _ = server
    guild.get_role.return_value = (
        SimpleNamespace(id=42, guild=guild) if target == 42 else None
    )
    op = choice(choices.STAFF, str(target))
    with (
        patch(
            "services.settings_resolution.resolve_setting",
            AsyncMock(return_value=SimpleNamespace(valid=True, value="")),
        ),
        patch(
            "services.settings_mutation.SettingsMutationPipeline.set_value", AsyncMock()
        ) as save,
    ):
        (entry,) = await preflight_operations([op], guild=guild)
        result = await apply_operations([op], guild=guild, actor=actor)
    assert entry.blocked and result.failed
    save.assert_not_awaited()


@pytest.mark.parametrize("scenario", ["revoked", "changed", "ok"])
async def test_staff_creation_rechecks_before_saving(server, scenario):
    guild, actor, access = server
    access.side_effect = [True, scenario != "revoked"]
    guild.get_role.return_value = SimpleNamespace(id=77, guild=guild)
    op = choice(choices.STAFF, choices.NEW_STAFF)
    values = [
        SimpleNamespace(valid=True, value=v)
        for v in ("", "22" if scenario == "changed" else "")
    ]
    created = SimpleNamespace(applied=[SimpleNamespace(target_id=77)])
    with (
        patch(
            "services.settings_resolution.resolve_setting",
            AsyncMock(side_effect=values),
        ),
        patch(
            "services.role_lifecycle_service.RoleLifecycleService.apply",
            AsyncMock(return_value=created),
        ) as make,
        patch(
            "services.settings_mutation.SettingsMutationPipeline.set_value", AsyncMock()
        ) as save,
        patch("services.settings_mutation.save_warning", return_value=""),
    ):
        result = await apply_operations([op], guild=guild, actor=actor)
    make.assert_awaited_once()
    if scenario == "ok":
        assert result.applied
        save.assert_awaited_once_with(
            guild, *choices.STAFF, "77", actor, actor_type="user"
        )
    else:
        assert result.failed
        save.assert_not_awaited()


@pytest.mark.parametrize("scenario", ["revoked", "public", "ok"])
async def test_new_transcript_channel_rechecked_before_binding(server, scenario):
    guild, actor, access = server
    access.side_effect = [True, scenario != "revoked"]
    op = choice(choices.TICKET, "[17,null,true]")
    made = SimpleNamespace(success=True, channel_id=55)
    with (
        patch("services.ticket_service.get_config", AsyncMock(return_value=None)),
        patch(
            "services.ticket_service.setup_issue",
            side_effect=[None, "Not private" if scenario == "public" else None],
        ) as issue,
        patch(
            "services.ticket_mutation.create_log_channel", AsyncMock(return_value=made)
        ) as create,
        patch(
            "services.ticket_mutation.update_config",
            AsyncMock(return_value=SimpleNamespace(success=True)),
        ) as save,
    ):
        result = await apply_operations([op], guild=guild, actor=actor)
    create.assert_awaited_once_with(guild, actor.id, staff_role_id=17, bind=False)
    if scenario == "ok":
        assert result.applied
        issue.assert_called_with(guild, 17, 55)
        save.assert_awaited_once_with(
            guild.id,
            actor.id,
            enabled=True,
            staff_role_id=17,
            log_channel_id=55,
            clear_log_channel=False,
        )
    else:
        assert result.failed
        save.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["bind_channel", "create_channel"])
@pytest.mark.parametrize("origin", ["preset", "recommended", "manual"])
async def test_later_saved_channel_beats_only_automatic_choices(
    monkeypatch, kind, origin
):
    from services import setup_draft, setup_operations
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    row = setup_draft._wrap_row(
        dict(
            id=1,
            seq=1,
            op_kind=kind,
            subsystem="logging",
            binding_name="mod_channel",
            target_kind="channel",
            target_id=12,
            resource_name="mod-logs",
            resource_mode="create",
            staging_kind=origin,
        )
    )
    pipeline = AsyncMock()
    monkeypatch.setattr(setup_operations, "_apply_binding", pipeline)
    monkeypatch.setattr(setup_operations, "_apply_resource_create", pipeline)
    monkeypatch.setattr(
        "core.runtime.bindings.get_binding",
        AsyncMock(return_value=SimpleNamespace(target_id=14)),
    )
    result = await setup_operations._dispatch_one(
        row.op,
        guild=SimpleNamespace(id=1),
        actor=SimpleNamespace(id=2),
        actor_type="user",
    )
    if origin == "manual":
        pipeline.assert_awaited_once()
    else:
        pipeline.assert_not_awaited()
        assert result.status == "failed" and "already been chosen" in result.error
