"""Posts on a schedule: what a person may ask for, and what the screens show.

A post is an ``automation_rules`` row: ``send_message`` on ``scheduled_time`` or
``interval``. This module checks what somebody filled in, builds the message, and
describes a server's posts in words. It writes nothing. The writes are in
:mod:`services.automation_mutation`; the sending is in
:mod:`services.automation_scheduler`.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

import discord

from core.runtime.guild_resources import resolve_member, resolve_role
from services.setup_access import is_administrator
from services.setup_capabilities import Action, Status, assess
from utils import db as database
from utils import schedule_times
from utils.db import automation as db
from utils.settings_keys import SERVER_TIME_ZONE

logger = logging.getLogger("bot.services.scheduled_posts")

#: The right to make, change, pause and delete posts. Administrators have it.
CAPABILITY = "server_management.posts.configure"

TIMED_KINDS = ("scheduled_time", "interval")

MOST_POSTS = 20
MOST_TEXT = 1800
MOST_TITLE = 200
MOST_NAME = 50
#: "Every so often" is one of these. "Every day" covers 24, and keeps its hour.
HOURS = (1, 2, 3, 4, 6, 8, 12)

#: Failures in a row after which the bot stops a rule.
STRIKES = 3

_STUCK_AFTER = timedelta(minutes=3)

#: Why the bot stopped a post, as the list says it.
_STOPPED = {
    "channel_gone": "Stopped: the channel is gone. Open it and choose another one.",
    "not_allowed": (
        "Stopped: SuperBot can not write in the channel. Give it Send Messages "
        "there, then switch the post on again."
    ),
    "broken": "Stopped: the time could not be read. Open it and choose the time again.",
    "time_passed": (
        "Stopped: in the new time zone its time is already past. Choose a new time."
    ),
}
_STOPPED_OTHER = (
    f"Stopped: it went wrong {STRIKES} times in a row. Look at the channel and the "
    "message, then switch the post on again."
)

#: A first guess for the zone from the server's language. Always asked, never saved.
_ZONE_OF_LANGUAGE = {
    "nl": "Europe/Amsterdam",
    "en-GB": "Europe/London",
    "de": "Europe/Berlin",
    "fr": "Europe/Paris",
    "es-ES": "Europe/Madrid",
    "pl": "Europe/Warsaw",
    "el": "Europe/Athens",
    "tr": "Europe/Istanbul",
    "ru": "Europe/Moscow",
    "pt-BR": "America/Sao_Paulo",
    "es-419": "America/Mexico_City",
    "hi": "Asia/Kolkata",
    "zh-CN": "Asia/Shanghai",
    "ja": "Asia/Tokyo",
    "ko": "Asia/Seoul",
}


class PostError(Exception):
    """It can not be saved; ``words`` are for the person choosing."""

    def __init__(self, words: str) -> None:
        super().__init__(words)
        self.words = words


class CannotPostError(Exception):
    """This post can not be sent. ``reason`` is a ``paused_reason``."""

    def __init__(self, reason: str, words: str) -> None:
        super().__init__(words)
        self.reason = reason
        self.words = words


class TryLaterError(Exception):
    """Discord did not answer, so nothing is known. Not the post's fault."""


@dataclass(frozen=True)
class Prepared:
    """A message that is ready to go: ``await channel.send(**message)``."""

    channel: Any
    message: dict[str, Any]


@dataclass(frozen=True)
class Draft:
    """What somebody filled in, checked and in the shape the database keeps."""

    name: str
    trigger_kind: str
    trigger_config: dict[str, Any]
    action_config: dict[str, Any]
    notes: tuple[str, ...] = field(default=())


def is_post(rule: Mapping[str, Any]) -> bool:
    return rule["action_kind"] == "send_message" and rule["trigger_kind"] in TIMED_KINDS


def same_plan(old: Mapping[str, Any], new: Mapping[str, Any]) -> bool:
    """Whether two versions of a rule go out at the same times in the same channel."""
    return (
        old["trigger_kind"] == new["trigger_kind"]
        and old["trigger_config"] == new["trigger_config"]
        and (old["timezone"] == new["timezone"] or new["trigger_kind"] == "interval")
        and _number(old["action_config"].get("channel_id"))
        == _number(new["action_config"].get("channel_id"))
    )


# ---------------------------------------------------------------------------
# Checking what somebody filled in
# ---------------------------------------------------------------------------


