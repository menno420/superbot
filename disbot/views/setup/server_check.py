"""Check my setup: a card, the finding in words, and a button to the fix.

Private. Rights are read again at every press. The text says everything the card
shows; **Text only** and a failed picture leave the same screen without it.
"""

from __future__ import annotations

import io
import logging

import discord

from core.runtime.interaction_helpers import safe_defer, safe_followup
from services import setup_access, setup_session
from services.score_picture_service import draw, load_style, scene_for
from services.server_check import SPAM, Coverage, Item, ServerCheck, collect
from services.setup_permission_guide import PERMISSIONS
from utils.check_card import Row, render_check_card, render_places_card
from utils.progress import count_bar
from utils.scenes import PLAIN
from utils.ux_patterns.states import State
from views.base import BaseView
from views.setup.changes import clip

logger = logging.getLogger("bot.views.setup.server_check")

_DENIED = "Only people who may set up this server can see this."
_FILE = "server-check.jpg"


def _names(items: list[Item]) -> str:
    return " · ".join(item.label for item in items)


def rows_of(check: ServerCheck) -> list[Row]:
    """The bars. Each says what it is out of; there is no total score."""
    saved, working = len(check.saved), len(check.working)
    rows = [
        Row(
            "Set up",
            f"{saved} of {len(check.items)}",
            ((saved, State.WORKING), (len(check.items) - saved, State.OFF)),
        )
    ]
    if saved:
        by_state = [
            (sum(item.state is state for item in check.saved), state) for state in State
        ]
        rows.append(Row("Working", f"{working} of {saved}", tuple(by_state)))
    places = check.coverage
    if places is not None and places.total:
        rows.append(
            Row(
                "Channels I can filter",
                f"{places.works} of {places.total}",
                ((places.works, State.WORKING), (places.blocked, State.BLOCKED)),
            )
        )
    return rows


def check_embed(check: ServerCheck) -> discord.Embed:
    """What needs somebody first, then what is fine."""
    attention = check.attention
    if attention:
        state = attention[0].state
        count = len(attention)
        title = state.says(
            "One thing needs you" if count == 1 else f"{count} things need you"
        )
    elif check.saved:
        state = State.WORKING
        title = state.says("Everything you set up works")
    else:
        state = State.OFF
        title = "Nothing is set up yet"
    embed = discord.Embed(title=title, color=state.color)
    embed.description = "\n".join(
        f"{item.state.sign} **{item.label}**\n{item.note}" for item in attention
    )
    if not check.saved:
        embed.description = "Choose what you want with `/setup`. All of it is optional."
    for row in rows_of(check):
        done, _, total = row.value.partition(" of ")
        embed.add_field(
            name=row.label, value=count_bar(int(done), int(total)), inline=False
        )
    if check.working and attention:
        embed.add_field(name="Fine", value=_names(check.working), inline=False)
    off = [item for item in check.items if item.state is State.OFF]
    if off and check.saved:
        embed.add_field(
            name=State.OFF.says("Not set up · only if you want it"),
            value=_names(off),
            inline=False,
        )
    return embed


def _permission_names(missing: tuple[str, ...]) -> str:
    names = [
        PERMISSIONS[key].name if key in PERMISSIONS else key.replace("_", " ").title()
        for key in missing
    ]
    return " and ".join(f"**{name}**" for name in names) or "**Manage Messages**"


def places_embed(places: Coverage) -> discord.Embed:
    """Where it works, by category, and how to change that in Discord."""
    state = State.PARTLY if places.blocked else State.WORKING
    embed = discord.Embed(
        title="Where can I remove spam?",
        description=f"In {places.works} of {places.total} text channels.",
        color=state.color,
    )
    lines = []
    for group in places.groups[:12]:
        lines.append(f"**{group.name}** · {len(group.works)} of {group.total}")
        for sign, channels in (
            (State.WORKING.sign, group.works),
            (State.BLOCKED.sign, group.blocked),
        ):
            if channels:
                more = len(channels) - 4
                lines.append(
                    f"{sign} {' '.join(channels[:4])}"
                    + (f" and {more} more" if more > 0 else "")
                )
    embed.add_field(name="By category", value=clip(lines), inline=False)
    if places.blocked:
        embed.add_field(
            name="How to fix",
            value=(
                f"In Discord, open the settings of a category or channel → "
                f"Permissions → my role, and allow {_permission_names(places.missing)}. "
                "Do it only where you want me to remove spam. I never need "
                "Administrator for this."
            ),
            inline=False,
        )
    small = []
    if places.exempt:
        small.append(f"{places.exempt} left out by your own choice.")
    if places.unknown:
        small.append(f"{places.unknown} could not be checked.")
    if places.hidden:
        small.append(f"{places.hidden} counted that you cannot see.")
    small.append("Threads, forums and voice chats are not counted.")
    embed.set_footer(text=" ".join(small))
    return embed


