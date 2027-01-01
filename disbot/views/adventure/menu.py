"""The adventure menu: start one, go on with yours, and the endings you found."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from core.runtime.permission_checks import member_has_perms_or_owner
from services import adventure_service as service
from services import command_reach
from services.adventure import inventor, library, limits
from services.adventure.config import (
    LOBBY_TIME,
    PACES,
    Pace,
    members_can_start,
    pace_of,
)
from services.adventure.levels import LEVELS, NORMAL, Level
from services.adventure.places import place_id
from services.adventure.story import Story, stories
from services.adventure_service import AdventureError, Game
from services.setup_capabilities import embed_post_problem
from utils.discord_retry import DISCORD_ERRORS
from views.adventure.render import (
    ADVENTURE_COLOR,
    ADVENTURE_EMOJI,
    NO_PINGS,
    lobby_buttons,
    lobby_embed,
)
from views.base import BaseView, HubView
from views.navigation import attach_back_button


def is_staff(user: object) -> bool:
    """Who may end somebody else's adventure."""
    return member_has_perms_or_owner(user, manage_channels=True)


async def post_lobby(
    guild: discord.Guild | None,
    channel: Any,
    host: discord.Member | discord.User,
    *,
    story: str,
    level: int,
    pace: str,
) -> discord.Message:
    """Post an invitation in this channel (raises AdventureError)."""
    if guild is None or not hasattr(channel, "permissions_for"):
        raise AdventureError("Do this in a channel of a server.")
    if not (is_staff(host) or await members_can_start(guild.id)):
        raise AdventureError("In this server only staff can start an adventure.")
    refusal = await command_reach.public_refusal("adventure", channel, host)
    if refusal:
        raise AdventureError(refusal)
    problem = embed_post_problem(guild, channel)
    if problem:
        raise AdventureError(problem)
    game = await service.open_lobby(
        guild_id=guild.id,
        channel_id=channel.id,
        mode_channel_id=place_id(channel),
        host_id=host.id,
        story=story,
        level=level,
        pace=pace,
    )
    view = lobby_buttons(game)
    try:
        message = await channel.send(
            embed=lobby_embed(game),
            view=view,
            allowed_mentions=NO_PINGS,
        )
        await service.set_lobby_message(game.id, message.id)
        await service.mark_shown(game, None)
    except DISCORD_ERRORS as exc:
        await service.give_up(game.id, "The invitation could not be posted.")
        raise AdventureError(
            "Discord did not accept the message. Please try again.",
        ) from exc
    finally:
        if view is not None:
            view.stop()  # the router handles its presses
    return message


# ------------------------------------------------------------------- the home


def home_embed() -> discord.Embed:
    lines = [
        "Play a story together, or alone. You choose what happens, the dice decide "
        "whether it works, and one choice changes the next.",
        "",
    ]
    lines += [
        f"{story.emoji} **{story.title}** · {story.minutes}\n-# {story.teaser}"
        for story in stories().values()
    ]
    return discord.Embed(
        title=f"{ADVENTURE_EMOJI} Adventures",
        description="\n".join(lines),
        color=ADVENTURE_COLOR,
    )


def _attach_home_button(view: discord.ui.View) -> None:
    async def _build(
        interaction: discord.Interaction,
    ) -> tuple[discord.Embed, discord.ui.View]:
        home = AdventureHomeView(interaction.user)
        home.message = interaction.message
        return home_embed(), home

    attach_back_button(
        view,
        label="↩ Adventures",
        custom_id="adventure_menu:home",
        parent_builder=_build,
    )


