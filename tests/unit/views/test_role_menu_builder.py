"""The role-menu builder: one message, always a preview, no roles before posting."""

from __future__ import annotations

import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from services.reaction_role_service import RoleOption, ensure_color_role
from utils import role_menu_presentation as presentation
from utils.role_menu_draft import DraftRole, RoleMenuDraft, staff_power
from views.roles import role_menu_builder as rmb

_SOURCE = Path(rmb.__file__)


class _Role:
    def __init__(self, rid: int, name: str, **powers: bool) -> None:
        self.id, self.name, self.mention = rid, name, f"<@&{rid}>"
        self.permissions = SimpleNamespace(**powers)
        self.members: list = []


def _perms(**missing: bool) -> SimpleNamespace:
    names = ("view_channel", "send_messages", "send_messages_in_threads")
    names += ("embed_links", "attach_files")
    return SimpleNamespace(**{name: missing.get(name, True) for name in names})


def _channel(cid: int = 9, name: str = "roles", **missing: bool) -> MagicMock:
    channel = MagicMock(spec=discord.TextChannel)
    channel.id, channel.name, channel.mention = cid, name, f"<#{cid}>"
    channel.permissions_for.return_value = _perms(**missing)
    channel.send = AsyncMock(return_value=SimpleNamespace(id=777))
    return channel


@pytest.fixture
def world(monkeypatch):
    """A made-up server: three roles, and a service that remembers what it is told."""
    roles = [
        _Role(1, "Regular"),
        _Role(2, "Staff", moderate_members=True),
        _Role(3, "Artist"),
    ]
    channel = _channel()
    guild = SimpleNamespace(
        id=5, roles=roles, features=[], me=object(), text_channels=[channel],
        get_member=lambda uid: SimpleNamespace(id=uid, guild_permissions=discord.Permissions.all()),
    )

    def resolve_role(_guild, *, role_id=None, name=None):
        for role in roles:
            if (role_id and role.id == role_id) or (name and role.name == name):
                return role
        return None

    monkeypatch.setattr(rmb.resources, "resolve_role", resolve_role)
    monkeypatch.setattr(rmb, "member_has_perms_or_owner", lambda *_a, **_k: True)
    monkeypatch.setattr(
        rmb.role_feasibility, "manageable_roles", lambda found, **_k: (list(found), [])
    )
    monkeypatch.setattr(
        rmb.role_feasibility,
        "evaluate_role",
        lambda *_a, **_k: SimpleNamespace(ok=True),
    )
    shown: list[dict] = []

    async def safe_edit(_interaction, **kwargs):
        shown.append(kwargs)
        return True

    monkeypatch.setattr(rmb, "safe_edit", safe_edit)
    monkeypatch.setattr(rmb, "safe_defer", AsyncMock(return_value=True))

    saved: dict[int, dict] = {}

    async def create_menu(**fields):
        saved[50] = {**fields, "menu_id": 50, "message_id": None}
        return 50

    async def ensure(_guild, *, name, **_kwargs):
        roles.append(_Role(100 + len(roles), name))
        return roles[-1].id, True, ""

    service = SimpleNamespace(
        RoleOption=RoleOption,
        create_menu=AsyncMock(side_effect=create_menu),
        update_menu=AsyncMock(),
        delete_menu=AsyncMock(),
        get_menu=AsyncMock(side_effect=lambda mid: saved.get(mid)),
        get_menu_options=AsyncMock(side_effect=lambda mid: saved[mid]["options"]),
        list_menus=AsyncMock(side_effect=lambda _gid: list(saved.values())),
        set_menu_message=AsyncMock(),
        set_menu_location=AsyncMock(),
        ensure_color_role=AsyncMock(side_effect=ensure),
    )
    for name, fake in vars(service).items():
        monkeypatch.setattr(f"services.reaction_role_service.{name}", fake)
    return SimpleNamespace(
        guild=guild,
        roles=roles,
        channel=channel,
        service=service,
        shown=shown,
        saved=saved,
    )


def _press() -> SimpleNamespace:
    return SimpleNamespace(
        user=SimpleNamespace(id=42),
        client=MagicMock(),
        channel=None,
        response=SimpleNamespace(send_message=AsyncMock(), send_modal=AsyncMock()),
        followup=SimpleNamespace(send=AsyncMock()),
    )


def _builder(
    world, draft: RoleMenuDraft | None = None, **kwargs
) -> rmb.RoleMenuBuilder:
    return rmb.RoleMenuBuilder(
        SimpleNamespace(id=42), world.guild, world.channel, draft=draft, **kwargs
    )


def _labels(view) -> list[str]:
    return [c.label for c in view.children if isinstance(c, discord.ui.Button)]


def _menu(view, starts: str) -> discord.ui.Select:
    return next(
        c
        for c in view.children
        if isinstance(c, discord.ui.Select) and c.placeholder.startswith(starts)
    )


def _tick(view, *names: str) -> list[str]:
    """The values a person sends who leaves exactly *names* ticked."""
    select = _menu(view, "Tick the roles")
    return [o.value for o in select.options if o.label in names]


# -- the two rules of the owner ---------------------------------------------


def test_nothing_in_the_builder_opens_a_second_menu_message() -> None:
    """Steps replace the message. Only private refusals or recovery notes may stand alone."""
    tree = ast.parse(_SOURCE.read_text(encoding="utf-8"))
    sends = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and (
            ast.unparse(node.func).endswith(".send_message")
            or ast.unparse(node.func).endswith("followup.send")
            or ast.unparse(node.func) == "safe_followup"
        )
    ]
    assert len(sends) == 4
    for reason in ("Manage Roles", "latest controls", "out of date", "confirm the update"):
        assert sum(reason in ast.unparse(send) for send in sends) == 1
    for send in sends:
        assert {kw.arg: ast.literal_eval(kw.value) for kw in send.keywords} == {"ephemeral": True}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "screen", ["main", "roles", "ready", "rule", "channel", "look"]
)
@pytest.mark.parametrize("style", ["dropdown", "button"])
async def test_every_step_shows_the_menu_itself(world, screen, style) -> None:
    draft = RoleMenuDraft(
        title="Colours",
        style=style,
        mode="unique",
        roles=[DraftRole("Red", emoji="🔴")],
    )
    view = _builder(world, draft)
    await view._show(_press(), screen)
    step = world.shown[-1]
    assert step["view"] is view
    assert step["embed"].title == "Colours"
    assert "🔴 **Red**" in step["embed"].fields[0].value
    assert "what members will see" in step["content"]
    first = [c for c in view.children if c.row == 0]
    if style == "button":
        assert [c.label for c in first] == ["Red"]
    else:
        assert [c.placeholder for c in first] == ["Pick one…"]


@pytest.mark.parametrize("count", [0, 1, 11, 25])
@pytest.mark.parametrize("style", ["dropdown", "button"])
@pytest.mark.parametrize(
    "screen", ["main", "roles", "ready", "rule", "channel", "look"]
)
def test_every_step_fits_in_a_discord_message(world, count, style, screen) -> None:
    draft = RoleMenuDraft(
        style=style,
        card_template="banner",
        roles=[DraftRole(f"Role {n}") for n in range(count)],
    )
    world.roles.extend(_Role(1000 + n, f"More {n}") for n in range(60))
    view = _builder(world, draft)
    view._choices = [DraftRole(r.name, r.id) for r in world.roles]
    view._pack = "gaming"
    view.screen = screen
    view._draw()
    assert view.to_components()  # raises when a row is too full
    assert len(view.children) <= 25
    assert max(c.row for c in view.children) <= 4


