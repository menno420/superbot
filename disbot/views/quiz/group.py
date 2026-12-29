"""Playing together: a duel, or a quiz the whole channel can join.

:class:`GroupQuiz` runs one quiz as one managed task and one message: first the
players gather, then each question is asked, closed and explained, then the
result. Everybody answers the same question at the same time; what somebody
picked is only told to them, and the right answer is shown when the round ends.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import discord

from core.runtime import resources, tasks
from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from core.runtime.permission_checks import member_has_perms_or_owner
from services import quiz_service
from services import score_picture_service as pictures
from services.quiz.community import is_community
from services.quiz.config import (
    DEFAULT_QUESTION_SECONDS,
    MAX_GROUP_QUIZZES,
    MAX_PLAYERS,
    MIN_PLAYERS,
)
from services.quiz.levels import NAMES, NORMAL, Level
from services.quiz.match import Match, Mode, Submit
from services.quiz.names import languages, translated
from services.quiz.questions import RoundQuestion
from services.quiz.topics import label, markdown_label
from services.quiz_service import QuizError
from utils.discord_retry import DISCORD_ERRORS, retry_connection
from views.base import BaseView
from views.quiz.pictures import banner, edit_fields, group_result, picture_parts
from views.quiz.render import (
    NO_PINGS,
    QUIZ_COLOR,
    QUIZ_EMOJI,
    AnswerButton,
    NamesButton,
    RemoveButton,
    cleared_text,
    group_result_embed,
    help_text,
    level_text,
    mode_text,
    names,
    plural,
    question_embed,
    relative,
    reveal_buttons,
    round_embed,
)

logger = logging.getLogger("bot.views.quiz")

LOBBY_SECONDS = 60
CHALLENGE_SECONDS = 120
REVEAL_SECONDS = 6.0
GRACE_SECONDS = 1.0
MAX_SILENT_ROUNDS = 3
_COUNT_DELAY_SECONDS = 1.5


def is_quiz_staff(user: object) -> bool:
    """Who may start, stop and schedule quizzes for others."""
    return member_has_perms_or_owner(user, manage_channels=True)


@dataclass(frozen=True)
class _Copy:
    """One player's private copy of the question."""

    message: discord.Message
    language: str | None


