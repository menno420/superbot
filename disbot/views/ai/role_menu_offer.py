"""Prepare an editable role menu through the existing show_menu offer."""

from __future__ import annotations

import re
from copy import deepcopy
from typing import Any
from weakref import WeakValueDictionary

import discord

from utils.offer_requests import _words, asks_to_change, asks_to_open
from utils.role_menu_draft import DraftRole, RoleMenuDraft
from views.finder import find_for
from views.roles import role_menu_publish as publishing
from views.roles.role_menu_builder import RoleMenuBuilder, RoleMenuListView

_TEXT_EDIT = re.compile(
    r"(?:change|set|wijzig|verander|zet) (?:the |de )?"
    r"(title|titel|description|beschrijving) (?:to|naar|op|in) (.+)",
    re.I,
)

# A follow-up can only reach a live, unpublished editor in this conversation.
_active: WeakValueDictionary[tuple[int, int, int], RoleMenuBuilder] = (
    WeakValueDictionary()
)


def _destination(message: discord.Message) -> publishing.GuildMessageable | None:
    guild = message.guild
    if guild is None or not isinstance(message.author, discord.Member):
        return None
    targets = re.findall(r"<#(\d+)>|#([\w-]+)", message.content)
    if not targets and re.search(r"\b(here|hier)\b", _words(message.content), re.I):
        if re.search(r"\b(not|niet|never|nooit)\b", _words(message.content), re.I):
            return None
        here = publishing.as_messageable(message.channel)
        if here and here.permissions_for(message.author).view_channel:
            return here
    if len(targets) != 1:
        return None
    number, name = targets[0]
    matches = [
        c
        for c in guild.text_channels
        if (str(c.id) == number if number else c.name.casefold() == name.casefold())
    ]
    if len(matches) != 1 or not matches[0].permissions_for(message.author).view_channel:
        return None
    return matches[0]


def prepare(
    message: discord.Message, names: list[str], previous: RoleMenuDraft | None
) -> RoleMenuDraft:
    """Only take choices actually named by the author. Never create or grant."""
    draft = deepcopy(previous) if previous else RoleMenuDraft()
    text = _words(message.content).casefold()
    if previous:
        remove = re.fullmatch(
            r"(?:please )?(?:remove|drop|verwijder|haal) (.+?)"
            r"(?: from (?:my |the )?(?:role menu )?draft| uit (?:mijn |het )?concept| weg)?[.!]?",
            text,
        )
        if remove:
            matches = [r for r in draft.roles if r.name.casefold() == remove[1]]
            if len(matches) != 1:
                raise ValueError("Choose one existing draft choice.")
            draft.drop(matches[0])
            return draft
        if re.search(
            r"\b(remove|drop|verwijder|rename|hernoem|delete|cancel|annuleer)\b", text
        ):
            raise ValueError("Use the editor for this change.")
        label = _TEXT_EDIT.fullmatch(_words(message.content))
        if label:
            title = label[1].casefold() in {"title", "titel"}
            if len(label[2]) > (100 if title else 2000):
                raise ValueError("Shorten the text.")
            if title:
                draft.title = label[2]
            else:
                draft.description = label[2]
            return draft
    if re.search(r"\b(buttons?|knoppen)\b", text):
        draft.style = "button"
    elif "dropdown" in text:
        draft.style = "dropdown"
    if re.search(r"\b(pick|choose|select|kies) (only )?(one|één)\b", text):
        draft.set_rule("one")
    elif re.search(r"\b(several|multiple|many|meerdere)\b", text):
        draft.set_rule("any")
    limit = re.search(r"\b(?:up to|at most|maximaal) (\d+)\b", text)
    if limit:
        if not 1 <= int(limit[1]) <= 25:
            raise ValueError("Choose a limit from 1 to 25.")
        draft.set_rule("one" if int(limit[1]) == 1 else str(int(limit[1])))
    existing = {role.name.casefold() for role in draft.roles}
    for name in names:
        # A model may repeat the whole list on a style-only follow-up. Keep the
        # original identities and colours. Never adopt a new role from memory.
        if isinstance(name, str) and name.casefold() in existing:
            continue
        if (
            not isinstance(name, str)
            or not re.fullmatch(r"[\w][\w +.'-]{0,99}", name)
            or name.casefold() not in text
        ):
            raise ValueError("Check the role names and list each one in your request.")
        mine = publishing.adopt(message.guild, DraftRole(name))
        if publishing.refused(message.guild, message.author, mine) or publishing.power(
            message.guild, mine
        ):
            raise ValueError(
                "A role needs review. Choose safe, unambiguous roles in `!rolemenu`."
            )
        if not draft.has(mine) and not draft.add(mine):
            raise ValueError("A menu can contain up to 25 choices.")
    return draft


