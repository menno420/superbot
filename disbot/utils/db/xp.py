"""XP table CRUD + level math.

Atomic ``add_xp`` is the primary mutation primitive — wrap it through
``services.xp_service.award`` for new code so EVT_XP_AWARDED /
EVT_LEVEL_UP fire and audit attribution is recorded.  Direct callers
still exist (e.g. xp_cog.on_message) and the function remains supported
as the implementation hook.
"""

from __future__ import annotations

from contextlib import nullcontext

import asyncpg

from utils.db import pool


def xp_for_level(level: int) -> int:
    return 5 * (level**2) + 50 * level + 100


def level_progress(total_xp: int) -> tuple[int, int, int]:
    level = 0
    remaining = total_xp
    while True:
        needed = xp_for_level(level)
        if remaining < needed:
            return level, remaining, needed
        remaining -= needed
        level += 1


def total_xp_for_level(level: int) -> int:
    """Cumulative XP required to *reach* ``level`` — the inverse of
    :func:`level_progress`.

    ``level_progress(total_xp_for_level(L)) == (L, 0, xp_for_level(L))`` for
    every ``L >= 0``: this returns the exact XP total that places a member at
    the *start* of level ``L``.  The bot-to-bot migration seam
    (``services.xp_service.import_level``) uses it to turn a scraped/exported
    "reached level N" into a concrete XP value.
    """
    if level <= 0:
        return 0
    return sum(xp_for_level(k) for k in range(level))


async def get_xp(
    user_id: int,
    guild_id: int,
    *,
    conn: asyncpg.Connection | None = None,
    ensure: bool = False,
) -> dict:
    """Lock existing rows in a transaction. Use ensure for first-award checks."""
    if ensure and (conn is None or not conn.is_in_transaction()):
        msg = "Ensuring an XP row requires an active transaction"
        raise ValueError(msg)
    query = "SELECT * FROM xp WHERE user_id=$1 AND guild_id=$2"
    if conn is not None:
        query += " FOR UPDATE"
    row = await pool.fetchone(query, (user_id, guild_id), conn=conn)
    if ensure and row is None:
        # FOR UPDATE cannot lock a missing row. A concurrent first award may
        # have inserted it while we waited. Return its actual cooldown unchanged.
        row = await pool.fetchone(
            """INSERT INTO xp (user_id, guild_id) VALUES ($1, $2)
               ON CONFLICT (user_id, guild_id) DO UPDATE SET last_xp = xp.last_xp
               RETURNING *""",
            (user_id, guild_id),
            conn=conn,
        )
        if row is None:
            msg = "Could not lock the first XP row"
            raise RuntimeError(msg)
    return row or {
        "user_id": user_id,
        "guild_id": guild_id,
        "xp": 0,
        "level": 0,
        "messages": 0,
        "last_xp": 0,
        "coins": 0,
    }


async def get_levels(
    guild_id: int,
    user_ids: list[int],
    *,
    conn: asyncpg.Connection | None = None,
) -> dict[int, tuple[int, int]]:
    """``{user_id: (level, xp)}`` for these members; no row is left out."""
    rows = await pool.fetchall(
        "SELECT user_id, level, xp FROM xp WHERE guild_id=$1 AND user_id = ANY($2::bigint[])",
        (guild_id, user_ids),
        conn=conn,
    )
    return {int(r["user_id"]): (int(r["level"]), int(r["xp"])) for r in rows}


async def add_xp(
    user_id: int,
    guild_id: int,
    amount: int,
    now: int,
    *,
    conn: asyncpg.Connection | None = None,
    count_message: bool = True,
    update_cooldown: bool = True,
) -> tuple[int, int, bool]:
    """Atomic XP increment.

    Direct callers retain the legacy message defaults. The service supplies
    both flags explicitly so a reward cannot overwrite a concurrent chat clock.

    Keep the upsert's row lock until the level is stored. Otherwise another
    award can see the new total with the old level and announce it again.
    Reuse a caller's transaction for rewards bundled with other changes.
    """
    async with pool.transaction() if conn is None else nullcontext(conn) as tx:
        row = await tx.fetchrow(
            """INSERT INTO xp (user_id, guild_id, xp, level, messages, last_xp)
               VALUES ($1, $2, $3, 0, $5, $4)
               ON CONFLICT (user_id, guild_id) DO UPDATE SET
                   xp       = xp.xp + $3,
                   messages = xp.messages + EXCLUDED.messages,
                   last_xp  = CASE WHEN $6 THEN EXCLUDED.last_xp ELSE xp.last_xp END
               RETURNING xp, level""",
            user_id,
            guild_id,
            amount,
            now if update_cooldown else 0,
            int(count_message),
            update_cooldown,
        )
        new_xp = row["xp"]
        old_level = row["level"]
        new_level, _, _ = level_progress(new_xp)
        leveled_up = new_level > old_level
        if leveled_up:
            await pool.execute(
                "UPDATE xp SET level=$3 WHERE user_id=$1 AND guild_id=$2 AND level < $3",
                (user_id, guild_id, new_level),
                conn=tx,
            )
        return new_xp, new_level, leveled_up


