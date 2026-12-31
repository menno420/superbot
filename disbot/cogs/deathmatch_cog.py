from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

import discord
from discord.ext import commands
from discord.ext.commands import BucketType, cooldown

from core.runtime import usage
from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services import (
    character_service,
    game_xp_service,
    mining_workflow,
    score_service,
)
from services.fights.duel import Duel, DuelError
from services.fights.moves import SPECIAL, SPECIALS
from utils import db
from utils.mining import workshop as mining_workshop
from utils.terminal_guard import SettleOnceMixin
from views.base import send_panel
from views.games.fight_screen import (
    MoveButton,
    SpecialPicker,
    add_moves,
    rules_text,
    side,
)
from views.games.menu_picture import put_above

logger = logging.getLogger("bot.cogs.deathmatch")


async def _award_duel_xp(
    guild_id: int,
    *fighters: discord.Member,
    winner: discord.Member | None,
) -> list[str]:
    """Both members of a duel that was played to the end learn from it."""
    awards = {}
    async with db.transaction() as conn:
        # Match quiz and adventure lock order, regardless of who challenged.
        for member in sorted(fighters, key=lambda fighter: fighter.id):
            if getattr(member, "bot", False):
                continue
            action = "duel_win" if member == winner else "duel"
            award = await game_xp_service.award(
                guild_id,
                member.id,
                game=game_xp_service.GAME_DUEL,
                action=action,
                conn=conn,
            )
            if award is not None:
                awards[member.id] = award
    notes = []
    for member in fighters:
        award_result = awards.get(member.id)
        if award_result is None:
            continue
        await game_xp_service.emit_award_events(award_result)
        if award_result.leveled_up:
            notes.append(f"{member.display_name}: {award_result.note}")
    return notes


async def _tick_duel_gear_wear(
    guild_id: int,
    *fighters: discord.Member,
) -> list[str]:
    """Q-0054: a finished PvP duel wears each fighter's weapon + armor once.

    Bot fighters are skipped (bot duels grant nothing, so there is no
    farming vector and nothing to wear).  Returns the fighters' wear notes
    (break / nearly-worn warnings) for the final duel embed.
    """
    notes: list[str] = []
    for member in fighters:
        if getattr(member, "bot", False):
            continue
        equipped = await db.get_equipment(str(member.id), guild_id)
        report = await mining_workflow.wear_tick(
            member.id,
            guild_id,
            action=mining_workshop.ACTION_DUEL,
            depth=0,
            equipped=equipped,
        )
        notes.extend(f"{member.display_name}: {note}" for note in report.notes)
    return notes


