"""Resolve explicit visual references after chat policy, before the one picture reader."""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass, replace
from typing import Any

import discord

from core.runtime import guild_resources
from services import ai_conversation_service as memory
from services import ai_memory_service, ai_pictures
from utils import picture_requests

_LIFETIME = 300
_AVATAR = re.compile(
    r"\b(?:avatars?|pfps?|profile (?:pictures?|pics?)|profielfoto['’]?s?)\b", re.I
)
_OWN = re.compile(
    r"\b(?:my|mijn)\s+(?:(?:global|server|globale)\s+)?(?:avatar|pfp|profile pic(?:ture)?|profielfoto)\b",
    re.I,
)
_MENTION = re.compile(r"<@!?(\d{1,20})>")
_ALLOW = re.compile(
    r"(?:allow <@!?(\d{1,20})> to send my avatar to ai once|laat <@!?(\d{1,20})> mijn avatar een keer naar ai sturen)[.!]?",
    re.I,
)
_CAPABILITY = re.compile(
    r"(?:(?:can you|are you able to) (?:see|view|read|open|analyse|analyze)|"
    r"(?:kan|kun) je)\s+(?:my |mijn |discord )?(?:images?|pictures?|attachments?|gifs?|"
    r"avatars?|pfps?|profile pictures?|afbeeldingen|foto['’]s|plaatjes|bijlagen|profielfoto)"
    r"(?: zien| lezen| bekijken)?[?!.]*",
    re.I,
)
_FOLLOW = re.compile(
    r"\b(?:colou?rs?|shapes?|background|foreground|wearing|holding|pictured|"
    r"on the (?:left|right)|how many (?:are|do you see)|zoom in|more detail|look again|"
    r"previous (?:image|picture)|in (?:it|the (?:image|picture))|what (?:does it|is that) say|"
    r"kleuren?|kleur|achtergrond|hoeveel zie|meer detail|kijk nog|vorige (?:foto|plaatje|afbeelding))\b",
    re.I,
)
_MISSING = re.compile(
    r"\b(?:previous|earlier|last|original|vorige|eerdere|originele)\s+(?:image|picture|photo|foto|afbeelding|plaatje)\b",
    re.I,
)
_NL = re.compile(
    r"\b(?:kan|kun|zie|wat|welke|mijn|jij|teken|maak|kleur|plaatje|afbeelding|profielfoto|bijlagen|laat)\b",
    re.I,
)
_SIMPLE = re.compile(
    r"(?:what (?:is this|do you see(?: in this picture)?)|describe (?:this|it)|wat (?:is dit|zie je)|beschrijf dit)[?!.]*",
    re.I,
)
_DISABLED = "Image analysis is switched off in this server."
_RESTORE = "I don’t have that picture here. Reply directly to the original upload or send it again."
_OPT_IN = (
    "I need the avatar owner’s permission. They can mention me here and say "
    "‘Allow @requester to send my avatar to AI once’ using your actual mention. "
    "That allows one request here for five minutes. The answer is public in this channel."
)


@dataclass(frozen=True)
class VisualTurn:
    pictures: ai_pictures.Pictures = ai_pictures.NOTHING
    answer: str = ""
    grant: memory.AvatarGrant | None = None
    reference: memory.VisualReference | None = None


def _recent(message: Any) -> list[memory.ConversationTurn]:
    return memory.recent_turns(
        message.guild.id, message.channel.id, window_minutes=5, min_floor=1, limit=40
    )


def _thread_access(message: Any, member: Any) -> bool:
    """Parent permissions alone cannot prove private thread access at dispatch."""
    thread = message.channel
    if not isinstance(thread, discord.Thread) or not thread.is_private():
        return True
    if member is None:
        return False
    # Thread.members can be incomplete. Missing proof must not release pixels.
    return any(item.id == member.id for item in thread.members) or (
        thread.permissions_for(member).manage_threads is True
    )


def _can_read(message: Any, member: Any) -> bool:
    if member is None:
        return False
    permissions = message.channel.permissions_for(member)
    return (
        permissions.view_channel is True
        and permissions.read_message_history is True
        and _thread_access(message, member)
    )


