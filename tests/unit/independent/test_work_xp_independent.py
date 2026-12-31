"""Independent checks of Work/chat XP against real PostgreSQL.

Synthetic data only. Discord is faked; the only patched seam on the role path
is ``role_automation.apply`` (the mutation itself).
"""

from __future__ import annotations

import asyncio
import os
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import asyncpg
import pytest
import pytest_asyncio

from services import earning_service, role_automation, score_service, xp_service
from services.role_automation import ApplyResult
from services.xp_role_sync import sync_level_roles
from utils import db
from utils.db import migrations, pool
from utils.guild_config_accessors import invalidate_xp_threshold_roles
from views.economy import work_panel

_G1, _G2 = 9_100_000_000_000_000_001, 9_100_000_000_000_000_002
_ANN, _BEN = 101, 102
_JOINED = datetime(2025, 1, 1, tzinfo=timezone.utc)
_JOB = "janitor"


@pytest_asyncio.fixture
async def database():
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL unset")
    try:
        await pool.init()
    except (OSError, asyncpg.PostgresError) as exc:
        if os.environ.get("REQUIRE_POSTGRES") == "1":
            raise
        pytest.skip(type(exc).__name__)
    await migrations.ensure_migrations_table()
    await migrations.create_tables()
    await migrations.run_migrations()

    async def sweep():
        for table in (
            "xp",
            "economy",
            "job_progress",
            "score_totals",
            "score_daily",
            "score_days",
            "role_thresholds",
            "economy_audit_log",
        ):
            if await pool.get().fetchval("SELECT to_regclass($1)", table):
                await pool.get().execute(
                    f"DELETE FROM {table} WHERE guild_id = ANY($1::bigint[])",
                    [_G1, _G2],
                )
        for guild in (_G1, _G2):
            invalidate_xp_threshold_roles(guild)

    await sweep()
    try:
        yield pool.get()
    finally:
        await sweep()
        await pool.close()


async def _row(user=_ANN, guild=_G1):
    row = await db.get_xp(user, guild)
    return {k: row[k] for k in ("xp", "level", "messages", "last_xp")}


async def _seed(database, xp, *, level=None, messages=0, user=_ANN, guild=_G1):
    await database.execute(
        "INSERT INTO xp (user_id, guild_id, xp, level, messages, last_xp) "
        "VALUES ($1,$2,$3,$4,$5,0)",
        user,
        guild,
        xp,
        db.level_progress(xp)[0] if level is None else level,
        messages,
    )


async def _tier(database, role_id, level, *, guild=_G1, name=None):
    await database.execute(
        "INSERT INTO role_thresholds (guild_id, role_name, role_id, days_required,"
        " level_required, xp_auto_assign) VALUES ($1,$2,$3,0,$4,TRUE)",
        guild,
        name or f"tier{level}",
        role_id,
        level,
    )
    invalidate_xp_threshold_roles(guild)


class _Guild:
    def __init__(self, role_names: dict[int, str], guild_id=_G1, held=()):
        self.id = guild_id
        self.roles = [SimpleNamespace(id=i, name=n) for i, n in role_names.items()]
        self.member = SimpleNamespace(
            id=_ANN,
            guild=self,
            joined_at=_JOINED,
            display_name="ann",
            roles=[r for r in self.roles if r.id in held],
        )

    def get_role(self, role_id):
        return next((r for r in self.roles if r.id == role_id), None)

    def get_member(self, user_id):
        return self.member if user_id == _ANN else None

    async def fetch_member(self, user_id):
        return self.member


def _client(guild):
    return SimpleNamespace(get_guild=lambda gid: guild if gid == guild.id else None)


def _record_apply():
    async def fake(guild, assignments, **kwargs):
        return ApplyResult(attempted=len(assignments), succeeded=len(assignments))

    return patch.object(role_automation, "apply", AsyncMock(side_effect=fake))


def _added(apply):
    return [p.add_role_id for call in apply.await_args_list for p in call.args[1]]


