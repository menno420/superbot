"""The Rock Paper Scissors menu.

At the top a list with every variation; what is chosen there counts for every button
below it, from a quick round to a tournament, and stays chosen on the way back.

An admin sees "Open Registration" under Tournament; a member sees "Join Tournament"
while a sign-up is open. The rules are in :mod:`utils.rps_rules`, the rounds in
:mod:`views.rps`, tournaments in the cog.
"""

from __future__ import annotations

import logging

import discord

from core.runtime.interaction_helpers import safe_defer, safe_followup
from services import command_reach
from utils.rps_rules import (
    DEFAULT_VARIATION,
    VARIATIONS,
    label,
    rules_text,
    variation,
)
from utils.ui_constants import GAME_COLOR
from views.base import HubView, interaction_is_admin
from views.games.common import BackToPanelButton
from views.navigation import BackTarget, attach_back_target
from views.rps import _RpsPvpChallengeView, _RpsView
from views.rps.registration import answer_join

logger = logging.getLogger("bot.views.games.rps_panel")

# Bet presets shown in the Bet Match sub-view. Keep small — Discord
# button rows cap at five components and we leave room for Custom +
# Back.
_BET_PRESETS: tuple[int, ...] = (10, 25, 50, 100)


# ---------------------------------------------------------------------------
# Embed builders
# ---------------------------------------------------------------------------


def build_rps_overview_embed(mode: str = DEFAULT_VARIATION) -> discord.Embed:
    v = variation(mode)
    # An emoji and its word stay on one line.
    unbroken = (label(m).replace(" ", "\N{NO-BREAK SPACE}") for m in v.moves)
    choices = " · ".join(unbroken)
    embed = discord.Embed(
        title="✂️ Rock Paper Scissors",
        description=(
            f"**{v.title}** · {v.about}\n"
            f"{choices}\n\n"
            "Pick another variation in the list; it counts for every button."
        ),
        color=GAME_COLOR,
    )
    embed.add_field(
        name="How do you want to play?",
        value=(
            "**▶ Quick Play**: one free round against the bot\n"
            "**💰 Bet Match**: the same, for 🪙 coins\n"
            "**👤 Challenge Player**: against another member\n"
            "**🏆 Tournament**: everybody who signs up\n"
            "**📖 Rules**: what beats what"
        ),
        inline=False,
    )
    embed.set_footer(text="Only you can interact with this panel.")
    return embed


def build_rps_solo_embed(bet: int, mode: str = DEFAULT_VARIATION) -> discord.Embed:
    from views.rps._helpers import _FREE_WIN

    bet_str = f"**{bet}** 🪙" if bet else f"Free play (win = +{_FREE_WIN} 🪙)"
    return discord.Embed(
        title=f"✂️ Rock Paper Scissors: {variation(mode).name}",
        description=f"Bet: {bet_str}\nMake your choice!",
        color=GAME_COLOR,
    )


def build_rps_challenge_embed(
    opponent: discord.Member,
    bet: int,
    mode: str = DEFAULT_VARIATION,
) -> discord.Embed:
    bet_str = f"**{bet}** 🪙" if bet else "free play"
    return discord.Embed(
        title="✂️ RPS Challenge!",
        description=(
            f"Challenging {opponent.mention} to Rock Paper Scissors, "
            f"**{variation(mode).title}** ({bet_str}).\n{opponent.mention}, do you accept?"
        ),
        color=GAME_COLOR,
    )


def build_rps_bet_preset_embed() -> discord.Embed:
    return discord.Embed(
        title="✂️ RPS — Bet Match",
        description=(
            "Choose a bet amount, then play a single round vs the bot. "
            "Win pays you the bet; lose debits the bet (overdraft "
            "allowed)."
        ),
        color=GAME_COLOR,
    )


def build_rps_challenge_picker_embed() -> discord.Embed:
    return discord.Embed(
        title="✂️ RPS — Challenge Player",
        description=(
            "Pick the player you want to challenge. They'll see an "
            "Accept / Decline prompt."
        ),
        color=GAME_COLOR,
    )


