"""A Rock Paper Scissors tournament, played from the sign-up to the prize.

Until 2026-12-25 the clock of the sign-up stopped itself, so no tournament ever
started by itself, and a fee that was paid stayed away.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from cogs.rps_tournament import _tournament as module
from cogs.rps_tournament._tournament import OVER, PLAYING, SIGN_UP, RpsTournament


def _forbidden() -> discord.Forbidden:
    return discord.Forbidden(MagicMock(status=403, reason="no"), "no")


class World:
    """One server with members, channels, and a purse per member."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.members: dict[int, SimpleNamespace] = {}
        self.guild = SimpleNamespace(id=9, get_member=self.members.get)
        self.channel = MagicMock(id=1, send=AsyncMock())
        self.rooms: list[MagicMock] = []
        self.held: dict[int, int] = {}
        self.paid: list[int] = []
        self.refunds = 0
        self.no_rooms = False
        self.over: list[RpsTournament] = []

        async def room(_guild, first, second):
            if self.no_rooms:
                return None
            channel = MagicMock(id=100 + len(self.rooms), send=AsyncMock())
            channel.pair = (first, second)
            self.rooms.append(channel)
            return channel

        async def enter(*, user_id, fee, **_):
            await asyncio.sleep(0)
            self.held[user_id] = self.held.get(user_id, 0) + fee

        async def pay(*, winner_id, free_reward, **_):
            await asyncio.sleep(0)
            pot = sum(self.held.values()) or free_reward
            self.held.clear()
            self.paid.append(winner_id)
            return SimpleNamespace(paid=True, amount=pot)

        async def refund(*_, **__):
            back, self.refunds = len(self.held), self.refunds + len(self.held)
            self.held.clear()
            return back

        monkeypatch.setattr(module, "create_match_channel", room)
        monkeypatch.setattr(module, "delete_later", AsyncMock())
        monkeypatch.setattr(module, "add_player_to_db", AsyncMock())
        monkeypatch.setattr(module, "update_player_stats", MagicMock())
        monkeypatch.setattr(module.game_wager_workflow, "enter_tournament", enter)
        monkeypatch.setattr(module.game_wager_workflow, "payout_tournament", pay)
        monkeypatch.setattr(module.game_wager_workflow, "recover_escrow", refund)
        self.set_active = AsyncMock()
        self.clear_active = AsyncMock()
        monkeypatch.setattr(
            module.tournament_state_service, "set_active", self.set_active
        )
        monkeypatch.setattr(
            module.tournament_state_service, "clear_active", self.clear_active
        )

    def tournament(self, **changes) -> RpsTournament:
        kwargs = {"mode": "classic", "best_of": 1, **changes}
        return RpsTournament(
            self.guild, self.channel, on_over=self.over.append, **kwargs
        )

    def member(self, number: int) -> SimpleNamespace:
        return self.members.setdefault(
            number,
            SimpleNamespace(
                id=number, display_name=f"P{number}", mention=f"<@{number}>"
            ),
        )

    async def opened(self, players: int, **changes) -> RpsTournament:
        tournament = self.tournament(**changes)
        await tournament.open()
        for number in range(1, players + 1):
            assert (await tournament.join(self.member(number)))[0]
        return tournament

    def said(self) -> str:
        return "\n".join(
            str(c.args[0]) for c in self.channel.send.await_args_list if c.args
        )


@pytest.fixture
def world(monkeypatch):
    return World(monkeypatch)


async def _move(tournament, room, player, move):
    """What a press on a choice does."""
    return await tournament.matches[room.id].record_choice(player.id, move)


async def _type(tournament, room, player, text):
    message = SimpleNamespace(channel=room, author=player, content=text)
    return await tournament.play(message)


async def _wins(tournament, room, first=True):
    one, two = room.pair
    await _move(tournament, room, one, "rock" if first else "scissors")
    await _move(tournament, room, two, "scissors" if first else "rock")


