"""Interaction-response helpers for cog button/modal callbacks.

Discord interaction tokens expire 3 seconds after the user clicks.  Any
handler that performs DB I/O, governance resolution, or substantial
rendering before responding risks the user seeing "Interaction Failed".

The standard discord.py pattern is:

    await interaction.response.defer()         # within 3 s
    # ... slow work ...
    await interaction.followup.send(...)       # or edit_original_response

The helpers in this module make that pattern safe and consistent:

- :func:`safe_defer` defers idempotently — if the response is already
  done (an earlier ephemeral reply, for example) defer becomes a no-op
  rather than raising ``InteractionResponded``.
- :func:`safe_followup` chooses ``followup.send`` vs
  ``response.send_message`` based on whether ``defer`` has been called.
- :func:`safe_edit` edits the panel's anchor message regardless of
  whether the handler deferred first.

All three swallow the narrow set of recoverable errors (token expiry,
already-responded) that arise from races (e.g. user dismissed the modal
mid-handler), log them at WARNING, and never raise.  Callers do not
need to wrap their interaction work in try/except blocks for these
specific failure modes.

This module addresses CRIT-2 (no defer in I/O-heavy callbacks) from
the platform-hardening plan.  Adoption across cogs lands in F5.
"""

from __future__ import annotations

import itertools
import logging
from collections import OrderedDict
from collections.abc import Sequence
from types import SimpleNamespace
from typing import Any

import discord

logger = logging.getLogger("bot.runtime.interaction")

# Which view :func:`safe_edit` put on a message last: message id -> (view id, tick).
# A panel that swaps screens on one message leaves the old view's timeout running;
# this is how that timeout learns that the message is no longer its own.
_MAX_SHOWN = 4096
_shown: OrderedDict[int, tuple[str, int]] = OrderedDict()
_ticks = itertools.count(1)


def next_tick() -> int:
    """A number that only goes up: tells what came first, without a clock."""
    return next(_ticks)


def _note_shown(message_id: int, view: discord.ui.View) -> None:
    _shown[message_id] = (getattr(view, "id", ""), next_tick())
    _shown.move_to_end(message_id)
    while len(_shown) > _MAX_SHOWN:
        _shown.popitem(last=False)


def was_replaced(message_id: int, view: discord.ui.View, made_at: int) -> bool:
    """Whether another view took over this message after ``view`` was made.

    ``made_at`` is :func:`next_tick` at the view's construction.
    """
    view_id, shown_at = _shown.get(message_id, (view.id, 0))
    return view_id != view.id and shown_at > made_at


def is_private(message: Any) -> bool:
    """Whether only one member sees this message ("Only you can see this")."""
    return getattr(getattr(message, "flags", None), "ephemeral", False) is True


class SourcePanel:
    """The panel a press came from, to redraw it after the press was answered.

    ``interaction.message.edit`` never works on a private message: Discord only
    lets the press that came from it change it, for fifteen minutes.
    """

    def __init__(self, interaction: discord.Interaction) -> None:
        self._interaction = interaction

    async def edit(self, **kwargs: Any) -> None:
        message = self._interaction.message
        if message is None:
            return
        if is_private(message):
            await self._interaction.followup.edit_message(message.id, **kwargs)
        else:
            await message.edit(**kwargs)
        view = kwargs.get("view")
        if view is not None:
            _note_shown(message.id, view)


def has_other_view(message: Any, view: discord.ui.View) -> bool:
    """Whether buttons of another live view are on ``message`` now.

    Many screens are drawn without :func:`safe_edit`, so this asks discord.py,
    which keeps the items it listens to per message. It reads a private field
    (there is no public one); without it the answer is ``False``.
    """
    store = getattr(getattr(message, "_state", None), "_view_store", None)
    listening = getattr(store, "_views", None)
    if not isinstance(listening, dict):
        return False
    return any(
        item.view is not None and item.view is not view and not item.view.is_finished()
        for item in listening.get(message.id, {}).values()
    )


