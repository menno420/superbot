"""The quiz menu: quick play, choosing your own quiz, scores and your page."""

from __future__ import annotations

import logging
import random
from collections.abc import Sequence
from typing import Any

import discord

from core.runtime import resources
from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services import command_reach, community_quiz_service, quiz_service
from services import score_picture_service as pictures
from services.quiz import community, topics
from services.quiz.config import DEFAULT_LENGTH, QuizPolicy
from services.quiz.levels import LEVELS, NORMAL, Level, next_level
from services.quiz.match import LENGTHS, MODES
from services.quiz.questions import RoundQuestion, deal
from services.quiz_service import Profile, QuizError, Rank
from utils.score_pictures import PictureRow
from views.base import BaseView, HubView
from views.navigation import attach_back_button
from views.quiz.community import open_maker
from views.quiz.group import LOBBY_SECONDS, GroupQuiz, is_quiz_staff
from views.quiz.pictures import picture_parts
from views.quiz.plan import PlanModal
from views.quiz.render import (
    QUIZ_COLOR,
    QUIZ_EMOJI,
    level_text,
    mode_text,
    percent,
    plural,
)
from views.quiz.solo import SoloQuizView

logger = logging.getLogger("bot.views.quiz")

SOLO = "solo"
DUEL = "duel"
GROUP = "group"
PLAN = "plan"
_TITLES = {
    SOLO: "Choose your quiz",
    DUEL: "Challenge someone",
    GROUP: "A quiz for everybody",
    PLAN: "Plan a quiz for everybody",
}
_GOOD_ENOUGH = 80  # percent right, to be offered the next level
_ON_PICTURE = 5
STAFF_ONLY_TEXT = (
    "In this server only staff can start a quiz for everybody. "
    "You can still play alone or challenge someone."
)


async def community_choices(
    guild_id: int,
    policy: QuizPolicy,
    channel: Any,
) -> list[community.Quiz]:
    """The server's approved quizzes, where they may be played."""
    if not community.allowed_in(policy.community_channels, channel):
        return []
    try:
        return await community_quiz_service.approved(guild_id)
    except Exception:  # noqa: BLE001 — the built-in topics still work
        logger.warning("quiz: could not read community quizzes", exc_info=True)
        return []


def quiz_cog(interaction: discord.Interaction) -> Any:  # -> QuizCog | None
    get_cog = getattr(interaction.client, "get_cog", None)
    return get_cog("QuizCog") if get_cog else None


# ------------------------------------------------------------------- the home


def home_embed(policy: QuizPolicy, level: Level = NORMAL) -> discord.Embed:
    """What you can play, in one glance."""
    lines = ["Play alone, challenge a friend, or play with the whole channel.", ""]
    for key in policy.topics:
        topic = topics.TOPICS[key]
        count = len(topics.questions_for(key))
        if count:
            lines.append(
                f"{topic.emoji} **{topic.label}** · {count} questions\n"
                f"-# {topic.description}",
            )
    lines += [
        "",
        f"▶️ **Quick play:** {DEFAULT_LENGTH} mixed questions, on your last level",
        level_text(level, MODES["classic"], policy.question_seconds),
    ]
    return discord.Embed(
        title=f"{QUIZ_EMOJI} Quiz",
        description="\n".join(lines),
        color=QUIZ_COLOR,
    )


async def open_home(
    user: discord.Member | discord.User,
    guild_id: int,
    cog: Any,
) -> tuple[discord.Embed, QuizHomeView]:
    policy = await cog.policy(guild_id)
    level = await quiz_service.saved_level(guild_id, user.id)
    return (
        home_embed(policy, level),
        QuizHomeView(user, guild_id, cog, policy, level),
    )


def _attach_home_button(view: discord.ui.View, guild_id: int, cog: Any) -> None:
    async def _build(
        interaction: discord.Interaction,
    ) -> tuple[discord.Embed, discord.ui.View]:
        embed, home = await open_home(interaction.user, guild_id, cog)
        home.message = interaction.message
        return embed, home

    attach_back_button(
        view,
        label="↩ Quiz menu",
        custom_id="quiz:home",
        parent_builder=_build,
    )


