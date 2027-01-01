"""Role-menu CRUD (reaction-roles overhaul, PR 1 data layer).

The data layer for modern button/dropdown role menus (migration 078). A
``role_menus`` row is one bot-posted message; ``role_menu_options`` rows pair a
role with an optional emoji/label. The PR 2 builder + ``RoleMenuView`` consume
these primitives; the audited write seam (``services.reaction_role_service``)
wraps the *mutating* helpers so menu edits emit ``audit.action_recorded``.

Co-located with the rest of the role DB layer (``utils/db/roles.py`` owns the
legacy ``reaction_roles`` table); kept in its own module because the menu model
is self-contained and its consumer is the new ``views/roles`` menu surface.
"""

from __future__ import annotations

from collections.abc import Sequence
from contextlib import nullcontext
from typing import TYPE_CHECKING

from utils.db import pool

if TYPE_CHECKING:
    import asyncpg

# ---------------------------------------------------------------------------
# Menus
# ---------------------------------------------------------------------------


async def create_menu(
    guild_id: int,
    channel_id: int,
    *,
    title: str,
    description: str | None,
    style: str = "dropdown",
    mode: str = "normal",
    max_roles: int = 0,
    theme: str = "default",
    card_template: str | None = None,
    card_text: str | None = None,
    hide_title: bool = False,
    hide_banner_title: bool = False,
    show_counts: bool = False,
    conn: asyncpg.Connection | None = None,
) -> int:
    """Insert a new (unposted) menu; return its generated ``menu_id``.

    ``message_id`` is left NULL until the menu message is posted — the caller
    sends the message, then calls :func:`set_menu_message`. ``card_template`` /
    ``card_text`` (migration 089) are NULL unless the menu carries a banner card.
    ``show_counts`` (migration 103) toggles the member-facing live sign-up counter.
    """
    row = await pool.fetchone(
        """INSERT INTO role_menus
               (guild_id, channel_id, title, description, style, mode, max_roles,
                theme, card_template, card_text, show_counts, hide_title, hide_banner_title)
           VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13)
           RETURNING menu_id""",
        (
            guild_id,
            channel_id,
            title,
            description,
            style,
            mode,
            max_roles,
            theme,
            card_template,
            card_text,
            show_counts,
            hide_title,
            hide_banner_title,
        ),
        conn=conn,
    )
    if row is None:  # pragma: no cover — RETURNING always yields a row on INSERT
        raise RuntimeError("create_menu: INSERT ... RETURNING produced no row")
    return int(row["menu_id"])


class StaleMenuLocationError(RuntimeError):
    """The menu disappeared or no longer has the location seen before sending."""


async def set_menu_message(
    menu_id: int,
    message_id: int,
    *,
    guild_id: int,
    expected_channel_id: int,
) -> None:
    """Link the first message only while the menu remains unposted in this channel."""
    await set_menu_location(
        menu_id,
        expected_channel_id,
        message_id,
        guild_id=guild_id,
        expected_channel_id=expected_channel_id,
        expected_message_id=None,
    )


async def clear_deleted_menu_posts(
    guild_id: int, channel_id: int, message_ids: Sequence[int]
) -> int:
    """Detach only matching posts. A delayed delete cannot detach a newer repost."""
    rows = await pool.fetchall(
        """UPDATE role_menus SET message_id=NULL
            WHERE guild_id=$1 AND channel_id=$2 AND message_id=ANY($3::bigint[])
            RETURNING menu_id""",
        (guild_id, channel_id, list(message_ids)),
    )
    return len(rows)