async def test_the_clock_starts_it_by_itself(world, monkeypatch):
    monkeypatch.setattr(module, "REGISTRATION_SECONDS", 0.02)
    tournament = await world.opened(2)
    await asyncio.wait_for(tournament._sign_up_clock, timeout=5)
    assert tournament.stage == PLAYING
    assert len(world.rooms) == 1
    assert "still open" in world.said()
    tournament.drop()


async def test_the_clock_gives_the_fee_back_with_one_player(world, monkeypatch):
    monkeypatch.setattr(module, "REGISTRATION_SECONDS", 0.02)
    tournament = await world.opened(1, entry_fee=25)
    assert world.held == {1: 25}
    await asyncio.wait_for(tournament._sign_up_clock, timeout=5)
    assert tournament.stage == OVER
    assert world.held == {} and world.refunds == 1
    assert "got their entry fee back" in world.said()
    world.clear_active.assert_awaited_once()
    assert world.over == [tournament]


async def test_two_players_to_the_prize(world, monkeypatch):
    meter = MagicMock()
    monkeypatch.setattr(module.usage, "committed", meter)
    tournament = await world.opened(2, entry_fee=25, best_of=3)
    await tournament.begin()
    room = world.rooms[0]
    await _wins(tournament, room)
    assert world.paid == []
    await _wins(tournament, room)
    assert world.paid == [room.pair[0].id]
    await tournament._win(room.pair[0])
    meter.assert_called_once_with(9, "game.rps.tournament")
    assert tournament.stage == OVER
    assert "Prize: **50**" in world.said()


async def test_five_players_all_rounds_keep_the_settings(world):
    tournament = await world.opened(5, best_of=1)
    await tournament.begin("lizard_spock", 3)
    done = 0
    while done < len(world.rooms):
        room = world.rooms[done]
        for _ in range(2):
            await _move(tournament, room, room.pair[0], "spock")
            await _move(tournament, room, room.pair[1], "rock")
        done += 1
        assert done < 20
    assert done == 4  # everybody but the winner loses exactly one match
    assert len(world.paid) == 1


async def test_two_last_matches_at_the_same_time_pay_once(world):
    tournament = await world.opened(4)
    await tournament.begin()
    await asyncio.gather(*(_wins(tournament, room) for room in list(world.rooms)))
    assert len(world.rooms) == 3
    await _wins(tournament, world.rooms[2])
    assert len(world.paid) == 1


async def test_five_with_matches_ending_together(world):
    """The one without an opponent is not the winner while others still pair up."""
    world.channel.send = lambda *_, **__: asyncio.sleep(0)
    tournament = world.tournament()
    tournament.stage = PLAYING
    tournament.waiting = [world.member(n) for n in range(1, 7)]
    await tournament._start_round()
    await asyncio.gather(*(_wins(tournament, room) for room in list(world.rooms)))
    assert world.paid == []
    assert len(world.rooms) == 4
    tournament.drop()


@pytest.mark.parametrize("moved", [0, 1])
async def test_who_does_not_move_loses(world, monkeypatch, moved):
    monkeypatch.setattr(module, "MOVE_SECONDS", 0.05)
    tournament = await world.opened(2)
    await tournament.begin()
    room = world.rooms[0]
    if moved:
        await _move(tournament, room, room.pair[1], "rock")
    await asyncio.wait_for(tournament.matches[room.id].clock, timeout=5)
    assert len(world.paid) == 1
    if moved:
        assert world.paid == [room.pair[1].id]


async def test_no_channel_gives_everybody_the_fee_back(world):
    tournament = await world.opened(3, entry_fee=10)
    world.no_rooms = True
    await tournament.begin()
    assert tournament.stage == OVER
    assert world.refunds == 3 and world.paid == []


