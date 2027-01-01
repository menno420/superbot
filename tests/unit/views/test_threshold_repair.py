"""Legacy rule review, authorization at commit, and one-shot receipts."""

from datetime import datetime, timedelta, timezone
from time import monotonic
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from services import threshold_repair as service
from views.roles import threshold_repair as ui


@pytest.fixture
def scenario(monkeypatch):
    guild = NS(id=40, owner_id=300, unavailable=False)
    role = NS(
        id=54,
        name="Harbor",
        guild=guild,
        position=5,
        managed=False,
        permissions=discord.Permissions.none(),
        is_default=lambda: False,
    )
    actor = NS(
        id=10,
        guild=guild,
        guild_permissions=discord.Permissions(administrator=True),
        top_role=NS(position=8),
        joined_at=datetime.now(timezone.utc),
        is_timed_out=lambda: False,
    )
    bot = NS(
        id=20,
        guild=guild,
        guild_permissions=discord.Permissions(manage_roles=True),
        top_role=NS(position=9),
    )
    guild.roles = [role]
    guild.me = bot
    guild.fetch_member = AsyncMock(side_effect={10: actor, 20: bot}.__getitem__)
    client = NS(fetch_guild=AsyncMock(return_value=guild), user=bot)
    row = dict(
        role_id=None,
        role_name="Old",
        days_required=30,
        level_required=5,
        xp_auto_assign=False,
        display_name=None,
        revision="v1",
        schedule_revision=frozenset({"v1", "v2"}),
    )

    async def write(*args, **kwargs):
        await kwargs["revalidate"]()

    save = AsyncMock(side_effect=write)
    audit = AsyncMock(return_value=True)
    invalidate = MagicMock()
    monkeypatch.setattr(service.roles, "link_reviewed_threshold", save)
    monkeypatch.setattr(service, "emit_audit_action", audit)
    monkeypatch.setattr(service, "invalidate_xp_threshold_roles", invalidate)
    return NS(**locals())


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [
        "admin",
        "bot",
        "above",
        "staff",
        "managed",
        "rename",
        "recreated",
        "rejoined",
        "guild",
        "actor",
        "permissions",
    ],
)
async def test_changes_after_preview_fail_closed(scenario, change):
    s = scenario
    review = await service.inspect_target(s.client, 40, 10, s.row, 54)
    if change == "admin":
        s.actor.guild_permissions.administrator = False
    if change == "bot":
        s.bot.guild_permissions.manage_roles = False
    if change == "above":
        s.role.position = 10
    if change == "staff":
        s.role.permissions.manage_roles = True
    if change == "managed":
        s.role.managed = True
    if change == "rename":
        s.role.name = "Changed"
    if change == "recreated":
        s.role.id = 55
    if change == "rejoined":
        s.actor.joined_at += timedelta(days=1)
    if change == "permissions":
        s.role.permissions.send_messages = True
    with pytest.raises(service.ReviewDeniedError):
        await service.confirm(
            s.client,
            review,
            guild_id=41 if change == "guild" else 40,
            actor_id=11 if change == "actor" else 10,
            deadline=monotonic() + 120,
        )
    s.audit.assert_not_awaited()
    s.invalidate.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("delivery", [True, False, None])
