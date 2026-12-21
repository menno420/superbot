"""Swear jar — count the server's swearing (owner request 2026-12-21).

Covers the matcher (``utils.text_obfuscation.count_word_hits``), the config
read model, the service seam (count / record / fine / reset), the message
stage, the jar embed, and a real-Postgres round trip of the tallies.
"""

from __future__ import annotations

import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import asyncpg
import discord
import pytest
import pytest_asyncio

from cogs.swearjar.schemas import SWEARJAR_CONFIG_SCHEMA
from cogs.swearjar.stage import SWEARJAR_STAGE_ORDER, SwearJarStage
from cogs.swearjar_cog import jar_embed
from core.runtime.message_pipeline import MessagePipelineContext
from services import swearjar_service
from services.swearjar_config import (
    DEFAULT_WORDS,
    JAR_EMOJI,
    MAX_HITS_PER_MESSAGE,
    SwearJarPolicy,
    parse_extra_words,
    validate_extra_words,
)
from utils.text_obfuscation import count_word_hits

# ruff: noqa: S101

_ON = SwearJarPolicy(enabled=True)


# ---------------------------------------------------------------- matcher


def test_counts_every_occurrence_with_the_filter_matcher():
    words = ("fuck*", "shit*", "damn*")
    assert count_word_hits("fuck this shit, fucking hell", words) == {
        "fuck*": 2,
        "shit*": 1,
    }
    assert count_word_hits("damn damn DAMN", words) == {"damn*": 3}


def test_evasion_spellings_count_at_least_once():
    words = ("fuck*", "shit*")
    assert count_word_hits("sh1t", words) == {"shit*": 1}
    assert count_word_hits("fuuuuck", words) == {"fuck*": 1}
    assert count_word_hits("f u c k", words) == {"fuck*": 1}


def test_ordinary_words_are_not_counted():
    hits = count_word_hits(
        "a classic assessment of the dickens novel, a prickly hello from scunthorpe",
        DEFAULT_WORDS,
    )
    assert hits == {}


def test_links_code_and_mentions_are_ignored():
    text = "see https://x.com/shit and `shit()` and <@123> but shit happens"
    assert swearjar_service.count_swears(text, ("shit*",)) == 1


def test_one_message_adds_at_most_the_cap():
    assert swearjar_service.count_swears("fuck " * 50, ("fuck*",)) == MAX_HITS_PER_MESSAGE


def test_nothing_to_count():
    assert swearjar_service.count_swears("", DEFAULT_WORDS) == 0
    assert swearjar_service.count_swears("fuck", ()) == 0


# ---------------------------------------------------------------- config


def test_policy_words_combine_default_and_extra_without_duplicates():
    policy = SwearJarPolicy(extra_words=("heck*", "fuck*"))
    assert policy.words[: len(DEFAULT_WORDS)] == DEFAULT_WORDS
    assert policy.words.count("fuck*") == 1
    assert "heck*" in policy.words
    only_own = SwearJarPolicy(use_default_words=False, extra_words=("heck*",))
    assert only_own.words == ("heck*",)


def test_extra_words_parse_and_validate():
    assert parse_extra_words(" Heck*, darn ,, x, heck* ") == ("heck*", "darn")
    assert parse_extra_words(None) == ()
    validate_extra_words("heck*, darn")
    validate_extra_words("")
    for bad in ("x", "he*ck", "a" * 40, ",".join(f"w{i:02}" for i in range(51))):
        with pytest.raises(ValueError):
            validate_extra_words(bad)


def test_schema_is_off_by_default_with_no_fine():
    specs = {s.name: s for s in SWEARJAR_CONFIG_SCHEMA.settings}
    assert specs["enabled"].default is False
    assert specs["fine"].default == 0
    assert specs["use_default_words"].default is True
    for spec in specs.values():
        assert spec.settings_key.startswith("swearjar_")
        assert spec.capability_required == "swearjar.settings.configure"
    with pytest.raises(ValueError):
        specs["fine"].validator(1001)


def test_default_words_hold_no_slurs():
    # The jar counts swearing; slurs belong on the prohibited list (deletes).
    assert not {"nigger*", "fag*", "retard*", "spic"} & set(DEFAULT_WORDS)


# ---------------------------------------------------------------- service


def _db_patches(row=None):
    row = row or {"guild_id": 1, "user_id": 2, "swears": 3, "coins": 0}
    return patch.object(swearjar_service.db, "add", new=AsyncMock(return_value=row))


