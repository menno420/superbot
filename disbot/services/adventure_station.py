"""Persist the Adventure workshop and alternating two-seat encounter.

A seat pins a confirmed revision. Only signed-in Discord interactions supply
identity. A generation invalidates every earlier board on pause or recovery.
"""

from __future__ import annotations

import json
import secrets
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from services.adventure.config import LOBBY_TIME, MAX_PER_SERVER, PAUSE_TIME
from services.adventure.encounter import Encounter
from services.adventure.workshop import Build, Workshop
from services.adventure_service import _check_member_limit
from utils.db import adventure as games
from utils.db import adventure_station as db
from utils.db import pool

if TYPE_CHECKING:
    import asyncpg

Row = dict[str, Any]
STALE = "This board changed. Open /adventure → Ticket Engine again."


@dataclass
class Roster:
    guild_id: int
    user_id: int
    workshop: Workshop
    selected: int | None = None
    version: int = 0


async def load_roster(
    guild_id: int, user_id: int, *, conn: asyncpg.Connection | None = None
) -> Roster:
    row = await db.roster(guild_id, user_id, conn=conn)
    if row is None:
        return Roster(guild_id, user_id, Workshop(guild_id, user_id))
    return Roster(
        guild_id,
        user_id,
        Workshop.from_json(guild_id, user_id, row["workshop"]),
        row["selected"],
        row["version"],
    )


async def save_roster(roster: Roster) -> None:
    g, u = roster.guild_id, roster.user_id
    raw = roster.workshop.to_json(g, u)
    if len(raw) > 1_000_000:
        raise ValueError("This private roster is full.")
    if roster.selected is not None and not roster.workshop.current(
        g, u, roster.selected
    ):
        raise ValueError("Select a confirmed character.")
    if not await db.store(g, u, roster.version, raw, roster.selected):
        raise ValueError("This draft changed. Reopen My characters.")
    roster.version += 1


async def _selected(g: int, u: int, conn: asyncpg.Connection) -> Build:
    roster = await load_roster(g, u, conn=conn)
    build = roster.workshop.current(g, u, roster.selected) if roster.selected else None
    if not build:
        raise ValueError("Open My characters and confirm or select a character first.")
    return build


async def _pin(
    g: int, u: int, key: int, rev: int, conn: asyncpg.Connection | None
) -> Build:
    roster = await load_roster(g, u, conn=conn)
    return roster.workshop.pinned(g, u, key, rev)


async def _restore(row: Row, conn: asyncpg.Connection | None = None) -> Encounter:
    g = row["guild_id"]
    host = await _pin(g, row["host"], row["character_id"], row["revision"], conn)
    try:
        guest_ref = json.loads(row["receipt"])["seats"][1]
        guest = await _pin(g, row["guest"], guest_ref[1], guest_ref[2], conn)
    except (IndexError, TypeError, KeyError, RecursionError) as exc:
        raise ValueError(
            "Unreadable station receipt. End this session to start again."
        ) from exc
    return Encounter.restore(g, (host, guest), row["receipt"])


def key(row: Row | None) -> tuple[int, int]:
    return (row["id"], row["generation"]) if row else (0, 0)


async def find(g: int, c: int) -> Row | None:
    return await db.table(g, c)


async def manage(
    g: int,
    c: int,
    u: int,
    expected: tuple[int, int],
    action: str,
    *,
    staff: bool = False,
    previous: str | None = None,
) -> Row:
    async with pool.transaction() as conn:
        await games.lock_guild(g, conn=conn)
        row = await db.table(g, c, conn=conn)
        if key(row) != expected:
            raise ValueError(STALE)
        if action == "invite" and (not row or row["status"] == "done"):
            if (
                await games.count_open(g, conn=conn) + await db.count(g, conn=conn)
                >= MAX_PER_SERVER
            ):
                raise ValueError("Finish another adventure first.")
            await _check_member_limit(g, u, conn)
            build = await _selected(g, u, conn)
            await db.invite(
                g,
                c,
                u,
                build.revision.character_id,
                build.revision.number,
                LOBBY_TIME,
                conn=conn,
            )
            new = await db.table(g, c, conn=conn)
            if not new:
                raise ValueError(STALE)
            return new
        if not row:
            raise ValueError(STALE)
        party = u in (row["host"], row["guest"])
        status = row["status"]
        if action == "join" and status == "lobby" and not party:
            await _check_member_limit(g, u, conn)
            guest = await _selected(g, u, conn)
            host = await _pin(
                g, row["host"], row["character_id"], row["revision"], conn
            )
            game = Encounter(g, (host, guest), seed=secrets.randbits(63))
            row.update(guest=u, receipt=game.save(), status="active")
        elif action == "pause" and party and status == "active":
            row["status"] = "paused"
        elif action == "resume" and party and status in ("paused", "active"):
            row["status"] = "active"
        elif action == "close" and (party or staff) and status != "done":
            if row["receipt"] != previous:
                raise ValueError(STALE)
            row["status"] = "done"
        else:
            raise ValueError(STALE)
        row["generation"] += 1
        await db.update(row, PAUSE_TIME, conn=conn)
        return row


@dataclass(frozen=True)
class Session:
    guild: int
    channel: int
    expected: tuple[int, int]

    async def _read(self, user: int, conn: asyncpg.Connection | None = None) -> Row:
        row = await db.table(self.guild, self.channel, conn=conn)
        if (
            not row
            or key(row) != self.expected
            or user not in (row["host"], row["guest"])
            or row["status"] not in ("active", "done")
            or not row["receipt"]
        ):
            raise ValueError(STALE)
        return row

    async def load(self, user: int) -> Encounter:
        return await _restore(await self._read(user))

    async def reserve(self, user: int, limit: int, receipt: str) -> bool:
        async with pool.transaction() as conn:
            row = await self._read(user, conn)
            if (
                row["status"] != "active"
                or row["receipt"] != receipt
                or row["attempts"] >= limit
                or (await _restore(row, conn)).actor != user
            ):
                return False
            row["attempts"] += 1
            await db.update(row, PAUSE_TIME, conn=conn)
            return True

    async def commit(self, user: int, game: Encounter, old: str) -> bool:
        async with pool.transaction() as conn:
            row = await self._read(user, conn)
            if row["status"] != "active" or row["receipt"] != old:
                return False
            current = await _restore(row, conn)
            if current.actor != user or current.state.ending:
                return False
            moves = game.journal(self.guild, user)
            if len(moves) != current.revision + 1:
                return False
            op = moves[-1]["choices"][str(user)]
            current.confirm(self.guild, user, current.quick(self.guild, user, op))
            if current.save() != game.save():
                return False
            row["receipt"] = current.save()
            if current.state.ending:
                row["status"] = "done"
            await db.update(row, PAUSE_TIME, conn=conn)
            return True
