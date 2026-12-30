"""Private control API — the bot side of the developer-dashboard control panel.

The decoupled dashboard (``dashboard/``) cannot import the bot, so to let it
*read and drive* the bot's existing audited seams it talks to the bot over HTTP.
This module adds a small ``/control/*`` surface to the **existing** health server
(``healthserver.py``) — same aiohttp app, same private port — so no second server
is introduced.

Design (Q-0156 / Q-0159 — the live-editor foundation):

* **Dormant by default.** The routes are registered **only** when the
  ``CONTROL_API_TOKEN`` environment variable is set. A bot with no such variable
  (every current deploy) gets *zero* behaviour change — the surface does not
  exist. This makes merging it to production safe; it activates only when the
  token is deliberately configured on Railway.
* **Shared-secret auth.** Every ``/control/*`` request must present
  ``Authorization: Bearer <CONTROL_API_TOKEN>`` (constant-time compared). The
  health server already binds the **private** network only (a ``worker`` has no
  public domain), so the token is defence-in-depth, not the sole gate.
* **The bot is the authority (identity → authority bridge).** The dashboard
  asserts *"user X, guild Y"* (from its Discord OAuth session); the bot resolves
  the **live member** for every request and the **existing audited seam** enforces
  what that member may do — the same capability/permission gate every in-Discord
  surface uses. The browser's claim is never trusted on its own; the token only
  proves *the dashboard* is calling, never *who* the acting user is.

Endpoints:

* ``GET  /control/ping``                 — auth smoke.
* ``GET  /control/authority``            — the identity→authority bridge (read).
* ``GET  /control/manifest``             — the typed command + panel manifests (token-only).
* ``POST /control/settings``             — front ``settings_mutation`` (capability-gated).
* ``POST /control/channel``              — front ``channel_slots`` (capability-gated).
* ``POST /control/help/overlay``         — front ``help_overlay_mutation.set_overlay_fields``.
* ``POST /control/help/home``            — front ``help_overlay_mutation.set_home_message``.
* ``POST /control/help/reset``           — front ``help_overlay_mutation.reset_guild_overlay``.
* ``GET  /control/routing/places``       — every channel with its choices, and the ready-made types.
* ``POST /control/routing/place``        — front ``command_routing.set_place`` (admin-gated here).
* ``GET  /control/filters``              — the automatic filters: the server, every channel, the words.
* ``GET /control/servers``               — where the bot's owner helps without being an administrator.
* ``POST /control/filters/place``        — front ``message_filters.choose`` (admin-gated here).
* ``POST /control/filters/words``        — front ``prohibited_words_service`` (admin-gated here).
* ``POST /control/filters/list``         — front ``word_lists`` (admin-gated here).
* ``POST /control/ai/place``             — front ``ai_policy_mutation.set_channel_policy`` / ``set_category_policy``.
* ``POST /control/routing``              — front ``command_routing.set_policy`` (admin-gated here,
  since that seam does not self-authorize — its in-bot caller does).

Every mutation flows through the **existing** audited service seam (validate → DB
write → cache invalidate → audit emit); this module never writes the bot's tables
directly (the CLAUDE.md "no mutation path bypasses the audited seam" rule). Live
alias editing has no audited DB seam yet (only the committed ``utils/synonyms.py``
map), so it is intentionally absent until that overlay lands.
"""

from __future__ import annotations

import asyncio
import base64
import hmac
import json
import logging
import os
import time
from types import SimpleNamespace
from typing import Any

from aiohttp import web

logger = logging.getLogger("bot.control_api")


# ---------------------------------------------------------------------------
# Write rate limiting (defense-in-depth — the dashboard already rate-limits)
#
# The control API is private-network + token-gated and the dashboard is its only
# caller, but the dashboard is a public live surface, so a per-(guild, user) cap
# on writes bounds an abusive/compromised client. Coarse, in-process, best-effort
# — never the authority gate (the audited seam stays that). Reads are unlimited.
# ---------------------------------------------------------------------------

_WRITE_LIMIT_MAX = 60
#: How long a saved change may wait for the line in the server's log.
_LOG_SECONDS = 4.0
_WRITE_LIMIT_WINDOW = 60.0


class _SlidingWindow:
    """Allow at most ``max_events`` per ``window`` seconds for each key."""

    def __init__(self, max_events: int, window: float) -> None:
        self.max_events = max_events
        self.window = window
        self._hits: dict[str, list[float]] = {}

    def allow(self, key: str, *, now: float | None = None) -> bool:
        moment = time.monotonic() if now is None else now
        cutoff = moment - self.window
        hits = [t for t in self._hits.get(key, ()) if t > cutoff]
        if len(hits) >= self.max_events:
            self._hits[key] = hits
            return False
        hits.append(moment)
        self._hits[key] = hits
        return True

    def reset(self) -> None:
        self._hits.clear()


_write_limiter = _SlidingWindow(_WRITE_LIMIT_MAX, _WRITE_LIMIT_WINDOW)


def _reset_rate_limiter_for_tests() -> None:
    """Clear the write-rate-limit state (test isolation)."""
    _write_limiter.reset()


# ---------------------------------------------------------------------------
# Token + auth
# ---------------------------------------------------------------------------


def control_token() -> str | None:
    """The shared control-API token, or ``None`` when the API is dormant."""
    token = os.environ.get("CONTROL_API_TOKEN", "").strip()
    return token or None


def _bearer(auth_header: str | None) -> str | None:
    """Extract the token from an ``Authorization: Bearer <token>`` header."""
    if not auth_header:
        return None
    prefix = "Bearer "
    if not auth_header.startswith(prefix):
        return None
    return auth_header[len(prefix) :].strip() or None


def is_authorized(auth_header: str | None, token: str | None) -> bool:
    """``True`` when ``auth_header`` carries the bearer ``token``.

    Constant-time comparison. A ``None``/empty configured ``token`` is never
    authorised (the API is dormant and the routes are not even registered).
    """
    if not token:
        return False
    presented = _bearer(auth_header)
    if presented is None:
        return False
    return hmac.compare_digest(presented, token)


# ---------------------------------------------------------------------------
# Response helpers
# ---------------------------------------------------------------------------


def _unauthorized() -> web.Response:
    return web.Response(
        text=json.dumps({"error": "unauthorized"}),
        status=401,
        content_type="application/json",
    )


def _json_response(payload: dict[str, Any], status: int = 200) -> web.Response:
    return web.Response(
        text=json.dumps(payload),
        status=status,
        content_type="application/json",
    )


# ---------------------------------------------------------------------------
# Identity → authority bridge (read)
# ---------------------------------------------------------------------------


def resolve_authority(bot: Any, guild_id: int, user_id: int) -> dict[str, Any]:
    """Resolve what ``user_id`` may do in ``guild_id`` — the authority bridge.

    Reads the live member from the bot's guild cache and reports the same
    **visibility tier** (`utils.visibility_rules`) every in-Discord surface uses,
    plus convenience flags. Read-only and side-effect-free. ``tier`` is ``None``
    when the bot is not in the guild or the user is not a member there (so the
    dashboard shows no controls for a guild the user cannot act in).
    """
    from core.runtime.guild_resources import resolve_member
    from utils.visibility_rules import get_member_visibility_tier

    guild = bot.get_guild(guild_id)
    if guild is None:
        return {
            "guild_id": guild_id,
            "user_id": user_id,
            "guild_found": False,
            "member_found": False,
            "tier": None,
        }
    member = resolve_member(guild, user_id)
    if member is None:
        return {
            "guild_id": guild_id,
            "user_id": user_id,
            "guild_found": True,
            "guild_name": guild.name,
            "member_found": False,
            "tier": None,
        }
    tier = get_member_visibility_tier(member, guild.owner_id)
    as_bot_owner = _as_bot_owner(member)
    return {
        "guild_id": guild_id,
        "user_id": user_id,
        "guild_found": True,
        "guild_name": guild.name,
        "member_found": True,
        "tier": "owner" if as_bot_owner else tier,
        "is_admin": _is_admin(member),
        "is_owner": member.id == guild.owner_id,
        "as_bot_owner": as_bot_owner,
    }


# ---------------------------------------------------------------------------
# Write-context resolution + seam-error mapping
# ---------------------------------------------------------------------------