@pytest.mark.asyncio
async def test_record_adds_hits_without_a_fine():
    with (
        _db_patches() as add,
        patch("services.economy_service.debit", new=AsyncMock()) as debit,
    ):
        entry = await swearjar_service.record(1, 2, 3, _ON)
    add.assert_awaited_once_with(1, 2, swears=3, coins=0)
    debit.assert_not_awaited()
    assert entry is not None and entry.member_swears == 3


@pytest.mark.asyncio
async def test_record_takes_the_fine_but_never_more_than_the_balance():
    policy = SwearJarPolicy(enabled=True, fine=10)
    with (
        _db_patches({"guild_id": 1, "user_id": 2, "swears": 2, "coins": 15}) as add,
        patch("utils.db.get_coins", new=AsyncMock(return_value=15)),
        patch("services.economy_service.debit", new=AsyncMock()) as debit,
    ):
        entry = await swearjar_service.record(1, 2, 2, policy)
    debit.assert_awaited_once()
    assert debit.await_args.args == (1, 2, 15)
    assert debit.await_args.kwargs["reason"] == "swearjar:fine"
    add.assert_awaited_once_with(1, 2, swears=2, coins=15)
    assert entry is not None and entry.coins_paid == 15


@pytest.mark.asyncio
async def test_broke_member_is_counted_but_pays_nothing():
    policy = SwearJarPolicy(enabled=True, fine=10)
    with (
        _db_patches() as add,
        patch("utils.db.get_coins", new=AsyncMock(return_value=0)),
        patch("services.economy_service.debit", new=AsyncMock()) as debit,
    ):
        await swearjar_service.record(1, 2, 1, policy)
    debit.assert_not_awaited()
    add.assert_awaited_once_with(1, 2, swears=1, coins=0)


@pytest.mark.asyncio
async def test_failed_fine_never_loses_the_count():
    policy = SwearJarPolicy(enabled=True, fine=10)
    with (
        _db_patches() as add,
        patch("utils.db.get_coins", new=AsyncMock(side_effect=RuntimeError("db"))),
    ):
        await swearjar_service.record(1, 2, 1, policy)
    add.assert_awaited_once_with(1, 2, swears=1, coins=0)


@pytest.mark.asyncio
async def test_reset_member_is_audited():
    with (
        patch.object(
            swearjar_service.db,
            "delete_member",
            new=AsyncMock(return_value={"user_id": 2, "swears": 7, "coins": 0}),
        ),
        patch(
            "services.audit_events.emit_audit_action",
            new=AsyncMock(return_value=True),
        ) as audit,
    ):
        removed = await swearjar_service.reset(1, actor_id=9, user_id=2)
    assert removed == 7
    kwargs = audit.await_args.kwargs
    assert kwargs["subsystem"] == "swearjar"
    assert kwargs["target"] == "member:2"
    assert kwargs["actor_id"] == 9


@pytest.mark.asyncio
async def test_reset_whole_jar():
    with (
        patch.object(
            swearjar_service.db,
            "totals",
            new=AsyncMock(return_value={"swears": 40, "coins": 5, "members": 3}),
        ),
        patch.object(swearjar_service.db, "clear_guild", new=AsyncMock(return_value=3)),
        patch("services.audit_events.emit_audit_action", new=AsyncMock(return_value=True)) as audit,
    ):
        removed = await swearjar_service.reset(1, actor_id=9)
    assert removed == 40
    assert audit.await_args.kwargs["target"] == "guild:1"


# ---------------------------------------------------------------- stage


def _message(content="well shit"):
    return SimpleNamespace(
        content=content,
        guild=SimpleNamespace(id=1),
        author=SimpleNamespace(id=2, bot=False),
        add_reaction=AsyncMock(),
    )


def _ctx(message, bot=None, **metadata):
    bot = bot or MagicMock(get_command=MagicMock(return_value=None))
    return MessagePipelineContext(bot=bot, message=message, metadata=dict(metadata))


def _stage_patches(enabled=True, policy=_ON):
    return (
        patch("cogs.swearjar.stage.load_enabled", new=AsyncMock(return_value=enabled)),
        patch("cogs.swearjar.stage.load_policy", new=AsyncMock(return_value=policy)),
        patch.object(swearjar_service, "record", new=AsyncMock()),
    )


@pytest.mark.asyncio
async def test_stage_counts_and_reacts_without_changing_the_message():
    msg = _message("well shit, fuck")
    p_enabled, p_policy, p_record = _stage_patches()
    with p_enabled, p_policy, p_record as record:
        result = await SwearJarStage().process(_ctx(msg))
    assert not result.short_circuit and not result.deleted
    record.assert_awaited_once()
    assert record.await_args.args[:3] == (1, 2, 2)
    msg.add_reaction.assert_awaited_once_with(JAR_EMOJI)


