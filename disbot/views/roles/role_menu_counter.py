"""Live sign-up counter for role menus — the member-facing headcount.

When a role menu has ``show_counts`` on (migration 103), its public embed shows a
**live participant count** beside each role plus a distinct-member total — the
event-RSVP counter the owner asked for ("how many people pressed the button").

Two design choices make it correct and cheap:

* **Current holders, not a stored tally.** The count is derived live from the
  member cache (``guild.members`` ∩ the menu's roles) at render time, so it is
  self-correcting — it drops when a member un-signs or leaves, and there is no
  counter to drift. (This is deliberately *distinct* from the operator-only
  cumulative ``role_menu_pickup_stats`` rollup, which counts lifetime pickup
  EVENTS for Diagnostics.) The bot runs the members intent + startup chunking,
  so the cache is populated.
* **Debounced refresh.** A click schedules a trailing-edge message edit
  (:data:`_DEBOUNCE_SECONDS`); a burst of clicks on a popular event coalesces
  into at most one edit per window per message, so the counter feels live without
  risking Discord's edit rate-limit. The refresh re-reads counts live, so clicks
  during the window are captured by the single trailing edit.

Layer: a ``views`` helper over the audited ``reaction_role_service`` reads (no DB
writes, no role math). The view module imports the pure helpers here; this module
imports the view's embed builder lazily inside the refresh to avoid an import cycle.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field

import discord

from core.runtime import resources
from utils import role_menu_presentation as presentation

logger = logging.getLogger("bot.views.role_menu_counter")

# Discord's embed-field value cap; a roster option's member list is truncated to
# fit, with an "…and N more" tail naming how many were elided.
_ROSTER_FIELD_CAP = 1024
_ROSTER_EMBED_CAP = 6000


@dataclass
class _Window:
    guild: discord.Guild
    roles: set[int] | None = field(default_factory=set)  # None repairs every post
    labels: set[int] = field(default_factory=set)
    sources: dict[int, discord.Message] = field(default_factory=dict)


# One task per guild, one cached message per post, never a queue of clicks.
_DEBOUNCE_SECONDS = 2.5
_pending: dict[int, asyncio.Task] = {}
_dirty: dict[int, _Window] = {}


def collect_counts(
    guild: discord.Guild,
    role_ids: Sequence[int],
) -> tuple[dict[int, int], int]:
    """Per-role current-holder counts + the distinct-member total, in ONE pass.

    Returns ``({role_id: holders}, distinct_total)`` where ``distinct_total`` is
    the number of members holding **at least one** of ``role_ids`` (so a member
    with two of the menu's roles counts once — never double-counted). Derived live
    from the member cache; roles absent from the cache count as 0. One pass over
    ``guild.members`` keeps it ``O(members × |role_ids|)`` regardless of role count.
    """
    wanted = {int(r) for r in role_ids}
    per_role: dict[int, int] = {rid: 0 for rid in wanted}
    distinct = 0
    if not wanted:
        return per_role, distinct
    for member in getattr(guild, "members", None) or []:
        held = wanted.intersection(r.id for r in member.roles)
        if held:
            distinct += 1
            for rid in held:
                per_role[rid] += 1
    return per_role, distinct


def format_count(n: int) -> str:
    """Render a holder count as a compact inline badge (e.g. ``👥 12``)."""
    return f"👥 {n}"


def format_total(total: int) -> str:
    """Render the distinct-member total as the footer headcount line."""
    noun = "person" if total == 1 else "people"
    return f"👥 {total} {noun} signed up"


def _join_members(
    members: Sequence[discord.Member], limit: int = _ROSTER_FIELD_CAP
) -> str:
    """Join member mentions, truncated to one embed field with an "…and N more" tail.

    Mentions render as clickable names and never ping inside an embed. A busy
    option (hundreds of holders) is cut to fit Discord's 1024-char field cap;
    the tail names how many were elided so the count still reads honestly.
    """
    if not members:
        return "—"
    shown: list[str] = []
    used = 0
    for member in members:
        mention = member.mention
        hidden = len(members) - len(shown) - 1
        tail = f"\n…and {hidden} more" if hidden else ""
        used += len(mention) + int(bool(shown))
        if used + len(tail) > limit:
            break
        shown.append(mention)
    text = " ".join(shown)
    hidden = len(members) - len(shown)
    if hidden:
        return f"{text}\n…and {hidden} more" if text else f"{hidden} members"
    return text


def live_options(guild: discord.Guild, options: Sequence[dict]) -> list[dict]:
    """Resolve labels by ID without changing the saved editor revision."""
    rows = []
    for option in options:
        rid = int(option["role_id"])
        role = resources.resolve_role(guild, role_id=rid)
        name = role.name if role else f"Unavailable · {rid}"
        rows.append({**option, "label": name})

    # Buttons truncate after 80 characters. Keep the ID visible when two
    # options would otherwise look identical, even for long role names.
    keys = [row["label"][:80].casefold() for row in rows]
    if len(set(keys)) != len(keys):
        # A third role could already be named like a suffixed duplicate.
        for row in rows:
            suffix = f" · {row['role_id']}"
            if not row["label"][:80].endswith(suffix):
                row["label"] = row["label"][: 80 - len(suffix)] + suffix
    return rows


def build_roster_embed(
    menu: dict | None,
    options: Sequence[dict],
    guild: discord.Guild,
) -> discord.Embed:
    """Render "who's in" for a counted menu — one field per option + its holders.

    The roster reads **current holders** live (``role.members``) — the same
    primitive as the counter — so it never needs stored per-user history. Options
    whose role was deleted are skipped; an option with no holders reads "—". The
    member list per option is truncated to fit the embed (see :func:`_join_members`).
    """
    theme = presentation.get_theme((menu or {}).get("theme"))
    title = (menu or {}).get("title") or "Pick your roles"
    embed = discord.Embed(title=f"👥 Who's in — {title[:100]}", color=theme.color)
    rows: list[tuple[str, list[discord.Member]]] = []
    for opt in live_options(guild, options[:25]):
        role = resources.resolve_role(guild, role_id=int(opt["role_id"]))
        if role is None:
            continue
        label = opt["label"]
        members = sorted(
            getattr(role, "members", []),
            key=lambda m: (m.display_name or "").lower(),
        )
        rows.append((f"{label[:100]} · {len(members)}", members))
    if not rows:
        embed.description = "This menu has no live roles right now."
        return embed

    # Reserve every heading first. A large early role must never crowd out
    # another role or make the whole reply too large for Discord.
    headings = (embed.title or "") + "".join(name for name, _ in rows)
    remaining = _ROSTER_EMBED_CAP - len(headings.encode("utf-16-le")) // 2
    for index, (name, members) in enumerate(rows):
        limit = min(_ROSTER_FIELD_CAP, remaining // (len(rows) - index))
        value = _join_members(members, limit)
        embed.add_field(name=name, value=value, inline=False)
        remaining -= len(value)
    return embed


def schedule_count_refresh(
    message: discord.Message | None,
    changed_roles: Sequence[int],
) -> None:
    """A change on any menu can affect counted menus in other channels."""
    if message is None or not changed_roles or message.guild is None:
        return
    roles_changed(message.guild, changed_roles, message=message)


def roles_changed(
    guild: discord.Guild,
    changed_roles: Sequence[int] | None,
    *,
    message: discord.Message | None = None,
    labels: bool = False,
) -> None:
    """Combine gateway and menu changes. None requests a full recovery pass."""
    if changed_roles is not None and not changed_roles:
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:  # pragma: no cover - only outside an event loop
        return
    gid = guild.id
    window = _dirty.get(gid)
    if changed_roles is None:
        # A fresh gateway session may replace the guild object. Drop old
        # message references too, since they still point at the old members.
        _dirty[gid] = _Window(guild, roles=None)
    else:
        if window is None:
            window = _dirty[gid] = _Window(guild)
        if window.roles is not None:
            window.roles.update(changed_roles)
            if labels:
                window.labels.update(changed_roles)
        if message is not None and message.guild is window.guild:
            window.sources[message.id] = message
    if gid not in _pending:
        _pending[gid] = loop.create_task(_drain(gid))


async def _drain(gid: int) -> None:
    """One lookup per burst, one edit at a time, no lost mid-edit clicks."""
    from services import reaction_role_service
    from views.roles.role_menu_publish import post_channel

    try:
        while gid in _dirty:
            await asyncio.sleep(_DEBOUNCE_SECONDS)
            window = _dirty.pop(gid)
            roles = sorted(window.roles) if window.roles is not None else None
            try:
                posts = await reaction_role_service.list_counted_posts(
                    gid, roles, labels=sorted(window.labels)
                )
            except Exception:  # noqa: BLE001 — best-effort cosmetic refresh
                logger.warning("Cannot list counted role menus", exc_info=True)
                continue
            for post in posts:
                try:
                    mid = post["message_id"]
                    target = window.sources.get(mid)
                    if target is None:
                        channel = post_channel(window.guild, post["channel_id"])
                        partial = getattr(channel, "get_partial_message", None)
                        if partial is None:
                            continue
                        target = partial(mid)
                    await _run_refresh(
                        target,
                        post["menu_id"],
                        labels=roles is None or bool(window.labels),
                    )
                except Exception:  # noqa: BLE001 — isolate unavailable channels
                    logger.debug("Cannot resolve counted role post", exc_info=True)
    finally:
        _dirty.pop(gid, None)
        _pending.pop(gid, None)


async def _run_refresh(
    message: discord.Message | discord.PartialMessage,
    menu_id: int,
    *,
    labels: bool = False,
) -> None:
    """Edit a current post after the shared debounce window.

    Re-reads the menu + options + counts at edit time so the figure is current.
    A rename or reconnect also updates labels on menus without counts.
    Cosmetic, so every failure mode is swallowed — the role mutation that
    triggered the refresh already succeeded and must never be undone by a bad edit.
    """
    # Lazy imports: the view module imports this one at top level, so importing it
    # back here would be a cycle.
    from services import reaction_role_service
    from views.roles.role_menu_publish import reserve_post
    from views.roles.role_menu_view import RoleMenuView, build_menu_embed

    try:
        guild = message.guild
        if guild is None:
            return
        async with reserve_post(guild.id, menu_id, wait=True):
            # Reposting moves the menu even if removing the old message fails.
            # Check its location after the options read, just before rendering.
            opts = await reaction_role_service.get_menu_options(menu_id)
            menu = await reaction_role_service.get_menu(menu_id)
            if (
                not menu
                or (not labels and not menu.get("show_counts"))
                or menu.get("guild_id") != guild.id
                or menu.get("channel_id") != message.channel.id
                or menu.get("message_id") != message.id
            ):
                return
            # The click predates the debounce window. A saved edit can have
            # added or removed the card on the same post. Replacements use the
            # same filename. Newly added cards and partial posts need a read.
            card = presentation.get_card_template(menu.get("card_template"))
            attachments = getattr(message, "attachments", []) if card else []
            if card and not attachments:
                current = await message.channel.fetch_message(message.id)
                if menu != await reaction_role_service.get_menu(menu_id):
                    return  # the post or its settings changed during the fetch
                attachments = current.attachments
            options = [
                {"role_id": o.role_id, "emoji": o.emoji, "label": o.label} for o in opts
            ]
            embed = build_menu_embed(menu, options, guild)
            # Re-reference an existing banner-card attachment without re-uploading it
            # (editing the embed alone keeps the message's current attachments).
            if attachments:
                embed.set_image(url=f"attachment://{attachments[0].filename}")
            if labels:
                view = RoleMenuView(menu, live_options(guild, options))
                await message.edit(embed=embed, view=view)
            else:
                await message.edit(embed=embed)
    except discord.HTTPException:
        pass  # message gone / not editable / rate-limited — counter is cosmetic
    except Exception:  # noqa: BLE001 — a refresh must never crash the click path
        logger.debug("role_menu_counter: count refresh failed", exc_info=True)


__all__ = [
    "build_roster_embed",
    "collect_counts",
    "format_count",
    "format_total",
    "live_options",
    "roles_changed",
    "schedule_count_refresh",
]