# Extends discord.ui.View directly (not BaseView): specialized game-state
# lifecycle — settle-once duel semantics (SettleOnceMixin) with an on_timeout
# that SETTLES the duel (W/L write, gear wear, active-duel cleanup), not
# BaseView's disable-and-edit; same ownership class as views/rps/ and
# views/blackjack/.
class _DuelView(SettleOnceMixin, discord.ui.View):
    """A duel between two members: both choose, then the round is played.

    ``own`` is a duel with everybody's own gear: that wears the gear and stays off
    the leaderboard. An equal duel is the other way round.
    """

    def __init__(
        self,
        cog: Deathmatch,
        duel: Duel,
        players: tuple[discord.Member, discord.Member],
        duel_key: tuple,
        *,
        guild_id: int,
        own: bool = False,
        timeout: float = 60.0,
    ):
        super().__init__(timeout=timeout)
        self.cog = cog
        self.duel = duel
        self.players = players
        self.duel_key = duel_key
        self.guild_id = guild_id
        self.own = own
        self.message: discord.Message | None = None
        self._painting = asyncio.Lock()
        add_moves(self, self._pressed)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        """Refusing here also keeps the clock of the turn running.

        So who learned more moves gets their own choice from here: opening it is
        no move, and must not give more time.
        """
        user, duel = interaction.user, self.duel
        problem = None
        if user not in self.players:
            problem = "This is not your duel."
        elif duel.is_over:
            problem = "This duel is over."
        elif user.id in duel.choices:
            problem = "You already chose. Now the other one."
        elif self._wants_special(interaction) and duel.fighter(user.id).rest:
            rest = duel.fighter(user.id).rest
            problem = (
                f"Your special move is ready again in {rest} "
                f"{'round' if rest == 1 else 'rounds'}."
            )
        if problem is None:
            if self._wants_special(interaction) and duel.fighter(user.id).learned:
                await self._offer_specials(interaction)
                return False
            return True
        await interaction.response.send_message(problem, ephemeral=True)
        return False

    async def _offer_specials(self, interaction: discord.Interaction) -> None:
        if not await safe_defer(interaction):
            return
        fighter, round_ = self.duel.fighter(interaction.user.id), self.duel.round

        async def picked(press: discord.Interaction, move: str) -> None:
            if self.duel.round != round_ or self.is_settled:
                text = "That round is over."
            else:
                name = SPECIALS[fighter.special if move == SPECIAL else move].label
                text = f"✅ You chose **{name}**."
            picker.stop()
            await press.response.edit_message(content=text, view=None)
            if (
                text.startswith("✅")
                and self.duel.round == round_
                and not self.is_settled
            ):
                self.timeout = self.timeout  # a choice starts the clock again
                await self._choose(interaction, move)

        picker = SpecialPicker(
            interaction.user,
            fighter.special,
            fighter.learned,
            picked,
        )
        picker.message = await safe_followup(
            interaction,
            SpecialPicker.text(fighter.special, fighter.learned),
            view=picker,
            ephemeral=True,
        )

    def _wants_special(self, interaction: discord.Interaction) -> bool:
        pressed = (interaction.data or {}).get("custom_id")
        return any(
            isinstance(item, MoveButton)
            and item.move == SPECIAL
            and item.custom_id == pressed
            for item in self.children
        )

    def build_embed(self) -> discord.Embed:
        duel = self.duel
        ends = datetime.now(tz=timezone.utc) + timedelta(seconds=self.timeout or 0)
        waiting = " and ".join(
            p.mention for p in self.players if p.id in duel.waiting_for
        )
        text = [
            *(side(duel, who, chose=who.key in duel.choices) for who in duel.duelists),
            "",
            *(duel.lines or ["Both choose in secret. Then you see what happens."]),
            "",
            f"Waiting for {waiting} · <t:{int(ends.timestamp())}:R>",
        ]
        return discord.Embed(
            title=f"⚔️ Duel · round {duel.round}",
            description="\n".join(text),
            color=discord.Color.dark_red(),
        ).set_footer(text=_kind(self.own))

    async def _pressed(self, interaction: discord.Interaction, move: str) -> None:
        await self._choose(interaction, move)

    async def _choose(self, interaction: discord.Interaction, move: str) -> None:
        """Note a move; *interaction* is a press on the message of the duel."""
        # Choosing and playing happen before any await: two presses at once can't
        # play a round twice.
        duel = self.duel
        try:
            duel.choose(interaction.user.id, move)
        except DuelError as exc:
            if interaction.response.is_done():
                await safe_followup(interaction, str(exc), ephemeral=True)
            else:
                await interaction.response.send_message(str(exc), ephemeral=True)
            return
        if duel.is_ready:
            duel.play()
        finished = duel.is_over and self.claim_settlement()
        if finished:
            self.stop()
            try:
                await safe_defer(interaction)
                async with self._painting:
                    await self._finish(interaction)
            finally:
                self._release()
            return
        await safe_defer(interaction)
        # In order: an older picture must never replace a newer one.
        async with self._painting:
            if not self.is_settled:
                await safe_edit(interaction, embed=self.build_embed(), view=self)

    async def _finish(self, interaction: discord.Interaction) -> None:
        duel = self.duel
        winner = next((p for p in self.players if p.id == duel.winner), None)
        notes = await _award_duel_xp(self.guild_id, *self.players, winner=winner)
        notes += await self._settle(winner)
        usage.committed(self.guild_id, "game.deathmatch.duel")
        text = [*duel.lines, "", *(side(duel, who) for who in duel.duelists), ""]
        if winner is None:
            text.append("🤝 **A draw!** You were exactly as strong.")
        else:
            text.append(f"🏆 {winner.mention} **wins!**")
            if duel.both_fell:
                text.append("-# You both fell, but the winner had more health left.")
        embed = discord.Embed(
            title="⚔️ The duel is over",
            description="\n".join([*text, *(["", *notes] if notes else [])]),
            color=discord.Color.gold(),
        ).set_footer(text=_kind(self.own))
        await safe_edit(interaction, embed=embed, view=self._result_view())

    def _result_view(self) -> discord.ui.View:
        from views.games.deathmatch_panel import _PvpDuelResultView

        return _PvpDuelResultView(self.cog, *self.players)

    def _release(self) -> None:
        if self.cog.active_duels.get(self.duel_key) is self.duel:
            self.cog.active_duels.pop(self.duel_key)

    async def _settle(self, winner: discord.Member | None) -> list[str]:
        self._release()
        if self.own:
            return await _tick_duel_gear_wear(self.guild_id, *self.players)
        if winner is not None:
            loser = next(p for p in self.players if p != winner)
            await self.cog.update_leaderboard(
                winner_id=winner.id,
                loser_id=loser.id,
                guild_id=self.guild_id,
            )
        return []

    async def on_timeout(self) -> None:
        # Shares the settle-once claim with ``_pressed`` so a timeout firing
        # just as the last round is played can't settle the duel twice.
        if not self.claim_settlement():
            return
        late = [p for p in self.players if p.id in self.duel.waiting_for]
        if len(late) == 1:
            winner = next(p for p in self.players if p not in late)
            notes = await self._settle(winner)
            usage.committed(self.guild_id, "game.deathmatch.forfeit")
            description = (
                f"{late[0].mention} took too long to choose.\n"
                f"🏆 {winner.mention} wins by default!"
            )
            if notes:
                description += "\n\n" + "\n".join(notes)
        else:
            self._release()
            description = "Nobody chose a move, so this duel stopped. Nobody won."
        embed = discord.Embed(
            title="⚔️ Too late",
            description=description,
            color=discord.Color.orange(),
        )
        if self.message:
            try:
                await self.message.edit(embed=embed, view=self._result_view())
            except discord.HTTPException as exc:
                logger.info("duel: the result could not be shown: %s", exc)