def build_rps_tournament_status_embed(
    *,
    is_admin: bool,
    registration_active: bool,
    tournament_active: bool,
    player_count: int,
) -> discord.Embed:
    if tournament_active:
        return discord.Embed(
            title="🏆 RPS Tournament — In Progress",
            description=(
                f"A tournament is currently running with "
                f"**{player_count}** registered players. The bracket "
                "is being played in dedicated match channels."
            ),
            color=GAME_COLOR,
        )
    if registration_active:
        return discord.Embed(
            title="🏆 RPS Tournament — Registration Open",
            description=(
                f"Registration is open. **{player_count}** player(s) "
                "have joined so far. Click **Join Tournament** below "
                "to sign up."
            ),
            color=GAME_COLOR,
        )
    if is_admin:
        return discord.Embed(
            title="🏆 RPS Tournament — Setup",
            description=(
                "No tournament is active. Click **Open Registration** "
                "to open the sign-up in this channel, with the variation you "
                "chose in the menu and this server's usual entry fee. It starts by itself after "
                "10 minutes, or earlier with `!rpsstart`."
            ),
            color=GAME_COLOR,
        )
    return discord.Embed(
        title="🏆 RPS Tournament — Idle",
        description=(
            "No tournament is currently active. An admin can start "
            "one with `!rpsregister`."
        ),
        color=GAME_COLOR,
    )


def build_rps_rules_embed(mode: str = DEFAULT_VARIATION) -> discord.Embed:
    v = variation(mode)
    embed = discord.Embed(
        title=f"✂️ Rules: {v.title}",
        description=(
            f"{rules_text(mode)}\n\nEvery choice beats half of the others, so none is "
            "the best. The same choice twice is a draw."
        ),
        color=GAME_COLOR,
    )
    embed.add_field(
        name="Best-of (tournament)",
        value=(
            "Tournament matches default to best-of-3 with a "
            "configurable round count via `!rpssettings`."
        ),
        inline=False,
    )
    embed.add_field(
        name="Stakes",
        value=(
            "Stakes matches debit both sides at match start; the "
            "winner takes the combined pot."
        ),
        inline=False,
    )
    embed.add_field(
        name="Timeouts & forfeits",
        value=(
            "You have a short window to lock in your move. Run out of "
            "time and you **forfeit** the round — in a stakes match the "
            "pot goes to your opponent. If **neither** player picks, it's "
            "a draw and stakes are refunded."
        ),
        inline=False,
    )
    return embed


# ---------------------------------------------------------------------------
# Sub-views
# ---------------------------------------------------------------------------


def _spawn_solo_view(
    interaction: discord.Interaction,
    bet: int,
    mode: str,
) -> _RpsView:
    """Construct the playable solo ``_RpsView`` from an interaction."""
    return _RpsView(
        interaction.user,  # type: ignore[arg-type]
        interaction.guild_id or 0,
        bet,
        mode,
    )


class _RpsBetPresetView(HubView):
    """Bet-preset picker: 10/25/50/100/Custom + Back."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        back_target: BackTarget | None = None,
        mode: str = DEFAULT_VARIATION,
    ) -> None:
        super().__init__(author)
        for preset in _BET_PRESETS:
            self.add_item(_RpsBetPresetButton(preset, mode))
        self.add_item(_RpsBetCustomButton(mode))
        self.add_item(_make_rps_back_button(grandparent=back_target, mode=mode))
        if back_target is not None:
            attach_back_target(self, back_target)


class _RpsBetPresetButton(discord.ui.Button):
    def __init__(self, bet: int, mode: str) -> None:
        super().__init__(
            label=f"{bet} 🪙",
            style=discord.ButtonStyle.primary,
            custom_id=f"rps_panel:bet:{bet}",
            row=0,
        )
        self._bet = bet
        self._mode = mode

    async def callback(self, interaction: discord.Interaction) -> None:
        view = _spawn_solo_view(interaction, self._bet, self._mode)
        await interaction.response.edit_message(
            embed=build_rps_solo_embed(self._bet, self._mode),
            view=view,
        )
        view.message = interaction.message


class _RpsBetCustomButton(discord.ui.Button):
    def __init__(self, mode: str) -> None:
        super().__init__(
            label="Custom",
            style=discord.ButtonStyle.secondary,
            custom_id="rps_panel:bet:custom",
            row=0,
        )
        self._mode = mode

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(_RpsCustomBetModal(self._mode))


class _RpsCustomBetModal(discord.ui.Modal, title="Custom Bet"):
    bet_input: discord.ui.TextInput = discord.ui.TextInput(
        label="Bet (🪙 coins)",
        placeholder="Enter a positive integer (or 0 for free play)",
        required=True,
        max_length=10,
    )

    def __init__(self, mode: str = DEFAULT_VARIATION) -> None:
        super().__init__()
        self._mode = mode

    async def on_submit(self, interaction: discord.Interaction) -> None:
        raw = (self.bet_input.value or "").strip()
        try:
            bet = int(raw)
        except ValueError:
            await interaction.response.send_message(
                "Bet must be an integer.",
                ephemeral=True,
            )
            return
        if bet < 0:
            await interaction.response.send_message(
                "Bet must be 0 or positive.",
                ephemeral=True,
            )
            return
        view = _spawn_solo_view(interaction, bet, self._mode)
        await interaction.response.edit_message(
            embed=build_rps_solo_embed(bet, self._mode),
            view=view,
        )
        view.message = interaction.message


class _RpsChallengeSelectView(HubView):
    """User-select picker for PvP challenge target."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        back_target: BackTarget | None = None,
        mode: str = DEFAULT_VARIATION,
    ) -> None:
        super().__init__(author)
        self.add_item(_RpsOpponentSelect(mode))
        self.add_item(_make_rps_back_button(grandparent=back_target, mode=mode))
        if back_target is not None:
            attach_back_target(self, back_target)