async def set_menu_location(
    menu_id: int,
    channel_id: int,
    message_id: int,
    *,
    guild_id: int,
    expected_channel_id: int,
    expected_message_id: int | None,
) -> None:
    """Move a link only from the exact location captured before the Discord send.

    A concurrently deleted or moved menu must never authorize old-post cleanup.
    This guards settlement only. It cannot prevent duplicate Discord sends.
    """
    linked = await pool.fetchone(
        """UPDATE role_menus SET channel_id=$1, message_id=$2
           WHERE guild_id=$3 AND menu_id=$4 AND channel_id=$5
             AND message_id IS NOT DISTINCT FROM $6
           RETURNING menu_id""",
        (
            channel_id,
            message_id,
            guild_id,
            menu_id,
            expected_channel_id,
            expected_message_id,
        ),
    )
    if linked is None:
        raise StaleMenuLocationError("Role menu missing or post location changed")


async def update_menu(
    menu_id: int,
    *,
    title: str,
    description: str | None,
    style: str,
    mode: str,
    max_roles: int,
    theme: str,
    card_template: str | None = None,
    card_text: str | None = None,
    hide_title: bool = False,
    hide_banner_title: bool = False,
    show_counts: bool = False,
    conn: asyncpg.Connection | None = None,
) -> None:
    """Edit a menu's presentation/behaviour fields in place (plan §4.6a).

    The caller re-renders and edits the existing message afterward, so the
    posted menu and the row stay in step without a repost. ``card_template`` /
    ``card_text`` are overwritten too (``None`` clears the banner card).
    ``show_counts`` toggles the live sign-up counter (migration 103).
    """
    await pool.execute(
        """UPDATE role_menus
              SET title=$2, description=$3, style=$4, mode=$5, max_roles=$6, theme=$7,
                  card_template=$8, card_text=$9, show_counts=$10, hide_title=$11, hide_banner_title=$12
            WHERE menu_id=$1""",
        (
            menu_id,
            title,
            description,
            style,
            mode,
            max_roles,
            theme,
            card_template,
            card_text,
            show_counts,
            hide_title,
            hide_banner_title,
        ),
        conn=conn,
    )


async def get_menu(menu_id: int) -> dict | None:
    """Return a single menu row, or ``None`` if it no longer exists."""
    return await pool.fetchone(
        "SELECT * FROM role_menus WHERE menu_id=$1",
        (menu_id,),
    )


async def get_selection(menu_id: int) -> dict | None:
    """One statement so a concurrent edit cannot mix modes and role lists."""
    return await pool.fetchone(
        """SELECT m.guild_id, m.channel_id, m.message_id, m.style, m.mode, m.max_roles, m.theme,
                  m.title, m.description, m.card_text, m.hide_title, m.hide_banner_title,
                  ARRAY(SELECT o.role_id FROM role_menu_options o
                         WHERE o.menu_id=m.menu_id ORDER BY o.position, o.role_id) AS role_ids
             FROM role_menus m WHERE m.menu_id=$1""",
        (menu_id,),
    )


async def get_menu_by_message(guild_id: int, message_id: int) -> dict | None:
    """Resolve the menu bound to a posted message (the listener/edit path)."""
    return await pool.fetchone(
        "SELECT * FROM role_menus WHERE guild_id=$1 AND message_id=$2",
        (guild_id, message_id),
    )


async def shared_choice_ids(guild_id: int) -> set[int]:
    """Legacy safety fence, not proof of any member's source of access.

    Count each published menu and each emoji independently. A linked
    threshold can represent earned access even if automatic grants stopped.
    Never match a name or count an unpublished draft as a second choice.
    """
    rows = await pool.fetchall(
        """WITH choices AS (
               SELECT o.role_id FROM role_menu_options o
               JOIN role_menus m ON m.menu_id=o.menu_id
               WHERE m.guild_id=$1 AND m.message_id IS NOT NULL
               UNION ALL
               SELECT role_id FROM reaction_roles WHERE guild_id=$1
           )
           SELECT role_id FROM choices GROUP BY role_id HAVING COUNT(*) > 1
           UNION
           SELECT role_id FROM role_thresholds WHERE guild_id=$1 AND role_id IS NOT NULL""",
        (guild_id,),
    )
    return {int(row["role_id"]) for row in rows}