def test_the_first_step_says_what_every_kind_is(world) -> None:
    view = _builder(world)
    options = _menu(view, "What should").options
    assert all(o.description for o in options)
    assert len(options) == len(presentation.templates()) + 1


# -- what went wrong on 28 December -----------------------------------------


@pytest.mark.asyncio
async def test_a_ready_made_menu_brings_roles_but_makes_none_yet(world) -> None:
    view = _builder(world)
    await view._pick_recipe(_press(), ["colour_roles"])
    assert [r.name for r in view.draft.roles][:2] == ["Red", "Orange"]
    assert "🚀 Post and make 6 new roles" in _labels(view)
    world.service.ensure_color_role.assert_not_awaited()


@pytest.mark.asyncio
async def test_ticking_an_own_role_keeps_the_roles_already_chosen(world) -> None:
    view = _builder(
        world, RoleMenuDraft(roles=[DraftRole("Crimson"), DraftRole("Gold")])
    )
    press = _press()
    await view._open_roles(press)
    ticked = [o.label for o in _menu(view, "Tick").options if o.default]
    assert ticked == ["Crimson", "Gold"]
    await _menu(view, "Tick")._pick(press, _tick(view, "Crimson", "Gold", "Regular"))
    assert [r.name for r in view.draft.roles] == ["Crimson", "Gold", "Regular"]
    await _menu(view, "Tick")._pick(press, _tick(view, "Gold", "Regular"))
    assert [r.name for r in view.draft.roles] == ["Gold", "Regular"]


@pytest.mark.asyncio
async def test_existing_namesakes_keep_ids_across_picker_pages(world) -> None:
    world.roles.extend(_Role(1000 + n, f"Extra {n}") for n in range(25))
    world.roles.append(_Role(9, "Regular"))
    view = _builder(world, RoleMenuDraft())
    press = _press()
    await view._open_roles(press)
    for page, rid in enumerate((9, 1)):
        if page:
            await view._turn(1)(press)
        select = _menu(view, "Tick")
        pick = next(o for o in select.options if o.label == "Regular")
        assert pick.description == f"In your server · ID {rid}"
        await select._pick(press, [pick.value])
    assert [r.role_id for r in view.draft.roles] == [9, 1]


@pytest.mark.asyncio
async def test_namesake_staff_choices_require_individual_consent(world) -> None:
    world.roles.append(_Role(8, "Regular", ban_members=True))
    world.roles.append(_Role(9, "Regular", moderate_members=True))
    view = _builder(world, RoleMenuDraft())
    press = _press()
    await view._open_roles(press)
    select = _menu(view, "Tick")
    labels = [o.description for o in select.options if o.label == "Regular"]
    assert "can time out members" in labels[0]
    assert labels[0].endswith("ID 9")
    await select._pick(press, _tick(view, "Regular"))
    assert [r.role_id for r in view.draft.roles] == [1]
    assert "ID 9" in world.shown[-1]["content"]
    await view._allow_staff(press)
    assert view.screen == "staff"
    assert "ID 8" in world.shown[-1]["content"]
    await view._refuse_staff(press)
    assert view.screen == "roles"
    assert {item.role_id for item in view._allowed} == {9}
    assert [r.role_id for r in view.draft.roles] == [1, 9]


@pytest.mark.asyncio
async def test_staff_consent_expires_on_rename_or_permission_change(world) -> None:
    view = _builder(world, RoleMenuDraft(roles=[DraftRole("Staff", 2)]))
    press = _press()
    staff = world.roles[1]
    staff.permissions = discord.Permissions(moderate_members=True)
    await view._commit(press)
    staff.name = "Review team"
    await view._allow_staff(press)
    assert view.screen == "staff" and not view._allowed
    assert "Review team" in world.shown[-1]["content"]
    await view._allow_staff(press)
    staff.permissions.send_messages = True
    await view._commit(press)
    assert view.screen == "staff"
    assert "can time out members" in world.shown[-1]["content"]
    await view._allow_staff(press)
    staff.permissions.administrator = True
    await view._commit(press)
    assert view.screen == "staff"
    assert "can do everything" in world.shown[-1]["content"]
    world.channel.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_declining_first_staff_role_does_not_approve_second(world) -> None:
    world.roles.append(_Role(9, "Second", ban_members=True))
    draft = RoleMenuDraft(roles=[DraftRole("Staff", 2), DraftRole("Second", 9)])
    view = _builder(world, draft)
    press = _press()
    await view._commit(press)
    await view._refuse_staff(press)
    assert view.screen == "staff" and not view._allowed
    assert "ID 9" in world.shown[-1]["content"]
    await view._allow_staff(press)
    assert [r.role_id for r in draft.roles] == [9]
    assert {item.role_id for item in view._allowed} == {9}
    world.channel.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_ticks_on_another_page_stay(world) -> None:
    world.roles.extend(_Role(1000 + n, f"More {n:02}") for n in range(40))
    view = _builder(world, RoleMenuDraft(roles=[DraftRole("Crimson")]))
    press = _press()
    await view._open_roles(press)
    await view._turn(1)(press)
    name = _menu(view, "Tick").options[0].label
    await _menu(view, "Tick")._pick(press, _tick(view, name))
    assert [r.name for r in view.draft.roles] == ["Crimson", name]


@pytest.mark.asyncio
async def test_a_staff_role_needs_an_extra_yes(world) -> None:
    view = _builder(world, RoleMenuDraft())
    press = _press()
    await view._open_roles(press)
    staff = next(o for o in _menu(view, "Tick").options if o.label == "Staff")
    assert "can time out members" in staff.description
    await _menu(view, "Tick")._pick(press, _tick(view, "Staff", "Regular"))
    assert [r.name for r in view.draft.roles] == ["Regular"]
    assert view.screen == "staff"
    assert "Every member could give this to themselves" in world.shown[-1]["content"]
    await view._allow_staff(press)
    assert [r.name for r in view.draft.roles] == ["Regular", "Staff"]
    assert view.screen == "roles"


@pytest.mark.asyncio
async def test_a_role_that_became_staff_is_asked_about_before_posting(world) -> None:
    view = _builder(world, RoleMenuDraft(roles=[DraftRole("Mods")]))
    world.roles.append(_Role(8, "Mods", ban_members=True))
    await view._commit(_press())
    assert view.screen == "staff"
    world.channel.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_posted_menu_is_the_preview_and_names_no_role_twice(world) -> None:
    view = _builder(world, RoleMenuDraft(roles=[DraftRole("Regular", 1)]))
    await view._show(_press(), "main")
    preview = world.shown[-1]["embed"]
    await view._commit(_press())
    posted = world.channel.send.await_args.kwargs["embed"]
    assert posted.to_dict() == preview.to_dict()
    assert posted.fields[0].value == "<@&1>"


# -- posting ----------------------------------------------------------------