class _RpsOpponentSelect(discord.ui.UserSelect):
    def __init__(self, mode: str = DEFAULT_VARIATION) -> None:
        super().__init__(
            placeholder="Choose a player to challenge publicly (free)…",
            min_values=1,
            max_values=1,
            custom_id="rps_panel:opponent_select",
            row=0,
        )
        self._mode = mode

    async def callback(self, interaction: discord.Interaction) -> None:
        opponent = self.values[0]
        if not isinstance(opponent, discord.Member):
            await interaction.response.send_message(
                "Opponent must be a server member.",
                ephemeral=True,
            )
            return
        if opponent.id == interaction.user.id:
            await interaction.response.send_message(
                "You can't challenge yourself.",
                ephemeral=True,
            )
            return
        if opponent.bot:
            await interaction.response.send_message(
                "You can't PvP-challenge a bot — use Quick Play instead.",
                ephemeral=True,
            )
            return
        from services.member_menu import allows_challenges

        if not await allows_challenges(opponent.id, interaction.guild_id or 0):
            await interaction.response.send_message(
                "This player isn't available for challenges.", ephemeral=True
            )
            return
        challenger = interaction.user
        refusal = await command_reach.public_refusal(
            "rps_tournament", interaction.channel, challenger
        )
        if refusal:
            await interaction.response.send_message(refusal, ephemeral=True)
            return
        bet = 0  # PvP bet picker deferred to a future PR
        challenge_view = _RpsPvpChallengeView(
            challenger,  # type: ignore[arg-type]
            opponent,
            interaction.guild_id or 0,
            bet,
            self._mode,
        )
        if interaction.message and interaction.message.flags.ephemeral:
            await interaction.response.send_message(
                content=f"{interaction.user.mention} started a free challenge.",
                embed=build_rps_challenge_embed(opponent, bet, self._mode),
                view=challenge_view,
                allowed_mentions=discord.AllowedMentions.none(),
            )
            challenge_view.message = await interaction.original_response()
            return
        await interaction.response.edit_message(
            embed=build_rps_challenge_embed(opponent, bet, self._mode),
            view=challenge_view,
        )
        challenge_view.message = interaction.message


class _RpsTournamentSubView(HubView):
    """Tournament sub-panel: admin sees Open Registration, users see
    Join when registration is active.
    """

    def __init__(
        self,
        author: discord.Member | discord.User,
        *,
        is_admin: bool,
        registration_active: bool,
        tournament_active: bool,
        back_target: BackTarget | None = None,
        mode: str = DEFAULT_VARIATION,
    ) -> None:
        super().__init__(author)
        if registration_active and not tournament_active:
            self.add_item(_RpsTournamentJoinButton())
        elif is_admin and not tournament_active:
            self.add_item(_RpsTournamentStartButton(mode))
        elif is_admin and tournament_active:
            self.add_item(_RpsTournamentMatchupButton())
        self.add_item(_make_rps_back_button(grandparent=back_target, mode=mode))
        if back_target is not None:
            attach_back_target(self, back_target)


