"""Check, post and change a role menu: one way for Discord and the website.

The builder in Discord and the page on the website both end here, so a menu gets
the same checks and the same message whichever of the two made it. Nothing in this
file knows about buttons or web pages: it answers with a :class:`Published`.

Authority (Manage Roles, or administrator on the website) is the caller's to check.
What the acting person may give away is checked here, right before anything is made.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from collections.abc import AsyncIterator, Callable, Collection
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import discord
from aiohttp import ClientError

from core.runtime import resources
from core.runtime.permission_checks import (
    member_has_admin_or_owner,
    member_has_perms_or_owner,
)
from utils import role_feasibility
from utils.role_menu_draft import DraftRole, RoleMenuDraft, staff_power, with_id
from views.roles._helpers import _parse_color
from views.roles.role_menu_counter import live_options, roles_changed
from views.roles.role_menu_view import RoleMenuView, build_menu_message

logger = logging.getLogger("bot.views.role_menu_publish")

# A guild channel a menu can be posted in — all have ``.send`` / ``.mention`` /
# ``.id`` (narrower than ``MessageableChannel``, which also covers DM/group).
GuildMessageable = (
    discord.TextChannel | discord.Thread | discord.VoiceChannel | discord.StageChannel
)


@dataclass(frozen=True)
class Published:
    """How it went.

    ``kind`` is ``posted``, ``saved``, ``unreached`` (saved, but the message is not
    there), ``staff`` (say yes to ``asks`` first), ``channel`` (choose another one),
    ``uncertain`` (saved, post not confirmed), ``deleted``, ``gone`` or ``refused``.
    """

    kind: str
    words: str = ""
    url: str = ""
    menu_id: int | None = None
    asks: tuple[DraftRole, ...] = ()
    revision: str | None = None

    @property
    def done(self) -> bool:
        return self.kind in ("posted", "saved", "unreached", "deleted")


def post_channel(
    guild: discord.Guild, channel_id: int
) -> discord.abc.GuildChannel | discord.Thread | None:
    """Saved menus may also live in a thread outside the guild channel list."""
    channel = resources.resolve_channel(guild, channel_id=channel_id)
    if channel is None and hasattr(guild, "get_thread"):
        return guild.get_thread(channel_id)
    return channel


def as_messageable(channel: object) -> GuildMessageable | None:
    """Narrow an interaction/guild channel to a postable guild channel, or None."""
    if isinstance(
        channel,
        (
            discord.TextChannel,
            discord.Thread,
            discord.VoiceChannel,
            discord.StageChannel,
        ),
    ):
        return channel
    return None


def cannot_post(channel: Any, me: Any, *, picture: bool) -> str | None:
    """Why the bot can not post a menu in *channel*, or ``None``."""
    from services.setup_capabilities import Action, assess

    if me is None or getattr(channel.guild, "unavailable", False) is True:
        return "I can't check my access yet. Try again when the server is available."
    in_thread = isinstance(channel, discord.Thread)
    if in_thread:
        access = assess(Action.EMBED, channel.guild, channel=channel)
        if not access.available and not access.missing:
            return access.reason
    perms = channel.permissions_for(me)
    needed = [
        ("View Channel", perms.view_channel),
        (
            "Send Messages in Threads" if in_thread else "Send Messages",
            perms.send_messages_in_threads if in_thread else perms.send_messages,
        ),
        ("Embed Links", perms.embed_links),
    ]
    if picture:
        needed.append(("Attach Files", perms.attach_files))
    missing = [name for name, allowed in needed if not allowed]
    if not missing:
        return None
    return f"I can't post in {channel.mention}. I need: {', '.join(missing)}."


def option_dicts(options: list[Any]) -> list[dict[str, Any]]:
    """Convert service ``RoleOption`` rows → the dicts the view/embed read."""
    return [{"role_id": o.role_id, "emoji": o.emoji, "label": o.label} for o in options]


def message_url(guild_id: int, channel_id: int, message_id: int) -> str:
    return f"https://discord.com/channels/{guild_id}/{channel_id}/{message_id}"


# ---------------------------------------------------------------------------
# One role of a draft
# ---------------------------------------------------------------------------


def adopt(guild: Any, mine: DraftRole) -> DraftRole:
    """*mine* as the role of that name in the server, when there is one."""
    if not mine.is_new:
        return mine
    matches = [r for r in guild.roles if r.name.casefold() == mine.name.casefold()]
    if len(matches) != 1:
        return mine
    role = matches[0]
    return with_id(mine, role.id, role.name)


@dataclass(frozen=True)
class StaffApproval:
    role_id: int
    name: str
    permissions: int
    warning: str


def staff_approval(guild: Any, mine: DraftRole) -> StaffApproval | None:
    """Bind Discord confirmation to the live role the editor reviewed."""
    if mine.role_id is None:
        return None
    role = resources.resolve_role(guild, role_id=mine.role_id)
    warning = staff_power(role)
    if role is None or not warning:
        return None
    return StaffApproval(
        mine.role_id, role.name, getattr(role.permissions, "value", 0), warning
    )


def power(guild: Any, mine: DraftRole) -> str | None:
    return staff_power(resources.resolve_role(guild, role_id=mine.role_id))


def refused(
    guild: Any,
    actor: object,
    mine: DraftRole,
    saved: Collection[int | None] = (),
) -> str | None:
    """Why this role can not be given by the bot or by this person.

    Even previously saved roles may have moved above the actor or bot.
    """
    if mine.is_new:
        if sum(r.name.casefold() == mine.name.casefold() for r in guild.roles) > 1:
            return (
                f"Several roles match **{mine.name}**. Choose one from existing roles."
            )
        return None
    role = resources.resolve_role(guild, role_id=mine.role_id)
    if role is None:
        return f"**{mine.name}** is no longer there."
    verdict = role_feasibility.evaluate_role(
        role,
        bot_member=guild.me,
        actor=actor if isinstance(actor, discord.Member) else None,
    )
    if verdict.ok:
        return None
    return f"**{mine.name}** can't be used: {role_feasibility.remedy_for(verdict.code)}"


# ---------------------------------------------------------------------------
# Posting and changing
# ---------------------------------------------------------------------------


def snapshot(draft: RoleMenuDraft) -> dict[str, Any]:
    """Compare editable values. Live role labels and colours follow Discord."""
    state = draft.as_json()
    state["roles"] = [(r.role_id, r.emoji or "") for r in draft.roles]
    return state


# Both entry points run on the same worker loop. Reserve before the first await
# and reject overlap instead of queuing an already reviewed draft behind Discord I/O.
_saving: dict[tuple[int, int], asyncio.Event] = {}


@asynccontextmanager
async def reserve_post(
    guild_id: int, menu_id: int | None, *, wait: bool = False
) -> AsyncIterator[bool]:
    """Only cosmetic refreshes can wait, since they reload after acquiring."""
    if menu_id is None:
        yield True
        return
    key = (guild_id, menu_id)
    while key in _saving:
        if not wait:
            yield False
            return
        await _saving[key].wait()
    _saving[key] = asyncio.Event()
    try:
        yield True
    finally:
        _saving.pop(key).set()


def menu_revision(menu: dict[str, Any], options: list[Any]) -> str:
    """Identify the saved choices and exact post, independent of client formatting."""
    state = json.dumps([dict(menu), option_dicts(options)], sort_keys=True, default=str)
    return hashlib.sha256(state.encode()).hexdigest()


def _stale_server(bot: Any, guild: Any, channel: Any = None) -> bool:
    """A reconnect can replace the guild while a preview is being checked."""
    if isinstance(bot, discord.Client) and bot.get_guild(guild.id) is not guild:
        return True
    destination = getattr(channel, "guild", None)
    return isinstance(destination, discord.Guild) and destination is not guild


def _current_editor(
    guild: Any, actor: Any, require_admin: bool
) -> discord.Member | None:
    """An interaction can hold a snapshot from before permission loss."""
    member = resources.resolve_member(guild, actor.id)
    if member is None:
        return None
    allowed = (
        member_has_admin_or_owner(member)
        if require_admin
        else member_has_perms_or_owner(member, manage_roles=True)
    )
    return member if allowed else None


def _lost_access(require_admin: bool) -> Published:
    needed = "Administrator" if require_admin else "Manage Roles"
    return Published("refused", f"You need **{needed}** to change this menu.")


async def act_on_preview(
    bot: Any,
    guild: Any,
    actor: Any,
    menu_id: int,
    revision: str,
    *,
    delete: bool,
    require_admin: bool = False,
    elsewhere: Any = None,
) -> Published:
    """Serialize destructive actions with edits from either interface."""
    from services import reaction_role_service as service

    async with reserve_post(guild.id, menu_id) as reserved:
        if not reserved:
            return Published(
                "refused", "This menu is being updated. Reopen it shortly."
            )
        menu = await service.get_menu(menu_id)
        if menu is None or int(menu["guild_id"]) != guild.id:
            return Published("gone", "This menu is no longer available.")
        options = await service.get_menu_options(menu_id)
        if not revision or revision != menu_revision(menu, options):
            return Published(
                "refused",
                "This menu changed. Nothing was done. Check the latest preview "
                "before trying again. Reload if your view is out of date.",
            )
        if _stale_server(bot, guild):
            return Published("refused", "Server state changed. Reopen Role Menus.")
        actor = _current_editor(guild, actor, require_admin)
        if actor is None:
            return _lost_access(require_admin)
        if delete:
            await delete_menu(guild, actor, menu)
            return Published("deleted", "Deleted. The roles stay.", menu_id=menu_id)
        return await post_again(
            bot, guild, menu, options, actor=actor, elsewhere=elsewhere
        )


async def publish(
    bot: Any,
    guild: Any,
    actor: Any,
    draft: RoleMenuDraft,
    *,
    channel: Any = None,
    menu_id: int | None = None,
    allowed: Collection[StaffApproval] = (),
    saved: Collection[int | None] = (),
    expected: dict[str, Any] | None = None,
    expected_revision: str | None = None,
    require_admin: bool = False,
    seen_menus: list[str] | None = None,
) -> Published:
    """Post *draft* in *channel*, or change menu *menu_id* where it is.

    ``allowed`` holds the staff roles somebody said yes to. New roles are only made
    after every check, and *draft* remembers them, so a retry makes no doubles.
    """
    # New posts have no menu ID yet. Negative channel IDs cannot collide
    # with persisted menu IDs and also serialize Discord with the dashboard.
    key = menu_id
    if key is None and channel is not None:
        key = -int(channel.id)
    async with reserve_post(guild.id, key) as reserved:
        if not reserved:
            return Published(
                "refused",
                "Someone is saving this menu. Reopen it when they finish to see the latest choices.",
            )
        if menu_id is None and channel is not None and require_admin:
            from services import reaction_role_service as service

            # Compare inside the reservation, before even creating new roles.
            # A committed post survives a lost HTTP response and worker restart.
            current = {
                str(row["menu_id"])
                for row in await service.list_menus(guild.id)
                if int(row["channel_id"]) == channel.id
            }
            if seen_menus is None or current != set(seen_menus):
                return Published(
                    "refused",
                    "Reload and check the menus in this channel before posting. "
                    "Your menu may already be there.",
                )
        return await _publish(
            bot,
            guild,
            actor,
            draft,
            channel,
            menu_id,
            allowed,
            saved,
            expected,
            expected_revision,
            require_admin,
        )


async def _publish(
    bot: Any,
    guild: Any,
    actor: Any,
    draft: RoleMenuDraft,
    channel: Any,
    menu_id: int | None,
    allowed: Collection[StaffApproval],
    saved: Collection[int | None],
    expected: dict[str, Any] | None,
    expected_revision: str | None,
    require_admin: bool,
) -> Published:
    if menu_id is not None:
        from services import reaction_role_service as service

        current = await service.get_menu(menu_id)
        if current is None or int(current["guild_id"]) != guild.id:
            return Published(
                "gone", "This menu is no longer available. Reopen Role Menus."
            )
        options = await service.get_menu_options(menu_id)
        if (
            expected_revision is not None
            and menu_revision(current, options) != expected_revision
        ) or (
            expected is not None
            and snapshot(RoleMenuDraft.from_menu(current, options)) != expected
        ):
            return Published(
                "refused", "This menu changed. Reopen it before making more changes."
            )
        if {o.role_id for o in options} != set(saved):
            return Published(
                "refused", "The choices changed. Reopen this menu before editing."
            )
    if _stale_server(bot, guild, channel):
        return Published("refused", "Server state changed. Reopen Role Menus.")

    actor = _current_editor(guild, actor, require_admin)
    if actor is None:
        return _lost_access(require_admin)

    # Somebody may have made, changed or deleted a role in the meantime.
    draft.roles = [adopt(guild, role) for role in draft.roles]
    for mine in draft.roles:
        if mine.role_id and resources.resolve_role(guild, role_id=mine.role_id) is None:
            return Published(
                "refused",
                f"**{mine.name}** was deleted. Remove it or choose another role.",
            )
    draft.roles = [
        role
        for index, role in enumerate(draft.roles)
        if not any(role.same_as(other) for other in draft.roles[:index])
    ]
    if not draft.roles:
        return Published("refused", "Add at least one role first.")
    problems = [t for role in draft.roles if (t := refused(guild, actor, role, saved))]
    if problems:
        return Published("refused", "\n".join(problems)[:900])

    def unapproved() -> tuple[DraftRole, ...]:
        return tuple(
            role
            for role in draft.roles
            if (approval := staff_approval(guild, role)) is not None
            and approval not in allowed
        )

    asks = unapproved()
    if asks:
        return Published("staff", asks=asks)
    if menu_id is None:
        if channel is None:
            return Published("channel", "Choose a channel first.")
        problem = cannot_post(channel, guild.me, picture=bool(draft.card_template))
        if problem:
            return Published("refused", problem)
    existing = tuple(role for role in draft.roles if not role.is_new)
    made, failed = await _make_roles(guild, actor, draft, require_admin)
    names = discord.utils.escape_mentions(", ".join(made))
    if len(names) > 400:
        names = f"{len(made)} roles"
    if failed:
        did = f" I did make: {names}." if made else ""
        words = f"Stopped at {failed} Nothing is posted.{did}"
        return Published("refused", words[:900])
    receipt = f"I created {names}." if made else ""

    count = f"{len(made)} new role{'' if len(made) == 1 else 's'}"
    note = f"I made {count}." if made else ""

    def recheck() -> Published | None:
        # Discord creation and storage reads can both yield to another editor.
        if _stale_server(bot, guild, channel):
            return Published(
                "refused", f"Server state changed. Reopen Role Menus. {receipt}".strip()
            )
        editor = _current_editor(guild, actor, require_admin)
        if editor is None:
            return Published(
                "refused", f"{_lost_access(require_admin).words} {receipt}".strip()
            )
        # Fresh creations may not yet be in the gateway cache.
        for mine in existing:
            if problem := refused(guild, editor, mine, saved):
                return Published("refused", f"{problem} {receipt}".strip()[:900])
        if asks := unapproved():
            return Published("staff", asks=asks)
        if menu_id is None:
            problem = cannot_post(channel, guild.me, picture=bool(draft.card_template))
            if problem:
                return Published("refused", f"{problem} {receipt}".strip())
        return None

    if blocked := recheck():
        return blocked
    if menu_id is None:
        return await _post(bot, guild, actor, draft, channel, note, recheck)
    return await _save(bot, guild, actor, draft, menu_id, note, recheck)


async def _make_roles(
    guild: Any,
    actor: Any,
    draft: RoleMenuDraft,
    require_admin: bool,
) -> tuple[list[str], str]:
    """Make the new roles; the draft remembers each, so a retry makes no double."""
    from services import reaction_role_service

    def name_free(name: str) -> bool:
        return not any(role.name.casefold() == name.casefold() for role in guild.roles)

    made: list[str] = []
    for index, mine in enumerate(draft.roles):
        if not mine.is_new:
            continue
        actor = _current_editor(guild, actor, require_admin)
        if actor is None:
            return made, f"**{mine.name}**. {_lost_access(require_admin).words}"
        # A previous creation or rejected gradient may have yielded to a
        # new namesake. Never silently adopt it without the normal review.
        if not name_free(mine.name):
            return made, f"**{mine.name}**. Roles changed. Review the draft again."

        def retry_allowed(name: str = mine.name, editor: Any = actor) -> bool:
            return _current_editor(
                guild, editor, require_admin
            ) is not None and name_free(name)

        role_id, created, why = await reaction_role_service.ensure_color_role(
            guild,
            name=mine.name,
            color=_parse_color(mine.color),
            secondary=_parse_color(mine.secondary) if mine.secondary else None,
            actor=actor,
            retry_allowed=retry_allowed,
        )
        if role_id is None:
            return made, f"**{mine.name}**: {why or 'Discord refused it.'}"
        draft.roles[index] = with_id(mine, role_id)
        if created:
            made.append(mine.name)
    return made, ""


def _fields(guild: Any, actor: Any, draft: RoleMenuDraft) -> dict[str, Any]:
    """What both saving and posting hand to the service."""
    from services.reaction_role_service import RoleOption

    return {
        "guild_id": guild.id,
        "title": draft.title,
        "description": draft.description,
        "style": draft.style,
        "mode": draft.mode,
        "max_roles": draft.max_roles,
        "options": [
            RoleOption(role_id=role.role_id, emoji=role.emoji, label=role.name)
            for role in draft.roles
            if role.role_id is not None
        ],
        "theme": draft.theme,
        "card_template": draft.card_template,
        "card_text": draft.card_text,
        "hide_title": draft.hide_title,
        "hide_banner_title": draft.hide_banner_title,
        "show_counts": draft.show_counts,
        "actor_id": actor.id,
    }


def _check_linked_labels(guild: discord.Guild, rows: list[dict]) -> None:
    """A gateway refresh during send may have found no linked message yet."""
    current = live_options(guild, rows)
    changed = [
        int(row["role_id"])
        for row, now in zip(rows, current, strict=True)
        if row["label"] != now["label"]
    ]
    if changed:
        roles_changed(guild, changed, labels=True)


def _send_uncertain(exc: BaseException) -> bool:
    return (
        not isinstance(exc, discord.HTTPException)
        or exc.status == 408
        or not 400 <= exc.status < 500
    )


async def _post(
    bot: Any,
    guild: Any,
    actor: Any,
    draft: RoleMenuDraft,
    channel: Any,
    note: str,
    recheck: Callable[[], Published | None],
) -> Published:
    from services import reaction_role_service as service

    guild_id, channel_id = guild.id, channel.id
    menu_id = await service.create_menu(
        channel_id=channel_id, **_fields(guild, actor, draft)
    )
    async with reserve_post(guild.id, menu_id) as reserved:
        if not reserved:
            return Published(
                "refused", "This menu is being updated. Reopen it shortly."
            )
        menu = await service.get_menu(menu_id)
        if (
            not menu
            or menu.get("guild_id") != guild_id
            or menu.get("channel_id") != channel_id
            or menu.get("message_id") is not None
        ):
            return Published(
                "refused", "This menu changed. Reopen Role Menus before continuing."
            )
        options = await service.get_menu_options(menu_id)

        async def cleanup(refusal: Published) -> Published:
            # Only before dispatch or after a definite Discord rejection.
            try:
                await service.delete_menu(
                    menu_id=menu_id,
                    guild_id=guild_id,
                    actor_id=actor.id,
                    unpublished_channel_id=channel_id,
                )
            except Exception:
                logger.exception(
                    "Could not confirm unpublished menu cleanup for %s", menu_id
                )
                return Published(
                    "uncertain",
                    "I couldn't confirm menu cleanup. Check the channel and "
                    "Role Menus before trying again. Any roles created remain.",
                    menu_id=menu_id,
                )
            return refusal

        if blocked := recheck():
            return await cleanup(blocked)
        rows = live_options(guild, option_dicts(options))
        view = RoleMenuView(menu, rows)
        embed, files = build_menu_message(menu or {}, rows, guild)

        # The post may exist. Its saved row guards stale dashboard retries
        # across restarts, and its ID keeps the Discord editor on this menu.
        def uncertain() -> Published:
            return Published(
                "uncertain",
                "I couldn't confirm the post. Check the channel and "
                "Role Menus before trying again. Any roles created remain.",
                menu_id=menu_id,
                revision=menu_revision(menu, options),
            )

        try:
            message = await channel.send(embed=embed, view=view, files=files)
        except (
            discord.HTTPException,
            asyncio.TimeoutError,
            OSError,
            ClientError,
        ) as exc:
            logger.warning("role menu send failed", exc_info=True)
            if _send_uncertain(exc):
                return uncertain()
            return await cleanup(
                Published("refused", f"Discord refused the message. {note}".strip())
            )
        try:
            await service.set_menu_message(
                menu_id,
                message.id,
                guild_id=guild_id,
                expected_channel_id=channel_id,
            )
        except Exception:
            logger.exception("role menu link not confirmed for %s", menu_id)
            return uncertain()
        _check_linked_labels(guild, rows)
        bot.add_view(view, message_id=message.id)
        return Published(
            "posted",
            f"{note} Members can pick right away.".strip(),
            url=message_url(guild.id, channel.id, message.id),
            revision=menu_revision({**(menu or {}), "message_id": message.id}, options),
            menu_id=menu_id,
        )


async def _save(
    bot: Any,
    guild: Any,
    actor: Any,
    draft: RoleMenuDraft,
    menu_id: int,
    note: str,
    recheck: Callable[[], Published | None],
) -> Published:
    from services import reaction_role_service as service

    if await service.get_menu(menu_id) is None:
        return Published(
            "gone", "Somebody deleted this menu. You can post it as a new one."
        )
    if blocked := recheck():
        return blocked
    await service.update_menu(menu_id=menu_id, **_fields(guild, actor, draft))
    menu = await service.get_menu(menu_id) or {}
    options = await service.get_menu_options(menu_id)
    rows = live_options(guild, option_dicts(options))
    view = RoleMenuView(menu, rows)
    channel = post_channel(guild, int(menu.get("channel_id") or 0))
    if menu.get("message_id") and isinstance(channel, discord.abc.Messageable):
        try:
            message = await channel.fetch_message(int(menu["message_id"]))
            embed, files = build_menu_message(menu, rows, guild)
            # ``attachments=`` replaces the card (or clears it when [] —
            # so removing a card on edit drops the old image too).
            await message.edit(embed=embed, view=view, attachments=files)
            bot.add_view(view, message_id=message.id)
            return Published(
                "saved",
                f"Your changes are live. {note}".strip(),
                url=message.jump_url,
                revision=menu_revision(menu, options),
                menu_id=menu_id,
            )
        except discord.HTTPException as exc:
            # Unknown Message is definitive even if the gateway event was missed.
            # Missing access or a server error is not proof of deletion.
            if isinstance(exc, discord.NotFound) and exc.code == 10008:
                await service.menu_posts_deleted(
                    guild.id, int(menu["channel_id"]), [int(menu["message_id"])]
                )
                return Published(
                    "unreached",
                    "Saved. The original post is gone.",
                    menu_id=menu_id,
                )
            logger.info("posted role menu not updated", exc_info=True)
    return Published(
        "unreached", "Saved, but I can't reach the posted message.", menu_id=menu_id
    )


async def post_again(
    bot: Any,
    guild: Any,
    menu: dict[str, Any],
    options: list[Any],
    *,
    actor: discord.Member,
    elsewhere: Any = None,
) -> Published:
    """Send a saved menu again: in its own channel, or *elsewhere* when that is gone."""
    from services import reaction_role_service

    target = as_messageable(
        post_channel(guild, int(menu["channel_id"])),
    ) or as_messageable(elsewhere)
    if target is None:
        return Published("refused", "I can't find a channel to post it in.")
    if _stale_server(bot, guild, target):
        return Published("refused", "Server state changed. Reopen Role Menus.")
    problem = cannot_post(target, guild.me, picture=bool(menu.get("card_template")))
    if problem:
        return Published("refused", problem)
    # A saved row can survive a lost send or a deleted post. Its revision
    # covers the stored choices, not today's permissions or a new audience.
    # Copy goes through the normal publisher and its per-role confirmations.
    if not menu.get("message_id") or target.id != int(menu["channel_id"]):
        for mine in RoleMenuDraft.from_menu(menu, options).roles:
            if problem := refused(guild, actor, mine):
                return Published("refused", f"{problem} Use Change to review the menu.")
            if staff_approval(guild, mine) is not None:
                return Published(
                    "refused",
                    "This menu includes a staff role. Check the channel first, "
                    "then use Copy to review each staff role before posting.",
                )
    # Freeze the old location for both the conditional write and cleanup.
    # A refreshed editor must not redirect deletion while the send is in flight.
    original = menu.copy()
    guild_id, destination = guild.id, target.id
    menu_id = int(original["menu_id"])
    rows = live_options(guild, option_dicts(options))
    view = RoleMenuView(menu, rows)
    embed, files = build_menu_message(menu, rows, guild)
    try:
        message = await target.send(embed=embed, view=view, files=files)
    except (discord.HTTPException, asyncio.TimeoutError, OSError, ClientError) as exc:
        logger.warning("role menu could not be posted again", exc_info=True)
        if _send_uncertain(exc):
            return Published(
                "uncertain",
                "I couldn't confirm the new post. Check the channel and reopen "
                "the saved menu before trying again.",
                menu_id=menu_id,
            )
        return Published("refused", "Discord refused the message.")
    try:
        await reaction_role_service.set_menu_location(
            menu_id,
            destination,
            message.id,
            guild_id=guild_id,
            expected_channel_id=int(original["channel_id"]),
            expected_message_id=original.get("message_id"),
        )
    except Exception:
        # A lost acknowledgement can hide a committed move. Only retire the
        # previous post if the exact new channel and message are authoritative.
        logger.exception("role menu move not confirmed for %s", menu_id)
        try:
            current = await reaction_role_service.get_menu(menu_id)
        except Exception:
            logger.exception("role menu move readback failed for %s", menu_id)
            current = None
        if not current or (
            current.get("menu_id"),
            current.get("guild_id"),
            current.get("channel_id"),
            current.get("message_id"),
        ) != (menu_id, guild_id, destination, message.id):
            return Published(
                "uncertain",
                f"Sent message {message.id}, but I couldn't confirm the link. "
                "Check the saved menu and channel before posting again.",
                menu_id=menu_id,
            )
    bot.add_view(view, message_id=message.id)
    _check_linked_labels(guild, rows)
    # The old message only goes when the new one is there.
    words = f"Posted again in {target.mention}."
    if not await _delete_message(guild, original):
        words += (
            f" ⚠️ I couldn't confirm removal of the old message {original['message_id']}. "
            "Check the original channel and remove only that message if it remains. "
            "Do not repost."
        )
    return Published(
        "posted",
        words,
        url=message_url(guild_id, destination, message.id),
        menu_id=menu_id,
    )


async def delete_menu(guild: Any, actor: Any, menu: dict[str, Any]) -> None:
    """Delete a menu and its message; the roles stay."""
    from services import reaction_role_service

    await reaction_role_service.delete_menu(
        menu_id=int(menu["menu_id"]), guild_id=guild.id, actor_id=actor.id
    )
    await _delete_message(guild, menu)


async def _delete_message(guild: Any, menu: dict[str, Any]) -> bool:
    """True when no post was linked or Discord confirmed its removal."""
    if not (menu.get("message_id") and menu.get("channel_id")):
        return True
    channel = post_channel(guild, int(menu["channel_id"]))
    if isinstance(channel, discord.abc.Messageable):
        try:
            message = await channel.fetch_message(int(menu["message_id"]))
            await message.delete()
            return True
        except discord.NotFound as exc:
            return exc.code == 10008  # Unknown Message, not an ambiguous 404.
        except (discord.HTTPException, asyncio.TimeoutError, OSError, ClientError):
            logger.debug("old role menu message not deleted", exc_info=True)
    return False


__all__ = [
    "GuildMessageable",
    "Published",
    "act_on_preview",
    "adopt",
    "as_messageable",
    "cannot_post",
    "delete_menu",
    "menu_revision",
    "message_url",
    "option_dicts",
    "post_again",
    "post_channel",
    "power",
    "publish",
    "refused",
    "reserve_post",
]