def _number(value: Any) -> int:
    """An id as the website (text) or Discord (number) sends it; 0 when it is none."""
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def check_channel(guild: discord.Guild, channel_id: Any, *, card: bool) -> Any:
    """The channel, or a :class:`PostError` when the bot can not post there."""
    channel = guild.get_channel(_number(channel_id))
    if not isinstance(channel, discord.TextChannel):
        raise PostError("Choose a text channel that is still there.")
    if not assess(
        Action.EMBED if card else Action.POST, guild, channel=channel
    ).available:
        need = "Send Messages and Embed Links" if card else "Send Messages"
        raise PostError(
            f"SuperBot can not write in #{channel.name}. Give it View Channel, "
            f"{need} there.",
        )
    return channel


def _check_role(guild: discord.Guild, channel: Any, role_id: int) -> None:
    role = resolve_role(guild, role_id=role_id)
    if role is None or role.id == guild.id or role.managed:
        raise PostError("That role can not be pinged. Choose another role.")
    if not role.mentionable and not (
        channel.permissions_for(guild.me).mention_everyone
    ):
        raise PostError(
            f"SuperBot may not ping {role.name}. Let everyone mention that role, or "
            "give SuperBot the permission to mention all roles.",
        )


def _check_when(
    kind: str,
    config: Mapping[str, Any],
    old: Mapping[str, Any],
) -> dict[str, Any]:
    """The checked ``trigger_config``. *old* is the one of the same post, or empty."""
    if kind == "interval":
        minutes = _number(config.get("interval_minutes"))
        kept = minutes == old.get("interval_minutes")
        if not kept and minutes not in [h * 60 for h in HOURS]:
            listed = ", ".join(map(str, HOURS[:-1]))
            raise PostError(f"Choose every {listed} or {HOURS[-1]} hours.")
        found: dict[str, Any] = {"interval_minutes": minutes}
        start = config.get("start_at") or (old.get("start_at") if kept else None)
        if start:
            found["start_at"] = str(start)
    elif kind == "scheduled_time":
        repeat = config.get("repeat")
        if repeat not in ("daily", "weekly", "once"):
            raise PostError("Choose when it goes out.")
        try:
            at = schedule_times.parse_time(str(config.get("time") or ""))
            found = {"repeat": repeat, "time": f"{at:%H:%M}"}
            if repeat == "once":
                day = schedule_times.parse_date(str(config.get("date") or ""))
                found["date"] = day.isoformat()
        except ValueError as exc:
            raise PostError(str(exc)) from exc
        if repeat == "weekly":
            days = sorted({str(d) for d in config.get("days") or ()})
            if not days or not set(days) <= set("0123456"):
                raise PostError("Choose at least one day.")
            found["days"] = [int(d) for d in days]
    else:
        raise PostError("Choose when it goes out.")
    if old.get("quiet_hours"):
        found["quiet_hours"] = old["quiet_hours"]
    if schedule_times.problems(kind, found):
        raise PostError("That start time could not be read. Choose it again.")
    return found


def check(
    guild: discord.Guild,
    *,
    name: str,
    channel_id: Any,
    trigger_kind: str,
    trigger_config: Mapping[str, Any],
    text: str,
    title: str = "",
    ping_role_id: Any = None,
    old: Mapping[str, Any] | None = None,
) -> Draft:
    """Everything about a post that does not need the other posts of the server."""
    text, title, name = text.strip(), title.strip(), " ".join(name.split())
    if not text:
        raise PostError("Write a message first.")
    for what, value, most in (
        ("message", text, MOST_TEXT),
        ("title", title, MOST_TITLE),
        ("name", name, MOST_NAME),
    ):
        if len(value) > most:
            raise PostError(
                f"The {what} has {len(value):,} letters; {most:,} is the most.",
            )
    config = _check_when(
        trigger_kind, trigger_config, (old or {}).get("trigger_config") or {}
    )
    channel = check_channel(guild, channel_id, card=bool(title))
    role_id = _number(ping_role_id)
    if role_id:
        if trigger_kind == "interval":
            raise PostError("A post that comes more than once a day can not ping.")
        _check_role(guild, channel, role_id)
    notes: tuple[str, ...] = ()
    if "@everyone" in text or "@here" in text:
        notes = (
            "@everyone in the text will not notify anyone. To notify people, "
            "choose a role.",
        )
    return Draft(
        name=name or " ".join((title or text).split())[:MOST_NAME].strip(),
        trigger_kind=trigger_kind,
        trigger_config=config,
        action_config={
            "channel_id": channel.id,
            "template": text,
            "title": title,
            "ping_role_id": role_id or None,
        },
        notes=notes,
    )