def permission_embed(item: Item) -> discord.Embed:
    """What to allow in Discord, for a problem no setting of mine can solve."""
    embed = discord.Embed(
        title=State.NEEDS_YOU.says(f"Fix {item.label}"),
        description=item.note,
        color=State.NEEDS_YOU.color,
    )
    embed.add_field(
        name="In Discord",
        value=(
            "1. Open Server Settings → Roles\n"
            "2. Choose my role\n"
            f"3. Under Permissions, allow {_permission_names(item.missing)}\n"
            "4. Drag my role above the members I should be able to act on"
        ),
        inline=False,
    )
    embed.add_field(
        name="Only if you want it",
        value=(
            "Leave out what you never want me to do. Your staff can still do it "
            "in Discord itself. I never need Administrator."
        ),
        inline=False,
    )
    embed.set_footer(text="Then press Check again on the server check.")
    return embed


async def _may(interaction: discord.Interaction) -> discord.Member | None:
    """The member, if they may look at this server's setup right now."""
    member, guild = interaction.user, interaction.guild
    if guild is None or not isinstance(member, discord.Member):
        return None
    if member.guild.id != guild.id:
        return None
    try:
        session = await setup_session.resume_session(guild.id)
    except Exception:
        logger.exception("server_check: session read failed (guild=%s)", guild.id)
        session = None
    return member if setup_access.can_run_readiness(member, session) else None


async def _scene(guild_id: int) -> str:
    """The background this server chose for its cards."""
    try:
        return scene_for(await load_style(guild_id)) or PLAIN
    except Exception:
        logger.exception("server_check: style read failed (guild=%s)", guild_id)
        return PLAIN


