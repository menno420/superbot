"""Giveaways (proof_channel subsystem) and the prize-lock fixes that ride along.

Covers the pure draw, request validation, the settings defaults (off), the
Enter button, the cog's end / reroll / cancel / start paths with Discord
mocked, the prize-lock timer fixes, and the rows against real Postgres.
"""

from __future__ import annotations

import asyncio
import os
import random
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import asyncpg
import discord
import pytest
import pytest_asyncio

from cogs.proof_channel_cog import ProofChannelCog
from services import giveaway_service
from services.giveaway_config import (
    DEFAULT_ENABLED,
    DEFAULT_GRANT_PROOF,
    DEFAULT_PROOF_MINUTES,
    MAX_RUNNING_PER_GUILD,
    GiveawayPolicy,
    load_policy,
)
from services.giveaway_service import Giveaway, GiveawayError
from services.giveaway_rules import GiveawayRules, MemberFacts
from views.giveaways import (
    CHANCES_CUSTOM_ID,
    ENTER_CUSTOM_ID,
    GiveawayEntryView,
    LeaveGiveawayView,
    ended_embed,
    running_embed,
)

# ruff: noqa: S101

_NOW = datetime.now(tz=timezone.utc)


def _giveaway(**overrides) -> Giveaway:
    base = dict(
        id=7,
        guild_id=42,
        channel_id=100,
        message_id=900,
        host_id=1,
        prize="Discord Nitro",
        winners_count=1,
        required_role_id=None,
        ends_at=_NOW + timedelta(hours=1),
        status="running",
        winner_ids=(),
    )
    base.update(overrides)
    return Giveaway(**base)


# ---------------------------------------------------------------- the draw


def test_draw_picks_distinct_winners_from_entrants():
    winners = giveaway_service.draw(dict.fromkeys([1, 2, 3, 4, 5], 1), 3, rng=random.Random(0))
    assert len(winners) == 3
    assert len(set(winners)) == 3
    assert set(winners) <= {1, 2, 3, 4, 5}


def test_draw_never_picks_excluded_or_ineligible():
    for seed in range(50):
        winners = giveaway_service.draw(
            dict.fromkeys([1, 2, 4, 5, 6], 10),
            6,
            exclude=[1, 2],
            rng=random.Random(seed),
        )
        assert sorted(winners) == [4, 5, 6]


def test_draw_with_fewer_entrants_than_winners_gives_everyone():
    assert sorted(giveaway_service.draw({5: 1, 9: 50}, 10)) == [5, 9]


def test_draw_with_nobody_eligible_is_empty():
    assert giveaway_service.draw({}, 3) == []
    assert giveaway_service.draw({1: 10, 2: 10}, 0) == []


def test_more_tickets_win_in_proportion():
    rng = random.Random(1)
    wins = [giveaway_service.draw({1: 10, 2: 30}, 1, rng=rng)[0] for _ in range(4000)]
    assert 0.72 < wins.count(2) / len(wins) < 0.78


# ---------------------------------------------------------------- validation


def test_validate_request_cleans_the_prize():
    assert giveaway_service.validate_request("  Discord   Nitro ", 1, 3600) == "Discord Nitro"


@pytest.mark.parametrize(
    ("prize", "winners", "seconds"),
    [
        ("", 1, 3600),
        ("x" * 201, 1, 3600),
        ("Nitro", 0, 3600),
        ("Nitro", 21, 3600),
        ("Nitro", 1, 59),
        ("Nitro", 1, 31 * 86400),
    ],
)
def test_validate_request_rejects_out_of_range(prize, winners, seconds):
    with pytest.raises(GiveawayError):
        giveaway_service.validate_request(prize, winners, seconds)


@pytest.mark.asyncio
async def test_create_refuses_past_the_per_server_cap():
    with patch.object(
        giveaway_service.db,
        "running_for_guild",
        new=AsyncMock(return_value=[{}] * MAX_RUNNING_PER_GUILD),
    ), patch.object(giveaway_service.db, "create", new=AsyncMock()) as create:
        with pytest.raises(GiveawayError):
            await giveaway_service.create(
                guild_id=42,
                channel_id=1,
                host_id=1,
                prize="Nitro",
                winners=1,
                duration_seconds=3600,
            )
    create.assert_not_awaited()


# ---------------------------------------------------------------- settings


def test_giveaways_ship_on_and_specs_match_the_policy_defaults():
    from cogs.proof_channel.schemas import PROOF_CHANNEL_CONFIG_SCHEMA

    specs = {s.name: s for s in PROOF_CHANNEL_CONFIG_SCHEMA.settings}
    assert DEFAULT_ENABLED is True
    assert specs["giveaways_enabled"].default is DEFAULT_ENABLED
    assert specs["giveaway_grant_proof"].default is DEFAULT_GRANT_PROOF
    assert specs["giveaway_proof_minutes"].default == DEFAULT_PROOF_MINUTES
    # The existing binding is still there.
    assert [b.name for b in PROOF_CHANNEL_CONFIG_SCHEMA.bindings] == ["proof_channel"]


@pytest.mark.parametrize("bad", [-1, 10081, "60", True])
def test_proof_minutes_validator_rejects(bad):
    from cogs.proof_channel.schemas import PROOF_CHANNEL_CONFIG_SCHEMA

    spec = next(
        s for s in PROOF_CHANNEL_CONFIG_SCHEMA.settings if s.name == "giveaway_proof_minutes"
    )
    with pytest.raises(ValueError):
        spec.validator(bad)


@pytest.mark.asyncio
async def test_load_policy_clamps_a_bad_stored_minutes_value():
    values = {"giveaways_enabled": True, "giveaway_proof_minutes": 99_999}

    async def fake(_gid, _sub, name, default):
        return values.get(name, default)

    with patch("services.settings_resolution.resolve_value", new=fake):
        policy = await load_policy(42)
    assert policy == GiveawayPolicy(enabled=True, grant_proof=True, proof_minutes=10080)


# ---------------------------------------------------------------- embeds + button