async def _chat(amount, *, source="chat", now=1_000_000, cooldown=60, **who):
    return await xp_service.award_message(
        guild_id=who.get("guild", _G1),
        user_id=who.get("user", _ANN),
        amount=amount,
        source=source,
        now=now,
        cooldown=cooldown,
    )


# --------------------------------------------------------------------- counters


async def test_work_keeps_its_own_cooldown_and_never_counts_as_a_message(database):
    done = await earning_service.work(_ANN, _G1, _JOB)
    assert done.wait == 0 and not done.unavailable
    first = await _row()
    assert (first["messages"], first["last_xp"]) == (0, 0)
    assert first["xp"] == done.xp
    assert await xp_service.get_user_record(_G1, _ANN) is not None
    # A chat message straight after Work is not on cooldown.
    assert await _chat(10) is not None
    assert await _row() == {
        **first,
        "xp": done.xp + 10,
        "messages": 1,
        "last_xp": 1_000_000,
    }
    # Work is on its own cooldown, and a chat clock does not reset it.
    assert (await earning_service.work(_ANN, _G1, _JOB)).wait > 0


async def test_command_and_chat_share_one_cooldown(database):
    assert await _chat(10, source="command") is not None
    assert await _chat(10, now=1_000_030) is None
    assert await _chat(10, now=1_000_060) is not None
    assert await _chat(10, source="command", now=1_000_090) is None
    assert await _row() == {"xp": 20, "level": 0, "messages": 1, "last_xp": 1_000_060}


async def test_historical_totals_survive_work_and_gifts(database):
    await _seed(database, 5000, messages=321)
    await earning_service.work(_ANN, _G1, _JOB)
    await xp_service.award(_G1, _ANN, 7, source="admin:givexp")
    row = await _row()
    assert row["messages"] == 321 and row["last_xp"] == 0 and row["xp"] > 5007


async def test_guilds_and_users_are_isolated(database):
    await _chat(10)
    await _chat(20, guild=_G2)
    await _chat(30, user=_BEN)
    assert (await _row())["xp"] == 10
    assert (await _row(guild=_G2))["xp"] == 20
    assert (await _row(user=_BEN))["xp"] == 30


# ------------------------------------------------------------------ concurrency


async def test_simultaneous_first_ever_chat_awards_pay_once(database):
    results = await asyncio.gather(*(_chat(10) for _ in range(8)))
    assert sum(r is not None for r in results) == 1
    assert await _row() == {"xp": 10, "level": 0, "messages": 1, "last_xp": 1_000_000}


async def test_simultaneous_work_and_chat_both_land_and_level_once(database):
    await _seed(database, 90)
    results = await asyncio.gather(
        *(earning_service.work(_ANN, _G1, _JOB) for _ in range(5)),
        _chat(10),
    )
    paid = [r for r in results[:5] if not r.wait]
    assert len(paid) == 1
    assert (await _row())["xp"] == 90 + paid[0].xp + 10
    crossings = int(paid[0].leveled_up) + int(results[5].leveled_up)
    assert crossings == 1


async def test_multi_level_jump_reports_the_exact_boundary(database):
    result = await xp_service.award(_G1, _ANN, 1000, source="work:x")
    assert (result.previous_level, result.new_level) == (0, db.level_progress(1000)[0])
    assert result.new_level > 3


async def test_repairing_a_low_stored_level_is_not_a_new_crossing(database):
    await _seed(database, 5000, level=0)
    result = await xp_service.award(_G1, _ANN, 1, source="work:x")
    assert result.previous_level == result.new_level


@pytest.mark.parametrize("stat", [score_service.JOBS, score_service.XP])
async def test_failed_work_transaction_leaves_nothing_behind(database, stat):
    real = score_service.add

    async def boom(guild_id, user_id, which, *args, **kwargs):
        if which == stat:
            raise RuntimeError("boom")
        await real(guild_id, user_id, which, *args, **kwargs)

    with patch.object(score_service, "add", boom), pytest.raises(RuntimeError):
        await earning_service.work(_ANN, _G1, _JOB)
    assert (await _row())["xp"] == 0 and await db.get_coins(_ANN, _G1) == 0
    assert (await earning_service.work(_ANN, _G1, _JOB)).times == 1