class _ControlError(Exception):
    """A pre-seam failure (auth / parse / resolution) carrying an HTTP status."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


# Seam exception class-name → HTTP status and the words for the website. The
# exception's own text can name internals, so only the log gets it. Mapping by name keeps
# imports function-local (the services' cycle discipline) and is robust. A caller's
# mistake is 400, missing authority 403, an operator kill-switch 503.
_NOT_ALLOWED = "you are not allowed to change this here"
_NOT_A_SETTING = "this setting can not be changed here"
_SEAM_ERRORS: dict[str, tuple[int, str]] = {
    # settings_mutation
    "UnauthorizedSettingsMutationError": (403, _NOT_ALLOWED),
    "SettingsMutationDisabledError": (503, "changing settings is switched off"),
    "UnknownSubsystemError": (400, _NOT_A_SETTING),
    "UndeclaredSettingError": (400, _NOT_A_SETTING),
    "UnmigrateableSettingError": (400, _NOT_A_SETTING),
    "SettingsCoercionError": (400, "that value does not fit this setting"),
    "SettingsValidationError": (400, "that value is not allowed for this setting"),
    "InvalidActorTypeError": (400, _NOT_A_SETTING),
    # binding_mutation
    "UnauthorizedBindingMutationError": (403, _NOT_ALLOWED),
    "UndeclaredBindingError": (400, _NOT_A_SETTING),
    # help_overlay_mutation
    "UnauthorizedHelpOverlayMutationError": (403, _NOT_ALLOWED),
    "InvalidHelpOverlayValueError": (
        400,
        "that text is empty, too long or not allowed",
    ),
    # prohibited_words_service
    "WordTooBroadError": (
        400,
        "that would remove nearly every message. Type a word, with at least two "
        "letters before a *",
    ),
    # ai_policy_mutation
    "UnauthorizedAIPolicyMutationError": (403, _NOT_ALLOWED),
    "InvalidAIPolicyValueError": (400, "that is not a choice for the AI"),
}


async def _authed_write_context(
    request: web.Request,
) -> tuple[Any, Any, dict[str, Any]]:
    """Auth + parse + resolve the live member for a mutation request.

    Returns ``(guild, member, body)``. Raises :class:`_ControlError` with the
    right status when the token is wrong (401), the body is not a JSON object or
    is missing ``guild_id``/``user_id`` (400), the bot is not in the guild (404),
    or the user is not a live member there (403 — no authority to act).
    """
    if not is_authorized(request.headers.get("Authorization"), control_token()):
        raise _ControlError(401, "unauthorized")
    try:
        body = await request.json()
    except Exception as exc:  # noqa: BLE001 - any malformed body is a 400
        raise _ControlError(400, "request body must be a JSON object") from exc
    if not isinstance(body, dict):
        raise _ControlError(400, "request body must be a JSON object")
    try:
        guild_id = int(body["guild_id"])
        user_id = int(body["user_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise _ControlError(400, "guild_id and user_id are required integers") from exc

    from core.runtime.guild_resources import resolve_member

    bot = request.app["bot"]
    guild = bot.get_guild(guild_id)
    if guild is None:
        raise _ControlError(404, f"bot is not in guild {guild_id}")
    member = resolve_member(guild, user_id)
    if member is None:
        raise _ControlError(403, f"user {user_id} is not a member of guild {guild_id}")
    if not _write_limiter.allow(f"{guild.id}:{member.id}"):
        raise _ControlError(429, "rate limit exceeded — too many control-API writes")
    request["write"] = (guild, member, body)
    return guild, member, body


def _seam_error_or_500(exc: Exception, context: str) -> web.Response:
    """Map a known seam exception to its status and words, else log + 500."""
    kind = type(exc).__name__
    if kind in _SEAM_ERRORS:
        status, words = _SEAM_ERRORS[kind]
        logger.info("control_api: %s refused (%s)", context, kind, exc_info=True)
        return _json_response({"error": words, "kind": kind}, status=status)
    logger.exception("control_api: unexpected error in %s mutation", context)
    return _json_response({"error": "internal error"}, status=500)


def _is_admin(member: Any) -> bool:
    """True for an administrator, and for the bot's owner in any server they are in."""
    from core.runtime.permission_checks import member_has_admin_or_owner

    return member_has_admin_or_owner(member)


def _as_bot_owner(member: Any) -> bool:
    """Whether *member* may change this server only because they own the bot (Q-0212)."""
    from config import is_platform_owner

    perms = getattr(member, "guild_permissions", None)
    return is_platform_owner(member.id) and not getattr(perms, "administrator", False)


def _what_changed(path: str, body: dict[str, Any]) -> str:
    """One change of the website in a few plain words, for the staff of a server."""
    from utils.feature_cards import feature_name

    key = str(body.get("subsystem") or body.get("feature") or "")
    feature = feature_name(key) or key.replace("_", " ")
    if path in ("/control/settings", "/control/channel"):
        name = str(body.get("name") or "").replace("_", " ")
        value = str(body.get("value") or "nothing")
        if path == "/control/channel" and value.isdigit():
            value = f"<#{value}>"
        return f"{feature}: {name}, now {value[:200]}"
    if path == "/control/feature":
        return f"{feature}, now {'on' if body.get('enabled') else 'off'}"
    if path == "/control/history/undo":
        return f"something back to what it was: {body.get('about') or 'a setting'}"
    place = str(body.get("scope_id") or "")
    if place.isdigit() and body.get("scope_type") in ("channel", "category"):
        what = {
            "/control/filters/place": "which filters work",
            "/control/ai/place": "where the AI answers",
        }.get(path, "which features work")
        return f"{what} in <#{place}>"
    return {
        "/control/filters/words": "the list of blocked words",
        "/control/filters/list": "a list of words to filter",
        "/control/role-menus": "a menu where members pick their own roles",
        "/control/routing": "where commands work",
    }.get(path, "the Help menu" if "/help/" in path else "a setting")


def _told(path: str, handler: Any) -> Any:
    """*handler*, and a line in the server's log when the bot's owner changed something.

    The owner decided that what they do in somebody else's server is never silent
    (Q-0227). A log that fails or is not there does not undo a saved change.
    """

    async def run(request: web.Request) -> web.Response:
        from services import change_history

        where = change_history.source.set("website")
        try:
            response: web.Response = await handler(request)
        finally:
            change_history.source.reset(where)
        who = request.get("write")
        if response.status == 200 and who is not None and _as_bot_owner(who[1]):
            from services import server_logging

            guild, member, body = who
            try:
                await asyncio.wait_for(
                    server_logging.tell_staff_of_bot_owner(
                        guild,
                        member,
                        _what_changed(path, body),
                        # Switching the log off is a change too.
                        even_if_off="logging"
                        in (body.get("subsystem"), body.get("feature")),
                    ),
                    _LOG_SECONDS,
                )
            except Exception:  # noqa: BLE001 — the change itself is saved
                logger.warning("control_api: owner change not logged", exc_info=True)
        return response

    return run


async def _servers_handler(request: web.Request) -> web.Response:
    """``GET /control/servers?user_id=`` → the servers only the bot's owner may change.

    Where the owner is a member without being an administrator. For anybody else the list
    is empty: Discord told the website already which servers they administer.
    """
    from config import is_platform_owner
    from core.runtime.guild_resources import resolve_member

    if not is_authorized(request.headers.get("Authorization"), control_token()):
        return _unauthorized()
    try:
        user_id = int(request.query["user_id"])
    except (KeyError, ValueError):
        return _json_response({"error": "user_id is required"}, status=400)
    found = []
    if is_platform_owner(user_id):
        for guild in request.app["bot"].guilds:
            member = resolve_member(guild, user_id)
            if member is not None and _as_bot_owner(member):
                found.append({"id": str(guild.id), "name": guild.name})
    found.sort(key=lambda g: g["name"].lower())
    return _json_response({"ok": True, "servers": found})


# ---------------------------------------------------------------------------
# Read handlers
# ---------------------------------------------------------------------------


async def _ping_handler(request: web.Request) -> web.Response:
    """Auth smoke test — confirms the token without touching guild state."""
    if not is_authorized(request.headers.get("Authorization"), control_token()):
        return _unauthorized()
    return _json_response({"status": "ok", "service": "control_api"})


async def _authority_handler(request: web.Request) -> web.Response:
    """``GET /control/authority?guild_id=&user_id=`` → the authority bridge."""
    if not is_authorized(request.headers.get("Authorization"), control_token()):
        return _unauthorized()
    try:
        guild_id = int(request.query["guild_id"])
        user_id = int(request.query["user_id"])
    except (KeyError, ValueError):
        return _json_response(
            {"error": "guild_id and user_id are required integer query params"},
            status=400,
        )
    bot = request.app["bot"]
    return _json_response(resolve_authority(bot, guild_id, user_id))


# ---------------------------------------------------------------------------
# Mutation handlers — each fronts one existing audited seam
# ---------------------------------------------------------------------------


async def _settings_set_handler(request: web.Request) -> web.Response:
    """``POST /control/settings`` → ``SettingsMutationPipeline.set_value``.

    Body: ``{guild_id, user_id, subsystem, name, value}``. The pipeline coerces +
    validates ``value``, capability-gates the acting member, writes + audits, and
    invalidates the cache; its typed errors map to 400/403/503.
    """
    try:
        guild, member, body = await _authed_write_context(request)
    except _ControlError as err:
        return _json_response({"error": err.message}, status=err.status)

    subsystem = body.get("subsystem")
    name = body.get("name")
    if not isinstance(subsystem, str) or not isinstance(name, str):
        return _json_response(
            {"error": "subsystem and name are required strings"},
            status=400,
        )
    if "value" not in body:
        return _json_response({"error": "value is required"}, status=400)

    from services.settings_mutation import SettingsMutationPipeline, save_warning

    try:
        result = await SettingsMutationPipeline().set_value(
            guild,
            subsystem,
            name,
            body["value"],
            member,
        )
    except Exception as exc:  # noqa: BLE001 - mapped to a status by _seam_error_or_500
        return _seam_error_or_500(exc, "settings")

    return _json_response(
        {
            "ok": True,
            "mutation_id": result.mutation_id,
            "subsystem": result.subsystem,
            "name": result.name,
            "settings_key": result.settings_key,
            "projection_committed": getattr(result, "projection_committed", None),
            "event_emitted": getattr(result, "event_emitted", None),
            "warning": save_warning(result),
            "old_value": result.old_value,
            "new_value": result.new_value,
        },
    )