async def test_repair_keeps_both_tiers_and_reports_audit_loss(scenario, delivery):
    s = scenario
    review = await service.inspect_target(s.client, 40, 10, s.row, 54)
    if delivery is None:
        s.audit.side_effect = OSError()
    else:
        s.audit.return_value = delivery
    assert await service.confirm(
        s.client, review, guild_id=40, actor_id=10, deadline=monotonic() + 120
    ) is bool(delivery)
    assert s.client.fetch_guild.await_count == 2
    assert s.save.await_args.args == (40, "Old")
    kwargs = s.save.await_args.kwargs
    for field in (
        "days_required",
        "level_required",
        "xp_auto_assign",
        "display_name",
        "revision",
        "schedule_revision",
    ):
        assert kwargs[field] == s.row[field]
    assert kwargs["reviewed_role_id"] == 54
    assert s.audit.await_args.kwargs["actor_id"] == 10
    s.invalidate.assert_called_once_with(40)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "end", ["success", "cancel", "stale", "offline", "expired", "lost", "timeout"]
)
async def test_one_shot_private_flow(monkeypatch, scenario, end):
    s = scenario
    panel = NS(ctx=NS(guild=s.guild, author=s.actor))
    interaction = NS(
        guild_id=40,
        guild=s.guild,
        user=s.actor,
        client=s.client,
        message=NS(flags=NS(ephemeral=True)),
        edit_original_response=AsyncMock(),
    )
    monkeypatch.setattr(ui, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(
        ui,
        "threshold_access",
        AsyncMock(side_effect=lambda i, p, v: not v.is_finished()),
    )
    monkeypatch.setattr(
        ui.roles, "get_reviewable_thresholds", AsyncMock(return_value=[])
    )
    follow = AsyncMock()
    monkeypatch.setattr(ui._review_response, "safe_followup", follow)
    sibling = dict(s.row, role_name="Already linked", role_id=100)
    flow = ui._ReviewFlow(panel, [sibling, s.row])
    await flow.pick_rule(interaction, ["0"])
    pick = interaction.edit_original_response.await_args.kwargs["view"]
    await pick.pick_role(interaction, 54)
    args = interaction.edit_original_response.await_args.kwargs
    assert (
        "Set different days in Time Roles" in args["content"]
        and "30 days" in args["content"]
        and "level 5" in args["content"]
        and "54" in args["content"]
        and "Role permissions · None" in args["content"]
        and "channel overrides" in args["content"]
    )
    view = args["view"]
    s.save.assert_not_awaited()
    if end == "cancel":
        await view.cancel.callback(interaction)
    if end == "expired":
        view.deadline = 0
    if end == "stale":
        s.save.side_effect = ui.roles.ThresholdConflictError("Rule changed")
    if end == "offline":
        s.save.side_effect = RuntimeError("private database detail")
    if end == "lost":
        interaction.edit_original_response.side_effect = discord.HTTPException(
            NS(status=500, reason="lost"), "lost"
        )
    if end == "timeout":
        interaction.edit_original_response.side_effect = TimeoutError()
    await view.confirm.callback(interaction)
    await view.confirm.callback(interaction)
    assert s.save.await_count == int(end not in ("cancel", "expired"))
    assert s.audit.await_count == int(end in ("success", "lost", "timeout"))
    if end in ("lost", "timeout"):
        assert follow.await_args.kwargs["ephemeral"]
        assert "Linked" in follow.await_args.args[1]
    else:
        content = interaction.edit_original_response.await_args.kwargs["content"]
        assert "private database detail" not in content
        assert {
            "success": "Linked",
            "cancel": "Cancelled",
            "expired": "expired",
            "stale": "Rule changed",
            "offline": "before retrying",
        }[end] in content


@pytest.mark.parametrize("matches", [0, 1, 2])
def test_name_matches_only_explain(scenario, matches):
    s = scenario
    s.guild.roles = [s.role] * matches
    row = dict(s.row, role_name="Harbor", days_required=0, level_required=None)
    assert ("No name", "One name", "Several roles")[matches] in ui._explain(
        s.guild, row
    )
    assert ui._settings(row) == "0 days"


@pytest.mark.asyncio
async def test_expiry_during_wait_rolls_back(monkeypatch, scenario):
    s = scenario
    review = await service.inspect_target(s.client, 40, 10, s.row, 54)
    clock = [4.0]
    monkeypatch.setattr(service, "monotonic", lambda: clock[0])

    async def delayed(*args, **kwargs):
        clock[0] = 125.0
        await kwargs["revalidate"]()

    s.save.side_effect = delayed
    with pytest.raises(service.ReviewDeniedError, match="expired"):
        await service.confirm(s.client, review, guild_id=40, actor_id=10, deadline=124)
    s.audit.assert_not_awaited()
    s.invalidate.assert_not_called()


@pytest.mark.asyncio
async def test_duplicate_role_names_across_pages_use_ids(monkeypatch, scenario):
    s = scenario
    s.guild.roles += [
        NS(id=i, name="Harbor", is_default=lambda: False) for i in range(100, 126)
    ]
    panel = NS(ctx=NS(guild=s.guild, author=s.actor))
    callback = AsyncMock()
    monkeypatch.setattr(ui._ReviewFlow, "pick_role", callback)
    view = ui._ReviewFlow(panel, [s.row], row=s.row)
    select = next(c for c in view.children if isinstance(c, discord.ui.Select))
    assert "54" in select.options[0].description
    interaction = NS(response=NS(edit_message=AsyncMock()))
    button = next(
        c
        for c in view.children
        if isinstance(c, discord.ui.Button) and c.row == 1 and not c.disabled
    )
    await button.callback(interaction)
    select = next(c for c in view.children if isinstance(c, discord.ui.Select))
    assert "125" in select.options[-1].description
    monkeypatch.setattr(type(select), "values", property(lambda self: ["125"]))
    await select.callback(interaction)
    callback.assert_awaited_once_with(interaction, 125)


def test_ties_distinguish_xp_only_rows_and_disabled_rewards(scenario):
    xp = dict(scenario.row, days_required=0, xp_auto_assign=True)
    other = dict(xp, role_name="Another", role_id=55)
    assert "Single-role mode" in ui._tie_warning([xp, other], xp)
    assert "same day" not in ui._tie_warning([xp, other], xp)
    other["xp_auto_assign"] = False
    assert not ui._tie_warning([xp, other], xp)


@pytest.mark.asyncio
async def test_time_planner_only_awards_explicitly_linked_role(scenario):
    s = scenario
    now = datetime.now(timezone.utc)
    s.guild.members = [
        NS(id=88, display_name="Member", joined_at=now - timedelta(days=35), roles=[])
    ]
    s.guild.roles.append(NS(id=99, name="Old"))

    def plans():
        schedule = ui.role_automation.time_thresholds_from_rows([s.row])
        return ui.role_automation.compute_assignments(
            s.guild,
            ui.role_automation.linked_time_tiers(schedule),
            time_schedule=schedule,
            now=now,
        )

    assert not plans()
    review = await service.inspect_target(s.client, 40, 10, s.row, 54)

    async def commit(*args, **kwargs):
        await kwargs["revalidate"]()
        s.row["role_id"] = kwargs["reviewed_role_id"]

    s.save.side_effect = commit
    await service.confirm(
        s.client, review, guild_id=40, actor_id=10, deadline=monotonic() + 120
    )
    assert [plan.add_role_id for plan in plans()] == [54]


async def test_role_confirmation_explains_permissions_and_creation():
    from views.roles.creation_panel import RoleCreateModal, RoleCreatePanel

    flags = discord.Permissions(send_messages=True)
    assert ui._permissions(flags.value) == "send messages"
    assert "more" in ui._permissions(discord.Permissions.all().value)
    assert "Unknown" in ui._permissions(1 << 60)
    assert "Unknown" in ui._permissions(flags.value | (1 << 60))
    preset = NS(pending_name=None, pending_color_label="Default", pending_hoist=False)
    description = RoleCreatePanel.build_embed(preset).description
    assert "Submit creates the role immediately" in description
    assert "Submit to create" in RoleCreateModal(NS()).title
