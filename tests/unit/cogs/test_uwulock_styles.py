"""Uwulock v2 — speech styles (owner request 2026-12-21).

*"…lock people to different kinds of things, like for example make people
talk like pirates or gangsters"*. Covers the style registry, the shared
protected-span skeleton (uwu output is byte-identical to v1), the pirate and
gangster rewriters, and the style threaded through service → relay → stage →
recap. v1 single-member behaviour stays in ``test_uwulock.py``.
"""

from __future__ import annotations

import os
import random
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import asyncpg
import pytest
import pytest_asyncio

from cogs.uwulock import relay as relay_mod
from cogs.uwulock.recap import recap_text
from cogs.uwulock.schemas import UWULOCK_CONFIG_SCHEMA
from cogs.uwulock.stage import UwulockStage
from core.runtime.message_pipeline import MessagePipelineContext
from services import uwulock_service
from services.uwulock_config import UwulockPolicy
from utils.gangsterify import gangsterify, gangsterify_scored
from utils.piratify import piratify, piratify_scored
from utils.speech_styles import DEFAULT_STYLE, STYLE_KEYS, get_style, rewrite_scored
from utils.uwuify import MAX_MESSAGE_LEN, swap_words, uwuify_scored

# ruff: noqa: S101

PROTECTED = (
    "https://example.com/you/are/my/friend <@123> <@&456> <#789> "
    "`you are my friend` <:pog:999> :smile: <t:1700000000:R>"
)


@pytest.fixture(autouse=True)
def _clean_state():
    uwulock_service._reset_for_tests()
    # These cover uwulock while it is on; test_uwulock_off_switch.py covers off.
    with (
        patch("cogs.uwulock.stage.is_enabled", new=AsyncMock(return_value=True)),
        patch("services.uwulock_service.is_enabled", new=AsyncMock(return_value=True)),
    ):
        yield
    uwulock_service._reset_for_tests()


# ---------------------------------------------------------------- registry


def test_styles_are_uwu_pirate_gangster_with_uwu_default():
    assert STYLE_KEYS == ("uwu", "pirate", "gangster")
    assert DEFAULT_STYLE == "uwu"


def test_unknown_or_missing_style_reads_as_uwu():
    # A v1 row (no style column value) or a removed style keeps working.
    assert get_style(None).key == "uwu"
    assert get_style("").key == "uwu"
    assert get_style("klingon").key == "uwu"
    assert get_style(" Pirate ").key == "pirate"


def test_rewrite_scored_dispatches_by_style():
    text = "Hello my friend, you are really cool"
    assert rewrite_scored("uwu", text) == uwuify_scored(text)
    assert rewrite_scored("pirate", text) == piratify_scored(text)
    assert rewrite_scored("gangster", text) == gangsterify_scored(text)


# ---------------------------------------------------------------- rewriters


def test_pirate_speech():
    out = piratify("Hello friends, you are my best buddy and the money is yours!")
    assert out.startswith("Ahoy hearties, ye be me best matey an' th' doubloons be")
    assert piratify("I was sailing all morning").startswith("I was sailin' all mornin'")


def test_gangster_speech():
    out = gangsterify("Hi guys, the cops took my money. Thanks, boss!")
    assert out.startswith(
        "Hey fellas, the coppers took my dough. Much obliged, big cheese!"
    )


def test_gangster_is_slang_not_a_dialect_respelling():
    # Plain spelling only: no respelled pronunciation of a real accent.
    out = gangsterify("these them those they forget about it you guys " * 3).lower()
    for respelled in ("dese", "dem ", "dose", "youse", "fuhged"):
        assert respelled not in out


@pytest.mark.parametrize("style", ["uwu", "pirate", "gangster"])
def test_every_style_keeps_protected_spans_verbatim(style):
    out, _ = rewrite_scored(style, f"you are my friend {PROTECTED} hello")
    for part in PROTECTED.split(" "):
        assert part in out