async def _channel_set_handler(request: web.Request) -> web.Response:
    """``POST /control/channel`` → ``channel_slots.choose``.

    Body: ``{guild_id, user_id, subsystem, name, value}``; ``value`` is a channel's id,
    or empty for none. The binding pipeline capability-gates the acting member.
    """
    from services import channel_slots

    try:
        guild, member, body = await _authed_write_context(request)
        feature, slot = body.get("subsystem"), body.get("name")
        if not isinstance(feature, str) or not isinstance(slot, str):
            raise _ControlError(400, "subsystem and name are required strings")
        chosen = str(body.get("value") or "")
        if chosen and not (chosen.isascii() and chosen.isdigit()):
            raise _ControlError(400, "choose a channel from the list")
    except _ControlError as err:
        return _json_response({"error": err.message}, status=err.status)

    try:
        await channel_slots.choose(
            guild,
            feature,
            slot,
            int(chosen) if chosen else None,
            member,
        )
    except channel_slots.ChannelSlotError as refused:
        return _json_response({"error": refused.words}, status=400)
    except Exception as exc:  # noqa: BLE001 - mapped to a status by _seam_error_or_500
        return _seam_error_or_500(exc, "channel")
    return _json_response({"ok": True})


async def _help_overlay_handler(request: web.Request) -> web.Response:
    """``POST /control/help/overlay`` → ``help_overlay_mutation.set_overlay_fields``.

    Body: ``{guild_id, user_id, entity_kind, entity_key, display_hidden?,
    display_name?, description?}``. An **omitted** override field is left
    untouched; a field present as ``null`` resets it to inherit; a value
    overrides. The seam admin-gates the acting member.
    """
    try:
        guild, member, body = await _authed_write_context(request)
    except _ControlError as err:
        return _json_response({"error": err.message}, status=err.status)

    entity_kind = body.get("entity_kind")
    entity_key = body.get("entity_key")
    if not isinstance(entity_kind, str) or not isinstance(entity_key, str):
        return _json_response(
            {"error": "entity_kind and entity_key are required strings"},
            status=400,
        )
    # Only forward fields the caller actually sent → omitted == UNSET (untouched).
    overrides = {
        field: body[field]
        for field in ("display_hidden", "display_name", "description")
        if field in body
    }

    from services.help_overlay_mutation import set_overlay_fields

    try:
        result = await set_overlay_fields(
            guild.id,
            entity_kind,
            entity_key,
            actor=member,
            **overrides,
        )
    except Exception as exc:  # noqa: BLE001 - mapped by _seam_error_or_500
        return _seam_error_or_500(exc, "help_overlay")

    return _json_response(
        {
            "ok": True,
            "mutation_id": result.mutation_id,
            "entity_kind": result.entity_kind,
            "entity_key": result.entity_key,
            "new": result.new,
        },
    )


async def _help_home_handler(request: web.Request) -> web.Response:
    """``POST /control/help/home`` → ``help_overlay_mutation.set_home_message``.

    Body: ``{guild_id, user_id, title?, body?, color?}`` (omitted == untouched,
    null == reset to default).
    """
    try:
        guild, member, body = await _authed_write_context(request)
    except _ControlError as err:
        return _json_response({"error": err.message}, status=err.status)

    fields = {
        field: body[field] for field in ("title", "body", "color") if field in body
    }

    from services.help_overlay_mutation import set_home_message

    try:
        result = await set_home_message(guild.id, actor=member, **fields)
    except Exception as exc:  # noqa: BLE001 - mapped by _seam_error_or_500
        return _seam_error_or_500(exc, "help_home")

    return _json_response(
        {"ok": True, "mutation_id": result.mutation_id, "new": result.new},
    )


async def _help_reset_handler(request: web.Request) -> web.Response:
    """``POST /control/help/reset`` → ``help_overlay_mutation.reset_guild_overlay``.

    Body: ``{guild_id, user_id}``. Deletes every overlay row for the guild.
    """
    try:
        guild, member, _body = await _authed_write_context(request)
    except _ControlError as err:
        return _json_response({"error": err.message}, status=err.status)

    from services.help_overlay_mutation import reset_guild_overlay

    try:
        result = await reset_guild_overlay(guild.id, actor=member)
    except Exception as exc:  # noqa: BLE001 - mapped by _seam_error_or_500
        return _seam_error_or_500(exc, "help_reset")

    return _json_response(
        {"ok": True, "mutation_id": result.mutation_id, "prev": result.prev},
    )


async def _routing_set_handler(request: web.Request) -> web.Response:
    """``POST /control/routing`` → ``command_routing.set_policy``.

    Body: ``{guild_id, user_id, cog_name, enabled, scope_type?, scope_id?}``
    (``scope_type`` defaults to ``guild``; ``scope_id`` required for
    ``category``/``channel``). ``set_policy`` does **not** self-authorize, so this
    handler enforces the administrator gate before calling it.
    """
    try:
        guild, member, body = await _authed_write_context(request)
    except _ControlError as err:
        return _json_response({"error": err.message}, status=err.status)

    if not _is_admin(member):
        return _json_response(
            {"error": "cog routing requires administrator"},
            status=403,
        )

    cog_name = body.get("cog_name")
    enabled = body.get("enabled")
    scope_type = body.get("scope_type", "guild")
    scope_id = body.get("scope_id")
    if not isinstance(cog_name, str) or not cog_name:
        return _json_response({"error": "cog_name is required"}, status=400)
    if not isinstance(enabled, bool):
        return _json_response({"error": "enabled must be a boolean"}, status=400)
    if scope_type not in ("guild", "category", "channel"):
        return _json_response(
            {"error": "scope_type must be guild, category, or channel"},
            status=400,
        )
    if scope_type == "guild":
        scope_id = None
    elif not isinstance(scope_id, int) or isinstance(scope_id, bool):
        return _json_response(
            {"error": "scope_id (int) is required for category/channel scope"},
            status=400,
        )

    from services.command_routing import is_protection, set_policy, stays_on

    if not enabled and (
        stays_on(cog_name) or (scope_type != "guild" and is_protection(cog_name))
    ):
        return _json_response(
            {"error": f"{cog_name} always stays on"},
            status=400,
        )

    try:
        result = await set_policy(
            guild_id=guild.id,
            scope_type=scope_type,
            scope_id=scope_id,
            cog_name=cog_name,
            enabled=enabled,
            actor_id=member.id,
        )
    except Exception as exc:  # noqa: BLE001 - unexpected routing failure → 500
        return _seam_error_or_500(exc, "routing")

    return _json_response(
        {
            "ok": True,
            "mutation_id": result.mutation_id,
            "cog_name": result.cog_name,
            "scope_type": result.scope_type,
            "scope_id": result.scope_id,
            "old_enabled": result.old_enabled,
            "new_enabled": result.new_enabled,
        },
    )


async def _feature_switch_handler(request: web.Request) -> web.Response:
    """``POST /control/feature`` → :func:`services.feature_switch.switch`.

    Body: ``{guild_id, user_id, feature, enabled}``. The one switch of a feature for
    the whole server, whichever of the bot's two places keeps it.
    """
    try:
        guild, member, body = await _authed_write_context(request)
    except _ControlError as err:
        return _json_response({"error": err.message}, status=err.status)
    if not _is_admin(member):
        return _json_response(
            {"error": "switching a feature requires administrator"},
            status=403,
        )
    from services import feature_switch
    from services.command_routing import stays_on
    from utils.feature_cards import feature_name
    from utils.subsystem_registry import SUBSYSTEMS

    feature, enabled = body.get("feature"), body.get("enabled")
    if not isinstance(feature, str) or feature not in SUBSYSTEMS:
        return _json_response({"error": "there is no such feature"}, status=400)
    if not isinstance(enabled, bool):
        return _json_response({"error": "enabled must be a boolean"}, status=400)
    if feature not in feature_switch.OWN_SWITCH and stays_on(feature):
        return _json_response(
            {"error": f"{feature_name(feature)} always stays on"},
            status=400,
        )
    try:
        warning = await feature_switch.switch(guild, member, feature, enabled)
        if warning:
            return _json_response({"ok": True, "feature": feature, "warning": warning})
    except feature_switch.NeedsAnotherFeatureError as needs:
        return _json_response(
            {
                "error": f"it needs {feature_name(needs.feature)}, and that is off. "
                "Switch that on first",
            },
            status=400,
        )
    except Exception as exc:  # noqa: BLE001 - mapped to a status by _seam_error_or_500
        return _seam_error_or_500(exc, "feature")
    return _json_response({"ok": True, "feature": feature, "enabled": enabled})


