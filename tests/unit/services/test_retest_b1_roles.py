"""2026-12-21 re-test, batch B1 (roles): regression tests.

* #6  a self-pick supersedes a temporary grant, so the expiry sweep can't
      later remove a role the member picked again after the deadline;
* #7  time tiers come from one helper, and a role that is both an XP and a
      time reward is granted by days but never stripped on time grounds;
* B1.1 empty role pickers explain why and give a next step.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from services import reaction_role_service, role_automation, role_grants_service
from utils import role_feasibility as rf
from views.roles.management_panel import explain_no_roles

# --- #6 temp grant superseded by a self-pick -------------------------------


class _Role:
    def __init__(self, rid: int, position: int = 1) -> None:
        self.id = rid
        self.position = position
        self.name = f"R{rid}"
        self.managed = False

    def is_default(self) -> bool:
        return False


class _Guild:
    def __init__(self, roles: list[_Role]) -> None:
        self.id = 1
        self._roles = {r.id: r for r in roles}
        self.me = SimpleNamespace(
            top_role=_Role(999, position=100),
            guild_permissions=SimpleNamespace(manage_roles=True),
        )

    def get_role(self, rid: int):
        return self._roles.get(rid)


@pytest.mark.asyncio
async def test_self_pick_add_supersedes_temp_grant():
    guild = _Guild([_Role(10), _Role(20)])
    member = SimpleNamespace(id=5, roles=[], add_roles=AsyncMock(), remove_roles=AsyncMock())
    with (
        patch.object(reaction_role_service, "_record_pickups", new=AsyncMock()),
        patch.object(role_grants_service.grants_db, "remove", new=AsyncMock()) as rm,
    ):
        out = await reaction_role_service._apply(
            member, to_add=(20,), to_remove=(), guild=guild
        )
    assert out.added == (20,)
    rm.assert_awaited_once_with(1, 5, 20)


@pytest.mark.asyncio
async def test_self_pick_remove_also_supersedes_temp_grant():
    held = _Role(20)
    guild = _Guild([_Role(10), held])
    member = SimpleNamespace(id=5, roles=[held], add_roles=AsyncMock(), remove_roles=AsyncMock())
    with (
        patch.object(reaction_role_service, "_record_pickups", new=AsyncMock()),
        patch.object(role_grants_service.grants_db, "remove", new=AsyncMock()) as rm,
    ):
        await reaction_role_service._apply(
            member, to_add=(10,), to_remove=(20,), guild=guild
        )
    removed = {c.args for c in rm.await_args_list}
    assert removed == {(1, 5, 10), (1, 5, 20)}


@pytest.mark.asyncio
async def test_supersede_never_raises_on_db_error():
    with patch.object(
        role_grants_service.grants_db, "remove", new=AsyncMock(side_effect=RuntimeError)
    ):
        await role_grants_service.supersede_grants(1, 5, (20,))


# --- #7 time tiers ------------------------------------------------------------


def test_time_thresholds_skip_xp_only_rows_keep_xp_plus_time():
    rows = [
        {"role_name": "Ocean", "days_required": 0, "xp_auto_assign": True, "level_required": 2},
        {"role_name": "Regular", "days_required": 30, "xp_auto_assign": True, "level_required": 10},
        {"role_name": "Sunset", "days_required": 3, "xp_auto_assign": False},
        {"role_name": "Member", "days_required": 0, "xp_auto_assign": False},
    ]
    tiers = role_automation.time_thresholds_from_rows(rows)
    by_name = {t.role_name: t for t in tiers}
    assert set(by_name) == {"Regular", "Sunset", "Member"}
    assert by_name["Regular"].also_xp_reward is True
    assert by_name["Sunset"].also_xp_reward is False


def _member(mid: int, roles, days: int):
    return SimpleNamespace(
        id=mid,
        display_name=f"m{mid}",
        roles=list(roles),
        joined_at=datetime.now(tz=timezone.utc) - timedelta(days=days),
        bot=False,
    )


def test_xp_plus_time_role_is_granted_by_days():
    regular = SimpleNamespace(id=30, name="Regular", position=1)
    m = _member(1, [], days=31)
    guild = SimpleNamespace(id=1, roles=[regular], members=[m], me=None)
    tiers = role_automation.time_thresholds_from_rows(
        [{"role_name": "Regular", "role_id": 30, "days_required": 30, "xp_auto_assign": True}]
    )
    plans = role_automation.compute_assignments(guild, tiers)
    assert len(plans) == 1 and plans[0].add_role_id == 30


def test_xp_earned_role_is_not_stripped_before_its_day_count():
    regular = SimpleNamespace(id=30, name="Regular", position=1)
    m = _member(1, [regular], days=5)  # earned by level, only 5 days in
    guild = SimpleNamespace(id=1, roles=[regular], members=[m], me=None)
    tiers = role_automation.time_thresholds_from_rows(
        [{"role_name": "Regular", "role_id": 30, "days_required": 30, "xp_auto_assign": True}]
    )
    plans = role_automation.compute_assignments(guild, tiers)
    assert all(p.remove_role_ids == () for p in plans)


def test_plain_time_role_is_still_removed_when_unearned():
    sunset = SimpleNamespace(id=40, name="Sunset", position=1)
    m = _member(1, [sunset], days=1)
    guild = SimpleNamespace(id=1, roles=[sunset], members=[m], me=None)
    tiers = role_automation.time_thresholds_from_rows(
        [{"role_name": "Sunset", "role_id": 40, "days_required": 3, "xp_auto_assign": False}]
    )
    plans = role_automation.compute_assignments(guild, tiers)
    assert plans and plans[0].remove_role_ids == (40,)


# --- B1.1 empty pickers explain themselves ------------------------------------


def test_empty_picker_names_reason_and_next_step():
    excluded = [
        rf.RoleFeasibility(1, "@everyone", False, rf.EVERYONE, "x"),
        rf.RoleFeasibility(2, "Admin", False, rf.ABOVE_BOT, "above my highest role — I can't manage it"),
    ]
    text = explain_no_roles("edit", excluded)
    assert "No roles you can edit" in text
    assert "Server Settings → Roles" in text
    assert "@everyone" not in text


def test_empty_picker_with_no_roles_points_at_create():
    text = explain_no_roles("delete", [rf.RoleFeasibility(1, "@everyone", False, rf.EVERYONE, "x")])
    assert "Create" in text


# --- B1.5 the reaction-role picker skips command messages ----------------------


def test_command_messages_are_not_reaction_role_targets():
    from views.roles.reaction_panel import _is_command_message

    human = SimpleNamespace(bot=False)
    bot = SimpleNamespace(bot=True)
    assert _is_command_message(SimpleNamespace(author=human, content="!reactroles"))
    assert not _is_command_message(SimpleNamespace(author=human, content="Pick a colour"))
    assert not _is_command_message(SimpleNamespace(author=bot, content="!rank card"))


# --- B1.2 / B1.3 Role Hub lists every role kind --------------------------------


def test_role_hub_offers_self_roles_and_temp_roles():
    from cogs.role_cog import RoleHubPanelView, _build_role_hub_embed

    embed = _build_role_hub_embed()
    text = " ".join(f"{f.name} {f.value}" for f in embed.fields) + (embed.description or "")
    for kind in ("Self-Roles", "Reaction Roles", "Temp Roles", "XP Roles", "Time Roles"):
        assert kind in text, kind
    assert "new members" in (embed.footer.text or "")
    ids = {getattr(c, "custom_id", None) for c in RoleHubPanelView().children}
    assert {"role:selfroles", "role:temp"} <= ids


def test_temp_grant_embed_shows_missing_choices():
    from views.roles.temp_role_grant import DURATIONS, build_temp_grant_embed

    embed = build_temp_grant_embed(None, None, None)
    assert all("not chosen" in f.value for f in embed.fields)
    assert ("1 day", 86400) in DURATIONS