async def test_joining_twice_at_once_pays_once(world):
    tournament = await world.opened(0, entry_fee=10)
    answers = await asyncio.gather(
        *(tournament.join(world.member(1)) for _ in range(3))
    )
    assert [ok for ok, _ in answers].count(True) == 1
    assert world.held == {1: 10}
    tournament.drop()


async def test_joining_while_it_starts_is_refused_or_counted(world):
    tournament = await world.opened(2, entry_fee=10)
    late, _ = await asyncio.gather(tournament.join(world.member(3)), tournament.begin())
    assert late[0] is (3 in tournament.players)
    assert len(world.held) == len(tournament.players)
    ok, _ = await tournament.join(world.member(4))
    assert not ok
    tournament.drop()


async def test_a_player_who_left_the_server_does_not_stop_it(world):
    tournament = await world.opened(3)
    del world.members[2]
    await tournament.begin()
    assert {p.id for p in world.rooms[0].pair} == {1, 3}
    tournament.drop()


async def test_a_sign_up_that_cannot_be_posted_is_over(world):
    world.channel.send.side_effect = _forbidden()
    tournament = world.tournament()
    await tournament.open()
    assert tournament.stage == OVER
    assert world.over == [tournament]


async def test_a_failed_prize_gives_the_fees_back(world, monkeypatch):
    monkeypatch.setattr(
        module.game_wager_workflow,
        "payout_tournament",
        AsyncMock(side_effect=RuntimeError("db")),
    )
    tournament = await world.opened(2, entry_fee=10)
    await tournament.begin()
    await _wins(tournament, world.rooms[0])
    assert tournament.stage == OVER and world.refunds == 2


async def test_a_third_person_and_nonsense_change_nothing(world):
    tournament = await world.opened(2)
    await tournament.begin()
    room = world.rooms[0]
    assert "don't play" in await _move(tournament, room, world.member(7), "rock")
    assert await _type(tournament, room, room.pair[0], "banana")
    assert tournament.matches[room.id].moves == {}
    other = MagicMock(id=555)
    assert not await _type(tournament, other, room.pair[0], "rock")
    tournament.drop()


async def test_the_opponent_never_sees_a_choice_before_the_round_is_played(world):
    """Choices were typed in the channel both players read: the second always won."""
    tournament = await world.opened(2, mode="dragons")
    await tournament.begin()
    room = world.rooms[0]
    one, two = room.pair
    await _type(tournament, room, one, "dragon")
    assert tournament.matches[room.id].moves == {}, "a typed choice counted"
    assert "does not count" in room.send.await_args.args[0]
    room.send.reset_mock()
    assert await _move(tournament, room, one, "dragon") is None
    told = "\n".join(c.args[0] for c in room.send.await_args_list)
    assert "has chosen" in told and "dragon" not in told.lower()
    assert "already" in await _move(tournament, room, one, "rock")
    match = tournament.matches[room.id]
    await _move(tournament, room, two, "snake")
    assert "Dragon is the king of every 🐍 Snake" in "\n".join(
        c.args[0] for c in room.send.await_args_list
    )
    assert world.paid == [one.id]
    assert "over" in match.refusal(two.id)


async def test_the_button_opens_a_private_screen_with_every_choice(world):
    tournament = await world.opened(2, mode="dragons")
    await tournament.begin()
    room = world.rooms[0]
    view = room.send.await_args.kwargs["view"]
    press = MagicMock(user=room.pair[0])
    press.response.is_done = MagicMock(return_value=False)
    press.response.send_message = AsyncMock()
    press.followup.send = AsyncMock()
    press.original_response = AsyncMock()
    await view.children[0].callback(press)
    calls = [*press.response.send_message.mock_calls, *press.followup.send.mock_calls]
    sent = calls[0].kwargs
    assert sent["ephemeral"] is True
    assert len(sent["view"].children) == 15
    tournament.drop()


