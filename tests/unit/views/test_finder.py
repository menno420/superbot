"""The finder panel: who sees what, one click to the panel, and a way back."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from cogs.help_cog import HelpCategoryView, HelpCog
from services.help_projection import HelpProjection
from services.task_finder import TASKS, Entry
from views import finder
from views.roles import role_places
from views.settings import destinations

ADMIN_THING = Entry("Block words", "config:blocked_words", "cleanup")
MEMBER_THING = Entry("Play a game", "panel:games", "games")


@pytest.mark.parametrize("query", ["suggestions", "set up suggestions", "suggesties"])
def test_suggestions_explain_limits(query):
    from services.task_finder import find

    assert not find(query)
    assert "no structured" in finder.build_results_embed(query, []).description


def _interaction(*, admin: bool = False) -> MagicMock:
    i = MagicMock(spec=discord.Interaction)
    i.user = SimpleNamespace(
        id=5, guild_permissions=discord.Permissions(administrator=admin)
    )
    i.guild, i.guild_id = SimpleNamespace(id=1), 1
    state = {"done": False}

    def _ack(*_a, **_k):
        state["done"] = True

    i.response = MagicMock()
    i.response.is_done = MagicMock(side_effect=lambda: state["done"])
    for name in ("defer", "send_message", "edit_message", "send_modal"):
        setattr(i.response, name, AsyncMock(side_effect=_ack))
    i.followup = MagicMock(send=AsyncMock(), edit_message=AsyncMock())
    i.message = MagicMock()
    return i


def _seen_as(tier: str):
    return patch(
        "services.help_projection.project_help",
        new=AsyncMock(return_value=HelpProjection.registry_defaults(tier)),
    )


def _button(view, label: str):
    return next(c for c in view.children if getattr(c, "label", None) == label)


@pytest.mark.asyncio
async def test_a_member_is_never_offered_admin_panels():
    with (
        _seen_as("user"),
        patch("services.governance_service.GovernanceContext.from_interaction"),
    ):
        for words in ("block a word", "role when someone joins", "deleted messages"):
            for entry in await finder.find_for(_interaction(), words):
                assert not destinations.needs_admin(entry.destination)


@pytest.mark.asyncio
async def test_an_admin_is_offered_them():
    with (
        _seen_as("administrator"),
        patch("services.governance_service.GovernanceContext.from_interaction"),
    ):
        found = await finder.find_for(_interaction(admin=True), "block a word")
    assert found[0].destination == "config:blocked_words"


@pytest.mark.asyncio
async def test_a_result_opens_in_place_with_a_way_back():
    view = finder.FindResultsView(MagicMock(id=5), "game", [MEMBER_THING])
    i = _interaction()
    page = (discord.Embed(title="Games"), discord.ui.View())
    with patch.object(finder, "open_destination", AsyncMock(return_value=page)):
        await _button(view, "Play a game").callback(i)
    shown = i.followup.edit_message.await_args.kwargs
    assert shown["embed"].title == "Games"
    assert _button(shown["view"], "◀ Back to results")


@pytest.mark.asyncio
async def test_a_result_opened_after_losing_admin_is_refused():
    """The list was drawn for an admin; the click comes from someone who is not."""
    view = finder.FindResultsView(MagicMock(id=5), "block", [ADMIN_THING])
    i = _interaction(admin=False)
    await _button(view, "Block words").callback(i)
    assert "admins" in i.followup.send.await_args.kwargs["content"]
    i.followup.edit_message.assert_not_awaited()


def test_results_show_no_raw_names_and_no_pings():
    embed = finder.build_results_embed("**x** `y`", [ADMIN_THING, MEMBER_THING])
    assert "config:" not in embed.description and "**x**" not in embed.title
    assert "Nothing found" in finder.build_results_embed("zz", []).title


@pytest.mark.asyncio
async def test_help_home_and_settings_home_both_offer_the_search():
    from views.settings.hub import SettingsHubView

    for view in (
        HelpCategoryView(member_tier="user"),
        SettingsHubView(MagicMock(id=5)),
    ):
        i = _interaction()
        await _button(view, finder.FIND_LABEL).callback(i)
        assert isinstance(i.response.send_modal.await_args.args[0], finder.FindModal)


@pytest.mark.asyncio
async def test_help_with_plain_words_answers_with_results():
    """Public activities still open without an intermediate launcher."""
    ctx = MagicMock(send=AsyncMock(), prefix="!")
    bot = MagicMock(get_command=MagicMock(return_value=None))
    with (
        patch("cogs.help_cog._resolve_projection", new=AsyncMock()),
        patch("cogs.help_cog.GovernanceContext.from_ctx"),
        patch.object(finder, "find_for", AsyncMock(return_value=[MEMBER_THING])),
    ):
        await HelpCog.help_command.callback(HelpCog(bot), ctx, category="let us play")
    sent = ctx.send.await_args.kwargs
    assert "Play a game" in sent["embed"].description
    assert _button(sent["view"], "Play a game")


# --- choose my roles ---------------------------------------------------------


@pytest.mark.asyncio
async def test_role_places_lists_only_menus_the_member_can_see():
    member = MagicMock(spec=discord.Member, id=5)
    seen, hidden = MagicMock(), MagicMock()
    seen.permissions_for.return_value = discord.Permissions.all()
    hidden.permissions_for.return_value = discord.Permissions.none()
    i = _interaction()
    i.user = member
    i.guild = SimpleNamespace(id=1, get_channel={10: seen, 11: hidden}.get)
    menus = [
        {"channel_id": 10, "message_id": 100, "title": "Colours"},
        {"channel_id": 11, "message_id": 101, "title": "Secret"},
        {"channel_id": 10, "message_id": None, "title": "Not posted"},
        {"channel_id": 12, "message_id": 102, "title": "Channel gone"},
    ]
    with patch.object(
        role_places.reaction_role_service, "list_menus", AsyncMock(return_value=menus)
    ):
        embed, _ = await role_places.build_role_places(i)
    assert "channels/1/10/100" in embed.description
    for absent in ("Secret", "Not posted", "Channel gone"):
        assert absent not in embed.description


@pytest.mark.asyncio
@pytest.mark.parametrize("tier", ["user", "moderator"])
@pytest.mark.parametrize("query", ["block a word", "role when someone joins"])
async def test_unavailable_tasks_do_not_suggest_unrelated_games(tier, query):
    with (
        _seen_as(tier),
        patch("services.governance_service.GovernanceContext.from_interaction"),
    ):
        assert await finder.find_for(_interaction(), query) == []
    message = finder.build_results_embed(query, []).description
    assert "Search again" in message and "/help" in message


@pytest.fixture
def role_search(monkeypatch):
    from discord.ext import commands

    from cogs.role_cog import RoleCog
    from services.help_overlay import GuildHelpOverlay

    bot = commands.Bot(
        command_prefix="!", intents=discord.Intents.none(), help_command=None
    )

    @bot.command()
    async def rename(ctx):
        pass

    cog = RoleCog.__new__(RoleCog)
    cog.bot = bot
    monkeypatch.setattr(type(bot), "cogs", property(lambda _: {"RoleCog": cog}))
    monkeypatch.setattr(bot, "is_owner", AsyncMock(return_value=False))
    i = _interaction()
    i.client = bot
    i.guild.owner_id = 11
    i.user = MagicMock(
        spec=discord.Member,
        id=5,
        roles=[],
        guild=i.guild,
        guild_permissions=discord.Permissions(manage_roles=True),
    )
    i.channel = SimpleNamespace(id=77, category_id=88)
    i.message.flags.ephemeral = True
    i.extras = {"works_everywhere": True}
    i.command = None
    monkeypatch.setattr(
        "governance.resolver._fetch_all_visibility", AsyncMock(return_value={})
    )
    monkeypatch.setattr(
        "services.command_routing.rules_or_empty", AsyncMock(return_value={})
    )
    monkeypatch.setattr(
        "services.help_overlay.get_guild_help_overlay",
        AsyncMock(return_value=GuildHelpOverlay(1)),
    )
    monkeypatch.setattr(
        "utils.guild_config_accessors.get_command_access_policy",
        AsyncMock(return_value=SimpleNamespace(mode=None)),
    )
    return i


ROLE_QUERIES = (
    "delete a role",
    "rename a role",
    "manage roles",
    "rol verwijderen",
    "rol hernoemen",
)


@pytest.mark.asyncio
@pytest.mark.parametrize("query", ROLE_QUERIES)
async def test_delegated_slash_to_private_role_hub(role_search, query):
    i = role_search
    await HelpCog.help_slash.callback(HelpCog(i.client), i, name=query)
    reply = i.response.send_message.await_args.kwargs
    assert reply["ephemeral"]
    button = _button(reply["view"], "Rename or delete a role")
    await button.callback(i)
    opened = i.followup.send.await_args.kwargs
    assert opened["ephemeral"]
    ids = {c.custom_id for c in opened["view"].children}
    assert "role:manage" in ids and "role:xp" not in ids


@pytest.mark.asyncio
async def test_role_search_does_not_cache_authority(role_search, monkeypatch):
    i = role_search
    projected = HelpProjection.registry_defaults("user")

    async def search():
        return await finder.find_for(i, "manage roles", projected)

    results = await search()
    assert results and not projected.is_subsystem_advertised("role")
    assert not any(
        e.destination == "panel:role"
        for e in await finder.find_for(i, "level role reward")
    )
    view = finder.FindResultsView(i.user, "manage roles", results)
    for perms in ({}, {"moderate_members": True}, {"manage_messages": True}):
        i.user.guild_permissions = discord.Permissions(**perms)
        assert not await search()
    await view.children[0].callback(i)
    assert i.followup.send.await_args.kwargs["ephemeral"]
    assert "view" not in i.followup.send.await_args.kwargs
    monkeypatch.setattr(
        "core.runtime.permission_checks.is_platform_owner", lambda uid: uid == 5
    )
    assert await search()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "block", ["guild", "channel", "category", "overlay", "internal", "command"]
)
async def test_task_obeys_policy_even_from_ephemeral_help(
    role_search, monkeypatch, block
):
    from services.help_overlay import GuildHelpOverlay, HelpOverlayRow
    from utils.subsystem_registry import SUBSYSTEMS

    i = role_search
    if block == "guild":
        monkeypatch.setattr(
            "governance.resolver._fetch_all_visibility",
            AsyncMock(return_value={("guild", 1): {"role": False}}),
        )
    elif block in ("channel", "category"):
        monkeypatch.setattr(
            "services.command_routing.rules_or_empty",
            AsyncMock(
                return_value={
                    (block, 77 if block == "channel" else 88): {"role": False}
                }
            ),
        )
    elif block == "overlay":
        overlay = GuildHelpOverlay(1, (HelpOverlayRow("subsystem", "role", True),))
        monkeypatch.setattr(
            "services.help_overlay.get_guild_help_overlay",
            AsyncMock(return_value=overlay),
        )
    elif block == "internal":
        monkeypatch.setattr(
            "governance.resolver.SUBSYSTEMS",
            {
                **SUBSYSTEMS,
                "role": {**SUBSYSTEMS["role"], "visibility_mode": "internal"},
            },
        )
    else:
        monkeypatch.setattr(
            "utils.guild_config_accessors.get_command_access_policy",
            AsyncMock(return_value=SimpleNamespace(mode="disabled_except_bootstrap")),
        )
    assert not await finder.find_for(i, "rol verwijderen")


@pytest.mark.asyncio
@pytest.mark.parametrize("tier", ["user", "moderator", "administrator", "owner"])
async def test_prefix_and_direct_hub_agree(role_search, tier):
    from views.roles.hub_panel import RoleHubPanelView

    i = role_search
    if tier in ("administrator", "owner"):
        i.user.guild_permissions = discord.Permissions.all()
    if tier == "owner":
        i.guild.owner_id = i.user.id
    if tier == "moderator":
        i.user.guild_permissions = discord.Permissions.none()
    ctx = SimpleNamespace(
        author=i.user,
        guild=i.guild,
        channel=i.channel,
        bot=i.client,
        prefix="!",
        send=AsyncMock(),
    )
    with patch(
        "cogs.help_cog._resolve_projection",
        AsyncMock(return_value=HelpProjection.registry_defaults(tier)),
    ):
        await HelpCog.help_command.callback(
            HelpCog(i.client), ctx, category="rename a role"
        )
    direct = RoleHubPanelView.for_actor(i.user)
    from views.private_panel import PrivateLauncher

    offered = ctx.send.await_args.kwargs["view"]
    if isinstance(offered, PrivateLauncher):
        assert "embed" not in ctx.send.await_args.kwargs
        _, offered = await offered.build(i)
    assert any(
        getattr(item, "label", None) == "Rename or delete a role"
        for item in offered.children
    ) == any(item.custom_id == "role:manage" for item in direct.children)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("query", "subsystem", "button"),
    [
        ("run a giveaway", "proof_channel", "Start a giveaway"),
        ("see who is joining an event", "event_signup", "Another event"),
    ],
)
async def test_manage_channels_action_parity(
    role_search, monkeypatch, query, subsystem, button
):
    from cogs.event_signup_cog import EventSignupCog
    from cogs.proof_channel_cog import ProofChannelCog

    i = role_search
    signup = EventSignupCog.__new__(EventSignupCog)
    prize = ProofChannelCog.__new__(ProofChannelCog)
    prize.get_proof_channel = AsyncMock(return_value=None)
    monkeypatch.setattr(
        "services.event_signup_service.open_for_guild", AsyncMock(return_value=[])
    )
    monkeypatch.setattr(
        type(i.client),
        "cogs",
        property(lambda _: {"EventSignupCog": signup, "ProofChannelCog": prize}),
    )
    i.user.guild_permissions = discord.Permissions(manage_channels=True)
    results = await finder.find_for(i, query, HelpProjection.registry_defaults("user"))
    assert results and results[0].subsystem == subsystem
    view = finder.FindResultsView(i.user, query, results)
    await view.children[0].callback(i)
    opened = i.followup.send.await_args.kwargs
    assert opened["ephemeral"]
    assert _button(opened["view"], button)
    i.user.guild_permissions = discord.Permissions(manage_guild=True)
    assert not await finder.find_for(
        i, query, HelpProjection.registry_defaults("staff")
    )
    await view.children[0].callback(i)
    assert "view" not in i.followup.send.await_args.kwargs
    refresh = next(
        item
        for item in opened["view"].children
        if "Refresh" in (getattr(item, "label", None) or "")
    )
    denied = _interaction()
    await refresh.callback(denied)
    assert denied.response.send_message.await_args.kwargs["ephemeral"]
    denied.response.edit_message.assert_not_awaited()


@pytest.mark.asyncio
async def test_real_thread_keeps_its_category_and_parent_when_private(
    role_search, monkeypatch
):
    i = role_search
    i.channel = MagicMock(
        spec=discord.Thread,
        id=123,
        parent_id=77,
    )
    i.channel.parent = SimpleNamespace(category_id=88)
    fetch = AsyncMock(return_value={("thread", 123): {"role": False}})
    monkeypatch.setattr("governance.resolver._fetch_all_visibility", fetch)
    assert not await finder.find_for(
        i, "delete a role", HelpProjection.registry_defaults("user")
    )
    assert fetch.await_args.args[1] == [
        ("thread", 123),
        ("channel", 77),
        ("category", 88),
        ("guild", 1),
    ]


@pytest.mark.usefixtures("hidden_menus")
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "sensitive", [ADMIN_THING, Entry("My data", "member:preferences", "profile")]
)
async def test_prefix_mixed_results_stay_with_the_original_requester(
    monkeypatch, sensitive
):
    from tests.unit.views.test_private_panel import click
    from views.private_panel import PrivateLauncher

    it = click()
    ctx = SimpleNamespace(prefix="!", guild=it.guild, author=it.user, send=AsyncMock())
    ctx.bot, ctx.channel = MagicMock(), it.channel
    search = AsyncMock(side_effect=[[sensitive, MEMBER_THING], [MEMBER_THING]])
    monkeypatch.setattr(finder, "find_for", search)
    bot = MagicMock(get_command=MagicMock(return_value=None))
    with (
        patch("cogs.help_cog._resolve_projection", new=AsyncMock()),
        patch("cogs.help_cog.GovernanceContext.from_ctx"),
    ):
        await HelpCog.help_command.callback(
            HelpCog(bot), ctx, category="sensitive words"
        )
    launcher = ctx.send.await_args.kwargs["view"]
    assert isinstance(launcher, PrivateLauncher)
    assert "embed" not in ctx.send.await_args.kwargs
    await launcher.open_panel.callback(click(actor=31))
    await launcher.open_panel.callback(click(guild=8))
    assert search.await_count == 1
    await launcher.open_panel.callback(it)
    assert search.await_count == 2
    it.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
    embed = it.edit_original_response.await_args.kwargs["embed"]
    assert (
        sensitive.title not in embed.description
        and MEMBER_THING.title in embed.description
    )
    ctx.send.assert_awaited_once()


@pytest.mark.asyncio
async def test_back_to_results_cannot_echo_a_private_query_on_a_public_panel(
    monkeypatch,
):
    first = _interaction()
    page = (discord.Embed(title="Games"), discord.ui.View())
    monkeypatch.setattr(finder, "open_destination", AsyncMock(return_value=page))
    view = finder.FindResultsView(first.user, "private query", [MEMBER_THING])
    await _button(view, MEMBER_THING.title).callback(first)
    back = _button(page[1], "◀ Back to results")
    search = AsyncMock(return_value=[ADMIN_THING])
    monkeypatch.setattr(finder, "find_for", search)
    it = _interaction()
    it.message.flags.ephemeral = False
    await back.callback(it)
    it.followup.edit_message.assert_not_awaited()
    assert it.followup.send.await_args.kwargs["ephemeral"]
    assert "private query" in it.followup.send.await_args.kwargs["embed"].title


@pytest.mark.asyncio
async def test_back_on_shared_child_never_reveals_another_actors_search(monkeypatch):
    first = _interaction()
    page = (discord.Embed(title="Games"), discord.ui.View())
    monkeypatch.setattr(finder, "open_destination", AsyncMock(return_value=page))
    view = finder.FindResultsView(first.user, "private query", [MEMBER_THING])
    await _button(view, MEMBER_THING.title).callback(first)
    search = AsyncMock(return_value=[MEMBER_THING])
    monkeypatch.setattr(finder, "find_for", search)
    other = _interaction(admin=True)
    other.user.id = 99
    other.message.flags.ephemeral = False
    await _button(page[1], "◀ Back to results").callback(other)
    search.assert_not_awaited()
    other.followup.edit_message.assert_not_awaited()
    assert other.followup.send.await_args.kwargs["ephemeral"]
    embed = other.followup.send.await_args.kwargs["embed"]
    assert "private query" not in str(embed.to_dict())


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "access",
    [
        "none",
        "manage_roles",
        "moderate_members",
        "manage_messages",
        "administrator",
        "guild_owner",
        "configured_moderator",
        "configured_with_roles",
        "platform_owner",
    ],
)
@pytest.mark.parametrize("phrase", ROLE_QUERIES)
async def test_real_help_matches_role_hub_for_each_actor(
    role_search, monkeypatch, phrase, access
):
    from governance import GovernanceContext
    from governance.resolver import resolve_member_tier
    from views.roles.hub_panel import RoleHubPanelView

    i = role_search
    if access == "guild_owner":
        i.guild.owner_id = i.user.id
    if access == "platform_owner":
        for path in (
            "core.runtime.permission_checks.is_platform_owner",
            "governance.resolver.is_platform_owner",
        ):
            monkeypatch.setattr(path, lambda uid: uid == 5)

    if access in ("administrator", "guild_owner"):
        i.user.guild_permissions = discord.Permissions.all()
    elif access in ("manage_roles", "moderate_members", "manage_messages"):
        i.user.guild_permissions = discord.Permissions(**{access: True})
    else:
        i.user.guild_permissions = discord.Permissions(
            manage_roles=access == "configured_with_roles"
        )

    if access.startswith("configured"):
        i.user.roles = [SimpleNamespace(id=222)]
        monkeypatch.setattr(
            "core.runtime.config_arbitration.get_moderator_tier_role",
            AsyncMock(return_value=SimpleNamespace(value=222)),
        )
        assert (
            await resolve_member_tier(GovernanceContext.from_interaction(i))
            == "moderator"
        )

    await HelpCog.help_slash.callback(HelpCog(i.client), i, name=phrase)
    reply = i.response.send_message.await_args.kwargs
    assert reply["ephemeral"]
    direct = any(
        c.custom_id == "role:manage"
        for c in RoleHubPanelView.for_actor(i.user).children
    )
    assert direct == (
        access
        in (
            "administrator",
            "guild_owner",
            "manage_roles",
            "configured_with_roles",
            "platform_owner",
        )
    )
    offered = any(
        getattr(c, "label", "") == "Rename or delete a role"
        for c in reply["view"].children
    )
    assert offered == direct


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "entry", [e for e in TASKS if e.panel_permission], ids=lambda e: e.title
)
@pytest.mark.parametrize(
    "scope,sid", [("guild", None), ("category", 88), ("channel", 77)]
)
async def test_each_permission_gated_task_obeys_routing_after_search(
    role_search, monkeypatch, entry, scope, sid
):
    """Cover new gated entries from the registry without another task list."""
    monkeypatch.setattr("views.server_management.hub.clock_state", lambda: "running")
    i = role_search
    i.user.guild_permissions = discord.Permissions(**{entry.panel_permission: True})
    assert finder.private_result(entry)
    assert entry in await finder.find_for(i, entry.title)
    monkeypatch.setattr(
        "services.command_routing.rules_or_empty",
        AsyncMock(return_value={(scope, sid): {entry.subsystem: False}}),
    )
    assert entry not in await finder.find_for(i, entry.title)
    with pytest.raises(destinations.DestinationError, match="no longer available"):
        await destinations.open_task_action(i, entry)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("query", "label", "screen"),
    [
        ("role menu", "Let members pick their own roles", "RoleMenuListView"),
        (
            "let members choose games",
            "Let members pick their own roles",
            "RoleMenuListView",
        ),
        ("zelf rollen kiezen", "Let members pick their own roles", "RoleMenuListView"),
        ("reaction roles", "React to a message for roles", "ReactionRolesPanel"),
    ],
)
async def test_help_opens_the_requested_role_action(
    role_search, monkeypatch, query, label, screen
):
    from services import reaction_role_service

    for name in ("list_menus", "list_bindings", "list_message_modes"):
        monkeypatch.setattr(reaction_role_service, name, AsyncMock(return_value=[]))
    i = role_search
    await HelpCog.help_slash.callback(HelpCog(i.client), i, name=query)
    reply = i.response.send_message.await_args.kwargs
    await _button(reply["view"], label).callback(i)
    opened = i.followup.send.await_args.kwargs
    assert opened["ephemeral"]
    assert type(opened["view"]).__name__ == screen


@pytest.mark.asyncio
async def test_prefix_menu_opens_in_place_after_recheck(role_search, monkeypatch):
    from services import reaction_role_service

    i = role_search
    monkeypatch.setattr(reaction_role_service, "list_menus", AsyncMock(return_value=[]))
    ctx = SimpleNamespace(
        author=i.user,
        guild=i.guild,
        channel=i.channel,
        bot=i.client,
        prefix="!",
        send=AsyncMock(),
    )
    with patch(
        "cogs.help_cog._resolve_projection",
        AsyncMock(return_value=HelpProjection.registry_defaults("moderator")),
    ):
        await HelpCog.help_command.callback(
            HelpCog(i.client), ctx, category="let members choose games"
        )
    sent = ctx.send.await_args.kwargs
    assert "Everyone here" in sent["embed"].description
    view = sent["view"]
    assert view.channel_role_menu
    button = _button(view, "Let members pick their own roles")
    with patch("views.finder.safe_edit", new_callable=AsyncMock) as edit:
        await button.callback(i)
        assert edit.await_args.kwargs["replace_panel"]
        panel = edit.await_args.kwargs["view"]
        assert type(panel).__name__ == "RoleMenuListView"
        assert any(isinstance(item, discord.ui.Select) for item in panel.children)
        buttons = [
            item for item in panel.children if isinstance(item, discord.ui.Button)
        ]
        assert sum("Back" in (button.label or "") for button in buttons) == 1
        assert panel.parent is view
        assert _button(panel, "↩ Back to results")
        assert view.build_embed().to_dict() == sent["embed"].to_dict()
        await panel.build_embed()
        assert _button(panel, "↩ Back to results")
        with patch("services.help_projection.advertises_action", return_value=False):
            await button.callback(i)
        edit.assert_awaited_once()
        assert i.followup.send.await_args.kwargs["ephemeral"]


@pytest.mark.usefixtures("hidden_menus")
@pytest.mark.asyncio
async def test_prefix_help_treasury_only_reads_wallet_on_private_owner_click():
    from cogs.treasury_cog import TreasuryCog
    from tests.unit.views.test_private_panel import click
    from views.private_panel import PrivateLauncher

    owner = click()
    bot = MagicMock()
    ctx = MagicMock(
        author=owner.user, guild=owner.guild, bot=bot, send=AsyncMock(), prefix="!"
    )
    read = AsyncMock(return_value=(123, 4567))
    with (
        patch("cogs.help_cog.GovernanceContext.from_ctx"),
        patch("cogs.help_cog.GovernanceContext.from_interaction"),
        patch("cogs.help_cog._resolve_projection", AsyncMock(return_value=MagicMock())),
        patch("cogs.help_cog._cog_for_subsystem", return_value=TreasuryCog(bot)),
        patch("views.treasury.menu._panel_data", read),
    ):
        await HelpCog.help_command.callback(HelpCog(bot), ctx, category="treasury")
        sent = ctx.send.await_args.kwargs
        assert set(sent) == {"view"}
        launcher = sent["view"]
        assert isinstance(launcher, PrivateLauncher)
        other = click(actor=24)
        await launcher.open_panel.callback(other)
        assert other.response.send_message.await_args.kwargs["ephemeral"]
        read.assert_not_awaited()
        await launcher.open_panel.callback(owner)
    read.assert_awaited_once_with(owner.user.id, owner.guild_id)
    owner.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
    embed = owner.edit_original_response.await_args.kwargs["embed"]
    assert "4,567" in embed.fields[1].value
    owner.response.edit_message.assert_not_awaited()
    ctx.send.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("target", ["treasury", "inventory"])
async def test_shared_finder_buttons_never_publish_the_wallet_or_bag(target):
    entry = Entry("Personal panel", f"panel:{target}", target)
    assert finder.private_result(entry)
    view = finder.FindResultsView(MagicMock(id=5), target, [entry])
    it = _interaction()
    it.message.flags.ephemeral = False
    page = (discord.Embed(title="Personal data"), discord.ui.View())
    with patch.object(finder, "open_destination", AsyncMock(return_value=page)):
        await _button(view, entry.title).callback(it)
    assert it.followup.send.await_args.kwargs["ephemeral"]
    assert it.followup.send.await_args.kwargs["embed"] is page[0]
    it.followup.edit_message.assert_not_awaited()
    it.response.edit_message.assert_not_awaited()


@pytest.mark.asyncio
async def test_finder_and_stale_post_button_follow_the_live_hub(
    role_search, monkeypatch
):
    from views.server_management import hub

    i = role_search
    i.user.guild_permissions = discord.Permissions(
        administrator=True, manage_roles=True
    )
    query = "Assign a temporary role and post an announcement"
    monkeypatch.setattr(hub, "clock_state", lambda: "running")
    monkeypatch.setattr(hub, "is_platform_owner", lambda _: False)
    shown = await finder.find_for(i, query)
    post = next(e for e in shown if e.action == "schedule_post")
    assert len(shown) == 2

    monkeypatch.setattr(hub, "clock_state", lambda: "off")
    assert await finder.find_for(i, query) == [e for e in shown if e != post]
    with pytest.raises(destinations.DestinationError, match="no longer available"):
        await destinations.open_task_action(i, post)
    monkeypatch.setattr(hub, "is_platform_owner", lambda uid: uid == i.user.id)
    assert await finder.find_for(i, query) == shown
