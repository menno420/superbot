"""The quiz menu: quick play, choosing your own quiz, scores and your page."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import discord

from core.runtime import resources
from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services import quiz_service
from services import score_picture_service as pictures
from services.quiz import topics
from services.quiz.config import DEFAULT_LENGTH, QuizPolicy
from services.quiz.match import LENGTHS, MODES
from services.quiz.questions import DIFFICULTIES
from services.quiz_service import Profile, QuizError, Rank
from utils.score_pictures import PictureRow
from views.base import BaseView, HubView
from views.navigation import attach_back_button
from views.quiz.group import LOBBY_SECONDS, GroupQuiz, is_quiz_staff
from views.quiz.pictures import picture_parts
from views.quiz.plan import PlanModal
from views.quiz.render import (
    QUIZ_COLOR,
    QUIZ_EMOJI,
    mode_text,
    percent,
    plural,
)
from views.quiz.solo import SoloQuizView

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
_ANY_DIFFICULTY = "any"
_ON_PICTURE = 5
STAFF_ONLY_TEXT = (
    "In this server only staff can start a quiz for everybody. "
    "You can still play alone or challenge someone."
)


def quiz_cog(interaction: discord.Interaction) -> Any:  # -> QuizCog | None
    get_cog = getattr(interaction.client, "get_cog", None)
    return get_cog("QuizCog") if get_cog else None


# ------------------------------------------------------------------- the home


def home_embed(policy: QuizPolicy) -> discord.Embed:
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
    return home_embed(policy), QuizHomeView(user, guild_id, cog, policy)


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
    ) -> None:
        super().__init__(author)
        self.guild_id = guild_id
        self.cog = cog
        self.policy = policy

    async def _setup(self, interaction: discord.Interaction, purpose: str) -> None:
        view = QuizSetupView(
            interaction.user,
            self.guild_id,
            self.cog,
            self.policy,
            purpose=purpose,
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


async def start_solo(
    interaction: discord.Interaction,
    cog: Any,
    *,
    topic: str,
    mode: str,
    length: int,
    difficulty: int | None = None,
) -> None:
    """Turn the pressed message into a solo quiz."""
    if interaction.guild is None or not await safe_defer(interaction):
        return
    try:
        view = await build_solo(
            cog,
            interaction.user,
            interaction.guild.id,
            topic=topic,
            mode=mode,
            length=length,
            difficulty=difficulty,
            channel=interaction.channel,
        )
    except QuizError as exc:
        await safe_followup(interaction, f"❌ {exc}", ephemeral=True)
        return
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
    difficulty: int | None = None,
    channel: Any = None,
) -> SoloQuizView:
    """A solo quiz with its questions drawn (raises QuizError)."""
    policy = await cog.policy(guild_id)
    rules = MODES[mode]
    questions = await quiz_service.prepare(
        guild_id,
        [user.id],
        policy=policy,
        mode=rules,
        topic=topic,
        length=length,
        difficulty=difficulty,
    )
    return SoloQuizView(
        user,
        guild_id=guild_id,
        topic=topic,
        mode=rules,
        length=length,
        difficulty=difficulty,
        seconds=policy.question_seconds,
        questions=questions,
        style=(
            policy.style
            if pictures.may_attach(channel, getattr(channel, "guild", None))
            else pictures.NONE
        ),
    )


def add_after_quiz_buttons(quiz: SoloQuizView) -> None:
    """Under a finished solo quiz: once more, or back to the menu."""

    class _Again(discord.ui.Button):
        async def callback(self, interaction: discord.Interaction) -> None:
            await start_solo(
                interaction,
                quiz_cog(interaction),
                topic=quiz.topic,
                mode=quiz.mode.key,
                length=quiz.length,
                difficulty=quiz.difficulty,
            )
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
        _Again(label="Play again", emoji="🔁", style=discord.ButtonStyle.success),
    )
    quiz.add_item(_Menu(label="↩ Quiz menu", style=discord.ButtonStyle.secondary))


class QuizSetupView(BaseView):
    """Pick topic, mode and length; then who you play with, or how hard."""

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
        wait_seconds: int = LOBBY_SECONDS,
    ) -> None:
        super().__init__(author, timeout=300)
        self.guild_id = guild_id
        self.cog = cog
        self.policy = policy
        self.purpose = purpose
        self.wait_seconds = wait_seconds
        self.topic = topics.MIXED
        self.mode = MODES["classic"]
        self.length = DEFAULT_LENGTH
        self.difficulty: int | None = None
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
        else:
            self.add_item(_DifficultySelect(self))
        self.add_item(_StartButton(self))
        _attach_home_button(self, self.guild_id, self.cog)

    def build_embed(self) -> discord.Embed:
        lines = [
            f"**{topics.label(self.topic)}**",
            mode_text(self.mode, self.length),
            f"-# {self.mode.description}",
        ]
        if self.mode.timed:
            lines.append(f"⏳ {self.policy.question_seconds} seconds per question")
        if self.purpose == DUEL:
            lines.append(
                f"⚔️ Against {self.opponent.mention}"
                if self.opponent
                else "⚔️ Pick who you want to challenge",
            )
        else:
            lines.append(
                "🎚️ "
                + (
                    DIFFICULTIES[self.difficulty]
                    if self.difficulty
                    else "Easy and hard mixed"
                ),
            )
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
                difficulty=self.difficulty,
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
                difficulty=self.difficulty,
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
    difficulty: int | None = None,
    opponent: discord.Member | None = None,
    wait_seconds: int = LOBBY_SECONDS,
    planned: bool = False,
) -> str:
    """Post a duel or a quiz for everybody; return its link (raises QuizError)."""
    if guild is None or not hasattr(channel, "permissions_for"):
        raise QuizError("Do this in a channel of a server.")
    if opponent is not None:
        if opponent.id == host.id:
            raise QuizError("You can't challenge yourself. Play alone instead!")
        if opponent.bot:
            raise QuizError("Bots don't play. Challenge a member.")
    elif not planned and not await cog.may_host(host, guild.id):
        raise QuizError(STAFF_ONLY_TEXT)
    policy = await cog.policy(guild.id)
    if topic != topics.MIXED and topic not in policy.topics:
        raise QuizError(f"{topics.label(topic)} is turned off in this server.")
    quiz = GroupQuiz(
        cog,
        channel,
        guild,
        host,
        topic=topic,
        mode=MODES[mode],
        length=length,
        difficulty=difficulty,
        opponent=opponent,
        wait_seconds=wait_seconds,
        planned=planned,
    )
    message = await quiz.open()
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


class _DifficultySelect(discord.ui.Select):
    def __init__(self, setup: QuizSetupView) -> None:
        super().__init__(
            placeholder="How hard",
            options=[
                discord.SelectOption(
                    label="Easy and hard mixed",
                    value=_ANY_DIFFICULTY,
                    default=setup.difficulty is None,
                ),
                *(
                    discord.SelectOption(
                        label=name,
                        value=str(level),
                        default=setup.difficulty == level,
                    )
                    for level, name in DIFFICULTIES.items()
                ),
            ],
            row=3,
        )
        self.setup = setup

    async def callback(self, interaction: discord.Interaction) -> None:
        value = self.values[0]
        self.setup.difficulty = None if value == _ANY_DIFFICULTY else int(value)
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
            f"{medals.get(place, f'{place}.')} **{name}** · {rank.correct:,} right "
            f"({percent(rank.correct, rank.asked)}%)",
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
                        f"{rank.correct:,} right",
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
    """Most right answers, for everything or for one topic."""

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
            f"{plural(profile.quizzes, 'quiz', 'quizzes')} played",
        ]
        if profile.group_quizzes:
            lines.append(
                f"🏆 Won {profile.wins} of {profile.group_quizzes} with others"
            )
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
