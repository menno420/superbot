"""The private picker owns its receipt. A stale picker never owns the panel."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from views.roles import time_roles_panel, xp_roles_panel


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["xp", "time"])
@pytest.mark.parametrize("remove", [False, True])
@pytest.mark.parametrize("case", ["success", "revoked", "back", "other", "failed"])
async def test_threshold_receipt(kind, remove, case):
    module = xp_roles_panel if kind == "xp" else time_roles_panel
    panel_cls = (
        xp_roles_panel.XpRolesPanel if kind == "xp" else time_roles_panel.TimeRolesPanel
    )
    i = MagicMock()
    i.user.id = 7
    i.user.guild_permissions.administrator = True
    i.guild.id = 1
    i.guild.get_member.return_value = i.user
    role = SimpleNamespace(id=42, name="Veteran")
    i.guild.get_role.return_value = role
    i.edit_original_response = AsyncMock()
    i.followup.send = AsyncMock()
    ctx = MagicMock()
    ctx.author.id = 8 if case == "other" else 7
    ctx.guild = i.guild
    panel = panel_cls(ctx)
    panel._rerender = AsyncMock()
    panel.lost_message = MagicMock(return_value=case == "back")
    picker = MagicMock()
    picker.is_finished.return_value = False

    async def defer(*args, **kwargs):
        if case == "revoked":
            i.user.guild_permissions.administrator = False
        return True

    async def write(**kwargs):
        ack.assert_awaited_once_with(i, ephemeral=True)
        if case == "failed":
            raise RuntimeError("offline")

    seam = f"{'clear' if remove else 'set'}_{kind}_threshold"
    with (
        patch.object(module, "safe_defer", side_effect=defer) as ack,
        patch.object(module.role_automation, seam, side_effect=write) as save,
        patch.object(module, "invalidate_xp_threshold_roles") as invalidate,
    ):
        if remove:
            await panel._remove_threshold(i, [role.name], picker)
        elif kind == "xp":
            form = xp_roles_panel.XpLevelModal(panel, role, picker=picker)
            form.level = MagicMock(value="4")
            form.auto_assign = MagicMock(value="Nee")
            await form.on_submit(i)
        else:
            form = time_roles_panel.TimeDaysModal(panel, role, picker=picker)
            form.days = MagicMock(value="1")
            await form.on_submit(i)

    if case in {"revoked", "back", "other"}:
        save.assert_not_awaited()
    else:
        save.assert_awaited_once()
    if case != "success":
        i.edit_original_response.assert_not_awaited()
        assert i.followup.send.await_args.kwargs["ephemeral"]
        picker.stop.assert_not_called()
        invalidate.assert_not_called()
        panel._rerender.assert_not_awaited()
        return
    invalidate.assert_called_once_with(1)
    panel._rerender.assert_awaited_once()
    picker.stop.assert_called_once()
    receipt = i.edit_original_response.await_args.kwargs
    assert receipt["view"] is None
    assert "Veteran" in receipt["content"]
    assert receipt["allowed_mentions"].to_dict() == {"parse": []}
    if remove:
        assert "Removed" in receipt["content"]
    elif kind == "xp":
        assert "paused" in receipt["content"] and "level 4" in receipt["content"]
        assert save.await_args.kwargs["auto_assign"] is False
    else:
        assert "1 day" in receipt["content"]
    i.edit_original_response.return_value.delete.assert_awaited_once_with(delay=15)
    i.followup.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_unclear_auto_assign_never_enables_a_reward():
    interaction = MagicMock()
    interaction.user.guild_permissions.administrator = True
    interaction.response.send_message = AsyncMock()
    form = xp_roles_panel.XpLevelModal(MagicMock(), SimpleNamespace(id=42, name="Wave"))
    form.level = MagicMock(value="4")
    form.auto_assign = MagicMock(value="n0")
    with patch.object(xp_roles_panel.role_automation, "set_xp_threshold") as save:
        await form.on_submit(interaction)
    save.assert_not_awaited()
    assert "Nothing changed" in interaction.response.send_message.await_args.args[0]
    assert interaction.response.send_message.await_args.kwargs["ephemeral"]


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["xp", "time"])
async def test_bad_threshold_retries_same_role_privately(kind):
    i = MagicMock()
    i.user.id = 7
    i.user.guild_permissions.administrator = True
    i.message.flags.ephemeral = True
    i.response.edit_message = AsyncMock()
    i.response.send_message = AsyncMock()
    i.response.send_modal = AsyncMock()
    role = SimpleNamespace(id=42, name="Wave")
    picker = xp_roles_panel.BaseView(i.user)
    if kind == "xp":
        form = xp_roles_panel.XpLevelModal(MagicMock(), role, picker=picker)
        form.level = MagicMock(value="99")
        form.auto_assign = MagicMock(value="n0")
    else:
        form = time_roles_panel.TimeDaysModal(MagicMock(), role, picker=picker)
        form.days = MagicMock(value="-1")
    await form.on_submit(i)
    assert i.response.edit_message.await_args.kwargs["view"] is picker
    i.response.send_message.assert_not_awaited()
    (retry,) = picker.children
    assert "Wave" in retry.label
    await retry.callback(i)
    opened = i.response.send_modal.await_args.args[0]
    assert opened.role is role and opened.picker is picker
    if kind == "xp":
        assert opened.level.default == "99"
        assert opened.auto_assign.default == "n0"
    else:
        assert opened.days.default == "-1"
    picker.stop()
    await retry.callback(i)
    i.response.send_modal.assert_awaited_once()
    i.response.send_message.assert_awaited_once()