def help_ctx_shim(interaction: discord.Interaction) -> SimpleNamespace:
    """Build a ctx-like object from an interaction for help-menu view dispatch.

    Cog hub views (e.g. _AdminPanelView, _XpHubView, _ChannelManagerView)
    were written to take a commands.Context.  When the help dropdown opens
    them directly we only have a discord.Interaction.  The four attributes
    those views read from ctx are ``author``, ``guild``, ``channel``, and
    ``bot`` — this shim exposes them.

    Views that need ``ctx.invoke``, ``ctx.send``, ``ctx.prefix``, or
    ``ctx.message`` cannot use this shim and must take their dependencies
    directly instead.
    """
    return SimpleNamespace(
        author=interaction.user,
        guild=interaction.guild,
        channel=interaction.channel,
        bot=interaction.client,
    )


# Discord embed size limits.
# https://discord.com/developers/docs/resources/message#embed-object-embed-limits
_EMBED_TITLE_LIMIT = 256
_EMBED_DESCRIPTION_LIMIT = 4096
_EMBED_FIELD_NAME_LIMIT = 256
_EMBED_FIELD_VALUE_LIMIT = 1024
_EMBED_FOOTER_LIMIT = 2048
_EMBED_AUTHOR_LIMIT = 256
_EMBED_MAX_FIELDS = 25
# Discord also caps the SUM of title + description + every field name/value +
# footer + author at 6000; an embed can pass every per-component check above and
# still be rejected whole on this total.
_EMBED_TOTAL_LIMIT = 6000


def _clip(text: str, limit: int) -> str:
    """Truncate ``text`` to ``limit`` chars (ellipsis-terminated)."""
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _embed_total_len(embed: discord.Embed) -> int:
    """Sum of all text Discord counts toward the 6000-char embed budget."""
    total = len(embed.title or "") + len(embed.description or "")
    for field in embed.fields:
        total += len(field.name or "") + len(field.value or "")
    total += len(embed.footer.text or "")
    total += len(embed.author.name or "")
    return total


def clamp_embed(embed: discord.Embed) -> discord.Embed:
    """Truncate ``embed`` in place to Discord's hard size limits.

    A single over-limit component — most commonly a field ``value``
    over 1024 chars, but also an over-long ``description`` / title /
    footer — makes Discord reject the *entire* message with
    ``400 Invalid Form Body``.  Inside a panel edit that means the edit
    never lands and the UI silently freezes (observed: the diagnostics
    "Database" panel, whose "Unexpected Tables" field overflowed once
    the schema grew past ~50 tables).  Clamping each component to its
    documented maximum degrades an oversized payload to a
    truncated-but-rendered panel instead of a hard failure.

    Only mutates when a value actually exceeds its limit, so well-formed
    embeds pass through unchanged.  Returns the same object for
    call-site convenience.
    """
    if not isinstance(embed, discord.Embed):
        # Defensive: callers should pass a discord.Embed, but never choke
        # on a non-embed (e.g. a test double) — just hand it back.
        return embed
    if embed.title and len(embed.title) > _EMBED_TITLE_LIMIT:
        embed.title = _clip(embed.title, _EMBED_TITLE_LIMIT)
    if embed.description and len(embed.description) > _EMBED_DESCRIPTION_LIMIT:
        embed.description = _clip(embed.description, _EMBED_DESCRIPTION_LIMIT)

    for idx, field in enumerate(embed.fields):
        name = field.name or ""
        value = field.value or ""
        if len(name) > _EMBED_FIELD_NAME_LIMIT or len(value) > _EMBED_FIELD_VALUE_LIMIT:
            embed.set_field_at(
                idx,
                name=_clip(name, _EMBED_FIELD_NAME_LIMIT),
                value=_clip(value, _EMBED_FIELD_VALUE_LIMIT),
                inline=field.inline,
            )

    # Guard the field-count cap too: drop the overflow rather than let
    # the API reject the whole embed.
    while len(embed.fields) > _EMBED_MAX_FIELDS:
        embed.remove_field(_EMBED_MAX_FIELDS)

    footer = embed.footer
    if footer.text and len(footer.text) > _EMBED_FOOTER_LIMIT:
        embed.set_footer(
            text=_clip(footer.text, _EMBED_FOOTER_LIMIT),
            icon_url=footer.icon_url,
        )

    author = embed.author
    if author.name and len(author.name) > _EMBED_AUTHOR_LIMIT:
        embed.set_author(
            name=_clip(author.name, _EMBED_AUTHOR_LIMIT),
            url=author.url,
            icon_url=author.icon_url,
        )

    # Total-budget pass — Discord rejects the whole embed when the SUM of all
    # text exceeds 6000, even when every individual component is within its own
    # limit (observed: the !platform Runtime panel — many fields each <1024
    # summing >6000 → 400, the panel edit silently dropped, so its Back button
    # never rendered).  Trim trailing fields first (least-essential detail),
    # then the description, so the payload renders truncated instead of
    # hard-failing.
    if _embed_total_len(embed) > _EMBED_TOTAL_LIMIT:
        while embed.fields and _embed_total_len(embed) > _EMBED_TOTAL_LIMIT:
            embed.remove_field(len(embed.fields) - 1)
        if embed.description and _embed_total_len(embed) > _EMBED_TOTAL_LIMIT:
            over = _embed_total_len(embed) - _EMBED_TOTAL_LIMIT
            embed.description = _clip(
                embed.description,
                max(1, len(embed.description) - over),
            )
    return embed