class GroupQuiz:
    """One quiz with several players, from invitation to result."""

    def __init__(
        self,
        cog: Any,
        channel: discord.abc.MessageableChannel,
        guild: discord.Guild,
        host: discord.Member | discord.User,
        *,
        topic: str,
        mode: Mode,
        length: int,
        level: Level = NORMAL,
        opponent: discord.Member | None = None,
        wait_seconds: int = LOBBY_SECONDS,
        planned: bool = False,
    ) -> None:
        self.cog = cog
        self.channel = channel
        self.guild = guild
        self.host = host
        self.topic = topic
        self.mode = mode
        self.length = length
        self.level = level
        self.seconds = DEFAULT_QUESTION_SECONDS  # on Normal; open() reads it
        self.opponent = opponent
        self.wait_seconds = CHALLENGE_SECONDS if opponent else wait_seconds
        self.planned = planned  # started by the clock: the host is not a player yet
        self.player_ids: list[int] = [] if planned else [host.id]
        self.match_id = 0
        self.match: Match | None = None
        self.message: discord.Message | None = None
        self.starts_at = _now() + timedelta(seconds=self.wait_seconds)
        self.stopped_by: str | None = None
        self._is_stored = False
        self._gathered = asyncio.Event()
        self._round_done = asyncio.Event()
        self._called_off = asyncio.Event()
        self._view: discord.ui.View | None = None
        self._edit_lock = asyncio.Lock()
        self._count_pending = False
        self._deadline = _now()
        self._acks: dict[int, discord.Interaction] = {}
        self._copies: dict[int, _Copy] = {}  # by player: help is private
        self.style = pictures.NONE  # until the quiz starts
        self._marks: list[bool | None] = []  # per round: did anybody have it
        self._top: discord.Embed | None = None  # the picture on the screen now

    # --------------------------------------------------------------- the start

    async def open(self) -> discord.Message:
        """Post the invitation and start the quiz's task (raises QuizError)."""
        self._check_place()
        self.cog.quizzes[self.channel.id] = self  # before the first await
        try:
            self.seconds = (await self.cog.policy(self.guild.id)).question_seconds
            self.match_id = await quiz_service.start_group(
                guild_id=self.guild.id,
                channel_id=self.channel.id,
                host_id=self.host.id,
                mode=self.mode,
                topic=self.topic,
                level=self.level,
            )
            self._view = (
                ChallengeView(self, self.opponent) if self.opponent else LobbyView(self)
            )
            # Only the person who is challenged gets a ping.
            self.message = await self.channel.send(
                content=self.opponent.mention if self.opponent else None,
                embed=self.lobby_embed(),
                view=self._view,
                allowed_mentions=(
                    discord.AllowedMentions(
                        everyone=False,
                        roles=False,
                        users=[self.opponent],
                    )
                    if self.opponent
                    else NO_PINGS
                ),
            )
            await quiz_service.attach_message(self.match_id, self.message.id)
        except BaseException as exc:
            self._forget()
            if self.match_id:
                await quiz_service.cancel(self.match_id)
            if isinstance(exc, DISCORD_ERRORS):
                raise QuizError(
                    "Discord did not accept the message. Please try again.",
                ) from exc
            raise
        tasks.spawn("quiz:group", self._run())
        return self.message

    def _check_place(self) -> None:
        running = [q for q in self.cog.quizzes.values() if q.guild.id == self.guild.id]
        if self.channel.id in self.cog.quizzes:
            raise QuizError("There is already a quiz in this channel. Join that one!")
        if len(running) >= MAX_GROUP_QUIZZES:
            raise QuizError(
                f"{MAX_GROUP_QUIZZES} quizzes are running in this server already. "
                "Wait until one is done.",
            )
        me = self.guild.me
        perms = self.channel.permissions_for(me)  # type: ignore[union-attr]
        can_send = (
            perms.send_messages_in_threads
            if isinstance(self.channel, discord.Thread)
            else perms.send_messages
        )
        if not (perms.view_channel and can_send and perms.embed_links):
            raise QuizError(
                "I need View Channel, Send Messages and Embed Links in this channel.",
            )

    def _forget(self) -> None:
        if self.cog.quizzes.get(self.channel.id) is self:
            del self.cog.quizzes[self.channel.id]

    # ---------------------------------------------------------------- the task

    async def _run(self) -> None:
        try:
            if await self._gather():
                await self._play()
        except (discord.NotFound, discord.Forbidden):
            # The message or the channel is gone, or closed to the bot.
            logger.info("quiz: #%s lost its message, cancelled", self.match_id)
            await quiz_service.cancel(self.match_id)
        except Exception:  # noqa: BLE001 — players must not wait for nothing
            logger.exception("quiz: #%s broke off", self.match_id)
            await quiz_service.cancel(self.match_id)
            try:
                await self._close_message(
                    "Something went wrong with showing the result. The scores are "
                    "saved: see `!leaderboard quiz`."
                    if self._is_stored
                    else "Something went wrong, so this quiz stopped. Nothing was "
                    "counted.",
                )
            except DISCORD_ERRORS:
                pass
        finally:
            self._forget()

    async def _gather(self) -> bool:
        """Wait for players; ``False`` when the quiz does not go on."""
        wait = (self.starts_at - _now()).total_seconds()
        try:
            await asyncio.wait_for(self._gathered.wait(), timeout=max(0.0, wait))
        except asyncio.TimeoutError:
            self._gathered.set()  # nobody joins or leaves from here on
            if self.opponent is not None:
                self.stopped_by = f"{self.opponent.mention} did not answer in time."
        if self.stopped_by is None and len(self.player_ids) < MIN_PLAYERS:
            self.stopped_by = "Nobody else joined, so this quiz did not start."
        if self.stopped_by is not None:
            await quiz_service.cancel(self.match_id)
            if self.planned and not self.player_ids:
                await self._take_down()
            else:
                await self._close_message(self.stopped_by)
            return False
        return True

    async def _play(self) -> None:
        policy = await self.cog.policy(self.guild.id)
        try:
            questions = await quiz_service.prepare(
                self.guild.id,
                self.player_ids,
                policy=policy,
                mode=self.mode,
                topic=self.topic,
                length=self.length,
                level=self.level,
                channel=self.channel,
            )
        except QuizError as exc:
            await quiz_service.cancel(self.match_id)
            await self._close_message(str(exc))
            return
        if pictures.may_attach(self.channel, self.guild):
            self.style = policy.style
        match = Match(
            self.mode,
            questions,
            self.player_ids,
            length=self.length,
            level=self.level,
        )
        self.match = match
        silent = 0
        note = ""
        # Somebody can also stop it while the questions are drawn.
        while self.stopped_by is None and match.open_round() is not None:
            await self._ask(match, self.level.seconds(policy.question_seconds))
            if self.stopped_by is not None:
                match.stop()
                note = self.stopped_by
                break
            answered = match.answered
            result = match.close_round()
            silent = 0 if answered else silent + 1
            self._marks.append(bool(result.right))
            await self._show(
                round_embed(match, result),
                _RevealView(self.host, result.question),
                self._banner(match),
            )
            if silent >= MAX_SILENT_ROUNDS:
                match.stop()
                note = "Nobody was answering any more, so the quiz stopped."
            if await self._reveal_pause():
                match.stop()
        await self._end(match, note or self.stopped_by or "")

    async def _reveal_pause(self) -> bool:
        """Time to read the answer; ``True`` when the quiz was called off."""
        try:
            await asyncio.wait_for(
                self._called_off.wait(),
                timeout=self.level.pause or REVEAL_SECONDS,
            )
        except asyncio.TimeoutError:
            return False
        return True

    async def _ask(self, match: Match, seconds: int) -> None:
        self._round_done.clear()
        picture = self._banner(match)  # before the clock starts
        self._deadline = _now() + timedelta(seconds=seconds + GRACE_SECONDS)
        await self._show(self._question_embed(match), RoundView(self, match), picture)
        if self._copies:
            tasks.spawn("quiz:copies", self._update_copies(match, match.asked))
        left = (self._deadline - _now()).total_seconds()
        try:
            await asyncio.wait_for(self._round_done.wait(), timeout=max(1.0, left))
        except asyncio.TimeoutError:
            pass

    def _banner(self, match: Match) -> bytes | None:
        """The picture of this round, with who leads."""
        count = plural(len(match.players), "player", "players")
        lead = match.standings()[0].player
        leaders = [p for p in match.players.values() if p.points == lead.points]
        score = f"{count} · all level"
        if lead.points and len(leaders) == 1:
            name = resources.member_display(self.guild, lead.user_id)
            score = f"{name} leads with {lead.points}"
        elif lead.points:
            score = f"{len(leaders)} players lead with {lead.points}"
        marks = [*self._marks, None] if match.is_open else self._marks
        return banner(match, self.style, score, marks=marks)

    def _question_embed(self, match: Match) -> discord.Embed:
        status = []
        if match.tiebreaks:
            status.append(f"Only for {names(match.eligible)}.")
        status.append(f"✍️ {match.answered} of {len(match.eligible)} answered")
        return question_embed(
            match,
            deadline=self._deadline,
            status=status,
            above=cleared_text(match),
        )

    async def _end(self, match: Match, note: str) -> None:
        xp_lines: list[str] = []
        if any(player.asked for player in match.players.values()):
            try:
                awards = await quiz_service.record_group(
                    self.match_id,
                    self.guild.id,
                    match,
                )
                self._is_stored = True
                xp_lines = [f"<@{a.user_id}> {a.note}" for a in awards if a.leveled_up]
                if awards:
                    xp_lines.append("-# Three or more right answers earn game XP.")
            except Exception:  # noqa: BLE001 — still show who won
                logger.exception("quiz: result of #%s was not stored", self.match_id)
                await quiz_service.cancel(self.match_id)
                xp_lines = ["-# This result could not be saved."]
        else:
            await quiz_service.cancel(self.match_id)
        copies, self._copies = list(self._copies.values()), {}
        for copy in copies:
            tasks.spawn("quiz:copies", self._drop(copy))
        self._forget()  # the channel is free for the next quiz right away
        view = AgainView(self)
        await self._show(
            group_result_embed(match, self.topic, note=note, xp_lines=xp_lines),
            view,
            await group_result(self.guild, match, self.topic, self.style),
        )
        view.message = self.message

    # -------------------------------------------------------------- the message

    async def _show(
        self,
        embed: discord.Embed,
        view: discord.ui.View,
        picture: bytes | None = None,
    ) -> None:
        """Replace the screen; the buttons of the old one stop working."""
        message = self.message
        if message is None:
            return
        old, self._view = self._view, view
        async with self._edit_lock:
            self._top = picture_parts(embed, picture)[0]
            await retry_connection(
                lambda: message.edit(
                    content=None,
                    **edit_fields(embed, picture),
                    view=view,
                    allowed_mentions=NO_PINGS,
                ),
            )
        if old is not None:
            old.stop()

    async def _take_down(self) -> None:
        """A planned quiz nobody came for leaves no message behind."""
        if self._view is not None:
            self._view.stop()
        if self.message is not None:
            await self.message.delete()

    async def _close_message(self, text: str) -> None:
        await self._show(
            discord.Embed(
                title=f"{QUIZ_EMOJI} {label(self.topic)}",
                description=text,
                color=discord.Color.dark_grey(),
            ),
            AgainView(self),
        )

    def lobby_embed(self) -> discord.Embed:
        """The invitation."""
        if self.opponent is not None:
            opening = f"{self.host.mention} challenges {self.opponent.mention}!"
            ending = f"The challenge ends {relative(self.starts_at)}."
        else:
            opening = (
                "It's quiz time! Press **Join** to play."
                if self.planned
                else f"{self.host.mention} starts a quiz. Press **Join** to play!"
            )
            ending = f"Starts {relative(self.starts_at)}."
        lines = [
            opening,
            "",
            f"**{markdown_label(self.topic)}**",
            mode_text(self.mode, self.length),
            f"-# {self.mode.description}",
            level_text(
                self.level,
                self.mode,
                self.seconds,
                points=not is_community(self.topic),
            ),
            "",
        ]
        if self.opponent is None:
            lines.append(f"**Players ({len(self.player_ids)})**")
            lines.append(names(self.player_ids) or "Nobody yet")
            lines.append("")
        lines.append(ending)
        return discord.Embed(
            title=f"{QUIZ_EMOJI} Quiz time",
            description="\n".join(lines),
            color=QUIZ_COLOR,
        )

    def _update_count_soon(self) -> None:
        """Show how many answered; a burst of presses becomes one edit."""
        if self._count_pending or self.match is None:
            return
        self._count_pending = True
        match, number, view = self.match, self.match.asked, self._view

        async def _update() -> None:
            await asyncio.sleep(_COUNT_DELAY_SECONDS)
            self._count_pending = False
            async with self._edit_lock:
                # Under the lock: never paint a question over its answer.
                if (
                    self.message is None
                    or not match.is_open
                    or match.asked != number
                    or self._view is not view
                ):
                    return
                try:
                    embed = self._question_embed(match)
                    if self._top is None:
                        await self.message.edit(embed=embed)
                    else:  # the picture stays; it is not sent again
                        await self.message.edit(embeds=[self._top, embed])
                except DISCORD_ERRORS as exc:
                    logger.debug("quiz: count update failed: %s", exc)

        tasks.spawn("quiz:count", _update())

    # -------------------------------------------------------------- the presses

    def join(self, user_id: int) -> str | None:
        """Add a player; the reason when that is not possible."""
        if self.has_begun:
            return "This quiz has already started."
        if user_id in self.player_ids:
            return "You are already in. The quiz starts soon!"
        if len(self.player_ids) >= MAX_PLAYERS:
            return f"This quiz is full ({MAX_PLAYERS} players)."
        self.player_ids.append(user_id)
        return None

    @property
    def has_begun(self) -> bool:
        return self._gathered.is_set() or self.match is not None

    def begin(self) -> None:
        self._gathered.set()

    def call_off(self, reason: str) -> None:
        """Stop, before or during the game."""
        self.stopped_by = reason
        self._called_off.set()
        self._gathered.set()
        self._round_done.set()

    def leave(self, user_id: int) -> bool:
        match = self.match
        if match is None or not match.leave(user_id):
            return False
        here = [p for p in match.players.values() if not p.left]
        if len(here) < MIN_PLAYERS or match.round_is_done:
            self._round_done.set()
        return True

    async def answer(
        self,
        interaction: discord.Interaction,
        round_number: int,
        option: int,
    ) -> None:
        match = self.match
        if match is None:
            await safe_defer(interaction)
            return
        user_id = interaction.user.id
        if match.may_answer(user_id) and option == match.helps.removed(
            user_id, round_number
        ):
            await safe_followup(
                interaction,
                "You removed that one, so it is wrong. Pick another!",
                ephemeral=True,
            )
            return
        outcome = match.submit(user_id, round_number, option)
        if outcome is Submit.ACCEPTED:
            picked = match.current.options[option]
            if match.round_is_done:
                self._round_done.set()
            else:
                self._update_count_soon()
            await self._tell(
                interaction,
                f"Question {round_number}: you picked **{picked}**.",
            )
            return
        await self._tell(
            interaction,
            {
                Submit.ALREADY: "You already answered this one. Your first answer counts.",
                Submit.LATE: "Too late, this question is closed.",
                Submit.OUT: "You are not in this round. You can still watch!",
                Submit.NOT_PLAYING: "You are not in this quiz. Join the next one!",
            }[outcome],
        )

    # ------------------------------------------------------------- the help

    async def show_names(self, interaction: discord.Interaction, language: str) -> None:
        """The question with other names, for who asked."""
        await self._help(interaction, language)

    async def remove_wrong(self, interaction: discord.Interaction) -> None:
        """One wrong answer crossed out, for who asked."""
        await self._help(interaction, None)

    async def _help(
        self, interaction: discord.Interaction, language: str | None
    ) -> None:
        """Everybody shares one message, so help comes as a private copy.

        A new press makes a new copy and takes the old one away.
        """
        match, user_id = self.match, interaction.user.id
        refusal, text, number = "This question is closed.", "", 0
        before = self._copies.get(user_id)
        if match is not None and match.may_answer(user_id):
            number = match.asked
            helped = (
                match.helps.remove(user_id, number, match.current)
                if language is None
                else match.helps.take(user_id, number, NAMES)
            )
            if helped:
                refusal = ""
                if (  # keep the names they already asked for
                    language is None
                    and before is not None
                    and (
                        match.helps.limit is None
                        or match.helps.has(user_id, number, NAMES)
                    )
                ):
                    language = before.language
                text = self._copy_text(match, user_id, language)
            else:
                refusal = "You have used all your helps."
        elif match is not None and match.is_open:
            refusal = "Help is for players who still have to answer."
        await safe_defer(interaction)
        if match is None or refusal:
            await safe_followup(interaction, refusal, ephemeral=True)
            return
        sent = await safe_followup(interaction, text, ephemeral=True)
        before = self._copies.pop(user_id, None)
        if sent is not None:
            self._copies[user_id] = _Copy(sent, language)
            if match.asked != number:  # it was sent while the next one came
                await self._update_copy(match, user_id, self._copies[user_id])
        if before is not None:
            await self._drop(before)

    @staticmethod
    def _copy_text(match: Match, user_id: int, language: str | None) -> str:
        return help_text(match, user_id, translated(match.current, language), language)

    async def _update_copies(self, match: Match, number: int) -> None:
        """A new question: the copies follow it, or go away."""
        if match.asked == number:
            await asyncio.gather(
                *(
                    self._update_copy(match, uid, copy)
                    for uid, copy in list(self._copies.items())
                ),
            )

    async def _update_copy(self, match: Match, user_id: int, copy: _Copy) -> None:
        """Names go on by themselves only where help never ends."""
        follows = copy.language is not None and match.helps.limit is None
        try:
            if follows and match.may_answer(user_id):
                text = self._copy_text(match, user_id, copy.language)
                await copy.message.edit(content=text)
                return
        except DISCORD_ERRORS as exc:  # after 15 minutes
            logger.debug("quiz: a private copy stopped: %s", exc)
        if self._copies.get(user_id) is copy:
            del self._copies[user_id]
        await self._drop(copy)

    @staticmethod
    async def _drop(copy: _Copy) -> None:
        try:
            await copy.message.delete()
        except DISCORD_ERRORS as exc:
            logger.debug("quiz: a private copy stayed: %s", exc)

    async def _tell(self, interaction: discord.Interaction, text: str) -> None:
        """A private line for one player; the same one is reused every round."""
        user_id = interaction.user.id
        first = self._acks.get(user_id)
        if first is not None:
            await safe_defer(interaction)
            try:
                await first.edit_original_response(content=text)
                return
            except DISCORD_ERRORS:
                # Its 15 minutes are over. This press is deferred, so it can't
                # carry the reusable line: the next press starts a new one.
                self._acks.pop(user_id, None)
        else:
            self._acks[user_id] = interaction
        await safe_followup(interaction, text, ephemeral=True)


