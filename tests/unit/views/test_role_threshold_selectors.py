"""Selector-driven time/XP threshold config (server-management PR6 + P0C).

The free-text role-name modal is replaced by a role picker → numeric modal, so a
persisted threshold always references a role that exists (capturing its id + name
snapshot).  Pins: the modals persist ``role_id`` + ``display_name``; the stale
helper flags a row whose role can no longer be resolved; and the Time panel's
**🧹 Clear Missing** button bulk-clears those stale rows through the audited seam.

**2026-06-21:** the hardcoded ``_DEFAULT_THRESHOLDS`` tier names + the
``_ensure_defaults`` seed routine were removed (owner directive — roles load
dynamically from the server now).  The old "Seed Defaults" button is gone; the
**Clear Missing** purge replaces it, and is covered here.

**P0C (2026-06-08):** every threshold write now routes through the audited
``services.role_automation.set_{time,xp}_threshold`` seam (write + audit emit,
and the XP path also invalidates the XP-threshold cache) instead of calling
``utils.db.roles.set_role_*`` directly — so these tests assert the *seam* call
(with its ``actor_id``), and the drift fence
``tests/unit/invariants/test_no_direct_role_threshold_writes.py`` keeps it that
way.  The ``role_id`` capture / staleness behaviour is unchanged.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def _interaction() -> MagicMock:
    interaction = MagicMock()
    interaction.guild = MagicMock()
    interaction.guild.id = 99
    interaction.guild.unavailable = False
    interaction.guild.fetch_roles = AsyncMock(return_value=[SimpleNamespace(id=99, guild=interaction.guild)])
    interaction.user.id = 7
    interaction.response.send_message = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


@pytest.mark.asyncio
async def test_time_days_modal_routes_time_through_seam():
    from views.roles.time_roles_panel import TimeDaysModal

    parent = MagicMock()
    parent._rerender = AsyncMock()
    modal = TimeDaysModal(parent, SimpleNamespace(id=100, name="Veteran"))
    modal.days = MagicMock(value="30")
    interaction = _interaction()
    parent.ctx.author = interaction.user
    parent.ctx.guild = interaction.guild
    parent.is_finished.return_value = False
    parent.lost_message.return_value = False
    interaction.guild.get_member.return_value = interaction.user
    interaction.guild.get_role.return_value = SimpleNamespace(id=100, name="Veteran")
    interaction.edit_original_response = AsyncMock()
    with (
        patch("views.roles.time_roles_panel.role_automation") as ra,
        patch("views.roles.time_roles_panel.invalidate_xp_threshold_roles"),
        patch("views.roles.time_roles_panel.safe_defer", AsyncMock(return_value=True)),
    ):
        ra.set_time_threshold = AsyncMock()
        await modal.on_submit(interaction)
    # Audited seam, id-first, with the acting user captured.
    ra.set_time_threshold.assert_awaited_once_with(
        guild_id=99,
        role_id=100,
        role_name="Veteran",
        days=30,
        actor_id=7,
    )
    parent._rerender.assert_awaited_once()


@pytest.mark.asyncio
async def test_time_days_modal_rejects_negative():
    from views.roles.time_roles_panel import TimeDaysModal

    modal = TimeDaysModal(MagicMock(), SimpleNamespace(id=1, name="X"))
    modal.days = MagicMock(value="-3")
    interaction = _interaction()
    with patch("views.roles.time_roles_panel.role_automation") as ra:
        ra.set_time_threshold = AsyncMock()
        await modal.on_submit(interaction)
    ra.set_time_threshold.assert_not_awaited()
    interaction.response.send_message.assert_awaited_once()


@pytest.mark.asyncio
async def test_clear_missing_button_clears_only_stale_rows():
    """The Time panel's "🧹 Clear Missing" button bulk-clears thresholds whose
    role no longer resolves — routing each removal through the audited clear
    seam with ``actor_id`` = the clicking user — and leaves resolvable rows
    untouched.  (Replaces the removed hardcoded-defaults "Seed Defaults" path.)
    """
    from views.roles.time_roles_panel import TimeRolesPanel

    rows = [
        {"role_id": 1, "role_name": "Ghost", "days_required": 7},
        {"role_id": 2, "role_name": "Veteran", "days_required": 30},
    ]

    def _resolve(_guild, *, name=None, role_id=None):
        # Only role_id=2 (Veteran) still resolves; Ghost (id=1) is stale.
        return SimpleNamespace(id=2, name="Veteran") if role_id == 2 else None

    ctx = MagicMock()
    ctx.guild.id = 99
    panel = TimeRolesPanel(ctx)
    panel.message = None  # _rerender no-ops without a bound message
    interaction = _interaction()
    ctx.author.id = interaction.user.id
    interaction.guild.get_member.return_value = interaction.user
    with (
        patch(
            "views.roles.time_roles_panel.db.get_role_thresholds",
            new=AsyncMock(return_value=rows),
        ),
        patch(
            "views.roles.time_roles_panel.resources.resolve_role",
            side_effect=_resolve,
        ),
        patch(
            "views.roles.time_roles_panel.role_automation.clear_time_threshold",
            new_callable=AsyncMock,
        ) as seam,
        patch("views.roles.time_roles_panel.invalidate_xp_threshold_roles"),
        patch("views.roles.time_roles_panel.safe_defer", AsyncMock(return_value=True)),
    ):
        # The @discord.ui.button decorator leaves the coroutine on the class.
        await TimeRolesPanel.clear_missing_btn(panel, interaction, MagicMock())
    # Only the stale row is cleared — through the audited seam, actor = clicker.
    seam.assert_awaited_once_with(
        guild_id=99,
        role_name="Ghost",
        role_id=1,
        expected_days=7,
        actor_id=7,
    )


@pytest.mark.asyncio
async def test_xp_level_modal_routes_xp_through_seam():
    from views.roles.xp_roles_panel import XpLevelModal

    parent = MagicMock()
    parent._rerender = AsyncMock()
    modal = XpLevelModal(parent, SimpleNamespace(id=200, name="Pro"))
    modal.level = MagicMock(value="5")
    modal.auto_assign = MagicMock(value="yes")
    interaction = _interaction()
    parent.ctx.author = interaction.user
    parent.ctx.guild = interaction.guild
    parent.is_finished.return_value = False
    parent.lost_message.return_value = False
    interaction.guild.get_member.return_value = interaction.user
    interaction.guild.get_role.return_value = SimpleNamespace(id=200, name="Pro")
    interaction.edit_original_response = AsyncMock()
    with (
        patch("views.roles.xp_roles_panel.role_automation") as ra,
        patch("views.roles.xp_roles_panel.invalidate_xp_threshold_roles"),
        patch("views.roles.xp_roles_panel.safe_defer", AsyncMock(return_value=True)),
    ):
        ra.set_xp_threshold = AsyncMock()
        await modal.on_submit(interaction)
    ra.set_xp_threshold.assert_awaited_once_with(
        guild_id=99,
        role_id=200,
        role_name="Pro",
        level=5,
        actor_id=7,
        auto_assign=True,
    )


@pytest.mark.asyncio
async def test_role_automation_modal_routes_xp_through_seam_with_created_id():
    """After ``!createrole``, the offered XP-automation modal routes through the
    seam id-first — the created role's id is threaded in (closing the old
    name-only write that would orphan the tier on a later rename).
    """
    from views.roles.creation_panel import RoleAutomationModal

    parent_view = MagicMock()
    parent_view.children = []
    modal = RoleAutomationModal(MagicMock(), "Pro", parent_view, role_id=321)
    modal.level_threshold = MagicMock(value="5")
    modal.auto_assign_enabled = MagicMock(value="yes")
    interaction = _interaction()
    parent_view.ctx.author = interaction.user
    parent_view.ctx.guild = interaction.guild
    parent_view.is_finished.return_value = False
    parent_view.lost_message.return_value = False
    interaction.guild.get_member.return_value = interaction.user
    interaction.guild.get_role.return_value = SimpleNamespace(id=321, name="Pro")
    with (
        patch("views.roles.creation_panel.safe_defer", AsyncMock(return_value=True)),
        patch("views.roles.creation_panel.safe_edit", AsyncMock(return_value=True)),
        patch("views.roles.creation_panel.role_automation") as ra,
        patch("views.roles.creation_panel.invalidate_xp_threshold_roles"),
    ):
        ra.set_xp_threshold = AsyncMock()
        await modal.on_submit(interaction)
    ra.set_xp_threshold.assert_awaited_once_with(
        guild_id=99,
        role_id=321,
        role_name="Pro",
        level=5,
        actor_id=7,
        auto_assign=True,
    )


def test_row_is_stale_by_role_id():
    from views.roles.time_roles_panel import _row_is_stale

    guild = MagicMock()
    with patch("views.roles.time_roles_panel.resources") as res:
        res.resolve_role.return_value = object()  # id resolves → fresh
        assert _row_is_stale(guild, {"role_id": 100, "role_name": "X"}) is False
        res.resolve_role.return_value = None  # id no longer resolves → stale
        assert _row_is_stale(guild, {"role_id": 100, "role_name": "X"}) is True


def test_row_is_stale_legacy_name_fallback():
    from views.roles.time_roles_panel import _row_is_stale

    guild = SimpleNamespace(roles=[])
    row = {"role_id": None, "role_name": "Ghost"}
    assert _row_is_stale(guild, row)
    guild.roles.append(SimpleNamespace(name=" ghost "))
    assert not _row_is_stale(guild, row)
    assert _row_is_stale(guild, row, xp=True)
    guild.roles.append(SimpleNamespace(name="Ghost"))
    assert not _row_is_stale(guild, row)
    assert not _row_is_stale(guild, row, xp=True)
    guild.roles.append(SimpleNamespace(name="Ghost"))
    assert _row_is_stale(guild, row, xp=True)


def test_hardcoded_defaults_and_ensure_defaults_are_removed():
    """Regression guard for the owner directive: the hardcoded German/Minecraft
    tier names (``_DEFAULT_THRESHOLDS``) and the ``_ensure_defaults`` seed
    routine must NOT come back — roles load dynamically from the server now.
    """
    import views.roles._helpers as helpers

    assert not hasattr(helpers, "_DEFAULT_THRESHOLDS")
    assert not hasattr(helpers, "_ensure_defaults")


def test_role_presets_are_creation_only_and_drop_old_tier_names():
    """``ROLE_PRESETS`` exists (a few quick-create names) and never re-introduces
    the old hardcoded tier names.
    """
    from views.roles._helpers import ROLE_PRESETS

    names = {p.name for p in ROLE_PRESETS}
    assert names, "expected a few creation presets"
    # The old hardcoded tier names must not reappear as presets.
    assert not (
        names & {"Neu", "Normal", "Iron", "Gold", "Diamand", "Netherite", "Beacon"}
    )


@pytest.mark.asyncio
async def test_role_create_panel_create_routes_pending_through_lifecycle():
    """The creation menu's ✅ Create stages the picked preset name/colour/hoist
    and creates the role through the audited RoleLifecycleService.
    """
    import discord

    from services.lifecycle import SUCCESS
    from views.roles.creation_panel import RoleCreatePanel

    ctx = MagicMock()
    ctx.guild.id = 99
    panel = RoleCreatePanel(ctx)
    panel.pending_name = "Moderator"
    panel.pending_color = discord.Color(0x3498DB)
    panel.pending_hoist = True

    interaction = _interaction()
    interaction.response.edit_message = AsyncMock()
    interaction.message = MagicMock()

    fake_result = SimpleNamespace(
        outcome=SUCCESS,
        steps=[SimpleNamespace(target_name="Moderator", target_id=999)],
        first_error=None,
    )
    svc = MagicMock()
    svc.apply = AsyncMock(return_value=fake_result)
    with patch("views.roles.creation_panel.RoleLifecycleService", return_value=svc):
        await RoleCreatePanel.create_btn(panel, interaction, MagicMock())

    svc.apply.assert_awaited_once()
    req = svc.apply.await_args.args[1]
    assert req.operation == "create"
    assert req.name == "Moderator"
    assert req.hoist is True
    interaction.response.edit_message.assert_awaited_once()


@pytest.mark.asyncio
async def test_role_create_panel_create_requires_a_name():
    """✅ Create with nothing staged tells the operator to pick/Custom first and
    never touches the lifecycle service.
    """
    from views.roles.creation_panel import RoleCreatePanel

    ctx = MagicMock()
    ctx.guild.id = 99
    panel = RoleCreatePanel(ctx)  # pending_name is None
    interaction = _interaction()
    with patch("views.roles.creation_panel.RoleLifecycleService") as svc:
        await RoleCreatePanel.create_btn(panel, interaction, MagicMock())
    svc.assert_not_called()
    interaction.response.send_message.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("custom", [True, False])
@pytest.mark.parametrize("manage", [True, False])
async def test_create_rechecks_and_limits_followup(custom, manage):
    from services.lifecycle import SUCCESS
    from views.roles.creation_panel import RoleCreateModal, RoleCreatePanel

    i = _interaction()
    i.user.guild_permissions.manage_roles = manage
    i.user.guild_permissions.administrator = False
    i.response.edit_message = AsyncMock()
    i.original_response = AsyncMock()
    ctx = SimpleNamespace(guild=i.guild, author=i.user)
    with patch(
        "views.roles.creation_panel.RoleLifecycleService.apply", new_callable=AsyncMock
    ) as apply:
        apply.return_value = SimpleNamespace(
            outcome=SUCCESS, steps=[SimpleNamespace(target_name="Green", target_id=77)]
        )
        if custom:
            modal = RoleCreateModal(ctx)
            modal.name = MagicMock(value="Green")
            await modal.on_submit(i)
        else:
            panel = RoleCreatePanel(ctx)
            panel.pending_name = "Green"
            await panel.create_btn.callback(i)
    if manage:
        apply.assert_awaited_once()
        sent = i.response.send_message if custom else i.response.edit_message
        assert sent.await_args.kwargs.get("view") is None
        assert "Green" in str(sent.await_args)
    else:
        apply.assert_not_awaited()
        assert i.response.send_message.await_args.kwargs["ephemeral"]


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["after_create", "xp", "time"])
async def test_narrower_grant_cannot_submit_old_automation_form(kind):
    from views.roles.creation_panel import RoleAutomationModal
    from views.roles.time_roles_panel import TimeDaysModal
    from views.roles.xp_roles_panel import XpLevelModal

    i = _interaction()
    i.user.guild_permissions.administrator = False
    i.user.guild_permissions.manage_roles = True
    parent = MagicMock()
    parent._rerender = AsyncMock()
    role = SimpleNamespace(id=12, name="Green")
    if kind == "after_create":
        modal = RoleAutomationModal(MagicMock(), "Green", parent, role_id=12)
        modal.level_threshold = MagicMock(value="4")
    elif kind == "xp":
        modal = XpLevelModal(parent, role)
        modal.level = MagicMock(value="4")
    else:
        modal = TimeDaysModal(parent, role)
        modal.days = MagicMock(value="4")
    with (
        patch(
            "services.role_automation.set_xp_threshold", new_callable=AsyncMock
        ) as xp,
        patch(
            "services.role_automation.set_time_threshold", new_callable=AsyncMock
        ) as time,
    ):
        await modal.on_submit(i)
    xp.assert_not_awaited()
    time.assert_not_awaited()
    assert i.response.send_message.await_args.kwargs["ephemeral"]


@pytest.mark.asyncio
@pytest.mark.parametrize("tier", ["time", "xp"])
async def test_remove_snapshot_keeps_original_role_id(tier):
    from views.roles import time_roles_panel, xp_roles_panel

    row = {
        "role_name": "Blue",
        "role_id": 11,
        "days_required": 3,
        "level_required": 2,
    }
    module = time_roles_panel if tier == "time" else xp_roles_panel
    panel_type = (
        time_roles_panel.TimeRolesPanel if tier == "time" else xp_roles_panel.XpRolesPanel
    )
    panel = panel_type(MagicMock())
    panel._remove_threshold = AsyncMock()
    interaction = _interaction()
    with (
        patch.object(module.db, "get_role_thresholds", AsyncMock(return_value=[row])),
        patch.object(module, "PaginatedSelectView") as picker,
        patch.object(
            time_roles_panel.resources,
            "resolve_role",
            return_value=SimpleNamespace(id=11, name="Sky"),
        ),
    ):
        await panel.remove_btn.callback(interaction)

    _, options, remove = picker.call_args.args
    assert options[0].label == "Sky"
    assert "11" in options[0].description
    row["role_id"] = 22
    await remove(interaction, ["Blue"])
    panel._remove_threshold.assert_awaited_once_with(
        interaction, ["Blue"], picker.return_value, role_id=11, label="Sky"
    )


@pytest.mark.asyncio
async def test_clear_missing_rechecks_legacy_name_after_deferring():
    from views.roles import time_roles_panel as panel

    ctx = MagicMock()
    ctx.guild.roles = []
    view = panel.TimeRolesPanel(ctx)
    view.message = None
    row = {"role_id": None, "role_name": "Blue", "days_required": 3}

    async def defer(*_args, **_kwargs):
        ctx.guild.roles.append(SimpleNamespace(name=" blue "))
        return True

    with (
        patch.object(panel.db, "get_role_thresholds", AsyncMock(return_value=[row])),
        patch.object(panel, "safe_defer", defer),
        patch.object(panel.role_automation, "clear_time_threshold") as clear,
        patch.object(panel, "invalidate_xp_threshold_roles"),
    ):
        await view.clear_missing_btn.callback(_interaction())
    clear.assert_not_awaited()


def _created_role_form(monkeypatch, answer, role_id=321):
    from views.roles import creation_panel as panel

    interaction = _interaction()
    interaction.response.is_done.return_value = True
    interaction.guild.get_member.return_value = interaction.user
    interaction.guild.get_role.return_value = SimpleNamespace(id=321, name="New **name**")
    parent = MagicMock(children=[])
    parent.ctx.author = interaction.user
    parent.ctx.guild = interaction.guild
    parent.is_finished.return_value = False
    parent.lost_message.return_value = False
    modal = panel.RoleAutomationModal(parent.ctx, "Old", parent, role_id=role_id)
    modal.level_threshold = MagicMock(value="4")
    modal.auto_assign_enabled = MagicMock(value=answer)
    monkeypatch.setattr(panel, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(panel, "safe_edit", AsyncMock(return_value=True))
    monkeypatch.setattr(panel, "invalidate_xp_threshold_roles", MagicMock())
    monkeypatch.setattr(panel.role_automation, "set_xp_threshold", AsyncMock())
    return panel, interaction, modal, parent


@pytest.mark.parametrize(
    ("answer", "enabled"),
    [("nee", False), ("OFF", False), ("uit", False), ("false", False),
     ("ja", True), (" aan ", True), ("", True), ("yes", True)],
)
async def test_created_role_honours_xp_choices_and_uses_current_name(monkeypatch, answer, enabled):
    panel, i, modal, parent = _created_role_form(monkeypatch, answer)
    await modal.on_submit(i)
    i.guild.get_role.assert_called_once_with(321)
    panel.role_automation.set_xp_threshold.assert_awaited_once_with(
        guild_id=99, role_id=321, role_name="New **name**", level=4,
        actor_id=7, auto_assign=enabled,
    )
    receipt = panel.safe_edit.await_args.kwargs["content"]
    assert "New" in receipt and "Old" not in receipt
    assert ("is on" if enabled else "paused") in receipt
    parent.stop.assert_called_once()


@pytest.mark.parametrize("reason", ["typo", "missing_id", "namesake", "revoked", "closed", "defer"])
async def test_created_role_rechecks_before_saving_xp(monkeypatch, reason):
    panel, i, modal, parent = _created_role_form(
        monkeypatch, "yse" if reason == "typo" else "yes",
        role_id=None if reason == "missing_id" else 321,
    )
    i.guild.roles = [SimpleNamespace(name="Old", id=555)]

    async def defer(*args, **kwargs):
        if reason == "namesake":
            i.guild.get_role.return_value = None
        if reason == "closed":
            parent.is_finished.return_value = True
        if reason == "revoked":
            i.guild.get_member.return_value = None
        return reason != "defer"

    panel.safe_defer.side_effect = defer
    await modal.on_submit(i)
    panel.role_automation.set_xp_threshold.assert_not_awaited()
    panel.safe_edit.assert_not_awaited()
    if reason == "typo":
        assert "ja or nee" in i.response.send_message.await_args.args[0]
        assert i.response.send_message.await_args.kwargs["ephemeral"]
    elif reason != "defer":
        assert i.followup.send.await_args.kwargs["ephemeral"]


@pytest.mark.parametrize("failure", ["conflict", "storage", "receipt"])
async def test_created_role_private_recovery_never_exposes_exceptions(monkeypatch, failure):
    panel, i, modal, parent = _created_role_form(monkeypatch, "nee")
    save = panel.role_automation.set_xp_threshold
    if failure == "receipt":
        panel.safe_edit.return_value = False
    else:
        error = panel.ThresholdConflictError if failure == "conflict" else RuntimeError
        save.side_effect = error("private storage details")
    await modal.on_submit(i)
    save.assert_awaited_once()
    result = i.followup.send.await_args.kwargs
    assert result["ephemeral"] and "private storage details" not in result["content"]
    if failure == "receipt":
        assert "paused" in result["content"]
        parent.stop.assert_called_once()
    else:
        assert "XP Roles" in result["content"]
        parent.stop.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("match", [True, False])
async def test_bulk_cleanup_never_removes_name_only_rules(match):
    from views.roles import time_roles_panel as panel

    interaction = _interaction()
    interaction.guild.roles = [SimpleNamespace(name="Blue")] if match else []
    ctx = SimpleNamespace(guild=interaction.guild, author=interaction.user)
    row = {"role_id": None, "role_name": "Blue", "days_required": 3}
    with (
        patch.object(panel.db, "get_role_thresholds", AsyncMock(return_value=[row])),
        patch.object(panel, "safe_defer", AsyncMock(return_value=True)),
        patch.object(panel.role_automation, "clear_time_threshold", AsyncMock()) as clear,
    ):
        await panel.TimeRolesPanel(ctx).clear_missing_btn.callback(interaction)
    clear.assert_not_awaited()
    assert "Name only" in interaction.response.send_message.await_args.args[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("stop_after", [0, 1])
async def test_bulk_cleanup_rechecks_access_before_each_clear(stop_after):
    from views.roles import time_roles_panel as panel

    interaction = _interaction()
    ctx = SimpleNamespace(guild=interaction.guild, author=interaction.user)
    view = panel.TimeRolesPanel(ctx)
    view.message = None
    rows = [{"role_id": i, "role_name": str(i), "days_required": 3} for i in (11, 12)]
    interaction.guild.get_role.return_value = None
    interaction.guild.get_member.return_value = interaction.user
    cleared = []

    async def defer(*args, **kwargs):
        if not stop_after:
            interaction.guild.get_member.return_value = None
        return True

    async def clear(**kwargs):
        cleared.append(kwargs["role_id"])
        interaction.guild.get_member.return_value = None

    with (
        patch.object(panel.db, "get_role_thresholds", AsyncMock(return_value=rows)),
        patch.object(panel, "safe_defer", defer),
        patch.object(panel.role_automation, "clear_time_threshold", clear),
        patch("views.roles._helpers.safe_followup", AsyncMock()) as refused,
        patch.object(panel, "invalidate_xp_threshold_roles"),
    ):
        await view.clear_missing_btn.callback(interaction)
    assert cleared == [11][:stop_after]
    refused.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled", [True, False])
async def test_unlinked_xp_rule_preserves_saved_switch_in_explanation(enabled):
    from views.roles import xp_roles_panel as panel

    ctx = SimpleNamespace(guild=MagicMock(), author=MagicMock())
    row = dict(role_id=None, role_name="Blue", level_required=4, days_required=30, xp_auto_assign=enabled)
    with patch.object(panel.db, "get_role_thresholds", AsyncMock(return_value=[row])):
        embed = await panel.XpRolesPanel(ctx).build_embed()
    assert "paused, no role ID" in embed.description
    assert ("saved auto-assign on" if enabled else "saved auto-assign off") in embed.description
    assert "30 days" in embed.description


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["present", "offline", "during", "empty", "wrong", "error", "lost"])
async def test_bulk_cleanup_needs_positive_discord_absence(case):
    from views.roles import time_roles_panel as panel

    interaction = _interaction()
    guild = interaction.guild
    ctx = SimpleNamespace(guild=guild, author=interaction.user)
    guild.unavailable = case == "offline"
    guild.get_role.return_value = None
    guild.get_member.return_value = interaction.user
    rows = [dict(role_id=77, role_name="Lost", days_required=13)]

    async def fetch():
        if case == "error":
            raise OSError("network")
        if case == "empty":
            return []
        if case == "during":
            guild.unavailable = True
        if case == "lost":
            guild.get_member.return_value = None
        everyone = SimpleNamespace(id=guild.id, guild=guild)
        if case == "wrong":
            everyone.guild = MagicMock()
        if case == "present":
            return [everyone, SimpleNamespace(id=77, guild=guild)]
        return [everyone]

    guild.fetch_roles.side_effect = fetch
    with (
        patch.object(panel.db, "get_role_thresholds", AsyncMock(return_value=rows)),
        patch.object(panel, "safe_defer", AsyncMock(return_value=True)),
        patch.object(panel, "safe_followup", AsyncMock()),
        patch("views.roles._helpers.safe_followup", AsyncMock()),
        patch.object(panel.role_automation, "clear_time_threshold", AsyncMock()) as clear,
        patch.object(panel, "invalidate_xp_threshold_roles"),
    ):
        view = panel.TimeRolesPanel(ctx)
        view.message = None
        await view.clear_missing_btn.callback(interaction)
    clear.assert_not_awaited()
    assert guild.fetch_roles.await_count == int(case != "offline")


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["time", "xp"])
async def test_long_rule_summary_preserves_complete_rows_and_warns(kind):
    from views.roles import time_roles_panel, xp_roles_panel

    ctx = SimpleNamespace(guild=MagicMock(), author=MagicMock())
    panel = time_roles_panel.TimeRolesPanel if kind == "time" else xp_roles_panel.XpRolesPanel
    rows = [
        dict(role_id=None, role_name="🌙" * 95 + str(i), level_required=i,
             days_required=30, xp_auto_assign=True)
        for i in range(1, 26)
    ]
    with patch.object(time_roles_panel.db, "get_role_thresholds", AsyncMock(return_value=rows)):
        embed = await panel(ctx).build_embed()
    assert len(embed.description.encode("utf-16-le")) // 2 <= 4096
    lines = embed.description.splitlines()
    assert all("paused, no role ID" in line for line in lines[:-1])
    assert f"{len(rows) - len(lines) + 1} more rule(s)" in lines[-1]
    assert "Selecting a rule deletes it" in lines[-1]
