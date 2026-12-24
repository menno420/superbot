"""The screens of an endless run of duels against the bot.

Choose a level, fight, a short break after every duel, the result. The rules
are in :mod:`services.duel_run`, the fight itself is :mod:`services.fights`.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from time import monotonic
from typing import Any

import discord

from core.runtime.interaction_helpers import safe_defer
from services import character_service, game_run_service, quiz_service
from services import score_picture_service as pictures
from services.duel_run import TURN_SECONDS, DuelRun
from services.fights.duel import Duel, DuelError, Duelist
from services.quiz.levels import LEVELS, Level
from utils.discord_retry import DISCORD_ERRORS, retry_connection
from utils.score_pictures import render_quiz_result
from utils.ui_constants import GAME_COLOR
from views.base import BaseView, HubView
from views.games.fight_screen import add_moves, bar, paint_moves, side
from views.quiz.pictures import edit_fields

logger = logging.getLogger("bot.views.games.deathmatch_run")

_GAME = game_run_service.DEATHMATCH
_SCENE = "forge"
_BREAK_SECONDS = 180
_LOOK_SECONDS = 1.5  # before Play again works


@dataclass
class _Run:
    """What the screens of one run share."""

    user: discord.Member | discord.User
    bot: Any
    guild_id: int
    rules: DuelRun
    style: str
    record: int  # the best one before this run
    press: discord.Interaction
    me: Duelist
    duel: Duel | None = None
    saved: bool = True

    async def draw(
        self,
        embed: discord.Embed,
        view: discord.ui.View,
        picture: bytes | None = None,
    ) -> None:
        """Private messages can only be edited through the last press."""
        press = self.press
        try:
            await retry_connection(
                lambda: press.edit_original_response(
                    **edit_fields(embed, picture),
                    view=view,
                ),
            )
        except DISCORD_ERRORS as exc:
            logger.info("duels: the screen could not be updated: %s", exc)

    # ----------------------------------------------------------- the screens

    async def fight(self) -> None:
        """A new opponent, or the same one again after a loss."""
        self.duel = self.rules.duel(self.me, self.bot.id)
        await self.show_fight(_FightView(self))

    async def show_fight(self, view: _FightView) -> None:
        duel, rules = self.duel, self.rules
        assert duel is not None  # noqa: S101 — fight() made it
        me, other = duel.fighters
        paint_moves(view, duel, me.key)
        ends = datetime.now(tz=timezone.utc) + timedelta(seconds=rules.seconds)
        text = [
            side(duel, self.me),
            f"**Opponent {rules.beaten + 1}**\n{bar(other.health, other.most)}",
            "",
            *(duel.lines or ["Your move!"]),
            *self._warning(),
            "",
            f"{_hearts(rules)} · 🏆 {rules.beaten} beaten",
            f"⏳ <t:{int(ends.timestamp())}:R>",
        ]
        color = discord.Color.orange() if rules.mood.winding_up else GAME_COLOR
        await self.draw(_embed(rules.level, text, color), view)

    def _warning(self) -> list[str]:
        mood = self.rules.mood
        if mood.winding_up:
            return ["", "⚠️ **A big hit is coming!** Defend stops it."]
        if mood.guarding:
            return ["", "🛡️ **It raises its guard.** Only a Trick gets past."]
        return []

    async def settle(self, won: bool, note: str = "") -> None:
        """A duel is over: the break, or the end of the run."""
        rules, number = self.rules, self.rules.beaten + 1
        rules.settle(won)
        if won:
            self.saved = await game_run_service.keep_best(
                self.guild_id,
                self.user.id,
                _GAME,
                rules.level,
                rules.beaten,
            )
        if rules.is_over:
            await self.finish(note or f"💀 Opponent {number} was too strong.")
            return
        if won:
            last = [
                f"🏆 **You beat opponent {number}!**",
                f"Opponent {number + 1} is a bit stronger. You start healthy again.",
            ]
        else:
            last = [
                note or f"💀 **Opponent {number} beat you.**",
                "That costs a life. You can try the same opponent again.",
            ]
        text = [
            *(self.duel.lines if self.duel and not note else []),
            "",
            *last,
            "",
            f"{_hearts(rules)} · 🏆 {rules.beaten} beaten",
        ]
        color = discord.Color.green() if won else discord.Color.red()
        await self.draw(_embed(rules.level, text, color), _BreakView(self, won))

    async def finish(self, note: str) -> None:
        level, beaten = self.rules.level, self.rules.beaten
        text = [note, "", f"### {beaten} beaten"]
        if beaten and self.guild_id:
            text.append(
                game_run_service.record_line(level, beaten, self.record, "beaten")
                if self.saved
                else "-# This result could not be saved.",
            )
        elif self.record:
            text.append(f"Your record on {level.label}: {self.record} beaten")
        picture = None
        scene = pictures.scene_for(self.style, _SCENE)
        if scene is not None and beaten:
            face = await pictures.avatar(self.user)
            picture = await pictures.draw(
                lambda: render_quiz_result(
                    self.user.display_name,
                    f"{beaten} beaten",
                    f"Endless duels · {level.label}",
                    scene,
                    avatar=face,
                ),
            )
        await self.draw(
            _embed(level, text, discord.Color.gold()),
            _ResultView(self),
            picture,
        )


def _hearts(rules: DuelRun) -> str:
    return "❤️" * rules.lives + "🖤" * (rules.level.lives - rules.lives)


def _embed(level: Level, lines: list[str], color: discord.Color) -> discord.Embed:
    return discord.Embed(
        title=f"🏃 Endless duels · {level.emoji} {level.label}",
        description="\n".join(lines),
        color=color,
    )


async def _start(interaction: discord.Interaction, level: Level) -> None:
    """Begin a run on the message the button is on."""
    guild_id = interaction.guild_id or 0
    records = await game_run_service.best(guild_id, interaction.user.id, _GAME)
    style = (
        await pictures.load_style(guild_id)
        if pictures.may_attach(interaction.channel, interaction.guild)
        else pictures.NONE
    )
    run = _Run(
        interaction.user,
        interaction.client.user,
        guild_id,
        DuelRun(level),
        style,
        records.get(level.key, 0),
        interaction,
        # Your character comes along; gear and stats stay home.
        await character_service.duelist(
            guild_id,
            interaction.user.id,
            interaction.user.display_name,
            own=False,
        ),
    )
    await run.fight()


async def open_setup(interaction: discord.Interaction) -> None:
    """The page to choose a level, on the message the button is on."""
    if not await safe_defer(interaction):
        return
    guild_id, user = interaction.guild_id or 0, interaction.user
    view = DuelRunSetupView(
        user,
        await quiz_service.saved_level(guild_id, user.id),
        await game_run_service.best(guild_id, user.id, _GAME),
    )
    view.message = interaction.message
    await view.redraw(interaction)


class DuelRunSetupView(HubView):
    """One line says what a level means; three buttons choose it."""

    SUBSYSTEM = "deathmatch"

    def __init__(
        self,
        author: discord.Member | discord.User,
        level: Level,
        records: dict[int, int],
    ) -> None:
        super().__init__(author)
        self.level = level
        self.records = records
        self._starting = False
        self._levels = [_LevelButton(self, each) for each in LEVELS.values()]
        for button in self._levels:
            self.add_item(button)
        self._mark()

    def _mark(self) -> None:
        for button in self._levels:
            chosen = button.level is self.level
            button.disabled = chosen
            button.style = (
                discord.ButtonStyle.primary if chosen else discord.ButtonStyle.secondary
            )

    def build_embed(self) -> discord.Embed:
        level = self.level
        best = self.records.get(level.key)
        lines = [
            "Fight the bot again and again, until your lives are gone. Every "
            "opponent is a bit stronger.",
            "",
            "⚠️ Does the bot wind up for a big hit? Then **Defend** stops it.",
            "🛡️ Does it raise its guard? Then only a **Trick** gets past.",
            "",
            f"{level.emoji} **{level.label}** · {level.seconds(TURN_SECONDS)} seconds "
            f"per turn · {level.lives} lives",
        ]
        if best:
            lines.append(f"🥇 Your record: {best} beaten")
        lines.append(
            "-# Everybody starts equal here: gear, stats and skills do not count, only the "
            "special move of your character."
        )
        return discord.Embed(
            title="🏃 Endless duels",
            description="\n".join(lines),
            color=GAME_COLOR,
        )

    async def choose(self, interaction: discord.Interaction, level: Level) -> None:
        self.level = level
        self._mark()
        await safe_defer(interaction)
        await self.redraw(interaction)

    async def redraw(self, interaction: discord.Interaction) -> None:
        try:
            await interaction.edit_original_response(
                embed=self.build_embed(),
                attachments=[],
                view=self,
            )
        except DISCORD_ERRORS as exc:
            logger.info("duels: the menu could not be updated: %s", exc)

    @discord.ui.button(
        label="Start",
        emoji="▶️",
        style=discord.ButtonStyle.success,
        row=1,
    )
    async def start(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        if self._starting or self.is_finished():
            await safe_defer(interaction)
            return
        self._starting = True  # before the first await: two presses start one run
        if not await safe_defer(interaction):
            self._starting = False  # Discord refused this press; the next may work
            return
        self.stop()
        await quiz_service.save_level(
            interaction.guild_id or 0,
            interaction.user.id,
            self.level,
        )
        await _start(interaction, self.level)


class _LevelButton(discord.ui.Button):
    def __init__(self, setup: DuelRunSetupView, level: Level) -> None:
        super().__init__(label=level.label, emoji=level.emoji, row=0)
        self.setup = setup
        self.level = level

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.setup.choose(interaction, self.level)


class _FightView(BaseView):
    """One duel. Its timeout is the clock of a turn: a press starts it anew."""

    STANDARD_NAV = False

    def __init__(self, run: _Run) -> None:
        super().__init__(run.user, timeout=run.rules.seconds)
        self.run = run
        self._busy = False
        self._over = False
        add_moves(self, self._move)

    async def _move(self, interaction: discord.Interaction, move: str) -> None:
        # A double click must not play a turn nobody saw.
        if self._over or self._busy:
            await safe_defer(interaction)
            return
        self._busy = True
        run, duel = self.run, self.run.duel
        assert duel is not None  # noqa: S101 — a fight is on the screen
        try:
            try:
                run.rules.turn(duel, move)
            except DuelError:  # an old picture; the new one shows it resting
                await safe_defer(interaction)
                return
            self._over = duel.is_over
            await safe_defer(interaction)
            run.press = interaction
            if self._over:
                self.stop()
                await run.settle(won=duel.winner == run.me.key)
            else:
                await run.show_fight(self)
        finally:
            self._busy = False

    @discord.ui.button(label="Stop", style=discord.ButtonStyle.secondary, row=1)
    async def stop_run(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        await safe_defer(interaction)
        if self._over:
            return
        self._over = True
        self.stop()
        self.run.press = interaction
        await self.run.finish("You stopped.")

    async def on_timeout(self) -> None:
        if self._over:
            return
        self._over = True
        await self.run.settle(won=False, note="⌛ **Too slow!**")


class _BreakView(BaseView):
    """Between two duels; there is no hurry here."""

    STANDARD_NAV = False

    def __init__(self, run: _Run, won: bool) -> None:
        super().__init__(run.user, timeout=_BREAK_SECONDS)
        self.run = run
        self._used = False
        if not won:
            self.next.label = "Try again"

    async def _once(self, interaction: discord.Interaction) -> bool:
        used, self._used = self._used, True
        await safe_defer(interaction)
        if used:
            return False
        self.stop()
        self.run.press = interaction
        return True

    # Stop comes first: under a fight it is the only button of the last row, and
    # chat is lined up at the bottom. A double click on Next lands beside it.
    @discord.ui.button(label="Stop", style=discord.ButtonStyle.secondary)
    async def stop_run(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        if await self._once(interaction):
            await self.run.finish("You stopped.")

    @discord.ui.button(
        label="Next opponent",
        emoji="▶️",
        style=discord.ButtonStyle.success,
    )
    async def next(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        if await self._once(interaction):
            await self.run.fight()

    async def on_timeout(self) -> None:
        if not self._used:
            self._used = True
            await self.run.finish("The run stopped because nothing happened.")


class _ResultView(HubView):
    SUBSYSTEM = "deathmatch"

    def __init__(self, run: _Run) -> None:
        super().__init__(run.user)
        self.run = run
        self._shown = monotonic()
        self._starting = False

    async def on_timeout(self) -> None:
        """The score stays; only the buttons close."""
        if self.lost_message(self.run.press.message):
            return
        for item in self.children:
            item.disabled = True  # type: ignore[attr-defined]
        try:
            await self.run.press.edit_original_response(view=self)
        except DISCORD_ERRORS as exc:
            logger.debug("duels: the buttons could not be closed: %s", exc)

    @discord.ui.button(
        label="Play again",
        emoji="🔁",
        style=discord.ButtonStyle.success,
        row=0,
    )
    async def again(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        # A quick press is meant for Attack, which was in this place just now.
        look = monotonic() - self._shown < _LOOK_SECONDS
        if look or self._starting or self.is_finished():
            await safe_defer(interaction)
            return
        self._starting = True  # before the first await: two presses start one run
        if not await safe_defer(interaction):
            self._starting = False
            return
        self.stop()
        await _start(interaction, self.run.rules.level)

    @discord.ui.button(
        label="Other level",
        emoji="🎚️",
        style=discord.ButtonStyle.secondary,
        row=0,
    )
    async def other(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        if self._starting or self.is_finished():
            await safe_defer(interaction)
            return
        self.stop()
        await open_setup(interaction)


__all__ = ["DuelRunSetupView", "open_setup"]