async def safe_defer(
    interaction: discord.Interaction,
    *,
    ephemeral: bool = False,
    thinking: bool = False,
) -> bool:
    """Defer the interaction response within the 3-second window.

    Args:
        interaction: the Discord interaction to defer.
        ephemeral: whether the eventual followup should be ephemeral.
        thinking: show the "Bot is thinking..." indicator while deferred.

    Returns:
        ``True`` if the interaction is deferred (or was already done);
        ``False`` if deferral failed (token expired, HTTP error). A
        ``False`` return means subsequent followup attempts will also
        fail — the caller should bail out of the handler.
    """
    if interaction.response.is_done():
        return True
    try:
        await interaction.response.defer(ephemeral=ephemeral, thinking=thinking)
        return True
    except discord.NotFound:
        # 10062 Unknown Interaction — token expired before defer reached Discord.
        logger.warning(
            "safe_defer: interaction token expired (user=%s)",
            getattr(interaction.user, "id", None),
        )
        return False
    except discord.HTTPException as exc:
        logger.warning("safe_defer: HTTP error %s", exc)
        return False


async def safe_followup(
    interaction: discord.Interaction,
    content: str | None = None,
    *,
    embed: discord.Embed | None = None,
    view: discord.ui.View | None = None,
    file: discord.File | None = None,
    ephemeral: bool = False,
    allowed_mentions: discord.AllowedMentions | None = None,
    top: discord.Embed | None = None,
) -> discord.Message | None:
    """Send a response message regardless of deferred state.

    ``top`` is an extra embed above ``embed`` (a picture, for example).

    If the interaction has already been responded to or deferred this
    routes through ``interaction.followup.send``; otherwise it uses
    ``interaction.response.send_message`` and fetches the original
    message for the return value.

    Returns the sent message, or ``None`` if delivery failed.
    """
    # dict[str, Any] so **kwargs unpacks into the typed Discord signatures
    # (followup.send / response.send_message / response.edit_message) without
    # mypy demanding the exact type of each value.
    kwargs: dict[str, Any] = {}
    if content is not None:
        kwargs["content"] = content
    if embed is not None and top is not None:
        kwargs["embeds"] = [top, clamp_embed(embed)]
    elif embed is not None:
        kwargs["embed"] = clamp_embed(embed)
    if view is not None:
        kwargs["view"] = view
    if file is not None:
        kwargs["file"] = file
    if ephemeral:
        kwargs["ephemeral"] = True
    if allowed_mentions is not None:
        kwargs["allowed_mentions"] = allowed_mentions

    try:
        if interaction.response.is_done():
            return await interaction.followup.send(**kwargs)
        await interaction.response.send_message(**kwargs)
        try:
            return await interaction.original_response()
        except discord.HTTPException:
            return None
    except discord.NotFound:
        logger.warning(
            "safe_followup: interaction token expired (user=%s)",
            getattr(interaction.user, "id", None),
        )
        return None
    except discord.HTTPException as exc:
        logger.warning("safe_followup: HTTP error %s", exc)
        return None