class AdventureHomeView(HubView):
    """The front page of ``!adventure`` and ``/adventure``."""

    SUBSYSTEM = "adventure"

    def __init__(self, author: discord.Member | discord.User) -> None:
        super().__init__(author)
        if not is_staff(author):
            self.remove_item(self.board)

    @discord.ui.button(
        label="New adventure",
        emoji="▶️",
        style=discord.ButtonStyle.success,
        row=0,
    )
    async def new(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        if not await safe_defer(interaction):
            return
        view = await SetupView.of(interaction)
        await safe_edit(interaction, embed=view.build_embed(), view=view)

    @discord.ui.button(
        label="My adventures",
        emoji="📖",
        style=discord.ButtonStyle.primary,
        row=0,
    )
    async def mine(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        await show_adventures(interaction)

    @discord.ui.button(
        label="Post a start panel here",
        emoji="📌",
        style=discord.ButtonStyle.secondary,
        row=1,
    )
    async def board(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        """For staff: lasting buttons in this channel, for everybody."""
        # board imports this module, so the import waits for the press.
        from views.adventure.board import post_board

        if not is_staff(interaction.user):
            return
        if not await safe_defer(interaction, ephemeral=True, thinking=True):
            return
        try:
            message = await post_board(
                interaction.guild, interaction.channel, interaction.user
            )
        except AdventureError as exc:
            await safe_followup(interaction, f"❌ {exc}", ephemeral=True)
            return
        await safe_followup(
            interaction,
            f"📌 Posted: {message.jump_url}\nPin it so it is easy to find.",
            ephemeral=True,
        )


async def show_adventures(interaction: discord.Interaction) -> None:
    """Read the caller's current links without starting or changing a game."""
    guild = interaction.guild_id
    if (
        not guild
        or interaction.response.is_done()
        or not await safe_defer(interaction, ephemeral=True, thinking=True)
    ):
        return
    view = MineView(interaction.user)
    view.message = await interaction.edit_original_response(
        embed=mine_embed(
            await service.mine(guild, interaction.user.id),
            await service.endings_found(guild, interaction.user.id),
            await library.of_server(guild, place_id(interaction.channel)),
            viewer=interaction.user.id,
        ),
        view=view,
    )


# ---------------------------------------------------------------- the choosing


class SetupView(BaseView):
    """Story, level and pace on one page; the defaults are good."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        *,
        invented: Sequence[Story] = (),
        can_invent: bool = False,
    ) -> None:
        super().__init__(author)
        self.tales = {s.key: s for s in (*stories().values(), *invented)}
        self.can_invent = can_invent
        self.story: Story = next(iter(self.tales.values()))
        self.level: Level = NORMAL
        self.pace: Pace = pace_of("live")
        self._fill()

    @classmethod
    async def of(
        cls,
        interaction: discord.Interaction,
        story: Story | None = None,
    ) -> SetupView:
        """The page for this server, with the stories an AI wrote for it."""
        guild_id = interaction.guild_id or 0
        may_start = is_staff(interaction.user) or await members_can_start(guild_id)
        view = cls(
            interaction.user,
            invented=await library.of_server(guild_id, place_id(interaction.channel)),
            can_invent=may_start and await inventor.is_on(guild_id),
        )
        view.message = interaction.message
        if story is not None and story.key in view.tales:
            view.story = view.tales[story.key]
            view._fill()
        return view

    def _fill(self) -> None:
        self.clear_items()
        if len(self.tales) > 1:
            self.add_item(_StorySelect(self))
        for level in LEVELS.values():
            self.add_item(
                _Choice(self, "level", level, level.label, level.emoji, row=1),
            )
        for pace in PACES.values():
            self.add_item(_Choice(self, "pace", pace, pace.label, pace.emoji, row=2))
        self.add_item(_PostButton(self))
        if self.can_invent:
            self.add_item(_InventButton(self))
        if library.is_invented(self.story.key) and is_staff(self._author):
            self.add_item(_RemoveButton(self))
        _attach_home_button(self)

    def build_embed(self) -> discord.Embed:
        return discord.Embed(
            title=f"{self.story.emoji} {self.story.title}",
            description=(
                f"{self.story.teaser}\n"
                + (
                    "-# ✨ Written by the AI for this server.\n"
                    if library.is_invented(self.story.key)
                    else ""
                )
                + "\n"
                f"{self.level.emoji} **{self.level.label}**: "
                f"{self.level.description}\n"
                f"{self.pace.emoji} **{self.pace.label}**: {self.pace.description}\n\n"
                "The next step is an invitation in this channel. Up to four people "
                "pick a hero, or only you."
            ),
            color=ADVENTURE_COLOR,
        )

    async def redraw(self, interaction: discord.Interaction) -> None:
        self._fill()
        await safe_edit(interaction, embed=self.build_embed(), view=self)


class _StorySelect(discord.ui.Select):
    def __init__(self, setup: SetupView) -> None:
        super().__init__(
            placeholder="Which story",
            options=[
                discord.SelectOption(
                    label=story.title,
                    value=story.key,
                    emoji=story.emoji,
                    description=(
                        f"✨ by the AI, {story.minutes}"
                        if library.is_invented(story.key)
                        else story.minutes
                    ),
                    default=story.key == setup.story.key,
                )
                for story in setup.tales.values()
            ],
            row=0,
        )
        self.setup = setup

    async def callback(self, interaction: discord.Interaction) -> None:
        self.setup.story = self.setup.tales[self.values[0]]
        await self.setup.redraw(interaction)


class _Choice(discord.ui.Button):
    """One level or pace; the chosen one is pressed in."""

    def __init__(
        self,
        setup: SetupView,
        name: str,
        value: Level | Pace,
        label: str,
        emoji: str,
        *,
        row: int,
    ) -> None:
        chosen = getattr(setup, name) is value
        super().__init__(
            label=label,
            emoji=emoji,
            style=(
                discord.ButtonStyle.primary if chosen else discord.ButtonStyle.secondary
            ),
            disabled=chosen,
            row=row,
        )
        self.setup = setup
        self.name = name
        self.value = value

    async def callback(self, interaction: discord.Interaction) -> None:
        setattr(self.setup, self.name, self.value)
        await self.setup.redraw(interaction)


class _PostButton(discord.ui.Button):
    def __init__(self, setup: SetupView) -> None:
        super().__init__(
            label="Post the invitation",
            emoji="📣",
            style=discord.ButtonStyle.success,
            row=3,
        )
        self.setup = setup

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await safe_defer(interaction) or self.setup.is_finished():
            return
        self.setup.stop()  # no wait since the look: two presses, one invitation
        try:
            message = await post_lobby(
                interaction.guild,
                interaction.channel,
                interaction.user,
                story=self.setup.story.key,
                level=self.setup.level.key,
                pace=self.setup.pace.key,
            )
        except AdventureError as exc:
            again = await SetupView.of(interaction, self.setup.story)
            await safe_edit(interaction, embed=again.build_embed(), view=again)
            await safe_followup(interaction, f"❌ {exc}", ephemeral=True)
            return
        minutes = int(LOBBY_TIME.total_seconds() // 60)
        done = MineView(interaction.user)
        done.message = interaction.message
        await safe_edit(
            interaction,
            embed=discord.Embed(
                title=f"{ADVENTURE_EMOJI} Your invitation is posted",
                description=(
                    f"{message.jump_url}\n\nPick your hero there and press **Begin** "
                    f"when everybody is in. It stays open for {minutes} minutes."
                ),
                color=ADVENTURE_COLOR,
            ),
            view=done,
        )


# ------------------------------------------------------- stories by the AI


class _InventButton(discord.ui.Button):
    def __init__(self, setup: SetupView) -> None:
        super().__init__(
            label="Invent a story",
            emoji="✨",
            style=discord.ButtonStyle.primary,
            row=3,
        )
        self.setup = setup

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(_AboutBox(self.setup))


class _AboutBox(discord.ui.Modal, title="Invent a story"):
    about: discord.ui.TextInput = discord.ui.TextInput(
        label="What should it be about?",
        placeholder="A polite sea monster. Or leave it empty. The AI provider reads this.",
        max_length=inventor.MAX_ABOUT,
        required=False,
    )

    def __init__(self, setup: SetupView) -> None:
        super().__init__(timeout=600)
        self.setup = setup

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not await safe_defer(interaction) or self.setup.is_finished():
            return
        self.setup.stop()  # one story for one press
        most = await limits.of_guild(interaction.guild_id or 0)
        await safe_edit(
            interaction,
            embed=discord.Embed(
                title="✨ The AI writes a story",
                description=(
                    "This takes about a minute. Then the bot plays it a few hundred "
                    "times to see that it is fair, and shows it here.\n\n"
                    f"-# At most {most.stories_a_day} a day for this server."
                ),
                color=ADVENTURE_COLOR,
            ),
            view=discord.ui.View(),
        )
        story, problem = None, ""
        try:
            story = await inventor.invent(
                interaction.guild_id or 0,
                str(self.about.value),
                channel_id=place_id(interaction.channel),
            )
        except AdventureError as exc:
            problem = str(exc)
        view = await SetupView.of(interaction, story)
        await safe_edit(interaction, embed=view.build_embed(), view=view)
        if problem:
            await safe_followup(interaction, f"❌ {problem}", ephemeral=True)


class _RemoveButton(discord.ui.Button):
    """For staff; the second press does it."""

    def __init__(self, setup: SetupView) -> None:
        super().__init__(
            label="Remove this story",
            emoji="🗑️",
            style=discord.ButtonStyle.secondary,
            row=3,
        )
        self.setup = setup
        self.is_sure = False

    async def callback(self, interaction: discord.Interaction) -> None:
        if not is_staff(interaction.user):
            return
        if not self.is_sure:
            self.is_sure, self.label = True, "Really remove it?"
            self.style = discord.ButtonStyle.danger
            await safe_edit(
                interaction,
                embed=self.setup.build_embed(),
                view=self.setup,
            )
            return
        if not await safe_defer(interaction):
            return
        problem = ""
        try:
            await library.remove(interaction.guild_id or 0, self.setup.story.key)
        except library.LibraryError as exc:
            problem = str(exc)
        self.setup.stop()
        view = await SetupView.of(interaction)
        await safe_edit(interaction, embed=view.build_embed(), view=view)
        if problem:
            await safe_followup(interaction, f"❌ {problem}", ephemeral=True)


# ---------------------------------------------------------------- my own page


class MineView(BaseView):
    """A page with only the way back."""

    def __init__(self, author: discord.Member | discord.User) -> None:
        super().__init__(author)
        _attach_home_button(self)


def _link(game: Game) -> str:
    place = game.thread_id or game.channel_id
    message = game.message_id
    if message is None and game.lobby_id is not None:
        place, message = game.channel_id, game.lobby_id
    if message is None:
        return f"<#{place}>"
    label = "Open game" if game.message_id is not None else "Open lobby"
    return f"[{label}](https://discord.com/channels/{game.guild_id}/{place}/{message})"


def in_progress(game: Game, *, viewer: int | None = None) -> str:
    """One adventure in a line: where it is, and the way back to it."""
    title = game.story.title if game.story else "A story that is gone"
    state = {service.LOBBY: "gathering players", service.PAUSED: "paused"}.get(
        game.status,
        f"turn {game.state.turn}" if game.state else "",
    )
    if viewer is not None:
        if game.shown < game.revision:
            state += " · Updating the game message"
        elif game.status == service.PAUSED:
            state += " · Press **Go on** to resume"
        elif game.status == service.ACTIVE and game.state and game.can_go_on:
            if viewer in game.state.choices:
                state += " · Choice saved. You can still change it"
            elif any(hero.user_id == viewer for hero in game.state.waiting_for):
                state += " · Your move"
            else:
                state += " · Waiting for the party"
    return f"{game.level.emoji} {title} · {state} · {_link(game)}"


def mine_embed(
    games: list[Game],
    found: dict[str, dict[str, int]],
    invented: Sequence[Story] = (),
    *,
    viewer: int | None = None,
) -> discord.Embed:
    lines = ["**In progress**"]
    lines += [in_progress(game, viewer=viewer) for game in games]
    if not games:
        lines.append("No active games here. Choose Adventures below to start one.")
    # Of the AI's stories only the ones this member finished, or it is a long list.
    told = [story for story in invented if story.key in found]
    for story in (*stories().values(), *told):
        got = found.get(story.key, {})
        known = {key: ending for key, ending in story.endings.items() if key in got}
        lines += [
            "",
            f"**{story.title}** · {len(known)} of {len(story.endings)} endings found",
        ]
        lines += [
            f"{ending.emoji} {ending.title}"
            + (f" · {got[key]} times" if got[key] > 1 else "")
            for key, ending in known.items()
        ]
    body = "\n".join(lines)
    if len(body) > 4096:
        note = "\n\nSome entries are omitted because this list is long."
        body = body[: 4096 - len(note) + 1].rsplit("\n", 1)[0] + note
    return discord.Embed(
        title="📖 My adventures",
        description=body,
        color=ADVENTURE_COLOR,
    )


__all__ = [
    "AdventureHomeView",
    "MineView",
    "SetupView",
    "home_embed",
    "in_progress",
    "is_staff",
    "mine_embed",
    "post_lobby",
]
