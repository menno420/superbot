"""Hidden state must be read again on an old interaction."""
from unittest.mock import AsyncMock, MagicMock

import pytest

from cogs.xp_cog import XpCog
from services import member_menu, score_service
from views.xp.rank_view import _RankView
from views.profile.profile_view import ProfileHomeView
from views.private_panel import privileged


@pytest.mark.asyncio
async def test_rank_self_and_stale_toggle(monkeypatch):
    hidden = AsyncMock(return_value={22})
    monkeypatch.setattr(score_service, "hidden_members", hidden)
    ctx = MagicMock(author=MagicMock(id=22), guild=MagicMock(id=9), send=AsyncMock())
    await XpCog.rank.callback(None, ctx, "coins")
    assert "private" in ctx.send.await_args.args[0]
    view = _RankView(ctx.author, ctx.guild, "both")
    press = MagicMock(response=AsyncMock())
    await view.children[0].callback(press)
    edit = press.response.edit_message.await_args.kwargs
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
async def test_tour_and_adventure_access(monkeypatch):
    view = ProfileHomeView(MagicMock(id=1), 2)
    press = MagicMock(response=AsyncMock(), user=MagicMock(id=1), guild_id=2)
    press.message.flags.ephemeral = True
    await view.tour.callback(press)
    assert press.response.edit_message.await_args.kwargs["attachments"] == []
    monkeypatch.setattr("views.profile.menu.catalog", AsyncMock(return_value={}))
    read = AsyncMock()
    monkeypatch.setattr("services.adventure_service.mine", read)
    await view.adventures.callback(press)
    read.assert_not_called()
    assert press.response.send_message.await_args.kwargs["ephemeral"]


def test_private_help_destinations():
    for key in ("inventory", "treasury", "xp", "mining", "farm", "fishing"):
        assert privileged(key)


@pytest.mark.asyncio
async def test_direct_progression_uses_lazy_private_launchers():
    from cogs.mining_cog import MiningCog
    from cogs.economy_cog import EconomyCog
    from cogs.fishing_cog import FishingCog

    ctx = MagicMock(author=MagicMock(id=42), guild=MagicMock(id=8), send=AsyncMock())
    for cog, names in [
        (MiningCog, "gear market_cmd titles_cmd vault_cmd forge_cmd home_cmd skills_cmd workshop_cmd characters mine repair"),
        (FishingCog, "fishlog rod bait rodrecipes dock tidepool fishery boathouse curios"),
        (EconomyCog, "work joblist"),
    ]:
        for name in names.split():
            ctx.send.reset_mock()
            await getattr(cog, name).callback(MagicMock(), ctx)
            ctx.send.assert_awaited_once()
            assert set(ctx.send.await_args.kwargs) == {"view"}
            assert ctx.send.await_args.kwargs["view"].permission == "member"