@pytest.mark.asyncio
async def test_posting_makes_the_roles_then_the_menu_in_the_same_message(world) -> None:
    view = _builder(world, RoleMenuDraft(roles=[DraftRole("Red", emoji="🔴")]))
    press = _press()
    await view._commit(press)
    assert world.saved[50]["options"][0].emoji == "🔴"
    world.service.set_menu_message.assert_awaited_once_with(
        50, 777, guild_id=5, expected_channel_id=9
    )
    assert view.screen == "posted"
    assert "I made 1 new role." in world.shown[-1]["content"]
    press.response.send_message.assert_not_awaited()
    press.followup.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_channel_without_rights_is_refused_before_a_role_is_made(world) -> None:
    world.channel.permissions_for.return_value = _perms(send_messages=False)
    view = _builder(world, RoleMenuDraft(roles=[DraftRole("Red")]))
    await view._commit(_press())
    assert "Send Messages" in world.shown[-1]["content"]
    world.service.ensure_color_role.assert_not_awaited()
    world.service.create_menu.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_role_that_fails_posts_nothing_and_a_retry_makes_no_double(
    world,
) -> None:
    view = _builder(world, RoleMenuDraft(roles=[DraftRole("Red"), DraftRole("Blue")]))
    works = world.service.ensure_color_role.side_effect
    calls: list[str] = []

    async def fails_once(guild, *, name, **kwargs):
        calls.append(name)
        if calls == ["Red", "Blue"]:
            return None, False, "too many roles"
        return await works(guild, name=name, **kwargs)

    world.service.ensure_color_role.side_effect = fails_once
    await view._commit(_press())
    assert "too many roles" in world.shown[-1]["content"]
    assert "I did make: Red" in world.shown[-1]["content"]
    world.channel.send.assert_not_awaited()
    await view._commit(_press())
    assert calls == ["Red", "Blue", "Blue"]
    world.channel.send.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [400, 403, 404, 429])
async def test_a_refused_message_leaves_no_menu_behind(world, status) -> None:
    world.channel.send.side_effect = discord.HTTPException(MagicMock(status=status), "no")
    view = _builder(world, RoleMenuDraft(roles=[DraftRole("Regular", 1)]))
    await view._commit(_press())
    world.service.delete_menu.assert_awaited_once()
    assert view.screen == "main" and view.menu_id is None


@pytest.mark.asyncio
async def test_a_second_press_on_post_does_nothing(world) -> None:
    view = _builder(world, RoleMenuDraft(roles=[DraftRole("Regular", 1)]))
    view._busy = True
    await view._commit(_press())
    world.service.create_menu.assert_not_awaited()


# -- changing and copying ---------------------------------------------------


def _saved_menu(**changes) -> dict:
    return {
        "menu_id": 6,
        "guild_id": 5,
        "channel_id": 9,
        "message_id": 70,
        "title": "Games",
        "description": None,
        "style": "button",
        "mode": "unique",
        "max_roles": 0,
        "theme": "game",
        "show_counts": True,
        **changes,
    }


def test_changing_a_menu_keeps_its_emoji_and_settings(world) -> None:
    view = rmb.RoleMenuBuilder.from_menu(
        SimpleNamespace(id=42),
        world.guild,
        _saved_menu(),
        [RoleOption(1, "🎮", "Old name")],
        channel=world.channel,
    )
    assert view.menu_id == 6
    assert view.draft.roles == [DraftRole("Regular", 1, "🎮")]
    assert view.draft.show_counts and view.draft.rule == "one"
    assert "💾 Save" in _labels(view)
    assert not any("📍" in label for label in _labels(view))  # saving moves no message


def test_a_copy_becomes_a_new_menu(world) -> None:
    view = rmb.RoleMenuBuilder.from_menu(
        SimpleNamespace(id=42),
        world.guild,
        _saved_menu(),
        [RoleOption(1, None, "Regular")],
        as_copy=True,
        channel=world.channel,
    )
    assert view.menu_id is None
    assert view.draft.title == "Games (copy)"
    assert "🚀 Post" in _labels(view)


@pytest.mark.asyncio
async def test_deleting_asks_first(world) -> None:
    world.saved[6] = _saved_menu(options=[RoleOption(1, None, "Regular")])
    with patch.object(rmb.resources, "resolve_channel", return_value=None):
        view = rmb.RoleMenuListView(SimpleNamespace(id=42), world.guild, world.channel)
        embed = await view.build_embed()
        assert "Pick one · 1 role · in <#9>" in embed.description
        await view._open(_press(), ["6"])
        assert "what members see" in world.shown[-1]["content"]
        await view._ask_delete(_press())
        world.service.delete_menu.assert_not_awaited()
        assert "can't be undone" in world.shown[-1]["content"]
        await view._delete(_press())
        world.service.delete_menu.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_failed_repost_keeps_the_old_message(world, monkeypatch) -> None:
    world.saved[6] = _saved_menu(options=[RoleOption(1, None, "Regular")])
    world.channel.send.side_effect = discord.HTTPException(MagicMock(status=500), "no")
    monkeypatch.setattr(
        rmb.resources, "resolve_channel", lambda *_a, **_k: world.channel
    )
    view = rmb.RoleMenuListView(SimpleNamespace(id=42), world.guild, world.channel)
    await view._open(_press(), ["6"])
    await view._repost(_press())
    world.channel.fetch_message.assert_not_called()
    world.service.set_menu_location.assert_not_awaited()


# -- small parts ------------------------------------------------------------


@pytest.mark.asyncio
async def test_without_manage_roles_no_press_works(world, monkeypatch) -> None:
    monkeypatch.setattr(rmb, "member_has_perms_or_owner", lambda *_a, **_k: False)
    press = _press()
    assert await _builder(world).interaction_check(press) is False
    assert await rmb._WordsModal(_builder(world)).interaction_check(press) is False


@pytest.mark.parametrize(
    ("rule", "mode", "limit"),
    [
        ("one", "unique", 0),
        ("any", "normal", 0),
        ("3", "normal", 3),
        ("keep", "verify", 0),
    ],
)
def test_the_rule_in_words_is_the_rule_in_the_database(rule, mode, limit) -> None:
    draft = RoleMenuDraft(max_roles=9)
    draft.set_rule(rule)
    assert (draft.mode, draft.max_roles, draft.rule) == (mode, limit, rule)


@pytest.mark.parametrize(
    ("text", "colour"),
    [("blue", "#3498db"), ("#FF8800", "#ff8800"), ("ff8800", "#ff8800"), ("sky", None)],
)
def test_a_colour_by_name_or_code(text, colour) -> None:
    assert rmb.read_colour(text) == colour


def test_an_ordinary_role_has_no_staff_power() -> None:
    assert staff_power(_Role(1, "Regular", send_messages=True)) is None
    assert staff_power(_Role(2, "Boss", administrator=True)) == "can do everything"


@pytest.mark.parametrize(
    ("name", "asks"),
    [
        ("Staff", True),
        ("Senior Mod", True),
        ("🛡️ admins", True),
        ("Modern art", False),
        ("Regular", False),
    ],
)
def test_a_staff_name_asks_without_any_right(name: str, asks: bool) -> None:
    """Seen live on 28 December: such a role can still open private channels."""
    assert bool(staff_power(_Role(1, name))) is asks


@pytest.mark.asyncio
async def test_duplicate_names_need_an_explicit_role(world) -> None:
    world.roles.append(_Role(9, "regular"))
    view = _builder(world, RoleMenuDraft(roles=[DraftRole("Regular")]))
    await view._commit(_press())
    world.service.ensure_color_role.assert_not_awaited()
    world.channel.send.assert_not_awaited()
    assert "Several roles" in world.shown[-1]["content"]


