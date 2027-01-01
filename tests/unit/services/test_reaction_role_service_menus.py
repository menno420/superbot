"""Tests for the PR 2 role-menu methods of services.reaction_role_service.

(PR 1's emoji-binding methods are covered by ``test_reaction_role_service.py``.)
Covers, CI-safe with no DB: server-side mode enforcement (normal / unique /
verify / max_roles) for both the button (``toggle_role``) and dropdown
(``apply_selection``) surfaces, and that menu *config* changes emit
``audit.action_recorded`` while member self-assignment does not.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord
import pytest

from services import reaction_role_service as svc

# ---------------------------------------------------------------------------
# Minimal Discord fakes (positions chosen so the bot can manage every role)
# ---------------------------------------------------------------------------


class FakeRole:
    def __init__(self, rid: int, *, position: int = 1, name: str = "Role") -> None:
        self.id = rid
        self.position = position
        self.name = name
        self.managed = False

    def is_default(self) -> bool:
        return False

    @property
    def mention(self) -> str:
        return f"<@&{self.id}>"


class FakeMember:
    def __init__(self, roles: list[FakeRole]) -> None:
        self.id = 5
        self.joined_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.roles = roles
        self.add_roles = AsyncMock()
        self.remove_roles = AsyncMock()


class FakeGuild:
    def __init__(self, roles: list[FakeRole]) -> None:
        self.id = 1
        self._roles = {r.id: r for r in roles}
        # Bot top-role well above the menu roles → everything is manageable.
        self.me = SimpleNamespace(
            top_role=FakeRole(99999, position=100, name="Bot"),
            guild_permissions=SimpleNamespace(manage_roles=True),
        )

    def get_member(self, uid: int) -> FakeMember | None:
        return None

    def get_role(self, rid: int) -> FakeRole | None:
        return self._roles.get(rid)


def _menu(mode: str = "normal", max_roles: int = 0) -> dict:
    return {
        "guild_id": 1,
        "menu_id": 1,
        "mode": mode,
        "max_roles": max_roles,
        "style": "dropdown",
    }


def _patch_menu(menu: dict, option_ids: list[int]):
    return patch.object(
        svc.menus_db, "get_selection", new=AsyncMock(return_value={**menu, "role_ids": option_ids})
    )


# ---------------------------------------------------------------------------
# toggle_role — the button surface
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("button", [True, False])
async def test_pick_from_previous_membership_is_ignored(button):
    role = FakeRole(10)
    guild = FakeGuild([role])
    previous = FakeMember([])
    previous.joined_at = datetime.now(timezone.utc) - timedelta(days=1)
    current = FakeMember([role])
    current.joined_at = datetime.now(timezone.utc)
    guild.fetch_member = AsyncMock(return_value=current)
    with _patch_menu(_menu(), [role.id]):
        if button:
            outcome = await svc.toggle_role(
                menu_id=1, member=previous, guild=guild, clicked_role_id=role.id
            )
        else:
            outcome = await svc.apply_selection(
                menu_id=1, member=previous, guild=guild, selected_ids=[]
            )
    assert not outcome.changed and "Membership changed" in outcome.note
    current.add_roles.assert_not_awaited()
    current.remove_roles.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("button", [True, False])
@pytest.mark.parametrize("held", [True, False])
@pytest.mark.parametrize("joined", [None, datetime(2026, 1, 1)])
async def test_matching_unverified_joins_never_change_menu_roles(
    monkeypatch, button, held, joined
):
    role = FakeRole(10)
    guild = FakeGuild([role])
    original = FakeMember([])
    current = FakeMember([role] if held else [])
    original.joined_at = current.joined_at = joined
    guild.fetch_member = AsyncMock(return_value=current)
    retire, count = AsyncMock(), AsyncMock()
    monkeypatch.setattr("services.role_grants_service.supersede_grants", retire)
    monkeypatch.setattr(svc, "_record_pickups", count)
    with _patch_menu(_menu(), [role.id]):
        if button:
            outcome = await svc.toggle_role(
                menu_id=1, member=original, guild=guild, clicked_role_id=role.id
            )
        else:
            outcome = await svc.apply_selection(
                menu_id=1, member=original, guild=guild,
                selected_ids=[] if held else [role.id],
            )
    assert not outcome.changed and "membership" in outcome.note.lower()
    current.add_roles.assert_not_awaited()
    current.remove_roles.assert_not_awaited()
    retire.assert_not_awaited()
    count.assert_not_awaited()


@pytest.mark.asyncio
async def test_toggle_adds_role_when_absent():
    guild = FakeGuild([FakeRole(10), FakeRole(20)])
    member = FakeMember(roles=[])
    guild.fetch_member = AsyncMock(return_value=member)
    stored_menu = _patch_menu(_menu("normal"), [10, 20])
    with stored_menu:
        out = await svc.toggle_role(
            menu_id=1,
            member=member,
            guild=guild,
            clicked_role_id=10,
        )
    assert out.added == (10,)
    assert out.removed == ()
    member.add_roles.assert_awaited_once()


@pytest.mark.asyncio
async def test_toggle_removes_role_when_held():
    held = FakeRole(10)
    guild = FakeGuild([held, FakeRole(20)])
    member = FakeMember(roles=[held])
    guild.fetch_member = AsyncMock(return_value=member)
    stored_menu = _patch_menu(_menu("normal"), [10, 20])
    with stored_menu:
        out = await svc.toggle_role(
            menu_id=1,
            member=member,
            guild=guild,
            clicked_role_id=10,
        )
    assert out.removed == (10,)
    assert out.added == ()
    member.remove_roles.assert_awaited_once()


@pytest.mark.asyncio
async def test_toggle_unique_clears_sibling():
    a, b = FakeRole(10), FakeRole(20)
    guild = FakeGuild([a, b])
    member = FakeMember(roles=[a])  # already holds the sibling
    guild.fetch_member = AsyncMock(return_value=member)
    stored_menu = _patch_menu(_menu("unique"), [10, 20])
    with stored_menu:
        out = await svc.toggle_role(
            menu_id=1,
            member=member,
            guild=guild,
            clicked_role_id=20,
        )
    assert out.added == (20,)
    assert out.removed == (10,)  # sibling cleared


@pytest.mark.asyncio
async def test_toggle_verify_never_removes():
    held = FakeRole(10)
    guild = FakeGuild([held])
    member = FakeMember(roles=[held])
    guild.fetch_member = AsyncMock(return_value=member)
    stored_menu = _patch_menu(_menu("verify"), [10])
    with stored_menu:
        out = await svc.toggle_role(
            menu_id=1,
            member=member,
            guild=guild,
            clicked_role_id=10,
        )
    assert out.added == ()
    assert out.removed == ()
    assert "verify" in out.note.lower()
    member.remove_roles.assert_not_awaited()


@pytest.mark.asyncio
async def test_toggle_max_roles_blocks_extra_pick():
    a, b = FakeRole(10), FakeRole(20)
    guild = FakeGuild([a, b])
    member = FakeMember(roles=[a])  # already at the cap of 1
    guild.fetch_member = AsyncMock(return_value=member)
    stored_menu = _patch_menu(_menu("normal", max_roles=1), [10, 20])
    with stored_menu:
        out = await svc.toggle_role(
            menu_id=1,
            member=member,
            guild=guild,
            clicked_role_id=20,
        )
    assert out.added == ()
    assert out.blocked == (20,)
    member.add_roles.assert_not_awaited()


@pytest.mark.asyncio
async def test_toggle_unknown_role_is_rejected():
    guild = FakeGuild([FakeRole(10)])
    member = FakeMember(roles=[])
    guild.fetch_member = AsyncMock(return_value=member)
    stored_menu = _patch_menu(_menu("normal"), [10])
    with stored_menu:
        out = await svc.toggle_role(
            menu_id=1,
            member=member,
            guild=guild,
            clicked_role_id=999,
        )
    assert not out.changed
    member.add_roles.assert_not_awaited()


# ---------------------------------------------------------------------------
# apply_selection — the dropdown surface
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_apply_selection_reconciles_add_and_remove():
    a, b, c = FakeRole(10), FakeRole(20), FakeRole(30)
    guild = FakeGuild([a, b, c])
    member = FakeMember(roles=[a])  # holds A
    guild.fetch_member = AsyncMock(return_value=member)
    stored_menu = _patch_menu(_menu("normal"), [10, 20, 30])
    with stored_menu:
        out = await svc.apply_selection(
            menu_id=1,
            member=member,
            guild=guild,
            selected_ids=[20, 30],
        )
    assert set(out.added) == {20, 30}
    assert out.removed == (10,)  # A deselected


@pytest.mark.asyncio
async def test_apply_selection_verify_only_adds():
    a, b = FakeRole(10), FakeRole(20)
    guild = FakeGuild([a, b])
    member = FakeMember(roles=[a])
    guild.fetch_member = AsyncMock(return_value=member)
    stored_menu = _patch_menu(_menu("verify"), [10, 20])
    with stored_menu:
        out = await svc.apply_selection(
            menu_id=1,
            member=member,
            guild=guild,
            selected_ids=[20],
        )
    assert out.added == (20,)
    assert out.removed == ()  # verify never removes the held role


@pytest.mark.asyncio
async def test_apply_selection_unique_rejects_multiple():
    a, b = FakeRole(10), FakeRole(20)
    guild = FakeGuild([a, b])
    member = FakeMember(roles=[])
    guild.fetch_member = AsyncMock(return_value=member)
    stored_menu = _patch_menu(_menu("unique"), [10, 20])
    with stored_menu:
        out = await svc.apply_selection(
            menu_id=1,
            member=member,
            guild=guild,
            selected_ids=[10, 20],
        )
    assert "one role" in out.note
    member.add_roles.assert_not_awaited()
    member.remove_roles.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("old_button", [True, False])
async def test_same_post_changed_style_rejects_previous_control(old_button):
    a, b = FakeRole(10), FakeRole(20)
    guild = FakeGuild([a, b])
    member = FakeMember([a])
    guild.fetch_member = AsyncMock(return_value=member)
    style = "dropdown" if old_button else "button"
    menu = dict(_menu("unique"), channel_id=2, message_id=3, style=style)
    with _patch_menu(menu, [10, 20]):
        if old_button:
            out = await svc.toggle_role(
                menu_id=1, member=member, guild=guild, clicked_role_id=20,
                channel_id=2, message_id=3,
            )
        else:
            out = await svc.apply_selection(
                menu_id=1, member=member, guild=guild, selected_ids=[20],
                channel_id=2, message_id=3,
            )
    assert "out of date" in out.note
    member.add_roles.assert_not_awaited()
    member.remove_roles.assert_not_awaited()


# ---------------------------------------------------------------------------
# Config writes are audited; member assignment is not
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_menu_emits_audit_and_validates():
    with (
        patch.object(svc.pool, "transaction", return_value=nullcontext(object())),
        patch.object(
            svc.menus_db,
            "create_menu",
            new=AsyncMock(return_value=7),
        ) as create,
        patch.object(svc.menus_db, "replace_options", new=AsyncMock()) as setopts,
        patch(
            "services.audit_events.emit_audit_action",
            new=AsyncMock(return_value=True),
        ) as audit,
    ):
        menu_id = await svc.create_menu(
            guild_id=1,
            channel_id=2,
            title="Roles",
            description=None,
            style="bogus",  # invalid → coerced
            mode="weird",  # invalid → coerced
            max_roles=-5,  # clamped to 0
            options=[svc.RoleOption(10), svc.RoleOption(20)],
            actor_id=99,
        )
    assert menu_id == 7
    setopts.assert_awaited_once()
    assert create.await_args.kwargs["conn"] is setopts.await_args.kwargs["conn"]
    # invalid style/mode coerced; negative limit clamped.
    assert create.await_args.kwargs["style"] == "dropdown"
    assert create.await_args.kwargs["mode"] == "normal"
    assert create.await_args.kwargs["max_roles"] == 0
    audit.assert_awaited_once()
    kw = audit.await_args.kwargs
    assert kw["subsystem"] == "role"
    assert kw["mutation_type"] == "create_role_menu"
    assert kw["target"] == "role_menu:7"
    assert kw["guild_id"] == 1
    assert kw["actor_id"] == 99


@pytest.mark.asyncio
async def test_create_menu_threads_card_fields_to_db():
    """Banner-card fields (PR 6, §4.6d) pass through create → db, blanks → None."""
    with (
        patch.object(svc.pool, "transaction", return_value=nullcontext(object())),
        patch.object(
            svc.menus_db,
            "create_menu",
            new=AsyncMock(return_value=8),
        ) as create,
        patch.object(svc.menus_db, "replace_options", new=AsyncMock()),
        patch(
            "services.audit_events.emit_audit_action",
            new=AsyncMock(return_value=True),
        ),
    ):
        await svc.create_menu(
            guild_id=1,
            channel_id=2,
            title="Roles",
            description=None,
            style="dropdown",
            mode="normal",
            max_roles=0,
            options=[svc.RoleOption(10)],
            card_template="banner",
            card_text="Choose below",
            actor_id=99,
        )
        await svc.create_menu(
            guild_id=1,
            channel_id=2,
            title="Roles",
            description=None,
            style="dropdown",
            mode="normal",
            max_roles=0,
            options=[svc.RoleOption(10)],
            card_template="",  # blank coerced to None (no card)
            card_text="",
            actor_id=99,
        )
    assert create.await_args_list[0].kwargs["card_template"] == "banner"
    assert create.await_args_list[0].kwargs["card_text"] == "Choose below"
    assert create.await_args_list[1].kwargs["card_template"] is None
    assert create.await_args_list[1].kwargs["card_text"] is None


@pytest.mark.asyncio
async def test_update_menu_threads_card_fields_to_db():
    with (
        patch.object(svc.pool, "transaction", return_value=nullcontext(object())),
        patch.object(
            svc.menus_db,
            "get_menu",
            new=AsyncMock(
                return_value={
                    "title": "T",
                    "style": "dropdown",
                    "mode": "normal",
                    "max_roles": 0,
                },
            ),
        ),
        patch.object(svc.menus_db, "get_options", new=AsyncMock(return_value=[])),
        patch.object(svc.menus_db, "update_menu", new=AsyncMock()) as update,
        patch.object(svc.menus_db, "replace_options", new=AsyncMock()),
        patch(
            "services.audit_events.emit_audit_action",
            new=AsyncMock(return_value=True),
        ),
    ):
        await svc.update_menu(
            menu_id=5,
            guild_id=1,
            title="Roles",
            description=None,
            style="dropdown",
            mode="normal",
            max_roles=0,
            options=[svc.RoleOption(10)],
            card_template="gradient",
            card_text=None,
            actor_id=99,
        )
    assert update.await_args.kwargs["card_template"] == "gradient"
    assert update.await_args.kwargs["card_text"] is None


@pytest.mark.asyncio
async def test_create_menu_threads_show_counts_to_db():
    """The sign-up-counter flag passes through create → db (default False)."""
    with (
        patch.object(svc.pool, "transaction", return_value=nullcontext(object())),
        patch.object(
            svc.menus_db,
            "create_menu",
            new=AsyncMock(return_value=8),
        ) as create,
        patch.object(svc.menus_db, "replace_options", new=AsyncMock()),
        patch(
            "services.audit_events.emit_audit_action",
            new=AsyncMock(return_value=True),
        ) as audit,
    ):
        await svc.create_menu(
            guild_id=1,
            channel_id=2,
            title="RSVP",
            description=None,
            style="button",
            mode="unique",
            max_roles=0,
            options=[svc.RoleOption(10)],
            show_counts=True,
            actor_id=99,
        )
        await svc.create_menu(
            guild_id=1,
            channel_id=2,
            title="Plain",
            description=None,
            style="dropdown",
            mode="normal",
            max_roles=0,
            options=[svc.RoleOption(10)],
            actor_id=99,
        )
    assert create.await_args_list[0].kwargs["show_counts"] is True
    assert create.await_args_list[1].kwargs["show_counts"] is False
    # The audit summary records that counts are on for the first menu.
    assert "counts" in audit.await_args_list[0].kwargs["new_value"]
    assert "counts" not in audit.await_args_list[1].kwargs["new_value"]


@pytest.mark.asyncio
async def test_update_menu_threads_show_counts_to_db():
    with (
        patch.object(svc.pool, "transaction", return_value=nullcontext(object())),
        patch.object(
            svc.menus_db,
            "get_menu",
            new=AsyncMock(
                return_value={
                    "title": "T",
                    "style": "dropdown",
                    "mode": "normal",
                    "max_roles": 0,
                    "show_counts": False,
                },
            ),
        ),
        patch.object(svc.menus_db, "get_options", new=AsyncMock(return_value=[])),
        patch.object(svc.menus_db, "update_menu", new=AsyncMock()) as update,
        patch.object(svc.menus_db, "replace_options", new=AsyncMock()),
        patch(
            "services.audit_events.emit_audit_action",
            new=AsyncMock(return_value=True),
        ),
    ):
        await svc.update_menu(
            menu_id=5,
            guild_id=1,
            title="RSVP",
            description=None,
            style="button",
            mode="unique",
            max_roles=0,
            options=[svc.RoleOption(10)],
            show_counts=True,
            actor_id=99,
        )
    assert update.await_args.kwargs["show_counts"] is True


@pytest.mark.asyncio
async def test_delete_menu_emits_audit():
    with (
        patch.object(
            svc.menus_db,
            "get_menu",
            new=AsyncMock(return_value={"menu_id": 5, "title": "Old"}),
        ),
        patch.object(svc.menus_db, "delete_menu", new=AsyncMock()) as delete,
        patch(
            "services.audit_events.emit_audit_action",
            new=AsyncMock(return_value=True),
        ) as audit,
    ):
        await svc.delete_menu(menu_id=5, guild_id=1, actor_id=99)
    delete.assert_awaited_once_with(5)
    kw = audit.await_args.kwargs
    assert kw["mutation_type"] == "delete_role_menu"
    assert kw["new_value"] is None


@pytest.mark.asyncio
async def test_toggle_does_not_emit_audit():
    """Member self-assignment is high-volume + opt-in — never auto-audited (§9)."""
    guild = FakeGuild([FakeRole(10)])
    member = FakeMember(roles=[])
    guild.fetch_member = AsyncMock(return_value=member)
    stored_menu = _patch_menu(_menu("normal"), [10])
    with stored_menu, patch("services.audit_events.emit_audit_action") as audit:
        await svc.toggle_role(menu_id=1, member=member, guild=guild, clicked_role_id=10)
    audit.assert_not_called()


@pytest.mark.asyncio
async def test_set_menu_location_passes_through_without_audit():
    """Repost records the new channel + message; config is unchanged → no audit."""
    with (
        patch.object(svc.menus_db, "set_menu_location", new=AsyncMock()) as loc,
        patch("services.audit_events.emit_audit_action") as audit,
    ):
        await svc.set_menu_location(
            7, 222, 333, guild_id=1, expected_channel_id=111, expected_message_id=123
        )
    loc.assert_awaited_once_with(
        7, 222, 333, guild_id=1, expected_channel_id=111, expected_message_id=123
    )
    audit.assert_not_called()


# ---------------------------------------------------------------------------
# Colour-role auto-create (owner direction, 2026-06-21)
# ---------------------------------------------------------------------------

# Opaque colour sentinels — RoleLifecycleService.apply is mocked, so colours just
# pass through and are compared by identity.
_PRIMARY = object()
_SECONDARY = object()
_TERTIARY = object()


def test_supports_role_gradients_matches_feature_variants():
    assert svc.supports_role_gradients(
        SimpleNamespace(features=["ENHANCED_ROLE_COLORS"]),
    )
    # Defensive substring match survives a rollout rename.
    assert svc.supports_role_gradients(
        SimpleNamespace(features=["GUILD_ROLE_COLOURS_X"]),
    )
    assert not svc.supports_role_gradients(SimpleNamespace(features=["COMMUNITY"]))
    assert not svc.supports_role_gradients(SimpleNamespace(features=[]))


def _applied(target_id: int) -> SimpleNamespace:
    return SimpleNamespace(
        applied=[SimpleNamespace(target_id=target_id)],
        first_error="",
    )


def _failed(status: int) -> SimpleNamespace:
    return SimpleNamespace(
        applied=[], failed=[SimpleNamespace(http_status=status)], first_error="rejected"
    )


@pytest.mark.asyncio
async def test_ensure_color_role_reuses_existing_same_name_role():
    guild = SimpleNamespace(id=1, features=[])
    with patch(
        "core.runtime.resources.resolve_role",
        return_value=SimpleNamespace(id=555),
    ):
        role_id, created, note = await svc.ensure_color_role(
            guild,
            name="Red",
            color=_PRIMARY,
            actor=SimpleNamespace(id=9),
        )
    assert (role_id, created, note) == (555, False, "")


@pytest.mark.asyncio
async def test_ensure_color_role_creates_solid_when_no_gradient():
    guild = SimpleNamespace(id=1, features=[])
    apply_mock = AsyncMock(return_value=_applied(777))
    with (
        patch("core.runtime.resources.resolve_role", return_value=None),
        patch(
            "services.role_lifecycle_service.RoleLifecycleService.apply",
            new=apply_mock,
        ),
    ):
        role_id, created, _ = await svc.ensure_color_role(
            guild,
            name="Sunset",
            color=_PRIMARY,
            actor=SimpleNamespace(id=9),
        )
    assert (role_id, created) == (777, True)
    req = apply_mock.await_args.args[1]  # (guild, request, actor) — mock is unbound
    assert req.secondary_color is None
    assert req.tertiary_color is None


@pytest.mark.asyncio
async def test_ensure_color_role_drops_gradient_without_perk():
    guild = SimpleNamespace(id=1, features=[])  # no Enhanced Role Styles
    apply_mock = AsyncMock(return_value=_applied(777))
    with (
        patch("core.runtime.resources.resolve_role", return_value=None),
        patch(
            "services.role_lifecycle_service.RoleLifecycleService.apply",
            new=apply_mock,
        ),
    ):
        await svc.ensure_color_role(
            guild,
            name="Grad",
            color=_PRIMARY,
            secondary=_SECONDARY,
            tertiary=_TERTIARY,
            actor=SimpleNamespace(id=9),
        )
    req = apply_mock.await_args.args[1]
    assert req.secondary_color is None  # guild lacks the perk → solid only


@pytest.mark.asyncio
async def test_ensure_color_role_applies_gradient_with_perk():
    guild = SimpleNamespace(id=1, features=["ENHANCED_ROLE_COLORS"])
    apply_mock = AsyncMock(return_value=_applied(777))
    with (
        patch("core.runtime.resources.resolve_role", return_value=None),
        patch(
            "services.role_lifecycle_service.RoleLifecycleService.apply",
            new=apply_mock,
        ),
    ):
        await svc.ensure_color_role(
            guild,
            name="Grad",
            color=_PRIMARY,
            secondary=_SECONDARY,
            actor=SimpleNamespace(id=9),
        )
    req = apply_mock.await_args.args[1]
    assert req.secondary_color is _SECONDARY


@pytest.mark.asyncio
async def test_ensure_color_role_falls_back_to_solid_on_gradient_failure():
    guild = SimpleNamespace(id=1, features=["ENHANCED_ROLE_COLORS"])
    # First (gradient) create fails; the solid retry succeeds.
    apply_mock = AsyncMock(side_effect=[_failed(400), _applied(888)])
    with (
        patch("core.runtime.resources.resolve_role", return_value=None),
        patch(
            "services.role_lifecycle_service.RoleLifecycleService.apply",
            new=apply_mock,
        ),
    ):
        role_id, created, note = await svc.ensure_color_role(
            guild,
            name="Grad",
            color=_PRIMARY,
            secondary=_SECONDARY,
            actor=SimpleNamespace(id=9),
        )
    assert (role_id, created) == (888, True)
    assert "solid" in note.lower()
    assert apply_mock.await_count == 2
    assert apply_mock.await_args_list[1].args[1].secondary_color is None


# ---------------------------------------------------------------------------
# ensure_role — the general reuse-or-create seam (bulk role packs)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ensure_role_reuses_existing_same_name_role():
    guild = SimpleNamespace(id=1, features=[])
    with patch(
        "core.runtime.resources.resolve_role",
        return_value=SimpleNamespace(id=321),
    ):
        role_id, created, note = await svc.ensure_role(
            guild,
            name="Moderator",
            color=_PRIMARY,
            hoist=True,
            actor=SimpleNamespace(id=9),
        )
    assert (role_id, created, note) == (321, False, "")


@pytest.mark.asyncio
async def test_ensure_role_creates_with_hoist_and_no_gradient():
    guild = SimpleNamespace(id=1, features=[])
    apply_mock = AsyncMock(return_value=_applied(654))
    with (
        patch("core.runtime.resources.resolve_role", return_value=None),
        patch(
            "services.role_lifecycle_service.RoleLifecycleService.apply",
            new=apply_mock,
        ),
    ):
        role_id, created, _ = await svc.ensure_role(
            guild,
            name="Valorant",
            color=_PRIMARY,
            hoist=True,
            actor=SimpleNamespace(id=9),
        )
    assert (role_id, created) == (654, True)
    req = apply_mock.await_args.args[1]
    assert req.operation == "create"
    assert req.name == "Valorant"
    assert req.hoist is True
    assert req.secondary_color is None


@pytest.mark.asyncio
async def test_ensure_role_blank_name_falls_back():
    guild = SimpleNamespace(id=1, features=[])
    apply_mock = AsyncMock(return_value=_applied(1))
    with (
        patch("core.runtime.resources.resolve_role", return_value=None),
        patch(
            "services.role_lifecycle_service.RoleLifecycleService.apply",
            new=apply_mock,
        ),
    ):
        await svc.ensure_role(
            guild,
            name="   ",
            color=_PRIMARY,
            actor=SimpleNamespace(id=9),
        )
    assert apply_mock.await_args.args[1].name == "role"


@pytest.mark.asyncio
async def test_two_clicks_read_live_roles_after_waiting(monkeypatch):
    guild = FakeGuild([FakeRole(10), FakeRole(20), FakeRole(30)])
    stale = FakeMember([FakeRole(10)])
    live = FakeMember([FakeRole(10)])
    guild.fetch_member = AsyncMock(return_value=live)
    started, release = asyncio.Event(), asyncio.Event()

    async def add(role, **kwargs):
        started.set()
        await release.wait()
        live.roles.append(role)

    live.add_roles.side_effect = add
    monkeypatch.setattr(svc, "_record_pickups", AsyncMock())
    monkeypatch.setattr("services.role_grants_service.supersede_grants", AsyncMock())

    async def select(rid):
        return await svc.toggle_role(
            menu_id=1, member=stale, guild=guild, clicked_role_id=rid
        )

    stored_menu = _patch_menu(_menu("normal", 2), [10, 20, 30])
    with stored_menu:
        first = asyncio.create_task(select(20))
        await asyncio.wait_for(started.wait(), 3)
        second = asyncio.create_task(select(30))
        await asyncio.sleep(0)
        release.set()
        assert (await first).added == (20,)
        assert (await second).blocked == (30,)
    assert [r.id for r in live.roles] == [10, 20]
    stale.add_roles.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["cannot_add", "cannot_remove", "hierarchy"])
async def test_failed_swap_preserves_previous_choice(failure):
    before, after = FakeRole(10), FakeRole(20)
    guild = FakeGuild([before, after])
    member = FakeMember([before])
    guild.fetch_member = AsyncMock(return_value=member)
    denied = discord.Forbidden(SimpleNamespace(status=403, reason="Denied"), "Denied")
    if failure == "cannot_add":
        member.add_roles.side_effect = denied
    elif failure == "cannot_remove":
        member.remove_roles.side_effect = [denied, None]
    else:
        after.position = 101
    stored_menu = _patch_menu(_menu("unique"), [10, 20])
    with stored_menu, patch.object(svc, "_record_pickups", new=AsyncMock()) as record:
        out = await svc.apply_selection(
            menu_id=1, member=member, guild=guild, selected_ids=[20]
        )
    assert out.blocked and not out.changed
    record.assert_not_awaited()
    if failure == "cannot_remove":
        assert [c.args[0].id for c in member.remove_roles.await_args_list] == [10, 20]
    else:
        member.remove_roles.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("mode, selection", [("verify", [20]), ("normal", [30])])
async def test_verify_cap_and_stale_dropdown_do_not_mutate(mode, selection):
    guild = FakeGuild([FakeRole(10), FakeRole(20)])
    member = FakeMember([FakeRole(10)])
    guild.fetch_member = AsyncMock(return_value=member)
    stored_menu = _patch_menu(_menu(mode, 1), [10, 20])
    with stored_menu:
        out = await svc.apply_selection(
            menu_id=1, member=member, guild=guild, selected_ids=selection
        )
    assert out.note and not out.changed
    member.add_roles.assert_not_awaited()
    member.remove_roles.assert_not_awaited()


@pytest.mark.asyncio
async def test_old_post_cannot_change_roles():
    guild = FakeGuild([FakeRole(20)])
    member = FakeMember([])
    guild.fetch_member = AsyncMock(return_value=member)
    stored_menu = _patch_menu(dict(_menu("normal"), channel_id=2, message_id=4), [20])
    with stored_menu:
        out = await svc.toggle_role(
            menu_id=1,
            member=member,
            guild=guild,
            clicked_role_id=20,
            channel_id=2,
            message_id=3,
        )
    assert "out of date" in out.note
    member.add_roles.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("staff_added", [False, True])
async def test_interrupted_pick_never_undoes_an_unattempted_role(staff_added):
    first, other = FakeRole(10), FakeRole(20)
    guild = FakeGuild([first, other])
    member = FakeMember([] if staff_added else [other])
    # While the first addition times out, staff independently change the
    # second role. Neither its add nor its removal was ever sent by this pick.
    observed = FakeMember([other] if staff_added else [])
    guild.fetch_member = AsyncMock(side_effect=[member, observed])
    member.add_roles.side_effect = [OSError(), None]
    with _patch_menu(_menu(), [10, 20]):
        out = await svc.apply_selection(
            menu_id=1,
            member=member,
            guild=guild,
            selected_ids=[10, 20] if staff_added else [10],
        )
    assert out.blocked and not out.changed
    assert [c.args[0].id for c in member.add_roles.await_args_list] == [10]
    member.remove_roles.assert_not_awaited()


@pytest.mark.asyncio
async def test_interrupted_removal_only_restores_the_attempted_role():
    first, other = FakeRole(10), FakeRole(20)
    guild = FakeGuild([first, other])
    member = FakeMember([first, other])
    # Discord applied the first removal but its reply was lost. Staff
    # independently removed the second role before the reconciliation read.
    guild.fetch_member = AsyncMock(side_effect=[member, FakeMember([])])
    member.remove_roles.side_effect = OSError()
    with _patch_menu(_menu(), [10, 20]):
        out = await svc.apply_selection(
            menu_id=1, member=member, guild=guild, selected_ids=[]
        )
    assert out.blocked and not out.changed
    assert [c.args[0].id for c in member.remove_roles.await_args_list] == [10]
    assert [c.args[0].id for c in member.add_roles.await_args_list] == [10]


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [OSError, asyncio.TimeoutError])
async def test_interrupted_swap_reconciles_lost_response(failure):
    before, after = FakeRole(10), FakeRole(20)
    guild = FakeGuild([before, after])
    member = FakeMember([before])
    guild.fetch_member = AsyncMock(side_effect=[member, FakeMember([after])])
    member.remove_roles.side_effect = [failure(), None]
    stored_menu = _patch_menu(_menu("unique"), [10, 20])
    with stored_menu:
        out = await svc.apply_selection(
            menu_id=1, member=member, guild=guild, selected_ids=[20]
        )
    assert out.blocked and not out.changed
    assert [c.args[0].id for c in member.remove_roles.await_args_list] == [10, 20]
    assert [c.args[0].id for c in member.add_roles.await_args_list] == [20, 10]


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [400, 403, 408, 429, 503])
async def test_gradient_retry_requires_a_definite_bad_request(monkeypatch, status):
    from services import role_lifecycle_service as lifecycle

    made = []

    async def create(**kwargs):
        if "secondary_color" in kwargs:
            if status in {408, 503}:
                made.append(kwargs["name"])  # Created but no acknowledgement.
            raise discord.HTTPException(
                SimpleNamespace(status=status, reason="test"),
                "400 is not a reliable signal in the error text",
            )
        made.append(kwargs["name"])
        return SimpleNamespace(id=42, name=kwargs["name"])

    guild = SimpleNamespace(
        id=1,
        me=SimpleNamespace(guild_permissions=SimpleNamespace(manage_roles=True)),
        features=["ENHANCED_ROLE_COLORS"],
        create_role=AsyncMock(side_effect=create),
    )
    monkeypatch.setattr("core.runtime.resources.resolve_role", lambda *a, **k: None)
    monkeypatch.setattr(lifecycle.lc, "emit_lifecycle_audit", AsyncMock())
    monkeypatch.setattr(lifecycle.RoleLifecycleService, "_emit_event", AsyncMock())
    role_id, created, note = await svc.ensure_color_role(
        guild,
        name="Grad",
        color=_PRIMARY,
        secondary=_SECONDARY,
        actor=SimpleNamespace(id=9),
    )
    assert len(made) <= 1
    if status == 400:
        assert (role_id, created) == (42, True)
        assert "solid" in note and "unavailable" not in note.lower()
    else:
        guild.create_role.assert_awaited_once()
        assert role_id is None and not created
        if status in {408, 503}:
            assert "check" in note.lower()


@pytest.mark.asyncio
@pytest.mark.parametrize("button", [True, False])
@pytest.mark.parametrize("state", ["rejoined", "same_join", "uncached"])
async def test_final_menu_read_can_observe_a_new_membership(monkeypatch, button, state):
    role = FakeRole(10)
    guild = FakeGuild([role])
    member = FakeMember([])
    member.joined_at = datetime.now(timezone.utc)
    cached = FakeMember([role])  # Its roles can lag the REST response.
    cached.joined_at = member.joined_at
    guild.fetch_member = AsyncMock(return_value=member)
    guild.get_member = lambda uid: None if state == "uncached" else cached

    async def read(mid):
        guild.fetch_member.assert_awaited_once_with(member.id)
        if state == "rejoined":
            cached.joined_at += timedelta(days=1)
        return {**_menu(), "role_ids": [role.id]}

    retire, count = AsyncMock(), AsyncMock()
    monkeypatch.setattr(svc.menus_db, "get_selection", read)
    monkeypatch.setattr(svc, "_record_pickups", count)
    monkeypatch.setattr("services.role_grants_service.supersede_grants", retire)
    if button:
        out = await svc.toggle_role(
            menu_id=1, member=member, guild=guild, clicked_role_id=role.id
        )
    else:
        out = await svc.apply_selection(
            menu_id=1, member=member, guild=guild, selected_ids=[role.id]
        )
    if state == "rejoined":
        assert "Membership changed" in out.note and not out.changed
        member.add_roles.assert_not_awaited()
        retire.assert_not_awaited()
        count.assert_not_awaited()
    else:
        assert out.added == (role.id,)
        member.add_roles.assert_awaited_once()
        retire.assert_awaited_once()
        count.assert_awaited_once()
    member.remove_roles.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["first", "left", "readback", "undo", "gone", "last"])
async def test_rejoin_stops_swap_and_compensation(monkeypatch, stage):
    before, after = FakeRole(10), FakeRole(20)
    guild = FakeGuild([before, after])
    member = FakeMember([before])
    member.joined_at = datetime.now(timezone.utc)
    newer = FakeMember([after])
    newer.joined_at = member.joined_at + timedelta(days=1)
    observed = FakeMember([after])
    observed.joined_at = member.joined_at
    guild.get_member = lambda uid: member
    if stage == "gone":
        observed = discord.NotFound(SimpleNamespace(status=404, reason="Gone"), "Gone")
    guild.fetch_member = AsyncMock(side_effect=[member, newer if stage == "readback" else observed])

    async def add(role, **kwargs):
        if stage in ("first", "left"):
            guild.get_member = lambda uid: newer if stage == "first" else None

    async def remove(role, **kwargs):
        if stage == "last" or role is after:
            guild.get_member = lambda uid: newer
        else:
            raise OSError("lost response")

    member.add_roles.side_effect = add
    member.remove_roles.side_effect = remove
    retire, count = AsyncMock(), AsyncMock()
    monkeypatch.setattr(svc, "_record_pickups", count)
    monkeypatch.setattr("services.role_grants_service.supersede_grants", retire)
    with _patch_menu(_menu("unique"), [10, 20]):
        out = await svc.apply_selection(
            menu_id=1, member=member, guild=guild, selected_ids=[20]
        )
    assert "Membership changed" in out.note and not out.changed
    assert [c.args[0].id for c in member.add_roles.await_args_list] == [20]
    expected = {"first": [], "left": [], "undo": [10, 20]}.get(stage, [10])
    assert [c.args[0].id for c in member.remove_roles.await_args_list] == expected
    retire.assert_not_awaited()
    count.assert_not_awaited()


@pytest.mark.asyncio
async def test_stale_unpublished_cleanup_never_announces_deletion():
    with (
        patch.object(svc.menus_db, "get_menu", return_value={"title": "Old"}),
        patch.object(
            svc.menus_db, "delete_menu", side_effect=svc.menus_db.StaleMenuLocationError
        ) as delete,
        patch.object(svc, "_emit_menu_audit") as audit,
        pytest.raises(svc.menus_db.StaleMenuLocationError),
    ):
        await svc.delete_menu(
            menu_id=5, guild_id=1, actor_id=99, unpublished_channel_id=9
        )
    delete.assert_awaited_once_with(5, guild_id=1, unpublished_channel_id=9)
    audit.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("style", ["button", "dropdown"])
@pytest.mark.parametrize("proof", [None, False, True])
async def test_located_pick_requires_matching_post(monkeypatch, style, proof):
    role = FakeRole(10)
    guild = FakeGuild([role])
    member = FakeMember([])
    guild.fetch_member = AsyncMock(return_value=member)
    menu = dict(_menu(), style=style, channel_id=2, message_id=3)
    apply = AsyncMock(return_value=svc.RoleMenuOutcome(added=(10,)))
    monkeypatch.setattr(svc, "_apply", apply)

    def check(current):
        guild.fetch_member.assert_awaited_once()
        assert current == {**menu, "role_ids": [10]}
        return proof

    kwargs = dict(
        menu_id=1, member=member, guild=guild, channel_id=2, message_id=3,
        post_matches=None if proof is None else check,
    )
    with _patch_menu(menu, [10]):
        if style == "button":
            outcome = await svc.toggle_role(**kwargs, clicked_role_id=10)
        else:
            outcome = await svc.apply_selection(**kwargs, selected_ids=[10])
    if proof:
        apply.assert_awaited_once_with(member, to_add=(10,), to_remove=(), guild=guild)
        assert outcome.added == (10,)
    else:
        apply.assert_not_awaited()
        assert "out of date" in outcome.note


@pytest.fixture(autouse=True)
def _ordinary_timers(monkeypatch):
    monkeypatch.setattr("utils.db.role_menus.shared_choice_ids", AsyncMock(return_value=set()))
    monkeypatch.setattr("utils.db.role_grants.list_for_member", AsyncMock(return_value=[]))


@pytest.mark.asyncio
@pytest.mark.parametrize("held", [10, 20, None, 99])
@pytest.mark.parametrize("button", [True, False])
async def test_interrupted_expiry_protects_the_whole_swap(monkeypatch, held, button):
    first, second = FakeRole(10), FakeRole(20)
    guild = FakeGuild([first, second])
    member = FakeMember([first])
    guild.fetch_member = AsyncMock(return_value=member)
    read = AsyncMock(return_value=[{"role_id": held, "expiry_started_at": datetime.now(timezone.utc)}])
    if held is None:
        read.side_effect = OSError("database unavailable")
    monkeypatch.setattr("utils.db.role_grants.list_for_member", read)
    apply = AsyncMock(return_value=svc.RoleMenuOutcome(added=(20,), removed=(10,)))
    monkeypatch.setattr(svc, "_apply", apply)
    with _patch_menu(_menu("unique"), [10, 20]):
        if button:
            outcome = await svc.toggle_role(menu_id=1, member=member, guild=guild, clicked_role_id=20)
        else:
            outcome = await svc.apply_selection(menu_id=1, member=member, guild=guild, selected_ids=[20])
    read.assert_awaited_once_with(1, 5)
    if held == 99:
        apply.assert_awaited_once()
        assert outcome.changed
    else:
        apply.assert_not_awaited()
        assert not outcome.changed and "Nothing changed" in outcome.note


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["timer", "shared", "incoming", "unavailable", "unrelated"])
async def test_protects_the_whole_legacy_switch(monkeypatch, reason):
    first, second = FakeRole(10), FakeRole(20)
    guild = FakeGuild([first, second])
    member = FakeMember([first])
    guild.fetch_member = AsyncMock(return_value=member)
    if reason == "timer":
        monkeypatch.setattr(
            "utils.db.role_grants.list_for_member",
            AsyncMock(return_value=[{"role_id": 10, "expiry_started_at": None}]),
        )
    shared = AsyncMock(return_value={"shared": {10}, "incoming": {20}}.get(reason, {99}))
    if reason == "unavailable":
        shared.side_effect = OSError("database unavailable")
    monkeypatch.setattr(svc.menus_db, "shared_choice_ids", shared)
    apply = AsyncMock(return_value=svc.RoleMenuOutcome(added=(20,), removed=(10,)))
    monkeypatch.setattr(svc, "_apply", apply)
    with _patch_menu(_menu("unique"), [10, 20]):
        outcome = await svc.toggle_role(
            menu_id=1, member=member, guild=guild, clicked_role_id=20
        )
    if reason == "unrelated":
        apply.assert_awaited_once()
        assert outcome.changed
    else:
        apply.assert_not_awaited()
        assert not outcome.changed and "Nothing changed" in outcome.note


@pytest.mark.asyncio
@pytest.mark.parametrize("conflict", ["appears", "disappears", "unavailable"])
async def test_switch_rechecks_other_sources_after_member_read(monkeypatch, conflict):
    first, second = FakeRole(10), FakeRole(20)
    guild = FakeGuild([first, second])
    member = FakeMember([first])
    guild.fetch_member = AsyncMock(return_value=member)
    apply = AsyncMock(return_value=svc.RoleMenuOutcome(added=(20,), removed=(10,)))
    monkeypatch.setattr(svc, "_apply", apply)

    async def sources(guild_id):
        assert guild_id == guild.id
        if not guild.fetch_member.await_count:
            return {10} if conflict == "disappears" else set()
        if conflict == "unavailable":
            raise OSError("late read failed")
        return {10} if conflict == "appears" else set()

    monkeypatch.setattr(svc.menus_db, "shared_choice_ids", sources)
    with _patch_menu(_menu("unique"), [10, 20]):
        outcome = await svc.apply_selection(
            menu_id=1, member=member, guild=guild, selected_ids=[20]
        )
    apply.assert_not_awaited()
    assert not outcome.changed and "Nothing changed" in outcome.note


@pytest.mark.asyncio
async def test_switch_rechecks_menu_after_late_source_check(monkeypatch):
    guild = FakeGuild([FakeRole(10)])
    member = FakeMember([])
    guild.fetch_member = AsyncMock(return_value=member)
    before = {**_menu(), "role_ids": [10]}
    selection = AsyncMock(side_effect=[before, None])
    monkeypatch.setattr(svc.menus_db, "get_selection", selection)
    apply = AsyncMock(return_value=svc.RoleMenuOutcome(added=(10,)))
    monkeypatch.setattr(svc, "_apply", apply)
    outcome = await svc.toggle_role(
        menu_id=1, member=member, guild=guild, clicked_role_id=10
    )
    apply.assert_not_awaited()
    assert "menu changed" in outcome.note
