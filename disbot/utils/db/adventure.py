"""CRUD primitives for ``adventures``, ``adventure_players`` and
``adventure_turns`` (migration 122).

The write boundary is ``services/adventure_service.py``. Pure SQL, no rules.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from utils.db import pool

if TYPE_CHECKING:
    import asyncpg

_OPEN = "('lobby', 'active', 'paused')"


async def insert(
    *,
    guild_id: int,
    channel_id: int,
    mode_channel_id: int | None = None,
    host_id: int,
    story: str,
    level: int,
    pace: str,
    deadline: datetime,
    conn: asyncpg.Connection,
) -> int:
    row = await pool.fetchone(
        """
        INSERT INTO adventures
            (guild_id, channel_id, host_id, story, level, pace, deadline,
             mode_channel_id)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8) RETURNING id
        """,
        (
            guild_id,
            channel_id,
            host_id,
            story,
            level,
            pace,
            deadline,
            mode_channel_id,
        ),
        conn=conn,
    )
    if row is None:  # INSERT … RETURNING always yields a row
        raise RuntimeError("adventure insert returned no row")
    return int(row["id"])


async def without_mode_channel() -> list[int]:
    """Where adventures were started that are from before migration 145."""
    rows = await pool.fetchall(
        "SELECT DISTINCT channel_id FROM adventures WHERE mode_channel_id IS NULL"
    )
    return [int(row["channel_id"]) for row in rows]


async def set_mode_channel(channel_id: int, mode_channel_id: int) -> None:
    await pool.execute(
        "UPDATE adventures SET mode_channel_id=$2 "
        "WHERE channel_id=$1 AND mode_channel_id IS NULL",
        (channel_id, mode_channel_id),
    )


async def lock_guild(guild_id: int, *, conn: asyncpg.Connection) -> None:
    """One at a time per server, so two presses cannot both pass a limit."""
    await pool.execute(
        "SELECT pg_advisory_xact_lock(hashtext('adventure'), hashtext($1))",
        (str(guild_id),),
        conn=conn,
    )


async def get(
    adventure_id: int,
    *,
    lock: bool = False,
    conn: asyncpg.Connection | None = None,
) -> dict[str, Any] | None:
    return await pool.fetchone(
        "SELECT * FROM adventures WHERE id=$1" + (" FOR UPDATE" if lock else ""),
        (adventure_id,),
        conn=conn,
    )


async def players(
    adventure_id: int,
    *,
    conn: asyncpg.Connection | None = None,
) -> list[dict[str, Any]]:
    return await pool.fetchall(
        """
        SELECT user_id, hero, is_gone FROM adventure_players
         WHERE adventure_id=$1 ORDER BY joined_at, user_id
        """,
        (adventure_id,),
        conn=conn,
    )


async def save(
    adventure_id: int,
    *,
    status: str,
    state: dict[str, Any] | None,
    ending: str | None,
    note: str,
    deadline: datetime | None,
    conn: asyncpg.Connection,
) -> int:
    """Store a change and return its revision."""
    row = await pool.fetchone(
        """
        UPDATE adventures
           SET status=$2, state=$3, ending=$4, note=$5, deadline=$6,
               revision=revision + 1, updated_at=NOW()
         WHERE id=$1 RETURNING revision
        """,
        (adventure_id, status, state, ending, note, deadline),
        conn=conn,
    )
    return int(row["revision"]) if row else 0


async def keep_state(
    adventure_id: int,
    state: dict[str, Any],
    *,
    conn: asyncpg.Connection,
) -> None:
    """Store a change that nothing on show depends on: no new revision."""
    await pool.execute(
        "UPDATE adventures SET state=$2 WHERE id=$1",
        (adventure_id, state),
        conn=conn,
    )


async def add_turn(
    adventure_id: int,
    turn: int,
    scene: str,
    choices: dict[str, str],
    events: list[dict[str, Any]],
    *,
    conn: asyncpg.Connection,
) -> None:
    await pool.execute(
        """
        INSERT INTO adventure_turns (adventure_id, turn, scene, choices, events)
        VALUES ($1, $2, $3, $4, $5)
        """,
        (adventure_id, turn, scene, choices, events),
        conn=conn,
    )


async def put_player(
    adventure_id: int,
    user_id: int,
    hero: str,
    *,
    conn: asyncpg.Connection,
) -> None:
    await pool.execute(
        """
        INSERT INTO adventure_players (adventure_id, user_id, hero)
        VALUES ($1, $2, $3)
        ON CONFLICT (adventure_id, user_id) DO UPDATE SET hero = EXCLUDED.hero
        """,
        (adventure_id, user_id, hero),
        conn=conn,
    )


async def remove_player(
    adventure_id: int,
    user_id: int,
    *,
    conn: asyncpg.Connection,
) -> None:
    await pool.execute(
        "DELETE FROM adventure_players WHERE adventure_id=$1 AND user_id=$2",
        (adventure_id, user_id),
        conn=conn,
    )


async def mark_gone(
    adventure_id: int,
    user_id: int,
    *,
    conn: asyncpg.Connection,
) -> None:
    await pool.execute(
        """
        UPDATE adventure_players SET is_gone=TRUE
         WHERE adventure_id=$1 AND user_id=$2
        """,
        (adventure_id, user_id),
        conn=conn,
    )


async def set_lobby_message(adventure_id: int, message_id: int) -> None:
    await pool.execute(
        "UPDATE adventures SET lobby_id=$2 WHERE id=$1",
        (adventure_id, message_id),
    )


async def set_thread(adventure_id: int, thread_id: int) -> None:
    await pool.execute(
        "UPDATE adventures SET thread_id=$2 WHERE id=$1",
        (adventure_id, thread_id),
    )


async def mark_shown(
    adventure_id: int,
    revision: int,
    message_id: int | None,
    scene: str | None,
) -> None:
    """What is on the message now; an older painting never overwrites a newer."""
    await pool.execute(
        """
        UPDATE adventures SET shown=$2, message_id=$3, shown_scene=$4
         WHERE id=$1 AND shown <= $2
        """,
        (adventure_id, revision, message_id, scene),
    )


async def needs_attention(now: datetime, stale: datetime) -> list[dict[str, Any]]:
    """Whose time is up, and whose message is behind since ``stale``."""
    return await pool.fetchall(
        f"""
        SELECT id, guild_id, (deadline IS NOT NULL AND deadline <= $1) AS is_due
          FROM adventures
         WHERE (status IN {_OPEN} AND deadline <= $1)
            OR (shown < revision AND updated_at <= $2
                AND updated_at > $2 - INTERVAL '1 day')
         ORDER BY id LIMIT 100
        """,  # noqa: S608 — a constant, no input
        (now, stale),
    )


async def count_open(guild_id: int, *, conn: asyncpg.Connection) -> int:
    row = await pool.fetchone(
        f"SELECT COUNT(*) AS n FROM adventures WHERE guild_id=$1 AND status IN {_OPEN}",  # noqa: S608
        (guild_id,),
        conn=conn,
    )
    return int(row["n"]) if row else 0


async def open_for_member(
    guild_id: int,
    user_id: int,
    *,
    conn: asyncpg.Connection | None = None,
) -> list[dict[str, Any]]:
    """The adventures this member is in, or gathers players for."""
    return await pool.fetchall(
        f"""
        SELECT a.* FROM adventures a
         WHERE a.guild_id=$1 AND a.status IN {_OPEN}
           AND (EXISTS (SELECT 1 FROM adventure_players p
                         WHERE p.adventure_id=a.id AND p.user_id=$2
                           AND NOT p.is_gone)
                OR (a.status='lobby' AND a.host_id=$2))
         ORDER BY a.id
        """,  # noqa: S608
        (guild_id, user_id),
        conn=conn,
    )


async def open_lobbies(guild_id: int) -> list[dict[str, Any]]:
    """The invitations still gathering players, newest first."""
    return await pool.fetchall(
        """
        SELECT * FROM adventures
         WHERE guild_id=$1 AND status='lobby' AND lobby_id IS NOT NULL
         ORDER BY id DESC
         LIMIT 10
        """,
        (guild_id,),
    )


async def endings(guild_id: int, user_id: int) -> list[dict[str, Any]]:
    """The endings a member reached, and how often."""
    return await pool.fetchall(
        """
        SELECT a.story, a.ending, COUNT(*) AS times
          FROM adventures a JOIN adventure_players p ON p.adventure_id=a.id
         WHERE a.guild_id=$1 AND p.user_id=$2 AND NOT p.is_gone
           AND a.status='finished'
         GROUP BY a.story, a.ending
        """,
        (guild_id, user_id),
    )


async def turns(adventure_id: int) -> list[dict[str, Any]]:
    """Everything that happened, oldest first."""
    return await pool.fetchall(
        """
        SELECT turn, scene, choices, events, told, told_mode FROM adventure_turns
         WHERE adventure_id=$1 ORDER BY turn
        """,
        (adventure_id,),
    )


async def told(adventure_id: int, turn: int) -> tuple[str, str | None]:
    """The AI's words for a turn, or nothing."""
    row = await pool.fetchone(
        "SELECT told, told_mode FROM adventure_turns WHERE adventure_id=$1 AND turn=$2",
        (adventure_id, turn),
    )
    return (row["told"] or "", row["told_mode"]) if row else ("", None)


