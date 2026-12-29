"""Playing alone: one message that shows the question, the answer, the result.

The view only asks the :class:`~services.quiz.match.Match` and draws what it
says. A press and the clock can arrive together; whichever closes the round
first (without an ``await`` in between) settles it, and the other is ignored.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Coroutine
from datetime import datetime, timedelta, timezone
from typing import Any

import discord

from core.runtime import tasks
from core.runtime.interaction_helpers import safe_defer
from services import game_run_service, quiz_service
from services import score_picture_service as pictures
from services.quiz.community import as_markdown
from services.quiz.levels import NAMES, NORMAL, Level
from services.quiz.match import Match, Mode, Submit
from services.quiz.names import languages, translated
from services.quiz.questions import RoundQuestion
from utils.discord_retry import DISCORD_ERRORS, retry_connection
from views.base import BaseView
from views.quiz.pictures import banner, edit_fields, solo_result
from views.quiz.render import (
    RIGHT_COLOR,
    WRONG_COLOR,
    AnswerButton,
    NamesButton,
    RemoveButton,
    answer_name,
    answer_text,
    cleared_text,
    hearts,
    helps_left,
    plural,
    question_embed,
    relative,
    reveal_buttons,
    solo_result_embed,
)

logger = logging.getLogger("bot.views.quiz")

# Discord needs a moment to show the question and to deliver the press.
GRACE_SECONDS = 1.0


class SoloQuizView(BaseView):
    """One solo quiz, from the first question to the result."""

    SUBSYSTEM = "quiz"
    STANDARD_NAV = False  # nothing to click by accident next to the answers

    def __init__(
        self,
        author: discord.Member | discord.User,
        *,
        guild_id: int,
        topic: str,
        mode: Mode,
        length: int,
        level: Level = NORMAL,
        seconds: int,
        questions: list[RoundQuestion],
        style: str = pictures.NONE,
    ) -> None:
        super().__init__(author, timeout=180)
        self.author = author
        self.guild_id = guild_id
        self.topic = topic
        self.mode = mode
        self.length = length
        self.level = level
        self.stopped_early = False
        # What "Play again" starts; practising mistakes goes back to the quiz.
        self.again = {
            "topic": topic,
            "mode": mode.key,
            "length": length,
            "level": level,
        }
        self.seconds = seconds
        self.match = Match(mode, questions, [author.id], length=length, level=level)
        self.mistakes: list[RoundQuestion] = []
        self.finished = False
        self.style = style
        self.picture: bytes | None = None  # belongs to the screen of now
        self.language: str | None = None  # of the names; None is the original
        self._above = ""
        self._deadline: datetime | None = None  # of the question that is open
        self._marks: list[bool | None] = []
        self._last: discord.Interaction | None = None
        self._clock: asyncio.Task | None = None
        self._ends: datetime | None = None  # the one clock of a sprint
        self._draw_lock = asyncio.Lock()

    # -------------------------------------------------------------- the screen

    def first_screen(self) -> discord.Embed:
        """Open the first question; the caller sends it with this view."""
        if self.mode.total_seconds:
            self._ends = _now() + timedelta(
                seconds=self.mode.total_seconds + GRACE_SECONDS,
            )
        embed = self._ask()
        if embed is None:  # prepare() never hands over an empty list
            raise RuntimeError("a quiz needs at least one question")
        return embed

    def _ask(self, above: str = "") -> discord.Embed | None:
        """Open the next round and lay out its buttons; ``None`` at the end."""
        question = self.match.open_round()
        if question is None:
            return None
        if self.match.helps.limit is not None:
            self.language = None  # other names are asked for per question
        self._draw_banner(asking=True)
        deadline = self._ends
        if self.mode.timed:
            deadline = _now() + timedelta(seconds=self.seconds + GRACE_SECONDS)
        if deadline is not None:
            self._start_clock(self.match.asked, deadline)
        self._above = above or cleared_text(self.match)
        self._deadline = deadline
        return self._question_screen()

    def _question_screen(self) -> discord.Embed:
        """The open question and its buttons, with the names as chosen."""
        question = self.match.current
        shown = translated(question, self.language)
        helps, me, number = self.match.helps, self._author.id, self.match.asked
        removed = helps.removed(me, number)
        self.clear_items()
        for option, text in enumerate(shown.options):
            button = AnswerButton(text, option, self.match.asked, self._answer)
            if option == removed:
                button.disabled = True
                button.style = discord.ButtonStyle.secondary
                button.emoji = "✂️"
            self.add_item(button)
        # Chat is lined up at the bottom, so the last row stays where Next was:
        # only Stop is there, and a double click on Next does not cost a help.
        self.add_item(_StopButton(self, row=3))
        if helps.limit == 0:
            return self._question_text(shown)
        self.add_item(
            RemoveButton(
                self.remove_wrong,
                row=2,
                disabled=removed is not None or helps.left(me) == 0,
            ),
        )
        for language in languages(question):
            self.add_item(
                NamesButton(
                    language,
                    self.switch_names,
                    row=2,
                    shown=language == self.language,
                    disabled=(helps.left(me) == 0 and not helps.has(me, number, NAMES)),
                ),
            )
        return self._question_text(shown)

    def _question_text(self, shown: RoundQuestion) -> discord.Embed:
        return question_embed(
            self.match,
            deadline=self._deadline,
            status=self._status(),
            above=self._above,
            shown=shown,
        )

    async def switch_names(
        self, interaction: discord.Interaction, language: str
    ) -> None:
        """Other names, or the original ones again."""
        number, me = self.match.asked, self._author.id
        if self.match.is_open and self.match.helps.take(me, number, NAMES):
            self.language = None if language == self.language else language
        await self._redraw_question(interaction, number)

    async def remove_wrong(self, interaction: discord.Interaction) -> None:
        """Cross out one wrong answer."""
        number = self.match.asked
        if self.match.is_open:
            self.match.helps.remove(self._author.id, number, self.match.current)
        await self._redraw_question(interaction, number)

    async def _redraw_question(
        self, interaction: discord.Interaction, number: int
    ) -> None:
        await safe_defer(interaction)
        self._last = interaction
        # The round may have closed meanwhile: never paint over its answer.
        if self.match.is_open and self.match.asked == number:
            await self._draw(self._question_screen())

    def _draw_banner(self, *, asking: bool = False) -> None:
        """The picture of this round. A sprint has none: it would cost time."""
        self.picture = None
        if self.mode.total_seconds:
            return
        player = self.match.players[self._author.id]
        parts = [f"{player.correct} right"]
        if self.match.lives:
            parts.append(plural(player.lives, "life left", "lives left"))
        if player.streak >= 3:
            parts.append(f"{player.streak} in a row")
        self.picture = banner(
            self.match,
            self.style,
            " · ".join(parts),
            marks=[*self._marks, None] if asking else self._marks,
        )

    def _status(self) -> list[str]:
        player = self.match.players[self._author.id]
        parts = [f"✅ {player.correct}"]
        if self.match.lives:
            parts.append(hearts(player, self.match.lives))
        if player.streak >= 3:
            parts.append(f"🔥 {player.streak} in a row")
        if self.match.helps.limit:
            parts.append(f"🛟 {helps_left(self.match, player.user_id)}".rstrip("."))
        return [" · ".join(parts)]

    async def _draw(self, embed: discord.Embed) -> None:
        """Put the current state on the message.

        A private message can only be edited through an interaction, so the
        last press is kept; a normal message before the first press has none.
        """
        press, message, picture = self._last, self.message, self.picture

        async def _edit() -> None:
            if press is not None:
                await press.edit_original_response(
                    **edit_fields(embed, picture), view=self
                )
            elif message is not None:
                await message.edit(**edit_fields(embed, picture), view=self)

        async with self._draw_lock:  # in order, also when one is tried again
            try:
                await retry_connection(_edit)
            except DISCORD_ERRORS as exc:
                logger.info("quiz: solo screen could not be updated: %s", exc)

    # --------------------------------------------------------------- the clock

    def _start_clock(self, number: int, deadline: datetime) -> None:
        self._stop_clock()

        async def _run_out() -> None:
            await asyncio.sleep(max(0.0, (deadline - _now()).total_seconds()))
            if not self.match.is_open or self.match.asked != number:
                return
            if self.mode.total_seconds:
                self.match.stop()  # the last question had no fair chance
                await self._finish("⏱️ Time is up!")
            else:
                await self._settle(chosen=None)

        self._clock = tasks.spawn("quiz:solo_clock", _run_out())

    def _stop_clock(self) -> None:
        clock, self._clock = self._clock, None
        tasks.cancel_other(clock)

    # ------------------------------------------------------------- the answers

    async def _answer(
        self,
        interaction: discord.Interaction,
        round_number: int,
        option: int,
    ) -> None:
        accepted = (
            self.match.submit(interaction.user.id, round_number, option)
            is Submit.ACCEPTED
        )
        settle = self._settle(chosen=option) if accepted else None
        await safe_defer(interaction)
        self._last = interaction
        if settle is not None:
            await settle

    def _settle(self, chosen: int | None) -> Coroutine[Any, Any, None]:
        """Close the round now; the returned coroutine draws the outcome."""
        self._stop_clock()
        result = self.match.close_round()
        right = bool(result.right)
        self._marks.append(right)
        if not right:
            self.mistakes.append(result.question)
        return self._show_outcome(result.question, right, chosen)

    async def _show_outcome(
        self,
        question: RoundQuestion,
        right: bool,
        chosen: int | None,
    ) -> None:
        if right:
            verdict = "✅ **Right!**"
        elif chosen is None:
            verdict = "⌛ **Too late.**"
        else:
            verdict = "❌ **Not quite.**"
        question = translated(question, self.language)
        if self.mode.total_seconds:  # a sprint goes straight on
            above = verdict if right else f"❌ It was {answer_name(question)}."
            embed = self._ask(above=above)
            if embed is None:
                await self._finish("You answered everything!")
            else:
                await self._draw(embed)
            return
        self._draw_banner()
        self.clear_items()
        for button in reveal_buttons(question, chosen):
            self.add_item(button)
        out = self.match.lives and not self.match.players[self._author.id].lives
        # Stop keeps its place on every screen: a double click on Next must not
        # land on it.
        if not out:
            self.add_item(_StopButton(self))
        self.add_item(_NextButton(self, "See the result" if out else "Next"))
        ending = []
        if out:
            ending = ["", "💔 That was your last life."]
        elif self.level.pause and self.mode.timed:
            moment = self._go_on_after(self.level.pause)
            ending = ["", f"⏳ Next question {relative(moment)}"]
        await self._draw(
            discord.Embed(
                title=f"🧠 Question {self.match.asked}",
                description="\n".join(
                    [
                        f"### {as_markdown(question.question.topic, question.question.prompt)}",
                        "",
                        verdict,
                        answer_text(question),
                        "",
                        *self._status(),
                        *ending,
                    ],
                ),
                color=RIGHT_COLOR if right else WRONG_COLOR,
            ),
        )

    def _go_on_after(self, seconds: int) -> datetime:
        """Ask the next question by itself; Next does it sooner."""
        number, moment = self.match.asked, _now() + timedelta(seconds=seconds)

        async def _go_on() -> None:
            await asyncio.sleep(seconds)
            if self.finished or self.match.is_open or self.match.asked != number:
                return
            embed = self._ask()
            if embed is None:
                await self._finish()
            else:
                await self._draw(embed)

        self._clock = tasks.spawn("quiz:solo_clock", _go_on())
        return moment

    async def next_question(self, interaction: discord.Interaction) -> None:
        # Two quick presses: the first opens the round, the second finds it open.
        embed = None if self.match.is_open or self.finished else self._ask()
        is_over = embed is None and not self.match.is_open
        await safe_defer(interaction)
        self._last = interaction
        if embed is not None:
            await self._draw(embed)
        elif is_over:
            await self._finish()

    async def stop_early(self, interaction: discord.Interaction) -> None:
        self.stopped_early = True
        self.match.stop()
        await safe_defer(interaction)
        self._last = interaction
        await self._finish("You stopped early.")

    # ----------------------------------------------------------------- the end

    async def _finish(self, note: str = "") -> None:
        if self.finished:
            return
        self.finished = True
        self._stop_clock()
        if self.match.ran_out:
            note = "🎉 You answered every question there is!"
        xp_lines = await self._record_lines()
        # Stopped before the first answer: there is nothing to keep.
        if self.match.players[self._author.id].asked:
            try:
                awards = await quiz_service.record_solo(
                    self.guild_id,
                    self.topic,
                    self.match,
                )
                for award in awards:
                    xp_lines.append(f"✨ +{award.amount} game XP")
                    if award.leveled_up:
                        xp_lines.append(award.note)
            except Exception:  # noqa: BLE001 — still show the score
                logger.exception("quiz: solo result could not be stored")
                xp_lines.append("-# This result could not be saved.")
        embed = solo_result_embed(
            self.match,
            self.topic,
            self.mistakes,
            note=note,
            xp_lines=xp_lines,
        )
        self.picture = await solo_result(
            self._author,
            self.match,
            self.topic,
            self.style,
            self._marks,
        )
        self.clear_items()
        from views.quiz.menu import add_after_quiz_buttons

        add_after_quiz_buttons(self)
        await self._draw(embed)

    async def _record_lines(self) -> list[str]:
        """How an endless run compares with this member's best one before it."""
        right = self.match.players[self._author.id].correct
        if not self.mode.endless or not right:
            return []
        try:
            runs = await quiz_service.best_runs(self.guild_id, self._author.id)
        except Exception:  # noqa: BLE001 — the score itself is still shown
            logger.warning("quiz: could not read the records", exc_info=True)
            return []
        best = runs.get(self.level.key, 0)
        return [game_run_service.record_line(self.level, right, best, "right")]

    async def on_timeout(self) -> None:
        """Nobody pressed anything for three minutes."""
        if not self.finished:
            self.match.stop()
            await self._finish("The quiz stopped because nothing happened.")
        if self.lost_message(self._last.message if self._last else self.message):
            return
        for item in self.children:
            item.disabled = True  # type: ignore[attr-defined]
        async with self._draw_lock:
            try:
                if self._last is not None:
                    await self._last.edit_original_response(view=self)
                elif self.message is not None:
                    await self.message.edit(view=self)
            except DISCORD_ERRORS as exc:
                logger.debug("quiz: solo buttons could not be closed: %s", exc)


class _NextButton(discord.ui.Button):
    def __init__(self, quiz: SoloQuizView, label: str = "Next") -> None:
        super().__init__(label=label, emoji="▶️", row=2)
        self.style = discord.ButtonStyle.primary
        self.quiz = quiz

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.quiz.next_question(interaction)


class _StopButton(discord.ui.Button):
    def __init__(self, quiz: SoloQuizView, *, row: int = 2) -> None:
        super().__init__(label="Stop", style=discord.ButtonStyle.secondary, row=row)
        self.quiz = quiz

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.quiz.stop_early(interaction)


def _now() -> datetime:
    return datetime.now(tz=timezone.utc)
