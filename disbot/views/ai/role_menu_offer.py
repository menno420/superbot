"""Prepare an editable role menu through the existing show_menu offer."""

from __future__ import annotations

import re
from copy import deepcopy
from typing import Any

import discord

from utils.offer_requests import (
    ROLE_TEXT_EDIT,
    _words,
    asks_to_change,
    asks_to_open,
    role_drafts,
    role_style_edit,
    role_words,
)
from utils.role_menu_draft import DraftRole, RoleMenuDraft
from views.finder import find_for
from views.roles import role_menu_publish as publishing
from views.roles.role_menu_builder import RoleMenuBuilder, RoleMenuListView


class DraftOptionError(ValueError):
    """A requested option could not be applied safely to the preview."""


_TITLE = re.compile(
    r"\b(?:(?:change|set|wijzig|verander|zet) (?:the |de )?"
    r"(?:title|titel) (?:to|naar|op|in)|(?:with (?:the )?title|met (?:de )?titel))"
    r"\b\s*[:=]?\s*",
    re.I,
)
_PLAYER_COUNTS = (
    r"laat zien hoeveel (?:mensen|leden) (?:ieder|elk) spel spelen"
    r"|show how many (?:people|members) play each game"
)
_TITLE_END = re.compile(
    r"(?:[,;.!?\n]\s*(?:(?:and|en)\s+)?|\s+(?:and|en)\s+)"
    r"(?=(?:(?:use|gebruik|keep) (?:the |de )?(?:buttons?|knoppen|dropdown|"
    r"pick one|existing roles?|bestaande rol(?:len)?)|"
    r"(?:show|display|hide|toon|verberg) (?:the |de )?(?:live )?(?:counts?|aantallen|tellers)|"
    rf"(?:{_PLAYER_COUNTS})|"
    r"laat (?:de )?(?:live )?(?:aantallen|tellers) zien|"
    r"(?:pick|choose|select|kies) (?:only )?(?:one|één|1|any|multiple|several|meerdere)|"
    r"(?:iedereen mag er |laat leden )?(?:één|een|1) (?:rol )?kiezen|"
    r"(?:maximaal|up to|at most) \w+|buttons?|knoppen|dropdown|exclusive|exclusief|"
    r"do not|don't|don’t|without|zonder|niet|nog niet)\b)",
    re.I,
)


def _options(raw: str) -> tuple[str, str | None]:
    own = _words(raw)
    label = ROLE_TEXT_EDIT.fullmatch(own)
    if label and label[1].casefold() in {"description", "beschrijving"}:
        # A description is free text. Never execute instructions inside it.
        return own, None
    words, quoted = role_words(raw)
    matches = list(_TITLE.finditer(words))
    if not matches and not quoted:
        if re.search(r"\b(?:with (?:the )?title|met (?:de )?titel)\b", words, re.I):
            raise DraftOptionError("Give one title in double quotes.")
        return words, None
    if len(matches) != 1 or len(quoted) > 1:
        raise DraftOptionError("Give one title in double quotes.")
    match = matches[0]
    if re.search(r"\b(?:not|never|niet|don't|don’t)\s*$", words[: match.start()], re.I):
        raise DraftOptionError("Give one title in double quotes.")
    tail = words[match.end() :]
    if quoted:
        if not tail.startswith("\0"):
            raise DraftOptionError("Give one title in double quotes.")
        value, rest = quoted[0], tail[1:]
    else:
        boundary = _TITLE_END.search(tail)
        value = tail[: boundary.start()] if boundary else tail
        rest = tail[boundary.end() :] if boundary else ""
        value = value.strip()
    if not value or len(value) > 100 or "\n" in value or '"' in value:
        raise DraftOptionError("Use a single-line title of 1–100 characters.")
    return words[: match.start()] + " " + rest, value


def _destination(
    message: discord.Message, words: str | None = None
) -> publishing.GuildMessageable | None:
    guild = message.guild
    if guild is None or not isinstance(message.author, discord.Member):
        return None
    words = _words(message.content) if words is None else words
    targets = re.findall(r"<#(\d+)>|#([\w-]+)", words)
    if not targets and re.search(r"\b(here|hier)\b", words, re.I):
        if re.search(r"\b(not|niet|never|nooit)\b", words, re.I):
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
    return _prepare(message, names, previous, *_options(message.content))


_LIMIT_WORDS = {
    word: n
    for words in (
        "one two three four five six seven eight nine ten",
        "een twee drie vier vijf zes zeven acht negen tien",
    )
    for n, word in enumerate(words.split(), 1)
}