def _kind(own: bool) -> str:
    return (
        "🎒 With your own gear: does not count for the leaderboard."
        if own
        else "⚖️ Equal duel: counts for the leaderboard."
    )


# Extends discord.ui.View directly (not BaseView): specialized game-state
# lifecycle — a 30s accept/decline window whose on_timeout EXPIRES the
# challenge (result view swap + rematch nav) guarded against the
# accept-vs-timeout race via self._resolved; not BaseView's invoker-locked
# disable-and-edit shape (the opponent, not the invoker, must click).
class _ChallengeView(discord.ui.View):
    def __init__(
        self,
        cog: Deathmatch,
        challenger: discord.Member,
        opponent: discord.Member,
        duel_key: tuple,
    ):
        super().__init__(timeout=30.0)
        self.cog = cog
        self.challenger = challenger
        self.opponent = opponent
        self.duel_key = duel_key
        self.message: discord.Message | None = None
        # Set once the challenge is accepted or declined. accept/decline also
        # call self.stop() (which cancels the timeout), but this flag guards the
        # race where on_timeout() was already firing — so a stale 30s challenge
        # timer can never overwrite the live (or finished) duel message with an
        # "expired" notice.
        self._resolved = False

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user != self.opponent:
            await interaction.response.send_message(
                "This challenge is not for you!",
                ephemeral=True,
            )
            return False
        return True

    async def on_timeout(self) -> None:
        # The challenge was already accepted/declined — the duel now owns the
        # message, so the expired-challenge notice must not clobber it.
        if self._resolved:
            return
        self._resolved = True
        embed = discord.Embed(
            title="⚔️ Challenge Expired",
            description=f"{self.opponent.mention} did not respond in time.",
            color=discord.Color.greyple(),
        )
        if self.message:
            try:
                # Not a dead-end — offer Help + Games nav and a 🔁 Rematch
                # (re-challenge) instead of a dead embed.
                from views.games.deathmatch_panel import _PvpDuelResultView

                await self.message.edit(
                    embed=embed,
                    view=_PvpDuelResultView(self.cog, self.challenger, self.opponent),
                )
            except Exception:
                pass

    @discord.ui.button(label="Equal duel", emoji="⚖️", style=discord.ButtonStyle.green)
    async def btn_equal(self, interaction: discord.Interaction, _: discord.ui.Button):
        await self._accept(interaction, own=False)

    @discord.ui.button(label="Own gear", emoji="🎒", style=discord.ButtonStyle.blurple)
    async def btn_own(self, interaction: discord.Interaction, _: discord.ui.Button):
        await self._accept(interaction, own=True)

    async def _accept(self, interaction: discord.Interaction, *, own: bool) -> None:
        if self._resolved:  # a second press while the duel is being set up
            await safe_defer(interaction)
            return
        self._resolved = True
        await safe_defer(interaction)
        gid = interaction.guild_id or 0
        players = (self.challenger, self.opponent)
        try:
            one, two = [
                await character_service.duelist(gid, p.id, p.display_name, own=own)
                for p in players
            ]
            duel = Duel(one, two)
            # The setting falls back to 60 seconds when it is unset or invalid.
            from services.settings_resolution import resolve_value

            seconds = await resolve_value(gid, "deathmatch", "turn_timeout", 60)
        except asyncio.CancelledError:
            self._resolved = False
            raise
        except Exception:  # noqa: BLE001 — the challenge must stay answerable
            logger.exception("duel: accepting the challenge failed in %s", gid)
            self._resolved = False
            await safe_followup(
                interaction,
                "I couldn't start the duel. Please press again.",
                ephemeral=True,
            )
            return
        duel_view = _DuelView(
            self.cog,
            duel,
            players,
            self.duel_key,
            guild_id=gid,
            own=own,
            timeout=float(seconds),
        )
        # Other invitations may have been accepted while loading characters.
        # Check and reserve both seats without yielding.
        self.stop()
        if any(set(self.duel_key).intersection(key) for key in self.cog.active_duels):
            await safe_edit(
                interaction, content="One player is already in a duel.", view=None
            )
            return
        self.cog.active_duels[self.duel_key] = duel
        shown = False
        try:
            shown = await safe_edit(
                interaction, embed=duel_view.build_embed(), view=duel_view
            )
        finally:
            if not shown:
                duel_view.stop()
                duel_view._release()
        if shown:
            duel_view.message = self.message or await interaction.original_response()

    @discord.ui.button(label="❌ Decline", style=discord.ButtonStyle.danger)
    async def btn_decline(self, interaction: discord.Interaction, _: discord.ui.Button):
        if self._resolved:
            await safe_defer(interaction)
            return
        self._resolved = True
        embed = discord.Embed(
            title="⚔️ Challenge Declined",
            description=f"{self.opponent.mention} declined the duel.",
            color=discord.Color.greyple(),
        )
        # Not a dead-end — swap to the result view (Help + Games nav + a
        # 🔁 Rematch the challenger can use to re-issue the challenge).
        from views.games.deathmatch_panel import _PvpDuelResultView

        await interaction.response.edit_message(
            embed=embed,
            view=_PvpDuelResultView(self.cog, self.challenger, self.opponent),
        )
        # Challenge resolved — stop the view so its timeout can't later fire and
        # replace this "Declined" notice with an "Expired" one.
        self.stop()


