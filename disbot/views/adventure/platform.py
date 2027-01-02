"""Private station controls. Only invitations and the shared board go to the channel."""

from __future__ import annotations

import discord

from core.runtime.interaction_helpers import safe_defer, safe_followup
from services import adventure_station as station
from services import command_reach
from services.adventure.config import members_can_start
from services.adventure.encounter import Encounter
from services.setup_capabilities import embed_post_problem
from views.adventure.menu import is_staff
from views.adventure.render import NO_PINGS
from views.adventure.station import StationView, board, history
from views.base import BaseView


async def _check(i: discord.Interaction, g: int, c: int) -> None:
    if (
        not i.guild
        or i.guild_id != g
        or not i.channel
        or i.channel_id != c
        or not i.permissions.view_channel
    ):
        raise ValueError(station.STALE)
    reason = await command_reach.public_refusal("adventure", i.channel, i.user)
    if reason:
        raise ValueError(reason)


async def _post(i: discord.Interaction, row: station.Row) -> None:
    g, c = row["guild_id"], row["channel_id"]
    session = station.Session(g, c, station.key(row))

    async def load(press: discord.Interaction) -> Encounter:
        await _check(press, g, c)
        return await session.load(press.user.id)

    async def commit(press: discord.Interaction, game: Encounter, old: str) -> bool:
        await _check(press, g, c)
        return await session.commit(press.user.id, game, old)

    async def reserve(press: discord.Interaction, cap: int, old: str) -> bool:
        await _check(press, g, c)
        return await session.reserve(press.user.id, cap, old)

    game = await load(i)
    channel = i.channel
    if not isinstance(channel, discord.abc.Messageable):
        raise ValueError(station.STALE)
    await channel.send(
        embed=board(game),
        view=StationView(game, load, commit, reserve, i.user),
        allowed_mentions=NO_PINGS,
    )


class _Action(discord.ui.Button["_Options"]):
    def __init__(self, op: str, label: str):
        super().__init__(
            label=label,
            style=discord.ButtonStyle.danger
            if op == "close"
            else discord.ButtonStyle.primary,
        )
        self.op = op

    async def callback(self, i: discord.Interaction) -> None:
        if self.view:
            await self.view.run(i, self.op)


class _Options(BaseView):
    def __init__(self, i: discord.Interaction, row: station.Row | None):
        super().__init__(i.user, timeout=180)
        self.g, self.c, self.owner = i.guild_id or 0, i.channel_id or 0, i.user.id
        self.expected = station.key(row)
        self.previous = row.get("receipt") if row else None
        self.note = "Two players · up to eight turns. Select a character in **My characters** first. Your actions and rolls appear here in the channel."
        if not row or row["status"] == "done":
            self.add_item(_Action("invite", "Invite a partner"))
            if row and row["receipt"] and self.owner in (row["host"], row["guest"]):
                self.add_item(_Action("history", "Last board"))
            return
        party = self.owner in (row["host"], row["guest"])
        if row["status"] == "lobby":
            if not party:
                self.add_item(_Action("join", "Join with selected character"))
            self.note += (
                "\nAn invitation is open for 30 minutes. First partner to join plays."
            )
        elif party:
            self.add_item(_Action("resume", "Resume on a fresh board"))
            if row["status"] == "active":
                self.add_item(_Action("pause", "Pause"))
            self.note += "\nResume replaces the previous controls. Interrupted games remain available for 14 days after the last move."
        else:
            self.note += (
                "\nThis channel already has a party. Try another adventure channel."
            )
        if party or is_staff(i.user):
            self.add_item(_Action("close", "End this session"))

    async def run(self, i: discord.Interaction, op: str) -> None:
        if i.user.id != self.owner or not await safe_defer(
            i, ephemeral=True, thinking=True
        ):
            return
        try:
            await _check(i, self.g, self.c)
            if not i.guild or not isinstance(i.channel, discord.abc.Messageable):
                raise ValueError(station.STALE)
            if op == "history":
                game = await station.Session(self.g, self.c, self.expected).load(
                    self.owner
                )
                view = history(game, i.user)
                view.message = await safe_followup(
                    i,
                    embed=view.page(),
                    view=view,
                    ephemeral=True,
                    allowed_mentions=NO_PINGS,
                )
                return
            staff = is_staff(i.user)
            if op == "invite" and not (staff or await members_can_start(self.g)):
                raise ValueError("Only staff can start adventures here.")
            if op in ("invite", "join", "resume"):
                problem = embed_post_problem(i.guild, i.channel)
                if problem:
                    raise ValueError(problem)
            row = await station.manage(
                self.g,
                self.c,
                self.owner,
                self.expected,
                op,
                staff=staff,
                previous=self.previous,
            )
            self.stop()
            if op == "invite":
                await i.channel.send(
                    f"**Ticket Engine** · <@{self.owner}> needs a partner. Escape before the doors close!\n"
                    "Open **/adventure → My characters**, select a character, then **/adventure → Ticket Engine → Join** here within 30 minutes.",
                    allowed_mentions=NO_PINGS,
                )
                result = "Invitation posted."
            elif op in ("join", "resume"):
                await _post(i, row)
                result = "The board is in this channel."
            elif op == "pause":
                result = "Paused. Use /adventure → Ticket Engine here to resume."
            else:
                result = "Session ended. Your characters are still available."
        except (ValueError, PermissionError) as exc:
            result = str(exc) or station.STALE
        except discord.HTTPException:
            result = "Could not post. Check /adventure → Ticket Engine here to recover."
        await safe_followup(i, result, ephemeral=True, allowed_mentions=NO_PINGS)


async def open_station(i: discord.Interaction) -> None:
    if not await safe_defer(i, ephemeral=True, thinking=True):
        return
    g, c = i.guild_id or 0, i.channel_id or 0
    try:
        await _check(i, g, c)
        view = _Options(i, await station.find(g, c))
        view.message = await safe_followup(i, view.note, view=view, ephemeral=True)
    except ValueError as exc:
        await safe_followup(i, str(exc), ephemeral=True, allowed_mentions=NO_PINGS)