@pytest.mark.asyncio
async def test_a_missing_role_never_publishes_a_partial_menu(world) -> None:
    view = _builder(
        world, RoleMenuDraft(roles=[DraftRole("Gone", 71), DraftRole("New")])
    )
    await view._commit(_press())
    world.service.ensure_color_role.assert_not_awaited()
    world.channel.send.assert_not_awaited()
    assert len(view.draft.roles) == 2


@pytest.mark.asyncio
async def test_a_saved_role_does_not_authorise_new_staff_power(world) -> None:
    view = _builder(world, RoleMenuDraft(roles=[DraftRole("Staff", 2)]))
    await view._commit(_press())
    assert view.screen == "staff"
    world.channel.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_changed_choices_stop_creation_before_save(world) -> None:
    world.saved[6] = _saved_menu(options=[RoleOption(3, None, "Artist")])
    view = _builder(
        world,
        RoleMenuDraft(roles=[DraftRole("Regular", 1), DraftRole("New")]),
        menu_id=6,
    )
    await view._commit(_press())
    world.service.ensure_color_role.assert_not_awaited()
    world.service.update_menu.assert_not_awaited()


@pytest.mark.asyncio
async def test_guide_and_advanced_keep_the_same_unpublished_draft(world) -> None:
    draft = RoleMenuDraft(roles=[DraftRole("Regular", 1), DraftRole("Blue")])
    view = _builder(world, draft)
    for screen in ("guide", "look", "main", "guide", "review", "cancel", "main"):
        await view._show(_press(), screen)
        assert view.draft is draft
        assert len(draft.roles) == 2
        assert len(view.children) <= 25
    world.service.ensure_color_role.assert_not_awaited()
    world.channel.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_another_editor_changed_only_the_title(world) -> None:
    options = [RoleOption(1, None, "Regular")]
    menu = _saved_menu(options=options)
    view = rmb.RoleMenuBuilder.from_menu(_press().user, world.guild, menu, options, channel=world.channel)
    world.saved[6] = {**menu, "title":"Edited elsewhere"}
    await view._commit(_press())
    world.service.update_menu.assert_not_awaited()
    assert "Reopen" in world.shown[-1]["content"]


@pytest.mark.asyncio
async def test_two_editors_cannot_both_save_the_same_version(world, monkeypatch) -> None:
    options = [RoleOption(1, None, "Regular")]
    menu = world.saved[6] = _saved_menu(options=options)
    monkeypatch.setattr(rmb.resources, "resolve_channel", lambda *_a, **_k: None)

    async def write(**fields):
        # Yield after validation so the second editor sees the same stored title.
        await asyncio.sleep(0)
        menu["title"] = fields["title"]

    world.service.update_menu.side_effect = write

    async def edit(title):
        draft = RoleMenuDraft.from_menu(menu, options)
        expected = rmb.publishing.snapshot(draft)
        draft.title = title
        return await rmb.publishing.publish(
            _press().client,
            world.guild,
            _press().user,
            draft,
            menu_id=6,
            saved={1},
            expected=expected,
        )

    results = await asyncio.gather(edit("Monday"), edit("Tuesday"))
    assert sorted(result.kind for result in results) == ["refused", "unreached"]
    assert world.service.update_menu.await_count == 1
    assert (await edit("Wednesday")).done
    assert menu["title"] == "Wednesday"


@pytest.mark.asyncio
async def test_interrupted_save_releases_the_editor(world) -> None:
    world.service.get_menu.side_effect = asyncio.CancelledError
    with pytest.raises(asyncio.CancelledError):
        await rmb.publishing.publish(
            _press().client, world.guild, _press().user, RoleMenuDraft(), menu_id=6
        )
    world.service.get_menu.side_effect = lambda mid: None
    result = await rmb.publishing.publish(
        _press().client, world.guild, _press().user, RoleMenuDraft(), menu_id=6
    )
    assert result.kind == "gone"


@pytest.mark.parametrize(
    "screen",
    "main guide templates review roles ready rule channel look staff cancel".split(),
)
def test_unsaved_editor_explains_recovery(world, screen):
    view = _builder(world)
    view.screen = screen
    text = view.content()
    assert "10 minutes idle" in text and "restart" in text
    assert "`!rolemenu` to start again" in text
    view.menu_id = 123
    assert "`!rolemenu` to reopen the saved menu" in view.content()
    view.screen = "posted"
    assert "expire" not in view.content()


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["stopped", "busy", "changed", "moved"])
async def test_old_form_cannot_replace_the_latest_role_editor(world, reason):
    builder = _builder(world, RoleMenuDraft())
    modal = rmb._WordsModal(builder)
    press = _press()
    assert await modal.interaction_check(press)
    if reason == "stopped":
        builder.stop()
    elif reason == "busy":
        builder._busy = True
    elif reason == "changed":
        builder.draft.title = "Newer title"
    else:
        builder.screen = "posted"
    assert not await modal.interaction_check(press)
    press.response.send_message.assert_awaited_once()
    assert press.response.send_message.await_args.kwargs["ephemeral"]


@pytest.mark.asyncio
@pytest.mark.parametrize("delete", [True, False])
@pytest.mark.parametrize(
    "change",
    [
        {"title": "Updated"},
        {"message_id": 9876},
        {"options": [RoleOption(3, None, "Artist")]},
    ],
)
async def test_old_preview_cannot_replace_or_delete_new_menu(world, delete, change):
    world.saved[6] = _saved_menu(options=[RoleOption(1, None, "Regular")])
    view = rmb.RoleMenuListView(SimpleNamespace(id=42), world.guild, world.channel)
    await view._open(_press(), ["6"])
    if delete:
        await view._ask_delete(_press())
    world.saved[6] = {**world.saved[6], **change}
    await view._act(_press(), delete=delete)
    world.service.delete_menu.assert_not_awaited()
    world.channel.send.assert_not_awaited()
    world.service.set_menu_location.assert_not_awaited()
    assert "menu changed" in world.shown[-1]["content"]
    assert view.menu == world.saved[6]
    assert "Delete the menu" not in _labels(view)


@pytest.mark.asyncio
async def test_repost_blocks_delete_until_cancelled(world, monkeypatch):
    monkeypatch.setattr(rmb.resources, "resolve_channel", lambda *_a, **_k: None)
    world.saved[6] = _saved_menu(options=[RoleOption(1, None, "Regular")])
    view = rmb.RoleMenuListView(SimpleNamespace(id=42), world.guild, world.channel)
    await view._open(_press(), ["6"])
    await view._ask_delete(_press())
    started = asyncio.Event()

    async def stalled(*args, **kwargs):
        started.set()
        await asyncio.Event().wait()

    with patch.object(rmb.publishing, "post_again", side_effect=stalled):
        other = rmb.RoleMenuListView(SimpleNamespace(id=42), world.guild, world.channel)
        await other._open(_press(), ["6"])
        task = asyncio.create_task(other._repost(_press()))
        try:
            await asyncio.wait_for(started.wait(), timeout=2)
            await view._delete(_press())
            world.service.delete_menu.assert_not_awaited()
            assert "being updated" in world.shown[-1]["content"]
        finally:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
    await view._ask_delete(_press())
    await view._delete(_press())
    world.service.delete_menu.assert_awaited_once()