def _limits(text: str) -> set[int]:
    """Parse complete limits after hiding labels. Refuse ranges and fractions."""
    limits: set[int] = set()
    for marker in re.finditer(r"\b(?:up to|at most|maximaal)\b", text):
        tail = text[marker.end() :]
        match = re.match(
            r"\s+(\w+)\b(?:\s+(?:roles?|games?|choices?|items?|rol(?:len)?|"
            r"spellen|spelletjes|spel|keuzes?))?(?:\s+(?:kunnen )?kiezen)?"
            r"(?:\s+(?:in )?(?:<#\d+>|#[\w-]+|here|hier))?"
            r"(?=\s*(?:$|[.!?](?!\d)|[,;](?!\s*(?:\d|of\b|or\b))|"
            r"(?:and|en)\s+(?:show|display|hide|toon|verberg|laat|use|gebruik|"
            r"at most|up to|maximaal|pick|choose|kies)\b))",
            tail,
        )
        if not match:
            raise DraftOptionError("Give one whole-number limit from 1 to 25.")
        token = match[1].replace("é", "e")
        value = _LIMIT_WORDS.get(token)
        if re.fullmatch(r"[0-9]{1,2}", token):
            value = int(token)
        if not value or value > 25:
            raise DraftOptionError("Give one whole-number limit from 1 to 25.")
        limits.add(value)
    return limits


