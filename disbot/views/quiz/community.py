"""Community quizzes: the screen where a member makes one, and the staff review.

Both show the right answers, so they are private. Every action goes through
:mod:`services.community_quiz_service`, which names the server and, for a maker,
the author.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services import community_quiz_service as service
from services.community_quiz_service import CommunityError
from services.quiz import community
from services.quiz.community import STATUS_TEXT, Item, Quiz
from services.quiz.config import SUBSYSTEM
from services.quiz.questions import MAX_OPTION_LEN, MAX_PROMPT_LEN
from services.settings_mutation import (
    SettingsMutationError,
    SettingsMutationPipeline,
    UnauthorizedSettingsMutationError,
)
from views.base import BaseView
from views.private_panel import defer_private_panel, private_response
from views.quiz.group import is_quiz_staff
from views.quiz.render import QUIZ_COLOR

PER_PAGE = 3  # a page always shows every letter of its questions
_TIMEOUT = 600
Screen = tuple[discord.Embed, "_Screen"]


def _pages(quiz: Quiz) -> int:
    return max(1, -(-len(quiz.items) // PER_PAGE))


def quiz_embed(quiz: Quiz, page: int, note: str = "") -> discord.Embed:
    """A quiz with its questions and answers, a few per page."""
    lines = [
        f"{STATUS_TEXT[quiz.status]} · {len(quiz.items)} of "
        f"{community.MAX_QUESTIONS} questions · by <@{quiz.author_id}>",
    ]
    if note:
        lines += ["", note]
    embed = discord.Embed(
        title=f"{community.EMOJI} {quiz.title}"[:256],
        description="\n".join(lines),
        color=QUIZ_COLOR,
    )
    first = page * PER_PAGE
    for number, item in enumerate(quiz.items[first : first + PER_PAGE], first + 1):
        embed.add_field(
            name=f"Question {number}", value=community.escape(item.prompt), inline=False
        )
        embed.add_field(
            name="Answers",
            value="\n".join(
                [
                    f"✅ {community.escape(item.answer)}",
                    *(f"✖️ {community.escape(w)}" for w in item.wrong),
                ],
            ),
            inline=False,
        )
    if _pages(quiz) > 1:
        embed.set_footer(text=f"Page {page + 1} of {_pages(quiz)}")
    return embed


class _Screen(BaseView):
    SUBSYSTEM = "quiz"
    STANDARD_NAV = False  # these screens have their own way back

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild_id: int,
    ) -> None:
        super().__init__(author, timeout=_TIMEOUT)
        self.author = author
        self.guild_id = guild_id

    def button(
        self,
        label: str,
        action: Callable[[discord.Interaction], Awaitable[None]],
        *,
        style: discord.ButtonStyle = discord.ButtonStyle.secondary,
        row: int = 1,
        disabled: bool = False,
    ) -> None:
        item: discord.ui.Button = discord.ui.Button(
            label=label,
            style=style,
            row=row,
            disabled=disabled,
        )
        item.callback = action  # type: ignore[method-assign,assignment]
        self.add_item(item)

    def select(
        self,
        placeholder: str,
        options: list[discord.SelectOption],
        action: Callable[[discord.Interaction, str], Awaitable[None]],
        *,
        row: int = 0,
    ) -> None:
        item: discord.ui.Select = discord.ui.Select(
            placeholder=placeholder,
            options=options,
            row=row,
        )

        async def _picked(interaction: discord.Interaction) -> None:
            await action(interaction, item.values[0])

        item.callback = _picked  # type: ignore[method-assign,assignment]
        self.add_item(item)

    async def show(
        self,
        interaction: discord.Interaction,
        build: Callable[[], Awaitable[Screen]],
    ) -> None:
        """Change something or read it, and put the next screen on this message."""
        if not await safe_defer(interaction):
            return
        try:
            embed, view = await build()
        except CommunityError as exc:
            await safe_followup(interaction, f"❌ {exc}", ephemeral=True)
            return
        view.message = interaction.message
        await safe_edit(interaction, embed=embed, view=view)


# ------------------------------------------------------------------- the maker


async def maker_list(
    author: discord.Member | discord.User,
    guild_id: int,
    note: str = "",
) -> Screen:
    """The member's own quizzes."""
    mine = [q for q in await service.of_server(guild_id) if q.author_id == author.id]
    lines = [
        "Write your own quiz. Staff read it, and after their yes it can be played "
        "in this server. Community quizzes give no points.",
        "",
    ]
    lines += [
        f"**{community.escape(q.title)}** · {q.count} questions · {STATUS_TEXT[q.status]}"
        for q in mine
    ] or ["You have no quiz here yet."]
    if note:
        lines += ["", note]
    embed = discord.Embed(
        title=f"{community.EMOJI} Make a quiz",
        description="\n".join(lines),
        color=QUIZ_COLOR,
    )
    return embed, _MakerList(author, guild_id, mine)