async def safe_edit(
    interaction: discord.Interaction,
    *,
    content: str | None = None,
    embed: discord.Embed | None = None,
    view: discord.ui.View | None = None,
    attachments: Sequence[discord.File | discord.Attachment] | None = None,
    top: discord.Embed | None = None,
    replace_panel: bool = False,
) -> bool:
    """Edit the original message regardless of deferred state.

    ``top`` is an extra embed above ``embed`` (a picture, for example).

    Before acknowledgement use ``response.edit_message``. For a deferred component
    update on an ephemeral or ordinary bot message, edit ``@original`` with the
    current token. A prefix reply is not a followup webhook message.
    A thinking defer creates a separate response, so in
    that case keep targeting the source message by ID.

    ``attachments`` controls the message's files **in place**, so a panel
    that swaps screens on one anchor message can carry an image (e.g. a PIL
    stat card) without spawning a separate ephemeral follow-up that stacks:

    * ``attachments=[file]`` sets that file (pair with an embed
      ``set_image("attachment://<name>")``).
    * ``attachments=[]`` clears any existing attachment — what a navigate-away
      edit passes so a prior screen's image does not linger on the next screen.
    * ``attachments=None`` (the default) leaves attachments untouched —
      Discord preserves whatever the message already had, the historical
      behaviour for every text-only panel edit.

    A full panel replacement also clears stale prompt text and binds
    timeout edits to the interaction message returned by Discord.

    Returns ``True`` on success, ``False`` if the edit failed.
    """
    # dict[str, Any] so **kwargs unpacks into the typed Discord signatures
    # (followup.send / response.send_message / response.edit_message) without
    # mypy demanding the exact type of each value.
    kwargs: dict[str, Any] = {}
    if replace_panel or content is not None:
        kwargs["content"] = content
    if embed is not None and top is not None:
        kwargs["embeds"] = [top, clamp_embed(embed)]
    elif embed is not None:
        kwargs["embed"] = clamp_embed(embed)
    if view is not None:
        kwargs["view"] = view
    if attachments is not None:
        kwargs["attachments"] = attachments

    edited: discord.Message | None
    try:
        if interaction.response.is_done():
            if interaction.message is None or (
                (
                    getattr(interaction, "type", None)
                    is discord.InteractionType.component
                    or (
                        replace_panel
                        and getattr(interaction, "type", None)
                        is discord.InteractionType.modal_submit
                    )
                )
                and getattr(interaction.response, "type", None)
                is discord.InteractionResponseType.deferred_message_update
                and (
                    getattr(interaction.message, "webhook_id", ...) is None
                    or getattr(
                        getattr(interaction.message, "flags", None), "ephemeral", False
                    )
                    is True
                )
            ):
                edited = await interaction.edit_original_response(**kwargs)
            elif getattr(
                interaction.message, "webhook_id", ...
            ) is None and not is_private(interaction.message):
                # An ordinary channel message is not the webhook's to edit.
                edited = await interaction.message.edit(**kwargs)
            else:
                edited = await interaction.followup.edit_message(
                    message_id=interaction.message.id,
                    **kwargs,
                )
        else:
            callback = await interaction.response.edit_message(**kwargs)
            edited = getattr(callback, "resource", None)
        if view is not None and interaction.message is not None:
            _note_shown(interaction.message.id, view)
            if replace_panel and hasattr(view, "message"):
                # The raw component source cannot edit ephemeral messages.
                view.message = (
                    edited
                    if isinstance(edited, discord.Message)
                    else await interaction.original_response()
                )  # type: ignore[attr-defined]
        return True
    except discord.NotFound:
        logger.warning(
            "safe_edit: message or interaction missing (user=%s)",
            getattr(interaction.user, "id", None),
        )
        return False
    except discord.HTTPException as exc:
        logger.warning("safe_edit: HTTP error %s", exc)
        return False
