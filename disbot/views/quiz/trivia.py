"""``!trivia``: one quiz question for everybody in the channel.

Nobody joins and nobody waits: whoever presses the right answer first gets the
points, and everybody has one try. The question, the points and the clean-up
after a restart are those of a group quiz.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

import discord

from core.runtime import tasks
from core.runtime.interaction_helpers import safe_defer, safe_followup
from services import quiz_service
from services import score_picture_service as pictures
from services.quiz.config import load_policy
from services.quiz.levels import NORMAL
from services.quiz.match import TRIVIA, Match
from services.quiz.names import LANGUAGES, languages, translated
from services.quiz.questions import RoundQuestion
from services.quiz.topics import label
from services.quiz_service import QuizError
from utils.discord_retry import DISCORD_ERRORS, retry_connection
from views.base import BaseView
from views.quiz.pictures import banner, edit_fields, picture_parts
from views.quiz.render import (
    NO_PINGS,
    QUIZ_COLOR,
    QUIZ_EMOJI,
    RIGHT_COLOR,
    WRONG_COLOR,
    AnswerButton,
    NamesButton,
    answer_text,
    names,
    relative,
    reveal_buttons,
)

logger = logging.getLogger("bot.views.quiz")

OPEN_SECONDS = 60

Running = dict[int, "Trivia"]  # by channel id


class Trivia:
    """One question, from the post to the answer."""

    def __init__(
        self,
        running: Running,
        channel: discord.abc.MessageableChannel,
        guild: discord.Guild,
        host: discord.Member | discord.User,
        topic: str,
    ) -> None:
        self.running = running
        self.channel = channel
        self.guild = guild
        self.host = host
        self.topic = topic
        self.question: RoundQuestion | None = None
        self.message: discord.Message | None = None
        self.picture: bytes | None = None
        self.tried: dict[int, int] = {}  # who picked what, in order
        self.match_id = 0
        self._is_open = True
        self._found = asyncio.Event()
        self._view: discord.ui.View | None = None

    async def post(self) -> None:
        """Ask it (raises QuizError with a text for the member)."""
        if self.channel.id in self.running:
            raise QuizError(
                "There is already a question in this channel. Try that one!"
            )
        perms = self.channel.permissions_for(self.guild.me)  # type: ignore[union-attr]
        can_send = (
            perms.send_messages_in_threads
            if isinstance(self.channel, discord.Thread)
            else perms.send_messages
        )
        if not (perms.view_channel and can_send and perms.embed_links):
            raise QuizError(
                "I need View Channel, Send Messages and Embed Links in this channel.",
            )
        self.running[self.channel.id] = self  # before the first await
        try:
            await self._post()
        except BaseException as exc:
            self._forget()
            if self.match_id:
                await quiz_service.cancel(self.match_id)
            if isinstance(exc, DISCORD_ERRORS):
                raise QuizError(
                    "Discord did not accept the message. Please try again.",
                ) from exc
            raise
        tasks.spawn("quiz:trivia", self._run())

    async def _post(self) -> None:
        policy = await load_policy(self.guild.id)
        drawn = await quiz_service.prepare(
            self.guild.id,
            [self.host.id],
            policy=policy,
            mode=TRIVIA,
            topic=self.topic,
            length=1,
        )
        question = self.question = drawn[0]
        if pictures.may_attach(self.channel, self.guild):
            shown = Match(TRIVIA, [question], [self.host.id], length=1)
            shown.open_round()
            self.picture = banner(shown, policy.style, "First right answer wins")
        self.match_id = await quiz_service.start_group(
            guild_id=self.guild.id,
            channel_id=self.channel.id,
            host_id=self.host.id,
            mode=TRIVIA,
            topic=question.question.topic,
        )
        self._view = _QuestionView(self, question)
        embed = self._question_embed(question)
        top, file = picture_parts(embed, self.picture)
        self.message = await self.channel.send(
            embeds=[top, embed] if top else [embed],
            view=self._view,
            allowed_mentions=NO_PINGS,
            **({"file": file} if file else {}),
        )
        await quiz_service.attach_message(self.match_id, self.message.id)

    def _forget(self) -> None:
        if self.running.get(self.channel.id) is self:
            del self.running[self.channel.id]

    async def _run(self) -> None:
        try:
            try:
                await asyncio.wait_for(self._found.wait(), timeout=OPEN_SECONDS)
            except asyncio.TimeoutError:
                pass
            self._is_open = False
            await self._close()
        except DISCORD_ERRORS as exc:
            logger.info("trivia: #%s lost its message: %s", self.match_id, exc)
        except Exception:  # noqa: BLE001 — the channel must be free again
            logger.exception("trivia: #%s broke off", self.match_id)
        finally:
            self._forget()

    async def _close(self) -> None:
        """Count it and show the answer."""
        question = self.question
        if question is None or self.message is None:
            return
        winner = None
        saved = True
        if self.tried:
            match = Match(TRIVIA, [question], self.tried, length=1)
            match.open_round()
            for user_id, option in self.tried.items():
                match.submit(user_id, 1, option)
            winner = next(iter(match.close_round().right), None)
            try:
                await quiz_service.record_group(self.match_id, self.guild.id, match)
            except Exception:  # noqa: BLE001 — still show the answer
                logger.exception("trivia: #%s was not stored", self.match_id)
                saved = False
        if not self.tried or not saved:
            await quiz_service.cancel(self.match_id)
        self._forget()  # the channel is free for the next question
        embed = self._answer_embed(question, winner, saved)
        old, self._view = self._view, _AnswerView(self, question)
        self._view.message = self.message  # type: ignore[attr-defined]
        message, view = self.message, self._view
        await retry_connection(
            lambda: message.edit(
                **edit_fields(embed, self.picture),
                view=view,
                allowed_mentions=NO_PINGS,
            ),
        )
        if old is not None:
            old.stop()

    # ------------------------------------------------------------- the screens

    def _question_embed(self, question: RoundQuestion) -> discord.Embed:
        ends = datetime.now(tz=timezone.utc) + timedelta(seconds=OPEN_SECONDS)
        embed = discord.Embed(
            title=f"{QUIZ_EMOJI} Trivia",
            description=(
                f"### {question.question.prompt}\n\n"
                "Everybody can answer, and everybody has **one try**.\n"
                f"⏳ {relative(ends)}"
            ),
            color=QUIZ_COLOR,
        )
        embed.set_footer(
            text=f"{label(question.question.topic)} · "
            f"The first right answer gets {NORMAL.points} points",
        )
        return embed

    def _answer_embed(
        self,
        question: RoundQuestion,
        winner: int | None,
        saved: bool,
    ) -> discord.Embed:
        lines = [f"### {question.question.prompt}", "", answer_text(question), ""]
        if winner is None:
            lines.append("Nobody had it this time.")
        else:
            points = f" +{NORMAL.points} points" if saved else ""
            lines.append(f"🏆 **<@{winner}> had it first!**{points}")
        missed = [user_id for user_id in self.tried if user_id != winner]
        if missed:
            lines.append(f"❌ {names(missed)}")
        if not saved:
            lines.append("-# This result could not be saved.")
        embed = discord.Embed(
            title=f"{QUIZ_EMOJI} Trivia",
            description="\n".join(lines),
            color=WRONG_COLOR if winner is None else RIGHT_COLOR,
        )
        embed.set_footer(text=f"{label(question.question.topic)} · More: !quiz")
        return embed

    # ------------------------------------------------------------- the presses

    async def answer(
        self,
        interaction: discord.Interaction,
        _round: int,
        option: int,
    ) -> None:
        question, user_id = self.question, interaction.user.id
        if question is None or not self._is_open or self._found.is_set():
            await safe_followup(
                interaction, "Too late, this question is closed.", ephemeral=True
            )
            return
        if user_id in self.tried:
            await safe_followup(
                interaction,
                "You had your one try. The answer comes soon!",
                ephemeral=True,
            )
            return
        self.tried[user_id] = option  # no await before this: first is first
        if option == question.correct:
            self._found.set()
            await safe_defer(interaction)
            return
        await safe_followup(
            interaction,
            f"❌ It is not **{question.options[option]}**. The answer comes when "
            "somebody has it, or when the time is up.",
            ephemeral=True,
        )

    async def show_names(self, interaction: discord.Interaction, language: str) -> None:
        """The question with other names, for who asked."""
        question = self.question
        if question is None:
            await safe_defer(interaction)
            return
        shown = translated(question, language)
        lines = [f"🔤 **{LANGUAGES[language]} names**", f"### {shown.question.prompt}"]
        for original, other in zip(question.options, shown.options, strict=True):
            lines.append(
                f"• {original} → **{other}**"
                if other != original
                else f"• **{other}**",
            )
        await safe_followup(interaction, "\n".join(lines), ephemeral=True)


class _QuestionView(BaseView):
    """The answers, for everybody."""

    STANDARD_NAV = False

    def __init__(self, trivia: Trivia, question: RoundQuestion) -> None:
        super().__init__(trivia.host, public=True, timeout=OPEN_SECONDS + 60)
        for option, text in enumerate(question.options):
            self.add_item(AnswerButton(text, option, 1, trivia.answer))
        for language in languages(question):
            self.add_item(NamesButton(language, trivia.show_names, row=2))

    async def on_timeout(self) -> None:
        """The question's own task draws the next screen."""


class _AnswerView(BaseView):
    """The answer in green, and a button for another question."""

    STANDARD_NAV = False  # a public message: the menus are private pages

    def __init__(self, trivia: Trivia, question: RoundQuestion) -> None:
        super().__init__(trivia.host, public=True, timeout=600)
        self.trivia = trivia
        self._used = False
        for button in reveal_buttons(question):
            self.add_item(button)

    @discord.ui.button(
        label="Another one",
        emoji="🔁",
        style=discord.ButtonStyle.primary,
        row=2,
    )
    async def again(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        used, self._used = self._used, True
        await safe_defer(interaction)
        if used:
            return
        old = self.trivia
        try:
            await Trivia(
                old.running,
                old.channel,
                old.guild,
                interaction.user,
                old.topic,
            ).post()
        except QuizError as exc:
            self._used = False
            await safe_followup(interaction, f"❌ {exc}", ephemeral=True)
            return
        # One button for one question; the answer itself stays.
        self.remove_item(button)
        self.stop()
        try:
            await interaction.edit_original_response(view=self)
        except DISCORD_ERRORS as exc:
            logger.debug("trivia: the old button stayed: %s", exc)


__all__ = ["OPEN_SECONDS", "Running", "Trivia"]