class QuizHomeView(HubView):
    """The front page of ``!quiz`` and ``/quiz``."""

    SUBSYSTEM = "quiz"

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild_id: int,
        cog: Any,
        policy: QuizPolicy,
        level: Level = NORMAL,
    ) -> None:
        super().__init__(author)
        self.guild_id = guild_id
        self.cog = cog
        self.policy = policy
        self.level = level
        if not (guild_id and policy.community_channels):
            self.remove_item(self.make)

    async def _setup(
        self,
        interaction: discord.Interaction,
        purpose: str,
        mode: str = "classic",
    ) -> None:
        view = QuizSetupView(
            interaction.user,
            self.guild_id,
            self.cog,
            self.policy,
            purpose=purpose,
            level=self.level,
            mode=mode,
            quizzes=await community_choices(
                self.guild_id,
                self.policy,
                interaction.channel,
            ),
        )
        view.message = interaction.message
        await safe_edit(interaction, embed=view.build_embed(), view=view)

    @discord.ui.button(
        label="Quick play",
        emoji="▶️",
        style=discord.ButtonStyle.success,
        row=0,
    )
    async def quick(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        await start_solo(
            interaction,
            self.cog,
            topic=topics.MIXED,
            mode="classic",
            length=DEFAULT_LENGTH,
        )

    @discord.ui.button(
        label="Endless run",
        emoji="🏃",
        style=discord.ButtonStyle.success,
        row=0,
    )
    async def endless(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        await self._setup(interaction, SOLO, "survival")

    @discord.ui.button(
        label="Choose",
        emoji="🎛️",
        style=discord.ButtonStyle.primary,
        row=0,
    )
    async def choose(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        await self._setup(interaction, SOLO)

    @discord.ui.button(
        label="Challenge",
        emoji="⚔️",
        style=discord.ButtonStyle.primary,
        row=0,
    )
    async def challenge(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        await self._setup(interaction, DUEL)

    @discord.ui.button(
        label="With everybody",
        emoji="👥",
        style=discord.ButtonStyle.primary,
        row=0,
    )
    async def together(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        if not (self.policy.members_can_host or is_quiz_staff(interaction.user)):
            await safe_followup(interaction, STAFF_ONLY_TEXT, ephemeral=True)
            return
        await self._setup(interaction, GROUP)

    @discord.ui.button(
        label="Make a quiz",
        emoji="✏️",
        style=discord.ButtonStyle.secondary,
        row=1,
    )
    async def make(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        await open_maker(interaction, self.guild_id)

    @discord.ui.button(
        label="Leaderboard",
        emoji="🏆",
        style=discord.ButtonStyle.secondary,
        row=1,
    )
    async def ranks(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        if not await safe_defer(interaction):
            return
        view = LeaderboardView(interaction.user, self.guild_id, self.cog, self.policy)
        view.message = interaction.message
        await show_leaderboard(interaction, view, None)

    @discord.ui.button(
        label="My scores",
        emoji="📊",
        style=discord.ButtonStyle.secondary,
        row=1,
    )
    async def mine(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        if not await safe_defer(interaction):
            return
        profile = await quiz_service.profile(self.guild_id, interaction.user.id)
        view = ProfileView(interaction.user, self.guild_id, self.cog)
        view.message = interaction.message
        await safe_edit(
            interaction,
            embed=profile_embed(interaction.user, profile),
            view=view,
        )


# ------------------------------------------------------------ starting a quiz

_starting: set[int] = set()  # messages on which a quiz is being drawn


async def start_solo(
    interaction: discord.Interaction,
    cog: Any,
    *,
    topic: str,
    mode: str,
    length: int,
    level: Level | None = None,
) -> bool:
    """Turn the pressed message into a solo quiz; ``False`` when it did not.

    Two presses at once start one: the clock of a second quiz would paint over
    the first.
    """
    message_id = interaction.message.id if interaction.message else 0
    if interaction.guild is None or message_id in _starting:
        await safe_defer(interaction)
        return False
    _starting.add(message_id)  # before the first await
    try:
        if not await safe_defer(interaction):
            return False
        view = await build_solo(
            cog,
            interaction.user,
            interaction.guild.id,
            topic=topic,
            mode=mode,
            length=length,
            level=level,
            channel=interaction.channel,
        )
        await _show_solo(interaction, view)
    except QuizError as exc:
        await safe_followup(interaction, f"❌ {exc}", ephemeral=True)
        return False
    finally:
        _starting.discard(message_id)
    return True


async def _show_solo(interaction: discord.Interaction, view: SoloQuizView) -> None:
    """Put the first question on the pressed message (already deferred)."""
    view.message = interaction.message
    embed = view.first_screen()
    top, file = picture_parts(embed, view.picture)
    await safe_edit(
        interaction,
        embed=embed,
        view=view,
        top=top,
        attachments=[file] if file else [],
    )


async def build_solo(
    cog: Any,
    user: discord.Member | discord.User,
    guild_id: int,
    *,
    topic: str,
    mode: str,
    length: int,
    level: Level | None = None,
    channel: Any = None,
) -> SoloQuizView:
    """A solo quiz with its questions drawn (raises QuizError).

    Without a ``level`` it is the member's last one; a given one is remembered.
    """
    policy = await cog.policy(guild_id)
    rules = MODES[mode]
    chosen = level or await quiz_service.saved_level(guild_id, user.id)
    questions = await quiz_service.prepare(
        guild_id,
        [user.id],
        policy=policy,
        mode=rules,
        topic=topic,
        length=length,
        level=chosen,
        channel=channel,
    )
    if level is not None:
        await quiz_service.save_level(guild_id, user.id, level)
    return SoloQuizView(
        user,
        guild_id=guild_id,
        topic=topic,
        mode=rules,
        length=length,
        level=chosen,
        seconds=chosen.seconds(policy.question_seconds),
        questions=questions,
        style=(
            policy.style
            if pictures.may_attach(channel, getattr(channel, "guild", None))
            else pictures.NONE
        ),
    )


def _practice(quiz: SoloQuizView) -> SoloQuizView:
    """The questions that went wrong once more: no clock, no score."""
    rng = random.Random()  # noqa: S311 — a game, not a secret
    again: list[RoundQuestion] = [deal(q.question, rng) for q in quiz.mistakes]
    rng.shuffle(again)
    view = SoloQuizView(
        quiz.author,
        guild_id=quiz.guild_id,
        topic=quiz.topic,
        mode=MODES["practice"],
        length=len(again),
        level=quiz.level,
        seconds=quiz.seconds,
        questions=again,
        style=quiz.style,
    )
    view.again = quiz.again
    return view


def _offered_level(quiz: SoloQuizView) -> Level | None:
    """The next level, for who has clearly outgrown this one."""
    player = quiz.match.players[quiz.author.id]
    if (
        not quiz.mode.counts
        or not quiz.mode.uses_length
        or quiz.stopped_early
        or player.asked < min(LENGTHS)
        or percent(player.correct, player.asked) < _GOOD_ENOUGH
    ):
        return None
    return next_level(quiz.level)


def add_after_quiz_buttons(quiz: SoloQuizView) -> None:
    """Under a finished solo quiz: what makes sense to do next."""

    class _Again(discord.ui.Button):
        def __init__(self, level: Level, **look: Any) -> None:
            super().__init__(**look)
            self.level = level

        async def callback(self, interaction: discord.Interaction) -> None:
            if await start_solo(
                interaction,
                quiz_cog(interaction),
                **{**quiz.again, "level": self.level},
            ):
                quiz.stop()

    class _Practise(discord.ui.Button):
        async def callback(self, interaction: discord.Interaction) -> None:
            if not await safe_defer(interaction):
                return
            if community.is_community(quiz.topic):
                try:
                    await quiz_service.check_unchanged(
                        quiz.guild_id,
                        policy=await quiz_cog(interaction).policy(quiz.guild_id),
                        topic=quiz.topic,
                        channel=interaction.channel,
                        asked=[q.question for q in quiz.mistakes],
                    )
                except QuizError as exc:
                    await safe_followup(interaction, f"❌ {exc}", ephemeral=True)
                    return
            await _show_solo(interaction, _practice(quiz))
            quiz.stop()

    class _Menu(discord.ui.Button):
        async def callback(self, interaction: discord.Interaction) -> None:
            if not await safe_defer(interaction):
                return
            embed, home = await open_home(
                interaction.user,
                quiz.guild_id,
                quiz_cog(interaction),
            )
            home.message = interaction.message
            await safe_edit(interaction, embed=embed, view=home, attachments=[])
            quiz.stop()

    quiz.add_item(
        _Again(
            quiz.level,
            label="Play again",
            emoji="🔁",
            style=discord.ButtonStyle.success,
        ),
    )
    harder = _offered_level(quiz)
    if harder is not None:
        quiz.add_item(
            _Again(
                harder,
                label=f"Try {harder.label}",
                emoji=harder.emoji,
                style=discord.ButtonStyle.primary,
            ),
        )
    if quiz.mistakes:
        quiz.add_item(
            _Practise(
                label="Practise my mistakes",
                emoji="📖",
                style=discord.ButtonStyle.primary,
            ),
        )
    quiz.add_item(_Menu(label="↩ Quiz menu", style=discord.ButtonStyle.secondary))


class QuizSetupView(BaseView):
    """Pick topic, mode, length and level; and who you challenge."""

    SUBSYSTEM = "quiz"
    STANDARD_NAV = False  # the way back is the quiz menu

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild_id: int,
        cog: Any,
        policy: QuizPolicy,
        *,
        purpose: str,
        level: Level = NORMAL,
        mode: str = "classic",
        wait_seconds: int = LOBBY_SECONDS,
        quizzes: Sequence[community.Quiz] = (),
    ) -> None:
        super().__init__(author, timeout=300)
        self.quizzes = tuple(quizzes)
        self.guild_id = guild_id
        self.cog = cog
        self.policy = policy
        self.purpose = purpose
        self.wait_seconds = wait_seconds
        self.topic = topics.MIXED
        self.mode = MODES[mode]
        self.length = DEFAULT_LENGTH
        self.level = level
        self.opponent: discord.Member | None = None
        self._lay_out()

    def _lay_out(self) -> None:
        """Rebuild the menus, so they always show the current choices."""
        self.clear_items()
        self.add_item(_TopicSelect(self))
        self.add_item(_ModeSelect(self))
        if self.mode.uses_length:
            self.add_item(_LengthSelect(self))
        if self.purpose == DUEL:
            self.add_item(_OpponentSelect(self))
        # A duel needs the row above for the opponent; five buttons fit in one.
        row = 4 if self.purpose == DUEL else 3
        for level in LEVELS.values():
            self.add_item(_LevelButton(self, level, row=row))
        self.add_item(_StartButton(self))
        _attach_home_button(self, self.guild_id, self.cog)

    def build_embed(self) -> discord.Embed:
        lines = [
            f"**{topics.markdown_label(self.topic)}**",
            mode_text(self.mode, self.length),
            f"-# {self.mode.description}",
        ]
        lines += [
            "",
            level_text(
                self.level,
                self.mode,
                self.policy.question_seconds,
                points=not community.is_community(self.topic),
            ),
        ]
        if community.is_community(self.topic):
            lines.append("-# Community quiz: no points on the leaderboard.")
        if self.purpose == DUEL:
            lines.append(
                f"⚔️ Against {self.opponent.mention}"
                if self.opponent
                else "⚔️ Pick who you want to challenge",
            )
        if self.mode.endless and self.topic != topics.MIXED:
            lines.append("-# Finished a topic? Then a random other one follows.")
        if self.purpose == GROUP:
            lines += ["", "I post an invitation in this channel. Everybody can join."]
        if self.purpose == PLAN:
            lines += [
                "",
                "At the time you choose I post an invitation in this channel, once or "
                "again and again.",
            ]
        return discord.Embed(
            title=f"{QUIZ_EMOJI} {_TITLES[self.purpose]}",
            description="\n".join(lines),
            color=QUIZ_COLOR,
        )

    async def redraw(self, interaction: discord.Interaction) -> None:
        self._lay_out()
        await safe_edit(interaction, embed=self.build_embed(), view=self)

    async def begin(self, interaction: discord.Interaction) -> None:
        if self.purpose == PLAN:
            await interaction.response.send_modal(PlanModal(self))
            return
        if self.purpose == SOLO:
            await start_solo(
                interaction,
                self.cog,
                topic=self.topic,
                mode=self.mode.key,
                length=self.length,
                level=self.level,
            )
            return
        if self.purpose == DUEL and self.opponent is None:
            await safe_followup(
                interaction,
                "Pick who you want to challenge first.",
                ephemeral=True,
            )
            return
        if not await safe_defer(interaction):
            return
        try:
            url = await start_group(
                self.cog,
                interaction.guild,
                interaction.channel,
                interaction.user,
                topic=self.topic,
                mode=self.mode.key,
                length=self.length,
                level=self.level,
                opponent=self.opponent,
                wait_seconds=self.wait_seconds,
            )
        except QuizError as exc:
            await safe_followup(interaction, f"❌ {exc}", ephemeral=True)
            return
        done = discord.Embed(
            title=f"{QUIZ_EMOJI} Quiz",
            description=f"Your invitation is posted: {url}",
            color=QUIZ_COLOR,
        )
        self.clear_items()
        _attach_home_button(self, self.guild_id, self.cog)
        await safe_edit(interaction, embed=done, view=self)


async def start_group(
    cog: Any,
    guild: discord.Guild | None,
    channel: Any,
    host: discord.Member | discord.User,
    *,
    topic: str,
    mode: str,
    length: int,
    level: Level | None = None,
    opponent: discord.Member | None = None,
    wait_seconds: int = LOBBY_SECONDS,
    planned: bool = False,
) -> str:
    """Post a duel or a quiz for everybody; return its link (raises QuizError).

    The level works as in :func:`build_solo`, for the host.
    """
    if guild is None or not hasattr(channel, "permissions_for"):
        raise QuizError("Do this in a channel of a server.")
    if opponent is not None:
        if opponent.id == host.id:
            raise QuizError("You can't challenge yourself. Play alone instead!")
        if opponent.bot:
            raise QuizError("Bots don't play. Challenge a member.")
    elif not planned and not await cog.may_host(host, guild.id):
        raise QuizError(STAFF_ONLY_TEXT)
    if not planned:
        refusal = await command_reach.public_refusal("quiz", channel, host)
        if refusal:
            raise QuizError(refusal)
    policy = await cog.policy(guild.id)
    if community.is_community(topic):
        # Before the invitation: an unapproved quiz is never announced.
        await quiz_service.check_community(
            guild.id,
            policy=policy,
            mode=MODES[mode],
            topic=topic,
            channel=channel,
        )
    elif topic != topics.MIXED and topic not in policy.topics:
        raise QuizError(f"{topics.label(topic)} is turned off in this server.")
    chosen = level or await quiz_service.saved_level(guild.id, host.id)
    quiz = GroupQuiz(
        cog,
        channel,
        guild,
        host,
        topic=topic,
        mode=MODES[mode],
        length=length,
        level=chosen,
        opponent=opponent,
        wait_seconds=wait_seconds,
        planned=planned,
    )
    message = await quiz.open()
    if level is not None and not planned:
        await quiz_service.save_level(guild.id, host.id, level)
    return message.jump_url


class _TopicSelect(discord.ui.Select):
    def __init__(self, setup: QuizSetupView) -> None:
        options = [
            discord.SelectOption(
                label=topics.MIXED_LABEL,
                value=topics.MIXED,
                emoji=topics.MIXED_EMOJI,
                default=setup.topic == topics.MIXED,
            ),
        ]
        options += [
            discord.SelectOption(
                label=topics.TOPICS[key].label,
                value=key,
                emoji=topics.TOPICS[key].emoji,
                description=topics.TOPICS[key].description,
                default=setup.topic == key,
            )
            for key in setup.policy.topics
        ]
        if not setup.mode.endless:  # a community quiz keeps no records
            options += [
                discord.SelectOption(
                    label=quiz.title[:100],
                    value=quiz.key,
                    emoji=community.EMOJI,
                    description="Made by a member of this server",
                    default=setup.topic == quiz.key,
                )
                for quiz in setup.quizzes[: 25 - len(options)]
            ]
        super().__init__(placeholder="Topic", options=options, row=0)
        self.setup = setup

    async def callback(self, interaction: discord.Interaction) -> None:
        self.setup.topic = self.values[0]
        await self.setup.redraw(interaction)


class _ModeSelect(discord.ui.Select):
    def __init__(self, setup: QuizSetupView) -> None:
        super().__init__(
            placeholder="Game mode",
            options=[
                discord.SelectOption(
                    label=mode.label,
                    value=mode.key,
                    emoji=mode.emoji,
                    description=mode.description,
                    default=setup.mode is mode,
                )
                for mode in MODES.values()
                if (mode.solo if setup.purpose == SOLO else mode.group)
                and not (mode.endless and community.is_community(setup.topic))
            ],
            row=1,
        )
        self.setup = setup

    async def callback(self, interaction: discord.Interaction) -> None:
        self.setup.mode = MODES[self.values[0]]
        await self.setup.redraw(interaction)


class _LengthSelect(discord.ui.Select):
    def __init__(self, setup: QuizSetupView) -> None:
        super().__init__(
            placeholder="How many questions",
            options=[
                discord.SelectOption(
                    label=f"{length} questions",
                    value=str(length),
                    default=setup.length == length,
                )
                for length in LENGTHS
            ],
            row=2,
        )
        self.setup = setup

    async def callback(self, interaction: discord.Interaction) -> None:
        self.setup.length = int(self.values[0])
        await self.setup.redraw(interaction)


class _LevelButton(discord.ui.Button):
    def __init__(self, setup: QuizSetupView, level: Level, *, row: int) -> None:
        chosen = setup.level is level
        super().__init__(
            label=level.label,
            emoji=level.emoji,
            style=(
                discord.ButtonStyle.primary if chosen else discord.ButtonStyle.secondary
            ),
            disabled=chosen,
            row=row,
        )
        self.setup = setup
        self.level = level

    async def callback(self, interaction: discord.Interaction) -> None:
        self.setup.level = self.level
        await self.setup.redraw(interaction)


class _OpponentSelect(discord.ui.UserSelect):
    def __init__(self, setup: QuizSetupView) -> None:
        super().__init__(
            placeholder="Who do you challenge?",
            default_values=(
                [discord.SelectDefaultValue.from_user(setup.opponent)]
                if setup.opponent
                else []
            ),
            row=3,
        )
        self.setup = setup

    async def callback(self, interaction: discord.Interaction) -> None:
        picked = self.values[0]
        if not isinstance(picked, discord.Member) or picked.bot:
            await safe_followup(
                interaction,
                "Pick a member of this server, not a bot.",
                ephemeral=True,
            )
            return
        self.setup.opponent = picked
        await self.setup.redraw(interaction)


class _StartButton(discord.ui.Button):
    def __init__(self, setup: QuizSetupView) -> None:
        super().__init__(
            label={DUEL: "Send the challenge", PLAN: "Choose when"}.get(
                setup.purpose,
                "Start",
            ),
            emoji="🗓️" if setup.purpose == PLAN else "▶️",
            style=discord.ButtonStyle.success,
            row=4,
        )
        self.setup = setup

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.setup.begin(interaction)


# ----------------------------------------------------- leaderboard and profile


def rank_lines(guild: discord.Guild | None, ranks: Sequence[Rank]) -> list[str]:
    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    lines = []
    for place, rank in enumerate(ranks, start=1):
        name = (
            resources.member_display(guild, rank.user_id)
            if guild is not None
            else f"<@{rank.user_id}>"
        )
        lines.append(
            f"{medals.get(place, f'{place}.')} **{name}** · "
            f"{plural(rank.points, 'point', 'points')} "
            f"({percent(rank.correct, rank.asked)}% right)",
        )
    return lines


async def show_leaderboard(
    interaction: discord.Interaction,
    view: LeaderboardView,
    topic: str | None,
) -> None:
    """Put the board on the message (already deferred), with its podium."""
    guild = interaction.guild
    ranks = await quiz_service.leaderboard(guild.id, topic) if guild else []
    embed = leaderboard_embed(guild, topic, ranks)
    own = topics.scene(topic or topics.MIXED)
    scene = pictures.scene_for(view.policy.style, own)
    picture = None
    if (
        guild is not None
        and ranks
        and scene is not None
        and pictures.may_attach(interaction.channel, guild)
    ):
        title = topics.TOPICS[topic].label if topic else "All topics"
        picture = await pictures.ranking(
            guild,
            f"Quiz · {title}",
            [
                (
                    rank.user_id,
                    PictureRow(
                        place,
                        resources.member_display(guild, rank.user_id),
                        plural(rank.points, "point", "points"),
                        own=rank.user_id == interaction.user.id,
                    ),
                )
                for place, rank in enumerate(ranks, start=1)
                if place <= _ON_PICTURE or rank.user_id == interaction.user.id
            ],
            scene,
        )
    top, file = picture_parts(embed, picture)
    await safe_edit(
        interaction,
        embed=embed,
        view=view,
        top=top,
        attachments=[file] if file else [],
    )


def leaderboard_embed(
    guild: discord.Guild | None,
    topic: str | None,
    ranks: Sequence[Rank],
) -> discord.Embed:
    return discord.Embed(
        title="🏆 Quiz leaderboard",
        description="\n".join(
            [
                f"**{topics.label(topic) if topic else 'All topics'}**",
                "",
                *(rank_lines(guild, ranks) or ["Nobody yet. Be the first!"]),
            ],
        ),
        color=QUIZ_COLOR,
    )


class LeaderboardView(BaseView):
    """Most points, for everything or for one topic."""

    SUBSYSTEM = "quiz"
    STANDARD_NAV = False  # the way back is the quiz menu

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild_id: int,
        cog: Any,
        policy: QuizPolicy,
        topic: str | None = None,
    ) -> None:
        super().__init__(author)
        self.policy = policy
        self.guild_id = guild_id
        self.cog = cog
        self.add_item(_BoardSelect(self, topic))
        _attach_home_button(self, guild_id, cog)


class _BoardSelect(discord.ui.Select):
    def __init__(self, board: LeaderboardView, topic: str | None) -> None:
        super().__init__(
            placeholder="Topic",
            options=[
                discord.SelectOption(
                    label="All topics",
                    value=topics.MIXED,
                    emoji=topics.MIXED_EMOJI,
                    default=topic is None,
                ),
                *(
                    discord.SelectOption(
                        label=topics.TOPICS[key].label,
                        value=key,
                        emoji=topics.TOPICS[key].emoji,
                        default=topic == key,
                    )
                    for key in board.policy.topics
                ),
            ],
        )
        self.board = board

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await safe_defer(interaction):
            return
        topic = None if self.values[0] == topics.MIXED else self.values[0]
        board = self.board
        view = LeaderboardView(
            interaction.user,
            board.guild_id,
            board.cog,
            board.policy,
            topic,
        )
        view.message = interaction.message
        await show_leaderboard(interaction, view, topic)


def profile_embed(user: discord.abc.User, profile: Profile) -> discord.Embed:
    """A member's own numbers."""
    if not profile.quizzes:
        lines = ["You have not finished a quiz here yet. Press **↩ Quiz menu**!"]
    else:
        asked = sum(a for _, a, _ in profile.topics)
        correct = sum(c for _, _, c in profile.topics)
        lines = [
            f"**{correct:,}** right answers ({percent(correct, asked)}%)",
            f"🏆 {plural(profile.points, 'point', 'points')} on the leaderboard",
            f"{plural(profile.quizzes, 'quiz', 'quizzes')} played",
        ]
        if profile.group_quizzes:
            lines.append(
                f"🏆 Won {profile.wins} of {profile.group_quizzes} with others"
            )
        if profile.runs:
            runs = [
                f"{level.emoji} {profile.runs[key]}"
                for key, level in LEVELS.items()
                if key in profile.runs
            ]
            lines.append(f"🏃 Best endless run: {' · '.join(runs)}")
        if profile.best_streak:
            lines.append(f"🔥 Best streak: {profile.best_streak} in a row")
    embed = discord.Embed(
        title=f"📊 {user.display_name}",
        description="\n".join(lines),
        color=QUIZ_COLOR,
    )
    for topic, asked, correct in profile.topics:
        embed.add_field(
            name=topics.label(topic),
            value=f"{correct:,} of {asked:,} ({percent(correct, asked)}%)",
        )
    return embed


class ProfileView(BaseView):
    """Your own page; only the way back."""

    SUBSYSTEM = "quiz"
    STANDARD_NAV = False  # the way back is the quiz menu

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild_id: int,
        cog: Any,
    ) -> None:
        super().__init__(author)
        _attach_home_button(self, guild_id, cog)