# ---------------------------------------------------------------------------
# Building the message
# ---------------------------------------------------------------------------


async def _find_channel(guild: discord.Guild, channel_id: int) -> Any:
    """The channel. Not in the cache is not gone: Discord is asked once."""
    channel = guild.get_channel(channel_id)
    if channel is not None:
        return channel
    try:
        return await guild.fetch_channel(channel_id)
    except (discord.NotFound, discord.InvalidData) as exc:
        raise CannotPostError(
            "channel_gone",
            "Its channel is gone. Choose another channel for it.",
        ) from exc
    except discord.Forbidden as exc:
        raise CannotPostError(
            "not_allowed",
            "I can not see its channel any more. Give me View Channel and Send "
            "Messages there, or choose another channel.",
        ) from exc
    except Exception as exc:  # no clear answer from Discord
        raise TryLaterError(f"{type(exc).__name__}: {exc}") from exc


async def prepare(rule: Mapping[str, Any], guild: discord.Guild) -> Prepared:
    """Find the channel, check the rights and build the message. Sends nothing.

    Also makes the preview of a post that is not saved: only ``action_config`` is read.
    """
    config = rule["action_config"]
    title = str(config.get("title") or "")
    if getattr(guild, "unavailable", False):
        raise TryLaterError("the server is not available")
    channel = await _find_channel(guild, _number(config.get("channel_id")))
    verdict = assess(Action.EMBED if title else Action.POST, guild, channel=channel)
    if verdict.status is Status.UNKNOWN:
        raise TryLaterError(verdict.reason)
    if not verdict.available or not isinstance(
        channel,
        (discord.TextChannel, discord.VoiceChannel, discord.StageChannel),
    ):
        need = "Send Messages and Embed Links" if title else "Send Messages"
        raise CannotPostError(
            "not_allowed",
            f"I can not write in #{getattr(channel, 'name', '?')} any more. Give me "
            f"{need} there, or choose another channel for it.",
        )
    text = str(config.get("template") or "")
    role = resolve_role(guild, role_id=_number(config.get("ping_role_id")))
    if role is not None and role.is_default():
        role = None
    # The ping has to stand in the message itself: inside a card it reaches nobody.
    ping = f"<@&{role.id}>" if role else ""
    message: dict[str, Any] = {
        "allowed_mentions": discord.AllowedMentions(
            everyone=False,
            users=False,
            roles=[role] if role else False,
            replied_user=False,
        ),
    }
    if title:
        message["embed"] = discord.Embed(
            title=title,
            description=text,
            color=discord.Color.blurple(),
        )
        message["content"] = ping or None
    else:
        message["content"] = f"{ping}\n{text}" if ping else text
    return Prepared(channel, message)


# ---------------------------------------------------------------------------
# Telling somebody that a post did not go out
# ---------------------------------------------------------------------------


async def tell(
    guild: discord.Guild,
    rule: Mapping[str, Any],
    words: str,
    *,
    stopped: bool,
) -> None:
    """One private message to the maker, or to the owner if the maker is not staff.

    Closed messages are fine: the list shows the same.
    """
    maker = resolve_member(guild, _number(rule.get("created_by")))
    person = maker if maker is not None and is_administrator(maker) else guild.owner
    if person is None:
        return
    name, server = map(discord.utils.escape_markdown, (str(rule["name"]), guild.name))
    after = (
        "It is switched off until somebody changes it."
        if stopped
        else f"After {STRIKES} times in a row it is switched off."
    )
    try:
        await person.send(
            f"**Your post “{name}” in {server} did not go out.** {words} {after}",
            allowed_mentions=discord.AllowedMentions.none(),
        )
    except discord.HTTPException:
        logger.info("posts: could not tell the staff of guild %s", guild.id)


# ---------------------------------------------------------------------------
# What the screens show
# ---------------------------------------------------------------------------


def clock_state() -> Literal["running", "off", "stuck"]:
    """Whether posts go out at all. ``stuck``: no tick for three minutes."""
    from services import automation_scheduler

    alive = automation_scheduler.last_sign_of_life()
    if alive is None:
        return "off"
    late = datetime.now(timezone.utc) - alive > _STUCK_AFTER
    return "stuck" if late else "running"


async def server_zone(guild_id: int, *, conn: Any = None) -> str:
    """The server's time zone, or "" when nobody chose one."""
    name = await database.get_setting(guild_id, SERVER_TIME_ZONE, "", conn=conn)
    try:
        schedule_times.zone(name)
    except ValueError:
        return ""
    return name