def test_running_embed_shows_the_essentials():
    embed = running_embed(_giveaway(rules=GiveawayRules(roles=(55,)), winners_count=3), 12)
    assert "Discord Nitro" in embed.description
    assert "Winners: **3**" in embed.description
    assert "<@&55>" in embed.description
    assert "Entries: **12**" in embed.description
    assert embed.footer.text == "Giveaway #7"


def test_the_longest_rules_still_fit_a_discord_message():
    from services.giveaway_rules import MAX_SCORE, ScoreNeed
    from views.giveaways import chances_embed

    ids = [10**18 + n for n in range(30)]
    rules = GiveawayRules(
        roles=tuple(ids[:10]), all_roles=True, excluded_roles=tuple(ids[10:20]),
        bypass_roles=tuple(ids[20:]), min_level=500, min_xp=10**8,
        min_member_days=3650, min_account_days=3650,
        scores=tuple(ScoreNeed(b, MAX_SCORE, 365) for b in ("battles", "coins", "farm")),
        role_tickets=tuple((r, 50) for r in ids[:5]), per_level=50, per_month=50,
        per_loss=50, win_keep=50,
    )
    giveaway = _giveaway(prize="x" * 200, rules=rules)
    facts = MemberFacts(scores=(1, 2, 3))
    for embed in (running_embed(giveaway, 9), chances_embed(giveaway, facts, entered=True)):
        assert len(embed.description) <= 4096 and len(embed) <= 6000
        assert all(len(f.value) <= 1024 for f in embed.fields)
        assert "<@&1000000000000000009>" in embed.description


def test_ended_embed_names_winners_or_nobody():
    assert "<@5>, <@6>" in ended_embed(_giveaway(), 9, [5, 6]).description
    assert "nobody won" in ended_embed(_giveaway(), 0, []).description


@pytest.mark.asyncio
async def test_only_members_who_meet_the_rules_are_weighed():
    role = SimpleNamespace(id=55)
    people = {
        1: SimpleNamespace(bot=False, roles=[]),
        2: SimpleNamespace(bot=True, roles=[role]),
        3: SimpleNamespace(bot=False, roles=[role]),
        4: None,  # left the server
    }
    everybody = await giveaway_service.weigh(_giveaway(), people, people.get)
    assert set(everybody) == {1, 3}
    gated = _giveaway(rules=GiveawayRules(roles=(55,)))
    assert set(await giveaway_service.weigh(gated, people, people.get)) == {3}


def test_a_giveaway_from_before_the_rules_keeps_its_role():
    row = dict(
        id=7, guild_id=42, channel_id=1, message_id=None, host_id=1, prize="x",
        winners_count=1, required_role_id=55, ends_at=_NOW, status="running",
        winner_ids=[], rules={}, created_at=_NOW,
    )
    assert Giveaway.from_row(row).rules == GiveawayRules(roles=(55,))
    assert not Giveaway.from_row({**row, "required_role_id": None}).rules.has_requirements


def _ids(view):
    return [c.custom_id for c in view.children]


def test_entry_view_has_static_custom_ids_and_no_empty_explanation():
    view = GiveawayEntryView()
    assert _ids(view) == [ENTER_CUSTOM_ID, CHANCES_CUSTOM_ID]
    assert view.timeout is None
    assert _ids(GiveawayEntryView(_giveaway())) == [ENTER_CUSTOM_ID]
    ruled = _giveaway(rules=GiveawayRules(per_level=1))
    assert CHANCES_CUSTOM_ID in _ids(GiveawayEntryView(ruled))


def _interaction(user_id: int = 5, *, roles=()):
    inter = MagicMock()
    inter.user = SimpleNamespace(id=user_id, bot=False, roles=list(roles))
    inter.message = SimpleNamespace(id=900)
    inter.response.is_done = MagicMock(return_value=False)
    inter.response.defer = AsyncMock(
        side_effect=lambda **_k: setattr(inter.response.is_done, "return_value", True)
    )
    inter.response.edit_message = AsyncMock()
    inter.followup.send = AsyncMock()
    cog = MagicMock()
    inter.client.get_cog = MagicMock(return_value=cog)
    return inter, cog


async def _click(view: GiveawayEntryView, inter, *, entered: bool = False) -> None:
    with patch.object(giveaway_service, "is_entered", new=AsyncMock(return_value=entered)):
        await view.enter.callback(inter)


def _said(inter) -> str:
    """The private answer: its text and its embed."""
    kwargs = inter.followup.send.await_args.kwargs
    assert kwargs["ephemeral"] is True
    embed = kwargs.get("embed")
    return (kwargs.get("content") or "") + (str(embed.to_dict()) if embed else "")


@pytest.mark.asyncio
async def test_enter_button_on_an_ended_giveaway():
    inter, _ = _interaction()
    with patch.object(
        giveaway_service, "get_by_message", new=AsyncMock(return_value=_giveaway(status="ended"))
    ), patch.object(giveaway_service, "enter", new=AsyncMock()) as enter:
        await _click(GiveawayEntryView(), inter)
    enter.assert_not_awaited()
    assert "ended" in _said(inter)


@pytest.mark.asyncio
async def test_enter_button_enforces_the_required_role():
    inter, _ = _interaction()
    with patch.object(
        giveaway_service,
        "get_by_message",
        new=AsyncMock(return_value=_giveaway(rules=GiveawayRules(roles=(55,)))),
    ), patch.object(giveaway_service, "enter", new=AsyncMock()) as enter:
        await _click(GiveawayEntryView(), inter)
    enter.assert_not_awaited()
    assert "<@&55>" in _said(inter)


@pytest.mark.asyncio
async def test_enter_button_enters_and_asks_for_a_refresh():
    inter, cog = _interaction()
    with patch.object(
        giveaway_service, "get_by_message", new=AsyncMock(return_value=_giveaway())
    ), patch.object(
        giveaway_service, "enter", new=AsyncMock(return_value=giveaway_service.ENTERED)
    ), patch.object(giveaway_service, "entry_count", new=AsyncMock(return_value=4)):
        await _click(GiveawayEntryView(), inter)
    assert "You're in" in _said(inter)
    cog.request_giveaway_refresh.assert_called_once_with(7)