@pytest.mark.asyncio
async def test_quick_start_keeps_design_and_posts_only_replacement_roles(
    world, monkeypatch
):
    menus = rmb.RoleMenuListView(_press().user, world.guild, world.channel)
    await menus.build_embed()
    assert "colour_roles" in {o.value for o in _menu(menus, "Create").options}
    await menus._quick_start(_press(), ["colour_roles"])
    view = world.shown[-1]["view"]
    title, theme = view.draft.title, view.draft.theme
    assert view.draft.roles
    assert any(isinstance(c, discord.ui.ChannelSelect) for c in view.children)
    await view._replace_suggestions(_press())
    assert view.screen == "roles" and not view.draft.roles
    assert (view.draft.title, view.draft.theme) == (title, theme)
    await view._add(_press(), [DraftRole("Regular", 1)])
    target = _channel(12, "welcome")
    monkeypatch.setattr(rmb.resources, "resolve_channel", lambda *a, **k: target)
    await view._pick_channel(_press(), 12)
    await view._commit(_press())
    target.send.assert_awaited_once()
    world.channel.send.assert_not_awaited()
    world.service.ensure_color_role.assert_not_awaited()
    assert [o.role_id for o in world.saved[50]["options"]] == [1]


@pytest.mark.asyncio
@pytest.mark.parametrize("message_hidden", [True, False])
@pytest.mark.parametrize("banner_hidden", [True, False])
async def test_title_choices_survive_post_and_web_edit(
    world, message_hidden, banner_hidden
):
    draft = RoleMenuDraft(
        title="Team", card_template="banner", roles=[DraftRole("Regular", 1)]
    )
    view = _builder(world, draft)
    await view._show(_press(), "look")
    if message_hidden:
        await view._toggle_title(_press())
    if banner_hidden:
        await view._toggle_banner_title(_press())
    await view._commit(_press())
    assert world.channel.send.await_args.kwargs["embed"].title == (
        None if message_hidden else "Team"
    )
    saved = world.saved[50]
    loaded = RoleMenuDraft.from_menu(saved, saved["options"])
    web = RoleMenuDraft.from_json(loaded.as_json())
    assert (web.title, web.hide_title, web.hide_banner_title) == (
        "Team",
        message_hidden,
        banner_hidden,
    )


@pytest.mark.asyncio
async def test_start_from_scratch_goes_directly_to_role_picker(world):
    menus = rmb.RoleMenuListView(_press().user, world.guild, world.channel)
    await menus._new(_press())
    view = world.shown[-1]["view"]
    assert view.screen == "roles"
    assert not view.draft.roles
    assert _menu(view, "Tick").options


@pytest.mark.asyncio
async def test_clear_template_keeps_manual_additions_and_reselected_roles(world):
    view = _builder(world)
    await view._pick_recipe(_press(), ["colour_roles"])
    original = list(view.draft.roles)
    assert len(original) > 1
    await view._open_roles(_press())
    await view._set_ticks(_press(), original, set(range(1, len(original))))
    await view._add(_press(), [original[0], DraftRole("Regular", 1), DraftRole("New")])
    await view._show(_press(), "main")
    assert "Remove suggested roles" in _labels(view)
    await view._replace_suggestions(_press())
    assert view.draft.roles == [original[0], DraftRole("Regular", 1), DraftRole("New")]
    await view._show(_press(), "main")
    assert "Remove suggested roles" not in _labels(view)
    await view._commit(_press())
    assert [opt.label for opt in world.saved[50]["options"]] == [
        original[0].name,
        "Regular",
        "New",
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["partial", "send"])
async def test_failed_template_post_can_clear_suggestions_with_new_ids(world, failure):
    view = _builder(world)
    await view._pick_recipe(_press(), ["colour_roles"])
    title, theme = view.draft.title, view.draft.theme
    await view._add(_press(), [DraftRole("Regular", 1), DraftRole("Custom")])
    if failure == "partial":
        create = world.service.ensure_color_role.side_effect
        second_name = view.draft.roles[1].name

        async def fail_second(guild, *, name, **kwargs):
            if name == second_name:
                return None, False, "role limit"
            return await create(guild, name=name, **kwargs)

        world.service.ensure_color_role.side_effect = fail_second
    else:
        world.channel.send.side_effect = discord.HTTPException(
            MagicMock(status=403), "no"
        )
    await view._commit(_press())
    assert view.screen == "main" and view.menu_id is None
    assert view.draft.roles[0].role_id is not None
    assert view.draft.roles[1].is_new == (failure == "partial")
    assert "Remove suggested roles" in _labels(view)
    await view._replace_suggestions(_press())
    assert [r.name for r in view.draft.roles] == ["Regular", "Custom"]
    assert (view.draft.title, view.draft.theme) == (title, theme)
    world.channel.send.side_effect = None
    await view._commit(_press())
    assert [o.label for o in world.saved[50]["options"]] == ["Regular", "Custom"]
    assert sum(r.name == "Custom" for r in world.roles) == 1


@pytest.mark.asyncio
async def test_switching_templates_offers_a_way_back_without_discarding_work(world):
    view = _builder(world)
    await view._pick_recipe(_press(), ["colour_roles"])
    await view._add(_press(), [DraftRole("Custom")])
    before = view.draft
    await next(
        c for c in view.children if getattr(c, "label", "") == "🎭 Templates"
    ).callback(_press())
    assert "replace" in view.content()
    await next(
        c for c in view.children if getattr(c, "label", "") == "Keep editing"
    ).callback(_press())
    assert view.draft is before and view.screen == "main"
    assert "Remove suggested roles" in _labels(view)


@pytest.mark.asyncio
@pytest.mark.parametrize("changed", [{"message_id": 750}, {"channel_id": 999}])
async def test_save_cannot_overwrite_relocated_menu(world, changed):
    options = [RoleOption(1, None, "Regular")]
    menu = _saved_menu(options=options)
    view = rmb.RoleMenuBuilder.from_menu(
        _press().user, world.guild, menu, options, channel=world.channel
    )
    view.draft.title = "My change"
    world.saved[6] = {**menu, **changed}
    await view._commit(_press())
    world.service.update_menu.assert_not_awaited()
    assert "Reopen" in world.shown[-1]["content"]


@pytest.mark.asyncio
async def test_new_post_reserved_until_bound(world):
    started, release = asyncio.Event(), asyncio.Event()

    async def delayed_send(**_kwargs):
        started.set()
        await release.wait()
        return SimpleNamespace(id=777)

    world.channel.send.side_effect = delayed_send
    builder = _builder(world, RoleMenuDraft(roles=[DraftRole("Regular", 1)]))
    pending = asyncio.create_task(builder._commit(_press()))
    try:
        await asyncio.wait_for(started.wait(), 2)
        menu = world.saved[50]
        result = await rmb.publishing.act_on_preview(
            _press().client, world.guild, _press().user, 50,
            rmb.publishing.menu_revision(menu, menu["options"]), delete=True
        )
        assert result.kind == "refused" and "being updated" in result.words
        world.service.delete_menu.assert_not_awaited()
    finally:
        release.set()
        await pending
    world.service.set_menu_message.assert_awaited_once_with(
        50, 777, guild_id=5, expected_channel_id=9
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["save", "delete", "repost"])
async def test_access_revoked_during_revision_read(world, action):
    options = [RoleOption(1, None, "Regular")]
    menu = world.saved[6] = _saved_menu(options=options)
    async def revoked(_mid):
        world.guild.get_member = lambda _uid: None
        return options
    world.service.get_menu_options.side_effect = revoked
    if action == "save":
        editor = rmb.RoleMenuBuilder.from_menu(
            _press().user, world.guild, menu, options, channel=world.channel
        )
        await editor._commit(_press())
        assert "Manage Roles" in world.shown[-1]["content"]
    else:
        result = await rmb.publishing.act_on_preview(
            _press().client, world.guild, _press().user, 6,
            rmb.publishing.menu_revision(menu, options), delete=action == "delete",
            elsewhere=world.channel,
        )
        assert result.kind == "refused" and "Manage Roles" in result.words
    world.service.update_menu.assert_not_awaited()
    world.service.delete_menu.assert_not_awaited()
    world.channel.send.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", [408, 500, 503, "timeout", "link", "link_ack"])