def _problem(rule: Mapping[str, Any], guild: discord.Guild) -> str:
    if reason := rule.get("paused_reason"):
        return _STOPPED.get(reason, _STOPPED_OTHER)
    if rule["enabled"] and rule["failure_count"]:
        return f"The last one did not go out. {rule['last_error'] or ''}".strip()
    role_id = _number(rule["action_config"].get("ping_role_id"))
    if role_id and resolve_role(guild, role_id=role_id) is None:
        return "The role it pings is gone, so it pings nobody."
    return ""


def _named(found: Any, wanted: Any) -> dict[str, str] | None:
    """An id with its name; the name is "" when Discord no longer has it."""
    if not wanted:
        return None
    return {"id": str(wanted), "name": found.name if found else ""}


def _one(
    rule: dict[str, Any],
    guild: discord.Guild,
    last: Mapping[str, Any] | None,
    now: datetime,
) -> dict[str, Any]:
    config, kind = rule["action_config"], rule["trigger_kind"]
    when, tz = rule["trigger_config"], rule["timezone"]
    channel_id = _number(config.get("channel_id"))
    maker_id = rule["created_by"]
    maker = resolve_member(guild, maker_id) if maker_id else None
    try:
        words = schedule_times.in_words(kind, when)
        later = []
        if rule["enabled"] and (first := rule["next_run_at"]):
            later = [
                first,
                *schedule_times.upcoming(kind, when, tz, max(first, now), 2),
            ]
    except ValueError:
        words, later = "", []
    shown = None
    if last:
        sent_to = last["result_summary"].get("sent_to")
        shown = {
            "run_id": str(last["id"]),
            "status": last["status"],
            "at": last["scheduled_for"].isoformat(),
            "link": (
                f"https://discord.com/channels/{guild.id}/{sent_to}/{last['message_id']}"
                if sent_to and last["message_id"]
                else ""
            ),
        }
    return {
        "id": str(rule["id"]),
        "name": rule["name"],
        "on": rule["enabled"],
        "channel": _named(guild.get_channel(channel_id), channel_id),
        "text": str(config.get("template") or ""),
        "title": str(config.get("title") or ""),
        "ping": _named(
            resolve_role(guild, role_id=_number(config.get("ping_role_id"))),
            config.get("ping_role_id"),
        ),
        "trigger_kind": kind,
        "when": when,
        "when_words": words,
        "next": [slot.isoformat() for slot in later],
        "last": shown,
        "problem": _problem(rule, guild),
        "made_by": maker_id
        and {
            "id": str(maker_id),
            "name": maker.display_name if maker else "",
            "staff": maker is not None and is_administrator(maker),
        },
    }


async def overview(guild: discord.Guild) -> dict[str, Any]:
    """Everything one screen of posts needs. Ids and times are text."""
    now = datetime.now(timezone.utc)
    rules = [r for r in await db.list_rules_for_guild(guild.id) if is_post(r)]
    last = await db.last_runs(guild.id)
    language = str(guild.preferred_locale)
    me = guild.me
    return {
        "clock": clock_state(),
        "zone": await server_zone(guild.id),
        "zone_guess": _ZONE_OF_LANGUAGE.get(language, ""),
        "zones": [
            {"name": name, "words": words}
            for name, words in schedule_times.find_zones("", now)
        ],
        "posts": [_one(rule, guild, last.get(rule["id"]), now) for rule in rules],
        "channels": [
            {
                "id": str(channel.id),
                "name": channel.name,
                "usable": assess(Action.POST, guild, channel=channel).available,
            }
            for channel in guild.text_channels
        ],
        "roles": [
            {
                "id": str(role.id),
                "name": role.name,
                "usable": role.mentionable or me.guild_permissions.mention_everyone,
            }
            for role in reversed(guild.roles)
            if not role.is_default() and not role.managed
        ],
        "limits": {
            "posts": MOST_POSTS,
            "text": MOST_TEXT,
            "title": MOST_TITLE,
            "name": MOST_NAME,
            "hours": list(HOURS),
        },
    }


__all__ = [
    "CAPABILITY",
    "HOURS",
    "MOST_NAME",
    "MOST_POSTS",
    "MOST_TEXT",
    "MOST_TITLE",
    "STRIKES",
    "TIMED_KINDS",
    "CannotPostError",
    "Draft",
    "PostError",
    "Prepared",
    "TryLaterError",
    "check",
    "check_channel",
    "clock_state",
    "is_post",
    "overview",
    "prepare",
    "same_plan",
    "server_zone",
    "tell",
]
