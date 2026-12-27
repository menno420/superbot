"""The screens of posts on a schedule: ``/posts``, ``!posts`` and 📣 Posts in the hub.

Private to one administrator. The shortest way is New post → one form → a page that is
ready → Save; the rest sits in menus on that page. Nothing is decided here: the checks
and the words come from :mod:`services.scheduled_posts`, the writes go through
:class:`services.automation_mutation.AutomationMutationPipeline`.

What somebody typed lives in one :class:`Typed`, which every redraw carries along. A
screen waits 14 minutes, because Discord lets a private answer be changed for 15.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, cast
from zoneinfo import ZoneInfo

import discord
from discord.utils import escape_markdown

from core.runtime.guild_resources import resolve_role
from core.runtime.interaction_helpers import (
    SourcePanel,
    safe_defer,
    safe_edit,
    safe_followup,
)
from services import scheduled_posts
from services.automation_mutation import (
    AutomationMutationError,
    AutomationMutationPipeline,
    UnauthorizedAutomationMutationError,
    UnknownAutomationRuleError,
)
from services.scheduled_posts import PostError
from utils import schedule_times
from utils.ui_constants import ADMIN_COLOR
from views.base import BaseView

logger = logging.getLogger("bot.views.posts")

_WAIT = 14 * 60
_ONLY_ADMINS = "Only administrators can plan posts."
_GONE = "That post is not there any more."
_PAST = "That time is already past. Choose a later one."
_BANNERS = {
    "off": (
        "⏸️ **Posts do not go out yet.** You can prepare everything now. They start "
        "when posts are switched on for SuperBot; times that pass before then are "
        "not sent later."
    ),
    "stuck": "⚠️ The clock has not moved for a few minutes. Posts may be late.",
}
#: The list has 4096 letters in total; the rest is for the lines around the posts.
_LIST_ROOM = 3300


# ---------------------------------------------------------------------------
# Words
# ---------------------------------------------------------------------------


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _city(zone: str) -> str:
    return zone.rsplit("/", 1)[-1].replace("_", " ")


def _clip(text: str, most: int) -> str:
    return text if len(text) <= most else text[: most - 1] + "…"


def _moment(when: datetime | str, zone: str) -> str:
    """Like: tomorrow at 08:00, or Mon 28 Dec at 08:00."""
    if isinstance(when, str):
        when = datetime.fromisoformat(when)
    place = ZoneInfo(zone or "UTC")
    local, today = when.astimezone(place), _now().astimezone(place).date()
    near = {-1: "yesterday", 0: "today", 1: "tomorrow"}
    day = near.get((local.date() - today).days) or f"{local:%a} {local.day} {local:%b}"
    return f"{day} at {local:%H:%M}"


def _embed(title: str, *parts: str) -> discord.Embed:
    banner = _BANNERS.get(scheduled_posts.clock_state(), "")
    return discord.Embed(
        title=title,
        description="\n\n".join(filter(None, (banner, *parts))),
        color=ADMIN_COLOR,
    )


def _channel_words(post: Mapping[str, Any]) -> str:
    channel = post["channel"]
    if channel and channel["name"]:
        return f"<#{channel['id']}>"
    return "a channel that is gone"


def _already_sent(post: Mapping[str, Any]) -> bool:
    """A post for one date that went out, and that nobody gave a new date."""
    return bool(
        not post["next"]
        and post["when"].get("repeat") == "once"
        and post["last"]
        and post["last"]["status"] == "success"
    )


def _state(post: Mapping[str, Any], zone: str) -> tuple[str, str]:
    """An emoji, and what happens next in words."""
    if post["problem"]:
        return "⚠️", post["problem"]
    if _already_sent(post):
        return "✅", f"sent {_moment(post['last']['at'], zone)}"
    if not post["on"]:
        return "⏸️", "paused"
    if post["next"]:
        return "🟢", f"next: {_moment(post['next'][0], zone)}"
    return "⚠️", "It has no next time. Open it and choose the time again."


def _maker_words(post: Mapping[str, Any]) -> str:
    maker = post["made_by"]
    if not maker:
        return ""
    if not maker["name"]:
        return "Made by somebody who left the server, so no longer staff"
    left = "" if maker["staff"] else " (no longer staff)"
    return f"Made by {escape_markdown(maker['name'])}{left}"


def _last_words(post: Mapping[str, Any], zone: str) -> str:
    last = post["last"]
    if not last:
        return ""
    at = _moment(last["at"], zone)
    if last["status"] == "missed":
        return f"The last one, {at}, was missed."
    if last["status"] == "failure":
        return f"The last one, {at}, did not go out."
    if last["status"] in ("unknown", "running"):
        return (
            f"The last one, {at}, may or may not be there: look in "
            f"{_channel_words(post)}. SuperBot never sends it twice."
        )
    link = f" · [Open it]({last['link']})" if last["link"] else ""
    return f"Last time: {at}{link}"


def _list_words(posts: list[dict[str, Any]], zone: str) -> str:
    blocks = []
    for post in posts:
        emoji, after = _state(post, zone)
        lines = [
            f"{emoji} **{escape_markdown(post['name'])}** · {_channel_words(post)}"
        ]
        if post["problem"]:
            lines.append(after)
        else:
            lines.append(" · ".join(filter(None, (post["when_words"], after))))
        if post["made_by"] and not post["made_by"]["staff"]:
            lines.append(_maker_words(post))
        blocks.append(_clip("\n".join(lines), _LIST_ROOM // len(posts)))
    return "\n".join(blocks)


# ---------------------------------------------------------------------------
# What somebody typed
# ---------------------------------------------------------------------------


@dataclass
class Typed:
    """A post while somebody is writing it. ``time`` and ``date`` are as typed."""

    zone: str
    channel_id: int = 0
    rule_id: int | None = None
    name: str = ""
    text: str = ""
    title: str = ""  # only the website can set one; kept as it is
    repeat: str = "daily"  # "daily", "weekly", "once", or minutes: "180"
    time: str = ""
    days: list[int] = field(default_factory=list)
    date: str = ""
    ping: int = 0
    more: bool = False
    stored: tuple[str, str, dict[str, Any]] | None = None  # repeat, time, config

    @property
    def is_interval(self) -> bool:
        return self.repeat.isdigit()

    @classmethod
    def of(cls, post: Mapping[str, Any], zone: str) -> Typed:
        when, repeat = dict(post["when"]), str(post["when"].get("repeat") or "daily")
        at, day = str(when.get("time") or ""), str(when.get("date") or "")
        if post["trigger_kind"] == "interval":
            repeat = str(when.get("interval_minutes") or 60)
            try:
                start = datetime.fromisoformat(str(when.get("start_at")))
            except ValueError:  # from before a fixed start was kept
                start = _now().replace(second=0, microsecond=0)
                when["start_at"] = start.isoformat()
            at = f"{start.astimezone(ZoneInfo(zone)):%H:%M}"
        try:
            on = schedule_times.parse_date(day)
            day = f"{on.day} {on:%b %Y}"
        except ValueError:
            pass
        return cls(
            zone=zone,
            channel_id=int((post["channel"] or {}).get("id") or 0),
            rule_id=int(post["id"]),
            name=post["name"],
            text=post["text"],
            title=post["title"],
            repeat=repeat,
            time=at,
            days=[int(d) for d in when.get("days") or ()],
            date=day,
            ping=int((post["ping"] or {}).get("id") or 0),
            stored=(repeat, at, when),
        )

    def plan(self) -> tuple[str, dict[str, Any]]:
        """The trigger as the service wants it."""
        if not self.is_interval:
            return "scheduled_time", {
                "repeat": self.repeat,
                "time": self.time,
                "days": self.days,
                "date": self.date,
            }
        if self.stored and (self.stored[0], self.stored[1]) == (
            self.repeat,
            self.time,
        ):
            return "interval", self.stored[2]
        try:
            at = schedule_times.parse_time(self.time)
        except ValueError as exc:
            raise PostError(str(exc)) from exc
        # Counted from that time today or, when it is still to come, yesterday.
        place = ZoneInfo(self.zone)
        now = _now().astimezone(place)
        start = datetime.combine(now.date(), at, tzinfo=place)
        if start > now:
            start = datetime.combine(now.date() - timedelta(days=1), at, tzinfo=place)
        return "interval", {
            "interval_minutes": int(self.repeat),
            "start_at": start.astimezone(timezone.utc).isoformat(),
        }

    def asked(self) -> dict[str, Any]:
        """The arguments that ``check`` and ``save_post`` share."""
        kind, config = self.plan()
        return {
            "name": self.name,
            "channel_id": self.channel_id,
            "trigger_kind": kind,
            "trigger_config": config,
            "text": self.text,
            "title": self.title,
            "ping_role_id": self.ping or None,
        }

    def checked(self, guild: discord.Guild) -> scheduled_posts.Draft:
        """The post as it will be kept; :class:`PostError` when it can not be."""
        old = {"trigger_config": self.stored[2]} if self.stored else None
        return scheduled_posts.check(guild, old=old, **self.asked())


# ---------------------------------------------------------------------------
# What every screen shares
# ---------------------------------------------------------------------------


async def _may(interaction: discord.Interaction) -> bool:
    from governance.capability import actor_holds_capability

    may = await actor_holds_capability(
        interaction.user,
        interaction.guild,
        scheduled_posts.CAPABILITY,
    )
    return may.allowed


async def _refused(interaction: discord.Interaction) -> bool:
    if await _may(interaction):
        return False
    await interaction.response.send_message(_ONLY_ADMINS, ephemeral=True)
    return True


async def _problem_of(work: Awaitable[Any]) -> tuple[Any, str]:
    """The result of a change, or the words why it did not happen."""
    try:
        return await work, ""
    except PostError as exc:
        return None, exc.words
    except UnknownAutomationRuleError:
        return None, _GONE
    except UnauthorizedAutomationMutationError:
        return None, _ONLY_ADMINS
    except AutomationMutationError:
        logger.exception("posts: a change was refused")
    except Exception:  # noqa: BLE001 — the person keeps the screen and the text
        logger.exception("posts: a change failed")
    return None, "That did not work. Please try again."


class _Screen(BaseView):
    """One private screen: for its opener, and only while that is an administrator."""

    def __init__(self, author: discord.Member | discord.User) -> None:
        super().__init__(author, timeout=_WAIT)
        self.busy = False
        self.press: discord.Interaction | None = None

    def embed(self) -> discord.Embed:
        raise NotImplementedError

    def late_embed(self) -> discord.Embed | None:
        """What the screen says when nobody pressed anything for 14 minutes."""
        return None

    def button(
        self,
        label: str,
        press: Any,
        *,
        style: discord.ButtonStyle = discord.ButtonStyle.secondary,
        row: int | None = None,
    ) -> None:
        item: discord.ui.Button = discord.ui.Button(label=label, style=style, row=row)
        item.callback = press  # type: ignore[method-assign]
        self.add_item(item)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not await super().interaction_check(interaction):
            return False
        if self.busy:
            await safe_defer(interaction)
            return False
        if await _refused(interaction):
            return False
        self.press = interaction
        return True

    async def start(self, interaction: discord.Interaction) -> bool:
        """Answer a press that changes something; ``False`` for the second of two."""
        first, self.busy = not self.busy, True
        if not await safe_defer(interaction):
            self.busy = not first
            return False
        return first

    async def show(self, interaction: discord.Interaction, new: _Screen) -> None:
        """Put *new* in the place of this screen."""
        self.busy = False
        new.press = interaction
        if (
            await safe_edit(interaction, embed=new.embed(), view=new)
            and new is not self
        ):
            self.stop()

    async def home(self, interaction: discord.Interaction, notice: str = "") -> None:
        if await safe_defer(interaction):
            guild = cast("discord.Guild", interaction.guild)
            await self.show(interaction, await _first(guild, interaction.user, notice))

    async def on_timeout(self) -> None:
        if self.lost_message(self.message):
            return
        for item in self.children:
            item.disabled = True  # type: ignore[attr-defined]
        changed: dict[str, Any] = {"view": self}
        if (late := self.late_embed()) is not None:
            changed["embed"] = late
        try:
            if self.press is not None and self.press.message is not None:
                await SourcePanel(self.press).edit(**changed)
            elif self.message is not None:
                await self.message.edit(**changed)
        except discord.HTTPException as exc:
            logger.debug("posts: could not close a screen: %s", exc)


async def _preview(interaction: discord.Interaction, config: dict[str, Any]) -> None:
    """The real post, for one person, pinging nobody."""
    if not await safe_defer(interaction, ephemeral=True):
        return
    try:
        ready = await scheduled_posts.prepare(
            {"action_config": config},
            cast("discord.Guild", interaction.guild),
        )
    except scheduled_posts.CannotPostError as exc:
        await safe_followup(interaction, exc.words, ephemeral=True)
        return
    except scheduled_posts.TryLaterError:
        words = "Discord did not answer. Please try again."
        await safe_followup(interaction, words, ephemeral=True)
        return
    await safe_followup(
        interaction,
        ready.message.get("content"),
        embed=ready.message.get("embed"),
        ephemeral=True,
        allowed_mentions=discord.AllowedMentions.none(),
    )


# ---------------------------------------------------------------------------
# The list
# ---------------------------------------------------------------------------


class ListScreen(_Screen):
    def __init__(
        self,
        author: discord.Member | discord.User,
        found: dict[str, Any],
        notice: str = "",
    ) -> None:
        super().__init__(author)
        self.found, self.notice, self.zone = found, notice, found["zone"]
        if found["posts"]:
            self.menu: discord.ui.Select = discord.ui.Select(
                placeholder="Open a post…",
                options=[
                    discord.SelectOption(
                        label=_clip(post["name"], 100),
                        value=post["id"],
                        description=_clip(post["when_words"], 100) or None,
                        emoji=_state(post, self.zone)[0],
                    )
                    for post in found["posts"]  # at most MOST_POSTS
                ],
                row=0,
            )
            self.menu.callback = self.open_post  # type: ignore[method-assign]
            self.add_item(self.menu)
        self.button("➕ New post", self.new, style=discord.ButtonStyle.success, row=1)
        self.button("🌍 Time zone", self.choose_zone, row=1)
        self.button("↩ Server Management", self.leave, row=1)

    def embed(self) -> discord.Embed:
        zone = (
            f"Time zone: {_city(self.zone)} (it is "
            f"{_now().astimezone(ZoneInfo(self.zone)):%H:%M} there now)"
            if self.zone
            else ""
        )
        posts = self.found["posts"]
        return _embed(
            "📣 Posts on a schedule",
            self.notice,
            f"Messages that SuperBot sends for you, at the time you choose.\n{zone}",
            _list_words(posts, self.zone)
            or "Nothing planned yet. Press **New post** and write a message.",
        )

    async def new(self, interaction: discord.Interaction) -> None:
        if len(self.found["posts"]) >= scheduled_posts.MOST_POSTS:
            await interaction.response.send_message(
                f"You have {scheduled_posts.MOST_POSTS} posts, which is the most. "
                "Delete one first.",
                ephemeral=True,
            )
            return
        here = interaction.channel
        typed = Typed(
            zone=self.zone,
            channel_id=here.id if isinstance(here, discord.TextChannel) else 0,
        )
        await interaction.response.send_modal(PostForm(typed, self))

    async def open_post(self, interaction: discord.Interaction) -> None:
        if await safe_defer(interaction):
            await _open(self, interaction, self.menu.values[0])

    async def choose_zone(self, interaction: discord.Interaction) -> None:
        await self.show(interaction, ZoneScreen(self._author, self.found, ask=False))

    async def leave(self, interaction: discord.Interaction) -> None:
        from views.server_management.hub import build_server_management_hub

        if not await safe_defer(interaction):
            return
        guild = cast("discord.Guild", interaction.guild)
        embed, view = await build_server_management_hub(guild, interaction.user.id)
        if await safe_edit(interaction, embed=embed, view=view):
            self.stop()


async def _open(
    old: _Screen,
    interaction: discord.Interaction,
    post_id: str,
    notice: str = "",
) -> None:
    guild = cast("discord.Guild", interaction.guild)
    found = await scheduled_posts.overview(guild)
    post = next((p for p in found["posts"] if p["id"] == post_id), None)
    if post is None:
        await old.home(interaction, _GONE)
        return
    await old.show(
        interaction,
        PostScreen(interaction.user, post, found["zone"], notice),
    )


# ---------------------------------------------------------------------------
# One post
# ---------------------------------------------------------------------------


class PostScreen(_Screen):
    def __init__(
        self,
        author: discord.Member | discord.User,
        post: dict[str, Any],
        zone: str,
        notice: str = "",
    ) -> None:
        super().__init__(author)
        self.post, self.zone, self.notice = post, zone, notice
        self.button("✏️ Change", self.change, style=discord.ButtonStyle.primary)
        if _already_sent(post):
            pass  # nothing left to pause or to switch on
        elif post["on"]:
            self.button("⏸️ Pause", self.switch)
        else:
            self.button("▶️ Switch on", self.switch, style=discord.ButtonStyle.success)
        self.button("👁 See it", self.see)
        self.button("🗑️ Delete", self.delete, style=discord.ButtonStyle.danger)
        self.button("↩ All posts", self.home)

    def embed(self) -> discord.Embed:
        post, ping = self.post, self.post["ping"]
        emoji, after = _state(post, self.zone)
        lines = [
            f"**Where:** {_channel_words(post)}",
            f"**When:** {post['when_words'] or 'not clear'}, {_city(self.zone)} time",
            f"**Now:** {emoji} {after}",
        ]
        if ping and ping["name"]:
            lines.append(f"**Ping:** <@&{ping['id']}>")
        lines += [_last_words(post, self.zone), _maker_words(post)]
        return _embed(
            f"📣 {post['name']}",
            self.notice,
            "\n".join(filter(None, lines)),
            f"**Message**\n{post['text']}",
        )

    async def change(self, interaction: discord.Interaction) -> None:
        if not self.zone:
            await self.home(interaction)
            return
        typed = Typed.of(self.post, self.zone)
        guild = cast("discord.Guild", interaction.guild)
        await self.show(interaction, EditScreen(interaction.user, guild, typed))

    async def switch(self, interaction: discord.Interaction) -> None:
        if not await self.start(interaction):
            return
        on = not self.post["on"]
        _, problem = await _problem_of(
            AutomationMutationPipeline().switch(
                cast("discord.Guild", interaction.guild),
                cast("discord.Member", interaction.user),
                int(self.post["id"]),
                on,
            )
        )
        notice = f"⚠️ {problem}" if problem else "▶️ Switched on." if on else "⏸️ Paused."
        await _open(self, interaction, self.post["id"], notice)

    async def see(self, interaction: discord.Interaction) -> None:
        post = self.post
        await _preview(
            interaction,
            {
                "channel_id": (post["channel"] or {}).get("id"),
                "template": post["text"],
                "title": post["title"],
                "ping_role_id": (post["ping"] or {}).get("id"),
            },
        )

    async def delete(self, interaction: discord.Interaction) -> None:
        await self.show(interaction, DeleteScreen(interaction.user, self))


class DeleteScreen(_Screen):
    def __init__(
        self,
        author: discord.Member | discord.User,
        before: PostScreen,
    ) -> None:
        super().__init__(author)
        self.post = before.post
        self.button("🗑️ Delete", self.delete, style=discord.ButtonStyle.danger)
        self.button("↩ Keep it", self.keep)

    def embed(self) -> discord.Embed:
        return _embed(
            "🗑️ Delete this post?",
            f"**{escape_markdown(self.post['name'])}** will not be sent any more. "
            "Messages that already went out stay.",
        )

    async def keep(self, interaction: discord.Interaction) -> None:
        if await safe_defer(interaction):
            await _open(self, interaction, self.post["id"])

    async def delete(self, interaction: discord.Interaction) -> None:
        if not await self.start(interaction):
            return
        _, problem = await _problem_of(
            AutomationMutationPipeline().delete(
                cast("discord.Guild", interaction.guild),
                cast("discord.Member", interaction.user),
                int(self.post["id"]),
            )
        )
        name = escape_markdown(self.post["name"])
        await self.home(
            interaction,
            f"⚠️ {problem}" if problem else f"🗑️ **{name}** is deleted.",
        )


# ---------------------------------------------------------------------------
# Writing and changing
# ---------------------------------------------------------------------------


class PostForm(discord.ui.Modal):
    """The one pop-up: message, time, name, and the date of a post for one date."""

    def __init__(self, typed: Typed, screen: _Screen) -> None:
        super().__init__(
            title="New post" if typed.rule_id is None else "Change this post"
        )
        self.typed, self.screen = typed, screen
        self.message: discord.ui.TextInput = discord.ui.TextInput(
            label="Message",
            style=discord.TextStyle.paragraph,
            default=typed.text,
            placeholder="Good morning everyone!",
            max_length=scheduled_posts.MOST_TEXT,
        )
        self.time: discord.ui.TextInput = discord.ui.TextInput(
            label=f"Time ({_clip(_city(typed.zone), 20)} time)",
            default=typed.time,
            placeholder="8:00 or 20:30",
            max_length=10,
        )
        self.name: discord.ui.TextInput = discord.ui.TextInput(
            label="Name (optional, only staff see it)",
            default=typed.name,
            required=False,
            max_length=scheduled_posts.MOST_NAME,
        )
        self.date: discord.ui.TextInput = discord.ui.TextInput(
            label="Date",
            default=typed.date,
            placeholder="31 Dec 2026",
            max_length=20,
        )
        self.add_item(self.message)
        self.add_item(self.time)
        if typed.repeat == "once":
            self.add_item(self.date)
        self.add_item(self.name)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return not await _refused(interaction)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        typed = self.typed
        typed.text, typed.time = self.message.value, self.time.value.strip()
        typed.name = self.name.value
        if typed.repeat == "once":
            typed.date = self.date.value.strip()
        guild = cast("discord.Guild", interaction.guild)
        await self.screen.show(interaction, EditScreen(interaction.user, guild, typed))


class EditScreen(_Screen):
    """The page of one post while it is written. Every choice draws it again."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild: discord.Guild,
        typed: Typed,
        problem: str = "",
    ) -> None:
        super().__init__(author)
        self.guild, self.typed, self.problem = guild, typed, problem
        self._add_channels()
        self._add_when()
        if typed.repeat == "weekly":
            self._add_days()
        roles = not typed.is_interval and (typed.more or bool(typed.ping))
        if roles:
            self._add_roles()
        self.button("✅ Save", self.save, style=discord.ButtonStyle.success, row=4)
        self.button("✏️ Text and time", self.write, row=4)
        self.button("👁 See it", self.see, row=4)
        if not roles and not typed.is_interval:
            self.button("⋯ More", self.show_more, row=4)
        self.button("✖ Cancel", self.home, row=4)

    # ------------------------------------------------------------- the menus

    def _add_channels(self) -> None:
        chosen = self.guild.get_channel(self.typed.channel_id)
        kind = discord.SelectDefaultValueType.channel
        self.channels: discord.ui.ChannelSelect = discord.ui.ChannelSelect(
            placeholder="Choose a channel",
            channel_types=[discord.ChannelType.text],
            default_values=(
                [discord.SelectDefaultValue(id=chosen.id, type=kind)] if chosen else []
            ),
            row=0,
        )
        self.channels.callback = self.pick_channel  # type: ignore[method-assign]
        self.add_item(self.channels)

    def _add_when(self) -> None:
        choices = {
            "daily": "Every day",
            "weekly": "On chosen days",
            "once": "Once, on a date",
        }
        for hours in scheduled_posts.HOURS:
            minutes = {"interval_minutes": hours * 60}
            choices[str(hours * 60)] = schedule_times.in_words("interval", minutes)
        now = self.typed.repeat
        if now.isdigit() and now not in choices:  # an older one, kept as it is
            minutes = {"interval_minutes": int(now)}
            choices[now] = schedule_times.in_words("interval", minutes)
        self.when: discord.ui.Select = discord.ui.Select(
            placeholder="How often?",
            options=[
                discord.SelectOption(label=words, value=value, default=value == now)
                for value, words in choices.items()
            ],
            row=1,
        )
        self.when.callback = self.pick_when  # type: ignore[method-assign]
        self.add_item(self.when)

    def _add_days(self) -> None:
        self.day_menu: discord.ui.Select = discord.ui.Select(
            placeholder="On which days?",
            max_values=7,
            options=[
                discord.SelectOption(
                    label=name, value=str(day), default=day in self.typed.days
                )
                for day, name in enumerate(schedule_times.DAYS)
            ],
            row=2,
        )
        self.day_menu.callback = self.pick_days  # type: ignore[method-assign]
        self.add_item(self.day_menu)

    def _add_roles(self) -> None:
        chosen = resolve_role(self.guild, role_id=self.typed.ping)
        kind = discord.SelectDefaultValueType.role
        self.roles: discord.ui.RoleSelect = discord.ui.RoleSelect(
            placeholder="Ping a role (empty: nobody)",
            min_values=0,
            default_values=(
                [discord.SelectDefaultValue(id=chosen.id, type=kind)] if chosen else []
            ),
            row=3,
        )
        self.roles.callback = self.pick_role  # type: ignore[method-assign]
        self.add_item(self.roles)

    # -------------------------------------------------------------- the page

    def embed(self) -> discord.Embed:
        typed, zone = self.typed, self.typed.zone
        when, following, notes = "not ready yet", "", ()
        problem = self.problem
        try:
            ready = typed.checked(self.guild)
        except PostError as exc:
            problem = problem or exc.words
        else:
            kind, config, notes = ready.trigger_kind, ready.trigger_config, ready.notes
            when = f"{schedule_times.in_words(kind, config)}, {_city(zone)} time"
            if typed.is_interval and typed.time:
                when += f", counted from {typed.time}"
            slots = schedule_times.upcoming(
                kind, config, zone, _now(), 1 if typed.repeat == "daily" else 3
            )
            following = " · ".join(_moment(slot, zone) for slot in slots)
            if not slots:
                problem = problem or _PAST
        lines = [
            "**Where:** "
            + (f"<#{typed.channel_id}>" if typed.channel_id else "choose a channel"),
            f"**When:** {when}",
        ]
        if following:
            lines.append(f"**Next:** {following}")
        if typed.is_interval:
            lines.append("**Ping:** nobody (not possible more than once a day)")
        elif typed.ping:
            lines.append(f"**Ping:** <@&{typed.ping}>")
        what = "New post" if typed.rule_id is None else "Change"
        return _embed(
            f"📣 {what}: {typed.name}" if typed.name.strip() else f"📣 {what}",
            f"⚠️ {problem}" if problem else "",
            "\n".join(lines),
            "\n".join(notes),
            f"**Message**\n{typed.text}",
        )

    def late_embed(self) -> discord.Embed:
        return _embed(
            "📣 Not saved",
            "This page waited 14 minutes and is closed. Your text is still here to "
            "copy. Open `/posts` to start again.",
            self.typed.text,
        )

    async def redraw(self, interaction: discord.Interaction, problem: str = "") -> None:
        new = EditScreen(interaction.user, self.guild, self.typed, problem)
        await self.show(interaction, new)

    # ----------------------------------------------------------- the presses

    async def pick_channel(self, interaction: discord.Interaction) -> None:
        self.typed.channel_id = self.channels.values[0].id
        await self.redraw(interaction)

    async def pick_when(self, interaction: discord.Interaction) -> None:
        typed = self.typed
        typed.repeat = self.when.values[0]
        if typed.is_interval:
            typed.ping = 0
        if typed.repeat != "once":
            await self.redraw(interaction)
            return
        # The page is drawn first: whoever closes the pop-up sees what is missing.
        new = EditScreen(interaction.user, self.guild, typed)
        new.press = interaction
        await interaction.response.send_modal(PostForm(typed, new))
        try:
            await SourcePanel(interaction).edit(embed=new.embed(), view=new)
        except discord.HTTPException as exc:
            logger.debug("posts: could not redraw behind the pop-up: %s", exc)
        else:
            self.stop()

    async def pick_days(self, interaction: discord.Interaction) -> None:
        self.typed.days = sorted(int(day) for day in self.day_menu.values)
        await self.redraw(interaction)

    async def pick_role(self, interaction: discord.Interaction) -> None:
        chosen = self.roles.values
        self.typed.ping, self.typed.more = (chosen[0].id if chosen else 0), True
        await self.redraw(interaction)

    async def show_more(self, interaction: discord.Interaction) -> None:
        self.typed.more = True
        await self.redraw(interaction)

    async def write(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(PostForm(self.typed, self))

    async def see(self, interaction: discord.Interaction) -> None:
        try:
            ready = self.typed.checked(self.guild)
        except PostError as exc:
            await interaction.response.send_message(f"⚠️ {exc.words}", ephemeral=True)
            return
        await _preview(interaction, ready.action_config)

    async def save(self, interaction: discord.Interaction) -> None:
        if not await self.start(interaction):
            return
        saved, problem = await _problem_of(self._save(interaction))
        if problem:
            await self.redraw(interaction, problem)
            return
        # A pop-up that is still open changes this post; it does not make a second.
        self.typed.rule_id = saved.rule_id
        name = escape_markdown(saved.name)
        if saved.next_run_at is None:
            words = f"✅ Saved. **{name}** is switched off."
        else:
            at = _moment(saved.next_run_at, self.typed.zone)
            words = f"✅ Saved. **{name}** goes out {at} in <#{self.typed.channel_id}>."
            if scheduled_posts.clock_state() == "off":
                words = f"✅ Saved. **{name}** goes out once posts are switched on."
        await self.home(interaction, "\n".join((words, *saved.notes)))

    async def _save(self, interaction: discord.Interaction) -> Any:
        return await AutomationMutationPipeline().save_post(
            self.guild,
            cast("discord.Member", interaction.user),
            rule_id=self.typed.rule_id,
            **self.typed.asked(),
        )


# ---------------------------------------------------------------------------
# The time zone
# ---------------------------------------------------------------------------


class PlaceForm(discord.ui.Modal):
    def __init__(self, screen: ZoneScreen) -> None:
        super().__init__(title="Where are you?")
        self.screen = screen
        self.city: discord.ui.TextInput = discord.ui.TextInput(
            label="A big city in your time zone",
            placeholder="Lisbon",
            max_length=40,
        )
        self.add_item(self.city)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return not await _refused(interaction)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        old, typed = self.screen, self.city.value.strip()
        places = schedule_times.find_zones(typed, _now())
        notice = (
            ""
            if places
            else f"Nothing found for “{escape_markdown(typed)}”. Try another big city."
        )
        found = {**old.found, "zones": [{"name": n, "words": w} for n, w in places]}
        new = ZoneScreen(
            interaction.user, found if places else old.found, ask=False, notice=notice
        )
        await old.show(interaction, new)


class ZoneScreen(_Screen):
    """Asks for the time zone: "Is it 19:35 where you are?", or a list of places."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        found: dict[str, Any],
        *,
        ask: bool,
        notice: str = "",
    ) -> None:
        super().__init__(author)
        self.found, self.notice = found, notice
        self.ask = ask and bool(found["zone_guess"])
        if self.ask:
            self.button("Yes", self.yes, style=discord.ButtonStyle.success)
            self.button("No, choose", self.no)
            return
        self.menu: discord.ui.Select = discord.ui.Select(
            placeholder="Choose a place with your time",
            options=[
                discord.SelectOption(
                    label=_clip(place["words"], 100),
                    value=place["name"],
                    default=place["name"] == found["zone"],
                )
                for place in found["zones"]
            ],
            row=0,
        )
        self.menu.callback = self.pick  # type: ignore[method-assign]
        self.add_item(self.menu)
        self.button("🔎 Another place", self.search, row=1)
        if found["zone"]:
            self.button("↩ All posts", self.home, row=1)

    def embed(self) -> discord.Embed:
        if self.ask:
            place = ZoneInfo(self.found["zone_guess"])
            question = f"**Is it {_now().astimezone(place):%H:%M} where you are?**"
            why = "Then your posts go out at the right time."
        else:
            question = "**What time is it where you are?** Choose a place that has it."
            why = (
                "Your posts keep their time on the clock: 08:00 stays 08:00, in the "
                "new place."
                if self.found["posts"]
                else "Your posts go out by that clock."
            )
        return _embed("🌍 Your time zone", self.notice, question, why)

    async def yes(self, interaction: discord.Interaction) -> None:
        await self._choose(interaction, self.found["zone_guess"])

    async def no(self, interaction: discord.Interaction) -> None:
        await self.show(
            interaction, ZoneScreen(interaction.user, self.found, ask=False)
        )

    async def pick(self, interaction: discord.Interaction) -> None:
        await self._choose(interaction, self.menu.values[0])

    async def search(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(PlaceForm(self))

    async def _choose(self, interaction: discord.Interaction, zone: str) -> None:
        if not await self.start(interaction):
            return
        changed, problem = await _problem_of(
            AutomationMutationPipeline().set_zone(
                cast("discord.Guild", interaction.guild),
                cast("discord.Member", interaction.user),
                zone,
            )
        )
        if problem:
            again = ZoneScreen(
                interaction.user, self.found, ask=self.ask, notice=f"⚠️ {problem}"
            )
            await self.show(interaction, again)
            return
        words = f"✅ Your time zone is {_city(changed.zone)}."
        if changed.stopped:
            names = ", ".join(map(escape_markdown, changed.stopped))
            words += f"\n⚠️ Already past there, choose a new time: {_clip(names, 300)}"
        await self.home(interaction, words)


# ---------------------------------------------------------------------------
# The door
# ---------------------------------------------------------------------------


async def _first(
    guild: discord.Guild,
    author: discord.Member | discord.User,
    notice: str = "",
) -> _Screen:
    """The list, or the question for the time zone when nobody chose one yet."""
    found = await scheduled_posts.overview(guild)
    if not found["zone"]:
        return ZoneScreen(author, found, ask=True, notice=notice)
    return ListScreen(author, found, notice)


async def build_posts(
    interaction: discord.Interaction,
) -> tuple[discord.Embed, _Screen | None]:
    """The first screen, for whoever may see it."""
    if interaction.guild is None or not await _may(interaction):
        return discord.Embed(description=_ONLY_ADMINS, color=ADMIN_COLOR), None
    screen = await _first(interaction.guild, interaction.user)
    return screen.embed(), screen


async def open_posts(interaction: discord.Interaction) -> None:
    """Answer ``/posts`` or the button in the hub, privately."""
    if not await safe_defer(interaction, ephemeral=True):
        return
    embed, screen = await build_posts(interaction)
    message = await safe_followup(interaction, embed=embed, view=screen, ephemeral=True)
    if screen is not None:
        screen.message = message


__all__ = ["build_posts", "open_posts"]
