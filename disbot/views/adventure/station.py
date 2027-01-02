"""Two-seat Ticket Engine board. Only a confirmed Encounter receipt can advance it."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services.adventure import places
from services.adventure.encounter import Encounter, Preview
from views.adventure.render import ADVENTURE_COLOR, NO_PINGS, event_text
from views.base import BaseView

if TYPE_CHECKING:
    from views.adventure.presses import JournalView

Load = Callable[[discord.Interaction], Awaitable[Encounter]]
Commit = Callable[[discord.Interaction, Encounter, str], Awaitable[bool]]
Reserve = Callable[[discord.Interaction, int, str], Awaitable[bool]]
_RECOVER = "Reopen /adventure → Ticket Engine."
_STALE = f"That turn is unavailable or changed. {_RECOVER}"
_QUICK = {"distract": "Distract", "immobilize": "Chain wheel", "escape": "Escape"}


def _entry(game: Encounter, row: dict[str, Any]) -> str:
    # The receipt's text already includes the roll and all its sources.
    events = [e for e in row["events"] if e["kind"] in ("text", "chosen")]
    text = event_text(events, game.story)
    # The terminal transcript appends a slash-separated list of options.
    # Discord has its own live controls and an explicit next-player line.
    text = text.partition(f" P{row['turn'] % 2 + 1}: ")[0]
    return f"### Turn {row['turn']}\n" + text.replace(" d20 ", "\nd20 ")


def board(game: Encounter, *, closed: bool = False) -> discord.Embed:
    """Only rules facts go on the shared message. No prose, drafts or model output."""
    state = game.state
    rows = game.journal(game.guild, game.actor)
    lines = (
        [_entry(game, rows[-1])]
        if rows
        else [
            "Get both players through the exit before the doors close. "
            "The Engine chases while it has steam. A distraction helps your partner chain its wheel."
        ]
    )
    if state.ending or closed:
        if not state.ending:
            lines = (lines if rows else []) + ["**Session ended early.**"]
        lines.append("**Party contributions**")
        for hero in state.party:
            moves = [
                e["label"]
                for row in rows
                for e in row["events"]
                if e["kind"] == "chosen" and hero.user_id in e["users"]
            ]
            lines.append(f"<@{hero.user_id}> · " + (" → ".join(moves) or "No turns"))
        lines.append("Practice complete. No XP or coins awarded.")
    else:
        hints = []
        if not rows:
            hints.append(f"Steam {game.steam}")
        if not game.can_respond("pursue"):
            hints.append("**Escape now** to get both players out.")
        else:
            if game.chain:
                hints.append("Brake chain")
            if "vent" in game.options(game.guild, game.actor):
                hints.append("Hissing valve · try writing a plan")
        if hints:
            lines.append(" · ".join(hints))
        lines.append(f"**Turn {state.turn}/8** · <@{game.actor}> goes next")
    lines.extend(
        f"P{n} <@{h.user_id}> · {h.health}/{h.most} HP"
        for n, h in enumerate(state.party, 1)
    )
    return discord.Embed(
        title="Ticket Engine", description="\n".join(lines), color=ADVENTURE_COLOR
    ).set_footer(text=f"Controls expired? {_RECOVER}")


def history(
    game: Encounter, member: discord.Member | discord.User, *, closed: bool = True
) -> JournalView:
    """Reopen a party-only journal even after its original controls expired."""
    from views.adventure.presses import JournalView

    rows = game.journal(game.guild, member.id)
    pages = [_entry(game, row) for row in rows] or ["No turns yet."]
    if closed or game.state.ending:
        pages[-1] = board(game, closed=True).description or pages[-1]
    return JournalView(member, pages)


class StationView(BaseView):
    """The host reloads fresh copies and atomically checks the old receipt on write."""

    def __init__(
        self,
        game: Encounter,
        load: Load,
        commit: Commit,
        reserve: Reserve,
        author: discord.Member | discord.User,
    ):
        super().__init__(author, public=True, timeout=900)
        self.load, self.commit, self.reserve = load, commit, reserve
        self.receipt, self.guild, self.actor = game.save(), game.guild, game.actor
        self.latest = 0
        if game.state.ending:
            self.remove_item(self.write)
        else:
            for op in game.options(game.guild, game.actor):
                if op in _QUICK:
                    self.add_item(_Quick(self, op))

    async def current(self, press: discord.Interaction, serial: int) -> Encounter:
        if press.guild_id != self.guild or press.user.id != self.actor:
            raise PermissionError
        game = await self.load(press)
        if self.latest != serial or game.save() != self.receipt or game.state.ending:
            raise ValueError
        return game

    @discord.ui.button(label="Journal", row=1)
    async def journal(
        self, press: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if not await safe_defer(press, ephemeral=True, thinking=True):
            return
        try:
            game = await self.load(press)
            if press.guild_id != game.guild:
                raise PermissionError
            view = history(game, press.user, closed=False)
        except (ValueError, PermissionError):
            await safe_followup(press, _STALE, ephemeral=True)
            return
        view.message = await safe_followup(
            press, embed=view.page(), view=view, ephemeral=True
        )

    @discord.ui.button(
        label="Write a plan · AI", style=discord.ButtonStyle.primary, row=1
    )
    async def write(
        self, press: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if (
            press.guild_id != self.guild
            or press.user.id != self.actor
            or not press.message
        ):
            await safe_followup(press, "Wait for your turn.", ephemeral=True)
            return
        await press.response.send_modal(_Plan(self, press.message))

    async def preview(
        self,
        press: discord.Interaction,
        message: discord.Message,
        *,
        op: str = "",
        text: str = "",
    ) -> None:
        if not await safe_defer(press, ephemeral=True, thinking=True):
            return
        if press.guild_id != self.guild or press.user.id != self.actor:
            await safe_followup(press, "Wait for your turn.", ephemeral=True)
            return
        self.latest += 1
        serial = self.latest
        try:
            game = await self.current(press, serial)
        except (ValueError, PermissionError):
            await safe_followup(press, _STALE, ephemeral=True)
            return

        async def allowed() -> bool:
            try:
                await self.current(press, serial)
            except (ValueError, PermissionError):
                return False
            return True

        intent = ""
        try:
            if op:
                ticket = game.quick(self.guild, self.actor, op)
            else:
                from services.adventure import workshop_ai

                request = game.request(self.guild, self.actor, text)
                reply = await workshop_ai.suggest(
                    request,
                    guild_id=self.guild,
                    player_id=self.actor,
                    channel_id=places.place_id(press.channel) or 0,
                    permitted_and_consented=allowed,
                    reserve_action=lambda cap: self.reserve(press, cap, self.receipt),
                )
                if not await allowed():
                    raise ValueError
                if reply["status"] != "propose":
                    reason = discord.utils.escape_markdown(reply["message"][:600])
                    await safe_followup(
                        press,
                        f"{reason}\nNo turn used. Try a button or rewrite your plan.",
                        ephemeral=True,
                        allowed_mentions=NO_PINGS,
                    )
                    return
                ticket = game.suggest(self.guild, self.actor, request, reply)
                intent = (
                    "AI reading · "
                    + discord.utils.escape_markdown(reply["data"]["intent"][:200])
                    + "\n"
                )
        except (ValueError, PermissionError):
            await safe_followup(
                press,
                "No turn used. Check the latest board. Try one available move or Escape.",
                ephemeral=True,
            )
            return
        view = _Confirm(press.user, self, message, game, ticket, serial)
        view.message = await safe_followup(
            press,
            f"{intent}**Game action** · {ticket.summary}\nConfirm within 90 seconds.",
            view=view,
            ephemeral=True,
            allowed_mentions=NO_PINGS,
        )


class _Quick(discord.ui.Button[StationView]):
    def __init__(self, station: StationView, op: str):
        super().__init__(label=_QUICK[op], row=0)
        self.station, self.op = station, op

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.message:
            await self.station.preview(interaction, interaction.message, op=self.op)


class _Plan(discord.ui.Modal, title="Write a plan · uses one server AI text"):
    typed: discord.ui.TextInput = discord.ui.TextInput(
        label="Submit sends your plan and scene to AI",
        placeholder="Leave out private details. You'll see the game action before committing.",
        max_length=200,
        style=discord.TextStyle.paragraph,
    )

    def __init__(self, station: StationView, source: discord.Message):
        super().__init__(timeout=300)
        self.station, self.source = station, source

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self.station.preview(interaction, self.source, text=self.typed.value)


class _Confirm(BaseView):
    def __init__(
        self,
        author: discord.Member | discord.User,
        station: StationView,
        source: discord.Message,
        game: Encounter,
        ticket: Preview,
        serial: int,
    ):
        super().__init__(author, timeout=90)
        self.station, self.source = station, source
        self.game, self.ticket, self.serial = game, ticket, serial

    @discord.ui.button(label="Confirm", style=discord.ButtonStyle.success)
    async def yes(self, press: discord.Interaction, button: discord.ui.Button) -> None:
        if not await safe_defer(press) or self.is_finished():
            return
        # Claim before any I/O. A second click must not overwrite a successful
        # receipt with a cancellation or a stale warning.
        self.stop()
        station = self.station
        try:
            await station.current(press, self.serial)
            # Keep the original capability and expiry. Never issue a fresh roll
            # ticket from the restored copy or replay a raw model response.
            self.game.confirm(station.guild, press.user.id, self.ticket)
            station.latest += 1
            saved = await station.commit(press, self.game, station.receipt)
        except (ValueError, PermissionError):
            saved = False
        result = _STALE
        if saved:
            next_view = StationView(
                self.game, station.load, station.commit, station.reserve, press.user
            )
            try:
                await self.source.edit(
                    embed=board(self.game), view=next_view, allowed_mentions=NO_PINGS
                )
                result = "Turn saved. See the party board."
            except discord.HTTPException:
                result = f"Turn saved. The board could not refresh. {_RECOVER}"
        await safe_edit(press, content=result, view=discord.ui.View())

    @discord.ui.button(label="Cancel")
    async def cancel(
        self, press: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if self.is_finished():
            await safe_defer(press)
            return
        self.stop()
        if self.serial == self.station.latest:
            self.station.latest += 1
        await safe_edit(
            press, content="Cancelled. No move submitted.", view=discord.ui.View()
        )