async def set_told(adventure_id: int, turn: int, text: str, mode: str) -> None:
    await pool.execute(
        "UPDATE adventure_turns SET told=$3, told_mode=$4 WHERE adventure_id=$1 AND turn=$2",
        (adventure_id, turn, text, mode),
    )


async def count_ai_call(
    adventure_id: int,
    most: int,
    *,
    conn: asyncpg.Connection,
) -> bool:
    """Count an AI call for this adventure; ``False`` when it had them all."""
    row = await pool.fetchone(
        """
        UPDATE adventures SET ai_calls=ai_calls + 1
         WHERE id=$1 AND ai_calls < $2 RETURNING ai_calls
        """,
        (adventure_id, most),
        conn=conn,
    )
    return row is not None


async def count_ai_call_today(
    guild_id: int,
    most: int,
    *,
    conn: asyncpg.Connection,
) -> bool:
    """The same for this server today (UTC)."""
    row = await pool.fetchone(
        """
        INSERT INTO adventure_ai_usage AS used (guild_id, day, calls)
        VALUES ($1, (NOW() AT TIME ZONE 'UTC')::date, 1)
        ON CONFLICT (guild_id, day) DO UPDATE SET calls=used.calls + 1
         WHERE used.calls < $2
        RETURNING calls
        """,
        (guild_id, most),
        conn=conn,
    )
    return row is not None


async def delete_for_guild(guild_id: int) -> int:
    """Drop every adventure of a departed guild (players and turns cascade)."""
    await pool.execute("DELETE FROM adventure_ai_usage WHERE guild_id=$1", (guild_id,))
    rows = await pool.fetchall(
        "DELETE FROM adventures WHERE guild_id=$1 RETURNING id",
        (guild_id,),
    )
    return len(rows)
