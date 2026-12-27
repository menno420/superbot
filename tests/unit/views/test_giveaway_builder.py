"""The guided menu: pages, Back, and what is posted in the end."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from services.giveaway_rules import NO_RULES, SUGGESTED_CHANCES, GiveawayRules, ScoreNeed
from views import giveaway_builder as gb

_ROLE = SimpleNamespace(id=55, name="Booster", is_default=lambda: False)
_EVERYONE = SimpleNamespace(id=42, name="@everyone", is_default=lambda: True)


def _interaction(*, staff: bool = True, user_id: int = 5) -> MagicMock:
    i = MagicMock()
    i.type = discord.InteractionType.component
    i.user = SimpleNamespace(
        id=user_id, guild_permissions=discord.Permissions(manage_channels=staff)
    )
    i.guild.id = 42
    i.guild.roles = [_ROLE]
    i.guild.chunked = False
    i.response.is_done = MagicMock(return_value=False)
    i.response.defer = AsyncMock(
        side_effect=lambda **_k: setattr(i.response.is_done, "return_value", True)
    )
    i.response.edit_message = AsyncMock()
    i.response.send_message = AsyncMock()
    i.response.send_modal = AsyncMock()
    i.followup.send = AsyncMock()
    i.followup.edit_message = AsyncMock()
    i.edit_original_response = AsyncMock()
    return i


@pytest.fixture(autouse=True)
def earlier(monkeypatch):
    latest = AsyncMock(return_value=None)
    monkeypatch.setattr(gb.giveaway_service, "latest_rules", latest)
    return latest


def _draft(**rules) -> gb.Draft:
    channel = MagicMock(spec=discord.TextChannel)
    channel.id, channel.mention = 100, "#prizes"
    return gb.Draft("A game", "1d", "2", channel, GiveawayRules(**rules))


async def _main(i, cog=None, **rules) -> tuple[discord.Embed, gb.BuilderView]:
    return await gb.main_page(i, cog or MagicMock(), _draft(**rules))


def _shown(i) -> tuple[discord.Embed, discord.ui.View]:
    for call in (i.response.edit_message, i.followup.edit_message):
        if call.await_args is not None:
            return call.await_args.kwargs["embed"], call.await_args.kwargs["view"]
    raise AssertionError("nothing was shown")


@pytest.mark.asyncio
async def test_the_preview_says_it_is_not_posted_and_what_the_default_is():
    embed, view = await _main(_interaction())
    note = embed.fields[-1].value
    assert "#prizes" in note
    assert "Everybody can enter" in note and "same chance" in note
    assert view.same_rules not in view.children


@pytest.mark.asyncio
async def test_the_preview_counts_who_could_enter_now():
    i = _interaction()
    i.guild.chunked = True
    i.guild.members = [
        SimpleNamespace(id=1, bot=False, roles=[_ROLE]),
        SimpleNamespace(id=2, bot=False, roles=[]),
        SimpleNamespace(id=3, bot=True, roles=[_ROLE]),
    ]
    embed, _view = await _main(i, roles=(55,))
    assert "**1** of 2 members" in embed.fields[-1].value


@pytest.mark.asyncio
async def test_post_sends_the_rules_through_the_one_start_path():
    cog = SimpleNamespace(_start_giveaway=AsyncMock(return_value="started"))
    i = _interaction()
    _embed, view = await _main(i, cog, per_level=1)
    await view.post.callback(i)
    sent = cog._start_giveaway.await_args.kwargs
    assert sent["prize"] == "A game" and sent["winners"] == 2
    assert sent["rules"] == GiveawayRules(per_level=1)
    assert i.edit_original_response.await_args.kwargs == {
        "content": "started", "embed": None, "view": None,
    }
    await view.post.callback(i)  # a second press posts no second giveaway
    assert cog._start_giveaway.await_count == 1


@pytest.mark.asyncio
async def test_two_presses_at_the_same_moment_post_one_giveaway():
    cog = SimpleNamespace(_start_giveaway=AsyncMock(return_value="started"))
    _embed, view = await _main(_interaction(), cog)
    presses = [_interaction(), _interaction()]

    async def slow(**_k):
        await asyncio.sleep(0.01)

    for i in presses:
        i.response.defer = slow
    await asyncio.gather(*(view.post.callback(i) for i in presses))
    assert cog._start_giveaway.await_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("page", ["who", "chances"])
async def test_back_returns_to_the_preview_with_the_choices_kept(page):
    i = _interaction()
    _embed, view = await _main(i)
    await getattr(view, page).callback(i)
    _e, second = _shown(i)
    second.change(per_level=3, min_level=2)
    back = _interaction()
    await second.back.callback(back)
    embed = back.followup.edit_message.await_args.kwargs["embed"]
    home = back.followup.edit_message.await_args.kwargs["view"]
    assert isinstance(home, gb.BuilderView)
    assert home.draft.rules == GiveawayRules(per_level=3, min_level=2)
    assert "Level 2" in str(embed.to_dict())


@pytest.mark.asyncio
async def test_chosen_roles_are_kept_without_everyone():
    i = _interaction()
    _embed, view = gb.who_page((await _main(i))[1])
    picker = next(c for c in view.children if getattr(c, "field_name", "") == "roles")
    picker._values = [_ROLE, _EVERYONE]
    await picker.callback(i)
    assert _shown(i)[1].draft.rules.roles == (55,)


def _fill(modal, *texts: str) -> None:
    for (_n, box, *_rest), text in zip(modal.boxes, texts, strict=True):
        box._value = text


@pytest.mark.asyncio
async def test_a_score_is_added_with_its_period():
    i = _interaction()
    _embed, score = gb.score_page((await _main(i))[1], "battles", 30)
    assert score.amount.disabled is False
    await score.amount.callback(i)
    modal = i.response.send_modal.await_args.args[0]
    _fill(modal, "1.500")
    await modal.on_submit(i)
    embed, who = _shown(i)
    assert who.draft.rules.scores == (ScoreNeed("battles", 1500, 30),)
    assert "Creature battles: 1,500 won" in embed.description


@pytest.mark.parametrize("typed", ["1.5", "1,5", "-1", "x", "²", "9999999"])
def test_what_is_no_whole_number_in_range_is_refused(typed):
    with pytest.raises(gb.GiveawayError):
        gb._whole(typed, "Level", 0, 1000)


@pytest.mark.asyncio
async def test_a_number_out_of_range_changes_nothing():
    i = _interaction()
    _embed, view = gb.chances_page((await _main(i))[1])
    await view.numbers.callback(i)
    modal = i.response.send_modal.await_args.args[0]
    _fill(modal, "1", "", "x", "30", "50")
    await modal.on_submit(i)
    assert view.draft.rules == NO_RULES
    assert i.response.send_message.await_args.kwargs["ephemeral"] is True


@pytest.mark.asyncio
async def test_a_role_gets_tickets_and_zero_takes_them_away():
    i = _interaction()
    _embed, view = gb.chances_page((await _main(i))[1])
    view.role._values = [_ROLE]
    for typed, expected in (("5", ((55, 5),)), ("0", ())):
        await view.role.callback(i)
        modal = i.response.send_modal.await_args.args[0]
        _fill(modal, typed)
        await modal.on_submit(i)
        assert view.draft.rules.role_tickets == expected


@pytest.mark.asyncio
async def test_a_good_start_and_back_to_equal():
    i = _interaction()
    _embed, view = gb.chances_page((await _main(i, min_level=4))[1])
    await view.suggested.callback(i)
    assert view.draft.rules == GiveawayRules(min_level=4, **SUGGESTED_CHANCES)
    await view.equal.callback(i)
    assert view.draft.rules == GiveawayRules(min_level=4)


@pytest.mark.asyncio
async def test_the_rules_of_last_time_can_be_used_again(earlier):
    earlier.return_value = GiveawayRules(roles=(55, 99), min_level=3)
    i = _interaction()
    _embed, view = await _main(i)
    await view.same_rules.callback(i)
    assert view.draft.rules == GiveawayRules(roles=(55,), min_level=3)  # 99 is gone


@pytest.mark.asyncio
@pytest.mark.parametrize(("staff", "user_id"), [(False, 5), (True, 6)])
async def test_every_page_is_for_the_staff_member_who_opened_it(staff, user_id):
    _embed, view = await _main(_interaction())
    for page in (view, gb.who_page(view)[1], gb.chances_page(view)[1]):
        assert not await page.interaction_check(
            _interaction(staff=staff, user_id=user_id)
        )


@pytest.mark.asyncio
async def test_a_typing_mistake_keeps_what_was_typed():
    i = _interaction()
    i.channel = MagicMock(spec=discord.TextChannel)
    modal = gb.GiveawayModal(MagicMock())
    modal.prize._value, modal.duration._value, modal.winners._value = "A game", "soon", "1"
    await modal.on_submit(i)
    fix = i.response.send_message.await_args.kwargs["view"]
    await fix.change.callback(i)
    again = i.response.send_modal.await_args.args[0]
    assert (again.prize.default, again.duration.default) == ("A game", "soon")