async def posted_role_ids(guild_id: int) -> set[int]:
    """Roles linked to a published menu in this guild, including uncounted menus."""
    rows = await pool.fetchall(
        """SELECT DISTINCT o.role_id FROM role_menu_options o
           JOIN role_menus m ON m.menu_id=o.menu_id
           WHERE m.guild_id=$1 AND m.message_id IS NOT NULL""",
        (guild_id,),
    )
    return {int(row["role_id"]) for row in rows}


async def list_counted_posts(
    guild_id: int, role_ids: Sequence[int] | None, labels: Sequence[int] = ()
) -> list[dict]:
    """Membership affects counters. Renames and reconnects also repair controls."""
    return await pool.fetchall(
        """SELECT m.menu_id, m.channel_id, m.message_id FROM role_menus m
            WHERE m.guild_id=$1 AND m.message_id IS NOT NULL
              AND ($2::bigint[] IS NULL OR EXISTS (
                  SELECT 1 FROM role_menu_options o WHERE o.menu_id=m.menu_id
                    AND ((m.show_counts AND o.role_id=ANY($2::bigint[]))
                         OR o.role_id=ANY($3::bigint[]))))
            ORDER BY m.menu_id""",
        (guild_id, list(role_ids) if role_ids is not None else None, list(labels)),
    )


async def list_menus(guild_id: int) -> list[dict]:
    """All menus configured in a guild (newest first)."""
    return await pool.fetchall(
        "SELECT * FROM role_menus WHERE guild_id=$1 ORDER BY menu_id DESC",
        (guild_id,),
    )


async def delete_menu(
    menu_id: int,
    *,
    guild_id: int | None = None,
    unpublished_channel_id: int | None = None,
) -> None:
    """Delete explicitly, or clean up a failed send only if still unlinked."""
    if guild_id is None and unpublished_channel_id is None:
        await pool.execute("DELETE FROM role_menus WHERE menu_id=$1", (menu_id,))
        return
    if guild_id is None or unpublished_channel_id is None:
        raise ValueError("Unpublished cleanup requires both guild and channel")
    deleted = await pool.fetchone(
        """DELETE FROM role_menus
           WHERE menu_id=$1 AND guild_id=$2 AND channel_id=$3 AND message_id IS NULL
           RETURNING menu_id""",
        (menu_id, guild_id, unpublished_channel_id),
    )
    if deleted is None:
        raise StaleMenuLocationError("Unpublished menu missing, moved or posted")


# ---------------------------------------------------------------------------
# Options (emoji/label ↔ role pairs)
# ---------------------------------------------------------------------------


async def add_option(
    menu_id: int,
    role_id: int,
    *,
    emoji: str | None = None,
    label: str | None = None,
    position: int = 0,
) -> None:
    """Attach (or update) a role option on a menu."""
    await pool.execute(
        """INSERT INTO role_menu_options (menu_id, role_id, emoji, label, position)
           VALUES ($1, $2, $3, $4, $5)
           ON CONFLICT (menu_id, role_id)
             DO UPDATE SET emoji=EXCLUDED.emoji,
                           label=EXCLUDED.label,
                           position=EXCLUDED.position""",
        (menu_id, role_id, emoji, label, position),
    )


async def remove_option(menu_id: int, role_id: int) -> None:
    """Detach a role option from a menu."""
    await pool.execute(
        "DELETE FROM role_menu_options WHERE menu_id=$1 AND role_id=$2",
        (menu_id, role_id),
    )


async def get_options(menu_id: int) -> list[dict]:
    """All role options for a menu, in display order."""
    return await pool.fetchall(
        "SELECT role_id, emoji, label, position FROM role_menu_options "
        "WHERE menu_id=$1 ORDER BY position, role_id",
        (menu_id,),
    )