# -------------------------------------------------------------- earned roles


def _interaction(guild):
    user = SimpleNamespace(id=_ANN, joined_at=_JOINED, mention="<@ann>")
    return SimpleNamespace(
        guild=guild, user=user, client=_client(guild), message=MagicMock()
    )


async def _press_work(interaction, **patches):
    view = SimpleNamespace(message=None, stop=lambda: None, _back_target=None)
    select = SimpleNamespace(
        values=[_JOB], _user_id=_ANN, _guild_id=_G1, _work_view=view
    )
    with (
        patch.object(work_panel, "safe_defer", AsyncMock(return_value=True)),
        patch.object(
            work_panel,
            "safe_edit",
            patches.get("edit") or AsyncMock(return_value=True),
        ),
        patch.object(
            work_panel,
            "safe_followup",
            patches.get("followup") or AsyncMock(return_value=None),
        ),
        patch.object(work_panel, "post_log_embed", AsyncMock()),
        patch.object(work_panel, "_WorkResultView", MagicMock()),
    ):
        await work_panel._JobSelect.callback(select, interaction)


async def test_work_crossing_grants_once_despite_lost_receipt_and_replay(database):
    await _seed(database, 95)
    await _tier(database, 11, 1)
    interaction = _interaction(_Guild({11: "tier1"}))
    with _record_apply() as apply:
        await _press_work(interaction, edit=AsyncMock(return_value=False))
        await _press_work(interaction)  # duplicate submit: cooldown
    assert _added(apply) == [11]


async def test_work_role_respects_xp_exemption(database):
    await _seed(database, 95)
    await _tier(database, 11, 1)
    guild = _Guild({11: "tier1", 99: "muted"}, held=(99,))
    exempt = SimpleNamespace(xp=frozenset({99}))
    with (
        _record_apply() as apply,
        patch(
            "services.role_exemption_service.get_exempt_role_ids",
            AsyncMock(return_value=exempt),
        ),
    ):
        await _press_work(_interaction(guild))
    apply.assert_not_awaited()


async def test_single_tier_mode_work_level_up_does_not_swap_tiers(database):
    """Work never removes a held tier in single mode; adding the new one is fine."""
    await _seed(database, 250)
    await _tier(database, 11, 1)
    await _tier(database, 12, 2)
    guild = _Guild({11: "tier1", 12: "tier2"}, held=(11,))
    with (
        _record_apply() as apply,
        patch(
            "services.role_exemption_service.xp_roles_stack",
            AsyncMock(return_value=False),
        ),
    ):
        await _press_work(_interaction(guild))
    assert (await _row())["level"] == 2
    for call in apply.await_args_list:
        for planned in call.args[1]:
            assert not planned.remove_role_ids
            assert not planned.remove_role_names


@pytest.mark.xfail(
    strict=True,
    reason="chat crossing is dropped when Work raises the level before its check",
)
async def test_chat_crossing_is_not_lost_when_work_levels_before_the_check(database):
    await _seed(database, 95)
    await _tier(database, 11, 1)  # nothing is configured for level 2
    guild = _Guild({11: "tier1"})
    with _record_apply() as apply:
        chat = await _chat(10)
        assert (chat.previous_level, chat.new_level) == (0, 1)
        # Lands while the chat level-up announcement is still being sent.
        await _seed_bump(database, 249)
        done = await earning_service.work(_ANN, _G1, _JOB)
        assert done.leveled_up and done.level == 2
        kwargs = {"client": _client(guild), "joined": _JOINED}
        await sync_level_roles(
            _G1,
            _ANN,
            guild,
            done.level,
            work=True,
            previous_level=done.previous_level,
            **kwargs,
        )
        await sync_level_roles(_G1, _ANN, guild, chat.new_level, **kwargs)
    assert _added(apply) == [11]