class _RpsTournamentStartButton(discord.ui.Button):
    def __init__(self, mode: str = DEFAULT_VARIATION) -> None:
        super().__init__(
            label="🏆 Open Registration",
            style=discord.ButtonStyle.primary,
            custom_id="rps_panel:tournament:open",
            row=0,
        )
        self._mode = mode

    async def callback(self, interaction: discord.Interaction) -> None:
        cog = _resolve_rps_cog(interaction)
        if cog is None:
            await interaction.response.send_message(
                "RPS cog is not loaded — registration cannot start.",
                ephemeral=True,
            )
            return
        if not interaction_is_admin(interaction):
            await interaction.response.send_message(
                "Opening a tournament is admin-only.",
                ephemeral=True,
            )
            return
        if not await safe_defer(interaction, ephemeral=True, thinking=True):
            return
        refused = await cog.open_sign_up(
            interaction.guild,
            interaction.channel,
            mode=self._mode,
        )
        await safe_followup(
            interaction,
            refused
            or "The sign-up is open in this channel. Next time you can use "
            "`!rpsregister @role <entry_fee>` to tell a role or ask a fee.",
            ephemeral=True,
        )


class _RpsTournamentJoinButton(discord.ui.Button):
    def __init__(self) -> None:
        super().__init__(
            label="✅ Join Tournament",
            style=discord.ButtonStyle.success,
            custom_id="rps_panel:tournament:join",
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        cog = _resolve_rps_cog(interaction)
        tournament = _tournament_here(cog, interaction)
        if tournament is None:
            await interaction.response.send_message(
                "Registration is no longer open.",
                ephemeral=True,
            )
            return
        await answer_join(interaction, tournament)


class _RpsTournamentMatchupButton(discord.ui.Button):
    """Admin-only: open a member picker to manually pair two registered players
    (exposes the ``!rpsmatchup`` command from the panel).
    """

    def __init__(self) -> None:
        super().__init__(
            label="⚔️ Create Matchup",
            style=discord.ButtonStyle.primary,
            custom_id="rps_panel:tournament:matchup",
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if not interaction_is_admin(interaction):
            await interaction.response.send_message(
                "Creating matchups is admin-only.",
                ephemeral=True,
            )
            return
        cog = _resolve_rps_cog(interaction)
        if _tournament_here(cog, interaction) is None:
            await interaction.response.send_message(
                "No tournament is active — start one before creating matchups.",
                ephemeral=True,
            )
            return
        view = HubView(interaction.user)  # invoker-locked ephemeral picker
        view.add_item(_RpsMatchupSelect())
        await interaction.response.send_message(
            "Pick the two waiting players to match up:",
            view=view,
            ephemeral=True,
        )


class _RpsMatchupSelect(discord.ui.UserSelect):
    def __init__(self) -> None:
        super().__init__(
            placeholder="Choose two registered players…",
            min_values=2,
            max_values=2,
            custom_id="rps_panel:tournament:matchup_select",
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if not interaction_is_admin(interaction):
            await interaction.response.send_message(
                "Creating matchups is admin-only.",
                ephemeral=True,
            )
            return
        cog = _resolve_rps_cog(interaction)
        if _tournament_here(cog, interaction) is None:
            await interaction.response.send_message(
                "Tournament is no longer active.",
                ephemeral=True,
            )
            return
        picks = [m for m in self.values if isinstance(m, discord.Member)]
        if len(picks) != 2 or picks[0].id == picks[1].id:
            await interaction.response.send_message(
                "Pick two different server members.",
                ephemeral=True,
            )
            return
        player1, player2 = picks
        if not await safe_defer(interaction, ephemeral=True, thinking=True):
            return
        await safe_followup(
            interaction,
            await cog.match_up(interaction.guild_id or 0, player1, player2),
            ephemeral=True,
        )


def _tournament_here(cog, interaction: discord.Interaction):
    """The running tournament of this server, or ``None``."""
    return getattr(cog, "tournaments", {}).get(interaction.guild_id)


def _make_rps_back_button(
    grandparent: BackTarget | None = None,
    mode: str = DEFAULT_VARIATION,
) -> BackToPanelButton:
    """Return a fresh "◀ Back to RPS" button for any RPS sub-view.

    Thin wrapper over the shared :class:`BackToPanelButton` helper —
    PR 7 extracted this back-button pattern from three sites in this
    file into ``views.games.common`` so other game panels can adopt
    the same shape.
    """
    return BackToPanelButton(
        label="◀ Back to RPS",
        custom_id="rps_panel:back",
        panel_builder=lambda author: RPSPanelView(author, mode),
        overview_builder=lambda: build_rps_overview_embed(mode),
        grandparent=grandparent,
    )


def _resolve_rps_cog(interaction: discord.Interaction):
    """Look up the RPS cog instance via the subsystem-registry mapping.

    Routes through ``cogs.help_cog._cog_for_subsystem`` so the lookup
    survives the PR-3 class rename (``RPSTournamentCog`` →
    ``RockPaperScissorsCog``) without hardcoding either string.
    """
    from cogs.help_cog import _cog_for_subsystem

    return _cog_for_subsystem(interaction.client, "rps_tournament")  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Main panel view
# ---------------------------------------------------------------------------


class _VariationSelect(discord.ui.Select):
    """Every variation; the choice counts for all buttons of the menu."""

    def __init__(self, mode: str) -> None:
        super().__init__(
            placeholder="Choose a variation…",
            options=[
                discord.SelectOption(
                    label=v.title,
                    value=v.key,
                    description=v.about,
                    emoji=v.emoji,
                    default=v.key == mode,
                )
                for v in VARIATIONS.values()
            ],
            custom_id="rps_panel:variation",
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view: RPSPanelView = self.view  # type: ignore[assignment]
        view.mode = self.values[0]
        for option in self.options:
            option.default = option.value == view.mode
        await interaction.response.edit_message(
            embed=build_rps_overview_embed(view.mode),
            view=view,
        )


class RPSPanelView(HubView):
    """The menu; it only starts what lives in :mod:`views.rps` and the cog."""

    SUBSYSTEM = "rps_tournament"

    def __init__(
        self,
        author: discord.Member | discord.User,
        mode: str = DEFAULT_VARIATION,
    ) -> None:
        super().__init__(author)
        self.mode = mode
        self.add_item(_VariationSelect(mode))

    @discord.ui.button(
        label="▶ Quick Play",
        style=discord.ButtonStyle.success,
        custom_id="rps_panel:quick_play",
        row=1,
    )
    async def btn_quick_play(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        view = _spawn_solo_view(interaction, 0, self.mode)
        await interaction.response.edit_message(
            embed=build_rps_solo_embed(0, self.mode),
            view=view,
        )
        view.message = interaction.message

    @discord.ui.button(
        label="💰 Bet Match",
        style=discord.ButtonStyle.primary,
        custom_id="rps_panel:bet_match",
        row=1,
    )
    async def btn_bet_match(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        back_target: BackTarget | None = getattr(self, "_back_target", None)
        bet_view = _RpsBetPresetView(
            interaction.user, back_target=back_target, mode=self.mode
        )
        await interaction.response.edit_message(
            embed=build_rps_bet_preset_embed(),
            view=bet_view,
        )

    @discord.ui.button(
        label="👤 Challenge Player",
        style=discord.ButtonStyle.primary,
        custom_id="rps_panel:challenge",
        row=1,
    )
    async def btn_challenge(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        back_target: BackTarget | None = getattr(self, "_back_target", None)
        select_view = _RpsChallengeSelectView(
            interaction.user, back_target=back_target, mode=self.mode
        )
        await interaction.response.edit_message(
            embed=build_rps_challenge_picker_embed(),
            view=select_view,
        )

    @discord.ui.button(
        label="🏆 Tournament",
        style=discord.ButtonStyle.primary,
        custom_id="rps_panel:tournament",
        row=2,
    )
    async def btn_tournament(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        cog = _resolve_rps_cog(interaction)
        is_admin = interaction_is_admin(interaction)
        tournament = _tournament_here(cog, interaction)
        registration_active = tournament is not None and tournament.stage == "sign_up"
        tournament_active = tournament is not None and not registration_active
        player_count = len(tournament.players) if tournament is not None else 0
        back_target: BackTarget | None = getattr(self, "_back_target", None)
        sub_view = _RpsTournamentSubView(
            interaction.user,
            is_admin=is_admin,
            registration_active=registration_active,
            tournament_active=tournament_active,
            back_target=back_target,
            mode=self.mode,
        )
        await interaction.response.edit_message(
            embed=build_rps_tournament_status_embed(
                is_admin=is_admin,
                registration_active=registration_active,
                tournament_active=tournament_active,
                player_count=player_count,
            ),
            view=sub_view,
        )

    @discord.ui.button(
        label="📖 Rules",
        style=discord.ButtonStyle.secondary,
        custom_id="rps_panel:rules",
        row=2,
    )
    async def btn_rules(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        await interaction.response.edit_message(
            embed=build_rps_rules_embed(self.mode),
            view=self,
        )


__all__ = [
    "RPSPanelView",
    "build_rps_overview_embed",
    "build_rps_rules_embed",
]