async def _fresh(message: Any, source_id: int, owner: int) -> Any | None:
    """Never use historical URLs or cached message contents to recover pixels."""
    try:
        if not ai_memory_service.can_read_history(message):
            return None
        with memory.watch_history(
            message.guild.id, message.channel.id, source_id=source_id
        ) as current:
            source = await asyncio.wait_for(message.channel.fetch_message(source_id), 3)
            if not current():
                return None
        if (
            ai_memory_service.can_read_history(message)
            and source.id == source_id
            and source.channel.id == message.channel.id
            and source.guild.id == message.guild.id
            and source.author.id == owner
            and source.edited_at is None
        ):
            return source
    except Exception:  # noqa: BLE001 - unavailable, removed or access lost
        return None
    return None


async def _avatars(
    message: Any,
    text: str,
    bot_id: int | None,
    grants: list[memory.AvatarGrant],
    request_current: Callable[[], bool],
) -> tuple[tuple[int, str], ...]:
    """Never resolve by guessed name, implicit reply mention, or a model tool."""
    owners = [int(i) for i in _MENTION.findall(text) if int(i) != bot_id]
    actor = message.author.id
    if _OWN.search(text):
        owners.insert(0, actor)
    owners = list(dict.fromkeys(owners))
    if not 1 <= len(owners) <= ai_pictures.MAX_PICTURES:
        return ()
    avatars: list[tuple[int, str]] = []
    for owner in owners:
        member = (
            message.author
            if owner == actor
            else guild_resources.resolve_member(message.guild, owner)
        )
        if (
            not member
            or member.bot
            or getattr(member.guild, "id", None) != message.guild.id
        ):
            return ()
        if owner != actor:
            if not _can_read(message, member) or owner not in {
                m.id for m in message.mentions
            }:
                return ()
            turn = next(
                (
                    t
                    for t in reversed(_recent(message))
                    if t.user_id == owner
                    and t.avatar_grant
                    and t.avatar_grant.requester == actor
                ),
                None,
            )
            if (
                not turn
                or not turn.avatar_grant
                or turn.avatar_grant.used
                or time.time() - turn.ts > _LIFETIME
            ):
                return ()
            grant = turn.avatar_grant
            if await _fresh(message, grant.message_id, owner) is None:
                return ()
            grants.append(grant)
        asset = (
            (member.avatar or member.default_avatar)
            if owner == actor and re.search(r"\b(?:global|globale)\b", text, re.I)
            else member.display_avatar
        )
        avatars.append((owner, str(asset.with_size(512).url)))
    # A withdrawn request must not consume another member's grant.
    if not request_current():
        return ()
    # No await between validating and consuming a one-use permission.
    current = _recent(message)
    for owner in owners:
        if owner != actor and not _can_read(
            message, guild_resources.resolve_member(message.guild, owner)
        ):
            return ()
    for grant in grants:
        if grant.used or not any(
            t.avatar_grant is grant and time.time() - t.ts <= _LIFETIME for t in current
        ):
            return ()
    for grant in grants:
        grant.used = True
    return tuple(avatars)


def _previous(
    message: Any, bot_id: int | None, text: str
) -> memory.VisualReference | None:
    if re.search(
        r"\b(?:why|couldn.t|can.t|unable|waarom|niet|without|don.t|never)\b", text, re.I
    ):
        return None
    if not (
        _FOLLOW.search(text)
        or _MISSING.search(text)
        or picture_requests.requests_redraw(text)
    ):
        return None
    target = getattr(getattr(message, "reference", None), "message_id", None)
    if isinstance(target, int):
        resolved = ai_pictures.replied_to(message)
        if not resolved or resolved.author.id != bot_id:
            return None
    elif _MISSING.search(text) and re.search(
        r"\b(?:original|earlier|originele|eerdere)\b", text, re.I
    ):
        # The latest answer cannot identify an older version. Require a
        # direct reply instead of spending an allowance on a guess.
        return None
    elif not re.search(
        r"\b(?:it|this|that|these|the picture|the image|the background|zoom in|look again|dit|dat|deze|het plaatje|de achtergrond)\b",
        text,
        re.I,
    ) and not (_MISSING.search(text) or picture_requests.requests_recreation(text)):
        return None
    for turn in reversed(_recent(message)):
        if turn.role != "assistant":
            continue
        ref = turn.visual
        if isinstance(target, int) and (ref is None or ref.answer_id != target):
            continue
        # An implicit follow-up must concern the last answer, by this same actor.
        if (
            turn.user_id != message.author.id
            or ref is None
            or time.time() >= ref.expires
        ):
            return None
        return ref
    return None


