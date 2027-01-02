"""Hidden state must be read again on an old interaction."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from cogs.xp_cog import XpCog
from services import member_menu, score_service
from services.my_superbot import Home
from views.private_panel import privileged
from views.profile.home import MyHomeView
from views.xp.rank_view import _RankView


@pytest.mark.asyncio
async def test_rank_self_and_stale_toggle(monkeypatch):
    hidden = AsyncMock(return_value={22})
    monkeypatch.setattr(score_service, "hidden_members", hidden)
    ctx = MagicMock(author=MagicMock(id=22), guild=MagicMock(id=9), send=AsyncMock())
    await XpCog.rank.callback(None, ctx, "coins")
    assert "private" in ctx.send.await_args.args[0]
    view = _RankView(ctx.author, ctx.guild, "both")
    press = MagicMock(edit_original_response=AsyncMock())
    press.response.is_done.return_value = False
    press.response.defer = AsyncMock()
    view.children[0]._values = ["coins"]
    await view.children[0].callback(press)
    press.response.defer.assert_awaited_once()
    edit = press.edit_original_response.await_args.kwargs
    assert edit["attachments"] == []
    assert edit["view"] is None
    assert hidden.await_count == 2


@pytest.mark.asyncio
async def test_duel_choices_are_separate_and_fail_closed(monkeypatch):
    get = AsyncMock(side_effect=[None, {"value": "stop"}, RuntimeError()])
    monkeypatch.setattr(member_menu.storage, "get_preference", get)
    assert await member_menu.allows_challenges(1, 2)
    for _ in range(2):
        assert not await member_menu.allows_challenges(1, 2, game=member_menu.DUELS)
    assert get.await_args_list[0].args[2] != get.await_args_list[1].args[2]


@pytest.mark.asyncio
async def test_adventure_access_is_read_at_the_press(monkeypatch):
    view = MyHomeView(MagicMock(id=1), Home())
    press = MagicMock(response=AsyncMock(), user=MagicMock(id=1), guild_id=2)
    monkeypatch.setattr("views.profile.home.catalog", AsyncMock(return_value={}))
    read = AsyncMock()
    monkeypatch.setattr("services.adventure_service.mine", read)
    await view.adventures.callback(press)
    read.assert_not_called()
    assert press.response.send_message.await_args.kwargs["ephemeral"]


def test_game_visibility_gates_are_independent_of_delivery():
    from views.private_panel import private_destination

    assert private_destination("admin")
    for key in ("inventory", "treasury", "xp", "mining", "farm", "fishing"):
        assert privileged(key)
        assert not private_destination(key)


@pytest.mark.asyncio
async def test_direct_progression_uses_public_game_delivery(monkeypatch):
    send = AsyncMock()
    for module in ("cogs.mining_cog", "cogs.fishing_cog", "views.private_panel"):
        monkeypatch.setattr(module + ".send_game_panel", send)
    from cogs.economy_cog import EconomyCog
    from cogs.fishing_cog import FishingCog
    from cogs.mining_cog import MiningCog

    ctx = MagicMock(author=MagicMock(id=42), guild=MagicMock(id=8), send=AsyncMock())
    for cog, names in [
        (
            MiningCog,
            "gear market_cmd titles_cmd vault_cmd forge_cmd home_cmd skills_cmd workshop_cmd characters mine repair",
        ),
        (
            FishingCog,
            "fishlog rod bait rodrecipes dock tidepool fishery boathouse curios",
        ),
        (EconomyCog, "work joblist"),
    ]:
        for name in names.split():
            send.reset_mock()
            await getattr(cog, name).callback(MagicMock(), ctx)
            send.assert_awaited_once()
            assert send.await_args.args[0] is ctx
            assert callable(send.await_args.args[1])


@pytest.mark.asyncio
async def test_live_mining_owner_and_public_fishing_back(monkeypatch):
    from views.fishing import menu
    from views.mining.main_panel import MiningHubView

    press = MagicMock(user=MagicMock(id=42), guild_id=9)
    press.message.flags.ephemeral = False
    press.response.is_done.return_value = False
    press.response.send_message = AsyncMock()
    press.original_response = AsyncMock()
    assert not await MiningHubView().interaction_check(press)
    assert press.response.send_message.await_args.kwargs["ephemeral"]
    monkeypatch.setattr(menu.fishing_workflow, "get_energy", AsyncMock(return_value=4))
    monkeypatch.setattr(
        menu.fishing_workflow, "get_venue", AsyncMock(return_value=None)
    )
    assert not await MiningHubView(owner_id=77).interaction_check(press)
    assert await MiningHubView(owner_id=42).interaction_check(press)
    press.response.edit_message = AsyncMock()
    await menu.open_fishing_menu(press, press.user, 9)
    assert press.response.send_message.await_count == 2
    assert press.response.send_message.await_args.kwargs["ephemeral"]
    press.response.edit_message.assert_awaited_once()


@pytest.mark.usefixtures("hidden_menus")
@pytest.mark.asyncio
async def test_battle_record_rechecks_on_reopen(monkeypatch):
    from cogs import creature_battle_cog as battles

    cog = battles.CreatureBattleCog(MagicMock())
    ctx = MagicMock(author=MagicMock(id=42), guild=MagicMock(id=8), send=AsyncMock())
    hidden = AsyncMock(side_effect=[set(), {11}])
    monkeypatch.setattr(score_service, "hidden_members", hidden)
    read = AsyncMock(return_value=(4, 2))
    monkeypatch.setattr(battles.db, "get_battle_record", read)
    await cog.cbrecord.callback(cog, ctx, MagicMock(id=11, display_name="Test"))
    launcher = ctx.send.await_args.kwargs["view"]
    press = MagicMock(user=ctx.author, guild_id=8)
    await launcher.build(press)
    embed, _ = await launcher.build(press)
    assert "private" in embed.description
    read.assert_awaited_once_with(11, 8)


@pytest.mark.asyncio
async def test_creature_invites_rechecked_across_command_and_rematch(monkeypatch):
    from cogs.creature_battle_cog import CreatureBattleCog
    from views.creature_battle.rematch import CreatureRematchView

    lookup = AsyncMock(side_effect=[{"value": "stop"}, RuntimeError(), {}, None])
    monkeypatch.setattr(member_menu.storage, "get_preference", lookup)
    me, other = MagicMock(id=1), MagicMock(id=2, bot=False)
    ctx = MagicMock(author=me, guild=MagicMock(id=99), send=AsyncMock())
    await CreatureBattleCog.cbattle.callback(None, ctx, other)
    assert "view" not in ctx.send.await_args.kwargs
    view = CreatureRematchView(me, other, 99)
    press = MagicMock(user=me, response=AsyncMock(), followup=AsyncMock())
    for _ in range(2):
        await view.children[0].callback(press)
        assert press.response.send_message.await_args.kwargs["ephemeral"]
        assert not view.children[0].disabled
        press.followup.send.assert_not_awaited()
    await view.children[0].callback(press)
    assert press.followup.send.await_args.kwargs["allowed_mentions"].users == [other]
    assert lookup.await_count == 4
    for call in lookup.await_args_list:
        assert call.args == (
            2,
            99,
            member_menu.preference_key("help", "creature_invites"),
        )


def test_recovery_keeps_parent_lobby_and_thread_distinct():
    from views.adventure.menu import _link, mine_embed

    game = MagicMock(guild_id=1, channel_id=2, thread_id=3, message_id=None, lobby_id=4)
    assert _link(game) == "[Open lobby](https://discord.com/channels/1/2/4)"
    game.message_id = 5
    assert _link(game) == "[Open game](https://discord.com/channels/1/3/5)"
    game.story.title = "story"
    game.level.emoji = "*"
    body = mine_embed([game] * 100, {}).description
    assert len(body) <= 4096 and "omitted" in body
    assert body.count("[Open game]") == body.count("/1/3/5)")
    game.message_id = game.lobby_id = None
    assert _link(game) == "<#3>"


@pytest.mark.asyncio
async def test_cached_level_notice_checks_quiet_choice_and_failure(monkeypatch):
    from services import level_up_feed

    monkeypatch.setattr(level_up_feed, "_feed", {})
    monkeypatch.setattr(score_service, "hidden_members", AsyncMock(return_value=set()))
    read = AsyncMock(side_effect=[None, {"value": "quiet"}, RuntimeError(), None])
    monkeypatch.setattr(member_menu.storage, "get_preference", read)
    level_up_feed.add(9, 2, "Level up")
    assert await level_up_feed.recent(9) == ["Level up"]
    assert await level_up_feed.recent(9) == []
    assert await level_up_feed.recent(9) == []
    assert await level_up_feed.recent(9) == ["Level up"]
    assert read.await_args.args == (
        2,
        9,
        member_menu.preference_key("xp", "level_posts"),
    )


@pytest.mark.asyncio
async def test_prefix_xp_only_shares_the_player_panel(monkeypatch):
    from cogs import xp_cog

    private = AsyncMock()
    public = AsyncMock()
    monkeypatch.setattr(xp_cog, "launch_private", private)
    monkeypatch.setattr(xp_cog, "send_game_panel", public)
    ctx = MagicMock(send=AsyncMock())
    cog = xp_cog.XpCog(MagicMock())
    await cog.xp_menu.callback(cog, ctx)
    public.assert_awaited_once_with(ctx, cog.build_help_menu_view)
    for command in (cog.xpconfig, cog.xpimport):
        private.reset_mock()
        await command.callback(cog, ctx)
        private.assert_awaited_once()
        assert (
            private.await_args.kwargs.get("permission", "administrator")
            == "administrator"
        )
    public.assert_awaited_once()
    ctx.send.assert_not_awaited()


@pytest.mark.parametrize("viewer", [22, 33])
@pytest.mark.parametrize("category", ["coins", "mining"])
async def test_public_rank_checks_privacy_after_card_render(
    monkeypatch, viewer, category
):
    from cogs import xp_cog

    member = MagicMock(id=22)
    ctx = MagicMock(
        author=MagicMock(id=viewer), guild=MagicMock(id=9), send=AsyncMock()
    )
    monkeypatch.setattr(
        xp_cog.commands.MemberConverter, "convert", AsyncMock(return_value=member)
    )
    hidden = AsyncMock(side_effect=[set(), {22}])
    monkeypatch.setattr(score_service, "hidden_members", hidden)
    build = AsyncMock(return_value=(MagicMock(), MagicMock()))
    monkeypatch.setattr(xp_cog, "build_rank_response", build)
    monkeypatch.setattr(xp_cog, "_build_rank_provider_response", build)
    await XpCog.rank.callback(None, ctx, category, "@member")
    build.assert_awaited_once()
    ctx.send.assert_awaited_once()
    assert not ctx.send.await_args.kwargs
    assert "private" in ctx.send.await_args.args[0]
    assert hidden.await_args_list[0] == hidden.await_args_list[1]


@pytest.mark.parametrize("viewer", [22, 33])
@pytest.mark.parametrize("changed", [True, False])
async def test_rank_switch_rechecks_subject_after_render(monkeypatch, viewer, changed):
    from views.xp import rank_view

    view = _RankView(MagicMock(id=22), MagicMock(id=9), "both")
    press = MagicMock(user=MagicMock(id=viewer))
    press.response.is_done.return_value = False
    press.response.defer = AsyncMock()
    press.response.edit_message = AsyncMock()
    press.edit_original_response = AsyncMock()
    hidden = AsyncMock(side_effect=[set(), {22} if changed else set()])
    monkeypatch.setattr(score_service, "hidden_members", hidden)
    embed, card = MagicMock(), MagicMock()
    build = AsyncMock(return_value=(embed, card))
    monkeypatch.setattr(rank_view, "build_rank_response", build)
    select = view.children[0]
    select._values = ["coins"]
    await select.callback(press)
    build.assert_awaited_once_with(view.member, view.guild, "coins", viewer=press.user)
    press.response.defer.assert_awaited_once()
    press.response.edit_message.assert_not_awaited()
    edit = press.edit_original_response.await_args.kwargs
    if changed:
        assert edit["view"] is None
        assert edit["attachments"] == []
        assert "private" in edit["embed"].description
        assert view.is_finished()
    else:
        assert edit == dict(embed=embed, view=view, attachments=[card])


async def test_newer_hidden_rank_cannot_be_restored_by_slow_public_edit(monkeypatch):
    import asyncio

    from views.xp import rank_view

    view = _RankView(MagicMock(id=22), MagicMock(id=9), "both")
    select = view.children[0]
    visible_started = asyncio.Event()
    release = asyncio.Event()
    edits = []
    hidden = set()

    async def publish(**kwargs):
        if kwargs["view"] is view:
            visible_started.set()
            await release.wait()
        edits.append(kwargs["attachments"])

    def press(viewer):
        click = MagicMock(user=MagicMock(id=viewer))
        click.response.is_done.return_value = False
        click.response.defer = AsyncMock()
        click.response.edit_message = AsyncMock(side_effect=publish)
        click.edit_original_response = AsyncMock(side_effect=publish)
        return click

    monkeypatch.setattr(score_service, "hidden_members", AsyncMock(return_value=hidden))
    monkeypatch.setattr(
        rank_view, "build_rank_response", AsyncMock(return_value=(MagicMock(), "card"))
    )
    select._values = ["coins"]
    first = asyncio.create_task(select.callback(press(33)))
    await asyncio.wait_for(visible_started.wait(), timeout=2)
    hidden.add(22)
    select._values = ["xp"]
    second_press = press(22)
    second = asyncio.create_task(select.callback(second_press))
    await asyncio.sleep(0)
    release.set()
    await asyncio.gather(first, second)
    assert edits == [["card"], []]
    second_press.response.defer.assert_awaited_once()
    assert view.is_finished()
