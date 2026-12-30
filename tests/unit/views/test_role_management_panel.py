"""Role management panel — edit-by-select + multi-select-delete-with-confirm.

Owner-directed UX overhaul (2026-06-21): you no longer type a role name to edit
(pick it from a select), and delete is a multi-select gated behind an explicit
confirmation step instead of a single select that deleted immediately.  These
pin the new control flow against regression.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def _interaction() -> MagicMock:
    interaction = MagicMock()
    interaction.guild = MagicMock()
    interaction.guild.id = 99
    interaction.user.id = 7
    interaction.guild.get_member.return_value = interaction.user
    interaction.response.send_message = AsyncMock()
    interaction.response.edit_message = AsyncMock()
    interaction.followup.send = AsyncMock()
    interaction.edit_original_response = AsyncMock()
    return interaction


def _parent() -> MagicMock:
    parent = MagicMock()
    parent._author = SimpleNamespace(id=7)
    parent._rerender = AsyncMock()
    return parent


@pytest.mark.asyncio
async def test_management_list_renders_role_mentions_for_colour():
    """The role list renders each role as a mention (Discord colours it), not as
    plain bold text — matching the reaction-role panel (owner ask, 2026-06-22).
    """
    from views.roles.management_panel import ManagementPanel

    red = SimpleNamespace(id=10, name="Red", mention="<@&10>")
    blue = SimpleNamespace(id=20, name="Blue", mention="<@&20>")
    everyone = SimpleNamespace(id=1, name="@everyone", mention="@everyone")
    member = SimpleNamespace(roles=[red])
    guild = SimpleNamespace(
        roles=[everyone, red, blue],
        default_role=everyone,
        members=[member],
    )
    ctx = SimpleNamespace(author=SimpleNamespace(id=7), guild=guild)

    embed = await ManagementPanel(ctx).build_embed()
    desc = embed.description

    assert "<@&10> — 1 member" in desc
    assert "<@&20> — 0 members" in desc
    assert "**Red**" not in desc  # no longer plain bold names
    assert "@everyone" not in desc  # default role excluded


@pytest.mark.asyncio
async def test_edit_role_modal_edits_the_picked_role_by_id():
    """The Edit modal acts on the already-picked role (id-first) and routes the
    change through the audited RoleLifecycleService, then re-renders the panel.
    """
    from services.lifecycle import SUCCESS
    from views.roles.management_panel import EditRoleModal

    parent = _parent()
    role = SimpleNamespace(id=555, name="OldName", color="#112233")
    modal = EditRoleModal(parent, role)
    modal.new_name = MagicMock(value="NewName")
    modal.new_color = MagicMock(value="")

    interaction = _interaction()
    svc = MagicMock()
    svc.apply = AsyncMock(
        return_value=SimpleNamespace(outcome=SUCCESS, first_error=None)
    )
    with (
        patch(
            "views.roles.management_panel.resources.resolve_role",
            return_value=role,
        ),
        patch(
            "views.roles.management_panel.RoleLifecycleService",
            return_value=svc,
        ),
        patch(
            "views.roles.management_panel.safe_defer",
            AsyncMock(return_value=True),
        ),
    ):
        await modal.on_submit(interaction)

    svc.apply.assert_awaited_once()
    req = svc.apply.await_args.args[1]
    assert req.operation == "edit"
    assert req.role_id == 555
    assert req.name == "NewName"
    assert "NewName" in interaction.edit_original_response.await_args.kwargs["content"]
    parent._rerender.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["ok", "expired", "blocked", "missing", "revoked"])
async def test_color_edit_replaces_only_the_private_picker(case):
    import discord

    from services.lifecycle import SUCCESS
    from views.roles.management_panel import _EditRolePickView

    parent = _parent()
    role = SimpleNamespace(id=555, name="Blue", color="#112233")
    picker = MagicMock()
    picker.parent = parent
    pick = _interaction()
    pick.response.send_modal = AsyncMock()
    i = _interaction()
    i.user.guild_permissions.manage_roles = True
    if case == "missing":
        i.edit_original_response.side_effect = discord.NotFound(
            MagicMock(status=404), "Unknown Message"
        )

    async def defer(*args, **kwargs):
        if case == "revoked":
            i.user.guild_permissions.manage_roles = False
        return case != "expired"

    async def apply(*args, **kwargs):
        ack.assert_awaited_once_with(i, ephemeral=True)
        return SimpleNamespace(
            outcome="failed" if case == "blocked" else SUCCESS, first_error="denied"
        )

    with (
        patch("views.roles.management_panel.resources.resolve_role", return_value=role),
        patch("views.roles.management_panel.safe_defer", side_effect=defer) as ack,
        patch("views.roles.management_panel.RoleLifecycleService") as service,
    ):
        await _EditRolePickView._on_select(picker, pick, role.id)
        modal = pick.response.send_modal.await_args.args[0]
        modal.new_name = MagicMock(value="")
        modal.new_color = MagicMock(value="#1122ff")
        service.return_value.apply = AsyncMock(side_effect=apply)
        await modal.on_submit(i)

    if case in {"expired", "revoked"}:
        service.return_value.apply.assert_not_awaited()
    else:
        service.return_value.apply.assert_awaited_once()
    if case in {"expired", "blocked", "revoked"}:
        picker.stop.assert_not_called()
        parent._rerender.assert_not_awaited()
        i.edit_original_response.assert_not_awaited()
        if case != "expired":
            assert i.followup.send.await_args.kwargs["ephemeral"]
        return
    picker.stop.assert_called_once()
    parent._rerender.assert_awaited_once()
    original = i.edit_original_response.await_args.kwargs
    assert original["view"] is None
    assert original["allowed_mentions"].to_dict() == {"parse": []}
    assert "Blue" in original["content"] and "#1122ff" in original["content"]
    if case == "missing":
        assert i.followup.send.await_args.kwargs["ephemeral"]
        assert i.followup.send.await_args.kwargs["content"] == original["content"]
    else:
        i.followup.send.assert_not_awaited()
        i.edit_original_response.return_value.delete.assert_awaited_once_with(delay=15)


@pytest.mark.asyncio
async def test_edit_role_modal_rejects_an_empty_change():
    """Blank name + blank colour is a no-op, surfaced to the operator without a
    lifecycle call.
    """
    from views.roles.management_panel import EditRoleModal

    parent = _parent()
    role = SimpleNamespace(id=555, name="X", color="#112233")
    modal = EditRoleModal(parent, role)
    modal.new_name = MagicMock(value="   ")
    modal.new_color = MagicMock(value="")

    interaction = _interaction()
    svc = MagicMock()
    svc.apply = AsyncMock()
    with (
        patch(
            "views.roles.management_panel.resources.resolve_role",
            return_value=role,
        ),
        patch(
            "views.roles.management_panel.RoleLifecycleService",
            return_value=svc,
        ),
    ):
        await modal.on_submit(interaction)

    svc.apply.assert_not_awaited()
    interaction.response.send_message.assert_awaited_once()


@pytest.mark.asyncio
async def test_delete_view_requires_at_least_one_selection():
    """Pressing Delete Selected with nothing chosen prompts instead of deleting."""
    from views.roles.management_panel import _DeleteRolesView

    parent = _parent()
    roles = [SimpleNamespace(id=1, name="A"), SimpleNamespace(id=2, name="B")]
    view = _DeleteRolesView(parent, roles)  # selected_ids empty

    interaction = _interaction()
    await _DeleteRolesView.confirm_btn(view, interaction, MagicMock())

    interaction.response.send_message.assert_awaited_once()
    interaction.response.edit_message.assert_not_awaited()


@pytest.mark.asyncio
async def test_delete_view_advances_to_a_confirmation_step():
    """A multi-selection routes to an explicit confirmation listing every role —
    nothing is deleted yet.
    """
    from views.roles.management_panel import _ConfirmDeleteView, _DeleteRolesView

    from views.roles.management_panel import ManagementPanel

    parent = ManagementPanel(SimpleNamespace(author=SimpleNamespace(id=7)))
    roles = [
        SimpleNamespace(id=1, name="Alpha", members=[]),
        SimpleNamespace(id=2, name="Beta", members=[]),
    ]
    view = _DeleteRolesView(parent, roles)
    view.selected_ids = [1, 2]

    interaction = _interaction()
    interaction.guild.get_role.side_effect = lambda rid: roles[rid - 1]
    with patch("views.roles.management_panel.RoleLifecycleService") as svc:
        await _DeleteRolesView.confirm_btn(view, interaction, MagicMock())

    # Confirmation only — no deletion happened at this stage.
    svc.assert_not_called()
    interaction.response.edit_message.assert_awaited_once()
    kwargs = interaction.response.edit_message.await_args.kwargs
    assert "Alpha · ID 1" in kwargs["embed"].description
    assert "Beta · ID 2" in kwargs["embed"].description
    assert isinstance(kwargs["view"], _ConfirmDeleteView)


@pytest.mark.asyncio
async def test_confirm_delete_deletes_every_selected_role():
    """Confirming the batch deletes each selected role through the audited
    lifecycle service and re-renders the panel.
    """
    from services.lifecycle import SUCCESS
    from views.roles.management_panel import _ConfirmDeleteView

    parent = _parent()
    view = _ConfirmDeleteView(parent, {1: ("Alpha", 0), 2: ("Beta", 0)})
    roles = {
        1: SimpleNamespace(id=1, name="Alpha", members=[]),
        2: SimpleNamespace(id=2, name="Beta", members=[]),
    }

    interaction = _interaction()
    svc = MagicMock()
    svc.apply = AsyncMock(
        return_value=SimpleNamespace(outcome=SUCCESS, first_error=None)
    )
    with (
        patch(
            "views.roles.management_panel.resources.resolve_role",
            side_effect=lambda _g, *, role_id: roles.get(role_id),
        ),
        patch(
            "views.roles.management_panel.RoleLifecycleService",
            return_value=svc,
        ),
        patch(
            "views.roles.management_panel.safe_defer",
            AsyncMock(return_value=True),
        ),
    ):
        await _ConfirmDeleteView.confirm(view, interaction, MagicMock())

    assert svc.apply.await_count == 2
    deleted_ops = {svc.apply.await_args_list[i].args[1].operation for i in range(2)}
    assert deleted_ops == {"delete"}
    parent._rerender.assert_awaited_once()
    # 2026-12-21 re-test: the result replaces the confirmation and its buttons.
    interaction.edit_original_response.assert_awaited_once()
    assert interaction.edit_original_response.await_args.kwargs["view"] is None


@pytest.mark.asyncio
async def test_written_delete_previews_privately_and_cancel_prevents_replay():
    from cogs.role_cog import RoleCog
    from views.roles.management_panel import _ConfirmDeleteView

    ctx = MagicMock()
    ctx.author.id = 7
    interaction = _interaction()
    role = SimpleNamespace(id=42, name="Sample", members=[], position=1)
    interaction.guild.me.top_role.position = 5
    interaction.user.top_role.position = 4
    with (
        patch("cogs.role_cog.launch_private", new_callable=AsyncMock) as launch,
        patch("views.roles.management_panel.resources.resolve_role", return_value=role),
        patch("views.roles.management_panel.RoleLifecycleService") as service,
        patch("cogs.role_cog.RoleLifecycleService") as direct,
    ):
        await RoleCog.deleterole.callback(None, ctx, role=role.name)
        direct.assert_not_called()
        assert launch.await_args.kwargs["permission"] == "manage_roles"
        build = launch.await_args.args[1]
        interaction.guild.me.guild_permissions.manage_roles = False
        refusal, controls = await build(interaction)
        assert controls is None
        assert "Manage Roles" in refusal.description
        assert "above the target role" in refusal.description
        interaction.guild.me.guild_permissions.manage_roles = True
        preview, controls = await build(interaction)
        assert "ID 42" in preview.description
        assert "cache: 0" in preview.description
        assert isinstance(controls, _ConfirmDeleteView)
        await _ConfirmDeleteView.cancel(controls, interaction, MagicMock())
        await _ConfirmDeleteView.confirm(controls, interaction, MagicMock())
        service.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("blocked", ["permission", "hierarchy", "missing", "bot"])
async def test_confirm_rechecks_current_access_and_target(blocked):
    from views.roles.management_panel import _ConfirmDeleteView

    interaction = _interaction()
    interaction.user.guild_permissions.manage_roles = blocked != "permission"
    interaction.user.top_role.position = 1 if blocked == "hierarchy" else 4
    interaction.guild.me.guild_permissions.manage_roles = blocked != "bot"
    interaction.guild.me.top_role.position = 5
    role = SimpleNamespace(id=42, name="Sample", position=2)
    view = _ConfirmDeleteView(_parent(), {42: ("Sample", 0)})
    with (
        patch("views.roles.management_panel.safe_defer", AsyncMock(return_value=True)),
        patch(
            "views.roles.management_panel.resources.resolve_role",
            return_value=None if blocked == "missing" else role,
        ),
        patch("views.roles.management_panel.RoleLifecycleService") as service,
    ):
        await _ConfirmDeleteView.confirm(view, interaction, MagicMock())
        service.assert_not_called()
        assert (
            "Failed" in interaction.edit_original_response.await_args.kwargs["content"]
        )


@pytest.mark.asyncio
async def test_management_panel_checks_ownership_then_live_access():
    from views.roles.management_panel import ManagementPanel

    panel = ManagementPanel(SimpleNamespace(author=SimpleNamespace(id=7)))
    interaction = _interaction()
    interaction.user.guild_permissions.manage_roles = True
    assert await panel.interaction_check(interaction)
    interaction.user.guild_permissions.manage_roles = False
    assert not await panel.interaction_check(interaction)
    refusal = interaction.response.send_message.await_args
    assert refusal.kwargs["ephemeral"]
    assert "!roles" in refusal.args[0]
    interaction.user.id = 8
    assert not await panel.interaction_check(interaction)
    assert "isn't yours" in interaction.response.send_message.await_args.args[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("blocked", ["revoked", "higher", "bot", "deleted"])
async def test_stale_edit_checks_actor_and_both_hierarchies_before_write(blocked):
    from views.roles.management_panel import EditRoleModal

    i = _interaction()
    i.user.guild_permissions.manage_roles = blocked != "revoked"
    i.user.top_role.position = 2
    i.guild.me.top_role.position = 4
    i.guild.me.guild_permissions.manage_roles = blocked != "bot"
    role = SimpleNamespace(
        id=555, name="Old", color="#112233", position=3 if blocked == "higher" else 1
    )
    modal = EditRoleModal(_parent(), role)
    modal.new_name = MagicMock(value="New")
    modal.new_color = MagicMock(value="")
    with (
        patch(
            "views.roles.management_panel.resources.resolve_role",
            return_value=None if blocked == "deleted" else role,
        ) as resolve,
        patch("views.roles.management_panel.RoleLifecycleService") as service,
    ):
        await modal.on_submit(i)
    service.assert_not_called()
    if blocked == "revoked":
        resolve.assert_not_called()
        assert i.response.send_message.await_args.kwargs["ephemeral"]
    else:
        assert i.followup.send.await_args.kwargs["ephemeral"]


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["revoked", "higher", "deleted", "bot"])
async def test_temp_role_revalidates_current_target_and_actor(reason):
    from views.roles.temp_role_grant import TempRoleGrantView

    i = _interaction()
    i.user.guild_permissions.manage_roles = reason != "revoked"
    i.guild.me.guild_permissions.manage_roles = reason != "bot"
    i.user.top_role.position = 2
    i.guild.me.top_role.position = 5
    i.guild.roles = []
    view = TempRoleGrantView(i.user, i.guild)
    view.role = SimpleNamespace(id=22, name="QA", position=1)
    view.member = SimpleNamespace(id=24, mention="member")
    view.seconds = 900
    fresh = SimpleNamespace(id=22, name="QA", position=3 if reason == "higher" else 1)
    i.guild.get_role.return_value = None if reason == "deleted" else fresh
    with patch(
        "services.role_grants_service.grant_temp_role", new_callable=AsyncMock
    ) as grant:
        await view.give_btn.callback(i)
    grant.assert_not_awaited()
    assert i.response.send_message.await_args.kwargs["ephemeral"]


@pytest.mark.asyncio
async def test_all_automation_panels_recheck_author_and_admin():
    from views.roles.diagnostics_panel import DiagnosticsPanel
    from views.roles.exemptions_panel import RoleExemptionsPanel
    from views.roles.time_roles_panel import TimeRolesPanel
    from views.roles.xp_roles_panel import XpRolesPanel

    i = _interaction()
    i.guild.roles = []
    for panel_type in (
        DiagnosticsPanel,
        RoleExemptionsPanel,
        TimeRolesPanel,
        XpRolesPanel,
    ):
        panel = panel_type(SimpleNamespace(author=SimpleNamespace(id=7), guild=i.guild))
        i.user.guild_permissions.administrator = True
        i.user.id = 7
        assert await panel.interaction_check(i)
        i.user.id = 8
        assert not await panel.interaction_check(i)
        i.user.id = 7
        i.user.guild_permissions.administrator = False
        assert not await panel.interaction_check(i)


@pytest.mark.asyncio
async def test_written_temp_grant_respects_actor_hierarchy():
    from cogs.role_grants_cog import RoleGrantsCog

    i = _interaction()
    i.user.top_role.position = 2
    i.guild.me.top_role.position = 5
    role = SimpleNamespace(id=22, name="QA", position=3)
    ctx = SimpleNamespace(guild=i.guild, author=i.user, send=AsyncMock())
    with patch(
        "services.role_grants_service.grant_temp_role", new_callable=AsyncMock
    ) as grant:
        i.guild.roles = [role]
        await RoleGrantsCog.temprole.callback(None, ctx, MagicMock(), "1h", role=role.name)
    grant.assert_not_awaited()
    ctx.send.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["name", "assignments", "revoked", "left"])
async def test_stale_written_role_review_requires_new_preview(change):
    from views.roles.management_panel import ManagementPanel, _ConfirmDeleteView

    interaction = _interaction()
    interaction.user.top_role.position = 5
    interaction.guild.me.top_role.position = 6
    interaction.guild.get_member.return_value = interaction.user
    panel = ManagementPanel(SimpleNamespace(author=interaction.user))
    panel._rerender = AsyncMock()
    role = SimpleNamespace(id=42, name="Sample", members=[], position=1)
    with (
        patch("views.roles.management_panel.resources.resolve_role", return_value=role),
        patch("views.roles.management_panel.safe_defer", AsyncMock(return_value=True)),
        patch("views.roles.management_panel.RoleLifecycleService") as service,
    ):
        _, controls = panel.review_delete(interaction, role.id)
        assert controls is not None
        if change == "name":
            role.name = "Promoted"
        elif change == "assignments":
            role.members.append(MagicMock())
        elif change == "revoked":
            interaction.guild.get_member.return_value = SimpleNamespace(
                id=7, guild_permissions=SimpleNamespace(manage_roles=False)
            )
        else:
            interaction.guild.get_member.return_value = None
        await _ConfirmDeleteView.confirm(controls, interaction, MagicMock())
        service.assert_not_called()
        outcome = interaction.edit_original_response.await_args.kwargs
        assert "!roles" in outcome["content"]
        assert outcome["view"] is None


@pytest.mark.asyncio
async def test_batch_checks_actor_again_after_each_audited_delete():
    from services.lifecycle import SUCCESS
    from views.roles.management_panel import _ConfirmDeleteView

    interaction = _interaction()
    controls = _ConfirmDeleteView(_parent(), {1: ("Same", 0), 2: ("Same", 0)})
    interaction.guild.get_role.side_effect = lambda rid: SimpleNamespace(
        id=rid, name="Same", members=[]
    )
    interaction.guild.get_member.side_effect = [interaction.user, None, None]
    with (
        patch("views.roles.management_panel.safe_defer", AsyncMock(return_value=True)),
        patch("views.roles.management_panel.RoleLifecycleService") as service,
    ):
        service.return_value.apply = AsyncMock(
            return_value=SimpleNamespace(outcome=SUCCESS)
        )
        await _ConfirmDeleteView.confirm(controls, interaction, MagicMock())
        service.return_value.apply.assert_awaited_once()
        assert service.return_value.apply.await_args.args[1].role_id == 1
        result = interaction.edit_original_response.await_args.kwargs["content"]
        assert "Same (1)" in result
        assert "Stopped" in result
        controls.parent._rerender.assert_not_awaited()


@pytest.mark.asyncio
async def test_oversized_review_never_truncates_a_destructive_target():
    from views.roles.management_panel import ManagementPanel

    interaction = _interaction()
    panel = ManagementPanel(SimpleNamespace(author=interaction.user))
    interaction.guild.get_role.side_effect = lambda rid: SimpleNamespace(
        id=rid, name="*" * 100, members=[]
    )
    preview, controls = panel.review_delete(interaction, list(range(1, 26)))
    assert controls is None
    assert "smaller" in preview.description