def _failure(reason: str, dutch: bool) -> str:
    en, nl = {
        "member_limit": (
            "You’ve reached today’s picture analysis limit.",
            "Je hebt je daglimiet voor afbeeldingen bereikt.",
        ),
        "server_limit": (
            "This server reached today’s picture analysis limit.",
            "Deze server heeft de daglimiet voor afbeeldingen bereikt.",
        ),
        "disabled": (_DISABLED, "Afbeeldingen bekijken staat uit op deze server."),
        "dimensions": (
            "The image has too many pixels. Try a smaller crop.",
            "Te veel pixels. Probeer een kleinere uitsnede.",
        ),
        "too_large": (
            "The file is larger than 8 MiB. Try a smaller upload.",
            "Het bestand is groter dan 8 MiB. Stuur een kleinere versie.",
        ),
        "timeout": (
            "The download timed out. Please try uploading again.",
            "Het downloaden duurde te lang. Upload het bestand opnieuw.",
        ),
        "preview_missing": (
            "Discord didn’t supply a usable preview. Upload the image directly.",
            "Discord gaf geen bruikbaar voorbeeld. Upload de afbeelding zelf.",
        ),
        "unsupported": (
            "Please upload a PNG, JPEG, GIF or WebP.",
            "Upload een PNG, JPEG, GIF of WebP.",
        ),
        "cdn_rejected": (
            "Discord refused the download. Please upload the picture directly.",
            "Discord weigerde de download. Upload de afbeelding zelf.",
        ),
        "invalid": (
            "I couldn’t decode that file. Try exporting it as PNG or JPEG.",
            "Ik kon dit bestand niet lezen. Probeer PNG of JPEG.",
        ),
    }.get(
        reason,
        (
            "I couldn’t open this picture. Please upload it again.",
            "Ik kon deze afbeelding niet openen. Upload hem opnieuw.",
        ),
    )
    return nl if dutch else en