def _place_of_body(guild: Any, body: dict[str, Any]) -> tuple[str, int]:
    """The channel or category a request is about; it must be in this server."""
    scope_type = body.get("scope_type")
    try:
        scope_id = int(body.get("scope_id") or 0)
    except (TypeError, ValueError):
        scope_id = 0
    place = guild.get_channel(scope_id) if scope_id else None
    if scope_type not in ("category", "channel") or place is None:
        raise _ControlError(400, "that channel is no longer there")
    if (str(place.type) == "category") != (scope_type == "category"):
        raise _ControlError(400, "that is not the right kind of place")
    return scope_type, scope_id


async def _routing_place_handler(request: web.Request) -> web.Response:
    """``POST /control/routing/place`` → ``command_routing.set_place``.

    Body: ``{guild_id, user_id, scope_type, scope_id, choices}`` with ``choices`` as
    ``{feature: true | false | null}``; ``null`` removes the choice. Answers with
    ``before``, which is the body that puts it back.
    """
    from services import command_routing

    try:
        guild, member, body = await _authed_write_context(request)
        if not _is_admin(member):
            raise _ControlError(403, "choosing features requires administrator")
        scope_type, scope_id = _place_of_body(guild, body)
        choices = body.get("choices")
        if not isinstance(choices, dict) or not choices:
            raise _ControlError(400, "choices is required")
        can_choose = set(command_routing.place_features())
        rules = await command_routing.rules_or_empty(guild.id)
        here = rules.get((scope_type, scope_id), {})
        for key, on in choices.items():
            if on is not None and not isinstance(on, bool):
                raise _ControlError(400, "a choice is true, false or null")
            if command_routing.is_protection(key):
                # Only an "off" that was chosen in Discord can be taken away here:
                # an "on" may be what keeps moderation working in a staff channel.
                if on is not None or here.get(key) is not False:
                    raise _ControlError(400, f"{key} always stays on")
            elif key not in can_choose and on is not None:
                raise _ControlError(400, f"{key} can not be chosen per channel")
    except _ControlError as err:
        return _json_response({"error": err.message}, status=err.status)

    try:
        result = await command_routing.set_place(
            guild_id=guild.id,
            scope_type=scope_type,
            scope_id=scope_id,
            choices=choices,
            actor_id=member.id,
        )
    except Exception as exc:  # noqa: BLE001 - unexpected routing failure → 500
        return _seam_error_or_500(exc, "routing_place")
    return _json_response(
        {"ok": True, "mutation_id": result.mutation_id, "before": result.before},
    )


async def _filters_state(guild: Any) -> dict[str, Any]:
    """What the filters page shows: the filters, the channels, and the roles."""
    from core.runtime.command_access import AccessMode
    from core.runtime.guild_resources import resolve_channel
    from services import message_filters

    # Whether commands are allowed somewhere says nothing about a filter.
    everywhere = SimpleNamespace(mode=AccessMode.ALL_CHANNELS.value)
    places = _guild_places(guild, everywhere)
    for group in places:
        for channel in group["channels"]:
            found = resolve_channel(guild, channel_id=int(channel["id"]), kind="any")
            may = found.permissions_for(guild.me) if found is not None else None
            channel.pop("quiet")
            channel["removes"] = bool(may and may.view_channel and may.manage_messages)
    return {
        **await message_filters.server_state(guild),
        "places": places,
        "roles": _guild_choices(guild)["roles"],
    }


async def _filters_get_handler(request: web.Request) -> web.Response:
    """``GET /control/filters?guild_id=&user_id=`` → the filters page."""
    try:
        guild, member = await _authed_read_context(request)
        if not _is_admin(member):
            raise _ControlError(403, "reading the filters requires administrator")
    except _ControlError as err:
        return _json_response({"error": err.message}, status=err.status)
    try:
        return _json_response({"ok": True, **await _filters_state(guild)})
    except Exception as exc:  # noqa: BLE001
        return _seam_error_or_500(exc, "filters_read")


async def _filters_place_handler(request: web.Request) -> web.Response:
    """``POST /control/filters/place`` → ``message_filters.choose``.

    Body: ``{guild_id, user_id, scope_type, scope_id, choices}`` with ``choices`` as
    ``{filter: true | false | null}``, or ``values`` as ``{setting: value | null}`` for the
    place's own action and numbers, or both. ``before`` and ``before_values`` in the
    answer put it back.
    """
    from services import message_filters
    from services.filter_places import FilterValueError

    try:
        guild, member, body = await _authed_write_context(request)
        if not _is_admin(member):
            raise _ControlError(403, "choosing filters requires administrator")
        scope_type, scope_id = _place_of_body(guild, body)
        choices, values = body.get("choices") or {}, body.get("values") or {}
        if not isinstance(choices, dict) or not isinstance(values, dict):
            raise _ControlError(400, "choices and values are objects")
        if not choices and not values:
            raise _ControlError(400, "choices or values is required")
        known = {f.key for f in await message_filters.filters_named(guild.id, choices)}
        for key, on in choices.items():
            if key not in known:
                raise _ControlError(400, "there is no such filter")
            if on is not None and not isinstance(on, bool):
                raise _ControlError(400, "a choice is true, false or null")
    except _ControlError as err:
        return _json_response({"error": err.message}, status=err.status)
    place = {"scope_type": scope_type, "scope_id": scope_id}
    before: dict[str, bool | None] = {}
    before_values: dict[str, Any] = {}
    warning = ""
    try:
        if values:
            # First: a number that can not be is refused before anything is saved.
            before_values = await message_filters.set_values(
                guild, member, **place, values=values
            )
        if choices:
            before, warning = await message_filters.choose(
                guild, member, **place, choices=choices
            )
    except FilterValueError as wrong:
        return _json_response({"error": wrong.words}, status=400)
    except Exception as exc:  # noqa: BLE001 - mapped by _seam_error_or_500
        return _seam_error_or_500(exc, "filters_place")
    return _json_response(
        {
            "ok": True,
            "before": before,
            "before_values": before_values,
            "warning": warning,
        }
    )


async def _filters_words_handler(request: web.Request) -> web.Response:
    """``POST /control/filters/words`` → ``prohibited_words_service``.

    Body: ``{guild_id, user_id}`` with one of ``add``, ``remove`` or ``strict``.
    """
    from services import prohibited_words_service as words

    try:
        guild, member, body = await _authed_write_context(request)
        if not _is_admin(member):
            raise _ControlError(403, "changing the word list requires administrator")
        change = next((k for k in ("add", "remove", "strict") if k in body), None)
        value = body.get(change or "")
        if change == "strict":
            if not isinstance(value, bool):
                raise _ControlError(400, "strict must be a boolean")
        elif not isinstance(value, str) or not value.strip():
            raise _ControlError(400, "type a word first")
        elif len(value.strip()) > 100:
            raise _ControlError(400, "a word has at most 100 letters")
    except _ControlError as err:
        return _json_response({"error": err.message}, status=err.status)
    try:
        if change == "strict":
            await words.set_wordfilter_strict(guild.id, value, actor_id=member.id)
            return _json_response({"ok": True})
        word = str(value).strip().lower()
        save = (
            words.add_prohibited_word
            if change == "add"
            else words.remove_prohibited_word
        )
        done = await save(guild.id, word, actor_id=member.id)
    except Exception as exc:  # noqa: BLE001 - mapped by _seam_error_or_500
        return _seam_error_or_500(exc, "filters_words")
    if not done:
        there = "already on" if change == "add" else "not on"
        return _json_response({"error": f"that word is {there} the list"}, status=400)
    return _json_response({"ok": True})


async def _filters_list_handler(request: web.Request) -> web.Response:
    """``POST /control/filters/list`` → ``word_lists``: a server's own lists of words.

    Body: ``{guild_id, user_id}`` with ``values`` (``name``, ``words``, ``enabled``,
    ``action``, ``member_text``) for a new list. With ``list`` as its number it is that
    list: ``values`` to change, words to ``add`` or ``remove``, or ``delete``. A text with
    words may have commas and lines. Everything in one body is one save.
    """
    from services import word_lists

    try:
        guild, member, body = await _authed_write_context(request)
        if not _is_admin(member):
            raise _ControlError(403, "changing a word list requires administrator")
        values = body.get("values") or {}
        if not isinstance(values, dict):
            raise _ControlError(400, "values is an object")
        given = {}
        for name in ("add", "remove"):
            typed = body.get(name) or []
            typed = word_lists.split(typed) if isinstance(typed, str) else typed
            if not isinstance(typed, list):
                raise _ControlError(400, "words are a list")
            given[name] = typed
        number = str(body.get("list") or "")
        if number and not (number.isascii() and number.isdigit() and len(number) < 19):
            raise _ControlError(400, "that list is no longer there")
    except _ControlError as err:
        return _json_response({"error": err.message}, status=err.status)
    try:
        if not number:
            new = {**values, "words": [*(values.get("words") or []), *given["add"]]}
            saved = await word_lists.create(guild.id, new, actor_id=member.id)
            return _json_response({"ok": True, "list": saved})
        if body.get("delete") is True:
            await word_lists.delete(guild.id, int(number), actor_id=member.id)
        elif not await word_lists.change(
            guild.id, int(number), values, actor_id=member.id, **given
        ):
            return _json_response({"error": "that is how it was already"}, status=400)
    except word_lists.WordListError as refused:
        return _json_response({"error": refused.words}, status=400)
    except Exception as exc:  # noqa: BLE001 - mapped by _seam_error_or_500
        return _seam_error_or_500(exc, "filters_list")
    return _json_response({"ok": True, "list": int(number)})