@pytest.mark.parametrize(
    ("style", "word"),
    [("pirate", "stop "), ("gangster", "police ")],
)
def test_every_style_leaves_over_long_rewrites_alone(style, word):
    # The rewrite grows ("stop"→"avast", "police"→"the coppers") past
    # Discord's 2000-character cap, so the original comes back untouched.
    text = (word * 1000)[: MAX_MESSAGE_LEN - 5]
    out, score = rewrite_scored(style, text)
    assert (out, score) == (text, 0)


@pytest.mark.parametrize("style", ["uwu", "pirate", "gangster"])
def test_every_style_is_deterministic_and_scores_zero_when_unchanged(style):
    text = "Hello my friend, you are cool"
    assert rewrite_scored(style, text) == rewrite_scored(style, text)
    assert rewrite_scored(style, "123 456") == ("123 456", 0)


def test_case_is_kept_on_swapped_words():
    assert swap_words("Hello YOU and you", {"hello": "ahoy", "you": "ye"}) == (
        "Ahoy YE and ye",
        3,
    )
    # Inside a longer word nothing is swapped ("your" is its own key).
    assert swap_words("youth", {"you": "ye"}) == ("youth", 0)


def test_short_ing_words_keep_their_g():
    assert piratify("king sing ring", rng=random.Random(0)) == "king sing ring"


# ---------------------------------------------------------------- settings


def test_default_style_setting_is_an_enum_defaulting_to_uwu():
    spec = {s.name: s for s in UWULOCK_CONFIG_SCHEMA.settings}["default_style"]
    assert spec.default == "uwu"
    assert spec.allowed_values == STYLE_KEYS
    assert spec.settings_key == "uwulock_default_style"
    spec.validator("pirate")
    with pytest.raises(ValueError, match="must be one of uwu, pirate, gangster"):
        spec.validator("klingon")


# ---------------------------------------------------------------- service


def _row(**over):
    row = {
        "guild_id": 1,
        "user_id": 2,
        "locked_by": 3,
        "channel_id": 4,
        "unlock_at": datetime.now(tz=timezone.utc) + timedelta(minutes=10),
        "locked_at": datetime.now(tz=timezone.utc),
        "message_count": 0,
        "top_line": "",
        "top_score": 0,
    }
    row.update(over)
    return row


def test_v1_row_without_style_reads_as_uwu():
    assert uwulock_service.UwuLock.from_row(_row()).style == "uwu"
    assert uwulock_service.UwuLock.from_row(_row(style="pirate")).style == "pirate"


async def _lock(style=None, policy=None):
    async def upsert(**kw):
        return _row(style=kw["style"])

    with (
        patch.object(
            uwulock_service.db, "upsert_lock", new=AsyncMock(side_effect=upsert)
        ) as up,
        patch(
            "services.audit_events.emit_audit_action", new=AsyncMock(return_value=True)
        ),
    ):
        lock = await uwulock_service.lock(
            1,
            2,
            actor_id=3,
            channel_id=4,
            style=style,
            policy=policy or UwulockPolicy(enabled=True),
        )
    return lock, up


@pytest.mark.asyncio
async def test_lock_stores_the_chosen_style():
    lock, up = await _lock("pirate")
    assert lock.style == "pirate"
    assert up.await_args.kwargs["style"] == "pirate"


@pytest.mark.asyncio
async def test_lock_without_style_uses_the_server_default():
    lock, _ = await _lock(None, UwulockPolicy(enabled=True, default_style="gangster"))
    assert lock.style == "gangster"
    lock, _ = await _lock(None)
    assert lock.style == "uwu"


@pytest.mark.asyncio
async def test_unknown_style_is_refused_before_anything_is_written():
    with (
        patch.object(uwulock_service.db, "upsert_lock", new=AsyncMock()) as up,
        pytest.raises(uwulock_service.UwulockStyleError),
    ):
        await uwulock_service.lock(
            1,
            2,
            actor_id=3,
            channel_id=4,
            style="klingon",
            policy=UwulockPolicy(enabled=True),
        )
    up.assert_not_awaited()


# ---------------------------------------------------------------- relay + stage