def _prepare(
    message: discord.Message,
    names: list[str],
    previous: RoleMenuDraft | None,
    words: str,
    title: str | None,
) -> RoleMenuDraft:
    if previous:
        # Keep draft-local provenance without sharing mutable choice objects.
        memo = {id(r.choice_token): r.choice_token for r in previous.roles}
        draft = deepcopy(previous, memo)
    else:
        draft = RoleMenuDraft()
    text = words.casefold()
    if title is not None:
        draft.title = title
    style = role_style_edit(words) if title is None else None
    if style:
        if not previous:
            raise DraftOptionError("Open your role menu draft first.")
        draft.style = style
        return draft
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
        label = ROLE_TEXT_EDIT.fullmatch(words) if title is None else None
        if label:
            if label[1].casefold() in {"title", "titel"}:
                raise DraftOptionError("Give one title in double quotes.")
            if len(label[2]) > 2000:
                raise ValueError("Shorten the text.")
            draft.description = label[2]
            return draft
    # Keep role labels out of the option grammar. A role called Show Counts
    # must not turn on the roster. Validate names against the original words.
    request = text
    existing = {role.name.casefold() for role in draft.roles}
    labels = {n.casefold() for n in names if isinstance(n, str) and n}
    negation = r"\b(?:not|never|niet|geen|nooit|don't|don’t|no|zonder|without)\b"
    ordered = sorted(existing | labels, key=lambda n: (-len(n), n))
    if ordered:
        pattern = r"(?<!\w)(?:" + "|".join(map(re.escape, ordered)) + r")(?!\w)"
        last = None
        masked = set()
        for match in re.finditer(pattern, request):
            name = match[0]
            before = request[: match.start()]
            direct = re.search(
                r"\b(?:roles?|rol(?:len)?|for|voor|add|voeg):?\s+$", before
            )
            after = request[match.end() :]
            implicit = re.search(r"menu (?:with|met)\s+$", before) and not re.search(
                rf"(?<!\w){re.escape(name)}(?!\w)", after
            )
            continued = last is not None and re.fullmatch(
                r"\s*(?:,|and|en|&|,\s*(?:and|en))\s*",
                request[last : match.start()],
            )
            if re.search(negation, name) and not (
                (direct or continued) and not re.search(negation + "$", name)
            ):
                continue
            if direct or implicit or (continued and name not in masked):
                last = match.end()
                masked.add(name)
                text = text[: match.start()] + " " * len(name) + text[last:]
    # A standalone "do not publish" is already guaranteed by this editor.
    # Other negation can precede or follow its option, especially in Dutch.
    instructions = re.sub(
        r"\b(?:(?:do not|don't|don’t|never) (?:post|publish)(?: it)?(?: yet)?"
        r"|(?:nog )?niet (?:publiceren|plaatsen))(?=\s*(?:[.!?,;]|$))",
        "",
        text,
    )
    if re.search(negation, instructions):
        raise DraftOptionError("State the options you want, or use the editor.")
    buttons = re.search(r"\b(buttons?|knoppen)\b", text)
    dropdown = re.search(r"\bdropdown\b", text)
    if buttons and dropdown:
        raise DraftOptionError("Choose either buttons or a dropdown.")
    if buttons:
        draft.style = "button"
    elif dropdown:
        draft.style = "dropdown"
    one = re.search(
        r"\b(?:(?:pick|choose|select|kies) (?:only )?(?:one|één|1)|"
        r"(?:één|een|1) (?:rol )?kiezen|exclusive|exclusief)\b",
        text,
    )
    many = re.search(r"\b(several|multiple|(?<!how )many|meerdere|pick any)\b", text)
    if one and many:
        raise DraftOptionError("Choose one selection rule.")
    if one:
        draft.set_rule("one")
    elif many:
        draft.set_rule("any")
    limits = _limits(text)
    if limits:
        if len(limits) != 1 or re.search(r"\bpick any\b", text):
            raise DraftOptionError("Choose one selection rule.")
        limit = limits.pop()
        if (one and limit != 1) or (many and limit == 1):
            raise DraftOptionError("Choose one selection rule.")
        draft.set_rule("one" if limit == 1 else str(limit))
    enable = re.search(
        r"\b(?:(?:show|display|toon) (?:the |de )?(?:live )?(?:counts?|aantallen|tellers)"
        r"|laat (?:de )?(?:live )?(?:aantallen|tellers) zien"
        rf"|{_PLAYER_COUNTS})\b",
        text,
    )
    disable = re.search(
        r"\b(?:hide|verberg) (?:the |de )?(?:live )?(?:counts?|aantallen|tellers)\b",
        text,
    )
    if enable and disable:
        raise DraftOptionError("Say “show counts” or “hide counts”.")
    if enable or disable:
        draft.show_counts = bool(enable)
    existing_only = re.search(r"\b(?:existing roles?|bestaande rol(?:len)?)\b", request)
    if existing_only and (draft.new_roles or (not names and not draft.roles)):
        raise DraftOptionError("Choose exact, unique names for existing roles.")
    for name in names:
        # A model may repeat the whole list on a style-only follow-up. Keep the
        # original identities and colours. Never adopt a new role from memory.
        if isinstance(name, str) and name.casefold() in existing:
            continue
        if (
            not isinstance(name, str)
            or not re.fullmatch(r"[\w][\w +.'-]{0,99}", name)
            or not re.search(rf"(?<!\w){re.escape(name.casefold())}(?!\w)", request)
        ):
            raise ValueError("Check the role names and list each one in your request.")
        mine = publishing.adopt(message.guild, DraftRole(name))
        if mine.is_new and existing_only:
            raise DraftOptionError("Choose exact, unique names for existing roles.")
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
    if re.search(r"\b(emoji|react|reactions?|reactie)\b", words, re.I):
        await reply.edit(
            content="For emoji, use **Apps → Add reaction role** on the target message. I can’t bind reactions from chat."
        )
        return
    key = (guild.id, message.channel.id, message.author.id)
    data = wanted["value"]
    revising = (
        data.get("revise")
        or role_style_edit(words)
        or re.search(
            r"\b(?:change|edit|update|switch|verander|wijzig)\b.*\b(?:draft|concept)\b",
            words,
            re.I,
        )
    )
    old = role_drafts.get(key) if revising else None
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
        options, title = _options(message.content)
        draft = _prepare(
            message, data["roles"], old.draft if old else None, options, title
        )
    except DraftOptionError as exc:
        await reply.edit(content=f"Nothing changed. {exc}")
        return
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
        _destination(message, options)
        if not old or "#" in options or re.search(r"\b(here|hier)\b", options, re.I)
        else old.channel
    )
    if old:
        if ROLE_TEXT_EDIT.fullmatch(options):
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
    if old and old._suggestions:
        view._suggestions = old._suggestions.intersection(
            role.choice_token for role in draft.roles
        )
        view._draw()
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
    if draft.show_counts:
        note += " Members can open the roster unless all 25 buttons are in use."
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
    role_drafts[key] = view
    if old:
        old.stop()
        changed = [
            label
            for field, label in (
                ("title", "title"),
                ("description", "description"),
                ("roles", "roles"),
                ("style", "buttons" if draft.style == "button" else "dropdown"),
                ("rule", draft.rule_words),
                ("show_counts", "counts on" if draft.show_counts else "counts off"),
            )
            if getattr(old.draft, field) != getattr(draft, field)
        ]
        if old.channel != channel:
            changed.append("channel")
        await reply.edit(
            content=(
                f"Changed in [your draft]({view.message.jump_url}): "
                f"{', '.join(changed)}. Nothing was published."
            )
        )