async def _history_get_handler(request: web.Request) -> web.Response:
    """``GET /control/history?guild_id=&user_id=`` → who changed what, newest first.

    Optional: ``topic``, ``who`` (a member's id) and ``older`` (the ``more`` of the page
    before). Administrator-gated.
    """
    from services import change_history

    try:
        guild, member = await _authed_read_context(request)
        if not _is_admin(member):
            raise _ControlError(403, "reading the history requires administrator")
        number = {}
        for name in ("who", "older"):
            given = request.query.get(name) or ""
            if given and not (given.isascii() and given.isdigit() and len(given) < 20):
                raise _ControlError(400, f"{name} must be a number")
            number[name] = int(given) if given else None
    except _ControlError as err:
        return _json_response({"error": err.message}, status=err.status)
    try:
        found = await change_history.entries(
            guild,
            topic=request.query.get("topic"),
            actor_id=number["who"],
            older_than=number["older"],
        )
    except Exception as exc:  # noqa: BLE001
        return _seam_error_or_500(exc, "history_read")
    return _json_response({"ok": True, **found})


async def _history_undo_handler(request: web.Request) -> web.Response:
    """``POST /control/history/undo`` → ``change_history.undo``.

    Body: ``{guild_id, user_id, id, seen?}``. When the same thing was changed again
    since, the answer is 409 with what it is ``now``, who did that, and a ``seen`` to
    send along for "put it back anyway".
    """
    from services import change_history

    try:
        guild, member, body = await _authed_write_context(request)
        if not _is_admin(member):
            raise _ControlError(403, "putting a change back requires administrator")
        change = str(body.get("id") or "")
        if not (change.isascii() and change.isdigit() and len(change) < 20):
            raise _ControlError(400, "that change is no longer in the history")
    except _ControlError as err:
        return _json_response({"error": err.message}, status=err.status)
    try:
        from core.runtime.guild_resources import resolve_member

        def still_allowed() -> bool:
            current = resolve_member(guild, member.id)
            return current is not None and _is_admin(current)

        said, warning = await change_history.undo(
            guild,
            member,
            int(change),
            seen=body.get("seen"),
            authorize=still_allowed,
        )
    except change_history.UndoError as refused:
        return _json_response({"error": refused.words}, status=400)
    except change_history.ChangedSinceError as since:
        later = since.later
        return _json_response(
            {
                "error": "it was changed again since",
                "now": since.now,
                "seen": since.seen,
                "who": change_history.person(guild, later["actor_id"]) if later else "",
                "at": later["at"].isoformat() if later else "",
            },
            status=409,
        )
    except Exception as exc:  # noqa: BLE001 - mapped by _seam_error_or_500
        return _seam_error_or_500(exc, "history_undo")
    body["about"] = said.title
    return _json_response(
        {
            "ok": True,
            "title": said.title,
            "changes": [
                {"name": name, "before": was, "after": now}
                for name, was, now in said.changes
            ],
            "warning": warning,
        }
    )


async def _ai_place_handler(request: web.Request) -> web.Response:
    """``POST /control/ai/place`` → where the AI answers, for one place.

    Body: ``{guild_id, user_id, scope_type, scope_id, mode}``. Only the mode changes;
    a level, waiting time or answer style of that place stays.
    """
    from services import ai_policy_mutation

    try:
        guild, member, body = await _authed_write_context(request)
        if not _is_admin(member):
            raise _ControlError(
                403, "choosing where the AI answers needs administrator"
            )
        scope_type, scope_id = _place_of_body(guild, body)
        mode = body.get("mode")
        if not isinstance(mode, str):
            raise _ControlError(400, "mode is required")
    except _ControlError as err:
        return _json_response({"error": err.message}, status=err.status)

    save = (
        ai_policy_mutation.set_category_policy
        if scope_type == "category"
        else ai_policy_mutation.set_channel_policy
    )
    try:
        result = await save(guild.id, scope_id, mode=mode, actor=member)
    except Exception as exc:  # noqa: BLE001 - mapped by _seam_error_or_500
        return _seam_error_or_500(exc, "ai_place")
    return _json_response({"ok": True, "mutation_id": result.mutation_id})


# ---------------------------------------------------------------------------
# Guild-scoped read handlers (Phase E — "see-then-change")
#
# Until these existed, the live editors POSTed a new value but never showed the
# server's CURRENT one — they wrote blind. Each read resolves the live member and
# requires administrator (the same surface the editors gate on); the catalogue is
# global defaults so it is token-only. All read-only, dormant without the token.
# ---------------------------------------------------------------------------


async def _authed_read_context(request: web.Request) -> tuple[Any, Any]:
    """Auth + resolve the live member for a guild-scoped GET (query params).

    Returns ``(guild, member)``. Raises :class:`_ControlError` for 401 (token),
    400 (missing/non-int ``guild_id``/``user_id``), 404 (bot not in guild), or
    403 (user not a live member). The read mirror of :func:`_authed_write_context`.
    """
    if not is_authorized(request.headers.get("Authorization"), control_token()):
        raise _ControlError(401, "unauthorized")
    try:
        guild_id = int(request.query["guild_id"])
        user_id = int(request.query["user_id"])
    except (KeyError, ValueError) as exc:
        raise _ControlError(
            400,
            "guild_id and user_id are required integer query params",
        ) from exc

    from core.runtime.guild_resources import resolve_member

    bot = request.app["bot"]
    guild = bot.get_guild(guild_id)
    if guild is None:
        raise _ControlError(404, f"bot is not in guild {guild_id}")
    member = resolve_member(guild, user_id)
    if member is None:
        raise _ControlError(403, f"user {user_id} is not a member of guild {guild_id}")
    return guild, member


async def _resolve_guild_settings(guild_id: int) -> dict[str, list[dict[str, Any]]]:
    """Every subsystem's current scalar settings for ``guild_id``.

    Composes the canonical read path (``settings_resolution.resolve_batch`` —
    value · provenance · valid) with the declaring ``SettingSpec`` metadata (type
    · default · hint · allowed-values · governing capability) so the editor renders
    current-vs-default and the right input without a second source. Grouped by
    subsystem; subsystems with no settings are omitted.
    """
    from core.runtime.subsystem_schema import get_schema
    from services.settings_resolution import resolve_batch
    from utils.subsystem_registry import SUBSYSTEMS

    grouped: dict[str, list[dict[str, Any]]] = {}
    for subsystem in sorted(SUBSYSTEMS):
        schema = get_schema(subsystem)
        if schema is None or not schema.settings:
            continue
        spec_by_name = {spec.name: spec for spec in schema.settings}
        items: list[dict[str, Any]] = []
        for res in await resolve_batch(guild_id, subsystem):
            spec = spec_by_name.get(res.name)
            items.append(
                {
                    "name": res.name,
                    "settings_key": getattr(spec, "settings_key", "") or "",
                    "value": res.value,
                    "default": res.default,
                    "provenance": res.provenance,
                    "valid": res.valid,
                    "value_type": getattr(
                        getattr(spec, "value_type", None),
                        "__name__",
                        "str",
                    ),
                    "hint": getattr(spec, "hint", "") or "",
                    "allowed_values": list(getattr(spec, "allowed_values", ()) or ()),
                    "input_hint": getattr(spec, "input_hint", "") or "",
                    "capability_required": getattr(spec, "capability_required", "")
                    or "",
                },
            )
        if subsystem == "ai":
            for item in items:
                if item["name"] == "ai_cooldown_seconds":
                    await _server_chat_wait(guild_id, item)
                    break
        if items:
            grouped[subsystem] = items
    return grouped


async def _server_chat_wait(guild_id: int, item: dict[str, Any]) -> None:
    """Show the same server policy as AI home without projecting or saving it."""
    from services.ai_config_projection_service import build_home_snapshot
    from utils.ai_defaults import DEFAULT_AI_COOLDOWN_SECONDS

    # A preserved server wait can differ from the scalar even when the latter
    # is valid. Place overrides belong to their own scopes, never this input.
    try:
        policy = (await build_home_snapshot(guild_id)).policy
    except Exception:
        logger.exception("control_api: server chat wait unavailable")
        policy = None
    if policy is not None and not policy.read_failed:
        if policy.enabled is None:
            # No typed server row. The resolver uses the application default.
            item.update(
                value=DEFAULT_AI_COOLDOWN_SECONDS, provenance="default", valid=True
            )
            return
        wait = policy.cooldown_seconds
        if type(wait) is int and wait >= 0:
            if item.get("value") != wait or not item.get("valid"):
                item.update(value=wait, provenance="server_policy", valid=True)
            return
    item.update(value=None, provenance="unavailable", valid=False, unavailable=True)


