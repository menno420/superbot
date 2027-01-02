"""Cog-level tests for `!pay` / `!transfer` (peer coin transfer).

Wires the long-ready, fully-audited `economy_service.transfer()` to a user
command (FINAL-REVIEW §6.3 "ready-but-unwired"). Named `pay`/`transfer`, NOT
`give` — the `give` token is banned surface-wide after the #1541 boot
collision (Q-0211; `tests/unit/invariants/test_extension_integrity.py` pins
the ban). The service already guards positivity / self-transfer /
insufficient funds inside one transaction with two audit rows; the cog layer
adds the UX guards (missing args, bot recipient, friendly copy) and mirrors
the sibling money-command idiom (ECONOMY_COLOR embed + `post_log_embed`).
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from cogs.economy_cog import EconomyCog
from services.economy_service import InsufficientFundsError


def _ctx(*, guild_id: int = 55, author_id: int = 7) -> MagicMock:
    ctx = MagicMock()
    ctx.guild = MagicMock()
    ctx.guild.id = guild_id
    ctx.author = MagicMock(spec=discord.Member)
    ctx.author.id = author_id
    ctx.author.bot = False
    ctx.author.mention = f"<@{author_id}>"
    ctx.author.display_name = "Payer"
    ctx.send = AsyncMock()
    return ctx


def _member(id_: int = 9, *, bot: bool = False) -> MagicMock:
    m = MagicMock(spec=discord.Member)
    m.id = id_
    m.bot = bot
    m.mention = f"<@{id_}>"
    m.display_name = "Payee"
    return m


def _cog() -> EconomyCog:
    return EconomyCog(MagicMock())


async def _invoke(cog, ctx, member, amount):
    await cog.pay.callback(cog, ctx, member, amount)


@pytest.mark.asyncio
async def test_pay_happy_path_transfers_and_logs():
    cog, ctx, member = _cog(), _ctx(), _member()
    with (
        patch(
            "cogs.economy_cog.economy_service.transfer",
            new_callable=AsyncMock,
            return_value=(90, 110),
        ) as transfer,
        patch(
            "cogs.economy_cog.post_log_embed",
            new_callable=AsyncMock,
        ) as log,
    ):
        await _invoke(cog, ctx, member, 10)

    transfer.assert_awaited_once_with(
        55,
        7,
        9,
        10,
        reason="gift",
        actor_id=7,
    )
    embed = ctx.send.call_args.kwargs["embed"]
    field_values = [f.value for f in embed.fields]
    assert field_values == ["**10** 🪙"]  # receipt shows only the transfer
    log.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("member", "amount"),
    [
        (None, 10),  # missing member
        ("payee", None),  # missing amount
        ("bot", 10),  # bot recipient
        ("self", 10),  # self-transfer
        ("payee", 0),  # non-positive
        ("payee", -5),
    ],
)
async def test_pay_guard_rails_never_reach_the_service(member, amount):
    cog, ctx = _cog(), _ctx()
    target = {
        None: None,
        "payee": _member(),
        "bot": _member(bot=True),
        "self": None,
    }.get(member, _member())
    if member == "self":
        target = _member(id_=ctx.author.id)

    with patch(
        "cogs.economy_cog.economy_service.transfer",
        new_callable=AsyncMock,
    ) as transfer:
        await _invoke(cog, ctx, target, amount)

    transfer.assert_not_awaited()
    ctx.send.assert_awaited_once()  # friendly copy, no crash


@pytest.mark.asyncio
async def test_pay_insufficient_funds_is_friendly():
    cog, ctx, member = _cog(), _ctx(), _member()
    with (
        patch(
            "cogs.economy_cog.economy_service.transfer",
            new_callable=AsyncMock,
            side_effect=InsufficientFundsError("user=7 has 3 coins, needs 10"),
        ),
        patch(
            "cogs.economy_cog.db.get_coins",
            new_callable=AsyncMock,
            return_value=3,
        ),
        patch(
            "cogs.economy_cog.post_log_embed",
            new_callable=AsyncMock,
        ) as log,
    ):
        await _invoke(cog, ctx, member, 10)

    message = ctx.send.call_args.args[0]
    assert "Not enough coins" in message
    assert "**3**" not in message
    log.assert_not_awaited()


def test_pay_never_uses_the_banned_give_token():
    # Q-0211: `give` crashed the bot at boot via a top-level name collision
    # and is banned surface-wide; this command must never regrow it.
    names = {EconomyCog.pay.name, *EconomyCog.pay.aliases}
    assert "give" not in names
    assert names == {"pay", "transfer"}


@pytest.mark.usefixtures("hidden_menus")
async def test_wallet_rechecks_target_consent_at_private_open(monkeypatch):
    ctx, member = _ctx(), _member()
    coins = AsyncMock(return_value=1234)
    share = AsyncMock(return_value=False)
    monkeypatch.setattr("cogs.economy_cog.db.get_coins", coins)
    monkeypatch.setattr("services.member_menu.shares_wallet", share)
    await EconomyCog.balance.callback(_cog(), ctx, member)
    launcher = ctx.send.await_args.kwargs["view"]
    assert "embed" not in ctx.send.await_args.kwargs
    ctx.guild.get_member.return_value = member
    click = MagicMock(user=ctx.author, guild=ctx.guild, guild_id=ctx.guild.id)
    denied, _ = await launcher.build(click)
    assert "private" in denied.description
    coins.assert_not_awaited()
    share.return_value = True
    allowed, _ = await launcher.build(click)
    assert "1,234" in allowed.fields[0].value
    coins.assert_awaited_once_with(member.id, ctx.guild.id)


@pytest.mark.usefixtures("hidden_menus")
@pytest.mark.parametrize(
    "change", ["left", "left_during_read", "private", "unavailable"]
)
async def test_wallet_requires_current_membership_and_consent(monkeypatch, change):
    ctx, member = _ctx(), _member()
    guild = ctx.guild
    guild.get_member.return_value = None if change == "left" else member
    choice = AsyncMock(return_value={"value": "share"})

    async def load_balance(user_id, guild_id):
        assert (user_id, guild_id) == (member.id, guild.id)
        if change == "left_during_read":
            guild.get_member.return_value = None
        elif change == "private":
            choice.return_value = {"value": "private"}
        elif change == "unavailable":
            choice.side_effect = TimeoutError()
        return 987654

    coins = AsyncMock(side_effect=load_balance)
    monkeypatch.setattr("cogs.economy_cog.db.get_coins", coins)
    monkeypatch.setattr("services.member_menu.storage.get_preference", choice)
    await EconomyCog.balance.callback(_cog(), ctx, member)
    launcher = ctx.send.await_args.kwargs["view"]
    click = MagicMock(user=ctx.author, guild=guild, guild_id=guild.id)
    result, _ = await launcher.build(click)
    assert not result.fields
    assert "private" in result.description
    if change == "left":
        coins.assert_not_awaited()
        choice.assert_not_awaited()
    else:
        coins.assert_awaited_once()


async def test_own_prefix_wallet_still_posts_here(monkeypatch):
    ctx = _ctx()
    coins = AsyncMock(return_value=1234)
    share = AsyncMock(return_value=False)
    monkeypatch.setattr("cogs.economy_cog.db.get_coins", coins)
    monkeypatch.setattr("services.member_menu.shares_wallet", share)
    await EconomyCog.balance.callback(_cog(), ctx)
    share.assert_not_awaited()
    coins.assert_awaited_once_with(ctx.author.id, ctx.guild.id)
    assert "1,234" in ctx.send.await_args.kwargs["embed"].fields[0].value