class Deathmatch(commands.Cog):
    def __init__(self, bot) -> None:
        self.bot = bot
        self.active_duels: dict[tuple, Duel] = {}

    async def cog_load(self) -> None:
        """PR 8 — register the Deathmatch settings schema so
        ``!platform setup-readiness`` can surface its configuration
        state.
        """
        from cogs.deathmatch.schemas import register_schemas

        register_schemas()

    async def build_help_menu_view(
        self,
        interaction: discord.Interaction,
    ) -> tuple[discord.Embed, discord.ui.View]:
        """Help-menu direct-navigation hook — returns the Deathmatch panel.

        PR 6 replaced the previous empty ``discord.ui.View()`` with
        :class:`DeathmatchPanelView` so the panel is actionable from
        Help/Games (Fight Bot / Challenge Player / Rules buttons).
        """
        from views.games.deathmatch_panel import (
            DeathmatchPanelView,
            build_deathmatch_overview_embed,
        )

        view = DeathmatchPanelView(interaction.user)
        return build_deathmatch_overview_embed(), view

    @commands.command(
        name="dm_challenge",
        aliases=["deathmatch", "challenge", "dm"],
        # Fluency spellings, deliberately advertised — not legacy.
        extras={"alias_classification": "power_user_shortcut"},
    )
    @cooldown(1, 30, BucketType.user)
    async def challenge(
        self,
        ctx: commands.Context,
        opponent: discord.Member | None = None,
    ):
        """Challenge another user to a deathmatch duel (no user: open the panel)."""
        if opponent is None:
            # A bare ``!deathmatch`` used to fail with "An error occurred while
            # processing the command." (missing argument). Open the same panel
            # Help/Games show instead: Fight Bot · Challenge Player · Rules.
            if ctx.command is not None:
                ctx.command.reset_cooldown(ctx)  # opening a panel is not a challenge
            await self._send_panel(ctx)
            return
        if opponent == ctx.author:
            await ctx.send("You cannot challenge yourself!")
            return
        if opponent.bot:
            await ctx.send("You cannot challenge a bot!")
            return

        from services import member_menu

        if not ctx.guild or not await member_menu.allows_challenges(
            opponent.id, ctx.guild.id, game=member_menu.DUELS
        ):
            await ctx.send("This player is unavailable for challenges.")
            return

        duel_key = tuple(sorted([ctx.author.id, opponent.id]))
        if duel_key in self.active_duels:
            await ctx.send(
                "A duel between you and the opponent is already in progress.",
            )
            return
        for existing_key in self.active_duels:
            if ctx.author.id in existing_key or opponent.id in existing_key:
                await ctx.send("Either you or the opponent is already in a duel.")
                return

        from views.games.deathmatch_panel import build_deathmatch_challenge_embed

        embed = build_deathmatch_challenge_embed(ctx.author, opponent)
        view = _ChallengeView(self, ctx.author, opponent, duel_key)  # type: ignore[arg-type]
        view.message = await ctx.send(embed=embed, view=view)

    async def _send_panel(self, ctx: commands.Context) -> None:
        from views.games.deathmatch_panel import (
            DeathmatchPanelView,
            build_deathmatch_overview_embed,
        )

        view = DeathmatchPanelView(ctx.author)
        embed = build_deathmatch_overview_embed()
        await put_above(view, embed, "deathmatch", ctx)
        await send_panel(ctx, embed=embed, view=view)

    async def update_leaderboard(
        self,
        winner_id: int,
        loser_id: int,
        guild_id: int = 0,
    ) -> None:
        await db.update_deathmatch(winner_id, loser_id, guild_id)
        await score_service.add(guild_id, winner_id, score_service.DEATHMATCH)

    @commands.command(name="dm_help", aliases=["deathmatch_help"])
    async def dm_help(self, ctx: commands.Context):
        """Display help information for Deathmatch commands."""
        embed = discord.Embed(
            title="How duels work",
            description=(
                "**Commands:**\n"
                "`!deathmatch @User` — Challenge a user to a duel.\n"
                "`!leaderboard deathmatch` — View the top duelists.\n\n"
                "**In a duel** you both choose in secret:\n" + rules_text()
            ),
            color=discord.Color.blue(),
        )
        await ctx.send(embed=embed)


async def setup(bot):
    await bot.add_cog(Deathmatch(bot))