async def test_the_chat_ai_stays_out_of_a_match(world, monkeypatch):
    from cogs.rps_tournament._stage import RpsTournamentStage

    cog = _cog(monkeypatch)
    await cog.open_sign_up(world.guild, world.channel, mode="15")
    tournament = cog.tournaments[9]
    assert tournament.mode == "dragons"
    for number in (1, 2):
        await tournament.join(world.member(number))
    await tournament.begin()
    for channel, marked in ((world.rooms[0], True), (MagicMock(id=555), False)):
        message = SimpleNamespace(
            channel=channel, guild=world.guild, author=world.member(1), content="rock"
        )
        ctx = SimpleNamespace(message=message, metadata={})
        await RpsTournamentStage(cog).process(ctx)
        assert ("game_channel" in ctx.metadata) is marked
    tournament.drop()


async def test_an_unknown_variation_opens_nothing(world, monkeypatch):
    cog = _cog(monkeypatch)
    assert "no such" in await cog.open_sign_up(
        world.guild, world.channel, mode="banana"
    )
    assert cog.tournaments == {}


async def test_an_admin_pairs_two_who_wait(world):
    tournament = await world.opened(5)
    await tournament.begin()
    assert "waiting" in await tournament.pair_waiting(
        world.rooms[0].pair[0], world.rooms[0].pair[1]
    )
    lucky = tournament.waiting[0]
    await _wins(tournament, world.rooms[0])
    winner = world.rooms[0].pair[0]
    assert "play now" in await tournament.pair_waiting(lucky, winner)
    assert {p.id for p in world.rooms[2].pair} == {lucky.id, winner.id}
    tournament.drop()


# ------------------------------------------------------------------ the cog


def _cog(monkeypatch):
    from cogs import rps_tournament_cog as cog_module

    monkeypatch.setattr(
        cog_module.tournament_state_service, "get_active", AsyncMock(return_value="")
    )
    monkeypatch.setattr(
        cog_module, "resolve_default_entry_fee", AsyncMock(return_value=0)
    )
    return cog_module.RockPaperScissorsCog(MagicMock())


async def test_two_servers_do_not_share_a_tournament(world, monkeypatch):
    cog = _cog(monkeypatch)
    other = SimpleNamespace(id=10, get_member=world.members.get)
    assert await cog.open_sign_up(world.guild, world.channel) is None
    assert await cog.open_sign_up(other, world.channel) is None
    await cog.tournaments[9].join(world.member(1))
    assert cog.tournaments[10].players == {}
    await cog.tournaments[9].cancel("test")
    assert list(cog.tournaments) == [10]
    cog.tournaments[10].drop()


async def test_opening_twice_at_once_opens_one(world, monkeypatch):
    cog = _cog(monkeypatch)
    answers = await asyncio.gather(
        *(cog.open_sign_up(world.guild, world.channel) for _ in range(2))
    )
    assert answers.count(None) == 1
    assert "below 0" in await cog.open_sign_up(world.guild, world.channel, None, -5)
    cog.tournaments[9].drop()


@pytest.mark.parametrize("name", ["rps_register", "rps_start", "rps_matchup"])
async def test_only_admins_run_it(name):
    from discord.ext import commands

    from cogs.rps_tournament_cog import RockPaperScissorsCog

    command = getattr(RockPaperScissorsCog, name)
    member = SimpleNamespace(
        id=1, guild_permissions=SimpleNamespace(administrator=False)
    )
    with pytest.raises(commands.MissingPermissions):
        for check in command.checks:
            await check(SimpleNamespace(author=member))


async def test_settings_are_per_server(monkeypatch):
    cog = _cog(monkeypatch)
    ctx = MagicMock(send=AsyncMock())
    ctx.guild.id = 9
    await type(cog).rps_settings.callback(cog, ctx, "default_mode", "chess")
    assert cog.settings_for(9)["default_mode"] == "chess"
    assert cog.settings_for(10)["default_mode"] == "classic"


def test_sign_up_is_the_first_stage(world):
    assert world.tournament().stage == SIGN_UP
