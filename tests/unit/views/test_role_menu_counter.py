"""Tests for views.roles.role_menu_counter — the live sign-up counter.

Covers the two pieces of real logic, CI-safe with no Discord/DB:
* ``collect_counts`` — the one-pass current-holder math (per-role + a distinct
  total that never double-counts a member holding two of the menu's roles).
* the debounced refresh — coalescing a click-burst into one trailing edit, and
  the edit re-reading live counts (bailing cleanly when counts were turned off).
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from views.roles import role_menu_counter as counter


class FakeRole:
    def __init__(self, rid: int, name: str = "Role", members: list | None = None) -> None:
        self.id = rid
        self.name = name
        self.members = members or []


class FakeMember:
    def __init__(self, *role_ids: int) -> None:
        self.roles = [FakeRole(r) for r in role_ids]


class FakeGuild:
    def __init__(self, members: list[FakeMember]) -> None:
        self.members = members


class _RosterMember:
    def __init__(self, uid: int, display_name: str) -> None:
        self.id = uid
        self.display_name = display_name

    @property
    def mention(self) -> str:
        return f"<@{self.id}>"


class _RosterGuild:
    def __init__(self, roles: list[FakeRole]) -> None:
        self._roles = {r.id: r for r in roles}

    def get_role(self, rid: int) -> FakeRole | None:
        return self._roles.get(rid)


# ---------------------------------------------------------------------------
# collect_counts — the one-pass current-holder math
# ---------------------------------------------------------------------------


def test_collect_counts_tallies_each_role():
    guild = FakeGuild([FakeMember(10), FakeMember(10), FakeMember(20)])
    per_role, total = counter.collect_counts(guild, [10, 20])
    assert per_role == {10: 2, 20: 1}
    assert total == 3


def test_collect_counts_distinct_total_never_double_counts():
    # One member holds BOTH menu roles → counted once in the distinct total.
    guild = FakeGuild([FakeMember(10, 20), FakeMember(10)])
    per_role, total = counter.collect_counts(guild, [10, 20])
    assert per_role == {10: 2, 20: 1}
    assert total == 2  # two distinct members, not three role-holdings


def test_collect_counts_role_with_no_holders_is_zero():
    guild = FakeGuild([FakeMember(10)])
    per_role, total = counter.collect_counts(guild, [10, 20, 30])
    assert per_role == {10: 1, 20: 0, 30: 0}
    assert total == 1


def test_collect_counts_ignores_roles_outside_the_menu():
    guild = FakeGuild([FakeMember(10, 999)])  # 999 isn't a menu role
    per_role, total = counter.collect_counts(guild, [10])
    assert per_role == {10: 1}
    assert total == 1


def test_collect_counts_empty_role_list():
    guild = FakeGuild([FakeMember(10)])
    assert counter.collect_counts(guild, []) == ({}, 0)


def test_collect_counts_tolerates_unchunked_guild():
    """A guild with no cached members yields zeros, never an error."""
    per_role, total = counter.collect_counts(SimpleNamespace(members=None), [10])
    assert per_role == {10: 0}
    assert total == 0


# ---------------------------------------------------------------------------
# format helpers
# ---------------------------------------------------------------------------


def test_format_count_badge():
    assert counter.format_count(12) == "👥 12"


def test_format_total_pluralises():
    assert counter.format_total(1) == "👥 1 person signed up"
    assert counter.format_total(0) == "👥 0 people signed up"
    assert counter.format_total(5) == "👥 5 people signed up"


# ---------------------------------------------------------------------------
# build_roster_embed — "who's in" per option
# ---------------------------------------------------------------------------


def _roster_menu() -> dict:
    return {"menu_id": 1, "title": "Event RSVP", "theme": "announcement"}


def test_roster_lists_each_option_with_its_holders():
    going = FakeRole(10, "Going", [_RosterMember(1, "Alice"), _RosterMember(2, "Bob")])
    maybe = FakeRole(20, "Maybe", [])
    guild = _RosterGuild([going, maybe])
    options = [
        {"role_id": 10, "label": "Going", "emoji": None},
        {"role_id": 20, "label": "Maybe", "emoji": None},
    ]
    embed = counter.build_roster_embed(_roster_menu(), options, guild)
    assert embed.title == "👥 Who's in — Event RSVP"
    going_field = next(f for f in embed.fields if f.name.startswith("Going"))
    assert going_field.name == "Going · 2"
    assert "<@1>" in going_field.value and "<@2>" in going_field.value
    maybe_field = next(f for f in embed.fields if f.name.startswith("Maybe"))
    assert maybe_field.name == "Maybe · 0"
    assert maybe_field.value == "—"


def test_busy_roster_keeps_all_roles_and_fits_one_embed():
    members = [_RosterMember(10**18 + i, f"U{i}") for i in range(90)]
    roles = [FakeRole(i, f"Role {i}" + "🎮" * 75, members) for i in range(1, 26)]
    menu = {**_roster_menu(), "title": "🎮" * 100}
    embed = counter.build_roster_embed(
        menu, [{"role_id": role.id} for role in roles], _RosterGuild(roles)
    )
    assert len(embed.fields) == 25
    content = embed.title
    for role, field in zip(roles, embed.fields, strict=True):
        assert field.name == f"{role.name} · 90"
        assert len(field.value) <= 1024
        shown = field.value.count("<@")
        assert shown > 0
        assert field.value.endswith(f"…and {90 - shown} more")
        content += field.name + field.value
    assert len(content.encode("utf-16-le")) // 2 <= 6000


def test_roster_skips_deleted_roles():
    going = FakeRole(10, "Going", [_RosterMember(1, "Alice")])
    guild = _RosterGuild([going])  # role 20 was deleted (not resolvable)
    options = [{"role_id": 10, "label": "Going"}, {"role_id": 20, "label": "Gone"}]
    embed = counter.build_roster_embed(_roster_menu(), options, guild)
    assert [f.name for f in embed.fields] == ["Going · 1"]


def test_roster_with_no_live_roles_has_a_description():
    guild = _RosterGuild([])
    embed = counter.build_roster_embed(_roster_menu(), [{"role_id": 99}], guild)
    assert not embed.fields
    assert embed.description


def test_join_members_truncates_with_tail():
    # 200 members of ~6-char mentions blow past the 1024 field cap → truncated.
    members = [_RosterMember(i, f"U{i}") for i in range(200)]
    text = counter._join_members(members)
    assert len(text) <= counter._ROSTER_FIELD_CAP
    assert "more" in text  # the elided-count tail is present


def test_join_members_empty_is_dash():
    assert counter._join_members([]) == "—"


# ---------------------------------------------------------------------------
# schedule_count_refresh — debounced, coalescing
# ---------------------------------------------------------------------------


def test_schedule_refresh_with_no_message_is_noop():
    # No running loop needed — returns before touching asyncio.
    counter.schedule_count_refresh(None, [1])


@pytest.mark.asyncio
async def test_shared_counts_coalesce_changed_roles_and_refresh_each_post_once():
    guild = SimpleNamespace(id=1, members=[FakeMember(10), FakeMember(20)])
    first = SimpleNamespace(
        id=555, guild=guild, channel=SimpleNamespace(id=2), edit=AsyncMock()
    )
    second = SimpleNamespace(
        id=556, guild=guild, channel=SimpleNamespace(id=3), edit=AsyncMock()
    )
    posts = [
        _counted_menu(555),
        dict(_counted_menu(556), menu_id=8, channel_id=3),
    ]
    options = [SimpleNamespace(role_id=i, label=None, emoji=None) for i in (10, 20)]
    with (
        patch.object(counter, "_DEBOUNCE_SECONDS", 0),
        patch(
            "utils.db.role_menus.pool.fetchall", new=AsyncMock(return_value=posts)
        ) as query,
        patch(
            "services.reaction_role_service.get_menu",
            new=AsyncMock(side_effect=lambda i: posts[i - 7]),
        ),
        patch(
            "services.reaction_role_service.get_menu_options",
            new=AsyncMock(return_value=options),
        ),
        patch.object(
            counter.resources, "resolve_channel", return_value=first.channel
        ) as resolve,
        patch.object(
            counter.resources,
            "resolve_role",
            side_effect=lambda g, role_id: SimpleNamespace(mention=f"<@&{role_id}>"),
        ),
    ):
        first.channel.get_partial_message = MagicMock(return_value=first)
        counter.schedule_count_refresh(second, [20])
        counter.schedule_count_refresh(second, [10, 20])
        await counter._pending[1]
    query.assert_awaited_once()
    sql, args = query.await_args.args
    assert args == (1, [10, 20], [])
    assert (
        "m.guild_id=$1" in sql
        and "m.show_counts" in sql
        and "m.message_id IS NOT NULL" in sql
    )
    resolve.assert_called_once_with(guild, channel_id=2)
    first.channel.get_partial_message.assert_called_once_with(555)
    for post in (first, second):
        post.edit.assert_awaited_once()
        embed = post.edit.await_args.kwargs["embed"]
        assert embed.fields[0].value.count("👥 1") == 2
        assert "2 people" in embed.footer.text
    assert 1 not in counter._pending


@pytest.mark.asyncio
async def test_click_during_refresh_starts_another_window_and_skips_missing_channel():
    message = SimpleNamespace(id=555, guild=SimpleNamespace(id=1))
    seen = []

    async def lookup(gid, roles, *, labels):
        assert labels == []
        seen.append((gid, roles))
        if len(seen) == 1:
            counter.schedule_count_refresh(message, [20])
        return [_counted_menu(999), _counted_menu(555)]

    with (
        patch.object(counter, "_DEBOUNCE_SECONDS", 0),
        patch("services.reaction_role_service.list_counted_posts", new=lookup),
        patch.object(counter.resources, "resolve_channel", return_value=None),
        patch.object(counter, "_run_refresh", new=AsyncMock()) as run,
    ):
        counter.schedule_count_refresh(message, [])
        assert 1 not in counter._pending
        counter.schedule_count_refresh(message, [10])
        await counter._pending[1]
    assert seen == [(1, [10]), (1, [20])]
    assert run.await_count == 2
    run.assert_awaited_with(message, 7, labels=False)


@pytest.mark.asyncio
@pytest.mark.parametrize("dropdown", [False, True])
async def test_uncounted_menu_changes_also_refresh_shared_roles(dropdown):
    from services import reaction_role_service as service
    from views.roles import role_menu_view as view

    interaction = MagicMock()
    interaction.user = MagicMock(spec=discord.Member)
    outcome = service.RoleMenuOutcome(added=(20,), removed=(10,))
    action = "apply_selection" if dropdown else "toggle_role"
    with (
        patch.object(service, action, new=AsyncMock(return_value=outcome)),
        patch.object(view, "safe_defer", new=AsyncMock(return_value=True)),
        patch.object(view, "safe_followup", new=AsyncMock(return_value=None)),
        patch.object(view, "_format_outcome", return_value="Changed"),
        patch.object(counter, "schedule_count_refresh") as schedule,
    ):
        if dropdown:
            await view._handle_selection(interaction, 7, [20])
        else:
            await view._handle_toggle(interaction, 7, 20)
    schedule.assert_called_once_with(interaction.message, (20, 10))


def _counted_menu(message_id):
    return {
        "menu_id": 7,
        "show_counts": True,
        "guild_id": 1,
        "channel_id": 2,
        "message_id": message_id,
    }


@pytest.mark.asyncio
async def test_run_refresh_edits_message_with_live_counts():
    """The trailing edit re-reads the menu + options and re-renders the embed."""
    counter._pending.clear()
    rendered = discord.Embed(title="rerendered")
    message = MagicMock()
    message.id = 555
    message.guild = SimpleNamespace(id=1, members=[])
    message.channel = SimpleNamespace(id=2)
    message.attachments = []
    message.edit = AsyncMock()

    opt = SimpleNamespace(role_id=10, emoji=None, label="Going")
    with (
        patch("asyncio.sleep", new=AsyncMock()),
        patch(
            "services.reaction_role_service.get_menu",
            new=AsyncMock(return_value=_counted_menu(message.id)),
        ),
        patch(
            "services.reaction_role_service.get_menu_options",
            new=AsyncMock(return_value=[opt]),
        ),
        patch(
            "views.roles.role_menu_view.build_menu_embed",
            return_value=rendered,
        ) as build,
    ):
        await counter._run_refresh(message, 7)

    build.assert_called_once()
    message.edit.assert_awaited_once()
    assert message.edit.await_args.kwargs["embed"] is rendered


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [
        {"show_counts": False},
        {"guild_id": 3},
        {"channel_id": 4},
        {"message_id": 999},
        {"message_id": None},
    ],
)
async def test_refresh_skips_disabled_or_replaced_post(change):
    menu = _counted_menu(556)
    message = SimpleNamespace(
        id=556,
        guild=SimpleNamespace(id=1),
        channel=SimpleNamespace(id=2),
        attachments=[],
        edit=AsyncMock(),
    )

    async def read_options(menu_id):
        menu.update(change)
        return []

    with (
        patch("asyncio.sleep", new=AsyncMock()),
        patch(
            "services.reaction_role_service.get_menu",
            new=AsyncMock(side_effect=lambda _: menu.copy()),
        ),
        patch("services.reaction_role_service.get_menu_options", new=read_options),
        patch("views.roles.role_menu_view.build_menu_embed") as build,
    ):
        await counter._run_refresh(message, 7)
    assert menu == {**_counted_menu(556), **change}
    build.assert_not_called()
    message.edit.assert_not_awaited()


@pytest.mark.asyncio
async def test_run_refresh_swallows_edit_failure():
    """A failed edit never propagates — the role mutation already succeeded."""
    counter._pending.clear()
    message = MagicMock()
    message.id = 557
    message.guild = SimpleNamespace(id=1, members=[])
    message.channel = SimpleNamespace(id=2)
    message.attachments = []
    message.edit = AsyncMock(side_effect=RuntimeError("boom"))
    with (
        patch("asyncio.sleep", new=AsyncMock()),
        patch(
            "services.reaction_role_service.get_menu",
            new=AsyncMock(return_value=_counted_menu(message.id)),
        ),
        patch(
            "services.reaction_role_service.get_menu_options",
            new=AsyncMock(return_value=[]),
        ),
        patch("views.roles.role_menu_view.build_menu_embed", return_value=discord.Embed()),
    ):
        await counter._run_refresh(message, 7)  # must not raise
    message.edit.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("template", "had_card", "has_card", "reposted"),
    [
        ("banner", False, True, False),
        (None, True, False, False),
        ("banner", True, True, False),
        ("banner", False, False, False),
        ("banner", False, True, True),
    ],
)
async def test_refresh_uses_current_banner(template, had_card, has_card, reposted):
    """Adding a card during debounce must not turn it into a loose attachment."""
    menu = {**_counted_menu(558), "card_template": template}
    card = SimpleNamespace(filename="role_menu_card.png")

    async def fetch(_message_id):
        if reposted:
            menu["message_id"] = 559
        return SimpleNamespace(attachments=[card] if has_card else [])

    channel = SimpleNamespace(id=2, fetch_message=AsyncMock(side_effect=fetch))
    message = SimpleNamespace(
        id=558,
        guild=SimpleNamespace(id=1, members=[]),
        channel=channel,
        attachments=[card] if had_card else [],
        edit=AsyncMock(),
    )
    with (
        patch("asyncio.sleep", new=AsyncMock()),
        patch(
            "services.reaction_role_service.get_menu",
            new=AsyncMock(side_effect=lambda _: menu.copy()),
        ),
        patch(
            "services.reaction_role_service.get_menu_options",
            new=AsyncMock(return_value=[]),
        ),
    ):
        await counter._run_refresh(message, 7)

    if template and not had_card:
        channel.fetch_message.assert_awaited_once_with(558)
    else:
        channel.fetch_message.assert_not_awaited()
    if reposted:
        message.edit.assert_not_awaited()
        return
    message.edit.assert_awaited_once()
    kwargs = message.edit.await_args.kwargs
    assert "attachments" not in kwargs
    expected = "attachment://role_menu_card.png" if has_card else None
    assert kwargs["embed"].image.url == expected


@pytest.mark.asyncio
async def test_refresh_holds_same_reservation_as_save_and_delete_until_discord_returns():
    from views.roles import role_menu_publish as publish

    menu = _counted_menu(555)
    started = asyncio.Event()
    release = asyncio.Event()

    async def delayed_edit(**_kwargs):
        started.set()
        await release.wait()

    message = SimpleNamespace(
        id=555, guild=SimpleNamespace(id=1), channel=SimpleNamespace(id=2),
        edit=delayed_edit,
    )
    actor = SimpleNamespace(id=42, guild_permissions=discord.Permissions.all())
    message.guild.get_member = lambda uid: actor
    with (
        patch("services.reaction_role_service.get_menu", return_value=menu),
        patch("services.reaction_role_service.get_menu_options", return_value=[]),
        patch("views.roles.role_menu_view.build_menu_embed", return_value=discord.Embed()),
        patch.object(publish, "delete_menu") as delete,
        patch.object(publish, "_publish") as save,
    ):
        async def remove():
            return await publish.act_on_preview(
                None, message.guild, actor, 7, publish.menu_revision(menu, []), delete=True
            )

        task = asyncio.create_task(counter._run_refresh(message, 7))
        try:
            await asyncio.wait_for(started.wait(), 2)
            assert (await remove()).kind == "refused"
            assert (await publish.publish(None, message.guild, None, None, menu_id=7)).kind == "refused"
            delete.assert_not_awaited()
            save.assert_not_awaited()
        finally:
            release.set()
            await task
        assert (await remove()).kind == "deleted"


@pytest.mark.asyncio
async def test_gateway_role_changes_coalesce_per_guild_and_ignore_nickname_changes(monkeypatch):
    from cogs.role_cog import RoleCog

    cog = object.__new__(RoleCog)
    guild = SimpleNamespace(id=100)
    other = SimpleNamespace(id=200)
    def member(guild, *roles):
        return SimpleNamespace(guild=guild, roles=[FakeRole(guild.id), *map(FakeRole, roles)])

    monkeypatch.setattr(counter, "_DEBOUNCE_SECONDS", 0)
    with patch("services.reaction_role_service.list_counted_posts", return_value=[]) as lookup:
        await cog.on_member_update(member(guild, 11), member(guild, 11))
        await cog.on_member_remove(member(guild))
        assert not counter._pending
        await cog.on_member_update(member(guild, 11, 12), member(guild, 11, 13))
        await cog.on_member_remove(member(guild, 14))
        await cog.on_guild_role_delete(SimpleNamespace(id=15, guild=guild))
        await cog.on_member_remove(member(other, 25))
        await asyncio.gather(counter._pending[100], counter._pending[200])
    assert sorted(c.args for c in lookup.await_args_list) == [(100, [12, 13, 14, 15]), (200, [25])]


@pytest.mark.asyncio
async def test_reconnect_repairs_even_deleted_roles_in_one_pass(monkeypatch):
    from cogs.role_cog import RoleCog

    cog = object.__new__(RoleCog)
    guild = SimpleNamespace(id=100)
    monkeypatch.setattr(counter, "_DEBOUNCE_SECONDS", 0)
    with patch("utils.db.role_menus.pool.fetchall", return_value=[]) as lookup:
        await cog.on_guild_available(guild)
        await cog.on_guild_role_delete(SimpleNamespace(id=15, guild=guild))
        await counter._pending[100]
    lookup.assert_awaited_once()
    sql, args = lookup.await_args.args
    assert args == (100, None, [])
    assert "IS NULL" in sql and "m.guild_id=$1" in sql


@pytest.mark.asyncio
async def test_bad_channel_cannot_prevent_refresh_in_another_thread(monkeypatch):
    guild = MagicMock(id=1)
    thread = MagicMock(spec=discord.Thread)
    guild.get_channel.return_value = None
    guild.get_thread.side_effect = [RuntimeError("gone"), thread]
    monkeypatch.setattr(counter, "_DEBOUNCE_SECONDS", 0)
    with (
        patch("services.reaction_role_service.list_counted_posts", return_value=[
            _counted_menu(555), dict(_counted_menu(556), menu_id=8, channel_id=3)
        ]),
        patch.object(counter, "_run_refresh") as run,
    ):
        counter.roles_changed(guild, [10])
        await counter._pending[1]
    thread.get_partial_message.assert_called_once_with(556)
    run.assert_awaited_once_with(thread.get_partial_message.return_value, 8, labels=False)


@pytest.mark.asyncio
async def test_pending_refresh_reloads_only_after_editor_releases():
    from views.roles import role_menu_publish as publish

    message = SimpleNamespace(
        id=555, guild=SimpleNamespace(id=1), channel=SimpleNamespace(id=2), edit=AsyncMock()
    )
    menu = _counted_menu(555)
    with (
        patch("services.reaction_role_service.get_menu", return_value=menu),
        patch("services.reaction_role_service.get_menu_options", return_value=[]) as options,
    ):
        async with publish.reserve_post(1, 7):
            task = asyncio.create_task(counter._run_refresh(message, 7))
            await asyncio.sleep(0)
            options.assert_not_awaited()
            menu["show_counts"] = False
        await task
        options.assert_awaited_once()
        message.edit.assert_not_awaited()


@pytest.mark.asyncio
async def test_reconnect_replaces_pending_message_with_fresh_guild_cache(monkeypatch):
    guild = MagicMock(id=1)
    old_message = SimpleNamespace(id=555, guild=SimpleNamespace(id=1))
    monkeypatch.setattr(counter, "_DEBOUNCE_SECONDS", 0)
    with (
        patch("services.reaction_role_service.list_counted_posts", return_value=[_counted_menu(555)]),
        patch.object(counter, "_run_refresh") as run,
    ):
        counter.schedule_count_refresh(old_message, [10])
        counter.roles_changed(guild, None)
        await counter._pending[1]
    run.assert_awaited_once_with(guild.get_channel(2).get_partial_message(555), 7, labels=True)


@pytest.mark.asyncio
@pytest.mark.parametrize(("style", "counts"), [("button", True), ("dropdown", False)])
async def test_rename_rebuilds_public_controls_and_private_roster_by_id(style, counts):
    from cogs.role_cog import RoleCog
    from views.roles.role_menu_view import RoleMenuView

    cog = object.__new__(RoleCog)
    cog.bot = SimpleNamespace()
    guild = _RosterGuild([FakeRole(10, "New"), FakeRole(20, "Old")])
    guild.id = 1
    guild.members = [FakeMember(10)]
    guild.get_role(10).mention = "<@&10>"
    guild.get_role(10).guild = guild
    guild.get_role(10).members = [_RosterMember(21, "Member")]
    menu = dict(_counted_menu(555), show_counts=counts, style=style)
    message = SimpleNamespace(
        id=555, guild=guild, channel=SimpleNamespace(id=2), edit=AsyncMock()
    )
    before = FakeRole(10, "Old")
    after = guild.get_role(10)
    option = SimpleNamespace(role_id=10, label="Old", emoji=None)
    with (
        patch.object(counter, "_DEBOUNCE_SECONDS", 0),
        patch("utils.db.role_menus.pool.fetchall", return_value=[menu]) as query,
        patch("services.reaction_role_service.get_menu", return_value=menu),
        patch("services.reaction_role_service.get_menu_options", return_value=[option]),
    ):
        await cog.on_guild_role_update(after, after)
        assert 1 not in counter._pending
        await cog.on_guild_role_update(before, after)
        counter.schedule_count_refresh(message, [20])
        await counter._pending[1]
    query.assert_awaited_once()
    sql, args = query.await_args.args
    assert args == (1, [10, 20], [10])
    assert "OR o.role_id=ANY($3::bigint[])" in sql
    message.edit.assert_awaited_once()
    kwargs = message.edit.await_args.kwargs
    assert "<@&10>" in kwargs["embed"].fields[0].value
    child = kwargs["view"].children[0]
    original = RoleMenuView(menu, [vars(option)]).children[0]
    prefix = "role_menu:7:role:10:" if style == "button" else "role_menu:7:select:"
    assert child.custom_id.startswith(prefix)
    assert child.custom_id == original.custom_id
    if style == "button":
        assert child.label == "New"
        assert "👥 1" in kwargs["embed"].fields[0].value
    else:
        assert [(o.label, o.value) for o in child.options] == [("New", "10")]
        assert len(kwargs["view"].children) == 1
    assert option.label == "Old"
    roster = counter.build_roster_embed(menu, [vars(option)], guild)
    assert roster.fields[0].name == "New · 1"


def test_live_labels_do_not_retarget_deleted_roles_or_mutate_saved_options():
    name = "A" * 80
    guild = _RosterGuild([FakeRole(12, name + "1"), FakeRole(13, name + "2")])
    saved = [{"role_id": i, "label": name + "1"} for i in (11, 12, 13)]
    rows = counter.live_options(guild, saved)
    assert rows[0] == {"role_id": 11, "label": "Unavailable · 11"}
    for row in rows[1:]:
        assert len(row["label"]) == 80
        assert row["label"].endswith(f" · {row['role_id']}")
    assert all(row["label"] == name + "1" for row in saved)


def test_name_matching_another_controls_suffix_stays_distinct():
    guild = _RosterGuild([FakeRole(10, "A"), FakeRole(11, "A"), FakeRole(12, "A · 10")])
    labels = counter.live_options(guild, [{"role_id": i} for i in (10, 11, 12)])
    assert len({row["label"] for row in labels}) == 3


@pytest.mark.asyncio
async def test_rename_during_first_send_repairs_after_linkage():
    from views.roles import role_menu_publish as publish

    role = FakeRole(10, "Before")
    guild = _RosterGuild([role])
    guild.id = 1
    bot = MagicMock()
    menu = dict(_counted_menu(None), style="button")
    option = SimpleNamespace(role_id=10, label="Before", emoji=None)

    async def send(**kwargs):
        assert kwargs["view"].children[0].label == "Before"
        role.name = "After"
        return SimpleNamespace(id=555)

    channel = SimpleNamespace(id=2, send=send)
    with (
        patch.object(publish, "_fields", return_value={}),
        patch.object(publish, "build_menu_message", return_value=(None, [])),
        patch("services.reaction_role_service.create_menu", return_value=7),
        patch("services.reaction_role_service.get_menu", return_value=menu),
        patch("services.reaction_role_service.get_menu_options", return_value=[option]),
        patch("services.reaction_role_service.set_menu_message") as link,
        patch.object(publish, "roles_changed") as refresh,
    ):
        result = await publish._post(bot, guild, None, None, channel, "", lambda: None)
    assert result.kind == "posted"
    link.assert_awaited_once_with(7, 555, guild_id=1, expected_channel_id=2)
    refresh.assert_called_once_with(guild, [10], labels=True)
    assert option.label == "Before"