async def prepare(
    message: Any,
    text: str,
    *,
    allowed: bool,
    bot_id: int | None,
    addressed: bool,
    correlation_id: str,
    watches: ExitStack,
    bot: Any,
    request_current: Callable[[], bool] | None = None,
) -> VisualTurn:
    """Resolve sources without trusting a prompt, history text or a remote URL."""
    # The stage starts this watch before policy resolution. Direct callers
    # also need it before any fetch of an earlier upload or consent.
    if request_current is None:
        request_current = watches.enter_context(
            memory.watch_history(
                message.guild.id, message.channel.id, source_id=message.id
            )
        )
    nl = bool(_NL.search(text))
    direct = ai_pictures.direct_in(message)
    avatar = bool(_AVATAR.search(text))
    disabled = _failure("disabled", nl)
    if not direct and _CAPABILITY.fullmatch(text):
        if not allowed:
            return VisualTurn(answer=disabled)
        if avatar:
            return VisualTurn(
                answer="Vraag me je eigen profielfoto te beschrijven. Voor een ander heb ik toestemming nodig."
                if nl
                else "Ask me to describe your own avatar. For another member I need their one-time permission."
            )
        return VisualTurn(
            answer="Ja, ik kan hier PNG, JPEG, WebP en GIF bekijken. Van GIF’s zie ik enkele beelden. Upload de afbeelding of reageer er direct op."
            if nl
            else "Yes, I can analyse PNG, JPEG, WebP and GIF uploads here. I see sampled frames or a GIF preview. Upload a picture or reply directly to it."
        )
    consent = _ALLOW.fullmatch(text)
    if consent:
        requester = int(consent[1] or consent[2])
        if not allowed:
            return VisualTurn(answer=disabled)
        if (
            not addressed
            or getattr(message, "webhook_id", None) is not None
            or message.author.bot
            or requester in (message.author.id, bot_id)
            or not any(m.id == requester and not m.bot for m in message.mentions)
            or message.edited_at is not None
        ):
            return VisualTurn(answer=_OPT_IN)
        return VisualTurn(
            answer="That member can send your avatar to AI once here in the next five minutes. Delete your permission message before use to cancel.",
            grant=memory.AvatarGrant(requester, message.id),
        )

    avatars: tuple[tuple[int, str], ...] = ()
    grants: list[memory.AvatarGrant] = []
    source, ref = message, None
    if direct:
        if message.edited_at is None:
            ref = memory.VisualReference(message.id, 0, time.time() + _LIFETIME)
    elif getattr(message, "attachments", None) and isinstance(
        message.attachments, (list, tuple)
    ):
        pass  # A new non-image upload also replaces the old subject.
    elif avatar and re.search(
        r"^(?:(?:can you|could you|please|would you|kun je|kan je|wil je|graag)\s+)*"
        r"(?:what (?:does|is|do you see in|is in|colou?r is)|describe|compare|draw|paint|illustrate|turn|(?:generate|create|make) (?:my|a|an|something)|analyse|analyze|review|rate|wat (?:is|zie|staat|toont)|beschrijf|vergelijk|teken|maak|bekijk|mijn profielfoto beschrijven)\b",
        text,
        re.I,
    ):
        if not allowed:
            return VisualTurn(answer=disabled)
        if not addressed or re.search(
            r"\b(?:never|not|don['’]?t|niet|geen|how|hoe|command|change my|settings|if i|if you|why|without|would happen|meaning of|password)\b",
            text,
            re.I,
        ):
            return VisualTurn(
                answer="Ask me directly to describe your own avatar or mention a consenting member."
            )
        avatars = await _avatars(message, text, bot_id, grants, request_current)
        if not avatars:
            return VisualTurn(
                answer=_OPT_IN
                if _MENTION.search(text)
                else "Whose avatar? Say ‘my avatar’ or mention a member who has opted in."
            )
        source = None
    elif avatar:
        # Capability, configuration and hypothetical questions never select pixels.
        return VisualTurn(
            pictures=ai_pictures.Pictures(
                note="No avatar was requested unambiguously. Ask for clarification before drawing.",
                outcomes=(
                    ai_pictures.PictureOutcome(1, "avatar", "unresolved", "resolve"),
                ),
            )
        )
    elif ai_pictures.any_in(message):
        # A reply is explicit. Never follow a cross-post or a stale cached attachment.
        target = ai_pictures.replied_to(message)
        if not allowed:
            return VisualTurn(answer=disabled)
        if (
            not target
            or getattr(getattr(target, "guild", None), "id", None) != message.guild.id
            or target.channel.id != message.channel.id
        ):
            return VisualTurn(answer=_RESTORE)
        source = await _fresh(message, target.id, target.author.id)
        if not source or not ai_pictures.direct_in(source):
            return VisualTurn(answer=_RESTORE)
        if source.author.id == message.author.id:
            ref = memory.VisualReference(source.id, 0, time.time() + _LIFETIME)
    elif addressed and (prior := _previous(message, bot_id, text)):
        if not allowed:
            return VisualTurn(answer=disabled)
        source = await _fresh(message, prior.source_id, message.author.id)
        if (
            not source
            or not ai_pictures.direct_in(source)
            or time.time() >= prior.expires
            or not any(t.visual is prior for t in _recent(message))
        ):
            return VisualTurn(answer=_RESTORE)
        ref = prior
    elif (
        _MISSING.search(text)
        or picture_requests.requests_recreation(text)
        or picture_requests.requests_redraw(text)
        and re.search(
            r"\b(?:this|that|it|dit|dat|deze|the background|de achtergrond|something similar|a variation)\b",
            text,
            re.I,
        )
    ):
        return VisualTurn(answer=_RESTORE if allowed else disabled)

    # Keep the original and the request under observation through typing,
    # lookup, retries and tool continuations. ExitStack releases on cancellation.
    if not request_current():
        return VisualTurn(answer=_RESTORE)
    ids = {getattr(source, "id", message.id), *(g.message_id for g in grants)}
    ids.discard(message.id)
    valid = [
        watches.enter_context(
            memory.watch_history(message.guild.id, message.channel.id, source_id=mid)
        )
        for mid in ids
    ]
    valid.append(request_current)
    pictures = await ai_pictures.look(
        source,
        allowed=allowed,
        guild_id=message.guild.id,
        user_id=message.author.id,
        include_reply=False,
        avatar_urls=tuple(url for _, url in avatars),
        correlation_id=correlation_id,
    )
    if pictures.images and any(
        owner != message.author.id
        and (
            not ai_memory_service.can_read_history(message)
            or not _can_read(
                message, guild_resources.resolve_member(message.guild, owner)
            )
        )
        for owner, _ in avatars
    ):
        return VisualTurn(answer=_OPT_IN)
    if pictures.images and (
        not all(check() for check in valid)
        or (
            source is not None
            and source is not message
            and not ai_memory_service.can_read_history(message)
        )
    ):
        return VisualTurn(answer=_RESTORE)
    if (
        pictures.failures
        and not pictures.images
        and (
            _SIMPLE.fullmatch(text) or avatars or picture_requests.requests_redraw(text)
        )
    ):
        return VisualTurn(answer=_failure(pictures.failures[0].reason, nl))
    if avatars:
        pictures = replace(
            pictures,
            note="These are explicitly requested Discord avatars, self first if included, then mentions in order. "
            + pictures.note,
        )
    if pictures.images:
        others = [owner for owner, _ in avatars if owner != message.author.id]
        # An own upload does not need history unless the original request could
        # include channel history. Never drop that requirement on a later hop.
        history = (
            bool(others)
            or (source is not None and source is not message)
            or ai_memory_service.can_read_history(message)
        )

        def current_source() -> bool:
            if (
                not all(check() for check in valid)
                or bot.get_guild(message.guild.id) is not message.guild
                or bot.get_channel(message.channel.id) is not message.channel
                or not ai_memory_service.can_read_channel(message, history=history)
                or not _thread_access(
                    message,
                    guild_resources.resolve_member(message.guild, message.author.id),
                )
                or any(
                    not _can_read(
                        message, guild_resources.resolve_member(message.guild, owner)
                    )
                    for owner in others
                )
            ):
                return False
            return all(
                any(
                    turn.avatar_grant is grant and time.time() - turn.ts <= _LIFETIME
                    for turn in _recent(message)
                )
                for grant in grants
            )

        pictures = replace(pictures, source_current=current_source)
    return VisualTurn(pictures=pictures, reference=ref if pictures.images else None)


