"""Tests for views.roles.role_menu_view — the member-facing persistent menu."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from utils import role_menu_presentation as presentation
from views.roles import role_menu_view as rmv


class FakeRole:
    def __init__(self, rid: int, name: str = "Role") -> None:
        self.id = rid
        self.name = name
        self.permissions = discord.Permissions.none()

    @property
    def mention(self) -> str:
        return f"<@&{self.id}>"


class FakeGuild:
    def __init__(self, roles: list[FakeRole]) -> None:
        self._roles = {r.id: r for r in roles}

    def get_role(self, rid: int) -> FakeRole | None:
        return self._roles.get(rid)


def _menu(style: str = "dropdown", mode: str = "normal", max_roles: int = 0) -> dict:
    return {
        "menu_id": 1,
        "title": "Pick your roles",
        "description": "desc",
        "style": style,
        "mode": mode,
        "max_roles": max_roles,
        "theme": "neon",
        "channel_id": 9,
        "message_id": 555,
    }


def _opts() -> list[dict]:
    return [
        {"role_id": 10, "label": "Gamer", "emoji": None},
        {"role_id": 20, "label": "Artist", "emoji": None},
    ]


@pytest.mark.parametrize("theme", ["default", "announcement", "game"])
@pytest.mark.parametrize("limit", [0, 2])
def test_dropdown_explains_replacement_across_themes(theme, limit):
    menu = dict(_menu(max_roles=limit), theme=theme)
    guild = FakeGuild([FakeRole(10), FakeRole(20)])
    footer = rmv.build_menu_embed(menu, _opts(), guild).footer.text
    assert "Unselected roles on this menu are removed" in footer
    assert ("Choose up to 2" in footer) == bool(limit)
    assert "tap again" not in footer


@pytest.mark.parametrize(
    "style,mode,expected",
    [
        ("button", "normal", "tap again"),
        ("dropdown", "verify", "only ever adds"),
        ("dropdown", "unique", "swaps"),
    ],
)
def test_other_role_controls_retain_specific_guidance(style, mode, expected):
    menu = dict(_menu(style, mode), theme="default")
    guild = FakeGuild([FakeRole(10), FakeRole(20)])
    assert expected in rmv.build_menu_embed(menu, _opts(), guild).footer.text


def test_no_arg_construction_is_empty_and_safe():
    """The registry / manifest may instantiate the class with no args."""
    view = rmv.RoleMenuView()
    assert len(view.children) == 0


def test_dropdown_menu_builds_single_select_with_scoped_custom_id():
    view = rmv.RoleMenuView(_menu("dropdown"), _opts())
    selects = [c for c in view.children if isinstance(c, discord.ui.Select)]
    assert len(selects) == 1
    assert selects[0].custom_id == "role_menu:1:select" + rmv._version(_menu(), [10, 20])
    assert selects[0].max_values == 2  # both roles selectable


def test_button_menu_builds_one_button_per_role():
    view = rmv.RoleMenuView(_menu("button"), _opts())
    buttons = [c for c in view.children if isinstance(c, discord.ui.Button)]
    assert {b.custom_id for b in buttons} == {
        "role_menu:1:role:10" + rmv._version(_menu("button"), [10, 20]),
        "role_menu:1:role:20" + rmv._version(_menu("button"), [10, 20]),
    }


def _roster_ids(view) -> list[str]:
    return [
        c.custom_id
        for c in view.children
        if getattr(c, "custom_id", "") == "role_menu:1:roster"
    ]


def test_no_roster_button_without_show_counts():
    assert _roster_ids(rmv.RoleMenuView(_menu("dropdown"), _opts())) == []


def test_dropdown_with_counts_adds_roster_button():
    menu = _menu("dropdown")
    menu["show_counts"] = True
    assert _roster_ids(rmv.RoleMenuView(menu, _opts())) == ["role_menu:1:roster"]


def test_button_menu_with_counts_adds_roster_button():
    menu = _menu("button")
    menu["show_counts"] = True
    assert _roster_ids(rmv.RoleMenuView(menu, _opts())) == ["role_menu:1:roster"]


def test_full_button_menu_skips_roster_for_component_budget():
    menu = _menu("button")
    menu["show_counts"] = True
    opts = [{"role_id": 100 + i, "label": f"R{i}", "emoji": None} for i in range(25)]
    view = rmv.RoleMenuView(menu, opts)
    # 25 role buttons exhaust Discord's 25-component cap → roster is omitted.
    assert len(view.children) == 25
    assert _roster_ids(view) == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [
        {},
        {"guild_id": 88},
        {"channel_id": 77},
        {"message_id": None},
        {"show_counts": False},
    ],
)
async def test_handle_roster_only_on_current_post(change):
    menu = dict(_menu(), show_counts=True, guild_id=1)
    view = rmv.RoleMenuView(menu, _opts())
    sentinel = discord.Embed(title="roster")
    interaction = MagicMock(channel_id=9)
    interaction.guild.id = 1
    interaction.message.id = 555
    interaction.response.is_done.side_effect = [False, True]
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    with (
        patch("services.reaction_role_service.get_menu", return_value=menu | change),
        patch(
            "services.reaction_role_service.get_menu_options", return_value=[]
        ) as opts,
        patch.object(
            rmv.role_menu_counter, "build_roster_embed", return_value=sentinel
        ) as build,
    ):
        await rmv._handle_roster(interaction, view)
    interaction.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
    interaction.followup.send.assert_awaited_once()
    kwargs = interaction.followup.send.await_args.kwargs
    assert kwargs["ephemeral"] is True
    if change:
        opts.assert_not_awaited()
        build.assert_not_called()
        assert "embed" not in kwargs
    else:
        build.assert_called_once_with(menu, [], interaction.guild)
        assert kwargs["embed"].title == sentinel.title
        interaction.followup.send.return_value.delete.assert_awaited_once_with(delay=45)


def test_select_bounds_honour_mode():
    assert rmv.select_bounds("unique", 0, 5) == (0, 1)
    assert rmv.select_bounds("normal", 3, 10) == (0, 3)
    assert rmv.select_bounds("normal", 0, 40) == (0, rmv.MAX_MENU_ROLES)


def test_build_menu_embed_uses_theme_colour():
    guild = FakeGuild([FakeRole(10, "Gamer"), FakeRole(20, "Artist")])
    embed = rmv.build_menu_embed(_menu(), _opts(), guild)
    assert embed.title == "Pick your roles"
    assert embed.color == presentation.theme_color("neon")
    # Roles field lists the live mentions.
    roles_field = next(f for f in embed.fields if f.name == "Roles")
    assert "<@&10>" in roles_field.value


class _MemberWithRoles:
    def __init__(self, *role_ids: int) -> None:
        self.roles = [FakeRole(r) for r in role_ids]


class _GuildWithMembers(FakeGuild):
    def __init__(self, roles: list[FakeRole], members: list[_MemberWithRoles]) -> None:
        super().__init__(roles)
        self.members = members


def test_build_menu_embed_without_show_counts_has_no_counter():
    guild = FakeGuild([FakeRole(10, "Gamer"), FakeRole(20, "Artist")])
    embed = rmv.build_menu_embed(_menu(), _opts(), guild)
    roles_field = next(f for f in embed.fields if f.name == "Roles")
    assert "👥" not in roles_field.value
    assert "signed up" not in (embed.footer.text or "")


def test_build_menu_embed_with_show_counts_renders_per_role_and_total():
    guild = _GuildWithMembers(
        [FakeRole(10, "Going"), FakeRole(20, "Maybe")],
        # role 10 held by 2 members (one of them also holds 20); role 20 by 1.
        # Distinct members holding any menu role = 2 (never double-counted).
        [_MemberWithRoles(10), _MemberWithRoles(10, 20)],
    )
    menu = _menu()
    menu["show_counts"] = True
    embed = rmv.build_menu_embed(menu, _opts(), guild)
    roles_field = next(f for f in embed.fields if f.name == "Roles")
    lines = roles_field.value.splitlines()
    # Each option line carries its own live holder count …
    assert lines[0].endswith("👥 2")  # role 10 → 2 holders
    assert lines[1].endswith("👥 1")  # role 20 → 1 holder
    # … and the footer shows the distinct-member total (no double count).
    assert "👥 2 people signed up" in embed.footer.text


def test_build_menu_message_without_card_has_no_files_or_image():
    guild = FakeGuild([FakeRole(10, "Gamer")])
    embed, files = rmv.build_menu_message(_menu(), _opts(), guild)
    assert files == []
    assert embed.image.url is None  # no attachment referenced


def test_render_menu_card_none_when_no_template():
    assert rmv.render_menu_card(_menu()) is None


def test_render_menu_card_none_for_unknown_template():
    menu = _menu()
    menu["card_template"] = "bogus"
    assert rmv.render_menu_card(menu) is None


def test_build_menu_message_with_card_attaches_file_and_sets_image():
    pytest.importorskip("PIL")
    guild = FakeGuild([FakeRole(10, "Gamer")])
    menu = _menu()
    menu["card_template"] = "banner"
    menu["card_text"] = "Choose below"
    embed, files = rmv.build_menu_message(menu, _opts(), guild)
    assert len(files) == 1
    assert files[0].filename == rmv._CARD_FILENAME
    assert embed.image.url == f"attachment://{rmv._CARD_FILENAME}"


def test_render_menu_card_degrades_to_none_without_pillow(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def _fail_pil(name, *args, **kwargs):
        if name.startswith("PIL"):
            raise ImportError("no pillow")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _fail_pil)
    menu = _menu()
    menu["card_template"] = "banner"
    assert rmv.render_menu_card(menu) is None


def test_view_is_persistent_but_not_in_anchor_registry():
    """A role menu is a public data-driven message re-bound by reattach_role_menus,
    not a per-user anchor panel — so it is intentionally NOT register()'d (which
    would collide with RoleHubPanelView's SUBSYSTEM='role' and trip the
    identity-contract SUBSYSTEMS parity check).
    """
    from core.runtime import persistent_views

    assert issubclass(rmv.RoleMenuView, persistent_views.PersistentView)
    # Not registered, and must not have hijacked the 'role' hub's registry slot.
    assert persistent_views.get_view_class("role_menu") is None
    assert persistent_views.get_view_class("role") is not rmv.RoleMenuView


@pytest.mark.asyncio
async def test_reattach_binds_each_posted_menu():
    rmv.reset_reattach_state()
    bot = MagicMock()
    menus = [_menu()]
    options = [
        __import__(
            "services.reaction_role_service",
            fromlist=["RoleOption"],
        ).RoleOption(10),
    ]
    with (
        patch(
            "services.reaction_role_service.list_posted_menus",
            new=AsyncMock(return_value=menus),
        ),
        patch(
            "services.reaction_role_service.get_menu_options",
            new=AsyncMock(return_value=options),
        ),
    ):
        count = await rmv.reattach_role_menus(bot)
    assert count == 1
    assert bot.add_view.call_count == 2
    old, new = (call.args[0] for call in bot.add_view.call_args_list)
    assert old.children[0].custom_id == "role_menu:1:select"
    assert new.children[0].custom_id == "role_menu:1:select" + rmv._version(menus[0], [10])
    assert bot.add_view.call_args.kwargs["message_id"] == 555


@pytest.mark.asyncio
async def test_reattach_is_idempotent():
    rmv.reset_reattach_state()
    bot = MagicMock()
    with patch(
        "services.reaction_role_service.list_posted_menus",
        new=AsyncMock(return_value=[]),
    ):
        await rmv.reattach_role_menus(bot)
        second = await rmv.reattach_role_menus(bot)  # guarded no-op
    assert second == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("dropdown", [False, True])
async def test_member_receipts_expire_without_editing_the_shared_menu(dropdown):
    from services import reaction_role_service

    interaction = MagicMock()
    interaction.user = MagicMock(spec=discord.Member)
    interaction.channel_id = 9
    interaction.message.id = 555
    interaction.response.is_done.side_effect = [False, True]
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    outcome = MagicMock(added=(), removed=(), note=None)
    action = "apply_selection" if dropdown else "toggle_role"

    async def perform(**kwargs):
        interaction.response.defer.assert_awaited_once_with(
            ephemeral=True, thinking=True
        )
        assert kwargs["channel_id"] == 9
        assert kwargs["message_id"] == 555
        return outcome

    with patch.object(reaction_role_service, action, perform):
        if dropdown:
            await rmv._handle_selection(interaction, 1, [2])
        else:
            await rmv._handle_toggle(interaction, 1, 2)
    interaction.followup.send.assert_awaited_once_with(
        content="No changes.", ephemeral=True
    )
    interaction.followup.send.return_value.delete.assert_awaited_once_with(delay=15)
    interaction.message.edit.assert_not_called()


@pytest.fixture
def recovery(monkeypatch):
    from services import reaction_role_service as service

    rmv.reset_reattach_state()
    menus = AsyncMock(return_value=[_menu(), dict(_menu(), menu_id=2, message_id=556)])
    options = AsyncMock(return_value=[service.RoleOption(10)])
    monkeypatch.setattr(service, "list_posted_menus", menus)
    monkeypatch.setattr(service, "get_menu_options", options)
    monkeypatch.setattr(rmv, "asyncio", MagicMock(sleep=AsyncMock()))
    yield MagicMock(), menus, options
    rmv.reset_reattach_state()


@pytest.mark.asyncio
async def test_transient_menu_list_failure_recovers_during_startup(recovery):
    bot, menus, options = recovery
    menus.side_effect = [ConnectionError(), menus.return_value]
    assert await rmv.reattach_role_menus(bot) == 2
    assert await rmv.reattach_role_menus(bot) == 0
    assert menus.await_count == options.await_count == 2
    assert bot.add_view.call_count == 4


@pytest.mark.asyncio
async def test_reconnect_only_restores_missing_posts(recovery):
    bot, menus, options = recovery
    options.side_effect = [
        options.return_value,
        ConnectionError(),
        ConnectionError(),
        options.return_value,
    ]
    assert await rmv.reattach_role_menus(bot) == 1
    assert menus.await_count == 2
    assert await rmv.reattach_role_menus(bot) == 1
    assert await rmv.reattach_role_menus(bot) == 0
    assert [call.kwargs["message_id"] for call in bot.add_view.call_args_list] == [555, 555, 556, 556]


@pytest.mark.asyncio
async def test_cancelled_recovery_releases_guard_without_rebinding(recovery):
    bot, menus, options = recovery
    started = asyncio.Event()

    async def stalled(menu_id):
        if menu_id == 2:
            started.set()
            await asyncio.Event().wait()
        return options.return_value

    options.side_effect = stalled
    task = asyncio.create_task(rmv.reattach_role_menus(bot))
    await asyncio.wait_for(started.wait(), timeout=2)
    assert await rmv.reattach_role_menus(bot) == 0
    assert menus.await_count == 1
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    options.side_effect = None
    menus.return_value[1]["message_id"] = 557
    assert await rmv.reattach_role_menus(bot) == 1
    assert [call.kwargs["message_id"] for call in bot.add_view.call_args_list] == [555, 555, 557, 557]


@pytest.mark.asyncio
async def test_roster_does_not_read_replacement_roles_during_save():
    from views.roles.role_menu_publish import reserve_post

    menu = dict(_menu(), show_counts=True, guild_id=1)
    view = rmv.RoleMenuView(menu, _opts())
    interaction = MagicMock(channel_id=9)
    interaction.guild.id = 1
    interaction.message.id = 555
    with (
        patch.object(rmv, "safe_defer", return_value=True),
        patch.object(rmv, "safe_followup", return_value=None) as reply,
        patch("services.reaction_role_service.get_menu", return_value=menu),
        patch("services.reaction_role_service.get_menu_options", return_value=[]) as roles,
        patch.object(rmv.role_menu_counter, "build_roster_embed") as render,
    ):
        async with reserve_post(1, menu["menu_id"]):
            await rmv._handle_roster(interaction, view)
    roles.assert_not_awaited()
    render.assert_not_called()
    reply.assert_awaited_once()
    assert reply.await_args.kwargs == {"ephemeral": True}
    assert "unavailable" in reply.await_args.args[1]


@pytest.mark.asyncio
@pytest.mark.parametrize("style", ["button", "dropdown"])
@pytest.mark.parametrize("change", ["options", "mode", "limit", "missing", "none"])
async def test_member_request_bound_to_discord_post(monkeypatch, style, change):
    """The restored view can already hold new choices while Discord shows old ones."""
    from datetime import datetime, timezone

    from services import reaction_role_service as service

    guild = FakeGuild([FakeRole(10), FakeRole(20)])
    guild.id = 1
    member = MagicMock(id=42, joined_at=datetime.now(timezone.utc), roles=[guild.get_role(20)])
    guild.fetch_member = AsyncMock(return_value=member)
    visible = dict(_menu(style), guild_id=1, show_counts=True)
    options = _opts()[:1] if change == "options" else _opts()
    post = MagicMock(id=555)
    post.embeds = [rmv.build_menu_embed(visible, options, guild)]
    post.components = [
        discord.ActionRow(row)
        for row in rmv.RoleMenuView(visible, options).to_components()
    ]
    if change == "missing":
        post.components = []
    current = dict(visible, role_ids=[10, 20])
    if change == "mode":
        current["mode"] = "unique"
    if change == "limit":
        current["max_roles"] = 2
    interaction = MagicMock(message=post, channel_id=9)
    interaction.data = {"custom_id": rmv.RoleMenuView(visible, options).children[0].custom_id}
    apply = AsyncMock(return_value=service.RoleMenuOutcome())
    reply = AsyncMock(return_value=None)
    monkeypatch.setattr(service, "_apply", apply)
    monkeypatch.setattr(service.menus_db, "get_selection", AsyncMock(return_value=current))
    monkeypatch.setattr(rmv, "_require_member", lambda _: (member, guild))
    monkeypatch.setattr(rmv, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(rmv, "safe_followup", reply)
    monkeypatch.setattr(rmv.role_menu_counter, "schedule_count_refresh", MagicMock())
    if style == "button":
        await rmv._handle_toggle(interaction, 1, 10)
    else:
        await rmv._handle_selection(interaction, 1, [10])
    if change == "none":
        apply.assert_awaited_once()
    else:
        apply.assert_not_awaited()
        assert "out of date" in reply.await_args.args[1]
        assert reply.await_args.kwargs["ephemeral"]



@pytest.mark.asyncio
@pytest.mark.parametrize("style", ["button", "dropdown"])
@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("later", [
    "same", "roles", "rules", "description", "rename", "permissions",
    "cancel", "rejoin", "expired", "late",
])
async def test_old_click_with_current_message(monkeypatch, style, legacy, later):
    from datetime import datetime, timedelta, timezone

    from services import reaction_role_service as service

    guild = FakeGuild([FakeRole(10), FakeRole(20)])
    guild.id = 1
    member = MagicMock(id=42, joined_at=datetime.now(timezone.utc), roles=[guild.get_role(20)])
    guild.fetch_member = AsyncMock(return_value=member)
    old = dict(_menu(style), guild_id=1)
    old_options = _opts() if style == "button" else _opts()[:1]
    current = dict(old, mode="unique" if style == "button" else "normal", role_ids=[10, 20])
    post = MagicMock(id=555, guild=guild)
    post.channel.id = 9
    post.embeds = [rmv.build_menu_embed(current, _opts(), guild)]
    fresh = rmv.RoleMenuView(current, _opts(), legacy=legacy)
    post.components = [discord.ActionRow(row) for row in fresh.to_components()]
    original = rmv.RoleMenuView(old, old_options, legacy=legacy)
    interaction = MagicMock(message=post, channel_id=9, user=member, guild=guild)
    interaction.data = {"custom_id": original.children[0].custom_id}
    interaction.edit_original_response = AsyncMock()
    apply = AsyncMock(return_value=service.RoleMenuOutcome())
    reply = AsyncMock(return_value=None)
    monkeypatch.setattr(service, "_apply", apply)
    monkeypatch.setattr(service.menus_db, "get_selection", AsyncMock(return_value=current))
    monkeypatch.setattr(rmv, "_require_member", lambda _: (member, guild))
    monkeypatch.setattr(rmv, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(rmv, "safe_followup", reply)
    monkeypatch.setattr(rmv.role_menu_counter, "schedule_count_refresh", MagicMock())
    if style == "button":
        await rmv._handle_toggle(interaction, 1, 10)
    else:
        await rmv._handle_selection(interaction, 1, [])
    apply.assert_not_awaited()
    assert reply.await_args.kwargs["ephemeral"]
    if not legacy:
        assert "out of date" in reply.await_args.args[1]
        return
    assert "Remove <@&20> (`20`)" in reply.await_args.args[1]
    review = reply.await_args.kwargs["view"]
    interaction.message = MagicMock(id=999)
    interaction.data = {"custom_id": review.confirm.custom_id}
    if later == "expired":
        review.deadline = 0
    elif later == "late":
        async def late(_):
            review.deadline = 0
            return member
        guild.fetch_member.side_effect = late
    elif later == "roles":
        member.roles.clear()
    elif later == "rename":
        guild.get_role(20).name = "Different purpose"
    elif later == "permissions":
        guild.get_role(20).permissions = discord.Permissions.all()
    elif later == "description":
        current["description"] = "New purpose"
    elif later == "rules":
        current["mode"] = "verify"
    elif later == "rejoin":
        member.joined_at += timedelta(days=1)
    elif later == "cancel":
        await review.cancel.callback(interaction)
    await review.confirm.callback(interaction)
    await review.confirm.callback(interaction)
    if later == "same":
        apply.assert_awaited_once()
        assert apply.await_args.kwargs["to_remove"] == (20,)
        assert interaction.edit_original_response.await_args.kwargs["view"] is None
    else:
        apply.assert_not_awaited()
    post.edit.assert_not_called()



@pytest.mark.asyncio
@pytest.mark.parametrize("dropdown", [False, True])
@pytest.mark.parametrize("failure", ["missing", "network", "twice", "already_done", "component"])
async def test_lost_receipt_only_edits_own_thinking_response(monkeypatch, dropdown, failure):
    from services import reaction_role_service as service

    response = discord.InteractionResponseType
    interaction = MagicMock(channel_id=9)
    interaction.user = MagicMock(spec=discord.Member)
    interaction.message.id = 555
    interaction.response.type = response.deferred_channel_message if failure == "already_done" else None
    fallback = MagicMock(delete=AsyncMock())
    interaction.edit_original_response = AsyncMock(return_value=fallback)
    if failure == "twice":
        interaction.edit_original_response.side_effect = OSError()

    async def defer(interaction, **kwargs):
        assert kwargs == {"ephemeral": True, "thinking": True}
        interaction.response.type = (
            response.deferred_message_update if failure == "component" else response.deferred_channel_message
        )
        return True

    reply = AsyncMock(return_value=None)
    if failure == "network":
        reply.side_effect = OSError()
    action = AsyncMock(return_value=service.RoleMenuOutcome(receipt="Saved once."))
    monkeypatch.setattr(rmv, "safe_defer", defer)
    monkeypatch.setattr(rmv, "safe_followup", reply)
    monkeypatch.setattr(rmv.role_menu_counter, "schedule_count_refresh", MagicMock())
    monkeypatch.setattr(service, "apply_selection" if dropdown else "toggle_role", action)
    if dropdown:
        await rmv._handle_selection(interaction, 1, [10])
    else:
        await rmv._handle_toggle(interaction, 1, 10)
    action.assert_awaited_once()
    reply.assert_awaited_once_with(interaction, "Saved once.", ephemeral=True)
    interaction.message.edit.assert_not_called()
    if failure in ("already_done", "component"):
        interaction.edit_original_response.assert_not_awaited()
    else:
        interaction.edit_original_response.assert_awaited_once()
        assert interaction.edit_original_response.await_args.kwargs["content"] == "Saved once."
        if failure != "twice":
            fallback.delete.assert_awaited_once_with(delay=15)


@pytest.mark.parametrize("style", ["button", "dropdown"])
@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("title", "Public updates"),
        ("description", "Pings everyone"),
        ("card_text", "Now public"),
        ("hide_title", True),
        ("hide_banner_title", True),
    ],
)
def test_changed_menu_purpose_invalidates_saved_click(style, key, value):
    menu = _menu(style)
    old = rmv.RoleMenuView(menu, _opts())
    revised = rmv.RoleMenuView({**menu, key: value}, _opts())
    assert old.children[0].custom_id != revised.children[0].custom_id
    assert len(revised.children[0].custom_id) <= 100


@pytest.fixture(autouse=True)
def _ordinary_timers(monkeypatch):
    monkeypatch.setattr("utils.db.role_menus.shared_choice_ids", AsyncMock(return_value=set()))
    monkeypatch.setattr("utils.db.role_grants.list_for_member", AsyncMock(return_value=[]))