async def test_uncertain_create_retains_menu_against_both_retries(world, fault):
    delivered = []
    world.guild.get_channel = lambda _: world.channel
    world.service.get_menu.side_effect = lambda mid: dict(world.saved[mid])

    async def send(**kwargs):
        delivered.append(777)
        if fault == "timeout":
            raise TimeoutError
        if isinstance(fault, int):
            raise discord.HTTPException(MagicMock(status=fault), "lost reply")
        return SimpleNamespace(id=777)

    async def link(menu_id, message_id, **_guard):
        if fault == "link_ack":
            world.saved[menu_id]["message_id"] = message_id
        raise RuntimeError("link interrupted")

    world.channel.send.side_effect = send
    world.service.set_menu_message.side_effect = link
    world.service.delete_menu.side_effect = lambda **kw: world.saved.pop(kw["menu_id"])
    view = _builder(world, RoleMenuDraft(roles=[DraftRole("Regular", 1)]))
    await view._commit(_press())
    assert view.menu_id == 50 and "check" in world.shown[-1]["content"].lower()
    world.service.delete_menu.assert_not_awaited()
    assert world.saved[50]["message_id"] == (777 if fault == "link_ack" else None)

    # The in-memory channel reservation is gone, as after a restart.
    stale = await rmb.publishing.publish(
        MagicMock(),
        world.guild,
        _press().user,
        view.draft,
        channel=world.channel,
        require_admin=True,
        seen_menus=[],
    )
    assert stale.kind == "refused" and "Reload" in stale.words
    await view._commit(_press())
    world.service.create_menu.assert_awaited_once()
    assert delivered == [777]


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", [403, 408, 503, "timeout", "link", "read", "link_ack", "cleanup"])
async def test_repost_distinguishes_rejection_from_uncertainty(world, monkeypatch, fault):
    monkeypatch.setattr(rmb.resources, "resolve_channel", lambda *_a, **_k: world.channel)
    options = [RoleOption(1, None, "Regular")]
    world.saved[6] = _saved_menu(options=options)
    revision = rmb.publishing.menu_revision(world.saved[6], options)
    old = AsyncMock()
    world.channel.fetch_message = AsyncMock(return_value=old)
    if fault == "cleanup":
        old.delete.side_effect = TimeoutError
    if isinstance(fault, int):
        world.channel.send.side_effect = discord.HTTPException(MagicMock(status=fault), "lost")
    if fault == "timeout":
        world.channel.send.side_effect = TimeoutError

    async def link(menu_id, channel_id, message_id, **_guard):
        if fault in ("link_ack", "cleanup"):
            world.saved[menu_id] = dict(world.saved[menu_id], channel_id=channel_id, message_id=message_id)
        if fault == "read":
            world.service.get_menu.side_effect = OSError
        if fault != "cleanup":
            raise RuntimeError("link interrupted")

    world.service.set_menu_location.side_effect = link

    async def repost():
        return await rmb.publishing.act_on_preview(
            MagicMock(), world.guild, _press().user, 6, revision, delete=False,
            require_admin=True,
        )

    result = await repost()
    if fault in ("link_ack", "cleanup"):
        assert result.kind == "posted"
        assert result.url.endswith("/9/777")
        assert ("old message 70" in result.words) == (fault == "cleanup")
        old.delete.assert_awaited_once()
        assert (await repost()).kind == "refused"  # stale dashboard submission
    else:
        old.delete.assert_not_awaited()
        assert world.saved[6]["message_id"] == 70
        assert result.kind == ("refused" if fault == 403 else "uncertain")
        if fault != 403:
            assert "check" in result.words.lower()
    world.channel.send.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["admin", "manage", "name"])
async def test_gradient_fallback_rechecks_editor_and_name(world, change):
    world.guild.features = ["ENHANCED_ROLE_COLORS"]
    actor = world.guild.get_member(42)
    world.guild.get_member = lambda _: actor
    world.service.ensure_color_role.side_effect = ensure_color_role

    async def reject(*args, **kwargs):
        if change == "name":
            world.roles.append(_Role(32, "Sea"))
        else:
            actor.guild_permissions.administrator = False
            actor.guild_permissions.manage_roles = change == "admin"
        return SimpleNamespace(
            applied=[], failed=[SimpleNamespace(http_status=400)], first_error="rejected"
        )

    with patch("services.role_lifecycle_service.RoleLifecycleService.apply", side_effect=reject) as make:
        result = await rmb.publishing.publish(
            MagicMock(), world.guild, actor,
            RoleMenuDraft(roles=[DraftRole("Sea", secondary="#ffaa00")]),
            channel=world.channel, require_admin=change == "admin", seen_menus=[],
        )
    make.assert_awaited_once()
    assert result.kind == "refused"
    world.service.create_menu.assert_not_awaited()


@pytest.mark.asyncio
async def test_existing_role_deleted_while_creating_another(world):
    draft = RoleMenuDraft(roles=[DraftRole("Regular", 1), DraftRole("Blue")])
    create = world.service.ensure_color_role.side_effect

    async def gone(*args, **kwargs):
        result = await create(*args, **kwargs)
        world.roles.pop(0)
        return result

    world.service.ensure_color_role.side_effect = gone
    result = await rmb.publishing.publish(
        _press().client, world.guild, _press().user, draft, channel=world.channel
    )
    assert result.kind == "refused" and "Regular" in result.words
    assert "Blue" in result.words and draft.roles[1].role_id
    world.service.create_menu.assert_not_awaited()
    world.channel.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_role_id_alone_is_not_staff_consent(world):
    result = await rmb.publishing.publish(
        _press().client, world.guild, _press().user,
        RoleMenuDraft(roles=[DraftRole("Staff", 2)]), channel=world.channel, allowed={2}
    )
    assert result.kind == "staff"
    world.service.create_menu.assert_not_awaited()


@pytest.mark.asyncio
async def test_staff_power_gained_during_initial_link_preparation(world):
    read = world.service.get_menu_options.side_effect
    async def escalated(mid):
        world.roles[0].permissions = discord.Permissions(administrator=True)
        return read(mid)

    world.service.get_menu_options.side_effect = escalated
    result = await rmb.publishing.publish(
        _press().client, world.guild, _press().user,
        RoleMenuDraft(roles=[DraftRole("Regular", 1)]), channel=world.channel
    )
    assert result.kind == "staff"
    world.service.delete_menu.assert_awaited_once()
    world.channel.send.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("dashboard", [False, True])