def status(pictures: ai_pictures.Pictures, allowed: bool) -> str:
    """Fresh, trusted facts for this request, separate from the member's words."""
    if not allowed:
        return _DISABLED
    if pictures.images:
        return "Image analysis is on. Use only the labelled images provided now."
    return (
        "Image analysis is on here, but there are no pixels in this request. "
        "Never claim to see a picture now. If needed, ask for a direct upload or reply. "
        "An upload is not a link. Avatar analysis requires an explicit request and permission."
    )


def drawing_notice(text: str) -> str:
    """The generator gets words, never the source image."""
    if _NL.search(text):
        return "🎨 Ik maak een nieuwe afbeelding op basis van wat ik zie. Details kunnen verschillen."
    return "🎨 I’m making a new picture from a description of what I see. Details may differ."


def provider_notice(text: str, reason: str | None) -> str:
    """An unavailable model is different from an unreadable upload."""
    nl = bool(_NL.search(text))
    if reason == "vision:source_changed":
        return (
            "De afbeelding of toegang is gewijzigd. Vraag het opnieuw met de juiste toestemming."
            if nl
            else "The picture or access changed. Please ask again with current permission."
        )
    if reason == "vision:disabled":
        return _failure("disabled", nl)
    if reason == "vision:policy_unavailable":
        return (
            "Ik kon de toestemming niet controleren."
            if nl
            else "I couldn't verify permission to analyse this image."
        )
    return (
        "Het analyseren is niet gelukt. Probeer het later nog eens."
        if nl
        else "I couldn't finish analysing that picture. Please try again later."
    )
