"""Phase 9g / Track 6 PR 15 — automation DB primitives tests.

Mocks the asyncpg pool and asserts each primitive issues the
expected SQL with the expected parameters. JSONB serialisation
is verified by checking the encoded argument.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from utils.db import automation as db


@pytest.fixture
def _mock_pool():
    pool_mock = MagicMock()
    pool_mock.execute = AsyncMock()
    pool_mock.fetchrow = AsyncMock()
    pool_mock.fetch = AsyncMock()
    pool_mock.fetchval = AsyncMock()
    with patch.object(db, "pool") as pool_module:
        pool_module.get = MagicMock(return_value=pool_mock)
        pool_module.transaction.return_value.__aenter__ = AsyncMock(
            return_value=pool_mock,
        )
        pool_module.transaction.return_value.__aexit__ = AsyncMock(return_value=False)
        yield pool_mock


# ---------------------------------------------------------------------------
# Rules — read
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_rule_returns_decoded_jsonb(_mock_pool):
    _mock_pool.fetchrow.return_value = {
        "id": 1,
        "guild_id": 10,
        "name": "daily-readiness",
        "enabled": True,
        "trigger_kind": "scheduled_time",
        "trigger_config": '{"quiet_hours": [0, 6]}',
        "action_kind": "post_readiness_summary",
        "action_config": '{"channel_id": 555}',
        "schedule": "0 9 * * *",
        "timezone": "UTC",
        "last_run_at": None,
        "next_run_at": None,
        "failure_count": 0,
        "last_error": None,
        "created_by": 99,
        "created_at": None,
        "updated_at": None,
    }
    row = await db.get_rule(1)
    assert row is not None
    assert row["trigger_config"] == {"quiet_hours": [0, 6]}
    assert row["action_config"] == {"channel_id": 555}


@pytest.mark.asyncio
async def test_get_rule_returns_none_when_no_row(_mock_pool):
    _mock_pool.fetchrow.return_value = None
    assert await db.get_rule(1) is None


@pytest.mark.asyncio
async def test_get_rule_handles_dict_jsonb_from_codec(_mock_pool):
    """asyncpg's JSONB codec, when installed, returns dicts directly.
    The read primitive must accept both forms."""
    _mock_pool.fetchrow.return_value = {
        "id": 1,
        "guild_id": 10,
        "name": "x",
        "enabled": False,
        "trigger_kind": "manual",
        "trigger_config": {"already": "a dict"},
        "action_kind": "notify_owner",
        "action_config": {"template": "hi"},
        "schedule": None,
        "timezone": "UTC",
        "last_run_at": None,
        "next_run_at": None,
        "failure_count": 0,
        "last_error": None,
        "created_by": None,
        "created_at": None,
        "updated_at": None,
    }
    row = await db.get_rule(1)
    assert row["trigger_config"] == {"already": "a dict"}


@pytest.mark.asyncio
async def test_list_rules_for_guild_decodes_all_rows(_mock_pool):
    _mock_pool.fetch.return_value = [
        {
            "id": 1,
            "guild_id": 10,
            "name": "a",
            "enabled": True,
            "trigger_kind": "manual",
            "trigger_config": '{}',
            "action_kind": "notify_owner",
            "action_config": '{"template": "hi"}',
            "schedule": None,
            "timezone": "UTC",
            "last_run_at": None,
            "next_run_at": None,
            "failure_count": 0,
            "last_error": None,
            "created_by": None,
            "created_at": None,
            "updated_at": None,
        },
    ]
    rows = await db.list_rules_for_guild(10)
    assert len(rows) == 1
    assert rows[0]["action_config"]["template"] == "hi"


# ---------------------------------------------------------------------------
# Rules — write
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_insert_rule_issues_jsonb_encoded_args(_mock_pool):
    _mock_pool.fetchrow.return_value = {"id": 7}
    new_id = await db.insert_rule(
        guild_id=10,
        name="welcome",
        trigger_kind="member_join",
        action_kind="send_message",
        trigger_config={},
        action_config={"channel_id": 1, "template": "hi"},
        created_by=99,
    )
    assert new_id == 7
    sql, *args = _mock_pool.fetchrow.await_args.args
    assert "INSERT INTO automation_rules" in sql
    assert args[0] == 10  # guild_id
    assert args[1] == "welcome"
    assert args[2] == "member_join"
    # trigger_config encoded as JSON string
    assert json.loads(args[3]) == {}
    assert args[4] == "send_message"
    assert json.loads(args[5])["channel_id"] == 1


@pytest.mark.asyncio
async def test_insert_rule_raises_when_returning_empty(_mock_pool):
    _mock_pool.fetchrow.return_value = None
    with pytest.raises(RuntimeError):
        await db.insert_rule(
            guild_id=10,
            name="x",
            trigger_kind="manual",
            action_kind="notify_owner",
        )


@pytest.mark.asyncio
async def test_set_enabled_on_plans_the_next_moment(_mock_pool):
    when = datetime(2026, 12, 28, 7, tzinfo=timezone.utc)
    await db.set_enabled(7, 10, True, next_run_at=when)
    sql, *args = _mock_pool.execute.await_args.args
    assert "UPDATE automation_rules" in sql
    assert args[:4] == [7, 10, True, when]


@pytest.mark.asyncio
async def test_set_enabled_off_leaves_no_moment_and_drops_what_was_claimed(_mock_pool):
    when = datetime(2026, 12, 28, 7, tzinfo=timezone.utc)
    await db.set_enabled(7, 10, False, next_run_at=when)
    rule, runs = _mock_pool.execute.await_args_list
    assert rule.args[1:5] == (7, 10, False, None)
    assert "'skipped'" in runs.args[0]


@pytest.mark.asyncio
async def test_record_failure_counts_and_switches_off_at_the_limit(_mock_pool):
    seen = datetime(2026, 12, 28, 7, tzinfo=timezone.utc)
    more = {"seen": seen, "limit": 3, "reason": "failed"}
    _mock_pool.fetchval.return_value = 2
    assert await db.record_failure(7, 10, "x" * 2000, **more) == (2, False)
    sql, *args = _mock_pool.fetchval.await_args.args
    assert "failure_count + 1" in sql
    # Stored error is truncated to 1024 chars.
    assert args == [7, 10, "x" * 1024, seen]
    _mock_pool.execute.assert_not_awaited()

    _mock_pool.fetchval.return_value = 3
    assert await db.record_failure(7, 10, "boom", **more) == (3, True)
    assert _mock_pool.execute.await_args_list[0].args[3] is False

    _mock_pool.fetchval.return_value = None  # changed since it was read
    assert await db.record_failure(7, 10, "boom", **more) == (0, False)


@pytest.mark.asyncio
async def test_the_clocks_own_notes_do_not_count_as_a_change(_mock_pool):
    """``updated_at`` means "a person changed it"; begin_sending relies on that."""
    await db.reset_failure_count(7, 10)
    sql, *args = _mock_pool.execute.await_args.args
    assert "failure_count = 0" in sql
    assert "updated_at" not in sql
    assert args == [7, 10]


@pytest.mark.asyncio
async def test_delete_rule_executes_delete(_mock_pool):
    await db.delete_rule(7, 10)
    sql, *args = _mock_pool.execute.await_args.args
    assert "DELETE FROM automation_rules" in sql
    assert args == [7, 10]


@pytest.mark.asyncio
async def test_delete_rules_for_guild_returns_parsed_count(_mock_pool):
    _mock_pool.execute.return_value = "DELETE 5"
    count = await db.delete_rules_for_guild(10)
    assert count == 5


# ---------------------------------------------------------------------------
# Runs — append-only
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_database_error_while_claiming_goes_up(_mock_pool):
    """It does not mean that another bot has it."""
    _mock_pool.fetchval.side_effect = RuntimeError("line lost")
    now = datetime(2026, 12, 28, 7, tzinfo=timezone.utc)
    with pytest.raises(RuntimeError):
        await db.claim_slot(
            1, 10, expected=now, status="queued", next_run_at=None, now=now
        )


@pytest.mark.asyncio
async def test_finish_run_rejects_unknown_status(_mock_pool):
    with pytest.raises(ValueError, match="garbage"):
        await db.finish_run(42, 10, was=("running",), status="garbage")
    _mock_pool.fetchval.assert_not_awaited()


@pytest.mark.asyncio
async def test_finish_run_writes_jsonb_summary(_mock_pool):
    _mock_pool.fetchval.return_value = 42
    assert await db.finish_run(
        42, 10, was=("running",), status="success", result_summary={"sent": 1}
    )
    _sql, *args = _mock_pool.fetchval.await_args.args
    assert args[:3] == [42, 10, "success"]
    assert json.loads(args[4])["sent"] == 1
    assert args[6] == ["running"]


@pytest.mark.asyncio
async def test_list_runs_for_rule_decodes_summary(_mock_pool):
    _mock_pool.fetch.return_value = [
        {
            "id": 1,
            "rule_id": 1,
            "guild_id": 10,
            "status": "success",
            "dry_run": False,
            "idempotency_key": "k",
            "started_at": None,
            "finished_at": None,
            "result_summary": '{"sent": 1}',
            "error": None,
        },
    ]
    rows = await db.list_runs_for_rule(1, limit=10)
    assert rows[0]["result_summary"] == {"sent": 1}


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------


def test_known_run_statuses():
    assert db.KNOWN_RUN_STATUSES == frozenset(
        {"queued", "running", "success", "failure", "skipped", "missed", "unknown"},
    )


def test_parse_delete_count_handles_empty_results():
    assert db._parse_delete_count(None) == 0
    assert db._parse_delete_count("") == 0
    assert db._parse_delete_count("garbage") == 0
    assert db._parse_delete_count("DELETE 0") == 0
    assert db._parse_delete_count("DELETE 7") == 7
