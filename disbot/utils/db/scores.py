"""CRUD primitives for ``score_totals`` / ``score_days`` (migration 116) and
``winner_posts`` (117).

The write boundary is ``services/score_service.py``. Pure SQL, no business
logic: what a stat means and who may be shown is decided above this layer.
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from utils.db import pool

if TYPE_CHECKING:
    import asyncpg

# One statement, so a total can never move without its day (or the reverse).
_ADD_SQL = """
    WITH today AS (
        INSERT INTO score_days (guild_id, stat, day, detail, user_id, amount)
        VALUES ($1, $2, $6, $3, $4, $5)
        ON CONFLICT (guild_id, stat, day, detail, user_id) DO UPDATE
            SET amount = score_days.amount + EXCLUDED.amount
    )
    INSERT INTO score_totals (guild_id, stat, detail, user_id, amount)
    VALUES ($1, $2, $3, $4, $5)
    ON CONFLICT (guild_id, stat, detail, user_id) DO UPDATE
        SET amount = score_totals.amount + EXCLUDED.amount
"""


async def add(
    guild_id: int,
    user_id: int,
    stat: str,
    detail: str,
    amount: int,
    day: date,
    *,
    conn: asyncpg.Connection | None = None,
) -> None:
    """Add to a member's day and to their total."""
    await pool.execute(
        _ADD_SQL,
        (guild_id, stat, detail, user_id, amount, day),
        conn=conn,
    )


async def ranking(
    guild_id: int,
    stat: str,
    detail: str | None,
    since: date | None,
    until: date | None = None,
) -> list[tuple[int, int]]:
    """``[(user_id, amount)]``, highest first; ``None`` means all of them.

    ``until`` is the first day that no longer counts.
    """
    if since is None:
        rows = await pool.fetchall(
            """
            SELECT user_id, SUM(amount)::bigint AS amount FROM score_totals
             WHERE guild_id=$1 AND stat=$2 AND ($3::text IS NULL OR detail=$3)
             GROUP BY user_id ORDER BY amount DESC, user_id
            """,
            (guild_id, stat, detail),
        )
    else:
        rows = await pool.fetchall(
            """
            SELECT user_id, SUM(amount)::bigint AS amount FROM score_days
             WHERE guild_id=$1 AND stat=$2 AND ($3::text IS NULL OR detail=$3)
               AND day >= $4 AND ($5::date IS NULL OR day < $5)
             GROUP BY user_id ORDER BY amount DESC, user_id
            """,
            (guild_id, stat, detail, since, until),
        )
    return [(int(r["user_id"]), int(r["amount"])) for r in rows]


async def amounts(
    guild_id: int,
    stat: str,
    detail: str | None,
    user_ids: list[int],
    since: date,
    *,
    conn: asyncpg.Connection | None = None,
) -> dict[int, int]:
    """What these members scored from ``since`` on; nothing scored is left out."""
    rows = await pool.fetchall(
        """
        SELECT user_id, SUM(amount)::bigint AS amount FROM score_days
         WHERE guild_id=$1 AND stat=$2 AND ($3::text IS NULL OR detail=$3)
           AND user_id = ANY($4::bigint[]) AND day >= $5
         GROUP BY user_id
        """,
        (guild_id, stat, detail, user_ids, since),
        conn=conn,
    )
    return {int(r["user_id"]): int(r["amount"]) for r in rows}


async def details(guild_id: int, stat: str, limit: int) -> list[str]:
    """What this stat splits into here, the most scored first."""
    rows = await pool.fetchall(
        """
        SELECT detail FROM score_totals
         WHERE guild_id=$1 AND stat=$2 AND detail <> ''
         GROUP BY detail ORDER BY SUM(amount) DESC, detail LIMIT $3
        """,
        (guild_id, stat, limit),
    )
    return [str(r["detail"]) for r in rows]


async def hidden_members(guild_id: int, subsystems: list[str]) -> set[int]:
    """Members who pressed "Hide me" for any of these subsystems."""
    rows = await pool.fetchall(
        """
        SELECT DISTINCT user_id FROM user_visibility_overrides
         WHERE guild_id=$1 AND visibility='hidden' AND subsystem = ANY($2::text[])
        """,
        (guild_id, subsystems),
    )
    return {int(r["user_id"]) for r in rows}


async def delete_for_member(
    guild_id: int,
    user_id: int,
    stats: list[str],
    *,
    conn: asyncpg.Connection | None = None,
) -> None:
    """Drop these stats of one member, days and totals together."""
    await pool.execute(
        """
        WITH days AS (
            DELETE FROM score_days
             WHERE guild_id=$1 AND user_id=$2 AND stat = ANY($3::text[])
        )
        DELETE FROM score_totals
         WHERE guild_id=$1 AND user_id=$2 AND stat = ANY($3::text[])
        """,
        (guild_id, user_id, stats),
        conn=conn,
    )


async def delete_days_before(day: date) -> None:
    await pool.execute("DELETE FROM score_days WHERE day < $1", (day,))
    await pool.execute("DELETE FROM winner_posts WHERE week < $1", (day,))


async def posted_winners(week: date) -> set[int]:
    """The guilds whose winners of this week are taken."""
    rows = await pool.fetchall(
        "SELECT guild_id FROM winner_posts WHERE week=$1",
        (week,),
    )
    return {int(r["guild_id"]) for r in rows}


async def claim_winners(guild_id: int, week: date) -> bool:
    """Take a week; ``False`` when somebody else already has it."""
    row = await pool.fetchone(
        """
        INSERT INTO winner_posts (guild_id, week) VALUES ($1, $2)
        ON CONFLICT DO NOTHING RETURNING guild_id
        """,
        (guild_id, week),
    )
    return row is not None


async def delete_for_guild(guild_id: int) -> None:
    """Drop every score of a departed guild."""
    await pool.execute("DELETE FROM score_days WHERE guild_id=$1", (guild_id,))
    await pool.execute("DELETE FROM score_totals WHERE guild_id=$1", (guild_id,))
    await pool.execute("DELETE FROM winner_posts WHERE guild_id=$1", (guild_id,))
