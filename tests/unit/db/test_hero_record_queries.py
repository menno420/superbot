"""The hero record only reads, and only one member of one server."""

from __future__ import annotations

import re
from unittest.mock import AsyncMock

from utils.db import hero_record


async def test_both_queries_are_bound_to_the_member_and_the_server(monkeypatch):
    fetchall = AsyncMock(return_value=[])
    fetchone = AsyncMock(return_value={"duel_wins": 2})
    monkeypatch.setattr(hero_record.pool, "fetchall", fetchall)
    monkeypatch.setattr(hero_record.pool, "fetchone", fetchone)

    await hero_record.adventures(7, 42, hard_from=3)
    assert await hero_record.counts(7, 42, fish=["cod"], creatures=("Embit",)) == {
        "duel_wins": 2,
    }

    story_sql, story_args = fetchall.await_args.args
    count_sql, count_args = fetchone.await_args.args
    assert story_args == (7, 42, 3)
    assert count_args == (7, 42, ["cod"], ["Embit"])
    assert "a.guild_id=$1 AND p.user_id=$2" in story_sql
    # Every table of another game is narrowed to this server and this member.
    for part in re.split(r"\bFROM\b", count_sql)[1:]:
        assert re.search(r"guild_id=\$1\s+AND\s+(r\.)?user_id=\$2", part), part
    for sql in (story_sql, count_sql):
        assert not re.search(r"\b(INSERT|UPDATE|DELETE)\b", sql)