def _can_post(guild: Any, channel: Any) -> bool:
    """Confirm basic text posting only. Unknown access is not a positive check."""
    me = getattr(guild, "me", None)
    if me is None:
        return False
    try:
        may = channel.permissions_for(me)
        return may.view_channel is True and may.send_messages is True
    except (AttributeError, TypeError, ValueError, LookupError):
        return False


def _guild_choices(guild: Any) -> dict[str, list[dict[str, str]]]:
    """The channels and roles an administrator can pick, in Discord's own order.

    Ids are strings: a browser rounds numbers this large.
    """
    kinds = {"text": "text", "news": "text", "voice": "voice", "stage_voice": "voice"}
    channels = [
        {
            "id": str(c.id),
            "name": c.name,
            "kind": kinds[str(c.type)],
            "posts": _can_post(guild, c),
        }
        for _category, members in guild.by_category()
        for c in members
        if str(c.type) in kinds
    ]
    roles = [
        {"id": str(r.id), "name": r.name}
        for r in reversed(guild.roles)
        if not r.is_default() and not r.managed
    ]
    return {"channels": channels, "roles": roles}


async def _settings_current_handler(request: web.Request) -> web.Response:
    """``GET /control/settings/current?guild_id=&user_id=`` → current values.

    Administrator-gated (the editor surface). Returns every subsystem's resolved
    current scalar settings so the editor shows current-vs-default, not a blank box,
    the channels its features post in (marked ``slot``, saved through ``/control/channel``),
    and the server's channels and roles so it can offer them by name.
    """
    try:
        guild, member = await _authed_read_context(request)
    except _ControlError as err:
        return _json_response({"error": err.message}, status=err.status)
    if not _is_admin(member):
        return _json_response(
            {"error": "reading server settings requires administrator"},
            status=403,
        )
    from services import channel_slots

    guild_id = int(request.query["guild_id"])
    try:
        subsystems = await _resolve_guild_settings(guild_id)
        for feature, slots in (await channel_slots.current(guild_id)).items():
            subsystems.setdefault(feature, []).extend(slots)
    except Exception as exc:  # noqa: BLE001 - never 500 the whole read on one bad spec
        return _seam_error_or_500(exc, "settings_current")
    return _json_response(
        {
            "ok": True,
            "guild_id": guild_id,
            "subsystems": subsystems,
            **_guild_choices(guild),
        },
    )


async def _help_overlay_get_handler(request: web.Request) -> web.Response:
    """``GET /control/help/overlay?guild_id=&user_id=`` → current help overlay.

    Administrator-gated. Returns the guild's per-entity overrides + Home message
    (``home`` is ``None`` when the default frame renders).
    """
    try:
        guild, member = await _authed_read_context(request)
    except _ControlError as err:
        return _json_response({"error": err.message}, status=err.status)
    if not _is_admin(member):
        return _json_response(
            {"error": "reading help overlay requires administrator"},
            status=403,
        )

    from services.help_overlay import get_guild_help_overlay

    try:
        overlay = await get_guild_help_overlay(guild.id)
    except Exception as exc:  # noqa: BLE001
        return _seam_error_or_500(exc, "help_overlay_read")

    rows = [
        {
            "entity_kind": r.entity_kind,
            "entity_key": r.entity_key,
            "display_hidden": r.display_hidden,
            "display_name": r.display_name,
            "description": r.description,
        }
        for r in overlay.rows
    ]
    home = (
        {
            "title": overlay.home.title,
            "body": overlay.home.body,
            "color": overlay.home.color,
        }
        if overlay.home is not None
        else None
    )
    return _json_response(
        {"ok": True, "guild_id": guild.id, "rows": rows, "home": home},
    )


async def _help_catalogue_handler(request: web.Request) -> web.Response:
    """``GET /control/help/catalogue`` → the editable hub/subsystem targets.

    Token-only (global defaults, no guild data). Lets the editor offer a real
    target picker + show each entity's default name/description (what an override
    deviates from).
    """
    if not is_authorized(request.headers.get("Authorization"), control_token()):
        return _unauthorized()

    from services.help_catalogue import build_help_catalogue

    try:
        catalogue = build_help_catalogue()
    except Exception as exc:  # noqa: BLE001
        return _seam_error_or_500(exc, "help_catalogue")

    hubs = [
        {
            "key": h.key,
            "display_name": getattr(h.entry, "display_name", h.key),
            "purpose": getattr(h.entry, "purpose", ""),
            "minimum_tier": getattr(h.entry, "minimum_tier", "user"),
            "host_subsystem": h.host_subsystem,
        }
        for h in catalogue.hubs
    ]
    subsystems = [
        {
            "key": s.key,
            "display_name": s.display_name,
            "description": s.description,
            "emoji": s.emoji,
            "visibility_tier": s.visibility_tier,
            "parent_hub": s.parent_hub,
            "top_level": s.top_level,
        }
        for s in catalogue.subsystems
    ]
    return _json_response({"ok": True, "hubs": hubs, "subsystems": subsystems})


async def _manifest_handler(request: web.Request) -> web.Response:
    """``GET /control/manifest`` → the typed command + panel manifests.

    Token-only (global data, no guild/user — mirrors ``/control/help/catalogue``):
    the command/panel surface is the bot's, not a guild's. Serves the cached
    startup manifests and falls back to building them on demand (so the read works
    even if a startup build was skipped). The command manifest's ``findings`` carry
    the cross-manifest reconciliation drift (manifest spine PR3). Read-only.
    """
    if not is_authorized(request.headers.get("Authorization"), control_token()):
        return _unauthorized()

    from core.runtime import command_manifest, panel_manifest

    bot = request.app["bot"]
    try:
        commands = command_manifest.get_cached_manifest()
        if commands is None:
            commands = command_manifest.build_and_cache_from_bot(bot)
        panels = panel_manifest.get_cached_manifest()
        if panels is None:
            panels = panel_manifest.build_and_cache()
    except Exception as exc:  # noqa: BLE001 - never 500 a read on a build hiccup
        return _seam_error_or_500(exc, "manifest")

    return _json_response(
        {
            "ok": True,
            "commands": commands.to_dict(),
            "panels": panels.to_dict(),
        },
    )


async def _routing_get_handler(request: web.Request) -> web.Response:
    """``GET /control/routing?guild_id=&user_id=`` → current cog-routing rows.

    Administrator-gated. Returns every routing row for the guild (scope-ordered),
    and for the switches: which features are off for the whole server
    (and through which feature), which can not
    be switched off, and which are a menu that takes everything under it along.
    """
    try:
        guild, member = await _authed_read_context(request)
    except _ControlError as err:
        return _json_response({"error": err.message}, status=err.status)
    if not _is_admin(member):
        return _json_response(
            {"error": "reading cog routing requires administrator"},
            status=403,
        )

    from services.command_routing import (
        ALWAYS_ON,
        GROUPS,
        list_for_guild,
        off_for_server,
        parts_off_for_server,
    )
    from services.feature_switch import OWN_SWITCH, RUNS_WITHOUT_COMMANDS

    try:
        raw = await list_for_guild(guild.id)
        off = await off_for_server(guild.id)
        parts_off = await parts_off_for_server(guild.id)
    except Exception as exc:  # noqa: BLE001
        return _seam_error_or_500(exc, "routing_read")

    rows = [
        {
            "scope_type": r.get("scope_type"),
            "scope_id": r.get("scope_id"),
            "cog_name": r.get("cog_name"),
            "enabled": r.get("enabled"),
            "actor_id": r.get("actor_id"),
            "updated_at": (
                r["updated_at"].isoformat() if r.get("updated_at") is not None else None
            ),
        }
        for r in raw
    ]
    return _json_response(
        {
            "ok": True,
            "guild_id": guild.id,
            "rows": rows,
            "off": off,
            "parts_off": parts_off,
            "always_on": sorted(ALWAYS_ON),
            "groups": sorted(GROUPS),
            # The setting that is a feature's switch, and what works without commands.
            "switches": OWN_SWITCH,
            "runs_without_commands": sorted(RUNS_WITHOUT_COMMANDS),
        },
    )


def _guild_places(guild: Any, access: Any) -> list[dict[str, Any]]:
    """Categories with their channels, in Discord's order; ids as strings.

    ``quiet`` is why nothing works in a channel whatever is chosen: the bot can not
    write there (``"permissions"``), or commands are not allowed there by the
    command access setting (``"commands"``).
    """
    from core.runtime.command_access import AccessMode

    kinds = {
        "text": "text",
        "news": "text",
        "forum": "forum",
        "voice": "voice",
        "stage_voice": "voice",
    }

    def quiet(channel: Any, kind: str) -> str | None:
        may = channel.permissions_for(guild.me)
        writes = may.send_messages_in_threads if kind == "forum" else may.send_messages
        if not (may.view_channel and writes):
            return "permissions"
        if access.mode == AccessMode.DISABLED_EXCEPT_BOOTSTRAP.value or (
            access.mode == AccessMode.SELECTED_CHANNELS.value
            and channel.id not in access.allowed_channels
        ):
            return "commands"
        return None

    return [
        {
            "id": str(category.id) if category is not None else None,
            "name": category.name if category is not None else None,
            "channels": [
                {
                    "id": str(c.id),
                    "name": c.name,
                    "kind": kinds[str(c.type)],
                    "quiet": quiet(c, kinds[str(c.type)]),
                }
                for c in channels
                if str(c.type) in kinds
            ],
        }
        for category, channels in guild.by_category()
    ]