@pytest.mark.asyncio
async def test_second_click_offers_leave_instead_of_double_entry():
    inter, cog = _interaction()
    with patch.object(
        giveaway_service, "get_by_message", new=AsyncMock(return_value=_giveaway())
    ), patch.object(
        giveaway_service, "enter", new=AsyncMock()
    ) as enter:
        await _click(GiveawayEntryView(), inter, entered=True)
    enter.assert_not_awaited()
    kwargs = inter.followup.send.await_args.kwargs
    assert isinstance(kwargs["view"], LeaveGiveawayView)
    cog.request_giveaway_refresh.assert_not_called()


@pytest.mark.asyncio
async def test_a_click_that_loses_the_race_with_the_draw_is_told_it_ended():
    # Codex P2 (sb #2499): never "You're in!" for an entry the draw didn't see.
    inter, cog = _interaction()
    with patch.object(
        giveaway_service, "get_by_message", new=AsyncMock(return_value=_giveaway())
    ), patch.object(giveaway_service, "enter", new=AsyncMock(return_value=giveaway_service.CLOSED)):
        await _click(GiveawayEntryView(), inter)
    assert "ended" in _said(inter)
    cog.request_giveaway_refresh.assert_not_called()


@pytest.mark.asyncio
async def test_leave_button_withdraws_the_entry():
    inter, _ = _interaction(user_id=5)
    view = LeaveGiveawayView(7, inter.user)
    with patch.object(
        giveaway_service, "get", new=AsyncMock(return_value=_giveaway())
    ), patch.object(giveaway_service, "leave", new=AsyncMock(return_value=True)) as leave:
        await view.leave.callback(inter)
    leave.assert_awaited_once()
    assert inter.response.edit_message.await_args.kwargs["content"] == "You left the giveaway."


# ---------------------------------------------------------------- the cog


class _Member:
    """A hashable stand-in for discord.Member (overwrite dicts key on it)."""

    def __init__(self, uid: int) -> None:
        self.id = uid
        self.bot = False
        self.roles: list = []
        self.display_name = f"m{uid}"
        self.mention = f"<@{uid}>"


def _member(uid: int) -> _Member:
    return _Member(uid)


def _cog_with_guild(members: dict[int, object]):
    bot = MagicMock()
    guild = MagicMock()
    guild.id = 42
    guild.unavailable = False
    guild.get_member = MagicMock(side_effect=lambda uid: members.get(uid))
    channel = MagicMock(spec=discord.TextChannel)
    channel.id = 100
    channel.send = AsyncMock()
    partial = MagicMock()
    partial.edit = AsyncMock()
    partial.to_reference = MagicMock(return_value=None)
    channel.get_partial_message = MagicMock(return_value=partial)
    guild.get_channel = MagicMock(return_value=channel)
    bot.get_guild = MagicMock(return_value=guild)
    cog = ProofChannelCog(bot)
    return cog, guild, channel, partial


def _fake_end(entrants: list[int], ended: Giveaway | None):
    """Stand-in for end_and_draw: draws from the members the cog can find."""

    async def fake(_gid, *, member_of, actor_id):
        if ended is None:
            return None
        winners = giveaway_service.draw(
            await giveaway_service.weigh(ended, entrants, member_of), ended.winners_count
        )
        return ended, winners, len(entrants)

    return AsyncMock(side_effect=fake)


@pytest.mark.asyncio
async def test_end_draws_announces_and_grants_the_proof_channel():
    members = {5: _member(5), 6: _member(6)}
    cog, guild, channel, partial = _cog_with_guild(members)
    proof = MagicMock(spec=discord.TextChannel)
    proof.mention = "#proof"
    cog.get_proof_channel = AsyncMock(return_value=proof)  # type: ignore[method-assign]
    cog._grant = AsyncMock()  # type: ignore[method-assign]
    ended = _giveaway(status="ended", winners_count=2)
    with patch.object(giveaway_service, "get", new=AsyncMock(return_value=_giveaway(winners_count=2))), \
         patch.object(giveaway_service, "end_and_draw", new=_fake_end([5, 6, 7], ended)), \
         patch(
             "cogs.proof_channel.giveaways.load_policy",
             new=AsyncMock(return_value=GiveawayPolicy(enabled=True, proof_minutes=60)),
         ):
        result = await cog._end_giveaway(7, actor_id=None)
    assert result is ended
    granted = cog._grant.await_args
    assert granted.args[0] is proof
    # 7 left the server, so it can't win: both remaining entrants win.
    assert sorted(m.id for m in granted.args[1]) == [5, 6]
    assert granted.kwargs["minutes"] == 60
    partial.edit.assert_awaited_once()
    assert partial.edit.await_args.kwargs["view"] is None
    sent = channel.send.await_args
    assert "You won **Discord Nitro**" in sent.args[0]
    assert "#proof" in sent.args[0]
    mentions = sent.kwargs["allowed_mentions"]
    assert mentions.everyone is False and mentions.roles is False
    assert sorted(o.id for o in mentions.users) == [5, 6]


@pytest.mark.asyncio
async def test_end_that_lost_the_race_draws_nothing():
    cog, _guild, channel, _p = _cog_with_guild({})
    with patch.object(giveaway_service, "get", new=AsyncMock(return_value=_giveaway())), \
         patch.object(giveaway_service, "end_and_draw", new=_fake_end([5], None)):
        assert await cog._end_giveaway(7, actor_id=1) is None
    channel.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_end_with_no_entries_says_nobody_won_and_grants_nothing():
    cog, _guild, channel, _p = _cog_with_guild({})
    cog._grant = AsyncMock()  # type: ignore[method-assign]
    with patch.object(giveaway_service, "get", new=AsyncMock(return_value=_giveaway())), \
         patch.object(giveaway_service, "end_and_draw", new=_fake_end([], _giveaway(status="ended"))):
        await cog._end_giveaway(7, actor_id=None)
    cog._grant.assert_not_awaited()
    assert "nobody won" in channel.send.await_args.args[0]