@pytest.mark.parametrize("case", ["staff", "moved", "deleted", "hierarchy", "ordinary", "linked"])
async def test_repost_reviews_unlinked_or_relocated_choices(world, monkeypatch, dashboard, case):
    options = [RoleOption(3, None, "Artist"), RoleOption(1, None, "Regular")]
    linked = case in ("linked", "moved")
    menu = world.saved[6] = _saved_menu(options=options, message_id=70 if linked else None)
    revision = rmb.publishing.menu_revision(menu, options)
    resolve = None if case == "moved" else world.channel
    monkeypatch.setattr(rmb.resources, "resolve_channel", lambda *_a, **_k: resolve)
    target = _channel(10) if case == "moved" else world.channel
    world.channel.fetch_message = AsyncMock(return_value=AsyncMock())

    async def read_options(mid):
        # The saved revision stays identical while Discord changes during I/O.
        if case in ("staff", "moved", "linked"):
            world.roles[0].permissions = discord.Permissions(manage_messages=True)
        elif case == "deleted":
            world.roles.pop(0)
            world.roles.append(_Role(4, "Regular"))
        elif case == "hierarchy":
            monkeypatch.setattr(
                rmb.role_feasibility, "evaluate_role",
                lambda role, **kw: SimpleNamespace(ok=role.id != 1, code="above"),
            )
            monkeypatch.setattr(rmb.role_feasibility, "remedy_for", lambda _: "Check hierarchy")
        return world.saved[mid]["options"]

    world.service.get_menu_options.side_effect = read_options
    result = await rmb.publishing.act_on_preview(
        MagicMock(), world.guild, _press().user, 6, revision,
        delete=False, require_admin=dashboard, elsewhere=target,
    )
    if case in ("ordinary", "linked"):
        assert result.kind == "posted"
        target.send.assert_awaited_once()
        world.service.set_menu_location.assert_awaited_once_with(
            6, target.id, 777, guild_id=5, expected_channel_id=9,
            expected_message_id=70 if linked else None,
        )
    else:
        assert result.kind == "refused"
        assert ("Copy" if case in ("staff", "moved") else "Change") in result.words
        target.send.assert_not_awaited()
        world.service.set_menu_location.assert_not_awaited()
        world.service.delete_menu.assert_not_awaited()
        world.service.update_menu.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", ["fetch", "delete", "forbidden", "unknown", "missing", "ok"])
async def test_repost_reports_old_message_cleanup(world, monkeypatch, fault):
    monkeypatch.setattr(rmb.resources, "resolve_channel", lambda *_a, **_k: world.channel)
    world.saved[6] = _saved_menu(options=[RoleOption(1, None, "Regular")])
    old = AsyncMock()
    world.channel.fetch_message = AsyncMock(return_value=old)
    if fault == "fetch":
        world.channel.fetch_message.side_effect = TimeoutError
    elif fault == "delete":
        old.delete.side_effect = OSError
    elif fault == "forbidden":
        old.delete.side_effect = discord.Forbidden(MagicMock(status=403), "denied")
    elif fault in ("missing", "unknown"):
        old.delete.side_effect = discord.NotFound(
            MagicMock(status=404), {"code": 10008 if fault == "missing" else 0}
        )

    async def link(menu_id, channel_id, message_id, **_guard):
        world.saved[menu_id] = dict(world.saved[menu_id], channel_id=channel_id, message_id=message_id)

    world.service.set_menu_location.side_effect = link
    view = rmb.RoleMenuListView(_press().user, world.guild, world.channel)
    await view._open(_press(), ["6"])
    await view._repost(_press())
    assert world.saved[6]["message_id"] == 777
    world.channel.send.assert_awaited_once()
    world.channel.fetch_message.assert_awaited_once_with(70)
    note = world.shown[-1]["content"]
    assert "Posted again" in note
    if fault in ("ok", "missing"):
        assert "old message" not in note
    else:
        assert "old message 70" in note and "do not repost" in note.lower()


@pytest.mark.asyncio
async def test_repost_stops_when_reconnect_replaces_guild(world):
    options = [RoleOption(1, None, "Regular")]
    menu = world.saved[6] = _saved_menu(options=options, message_id=None)
    bot = MagicMock(spec=discord.Client)
    bot.get_guild.return_value = world.guild

    async def reconnect(mid):
        bot.get_guild.return_value = SimpleNamespace(id=world.guild.id)
        return world.saved[mid]["options"]

    world.service.get_menu_options.side_effect = reconnect
    result = await rmb.publishing.act_on_preview(
        bot, world.guild, _press().user, 6, rmb.publishing.menu_revision(menu, options),
        delete=False, elsewhere=world.channel,
    )
    assert result.kind == "refused"
    assert "Reopen" in result.words
    world.channel.send.assert_not_awaited()
    world.service.set_menu_location.assert_not_awaited()


async def test_cancelled_new_post_cannot_create_again_in_same_editor(world):
    world.guild.get_channel = lambda _: world.channel
    world.service.set_menu_message.side_effect = asyncio.CancelledError
    view = _builder(world, RoleMenuDraft(roles=[DraftRole("Regular", 1)]))
    with pytest.raises(asyncio.CancelledError):
        await view._commit(_press())
    world.service.set_menu_message.side_effect = None
    await view._commit(_press())
    world.service.create_menu.assert_awaited_once()
    world.channel.send.assert_awaited_once()
    world.service.delete_menu.assert_not_awaited()
    assert "Check the channel" in world.shown[-1]["content"]
    assert "!rolemenu" in world.shown[-1]["content"]


async def test_cancelled_defer_still_allows_first_post(world):
    world.guild.get_channel = lambda _: world.channel
    view = _builder(world, RoleMenuDraft(roles=[DraftRole("Regular", 1)]))
    with patch.object(rmb, "safe_defer", AsyncMock(side_effect=asyncio.CancelledError)):
        with pytest.raises(asyncio.CancelledError):
            await view._commit(_press())
    world.service.create_menu.assert_not_awaited()
    await view._commit(_press())
    world.channel.send.assert_awaited_once()
    assert view.menu_id == 50


async def test_unreached_edit_points_to_fresh_menu_before_retry(world):
    view = _builder(world, RoleMenuDraft(roles=[DraftRole("Regular", 1)]), menu_id=50)
    result = SimpleNamespace(kind="unreached", words="Saved.")
    with patch.object(rmb.publishing, "publish", AsyncMock(return_value=result)):
        await view._commit(_press())
    words = world.shown[-1]["content"]
    assert "!rolemenu" in words and "Change" in words
    assert "confirm the post is missing" in words
    world.channel.send.assert_not_awaited()