async def _routing_places_handler(request: web.Request) -> web.Response:
    """``GET /control/routing/places?guild_id=&user_id=`` → the Channels page.

    Administrator-gated. The channels, every choice made for a channel, a category
    or the server, what a choice can be about, the ready-made types and where the
    AI answers.
    """
    try:
        guild, member = await _authed_read_context(request)
    except _ControlError as err:
        return _json_response({"error": err.message}, status=err.status)
    if not _is_admin(member):
        return _json_response(
            {"error": "reading the channels requires administrator"},
            status=403,
        )

    from services import ai_natural_language_policy, command_routing
    from services.channel_types import TYPES
    from utils.feature_cards import feature_name
    from utils.guild_config_accessors import get_command_access_policy
    from utils.subsystem_registry import SUBSYSTEMS

    try:
        rules = await command_routing.get_rules(guild.id)
        access = await get_command_access_policy(guild.id)
        ai = await ai_natural_language_policy.place_modes(guild.id)
        places = _guild_places(guild, access)
    except Exception as exc:  # noqa: BLE001
        return _seam_error_or_500(exc, "routing_places")

    can_choose = set(command_routing.place_features())
    return _json_response(
        {
            "ok": True,
            "places": places,
            "choices": [
                {
                    "scope": scope,
                    "id": str(place) if place is not None else None,
                    "features": chosen,
                }
                for (scope, place), chosen in rules.items()
            ],
            "features": [
                {
                    "key": key,
                    "name": feature_name(key),
                    "emoji": meta.get("emoji") or "",
                    "group": meta.get("parent_hub"),
                    "needs": list(meta.get("dependencies") or ()),
                    "choose": key in can_choose,
                }
                for key, meta in SUBSYSTEMS.items()
            ],
            "parts": command_routing.parts_with_a_choice(rules),
            "always_on": sorted(command_routing.ALWAYS_ON),
            "groups": sorted(command_routing.GROUPS),
            "types": [
                {
                    "slug": t.slug,
                    "emoji": t.emoji,
                    "name": t.name,
                    "about": t.about,
                    "choices": t.choices(),
                }
                for t in TYPES
            ],
            "ai": {
                **ai,
                "category": {str(k): v for k, v in ai["category"].items()},
                "channel": {str(k): v for k, v in ai["channel"].items()},
            },
        },
    )


# ---------------------------------------------------------------------------
# Role menus
# ---------------------------------------------------------------------------


def _menu_chat_kind(channel: Any) -> dict[str, str]:
    """Ordinary text channels retain the original dashboard payload."""
    if str(getattr(channel, "type", "")) in {
        "news_thread",
        "public_thread",
        "private_thread",
    }:
        return {"chat_kind": "thread"}
    kind = {"voice": "voice", "stage_voice": "stage"}.get(
        str(getattr(channel, "type", ""))
    )
    return {"chat_kind": kind} if kind else {}


async def _role_menus_state(guild: Any, member: Any) -> dict[str, Any]:
    """What the page with role menus shows: the menus, and what one is made of."""
    from core.runtime.guild_resources import resolve_role
    from services import reaction_role_service as service
    from utils import role_menu_presentation as looks
    from utils import role_packs
    from utils.role_menu_draft import (
        MENU_RULES,
        DraftRole,
        RoleMenuDraft,
        draft_of,
        with_id,
    )
    from views.roles import role_menu_publish as publishing
    from views.roles._helpers import _COLOR_OPTIONS

    def draft_json(draft: RoleMenuDraft) -> dict[str, Any]:
        # A role shows under the name and colour it has now.
        shown = []
        for mine in draft.roles:
            role = resolve_role(guild, role_id=mine.role_id) if mine.role_id else None
            shown.append(with_id(mine, role.id, role.name) if role else mine)
        draft.roles = shown
        return draft.as_json()

    menus = []
    for menu in await service.list_menus(guild.id):
        options = await service.get_menu_options(int(menu["menu_id"]))
        channel = publishing.post_channel(guild, int(menu["channel_id"]))
        posted = bool(menu.get("message_id")) and channel is not None
        menus.append(
            {
                "id": str(menu["menu_id"]),
                "channel": channel.name if channel is not None else "",
                "channel_id": str(menu["channel_id"]),
                "category": getattr(getattr(channel, "category", None), "name", ""),
                **_menu_chat_kind(channel),
                "url": (
                    publishing.message_url(
                        guild.id, int(menu["channel_id"]), int(menu["message_id"])
                    )
                    if posted
                    else ""
                ),
                "revision": publishing.menu_revision(menu, options),
                "draft": draft_json(RoleMenuDraft.from_menu(menu, options)),
            }
        )
    roles = []
    for role in reversed(guild.roles):
        if role.is_default() or role.managed:
            continue
        mine = DraftRole(role.name, role.id)
        approval = publishing.staff_approval(guild, mine)
        roles.append(
            {
                "id": str(role.id),
                "name": role.name,
                "color": _role_colour(role),
                "power": approval.warning if approval else "",
                "permissions": str(approval.permissions) if approval else "",
                "refused": _plain(publishing.refused(guild, member, mine) or ""),
                "members": len(role.members),
            }
        )
    channels = []
    for category, inside in guild.by_category():
        for channel in inside:
            if publishing.as_messageable(channel) is None:
                continue
            channels.append(
                {
                    "id": str(channel.id),
                    "name": channel.name,
                    **_menu_chat_kind(channel),
                    "category": category.name if category else "",
                    "posts": not publishing.cannot_post(
                        channel, guild.me, picture=False
                    ),
                }
            )
    gradients = []
    if service.supports_role_gradients(guild):
        gradients.append(
            {
                "label": "🌈 Two colours",
                "roles": [
                    {
                        "name": p.name,
                        "emoji": "",
                        "color": f"#{p.primary:06x}",
                        "secondary": f"#{p.secondary:06x}",
                    }
                    for p in looks.gradient_presets()
                ],
            }
        )
    return {
        "menus": menus,
        "roles": roles,
        "channels": channels,
        "ready": [
            {
                "key": recipe.key,
                "label": recipe.label,
                "about": recipe.about,
                "draft": draft_json(draft_of(recipe)),
            }
            for recipe in looks.templates()
        ],
        "groups": [
            {
                "label": "🎨 Colours",
                "roles": [
                    {"name": name, "emoji": "", "color": value}
                    for name, value in _COLOR_OPTIONS
                ],
            },
            *gradients,
            *(
                {
                    "label": pack.label,
                    "roles": [
                        {"name": r.name, "emoji": r.emoji or "", "color": r.color}
                        for r in pack.roles
                    ],
                }
                for pack in role_packs.member_packs()
            ),
        ],
        "rules": [
            {"key": key, "label": label, "about": about}
            for key, label, about in MENU_RULES
        ],
        "themes": [
            {
                "key": t.key,
                "label": t.label,
                "color": f"#{t.color.value:06x}",
                "footer": t.footer or "",
            }
            for t in looks.themes()
        ],
        "banners": [{"key": c.key, "label": c.label} for c in looks.card_templates()],
    }


def _role_colour(role: Any) -> str:
    """The colour of a role's name; a role without one is grey in Discord."""
    value = int(getattr(getattr(role, "color", None), "value", 0) or 0)
    return f"#{value:06x}" if value else "#99aab5"


def _plain(text: str) -> str:
    """*text* without Discord's bold signs: a web page would print them."""
    return text.replace("**", "")


async def _role_menus_get_handler(request: web.Request) -> web.Response:
    """``GET /control/role-menus?guild_id=&user_id=`` → the page with role menus."""
    try:
        guild, member = await _authed_read_context(request)
        if not _is_admin(member):
            raise _ControlError(403, "reading the role menus requires administrator")
    except _ControlError as err:
        return _json_response({"error": err.message}, status=err.status)
    try:
        return _json_response({"ok": True, **await _role_menus_state(guild, member)})
    except Exception as exc:  # noqa: BLE001
        return _seam_error_or_500(exc, "role_menus_read")


async def _role_menus_banner_handler(request: web.Request) -> web.Response:
    """``GET /control/role-menus/banner`` → the picture above a menu, before posting.

    Query: ``guild_id``, ``user_id``, ``card``, ``theme``, ``title`` and ``text``.
    Drawn by the code that draws the posted one. Answers with ``png`` as base64.
    """
    from views.roles.role_menu_view import render_menu_card

    try:
        _guild, member = await _authed_read_context(request)
        if not _is_admin(member):
            raise _ControlError(403, "drawing a banner requires administrator")
    except _ControlError as err:
        return _json_response({"error": err.message}, status=err.status)
    menu = {
        "card_template": request.query.get("card"),
        "hide_banner_title": request.query.get("hide_banner_title") == "1",
        "theme": request.query.get("theme"),
        "title": request.query.get("title", "")[:100],
        "card_text": request.query.get("text", "")[:80],
    }
    try:
        png = await asyncio.to_thread(render_menu_card, menu)
    except Exception as exc:  # noqa: BLE001
        return _seam_error_or_500(exc, "role_menus_banner")
    if png is None:
        return _json_response({"error": "there is no such banner"}, status=404)
    return _json_response({"ok": True, "png": base64.b64encode(png).decode()})