class ServerCheckView(BaseView):
    """Buttons under the check; which ones depends on what was found."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        check: ServerCheck,
        *,
        pictures: bool = True,
        places: bool = False,
    ) -> None:
        super().__init__(author, public=False, timeout=600)
        self.check = check
        self.pictures = pictures
        self.places = places
        first = check.attention[0] if check.attention else None
        covered = check.coverage
        if places:
            self.remove_item(self._fix)
            self.remove_item(self._where)
        else:
            self.remove_item(self._back)
            if first is None:
                self.remove_item(self._fix)
            else:
                self._fix.label = f"Fix: {first.label}"[:80]
            if (
                covered is None
                or not covered.groups
                or (first is not None and first.key == SPAM and covered.blocked)
            ):
                # The fix button already opens the same page.
                self.remove_item(self._where)
        self._mode.label = "Text only" if pictures else "Show the card"

    def embed(self) -> discord.Embed:
        if self.places and self.check.coverage is not None:
            return places_embed(self.check.coverage)
        return check_embed(self.check)

    async def picture(self, guild_id: int) -> bytes | None:
        if not self.pictures:
            return None
        scene = await _scene(guild_id)
        covered = self.check.coverage
        if self.places and covered is not None:
            places = [(g.name, len(g.works), len(g.blocked)) for g in covered.groups]
            return await draw(
                lambda: render_places_card("Where can I remove spam?", places, scene)
            )
        rows = rows_of(self.check)
        return await draw(lambda: render_check_card("Server check", rows, scene))

    async def screen(self, guild_id: int) -> tuple[discord.Embed, discord.File | None]:
        """The screen, with its card when there is one."""
        embed = self.embed()
        data = await self.picture(guild_id)
        if data is None:
            return embed, None
        spoken = f"{embed.title}. " + " ".join(
            f"{field.name}: {field.value}." for field in embed.fields
        )
        file = discord.File(
            io.BytesIO(data),
            filename=_FILE,
            description=spoken.replace("*", "")
            .replace("▰", "")
            .replace("▱", "")[:1024],
        )
        if not self.places:
            # The card shows the bars; the same numbers twice is clutter.
            for row in rows_of(self.check):
                for at, shown in enumerate(embed.fields):
                    if shown.name == row.label:
                        embed.remove_field(at)
                        break
        embed.set_image(url=f"attachment://{_FILE}")
        return embed, file

    async def _show(
        self, interaction: discord.Interaction, view: ServerCheckView
    ) -> None:
        guild_id = interaction.guild_id or 0
        embed, file = await view.screen(guild_id)
        try:
            await interaction.edit_original_response(
                embed=embed, view=view, attachments=[file] if file else []
            )
        except discord.HTTPException:
            if file is None:
                raise
            logger.warning("server_check: card not accepted, text only")
            view.pictures = False
            view._mode.label = "Show the card"
            await interaction.edit_original_response(
                embed=view.embed(), view=view, attachments=[]
            )
        self.stop()

    async def _again(
        self,
        interaction: discord.Interaction,
        *,
        pictures: bool | None = None,
        places: bool | None = None,
    ) -> None:
        """Check rights and the server again, then draw what was asked for."""
        if not await safe_defer(interaction):
            return
        member = await _may(interaction)
        if member is None or interaction.guild is None:
            await safe_followup(interaction, _DENIED, ephemeral=True)
            return
        check = await collect(interaction.guild, member)
        view = ServerCheckView(
            self._author,
            check,
            pictures=self.pictures if pictures is None else pictures,
            places=(self.places if places is None else places)
            and check.coverage is not None,
        )
        await self._show(interaction, view)

    @discord.ui.button(label="Fix", style=discord.ButtonStyle.primary)
    async def _fix(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        first = self.check.attention[0]
        covered = self.check.coverage
        if first.key == SPAM and covered is not None and covered.blocked:
            await self._again(interaction, places=True)
            return
        if first.missing:
            await interaction.response.send_message(
                embed=permission_embed(first), ephemeral=True
            )
            return
        from views.settings.destinations import DestinationError, open_destination

        if not await safe_defer(interaction, ephemeral=True, thinking=True):
            return
        if await _may(interaction) is None:
            await safe_followup(interaction, _DENIED, ephemeral=True)
            return
        try:
            embed, view = await open_destination(interaction, first.destination)
        except DestinationError as exc:
            await safe_followup(interaction, str(exc), ephemeral=True)
            return
        await safe_followup(interaction, embed=embed, view=view, ephemeral=True)

    @discord.ui.button(label="Show channels", style=discord.ButtonStyle.secondary)
    async def _where(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await self._again(interaction, places=True)

    @discord.ui.button(label="◀ Server check", style=discord.ButtonStyle.primary)
    async def _back(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await self._again(interaction, places=False)

    @discord.ui.button(label="Check again", style=discord.ButtonStyle.secondary)
    async def _once_more(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await self._again(interaction)

    @discord.ui.button(label="Text only", style=discord.ButtonStyle.secondary)
    async def _mode(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await self._again(interaction, pictures=not self.pictures)


async def send_server_check(interaction: discord.Interaction) -> bool:
    """Answer a deferred press privately; ``False`` when it was refused."""
    member = await _may(interaction)
    if member is None or interaction.guild is None:
        await safe_followup(interaction, _DENIED, ephemeral=True)
        return False
    view = ServerCheckView(member, await collect(interaction.guild, member))
    embed, file = await view.screen(interaction.guild.id)
    sent = await safe_followup(
        interaction, embed=embed, view=view, file=file, ephemeral=True
    )
    if sent is None and file is not None:
        view.pictures = False
        view._mode.label = "Show the card"
        await safe_followup(interaction, embed=view.embed(), view=view, ephemeral=True)
    return True


__all__ = [
    "ServerCheckView",
    "check_embed",
    "permission_embed",
    "places_embed",
    "rows_of",
    "send_server_check",
]