@pytest.mark.parametrize("failure", ["cancel", "lost", "timeout"])
async def test_repost_uncertainty_requires_new_panel(world, monkeypatch, failure):
    world.saved[6] = _saved_menu(options=[RoleOption(1, None, "Regular")])
    monkeypatch.setattr(rmb.resources, "resolve_channel", lambda *_a, **_k: world.channel)
    view = rmb.RoleMenuListView(SimpleNamespace(id=42), world.guild, world.channel)
    await view._open(_press(), ["6"])
    if failure == "timeout":
        world.channel.send.side_effect = TimeoutError
    else:
        world.service.set_menu_location.side_effect = (
            asyncio.CancelledError if failure == "cancel" else OSError
        )
    if failure == "cancel":
        with pytest.raises(asyncio.CancelledError):
            await view._repost(_press())
    else:
        await view._repost(_press())
    world.service.set_menu_location.side_effect = None
    world.channel.send.side_effect = None
    await view._repost(_press())
    world.channel.send.assert_awaited_once()
    assert "Check the channel" in world.shown[-1]["content"]
    assert "!rolemenu" in world.shown[-1]["content"]
    assert not any(getattr(item, "label", "") == "📤 Post it again" for item in view.children)
    await view._open(_press(), ["6"])
    await view._repost(_press())
    world.channel.send.assert_awaited_once()
    world.saved[7] = _saved_menu(
        menu_id=7, message_id=71, options=[RoleOption(1, None, "Regular")]
    )
    await view._open(_press(), ["7"])
    assert any(getattr(item, "label", "") == "📤 Post it again" for item in view.children)
    await view._repost(_press())
    assert world.channel.send.await_count == 2
    await view._open(_press(), ["6"])
    await view._repost(_press())
    assert world.channel.send.await_count == 2


async def test_repost_rejection_can_retry_after_permissions_return(world, monkeypatch):
    world.saved[6] = _saved_menu(options=[RoleOption(1, None, "Regular")])
    monkeypatch.setattr(rmb.resources, "resolve_channel", lambda *_a, **_k: world.channel)
    view = rmb.RoleMenuListView(SimpleNamespace(id=42), world.guild, world.channel)
    await view._open(_press(), ["6"])
    world.channel.send.side_effect = discord.Forbidden(MagicMock(status=403), "denied")
    await view._repost(_press())
    world.channel.send.side_effect = None
    await view._repost(_press())
    assert world.channel.send.await_count == 2
    world.service.set_menu_location.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "readback", ["missing", "menu_id", "guild_id", "channel_id", "message_id", "committed"]
)
async def test_repost_links_and_cleans_only_the_previewed_source(world, monkeypatch, readback):
    monkeypatch.setattr(rmb.resources, "resolve_channel", lambda *_a, **_k: world.channel)
    options = [RoleOption(1, None, "Regular")]
    menu = world.saved[6] = _saved_menu(options=options)
    revision = rmb.publishing.menu_revision(menu, options)
    old = AsyncMock()
    world.channel.fetch_message = AsyncMock(return_value=old)
    bot = MagicMock()

    async def send(**kwargs):
        # Even if the caller refreshes its copy while Discord accepts the post,
        # the original location still governs both the write and cleanup.
        menu.update(channel_id=10, message_id=71)
        if readback == "missing":
            del world.saved[6]
        else:
            current = world.saved[6] = _saved_menu(options=options, message_id=777)
            if readback != "committed":
                current[readback] += 1
        return SimpleNamespace(id=777)

    world.channel.send.side_effect = send
    world.service.set_menu_location.side_effect = RuntimeError("link not acknowledged")
    result = await rmb.publishing.act_on_preview(
        bot, world.guild, _press().user, 6, revision, delete=False, require_admin=True
    )
    world.channel.send.assert_awaited_once()
    world.service.set_menu_location.assert_awaited_once_with(
        6, 9, 777, guild_id=5, expected_channel_id=9, expected_message_id=70
    )
    world.service.delete_menu.assert_not_awaited()
    if readback == "committed":
        assert result.kind == "posted"
        world.channel.fetch_message.assert_awaited_once_with(70)
        old.delete.assert_awaited_once()
        bot.add_view.assert_called_once()
    else:
        assert result.kind == "uncertain" and "check" in result.words.lower()
        world.channel.fetch_message.assert_not_awaited()
        old.delete.assert_not_awaited()
        bot.add_view.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("changed", [{"guild_id": 8}, {"channel_id": 10}, {"message_id": 71}])
async def test_first_post_stops_if_the_saved_destination_changed(world, changed):
    async def moved(menu_id):
        return {**world.saved[menu_id], **changed}

    world.service.get_menu.side_effect = moved
    view = _builder(world, RoleMenuDraft(roles=[DraftRole("Regular", 1)]))
    await view._commit(_press())
    world.service.create_menu.assert_awaited_once()
    world.channel.send.assert_not_awaited()
    world.service.set_menu_message.assert_not_awaited()
    world.service.delete_menu.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["recheck", "forbidden"])
async def test_failed_first_post_cannot_clean_up_a_competing_link(world, stage):
    def recheck():
        if stage == "recheck":
            world.saved[50]["message_id"] = 71
            return rmb.publishing.Published("refused", "Permissions changed.")
        return None

    async def forbidden(**kwargs):
        world.saved[50]["message_id"] = 71
        raise discord.Forbidden(MagicMock(status=403), "denied")

    async def cleanup(*, menu_id, unpublished_channel_id=None, **kwargs):
        if unpublished_channel_id is not None and world.saved[menu_id]["message_id"]:
            raise RuntimeError("another worker linked the menu")
        del world.saved[menu_id]

    world.channel.send.side_effect = forbidden
    world.service.delete_menu.side_effect = cleanup
    result = await rmb.publishing._post(
        _press().client, world.guild, _press().user,
        RoleMenuDraft(roles=[DraftRole("Regular", 1)]), world.channel, "", recheck,
    )

    assert result.kind == "uncertain" and result.menu_id == 50
    assert "check" in result.words.lower()
    assert world.saved[50]["message_id"] == 71
    assert world.channel.send.await_count == int(stage == "forbidden")
    world.service.set_menu_message.assert_not_awaited()
    world.service.delete_menu.assert_awaited_once_with(
        menu_id=50, guild_id=5, actor_id=42, unpublished_channel_id=9
    )


@pytest.mark.asyncio
async def test_recovered_link_with_denied_history_rejects_stale_retry(world, monkeypatch):
    """A lost reply and denied old-message lookup must not lead to another post."""
    monkeypatch.setattr(rmb.resources, "resolve_channel", lambda *_a, **_k: world.channel)
    options = [RoleOption(1, None, "Regular")]
    menu = world.saved[6] = _saved_menu(options=options)
    revision = rmb.publishing.menu_revision(menu, options)
    bot = MagicMock()
    old = AsyncMock()
    world.channel.fetch_message = AsyncMock(
        return_value=old, side_effect=discord.Forbidden(MagicMock(status=403), "denied")
    )

    async def lost_reply(menu_id, channel_id, message_id, **_guard):
        world.saved[menu_id] = dict(menu, channel_id=channel_id, message_id=message_id)
        raise TimeoutError

    world.service.set_menu_location.side_effect = lost_reply
    args = (bot, world.guild, _press().user, 6, revision)
    result = await rmb.publishing.act_on_preview(*args, delete=False, require_admin=True)
    assert result.kind == "posted" and world.saved[6]["message_id"] == 777
    assert "old message 70" in result.words and "do not repost" in result.words.lower()
    world.channel.fetch_message.side_effect = None
    retry = await rmb.publishing.act_on_preview(*args, delete=False, require_admin=True)
    assert retry.kind == "refused" and "changed" in retry.words
    world.channel.send.assert_awaited_once()
    world.service.set_menu_location.assert_awaited_once()
    world.channel.fetch_message.assert_awaited_once_with(70)
    bot.add_view.assert_called_once()
    old.delete.assert_not_awaited()
    world.service.delete_menu.assert_not_awaited()