@pytest.mark.asyncio
async def test_proof_grant_off_announces_without_the_channel():
    cog, _guild, channel, _p = _cog_with_guild({5: _member(5)})
    cog._grant = AsyncMock()  # type: ignore[method-assign]
    with patch.object(giveaway_service, "get", new=AsyncMock(return_value=_giveaway())), \
         patch.object(giveaway_service, "end_and_draw", new=_fake_end([5], _giveaway(status="ended"))), \
         patch(
             "cogs.proof_channel.giveaways.load_policy",
             new=AsyncMock(return_value=GiveawayPolicy(enabled=True, grant_proof=False)),
         ):
        await cog._end_giveaway(7, actor_id=None)
    cog._grant.assert_not_awaited()
    assert "Head to" not in channel.send.await_args.args[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("outage", ["gone", "unavailable"])
async def test_end_while_the_server_is_unavailable_retries_instead_of_ending(outage):
    # Codex P2 (sb #2499): in an outage discord.py keeps the guild cached with
    # ``unavailable`` set — that must postpone the draw too.
    cog, guild, _ch, _p = _cog_with_guild({})
    if outage == "gone":
        cog.bot.get_guild = MagicMock(return_value=None)
    else:
        guild.unavailable = True
    cog._schedule_giveaway_end = MagicMock()  # type: ignore[method-assign]
    with patch.object(giveaway_service, "get", new=AsyncMock(return_value=_giveaway())), \
         patch.object(giveaway_service, "end_and_draw", new=AsyncMock()) as end:
        assert await cog._end_giveaway(7, actor_id=None) is None
    end.assert_not_awaited()
    assert cog._schedule_giveaway_end.call_args.kwargs["retry_in"] > 0


@pytest.mark.asyncio
async def test_a_failed_draw_is_retried_not_lost():
    cog, _guild, channel, _p = _cog_with_guild({})
    cog._schedule_giveaway_end = MagicMock()  # type: ignore[method-assign]
    with patch.object(giveaway_service, "get", new=AsyncMock(return_value=_giveaway())), \
         patch.object(
             giveaway_service,
             "end_and_draw",
             new=AsyncMock(side_effect=asyncpg.PostgresError("db down")),
         ):
        with pytest.raises(asyncpg.PostgresError):
            await cog._end_giveaway(7, actor_id=None)
    assert cog._schedule_giveaway_end.call_args.kwargs["retry_in"] > 0
    channel.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_concurrent_rerolls_never_draw_the_same_member():
    # Codex P2 (sb #2499): two staff rerolls at once must not both pick 8.
    members = {5: _member(5), 8: _member(8), 9: _member(9)}
    cog, _guild, _ch, _p = _cog_with_guild(members)
    cog._announce_winners = AsyncMock()  # type: ignore[method-assign]
    state = {"winners": (5,)}

    async def get(_gid):
        await asyncio.sleep(0)  # let the other reroll interleave if it can
        return _giveaway(status="ended", winner_ids=state["winners"])

    async def record(giveaway, winner_ids, *, actor_id, reroll):
        await asyncio.sleep(0)
        state["winners"] = (*state["winners"], *winner_ids)

    with patch.object(giveaway_service, "get", new=get), \
         patch.object(giveaway_service, "entry_ids", new=AsyncMock(return_value=[5, 8, 9])), \
         patch.object(giveaway_service, "record_winners", new=record):
        first, second = await asyncio.gather(
            cog._reroll_giveaway(7, 1, actor_id=1),
            cog._reroll_giveaway(7, 1, actor_id=2),
        )
    assert set(first).isdisjoint(second)
    assert sorted(state["winners"]) == [5, 8, 9]


@pytest.mark.asyncio
async def test_end_of_an_already_ended_giveaway_does_nothing():
    cog, _guild, _ch, _p = _cog_with_guild({})
    with patch.object(giveaway_service, "get", new=AsyncMock(return_value=_giveaway(status="ended"))), \
         patch.object(giveaway_service, "end_and_draw", new=AsyncMock()) as end:
        assert await cog._end_giveaway(7, actor_id=1) is None
    end.assert_not_awaited()


@pytest.mark.asyncio
async def test_reroll_excludes_everyone_already_drawn():
    members = {5: _member(5), 6: _member(6), 8: _member(8)}
    cog, _guild, _ch, _p = _cog_with_guild(members)
    cog._announce_winners = AsyncMock()  # type: ignore[method-assign]
    ended = _giveaway(status="ended", winner_ids=(5, 6))
    with patch.object(giveaway_service, "get", new=AsyncMock(return_value=ended)), \
         patch.object(giveaway_service, "entry_ids", new=AsyncMock(return_value=[5, 6, 8])), \
         patch.object(giveaway_service, "record_winners", new=AsyncMock()) as record:
        assert await cog._reroll_giveaway(7, 3, actor_id=1) == [8]
    assert record.await_args.kwargs["reroll"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["running", "cancelled"])
async def test_reroll_only_after_a_normal_end(status):
    cog, _guild, _ch, _p = _cog_with_guild({})
    with patch.object(giveaway_service, "get", new=AsyncMock(return_value=_giveaway(status=status))):
        with pytest.raises(GiveawayError):
            await cog._reroll_giveaway(7, 1, actor_id=1)


@pytest.mark.asyncio
async def test_commands_refuse_another_servers_giveaway():
    cog, _guild, _ch, _p = _cog_with_guild({})
    cog._end_giveaway = AsyncMock()  # type: ignore[method-assign]
    guild = SimpleNamespace(id=43)
    with patch.object(giveaway_service, "get", new=AsyncMock(return_value=_giveaway())):
        text = await cog._end_text(guild, 7, actor_id=1)
    assert "no giveaway #7 in this server" in text
    cog._end_giveaway.assert_not_awaited()


@pytest.mark.asyncio
async def test_start_refuses_while_giveaways_are_off():
    cog, guild, channel, _p = _cog_with_guild({})
    with patch(
        "cogs.proof_channel.giveaways.load_policy",
        new=AsyncMock(return_value=GiveawayPolicy(enabled=False)),
    ), patch.object(giveaway_service, "create", new=AsyncMock()) as create:
        with pytest.raises(GiveawayError, match="off in this server"):
            await cog._start_giveaway(
                guild,
                channel,
                SimpleNamespace(id=1),
                prize="Nitro",
                duration_text="1h",
                winners=1,
                required_role=None,
            )
    create.assert_not_awaited()


@pytest.mark.asyncio
async def test_start_rejects_an_unreadable_duration():
    cog, guild, channel, _p = _cog_with_guild({})
    with patch(
        "cogs.proof_channel.giveaways.load_policy",
        new=AsyncMock(return_value=GiveawayPolicy(enabled=True)),
    ):
        with pytest.raises(GiveawayError, match="duration"):
            await cog._start_giveaway(
                guild,
                channel,
                SimpleNamespace(id=1),
                prize="Nitro",
                duration_text="soon",
                winners=1,
                required_role=None,
            )


@pytest.mark.asyncio
async def test_start_posts_with_no_pings_and_schedules_the_end():
    cog, guild, channel, _p = _cog_with_guild({})
    perms = SimpleNamespace(view_channel=True, send_messages=True, embed_links=True)
    channel.permissions_for = MagicMock(return_value=perms)
    channel.mention = "#giveaways"
    channel.send = AsyncMock(return_value=SimpleNamespace(id=900, jump_url="https://x"))
    cog._schedule_giveaway_end = MagicMock()  # type: ignore[method-assign]
    created = _giveaway(message_id=None)
    with patch(
        "cogs.proof_channel.giveaways.load_policy",
        new=AsyncMock(return_value=GiveawayPolicy(enabled=True)),
    ), patch.object(giveaway_service, "create", new=AsyncMock(return_value=created)), \
         patch.object(giveaway_service, "attach_message", new=AsyncMock()) as attach, \
         patch.object(giveaway_service, "get", new=AsyncMock(return_value=_giveaway())):
        text = await cog._start_giveaway(
            guild,
            channel,
            SimpleNamespace(id=1),
            prize="@everyone Nitro",
            duration_text="2h",
            winners=1,
            required_role=None,
        )
    assert "Giveaway #7 started" in text
    sent = channel.send.await_args.kwargs
    assert isinstance(sent["view"], GiveawayEntryView)
    am = sent["allowed_mentions"]
    assert am.everyone is False and am.users is False and am.roles is False
    attach.assert_awaited_once_with(7, 900)
    cog._schedule_giveaway_end.assert_called_once()


@pytest.mark.asyncio
async def test_start_drops_the_row_when_the_post_fails():
    cog, guild, channel, _p = _cog_with_guild({})
    channel.permissions_for = MagicMock(
        return_value=SimpleNamespace(view_channel=True, send_messages=True, embed_links=True),
    )
    channel.mention = "#giveaways"
    channel.send = AsyncMock(side_effect=discord.HTTPException(MagicMock(status=500), "boom"))
    with patch(
        "cogs.proof_channel.giveaways.load_policy",
        new=AsyncMock(return_value=GiveawayPolicy(enabled=True)),
    ), patch.object(giveaway_service, "create", new=AsyncMock(return_value=_giveaway())), \
         patch.object(giveaway_service, "discard", new=AsyncMock()) as discard:
        with pytest.raises(GiveawayError):
            await cog._start_giveaway(
                guild,
                channel,
                SimpleNamespace(id=1),
                prize="Nitro",
                duration_text="2h",
                winners=1,
                required_role=None,
            )
    discard.assert_awaited_once_with(7)


@pytest.mark.asyncio
async def test_reconcile_reschedules_running_giveaways():
    cog, _guild, _ch, _p = _cog_with_guild({})
    cog._schedule_giveaway_end = MagicMock()  # type: ignore[method-assign]
    running = [_giveaway(id=1), _giveaway(id=2, ends_at=_NOW - timedelta(minutes=5))]
    with patch.object(giveaway_service, "all_running", new=AsyncMock(return_value=running)):
        await cog._reconcile_giveaways()
    assert [c.args[0].id for c in cog._schedule_giveaway_end.call_args_list] == [1, 2]


@pytest.mark.asyncio
async def test_an_overdue_giveaway_ends_at_once_after_a_restart():
    cog, _guild, _ch, _p = _cog_with_guild({})
    cog._end_giveaway = AsyncMock()  # type: ignore[method-assign]
    cog._schedule_giveaway_end(_giveaway(ends_at=_NOW - timedelta(minutes=5)))
    await asyncio.sleep(0.05)
    cog._end_giveaway.assert_awaited_once_with(7, actor_id=None)
    assert 7 not in cog._giveaway_tasks


@pytest.mark.asyncio
async def test_a_count_refresh_never_repaints_an_ended_giveaway():
    cog, _guild, _ch, partial = _cog_with_guild({})
    states = iter([_giveaway(status="ended")])
    with patch("cogs.proof_channel.giveaways._REFRESH_DELAY_SECONDS", 0), \
         patch.object(giveaway_service, "get", new=AsyncMock(side_effect=lambda _i: next(states))):
        cog.request_giveaway_refresh(7)
        cog.request_giveaway_refresh(7)  # a second click inside the window: no second task
        await asyncio.sleep(0.05)
    partial.edit.assert_not_awaited()
    assert 7 not in cog._refresh_pending


@pytest.mark.asyncio
async def test_a_dropped_connection_never_loses_the_winners():
    # Winners are drawn before anything is posted: a lost call must be repeated.
    cog, guild, channel, partial = _cog_with_guild({5: _Member(5)})
    reset = aiohttp.ClientOSError(104, "reset")
    partial.edit.side_effect = [reset, None]
    channel.send.side_effect = [reset, None]
    cog.get_proof_channel = AsyncMock(return_value=MagicMock(mention="#winners"))
    cog._grant = AsyncMock(side_effect=[reset, None])
    policy = MagicMock(grant_proof=True, proof_minutes=0)
    with patch("utils.discord_retry.RETRY_SECONDS", (0,)), \
         patch("cogs.proof_channel.giveaways.load_policy", new=AsyncMock(return_value=policy)):
        await cog._announce_winners(guild, _giveaway(status="ended"), [5], 1)
    assert partial.edit.await_count == cog._grant.await_count == channel.send.await_count == 2
    first, second = channel.send.await_args_list
    assert "<@5>" in second.args[0] and "#winners" in second.args[0]
    assert first.kwargs["nonce"] == second.kwargs["nonce"]  # Discord posts it once


@pytest.mark.asyncio
async def test_winners_are_announced_when_the_message_edit_keeps_failing():
    cog, guild, channel, partial = _cog_with_guild({})
    partial.edit.side_effect = aiohttp.ClientOSError(104, "reset")
    with patch("utils.discord_retry.RETRY_SECONDS", (0,)):
        await cog._announce_winners(guild, _giveaway(status="ended"), [5], 1)
    channel.send.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_click_during_the_count_update_gets_its_own_update():
    cog, _guild, _ch, partial = _cog_with_guild({})
    clicked = False

    async def edit(**_kwargs):
        nonlocal clicked
        if not clicked:
            clicked = True
            cog.request_giveaway_refresh(7)

    partial.edit.side_effect = edit
    with patch("cogs.proof_channel.giveaways._REFRESH_DELAY_SECONDS", 0), \
         patch.object(giveaway_service, "get", new=AsyncMock(return_value=_giveaway())), \
         patch.object(giveaway_service, "entry_count", new=AsyncMock(return_value=1)):
        cog.request_giveaway_refresh(7)
        await asyncio.sleep(0.05)
    assert partial.edit.await_count == 2


@pytest.mark.asyncio
async def test_cancel_marks_the_message_and_frees_the_timer():
    cog, _guild, _ch, partial = _cog_with_guild({})
    timer = MagicMock(done=lambda: False)
    cog._giveaway_tasks[7] = timer
    with patch.object(
        giveaway_service, "finish", new=AsyncMock(return_value=_giveaway(status="cancelled"))
    ) as finish:
        await cog._cancel_giveaway(7, actor_id=1)
    timer.cancel.assert_called_once()
    assert finish.await_args.kwargs["cancelled"] is True
    assert "cancelled" in partial.edit.await_args.kwargs["embed"].title


# ---------------------------------------------------------------- prize-lock fixes


def _proof_channel():
    ch = MagicMock(spec=discord.TextChannel)
    ch.id = 555
    ch.guild = SimpleNamespace(id=42, default_role=MagicMock(), me=MagicMock())
    ch.edit = AsyncMock()
    return ch


@pytest.fixture
def saved():
    """The channel's permissions are saved (see ``test_proof_session_restore.py``)."""
    with patch("services.proof_session.begin", new=AsyncMock(return_value=True)), \
         patch("services.proof_session.open_elsewhere", new=AsyncMock(return_value=[])):
        yield


@pytest.mark.asyncio
async def test_plain_grant_cancels_an_earlier_timed_session(saved):
    """+prize after timedprize: the old timer must not end the new session."""
    cog = ProofChannelCog(MagicMock())
    ch = _proof_channel()
    old = MagicMock(done=lambda: False)
    cog._timed_tasks[42] = old
    with patch("cogs.proof_channel_cog._emit_prize_audit", new=AsyncMock()), \
         patch("utils.db.proof_channel_locks.delete_lock", new=AsyncMock()) as delete:
        await cog._grant(ch, [_member(5)], actor_id=1)
    old.cancel.assert_called_once()
    assert 42 not in cog._timed_tasks
    # …and its persisted deadline goes too, so the boot sweep won't end it.
    delete.assert_awaited_once_with(42, 555)


@pytest.mark.asyncio
async def test_timed_grant_persists_and_schedules(saved):
    cog = ProofChannelCog(MagicMock())
    ch = _proof_channel()
    with patch("cogs.proof_channel_cog._emit_prize_audit", new=AsyncMock()), \
         patch("utils.db.proof_channel_locks.upsert_lock", new=AsyncMock()) as upsert:
        await cog._grant(ch, [_member(5), _member(6)], actor_id=None, minutes=30)
    upsert.assert_awaited_once()
    assert 42 in cog._timed_tasks
    cog._timed_tasks[42].cancel()
    overwrites = ch.edit.await_args.kwargs["overwrites"]
    assert {getattr(k, "id", None) for k in overwrites} >= {5, 6}


@pytest.mark.asyncio
async def test_lock_audit_names_every_winner():
    cog = ProofChannelCog(MagicMock())
    ch = _proof_channel()
    with patch("cogs.proof_channel_cog._emit_prize_audit", new=AsyncMock()) as audit:
        await cog._lock_for_winners(ch, [_member(5), _member(6)], actor_id=None)
    assert audit.await_args.kwargs["new_value"] == "winners:5,6"


@pytest.mark.asyncio
async def test_a_cancelled_timer_does_not_forget_its_replacement():
    cog = ProofChannelCog(MagicMock())
    ch = _proof_channel()
    cog._unlock = AsyncMock()  # type: ignore[method-assign]
    first = cog._schedule_unlock(ch, 42, 60)
    first.cancel()
    second = cog._schedule_unlock(ch, 42, 60)
    await asyncio.sleep(0)  # let the cancelled timer run its cleanup
    await asyncio.sleep(0)
    assert cog._timed_tasks.get(42) is second
    second.cancel()


@pytest.mark.asyncio
@pytest.mark.parametrize("minutes", [0, -5, 10081])
async def test_timedprize_rejects_out_of_range_minutes(minutes):
    cog = ProofChannelCog(MagicMock())
    cog._grant = AsyncMock()  # type: ignore[method-assign]
    cog.get_proof_channel = AsyncMock(return_value=_proof_channel())  # type: ignore[method-assign]
    ctx = MagicMock()
    ctx.send = AsyncMock()
    await ProofChannelCog.start_timed_prize_claim.callback(cog, ctx, _member(5), minutes)
    cog._grant.assert_not_awaited()
    assert "between 1 and" in ctx.send.await_args.args[0]


# ---------------------------------------------------------------- real Postgres

_GUILD = 9_215_000_000_000_000_001


@pytest_asyncio.fixture
async def gw_db():
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL unset — real-Postgres integration test skipped (CI)")
    from utils.db import pool

    try:
        await pool.init()
    except (OSError, asyncpg.PostgresError) as exc:
        pytest.skip(f"Postgres unreachable ({type(exc).__name__}) — skipped")
    await pool.execute("DELETE FROM giveaways WHERE guild_id=$1", (_GUILD,))
    try:
        with patch("services.audit_events.emit_audit_action", new=AsyncMock(return_value=True)):
            yield
    finally:
        await pool.execute("DELETE FROM giveaways WHERE guild_id=$1", (_GUILD,))
        await pool.close()


@pytest.mark.asyncio
async def test_giveaway_rows_round_trip(gw_db):
    from utils.db import giveaways as db

    g = await giveaway_service.create(
        guild_id=_GUILD,
        channel_id=1,
        host_id=2,
        prize="Nitro",
        winners=2,
        duration_seconds=3600,
        required_role_id=None,
    )
    assert g.running and g.message_id is None
    await giveaway_service.attach_message(g.id, 9_215_000_000_000_000_777)
    g = await giveaway_service.get_by_message(9_215_000_000_000_000_777)
    assert g is not None
    E, A, C = giveaway_service.ENTERED, giveaway_service.ALREADY_ENTERED, giveaway_service.CLOSED
    assert await giveaway_service.enter(g, 10) == E
    assert await giveaway_service.enter(g, 10) == A
    assert await giveaway_service.enter(g, 11) == E
    assert await giveaway_service.entry_count(g.id) == 2
    assert await giveaway_service.leave(g, 10) is True
    assert await giveaway_service.leave(g, 10) is False
    assert await giveaway_service.entry_ids(g.id) == [11]
    assert [r.id for r in await giveaway_service.running_for_guild(_GUILD)] == [g.id]

    result = await giveaway_service.end_and_draw(g.id, member_of=_anybody, actor_id=None)
    assert result is not None
    ended, winners, entries = result
    assert ended.status == "ended" and winners == [11] and entries == 1
    # Ending and the draw committed together: the winners are stored.
    assert (await giveaway_service.get(g.id)).winner_ids == (11,)
    # The timer and a staff end race: the second end does nothing.
    assert await giveaway_service.end_and_draw(g.id, member_of=_anybody, actor_id=2) is None
    assert await giveaway_service.finish(g.id, cancelled=True, actor_id=2) is None
    # Closed: no new entries, no leaving.
    assert await giveaway_service.enter(g, 12) == C
    assert await giveaway_service.leave(g, 11) is False

    await giveaway_service.record_winners(ended, [12], actor_id=2, reroll=True)
    assert (await giveaway_service.get(g.id)).winner_ids == (11, 12)
    assert await giveaway_service.running_for_guild(_GUILD) == []

    # Teardown drops the giveaway and, by cascade, its entries.
    assert await db.delete_for_guild(_GUILD) == 1
    assert await giveaway_service.entry_count(g.id) == 0


def _anybody(_uid: int):
    return SimpleNamespace(bot=False, roles=[], joined_at=_NOW, created_at=_NOW)


async def _new_running(prize: str = "Nitro") -> Giveaway:
    return await giveaway_service.create(
        guild_id=_GUILD,
        channel_id=1,
        host_id=2,
        prize=prize,
        winners=1,
        duration_seconds=3600,
    )


@pytest.mark.asyncio
async def test_an_entry_past_the_end_time_is_refused(gw_db):
    # Codex P2 (sb #2499): a late timer must not keep admitting entries.
    from utils.db import pool

    g = await _new_running()
    await pool.execute(
        "UPDATE giveaways SET ends_at = NOW() - INTERVAL '1 second' WHERE id=$1",
        (g.id,),
    )
    assert await giveaway_service.enter(g, 10) == giveaway_service.CLOSED
    assert await giveaway_service.entry_count(g.id) == 0


@pytest.mark.asyncio
async def test_an_entry_waits_for_a_draw_in_progress_and_is_refused(gw_db):
    # Codex P2 (sb #2499): an Enter click racing the draw either lands before
    # the draw reads the entries or is told the giveaway ended — never both.
    from utils.db import giveaways as db
    from utils.db import transaction

    g = await _new_running()
    async with transaction() as conn:
        assert await db.finish(g.id, "ended", conn=conn) is not None
        entering = asyncio.create_task(giveaway_service.enter(g, 13))
        await asyncio.sleep(0.3)
        assert not entering.done()  # blocked on the draw's row lock
    assert await entering == giveaway_service.CLOSED
    assert await giveaway_service.entry_count(g.id) == 0


@pytest.mark.asyncio
async def test_a_failed_draw_leaves_the_giveaway_running(gw_db):
    # Codex P2 (sb #2499): ending and recording winners commit together.
    g = await _new_running()
    await giveaway_service.enter(g, 10)
    with patch.object(
        giveaway_service.db,
        "add_winners",
        new=AsyncMock(side_effect=asyncpg.PostgresError("write failed")),
    ):
        with pytest.raises(asyncpg.PostgresError):
            await giveaway_service.end_and_draw(g.id, member_of=_anybody, actor_id=None)
    still = await giveaway_service.get(g.id)
    assert still is not None and still.running and still.winner_ids == ()



async def _finished(entrants, winners) -> None:
    """A giveaway that ended with these entries and winners."""
    g = await _new_running()
    for uid in entrants:
        await giveaway_service.enter(g, uid)
    await giveaway_service.finish(g.id, actor_id=None)
    await giveaway_service.record_winners(g, winners, actor_id=None)


@pytest.mark.asyncio
async def test_a_reroll_counts_as_won_on_the_day_of_the_reroll(gw_db):
    from utils.db import pool

    old = await _new_running()
    await giveaway_service.enter(old, 10)
    await giveaway_service.finish(old.id, actor_id=None)
    await pool.execute(
        "UPDATE giveaways SET ended_at = NOW() - INTERVAL '40 days' WHERE id=$1", (old.id,)
    )
    await _finished([10], [])  # lost after that, before the reroll
    await giveaway_service.record_winners(old, [10], actor_id=2, reroll=True)
    now = await giveaway_service.create(
        guild_id=_GUILD, channel_id=1, host_id=2, prize="x", winners=1,
        duration_seconds=60, rules=GiveawayRules(per_loss=1, win_keep=50),
    )
    facts = (await giveaway_service.load_facts(now, {10: _anybody(10)}))[10]
    assert (facts.losses, facts.days_since_win) == (0, 0)


@pytest.mark.asyncio
async def test_rules_and_history_are_read_from_the_rows(gw_db):
    from services import score_service
    from services.giveaway_rules import ScoreNeed
    from utils.db import pool

    rules = GiveawayRules(
        min_level=3,
        scores=(ScoreNeed("battles", 2, 7),),
        role_tickets=((55, 4),),
        per_loss=5,
        win_keep=50,
    )
    g = await giveaway_service.create(
        guild_id=_GUILD, channel_id=1, host_id=2, prize="Nitro", winners=1,
        duration_seconds=3600, rules=rules,
    )
    assert (await giveaway_service.get(g.id)).rules == rules
    assert await giveaway_service.latest_rules(_GUILD) == rules
    await _finished([10, 11], [10])  # 10 won, then lost once; 11 never won
    await _finished([10, 11], [])
    cancelled = await _new_running()
    await giveaway_service.enter(cancelled, 11)
    await giveaway_service.finish(cancelled.id, cancelled=True, actor_id=None)
    try:
        await pool.execute(
            "INSERT INTO xp (user_id, guild_id, xp, level) VALUES (10, $1, 900, 4)",
            (_GUILD,),
        )
        await score_service.add(_GUILD, 10, score_service.BATTLES, 3)
        facts = await giveaway_service.load_facts(
            g, {10: _anybody(10), 11: _anybody(11)}
        )
        assert facts[10] == MemberFacts(
            level=4, xp=900, scores=(3,), losses=1, days_since_win=0
        )
        assert facts[11] == MemberFacts(scores=(0,), losses=2)
        await giveaway_service.enter(g, 10)
        await giveaway_service.enter(g, 11)
        _g, winners, entries = await giveaway_service.end_and_draw(
            g.id, member_of=_anybody, actor_id=None
        )
        assert winners == [10] and entries == 2  # 11 does not meet the level
    finally:
        await pool.execute("DELETE FROM xp WHERE guild_id=$1", (_GUILD,))
        await pool.execute("DELETE FROM score_days WHERE guild_id=$1", (_GUILD,))
        await pool.execute("DELETE FROM score_totals WHERE guild_id=$1", (_GUILD,))


@pytest.mark.parametrize("operation", ["end", "cancel"])
@pytest.mark.parametrize("failure", [asyncio.CancelledError, asyncpg.PostgresError])
async def test_interrupted_staff_action_keeps_the_original_timer(operation, failure):
    cog, _, _, _ = _cog_with_guild({})
    cog._schedule_giveaway_end(_giveaway())
    original = cog._giveaway_tasks[7]
    try:
        method = cog._end_giveaway if operation == "end" else cog._cancel_giveaway
        with (
            patch.object(giveaway_service, "get", return_value=_giveaway()),
            patch.object(giveaway_service, "finish", side_effect=failure()),
            patch.object(giveaway_service, "end_and_draw", side_effect=failure()),
            pytest.raises(failure),
        ):
            await method(7, actor_id=1)
        assert cog._giveaway_tasks[7] is original
        assert not original.done()
    finally:
        original.cancel()
        await asyncio.gather(original, return_exceptions=True)


async def test_timed_end_retries_even_when_first_read_fails():
    cog, _, _, _ = _cog_with_guild({})
    with patch.object(giveaway_service, "get", side_effect=ConnectionError()):
        cog._schedule_giveaway_end(_giveaway(), retry_in=0)
        first = cog._giveaway_tasks[7]
        await first
    replacement = cog._giveaway_tasks[7]
    assert replacement is not first
    replacement.cancel()
    await asyncio.gather(replacement, return_exceptions=True)


async def test_late_leave_cannot_change_the_draw(gw_db):
    from utils.db import pool

    game = await _new_running()
    await giveaway_service.enter(game, 10)
    await pool.execute("UPDATE giveaways SET ends_at=NOW() WHERE id=$1", (game.id,))
    assert not await giveaway_service.leave(game, 10)
    assert await giveaway_service.entry_ids(game.id) == [10]


async def test_staff_get_committed_result_when_channel_is_gone():
    cog, guild, _, _ = _cog_with_guild({})
    guild.get_channel.return_value = None
    ended = _giveaway(status="ended", winner_ids=(5,))
    with (
        patch.object(giveaway_service, "get", return_value=_giveaway()),
        patch.object(giveaway_service, "end_and_draw", return_value=(ended, [5], 1)),
    ):
        text = await cog._end_text(guild, 7, actor_id=1)
    assert "announced" not in text
    assert "5" in text


async def test_boot_retry_does_not_replace_a_timer_created_during_outage():
    cog, _, _, _ = _cog_with_guild({})
    cog._schedule_giveaway_end(_giveaway())
    original = cog._giveaway_tasks[7]
    jobs = {}

    def spawn(name, coro):
        jobs[name] = asyncio.create_task(coro)
        return jobs[name]

    try:
        with (
            patch("cogs.proof_channel.giveaways._GUILD_RETRY_SECONDS", 0),
            patch.object(giveaway_service, "all_running", side_effect=[ConnectionError(), [_giveaway(), _giveaway(id=8)]]),
            patch("cogs.proof_channel.giveaways.tasks.spawn", side_effect=spawn),
        ):
            await cog._reconcile_giveaways()
            await jobs["giveaway:retry_reconcile"]
            assert cog._giveaway_tasks[7] is original
            assert 8 in cog._giveaway_tasks
    finally:
        timers = list(cog._giveaway_tasks.values())
        for timer in timers:
            timer.cancel()
        await asyncio.gather(*timers, return_exceptions=True)