def _message(content="Hello my friend, you are cool"):
    perms = SimpleNamespace(manage_webhooks=True, manage_messages=True)
    channel = MagicMock(spec=["id", "permissions_for", "create_webhook", "webhooks"])
    channel.id = 4
    channel.permissions_for = MagicMock(return_value=perms)
    return SimpleNamespace(
        id=900,
        content=content,
        attachments=[],
        stickers=[],
        poll=None,
        guild=SimpleNamespace(id=1, me=object()),
        channel=channel,
        author=SimpleNamespace(
            id=2,
            bot=False,
            display_name="Ann",
            display_avatar=SimpleNamespace(url="https://cdn/a.png"),
        ),
        delete=AsyncMock(),
    )


def test_relay_text_uses_the_style():
    msg = _message()
    assert relay_mod.relay_text(msg, "pirate") == piratify_scored(msg.content)
    assert relay_mod.relay_text(msg) == uwuify_scored(msg.content)


@pytest.mark.asyncio
async def test_stage_relays_in_the_locks_style():
    uwulock_service._active[(1, 2)] = uwulock_service.UwuLock.from_row(
        _row(style="gangster"),
    )
    stage = UwulockStage(MagicMock())
    bot = MagicMock(
        user=SimpleNamespace(id=99), get_command=MagicMock(return_value=None)
    )
    ctx = MessagePipelineContext(bot=bot, message=_message(), metadata={})
    with (
        patch(
            "cogs.uwulock.stage.relay_message",
            new=AsyncMock(return_value=("Hey pal", 4)),
        ) as relay,
        patch.object(uwulock_service, "record_relay", new=AsyncMock()),
    ):
        result = await stage.process(ctx)
    assert result.short_circuit
    assert relay.await_args.kwargs["style"] == "gangster"


# ---------------------------------------------------------------- recap


def test_recap_names_the_style_and_keeps_v1_wording_for_uwu():
    now = datetime.now(tz=timezone.utc)
    uwu = uwulock_service.UwuLock.from_row(_row(locked_at=now - timedelta(minutes=10)))
    pirate = uwulock_service.UwuLock.from_row(
        _row(locked_at=now - timedelta(minutes=10), style="pirate"),
    )
    assert "<@2> was uwulocked for **10 minutes**" in recap_text(
        uwu, ended_by=None, now=now
    )
    assert "<@2> was pirate-locked for **10 minutes**" in recap_text(
        pirate, ended_by=None, now=now
    )
    mod = SimpleNamespace(mention="<@3>")
    assert "lifted <@2>'s uwulock" in recap_text(uwu, ended_by=mod, now=now)
    assert "lifted <@2>'s pirate lock" in recap_text(pirate, ended_by=mod, now=now)


# ---------------------------------------------------------------- real Postgres

_GUILD = 9_210_000_000_000_000_001


@pytest_asyncio.fixture
async def lock_db():
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL unset — real-Postgres integration test skipped (CI)")
    from utils.db import pool

    try:
        await pool.init()
    except (OSError, asyncpg.PostgresError) as exc:
        pytest.skip(f"Postgres unreachable ({type(exc).__name__}) — skipped")
    await pool.execute("DELETE FROM uwulock_locks WHERE guild_id=$1", (_GUILD,))
    try:
        yield pool
    finally:
        await pool.execute("DELETE FROM uwulock_locks WHERE guild_id=$1", (_GUILD,))
        await pool.close()


@pytest.mark.asyncio
async def test_style_column_round_trip(lock_db):
    from utils.db import uwulock as db

    member, mod = 1403818013408624642, 1403818013408624643
    until = datetime.now(tz=timezone.utc) + timedelta(minutes=5)
    # A row written the v1 way (no style) reads as uwu — migration 107's default.
    await lock_db.execute(
        "INSERT INTO uwulock_locks (guild_id, user_id, locked_by, channel_id, unlock_at)"
        " VALUES ($1, $2, $3, $4, $5)",
        (_GUILD, member, mod, 4, until),
    )
    rows = [r for r in await db.all_locks() if r["guild_id"] == _GUILD]
    assert uwulock_service.UwuLock.from_row(rows[0]).style == "uwu"
    # A re-lock takes the new style.
    row = await db.upsert_lock(
        guild_id=_GUILD,
        user_id=member,
        locked_by=mod,
        channel_id=4,
        unlock_at=until,
        style="pirate",
    )
    assert row["style"] == "pirate"