@pytest.mark.asyncio
async def test_stage_does_nothing_when_the_jar_is_off():
    msg = _message()
    p_enabled, p_policy, p_record = _stage_patches(enabled=False)
    with p_enabled, p_policy as policy, p_record as record:
        await SwearJarStage().process(_ctx(msg))
    policy.assert_not_awaited()
    record.assert_not_awaited()
    msg.add_reaction.assert_not_awaited()


@pytest.mark.asyncio
async def test_stage_skips_game_channels_commands_and_clean_text():
    command_bot = MagicMock(get_command=MagicMock(return_value=object()))
    p_enabled, p_policy, p_record = _stage_patches()
    with p_enabled, p_policy, p_record as record:
        stage = SwearJarStage()
        await stage.process(_ctx(_message(), game_channel="counting"))
        await stage.process(_ctx(_message("!shit"), bot=command_bot))
        await stage.process(_ctx(_message("a lovely day")))
    record.assert_not_awaited()


@pytest.mark.asyncio
async def test_stage_counts_even_when_the_reaction_fails_or_is_off():
    msg = _message()
    msg.add_reaction = AsyncMock(side_effect=discord.Forbidden(MagicMock(status=403), "no"))
    p_enabled, p_policy, p_record = _stage_patches()
    with p_enabled, p_policy, p_record as record:
        await SwearJarStage().process(_ctx(msg))
    record.assert_awaited_once()

    quiet = _message()
    p_enabled, p_policy, p_record = _stage_patches(policy=SwearJarPolicy(enabled=True, react=False))
    with p_enabled, p_policy, p_record as record:
        await SwearJarStage().process(_ctx(quiet))
    record.assert_awaited_once()
    quiet.add_reaction.assert_not_awaited()


def test_stage_order_sits_between_xp_and_uwulock():
    assert SWEARJAR_STAGE_ORDER == 35


# ---------------------------------------------------------------- embed


def test_jar_embed_shows_counts_and_never_text():
    totals = swearjar_service.JarTotals(swears=12, coins=30, members=2)
    top = [
        swearjar_service.MemberTally(5, 9, 30),
        swearjar_service.MemberTally(6, 3, 0),
    ]
    embed = jar_embed(totals, top, swearjar_service.MemberTally(6, 3, 0), enabled=True)
    body = embed.description + "".join(f.value for f in embed.fields)
    assert "**12** swears from **2** members" in body
    assert "30" in body and "<@5>" in body and "<@6>" in body
    assert embed.footer.text is None


def test_jar_embed_says_how_to_turn_it_on():
    embed = jar_embed(swearjar_service.JarTotals(0, 0, 0), [], None, enabled=False)
    assert "The jar is empty." in embed.fields[0].value
    assert "!settings" in embed.footer.text


# ---------------------------------------------------------------- real Postgres

_GUILD = 9_200_000_000_000_000_001


@pytest_asyncio.fixture
async def jar_db():
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL unset — real-Postgres integration test skipped (CI)")
    from utils.db import pool

    try:
        await pool.init()
    except (OSError, asyncpg.PostgresError) as exc:
        pytest.skip(f"Postgres unreachable ({type(exc).__name__}) — skipped")
    await pool.execute("DELETE FROM swear_jar WHERE guild_id=$1", (_GUILD,))
    try:
        yield
    finally:
        await pool.execute("DELETE FROM swear_jar WHERE guild_id=$1", (_GUILD,))
        await pool.close()


@pytest.mark.asyncio
async def test_tallies_round_trip(jar_db):
    a, b = 1403818013408624642, 1403818013408624643
    await swearjar_service.record(_GUILD, a, 3, _ON)
    await swearjar_service.record(_GUILD, a, 2, _ON)
    await swearjar_service.record(_GUILD, b, 1, _ON)
    assert await swearjar_service.totals(_GUILD) == swearjar_service.JarTotals(6, 0, 2)
    board = await swearjar_service.leaderboard(_GUILD)
    assert [(t.user_id, t.swears) for t in board] == [(a, 5), (b, 1)]
    with patch("services.audit_events.emit_audit_action", new=AsyncMock(return_value=True)):
        assert await swearjar_service.reset(_GUILD, actor_id=1, user_id=a) == 5
    assert (await swearjar_service.member(_GUILD, a)).swears == 0
    assert (await swearjar_service.totals(_GUILD)).swears == 1