async def show(
    message: discord.Message, reply: discord.Message, wanted: dict[str, Any]
) -> None:
    guild = message.guild
    entries = await find_for(message, "role menu") if guild else []
    words = _words(message.content)
    choice_edit = wanted["value"].get("revise") and re.fullmatch(
        r"(?:please )?(?:add|remove|drop|verwijder|haal|voeg) .+", words, re.I
    )
    if (
        not guild
        or not any(e.action == "role_menu" for e in entries)
        or not (
            asks_to_change(message.content)
            or asks_to_open(message.content)
            or choice_edit
        )
    ):
        await reply.edit(
            content="Use `!roles` to see which actions are available here."
        )
        return
    if re.search(r"\b(emoji|react|reactions?|reactie)\b", message.content, re.I):
        await reply.edit(
            content="For emoji, use **Apps → Add reaction role** on the target message. I can’t bind reactions from chat."
        )
        return
    key = (guild.id, message.channel.id, message.author.id)
    data = wanted["value"]
    revising = data.get("revise") or re.search(
        r"\b(?:change|edit|update|switch|verander|wijzig)\b.*\b(?:draft|concept)\b",
        words,
        re.I,
    )
    old = _active.get(key) if revising else None
    if revising and (
        not old
        or old.is_finished()
        or old._busy
        or old.menu_id is not None
        or old.screen not in {"main", "guide", "review"}
        or not old.message
    ):
        await reply.edit(
            content="I can’t find an active draft here. Return to its editor or start with `!rolemenu`."
        )
        return
    try:
        draft = prepare(message, data["roles"], old.draft if old else None)
    except ValueError:
        if old and re.search(
            r"\b(remove|drop|verwijder|haal|rename|hernoem|delete|cancel|annuleer)\b",
            words,
            re.I,
        ):
            await reply.edit(
                content="Nothing changed. Try ‘Remove Minecraft’ with one exact choice name. To cancel, use Cancel in the editor."
            )
            return
        await reply.edit(
            content="Check the names and choose up to 25 unambiguous, non-staff roles in `!rolemenu`."
        )
        return
    channel = (
        _destination(message)
        if not old
        or "#" in message.content
        or re.search(r"\b(here|hier)\b", words, re.I)
        else old.channel
    )
    if old:
        if _TEXT_EDIT.fullmatch(words):
            channel = old.channel
        if channel is None and old.channel is not None:
            await reply.edit(
                content="I couldn’t identify one visible channel. Nothing changed. Use Channel in your draft."
            )
            return
        if draft == old.draft and channel == old.channel:
            await reply.edit(
                content="Nothing changed. Try ‘Use buttons instead’ or edit the choices in your draft."
            )
            return
    parent = RoleMenuListView(message.author, guild, message.channel)
    view = RoleMenuBuilder(message.author, guild, channel, parent=parent, draft=draft)
    target = old.message if old else reply
    if target is None:
        return
    embed, files = view.build_message()
    note = "Everyone here sees this draft. Only you can edit it."
    example = (
        "Use dropdown instead" if draft.style == "button" else "Use buttons instead"
    )
    note += (
        f" Mention me to revise it, e.g. “{example}”. ⏳ means wait, then ask again."
    )
    if channel is None:
        note += " Choose a destination with Channel."
    if not draft.roles:
        note += " Choose roles with Roles."
    view.message = await target.edit(
        content=view.content(note),
        embed=embed,
        attachments=files,
        view=view,
        allowed_mentions=discord.AllowedMentions.none(),
    )
    _active[key] = view
    if old:
        old.stop()
        await reply.edit(
            content=f"Updated [your draft]({view.message.jump_url}). Nothing was published."
        )