async def replace_options(
    menu_id: int,
    options: Sequence[tuple[int, str | None, str | None]],
    *,
    conn: asyncpg.Connection | None = None,
) -> None:
    """Replace a menu's full option list in one transaction (PR 2 builder).

    ``options`` is an ordered sequence of ``(role_id, emoji, label)`` — the index
    becomes the stored ``position``, so the caller controls display order by
    ordering the sequence. The builder always re-sends the whole list on
    create/edit, so a transactional delete + bulk-insert is simpler and safer
    than diffing against :func:`add_option` / :func:`remove_option` (and a
    concurrent reader never sees a half-applied list). Mirrors
    ``command_access.set_channels``.
    """
    deduped: list[tuple[int, str | None, str | None]] = []
    seen: set[int] = set()
    for role_id, emoji, label in options:
        rid = int(role_id)
        if rid in seen:
            continue
        seen.add(rid)
        deduped.append((rid, emoji, label))

    async with pool.transaction() if conn is None else nullcontext(conn) as tx:
        await tx.execute(
            "DELETE FROM role_menu_options WHERE menu_id=$1",
            menu_id,
        )
        if deduped:
            await tx.executemany(
                """INSERT INTO role_menu_options
                       (menu_id, role_id, emoji, label, position)
                   VALUES ($1, $2, $3, $4, $5)""",
                [
                    (menu_id, rid, emoji, label, pos)
                    for pos, (rid, emoji, label) in enumerate(deduped)
                ],
            )


async def list_posted_menus() -> list[dict]:
    """Every menu that has been posted (``message_id`` set), across all guilds.

    Used by the boot re-attach loop to re-bind a persistent view to each live
    menu message (PR 2).
    """
    return await pool.fetchall(
        "SELECT * FROM role_menus WHERE message_id IS NOT NULL",
    )


# ---------------------------------------------------------------------------
# Pickup analytics (PR 5, plan §10) — aggregate (guild, role) counters
# ---------------------------------------------------------------------------


async def record_pickup(guild_id: int, role_id: int) -> None:
    """Tally one self-assignment of ``role_id`` (UPSERT increment)."""
    await pool.execute(
        """INSERT INTO role_menu_pickup_stats
               (guild_id, role_id, picked, last_picked_at)
           VALUES ($1, $2, 1, now())
           ON CONFLICT (guild_id, role_id) DO UPDATE
             SET picked = role_menu_pickup_stats.picked + 1,
                 last_picked_at = now()""",
        (guild_id, role_id),
    )


async def record_removal(guild_id: int, role_id: int) -> None:
    """Tally one self-removal of ``role_id`` (UPSERT increment)."""
    await pool.execute(
        """INSERT INTO role_menu_pickup_stats (guild_id, role_id, removed)
           VALUES ($1, $2, 1)
           ON CONFLICT (guild_id, role_id) DO UPDATE
             SET removed = role_menu_pickup_stats.removed + 1""",
        (guild_id, role_id),
    )


async def get_pickup_stats(guild_id: int) -> list[dict]:
    """Per-role pickup/removal tallies for a guild, most-picked first."""
    return await pool.fetchall(
        "SELECT role_id, picked, removed, last_picked_at "
        "FROM role_menu_pickup_stats WHERE guild_id=$1 "
        "ORDER BY picked DESC, removed DESC",
        (guild_id,),
    )


async def delete_pickup_stats_for_guild(guild_id: int) -> int:
    """Delete every pickup-stat row for a departed guild (teardown)."""
    rows = await pool.fetchall(
        "DELETE FROM role_menu_pickup_stats WHERE guild_id=$1 RETURNING role_id",
        (guild_id,),
    )
    return len(rows)


# ---------------------------------------------------------------------------
# Guild teardown
# ---------------------------------------------------------------------------


async def delete_for_guild(guild_id: int) -> int:
    """Delete every menu (and, by cascade, its options) for a departed guild.

    Returns the number of menus removed. Registered in
    ``guild_lifecycle.teardown`` so the new tables never accumulate per-guild
    rows after the bot leaves (architecture INV-I).
    """
    rows = await pool.fetchall(
        "DELETE FROM role_menus WHERE guild_id=$1 RETURNING menu_id",
        (guild_id,),
    )
    return len(rows)