async def open_maker(interaction: discord.Interaction, guild_id: int) -> None:
    """From the quiz menu: always a private screen."""
    if not await defer_private_panel(interaction):
        return
    embed, view = await maker_list(interaction.user, guild_id)
    await private_response(interaction, embed, view)


class _MakerList(_Screen):
    def __init__(
        self,
        author: discord.Member | discord.User,
        guild_id: int,
        mine: list[Quiz],
    ) -> None:
        super().__init__(author, guild_id)
        if mine:
            self.select(
                "Open one of your quizzes",
                [
                    discord.SelectOption(
                        label=q.title[:100],
                        value=str(q.id),
                        description=STATUS_TEXT[q.status],
                    )
                    for q in mine  # at most MAX_QUIZZES, under Discord's 25
                ],
                self._open,
            )
        self.button("New quiz", self._new, style=discord.ButtonStyle.success)

    async def _open(self, interaction: discord.Interaction, value: str) -> None:
        await self.show(
            interaction,
            lambda: maker_quiz(self.author, self.guild_id, int(value)),
        )

    async def _new(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(TitleModal(self))


async def maker_quiz(
    author: discord.Member | discord.User,
    guild_id: int,
    quiz_id: int,
    page: int = 0,
    *,
    note: str = "",
    typed: tuple[int | None, tuple[str, ...]] | None = None,
) -> Screen:
    """One of the member's quizzes; ``typed`` is a question that was refused."""
    quiz = await service.get(guild_id, quiz_id)
    if quiz.author_id != author.id:
        raise CommunityError("That quiz is not yours.")
    page = min(page, _pages(quiz) - 1)
    view = _MakerQuiz(author, guild_id, quiz, page, typed)
    return quiz_embed(quiz, page, note), view


class _MakerQuiz(_Screen):
    def __init__(
        self,
        author: discord.Member | discord.User,
        guild_id: int,
        quiz: Quiz,
        page: int,
        typed: tuple[int | None, tuple[str, ...]] | None,
    ) -> None:
        super().__init__(author, guild_id)
        self.quiz = quiz
        self.page = page
        self.typed = typed
        first = page * PER_PAGE
        shown = quiz.items[first : first + PER_PAGE]
        if shown:
            self.select(
                "Change or remove a question on this page",
                [
                    discord.SelectOption(
                        label=f"{n}. {item.prompt}"[:100],
                        value=str(item.id),
                    )
                    for n, item in enumerate(shown, first + 1)
                ],
                self._pick,
            )
        self.button(
            "Add question",
            self._add,
            style=discord.ButtonStyle.success,
            disabled=len(quiz.items) >= community.MAX_QUESTIONS,
        )
        self.button(
            "Send to staff",
            self._send,
            style=discord.ButtonStyle.primary,
            disabled=quiz.status not in (community.DRAFT, community.REFUSED)
            or len(quiz.items) < community.MIN_QUESTIONS,
        )
        self.button("Rename", self._rename)
        self.button("Delete quiz", self._delete, style=discord.ButtonStyle.danger)
        self.button("↩ My quizzes", self._back, row=2)
        if _pages(quiz) > 1:
            self.button("◀", self._previous, row=2, disabled=page == 0)
            self.button("▶", self._next, row=2, disabled=page >= _pages(quiz) - 1)
        if typed is not None:
            self.button("Fix your question", self._fix, row=2)

    def reload(self, page: int | None = None, **kwargs: Any) -> Awaitable[Screen]:
        return maker_quiz(
            self.author,
            self.guild_id,
            self.quiz.id,
            self.page if page is None else page,
            **kwargs,
        )

    async def _pick(self, interaction: discord.Interaction, value: str) -> None:
        item = next(i for i in self.quiz.items if i.id == int(value))
        view = _OneQuestion(self, item)
        view.message = interaction.message
        embed = discord.Embed(
            title="Change this question?",
            description="\n".join(
                [
                    community.escape(item.prompt),
                    "",
                    f"✅ {community.escape(item.answer)}",
                    *(f"✖️ {community.escape(w)}" for w in item.wrong),
                    "",
                    "-# A changed quiz goes back to staff.",
                ],
            ),
            color=QUIZ_COLOR,
        )
        await safe_edit(interaction, embed=embed, view=view)

    async def _add(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(QuestionModal(self))

    async def _fix(self, interaction: discord.Interaction) -> None:
        item_id, values = self.typed  # type: ignore[misc]
        await interaction.response.send_modal(QuestionModal(self, item_id, values))

    async def _rename(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(TitleModal(self, self.quiz))

    async def _send(self, interaction: discord.Interaction) -> None:
        async def build() -> Screen:
            await service.submit(self.guild_id, self.quiz.id, self.author.id)
            return await self.reload(
                note="Sent. Staff find it under `/quizadmin` → Community quizzes.",
            )

        await self.show(interaction, build)

    async def _delete(self, interaction: discord.Interaction) -> None:
        view = _Confirm(self, self._really_delete, self.reload)
        view.message = interaction.message
        await safe_edit(
            interaction,
            embed=quiz_embed(self.quiz, self.page, "**Delete this quiz for good?**"),
            view=view,
        )

    async def _really_delete(self) -> Screen:
        await service.delete_own(self.guild_id, self.quiz.id, self.author.id)
        return await maker_list(self.author, self.guild_id, "Deleted.")

    async def _back(self, interaction: discord.Interaction) -> None:
        await self.show(interaction, lambda: maker_list(self.author, self.guild_id))

    async def _previous(self, interaction: discord.Interaction) -> None:
        await self.show(interaction, lambda: self.reload(self.page - 1))

    async def _next(self, interaction: discord.Interaction) -> None:
        await self.show(interaction, lambda: self.reload(self.page + 1))


class _OneQuestion(_Screen):
    def __init__(self, page: _MakerQuiz, item: Item) -> None:
        super().__init__(page.author, page.guild_id)
        self.page = page
        self.item = item
        self.button("Edit", self._edit, style=discord.ButtonStyle.primary)
        self.button("Remove", self._remove, style=discord.ButtonStyle.danger)
        self.button("↩ Back", self._back)

    async def _edit(self, interaction: discord.Interaction) -> None:
        item = self.item
        values = (item.prompt, item.answer, *item.wrong)
        await interaction.response.send_modal(
            QuestionModal(self.page, item.id, values),
        )

    async def _remove(self, interaction: discord.Interaction) -> None:
        async def build() -> Screen:
            await service.remove_question(
                self.guild_id,
                self.page.quiz.id,
                self.author.id,
                self.item.id,
            )
            return await self.page.reload()

        await self.show(interaction, build)

    async def _back(self, interaction: discord.Interaction) -> None:
        await self.show(interaction, self.page.reload)


class _Confirm(_Screen):
    def __init__(
        self,
        page: _Screen,
        yes: Callable[[], Awaitable[Screen]],
        no: Callable[[], Awaitable[Screen]],
    ) -> None:
        super().__init__(page.author, page.guild_id)
        self.page = page
        self._yes, self._no = yes, no
        self.button("Yes, delete", self._do, style=discord.ButtonStyle.danger)
        self.button("Keep it", self._keep)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await self.page.interaction_check(interaction)

    async def _do(self, interaction: discord.Interaction) -> None:
        await self.show(interaction, self._yes)

    async def _keep(self, interaction: discord.Interaction) -> None:
        await self.show(interaction, self._no)


class TitleModal(discord.ui.Modal, title="Your quiz"):  # type: ignore[call-arg]
    """The name of a new quiz, or a new name for one."""

    def __init__(self, page: _Screen, quiz: Quiz | None = None) -> None:
        super().__init__()
        self.page = page
        self.quiz = quiz
        self.name: discord.ui.TextInput = discord.ui.TextInput(
            label="Title",
            placeholder="What is it about?",
            default=quiz.title if quiz else None,
            max_length=community.MAX_TITLE_LEN,
        )
        self.add_item(self.name)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        page = self.page

        async def build() -> Screen:
            if self.quiz is None:
                quiz_id = await service.create(
                    page.guild_id,
                    page.author.id,
                    self.name.value,
                )
            else:
                quiz_id = self.quiz.id
                await service.rename(
                    page.guild_id,
                    quiz_id,
                    page.author.id,
                    self.name.value,
                )
            return await maker_quiz(page.author, page.guild_id, quiz_id)

        await page.show(interaction, build)


class QuestionModal(discord.ui.Modal, title="Question"):  # type: ignore[call-arg]
    """A Discord form holds five fields: exactly one question."""

    _LABELS = (
        "Question",
        "Right answer",
        "Wrong answer 1",
        "Wrong answer 2",
        "Wrong answer 3",
    )

    def __init__(
        self,
        page: _MakerQuiz,
        item_id: int | None = None,
        values: tuple[str, ...] = (),
    ) -> None:
        super().__init__()
        self.page = page
        self.item_id = item_id
        self.inputs: list[discord.ui.TextInput] = []
        for index, label in enumerate(self._LABELS):
            box: discord.ui.TextInput = discord.ui.TextInput(
                label=label,
                default=values[index] if values else None,
                max_length=MAX_PROMPT_LEN if index == 0 else MAX_OPTION_LEN,
                style=(
                    discord.TextStyle.paragraph
                    if index == 0
                    else discord.TextStyle.short
                ),
            )
            self.inputs.append(box)
            self.add_item(box)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        page = self.page
        prompt, answer, *wrong = (box.value for box in self.inputs)

        async def build() -> Screen:
            args = (page.guild_id, page.quiz.id, page.author.id)
            try:
                if self.item_id is None:
                    await service.add_question(*args, prompt, answer, tuple(wrong))
                else:
                    await service.edit_question(
                        *args,
                        self.item_id,
                        prompt,
                        answer,
                        tuple(wrong),
                    )
            except CommunityError as exc:
                return await page.reload(
                    note=f"❌ {exc}",
                    typed=(self.item_id, (prompt, answer, *wrong)),
                )
            last = 99 if self.item_id is None else page.page
            return await page.reload(last)

        await page.show(interaction, build)


# ------------------------------------------------------------------- the staff


class _Staff(_Screen):
    """Every press checks the rights again."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild_id: int,
        cog: Any,
    ) -> None:
        super().__init__(author, guild_id)
        self.cog = cog

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not await super().interaction_check(interaction):
            return False
        if is_quiz_staff(interaction.user):
            return True
        await safe_followup(
            interaction,
            "❌ You need the **Manage Channels** permission for this.",
            ephemeral=True,
        )
        return False


async def staff_list(
    author: discord.Member | discord.User,
    guild_id: int,
    cog: Any,
    note: str = "",
) -> Screen:
    """The channels, and every quiz of this server; waiting ones first."""
    policy = await cog.policy(guild_id)
    quizzes = sorted(
        await service.of_server(guild_id),
        key=lambda q: (q.status != community.WAITING, q.id),
    )
    channels = policy.community_channels
    lines = [
        "**Played in:** " + " ".join(f"<#{c}>" for c in channels)
        if channels
        else "Community quizzes are **off**. Choose channels to turn them on.",
        "",
    ]
    lines += [
        f"{STATUS_TEXT[q.status]} · **{community.escape(q.title)}** · {q.count} questions · "
        f"<@{q.author_id}>"
        for q in quizzes
    ] or ["Nobody has made a quiz yet."]
    if note:
        lines += ["", note]
    embed = discord.Embed(
        title=f"{community.EMOJI} Community quizzes",
        description="\n".join(lines),
        color=QUIZ_COLOR,
    )
    return embed, _StaffList(author, guild_id, cog, channels, quizzes)


class _ChannelPick(discord.ui.ChannelSelect):
    def __init__(self, page: _StaffList, chosen: tuple[int, ...]) -> None:
        guild = page.cog.bot.get_guild(page.guild_id)
        super().__init__(
            placeholder="Channels for community quizzes (none: off)",
            min_values=0,
            max_values=community.MAX_CHANNELS,
            channel_types=[
                discord.ChannelType.text,
                discord.ChannelType.news,
                discord.ChannelType.voice,
                discord.ChannelType.forum,
            ],
            default_values=[
                discord.SelectDefaultValue(
                    id=c,
                    type=discord.SelectDefaultValueType.channel,
                )
                for c in chosen
                if guild is not None and guild.get_channel(c) is not None
            ],
            row=1,
        )
        self.page = page

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.page.save(interaction, [channel.id for channel in self.values])


class _StaffList(_Staff):
    def __init__(
        self,
        author: discord.Member | discord.User,
        guild_id: int,
        cog: Any,
        channels: tuple[int, ...],
        quizzes: list[Quiz],
    ) -> None:
        super().__init__(author, guild_id, cog)
        if quizzes:
            self.select(
                "Read a quiz",
                [
                    discord.SelectOption(
                        label=q.title[:100],
                        value=str(q.id),
                        description=STATUS_TEXT[q.status],
                    )
                    for q in quizzes  # at most MAX_QUIZZES, under Discord's 25
                ],
                self._open,
            )
        self.add_item(_ChannelPick(self, channels))
        self.button("↩ Quiz admin", self._back, row=2)

    async def save(self, interaction: discord.Interaction, channels: list[int]) -> None:
        if not await safe_defer(interaction):
            return
        try:
            await SettingsMutationPipeline().set_value(
                interaction.guild,
                SUBSYSTEM,
                "community_channels",
                ",".join(str(c) for c in channels),
                interaction.user,
            )
        except UnauthorizedSettingsMutationError:
            await safe_followup(
                interaction,
                "Only server admins can change this.",
                ephemeral=True,
            )
            return
        except SettingsMutationError:
            await safe_followup(interaction, "That could not be saved.", ephemeral=True)
            return
        embed, view = await staff_list(self.author, self.guild_id, self.cog)
        view.message = interaction.message
        await safe_edit(interaction, embed=embed, view=view)

    async def _open(self, interaction: discord.Interaction, value: str) -> None:
        await self.show(
            interaction,
            lambda: staff_quiz(self.author, self.guild_id, self.cog, int(value)),
        )

    async def _back(self, interaction: discord.Interaction) -> None:
        from views.quiz.admin import open_admin

        if not await safe_defer(interaction):
            return
        embed, view = await open_admin(interaction.user, self.guild_id, self.cog)
        view.message = interaction.message
        await safe_edit(interaction, embed=embed, view=view)


async def staff_quiz(
    author: discord.Member | discord.User,
    guild_id: int,
    cog: Any,
    quiz_id: int,
    page: int = 0,
) -> Screen:
    quiz = await service.get(guild_id, quiz_id)
    return _review(author, guild_id, cog, quiz, page)


def _review(
    author: discord.Member | discord.User,
    guild_id: int,
    cog: Any,
    quiz: Quiz,
    page: int,
) -> Screen:
    page = min(page, _pages(quiz) - 1)
    return quiz_embed(quiz, page), _StaffQuiz(author, guild_id, cog, quiz, page)


class _StaffQuiz(_Staff):
    """The buttons decide about exactly the text that is on the screen."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild_id: int,
        cog: Any,
        quiz: Quiz,
        page: int,
    ) -> None:
        super().__init__(author, guild_id, cog)
        self.quiz = quiz
        self.page = page
        if _pages(quiz) > 1:
            self.button("◀", self._previous, row=0, disabled=page == 0)
            self.button("▶", self._next, row=0, disabled=page >= _pages(quiz) - 1)
        if quiz.status == community.WAITING:
            self.button("Approve", self._approve, style=discord.ButtonStyle.success)
            self.button("Refuse", self._refuse)
        self.button("Remove quiz", self._remove, style=discord.ButtonStyle.danger)
        self.button("↩ Back", self._back)

    async def turn(self, page: int | None = None) -> Screen:
        """Another page of the same text, so Approve covers only what was opened."""
        return _review(
            self.author,
            self.guild_id,
            self.cog,
            self.quiz,
            self.page if page is None else page,
        )

    async def _decide(self, interaction: discord.Interaction, approve: bool) -> None:
        async def build() -> Screen:
            await service.decide(
                self.guild_id,
                self.quiz.id,
                self.quiz.revision,
                approve=approve,
                staff_id=interaction.user.id,
            )
            return await staff_list(
                self.author,
                self.guild_id,
                self.cog,
                "Approved." if approve else "Refused.",
            )

        await self.show(interaction, build)

    async def _approve(self, interaction: discord.Interaction) -> None:
        await self._decide(interaction, True)

    async def _refuse(self, interaction: discord.Interaction) -> None:
        await self._decide(interaction, False)

    async def _remove(self, interaction: discord.Interaction) -> None:
        async def yes() -> Screen:
            await service.remove(self.guild_id, self.quiz.id, interaction.user.id)
            return await staff_list(self.author, self.guild_id, self.cog, "Removed.")

        view = _Confirm(self, yes, self.turn)
        view.message = interaction.message
        await safe_edit(
            interaction,
            embed=quiz_embed(self.quiz, self.page, "**Remove this quiz for good?**"),
            view=view,
        )

    async def _back(self, interaction: discord.Interaction) -> None:
        await self.show(
            interaction,
            lambda: staff_list(self.author, self.guild_id, self.cog),
        )

    async def _previous(self, interaction: discord.Interaction) -> None:
        await self.show(interaction, lambda: self.turn(self.page - 1))

    async def _next(self, interaction: discord.Interaction) -> None:
        await self.show(interaction, lambda: self.turn(self.page + 1))