# ------------------------------------------------------------------ the views


class LobbyView(BaseView):
    """Join, leave, start now, or call it off."""

    def __init__(self, quiz: GroupQuiz) -> None:
        super().__init__(quiz.host, public=True, timeout=quiz.wait_seconds + 60)
        self.quiz = quiz

    def _runs_it(self, user: discord.abc.User) -> bool:
        return user.id == self.quiz.host.id or is_quiz_staff(user)

    @discord.ui.button(label="Join", emoji="🙋", style=discord.ButtonStyle.success)
    async def join(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        refusal = self.quiz.join(interaction.user.id)
        if refusal is not None:
            await safe_followup(interaction, refusal, ephemeral=True)
            return
        await safe_edit(interaction, embed=self.quiz.lobby_embed())

    @discord.ui.button(label="Leave", style=discord.ButtonStyle.secondary)
    async def leave(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        user_id = interaction.user.id
        if user_id not in self.quiz.player_ids or self.quiz.has_begun:
            await safe_followup(
                interaction, "You are not in this quiz.", ephemeral=True
            )
            return
        self.quiz.player_ids.remove(user_id)
        await safe_edit(interaction, embed=self.quiz.lobby_embed())

    @discord.ui.button(label="Start now", emoji="▶️", style=discord.ButtonStyle.primary)
    async def start(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        if not self._runs_it(interaction.user):
            await safe_followup(
                interaction,
                f"Only {self.quiz.host.mention} and staff can start it early.",
                ephemeral=True,
            )
            return
        if len(self.quiz.player_ids) < MIN_PLAYERS:
            await safe_followup(
                interaction,
                "You need at least one more player. To play alone: `!quiz`.",
                ephemeral=True,
            )
            return
        await safe_defer(interaction)
        self.quiz.begin()

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.danger)
    async def cancel(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        if not self._runs_it(interaction.user):
            await safe_followup(
                interaction,
                f"Only {self.quiz.host.mention} and staff can cancel it.",
                ephemeral=True,
            )
            return
        await safe_defer(interaction)
        self.quiz.call_off(f"{interaction.user.mention} cancelled this quiz.")

    async def on_timeout(self) -> None:
        """The quiz's own task draws every next screen."""


class ChallengeView(BaseView):
    """Accept or decline a duel; the challenger can take it back."""

    def __init__(self, quiz: GroupQuiz, opponent: discord.Member) -> None:
        super().__init__(opponent, timeout=quiz.wait_seconds + 60)
        self.quiz = quiz
        self.opponent = opponent

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id in (self.opponent.id, self.quiz.host.id):
            return True
        await safe_followup(
            interaction,
            "This challenge is not for you.",
            ephemeral=True,
        )
        return False

    @discord.ui.button(label="Accept", emoji="⚔️", style=discord.ButtonStyle.success)
    async def accept(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        if interaction.user.id != self.opponent.id:
            await safe_followup(
                interaction,
                f"Waiting for {self.opponent.mention} to accept.",
                ephemeral=True,
            )
            return
        self.quiz.join(self.opponent.id)
        self.quiz.begin()
        await safe_defer(interaction)

    @discord.ui.button(label="No thanks", style=discord.ButtonStyle.secondary)
    async def decline(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        self.quiz.call_off(
            f"{interaction.user.mention} took the challenge back."
            if interaction.user.id == self.quiz.host.id
            else f"{interaction.user.mention} said no this time.",
        )
        await safe_defer(interaction)

    async def on_timeout(self) -> None:
        """The quiz's own task draws every next screen."""


class RoundView(BaseView):
    """The answer buttons of one question, for every player."""

    def __init__(self, quiz: GroupQuiz, match: Match) -> None:
        super().__init__(quiz.host, public=True, timeout=600)
        self.quiz = quiz
        for option, text in enumerate(match.current.options):
            self.add_item(AnswerButton(text, option, match.asked, quiz.answer))
        if match.helps.limit != 0:
            self.add_item(RemoveButton(quiz.remove_wrong, row=2))
            for language in languages(match.current):
                self.add_item(NamesButton(language, quiz.show_names, row=2))

    @discord.ui.button(label="Leave", style=discord.ButtonStyle.secondary, row=2)
    async def leave(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        match = self.quiz.match
        user = interaction.user
        player = match.players.get(user.id) if match else None
        plays = player is not None and not player.left
        runs_it = user.id == self.quiz.host.id or is_quiz_staff(user)
        if not plays and not runs_it:
            await safe_followup(
                interaction, "You are not in this quiz.", ephemeral=True
            )
            return
        await safe_followup(
            interaction,
            "Are you sure?",
            view=LeaveView(self.quiz, user, plays=plays, runs_it=runs_it),
            ephemeral=True,
        )

    async def on_timeout(self) -> None:
        """The quiz's own task draws every next screen."""


class LeaveView(BaseView):
    """The private question behind Leave, so one wrong press costs nothing."""

    def __init__(
        self,
        quiz: GroupQuiz,
        user: discord.abc.User,
        *,
        plays: bool,
        runs_it: bool,
    ) -> None:
        super().__init__(user, timeout=60)  # type: ignore[arg-type]
        self.quiz = quiz
        if not plays:
            self.remove_item(self.leave)
        if not runs_it:
            self.remove_item(self.stop_all)

    @discord.ui.button(label="Leave the quiz", style=discord.ButtonStyle.danger)
    async def leave(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        self.quiz.leave(interaction.user.id)
        await interaction.response.edit_message(content="You left the quiz.", view=None)
        self.stop()

    @discord.ui.button(
        label="Stop it for everybody",
        style=discord.ButtonStyle.secondary,
    )
    async def stop_all(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        self.quiz.call_off(f"{interaction.user.mention} stopped the quiz.")
        await interaction.response.edit_message(content="The quiz stops.", view=None)
        self.stop()


class _RevealView(BaseView):
    """The options with the right one in green; nothing to press."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        question: RoundQuestion,
    ) -> None:
        super().__init__(author, public=True, timeout=60)
        for button in reveal_buttons(question):
            self.add_item(button)

    async def on_timeout(self) -> None:
        """Nothing to close."""


class AgainView(BaseView):
    """Under the result: the same quiz once more."""

    SUBSYSTEM = "quiz"
    STANDARD_NAV = False  # a public message: the menus are private pages

    def __init__(self, quiz: GroupQuiz) -> None:
        super().__init__(quiz.host, public=True, timeout=600)
        self.quiz = quiz
        self.message = quiz.message
        self._used = False

    @discord.ui.button(
        label="Play again", emoji="🔁", style=discord.ButtonStyle.primary
    )
    async def again(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        old = self.quiz
        user = interaction.user
        opponent = None
        if old.opponent is not None:
            if user.id not in (old.host.id, old.opponent.id):
                await safe_followup(
                    interaction,
                    "This was a duel between two others. Start your own: `!quiz`.",
                    ephemeral=True,
                )
                return
            opponent = old.opponent if user.id == old.host.id else old.host
        elif not await self.quiz.cog.may_host(user, old.guild.id):
            await safe_followup(
                interaction,
                "In this server only staff can start a quiz for everybody.",
                ephemeral=True,
            )
            return
        if self._used:
            await safe_defer(interaction)
            return
        self._used = True
        await safe_defer(interaction)
        new = GroupQuiz(
            old.cog,
            old.channel,
            old.guild,
            user,
            topic=old.topic,
            mode=old.mode,
            length=old.length,
            level=old.level,
            opponent=opponent,  # type: ignore[arg-type]
        )
        try:
            await new.open()
        except QuizError as exc:
            self._used = False
            await safe_followup(interaction, f"❌ {exc}", ephemeral=True)
            return
        if self.message is not None:
            try:
                await self.message.edit(view=None)
            except DISCORD_ERRORS as exc:
                logger.debug("quiz: old result keeps its button: %s", exc)
        self.stop()


def _now() -> datetime:
    return datetime.now(tz=timezone.utc)