async def _seed_bump(database, xp):
    await database.execute(
        "UPDATE xp SET xp=$3, level=$4 WHERE user_id=$1 AND guild_id=$2",
        _ANN,
        _G1,
        xp,
        db.level_progress(xp)[0],
    )


@pytest.mark.xfail(
    strict=True,
    reason="a legacy threshold row without role_id is no longer granted live",
)
async def test_chat_crossing_still_grants_a_legacy_name_only_tier(database):
    await _tier(database, None, 1, name="Regular")
    guild = _Guild({11: "Regular"})
    await _seed(database, 100)
    with _record_apply() as apply:
        await sync_level_roles(
            _G1, _ANN, guild, 1, client=_client(guild), joined=_JOINED
        )
    assert _added(apply) == [11]


@pytest.mark.xfail(
    strict=True, reason="one legacy row blocks every tier in single-tier mode"
)
async def test_one_legacy_row_does_not_block_other_tiers_in_single_mode(database):
    await _tier(database, None, 1, name="Old")
    await _tier(database, 12, 2)
    guild = _Guild({11: "Old", 12: "tier2"})
    await _seed(database, 260)
    with (
        _record_apply() as apply,
        patch(
            "services.role_exemption_service.xp_roles_stack",
            AsyncMock(return_value=False),
        ),
    ):
        await sync_level_roles(
            _G1, _ANN, guild, 2, client=_client(guild), joined=_JOINED
        )
    assert _added(apply) == [12]


async def test_admin_gift_that_levels_up_runs_one_role_check(database):
    from cogs.xp_cog import XpCog

    await _tier(database, 11, 1)
    guild = _Guild({11: "tier1"})
    ctx = SimpleNamespace(guild=guild, author=SimpleNamespace(id=99), send=AsyncMock())
    with _record_apply() as apply:
        await XpCog.givexp.callback(
            SimpleNamespace(bot=_client(guild)),
            ctx,
            SimpleNamespace(id=_ANN, mention="<@ann>", joined_at=_JOINED),
            500,
        )
    assert (await _row())["level"] >= 1
    assert _added(apply) == [11]


async def test_modal_gift_runs_the_role_check_even_if_the_reply_fails(database):
    from views.xp import modals

    await _tier(database, 11, 1)
    guild = _Guild({11: "tier1"})
    modal = SimpleNamespace(
        member_input=SimpleNamespace(value="ann"),
        amount_input=SimpleNamespace(value="500"),
    )
    member = SimpleNamespace(id=_ANN, mention="<@ann>", joined_at=_JOINED)
    interaction = SimpleNamespace(
        guild=guild,
        guild_id=_G1,
        client=_client(guild),
        user=SimpleNamespace(id=_BEN),
        response=SimpleNamespace(
            send_message=AsyncMock(side_effect=RuntimeError("reply lost"))
        ),
    )
    with (
        _record_apply() as apply,
        patch.object(modals, "_parse_member", return_value=member),
        pytest.raises(RuntimeError),
    ):
        await modals._GiveXpModal.on_submit(modal, interaction)
    assert _added(apply) == [11]


async def test_staff_gift_hands_its_committed_crossing_to_the_role_check(database):
    from cogs import xp_cog

    await _tier(database, 11, 1)
    guild = _Guild({11: "tier1"})
    ctx = SimpleNamespace(guild=guild, author=SimpleNamespace(id=99), send=AsyncMock())
    with patch.object(xp_cog, "sync_level_roles", AsyncMock()) as check:
        await xp_cog.XpCog.givexp.callback(
            SimpleNamespace(bot=_client(guild)),
            ctx,
            SimpleNamespace(id=_ANN, mention="<@ann>", joined_at=_JOINED),
            500,
        )
    check.assert_awaited_once()
    assert check.await_args.kwargs["previous_level"] == 0
    assert check.await_args.args[3] == (await _row())["level"]