async def set_imported_xp(
    user_id: int,
    guild_id: int,
    xp: int,
    level: int,
    now: int,
) -> tuple[int, int, bool]:
    """Raise-only absolute XP set for bot-to-bot migration.

    Upserts an absolute ``(xp, level)`` pair but **never lowers** an existing
    row: the merge keeps whichever total XP is larger, and the stored level
    follows that same total (so xp/level stay consistent).  Returns
    ``(final_xp, final_level, raised)`` where ``raised`` is True when the
    import increased the member's XP.

    Unlike :func:`add_xp` this does **not** touch ``messages`` (an imported
    member has not messaged in this guild) or ``last_xp``/``coins`` on an
    existing row, and it is idempotent — re-running the same import is a
    no-op.  Routed exclusively through ``services.xp_service.import_level``
    (INV-G); the whole operation is a single atomic statement so it is safe
    to fan a batch import across it.
    """
    row = await pool.get().fetchrow(
        """WITH prev AS (
               SELECT xp AS old_xp FROM xp WHERE user_id=$1 AND guild_id=$2
           )
           INSERT INTO xp (user_id, guild_id, xp, level, messages, last_xp)
           VALUES ($1, $2, $3, $4, 0, $5)
           ON CONFLICT (user_id, guild_id) DO UPDATE SET
               xp    = GREATEST(xp.xp, EXCLUDED.xp),
               level = CASE WHEN EXCLUDED.xp > xp.xp
                            THEN EXCLUDED.level ELSE xp.level END
           RETURNING xp AS new_xp, level AS new_level,
                     COALESCE((SELECT old_xp FROM prev), -1) AS old_xp""",
        user_id,
        guild_id,
        xp,
        level,
        now,
    )
    new_xp = int(row["new_xp"])
    new_level = int(row["new_level"])
    old_xp = int(row["old_xp"])
    return new_xp, new_level, new_xp > old_xp


async def clear_xp(
    user_id: int, guild_id: int, *, conn: asyncpg.Connection | None = None
) -> None:
    """Set a user's XP, level and messages to zero; the row also holds their coins.

    Wrap through ``services.xp_service.reset`` for new code so
    EVT_XP_RESET fires.
    """
    # A first award must also wait for a reset to finish clearing the scores.
    # A zero row is treated as no progress and existing coins stay untouched.
    await pool.execute(
        "INSERT INTO xp (user_id, guild_id) VALUES ($1, $2) "
        "ON CONFLICT (user_id, guild_id) DO UPDATE SET "
        "xp=0, level=0, messages=0, last_xp=0",
        (user_id, guild_id),
        conn=conn,
    )


async def get_guild_xp_totals(guild_id: int) -> tuple[int, int]:
    """Return ``(total_xp, total_coins)`` summed over the guild's xp rows."""
    row = await pool.fetchone(
        "SELECT COALESCE(SUM(xp), 0) AS total_xp, "
        "COALESCE(SUM(coins), 0) AS total_coins "
        "FROM xp WHERE guild_id=$1",
        (guild_id,),
    )
    if row is None:
        return 0, 0
    return int(row["total_xp"]), int(row["total_coins"])


async def lock_xp_tiers(conn: asyncpg.Connection, guild_id: int) -> list:
    """Serialize with threshold creation and pin every enabled XP rule.

    Share the writer's guild key to cover inserts. Row locks also cover
    clear/delete paths. Never translate a legacy role name into an ID.
    """
    await conn.execute(
        "SELECT pg_advisory_xact_lock_shared(hashtextextended('role_thresholds', $1))",
        guild_id,
    )
    return await conn.fetch(
        """SELECT role_id, level_required FROM role_thresholds
           WHERE guild_id=$1 AND xp_auto_assign AND level_required IS NOT NULL
           ORDER BY role_id, level_required FOR SHARE""",
        guild_id,
    )
