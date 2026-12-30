"""RPS tournament cog — the commands (S4.6).

The tournament itself, one per server, is ``cogs/rps_tournament/_tournament.py``;
persistence, recovery, channel helpers, stat helpers and bot matches live beside it.
``RPS_TOURNAMENT_SUBSYSTEM`` / ``RPS_TOURNAMENT_VERSION`` stay importable from here.
"""

from __future__ import annotations

import logging

import discord
from discord.ext import commands

from cogs.rps_tournament._bot_matches import (
    channel_is_bot_match,
    handle_bot_match_move,
    run_rps_bot_command,
)
from cogs.rps_tournament._bot_matches import reset_state as _reset_bot_match_state
from cogs.rps_tournament._helpers import clear_stale_tournament_flag
from cogs.rps_tournament._persistence import (  # noqa: F401 — re-exported
    RPS_TOURNAMENT_SUBSYSTEM,
    RPS_TOURNAMENT_VERSION,
    on_guild_remove_rps,
    recover_rps_pvp_pending,
    recover_rps_tournament,
)
from cogs.rps_tournament._quickplay import run_quickrps_command
from cogs.rps_tournament._stage import RPS_STAGE_NAME, RpsTournamentStage
from cogs.rps_tournament._tournament import JOIN_EMOJI, SIGN_UP, RpsTournament
from cogs.rps_tournament.schemas import resolve_default_entry_fee
from core.runtime import tasks
from core.runtime.permission_checks import admin_or_owner
from services import game_wager_workflow, tournament_state_service
from utils.rps_rules import find_variation, variation_names
from views.private_panel import private_report
from views.rps._helpers import RPS_PVP_ESCROW_SUBSYSTEM

logger = logging.getLogger("bot")

DEFAULT_SETTINGS: dict[str, str | int] = {
    "default_mode": "classic",
    "default_best_of": 3,
}