async def _role_menus_save_handler(request: web.Request) -> web.Response:
    """``POST /control/role-menus`` → ``role_menu_publish``.

    Body: ``{guild_id, user_id}`` with ``draft``, ``channel_id`` and ``seen_menus``
    (the IDs in that channel when the new draft opened) for creation, or
    ``menu`` as its number with a ``draft`` to change it, or with ``do`` as ``delete``
    or ``again`` (post it again). ``allow`` holds the staff roles and exact
    permissions the editor reviewed. Never authorize by role ID alone.
    """
    from core.runtime.guild_resources import resolve_channel
    from services import reaction_role_service as service
    from utils.role_menu_draft import DraftError, RoleMenuDraft
    from views.roles import role_menu_publish as publishing

    try:
        guild, member, body = await _authed_write_context(request)
        if not _is_admin(member):
            raise _ControlError(403, "changing role menus requires administrator")
        number, menu = str(body.get("menu") or ""), None
        if number:
            if not (number.isascii() and number.isdigit() and len(number) < 19):
                raise _ControlError(400, "that menu is no longer there")
            menu = await service.get_menu(int(number))
            if menu is None or int(menu["guild_id"]) != guild.id:
                raise _ControlError(400, "that menu is no longer there")
        do = body.get("do")
        if do not in (None, "delete", "again") or (do and menu is None):
            raise _ControlError(400, "that is not possible with a role menu")
        channel_id = str(body.get("channel_id") or "0")
        allow = body.get("allow", [])
        if not isinstance(allow, list) or not channel_id.isdigit():
            raise _ControlError(400, "reload the page and try again")
        channel = resolve_channel(guild, channel_id=int(channel_id), kind="any")
        seen = body.get("seen_menus")
        if seen is not None and (
            not isinstance(seen, list) or not all(isinstance(i, str) for i in seen)
        ):
            raise _ControlError(400, "reload the page and check your menus")
        draft = None if do else RoleMenuDraft.from_json(body.get("draft"))
    except DraftError as wrong:
        # Only fixed guidance crosses the control API boundary.
        reason = "reload the page and try again"
        for fragment, guidance in (
            ("too long", "That text is too long. Shorten it and try again."),
            ("a name", "Give the new role a name."),
            ("not an emoji", "That is not an emoji. Choose one emoji per role."),
            ("colour", "Choose a valid role colour."),
            ("at most", "A menu holds 25 roles at most."),
        ):
            if fragment in str(wrong):
                reason = guidance
                break
        return _json_response({"error": reason}, status=400)
    except _ControlError as err:
        return _json_response({"error": err.message}, status=err.status)
    bot = request.app["bot"]
    new_choices = (
        {r.choice_token: r.name for r in draft.roles if r.is_new} if draft else {}
    )
    try:
        if menu is not None and do:
            result = await publishing.act_on_preview(
                bot,
                guild,
                member,
                int(menu["menu_id"]),
                str(body.get("revision") or ""),
                delete=do == "delete",
                require_admin=True,
            )
        else:
            options = (
                await service.get_menu_options(int(menu["menu_id"])) if menu else []
            )
            expected = None
            if menu is not None:
                try:
                    expected = publishing.snapshot(
                        RoleMenuDraft.from_json(body.get("original"))
                    )
                except DraftError:
                    return _json_response(
                        {"error": "Reopen the menu before editing."}, status=400
                    )
            saved = {int(option.role_id) for option in options}
            # Pass the immutable snapshots through the publisher's second check
            # after Discord I/O. Old tabs may still send bare snowflakes.
            selected = {
                str(r.role_id): r for r in (draft.roles if draft else []) if r.role_id
            }
            allowed: set[int | None | publishing.StaffApproval] = set()
            for item in allow:
                key = item.get("id") if isinstance(item, dict) else None
                if not isinstance(key, str) or key not in selected:
                    return _json_response(
                        {"error": "Reload the page and review staff roles again."},
                        status=400,
                    )
                approval = publishing.staff_approval(guild, selected.pop(key))
                if approval is None or item != {
                    "id": str(approval.role_id),
                    "name": approval.name,
                    "permissions": str(approval.permissions),
                    "power": approval.warning,
                }:
                    return _json_response(
                        {
                            "error": "A staff role changed. Review the current "
                            "roles before saving again. Reload if needed."
                        },
                        status=400,
                    )
                allowed.add(approval)
            result = await publishing.publish(
                bot,
                guild,
                member,
                draft or RoleMenuDraft(),
                channel=publishing.as_messageable(channel),
                menu_id=int(menu["menu_id"]) if menu else None,
                allowed=allowed,
                saved=saved,
                seen_menus=seen,
                expected=expected,
                expected_revision=str(body.get("revision") or "") if menu else None,
                require_admin=True,
            )
    except Exception as exc:  # noqa: BLE001 - mapped by _seam_error_or_500
        return _seam_error_or_500(exc, "role_menus_save")
    words = _named_places(guild, _plain(result.words))
    if not result.done:
        return _json_response(
            {
                "error": words or "say yes to the staff roles first",
                "staff": [str(role.role_id) for role in result.asks],
                "assigned": {
                    new_choices[r.choice_token]: str(r.role_id)
                    for r in draft.roles
                    if r.choice_token in new_choices and r.role_id
                }
                if draft
                else {},
            },
            # The dashboard maps upstream uncertainty to a check-before-retry
            # notice. A 400 would tell the editor the menu was not saved.
            status=502 if result.kind == "uncertain" else 400,
        )
    return _json_response(
        {
            "ok": True,
            "words": words,
            "url": result.url,
            "menu": str(result.menu_id),
            "reached": result.kind != "unreached",
        }
    )


def _named_places(guild: Any, text: str) -> str:
    """*text* with the names of channels instead of Discord's codes."""
    from services.change_history import named

    return named(guild, text)


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


def register_control_routes(app: web.Application, bot: Any) -> bool:
    """Register ``/control/*`` on ``app`` — **only when configured**.

    Returns ``True`` when the routes were added (``CONTROL_API_TOKEN`` set),
    ``False`` when the API stays dormant. ``bot`` is already attached as
    ``app["bot"]`` by the health server; the parameter keeps the call explicit.
    """
    if control_token() is None:
        logger.info("control_api: dormant (CONTROL_API_TOKEN unset) — no routes added")
        return False
    app.router.add_get("/control/ping", _ping_handler)
    app.router.add_get("/control/authority", _authority_handler)
    # Phase E read endpoints (current state — so the editors stop writing blind).
    app.router.add_get("/control/servers", _servers_handler)
    app.router.add_get("/control/settings/current", _settings_current_handler)
    app.router.add_get("/control/help/overlay", _help_overlay_get_handler)
    app.router.add_get("/control/help/catalogue", _help_catalogue_handler)
    app.router.add_get("/control/routing", _routing_get_handler)
    app.router.add_get("/control/routing/places", _routing_places_handler)
    app.router.add_get("/control/filters", _filters_get_handler)
    app.router.add_get("/control/history", _history_get_handler)
    app.router.add_get("/control/role-menus", _role_menus_get_handler)
    app.router.add_get("/control/role-menus/banner", _role_menus_banner_handler)
    # Manifest spine PR3 — the typed command/panel manifests (global, token-only).
    app.router.add_get("/control/manifest", _manifest_handler)

    def _post(path: str, handler: Any) -> None:
        app.router.add_post(path, _told(path, handler))

    _post("/control/settings", _settings_set_handler)
    _post("/control/channel", _channel_set_handler)
    _post("/control/help/overlay", _help_overlay_handler)
    _post("/control/help/home", _help_home_handler)
    _post("/control/help/reset", _help_reset_handler)
    _post("/control/routing", _routing_set_handler)
    _post("/control/feature", _feature_switch_handler)
    _post("/control/routing/place", _routing_place_handler)
    _post("/control/filters/place", _filters_place_handler)
    _post("/control/filters/words", _filters_words_handler)
    _post("/control/filters/list", _filters_list_handler)
    _post("/control/ai/place", _ai_place_handler)
    _post("/control/role-menus", _role_menus_save_handler)
    _post("/control/history/undo", _history_undo_handler)
    logger.info(
        "control_api: enabled — ping, authority, manifest + reads "
        "(settings/current, help/overlay, help/catalogue, routing, places) + writes "
        "(settings, channel, help/overlay, help/home, help/reset, routing, feature, "
        "places; "
        "auth + per-request authority)",
    )
    return True


__all__ = [
    "control_token",
    "is_authorized",
    "register_control_routes",
    "resolve_authority",
]