class RockPaperScissorsCog(
    commands.Cog,
    name="Rock Paper Scissors",
):  # type: ignore[call-arg]
    """Rock Paper Scissors: quick play, PvP, bot matches, tournaments."""

    def __init__(self, bot) -> None:
        self.bot = bot
        self.tournaments: dict[int, RpsTournament] = {}  # one per server
        # What !rpssettings changed, per server.
        self._settings: dict[int, dict[str, str | int]] = {}
        # Bot-match state lives at module level in ``_bot_matches``; a reload
        # starts empty.
        _reset_bot_match_state()

    def settings_for(self, guild_id: int) -> dict[str, str | int]:
        return {**DEFAULT_SETTINGS, **self._settings.get(guild_id, {})}

    async def build_help_menu_view(
        self,
        interaction: discord.Interaction,
    ) -> tuple[discord.Embed, discord.ui.View]:
        """Help-menu direct-navigation hook — returns the RPS hub panel.

        Phase 7 Option A: router-only panel listing Single Round / Tournament
        / Rules. Tournament state stays in this cog; the panel routes to
        the existing typed commands and never duplicates match orchestration.
        """
        from views.games.rps_panel import RPSPanelView, build_rps_overview_embed

        view = RPSPanelView(interaction.user)
        return build_rps_overview_embed(), view

    # ------------------------------------------------------------------
    # Lifecycle + recovery (delegators preserve test invariants)
    # ------------------------------------------------------------------

    async def cog_load(self) -> None:
        from cogs.rps_tournament.schemas import register_schemas
        from core.runtime import message_pipeline

        register_schemas()  # PR 8 — registers RPS_CONFIG_SCHEMA.
        tasks.spawn(
            "rps:clear_stale_flag",
            clear_stale_tournament_flag(self.bot, self.tournaments),
        )
        # Channel names cannot establish ownership after a restart.
        # PR G1 — drop any rps_pvp_pending game_state rows left over
        # from a previous process.
        tasks.spawn("rps:recover_pvp_pending", self._recover_rps_pvp_pending())
        # P0-1 — refund any stranded PvP escrow (stakes debited at accept
        # but the match never settled because the bot bounced).
        tasks.spawn(
            "rps:recover_pvp_escrow",
            game_wager_workflow.recover_escrow(
                RPS_PVP_ESCROW_SUBSYSTEM,
                reason="rps:pvp_escrow_refund",
            ),
        )
        # PR G6 — refund stranded tournament entries.  Same shape as
        # blackjack tournament: entry fees were debited at registration
        # and never paid back if the bot crashed before the final
        # payout in ``check_tournament_progress``.
        tasks.spawn("rps:recover_tournament", self._recover_rps_tournament())
        message_pipeline.register(RpsTournamentStage(self))

    def cog_unload(self):
        """Cancel every RPS task; ``cog_load`` gives held entry fees back."""
        from core.runtime import message_pipeline

        tasks.cancel_by_prefix("rps:")
        _reset_bot_match_state()
        message_pipeline.unregister(RPS_STAGE_NAME)

    async def _recover_rps_pvp_pending(self) -> None:
        """Delegator — see ``cogs.rps_tournament._persistence``."""
        await recover_rps_pvp_pending()

    async def _recover_rps_tournament(self) -> None:
        """Delegator — see ``cogs.rps_tournament._persistence``."""
        await recover_rps_tournament()

    @commands.Cog.listener()
    async def on_guild_remove(self, guild) -> None:
        """Wipe rps subsystem rows for a departed guild (delegator)."""
        tournament = getattr(self, "tournaments", {}).pop(guild.id, None)
        if tournament is not None:
            tournament.drop()
        await on_guild_remove_rps(guild.id)
        # P0-1 — refund stranded PvP escrow for the departing guild.
        await game_wager_workflow.recover_escrow(
            RPS_PVP_ESCROW_SUBSYSTEM,
            reason="rps:pvp_escrow_refund",
            guild_id=guild.id,
        )

    # ------------------------------------------------------------------
    # Tournament registration
    # ------------------------------------------------------------------

    @commands.command(name="rpsregister", aliases=["rpsreg"])
    @admin_or_owner()
    async def rps_register(
        self,
        ctx,
        role: discord.Role | None = None,
        entry_fee: int | None = None,
        *,
        mode: str | None = None,
    ):
        """Open the sign-up.  !rpsregister [@role] [entry_fee] [variation]"""
        refused = await self.open_sign_up(ctx.guild, ctx.channel, role, entry_fee, mode)
        if refused:
            await ctx.send(refused)

    async def open_sign_up(
        self,
        guild: discord.Guild,
        channel: discord.abc.Messageable,
        role: discord.Role | None = None,
        entry_fee: int | None = None,
        mode: str | None = None,
    ) -> str | None:
        """Open a tournament in ``channel``, or say why that is not possible."""
        settings = self.settings_for(guild.id)
        chosen = find_variation(mode or str(settings["default_mode"]))
        if chosen is None:
            return f"There is no such variation. Choose from {variation_names()}."
        # PR 8 — fall back to the guild-configured default entry fee
        # when omitted; operator can pass 0 to override.
        if entry_fee is None:
            entry_fee = await resolve_default_entry_fee(guild.id)
        if entry_fee < 0:
            return "The entry fee can't be below 0."
        async with tournament_state_service.activation_lock(guild.id):
            existing = await tournament_state_service.get_active(guild.id)
            if guild.id in self.tournaments:
                return "A tournament is already running in this server."
            if existing:
                return f"A **{existing}** tournament is already active in this server."
            tournament = RpsTournament(
                guild,
                channel,
                mode=chosen.key,
                best_of=int(settings["default_best_of"]),
                entry_fee=entry_fee,
                role=role,
                on_over=self._forget,
            )
            await tournament_state_service.set_active(guild.id, "rps")
            self.tournaments[guild.id] = tournament
        await tournament.open()
        if self.tournaments.get(guild.id) is not tournament:
            return "Sign-up closed. Check the tournament channel before trying again."
        return None

    def _forget(self, tournament: RpsTournament) -> None:
        if self.tournaments.get(tournament.guild.id) is tournament:
            del self.tournaments[tournament.guild.id]

    @commands.command(name="rpsstart", aliases=["rpsbegin"])
    @admin_or_owner()
    async def rps_start(
        self,
        ctx,
        mode: str | None = None,
        best_of: int | None = None,
    ):
        """Close the sign-up and start the tournament now.  !rpsstart [mode] [best_of]"""
        tournament = self.tournaments.get(ctx.guild.id)
        if tournament is None:
            await ctx.send("No sign-up is open. Open one with `!rpsregister`.")
            return
        if tournament.stage != SIGN_UP:
            await ctx.send("The tournament is already being played.")
            return
        chosen = find_variation(mode) if mode else None
        if mode and chosen is None:
            await ctx.send(
                f"There is no such variation. Choose from {variation_names()}.",
            )
            return
        if best_of is not None and (best_of % 2 == 0 or best_of < 1):
            await ctx.send(
                "Please provide an odd positive integer for the number of rounds.",
            )
            return
        await tournament.begin(chosen.key if chosen else None, best_of)

    @commands.command(name="rpsbot")
    async def rps_bot(
        self,
        ctx,
        mode: str | None = None,
        best_of: int | None = None,
        *members_or_roles: discord.Member | discord.Role | str,
    ):
        """Starts matches against the bot.  Delegator — see _bot_matches."""
        settings = self.settings_for(ctx.guild.id)
        await run_rps_bot_command(
            ctx,
            settings["default_mode"],
            settings["default_best_of"],
            mode,
            best_of,
            members_or_roles,
        )

    @commands.command(name="rpsmatchup")
    @admin_or_owner()
    async def rps_matchup(self, ctx, player1: discord.Member, player2: discord.Member):
        """Manually creates a match between two players who are waiting."""
        await ctx.send(await self.match_up(ctx.guild.id, player1, player2))

    async def match_up(
        self,
        guild_id: int,
        player1: discord.Member,
        player2: discord.Member,
    ) -> str:
        """Pair two waiting players; the text says how that went."""
        tournament = self.tournaments.get(guild_id)
        if tournament is None:
            return "No tournament is active."
        return await tournament.pair_waiting(player1, player2)

    # ------------------------------------------------------------------
    # Listeners
    # ------------------------------------------------------------------

    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent):
        """A ✅ under the sign-up message joins too."""
        tournament = self.tournaments.get(payload.guild_id or 0)
        if (
            tournament is None
            or tournament.message is None
            or payload.message_id != tournament.message.id
            or str(payload.emoji) != JOIN_EMOJI
            or payload.member is None
            or payload.member.bot
        ):
            return
        _, text = await tournament.join(payload.member)
        await tournament.channel.send(
            f"{payload.member.display_name}: {text}",
            delete_after=15,
        )

    def is_match_channel(self, message) -> bool:
        """Whether a match, against a member or the bot, is played in this channel."""
        if channel_is_bot_match(message.channel.id):
            return True
        tournament = self.tournaments.get(message.guild.id) if message.guild else None
        return tournament is not None and message.channel.id in tournament.matches

    async def _process_tournament_message(self, message):
        """Capture player moves in tournament match channels.  See _stage.py."""
        if channel_is_bot_match(message.channel.id):
            await handle_bot_match_move(message)
            return
        tournament = self.tournaments.get(message.guild.id) if message.guild else None
        if tournament is not None:
            await tournament.play(message)

    # ------------------------------------------------------------------
    # Error handlers + help/settings + quickplay
    # ------------------------------------------------------------------

    @commands.command(name="rpshelp")
    async def rps_help(self, ctx):
        """Displays help information for RPS tournament commands."""
        help_text = (
            "**Rock Paper Scissors Commands:**\n"
            "`!rps` - Open the menu: choose a variation, then play, bet, challenge somebody or read the rules.\n"
            "`!rps [@member] [bet] [variation]` - Start right away, for example `!rps 25 dragons`.\n"
            "`!rpsregister [@role] [entry_fee] [variation]` - Open the sign-up (Admin only). It starts by itself after 10 minutes.\n"
            "`!rpsstart [variation] [best_of]` - Start it right away (Admin only).\n"
            "`!rpsbot [variation] [best_of] [@members/@roles]` - Play against the bot.\n"
            "`!rpssettings [setting] [value]` - Update RPS settings (Admin only).\n"
            "`!rpshelp` - Show this help message.\n"
            "In a tournament you choose with a button, so nobody sees it. Against the bot "
            "you type your choice in the match channel.\n"
            f"Variations: {variation_names()}."
        )
        await ctx.send(help_text)

    @commands.command(name="rpssettings")
    @admin_or_owner()
    async def rps_settings(self, ctx, setting: str, value):
        """Updates bot settings."""
        if setting not in DEFAULT_SETTINGS:
            await private_report(
                ctx,
                f"Invalid setting. Available settings: {', '.join(DEFAULT_SETTINGS)}",
            )
            return
        if setting == "default_mode":
            chosen = find_variation(value)
            if chosen is None:
                await private_report(
                    ctx,
                    f"There is no such variation. Choose from {variation_names()}.",
                )
                return
            value = chosen.key
        elif setting == "default_best_of":
            try:
                value = int(value)
                if value % 2 == 0 or value < 1:
                    raise ValueError
            except ValueError:
                await private_report(
                    ctx,
                    "Please provide an odd positive integer for default_best_of.",
                )
                return
        self._settings.setdefault(ctx.guild.id, {})[setting] = value
        await private_report(ctx, f"Setting `{setting}` updated to `{value}`.")

    # ------------------------------------------------------------------
    # Quick-play RPS with coins (button-based, single-player vs bot)
    # ------------------------------------------------------------------

    @commands.command(name="rps")
    async def quickrps(
        self,
        ctx: commands.Context,
        target: discord.Member | None = None,
        bet: int | None = None,
        *,
        wanted: str | None = None,
    ):
        """The menu, or a round right away: !rps [@player] [bet] [variation]"""
        await run_quickrps_command(ctx, target, bet, wanted)


# Back-compat alias — PR 3 renamed ``RPSTournamentCog`` to
# ``RockPaperScissorsCog`` but the old name stays importable so any
# out-of-tree imports, test references, or pickled state that
# reference ``cogs.rps_tournament_cog.RPSTournamentCog`` continue to
# resolve to the same class object.
RPSTournamentCog = RockPaperScissorsCog


async def setup(bot):
    await bot.add_cog(RockPaperScissorsCog(bot))
