"""FastAPI app for SuperBot's control panel, plus the read-only developer pages.

Decoupled from the bot: it reads only generated files (``data/dashboard.json`` from
``scripts/export_dashboard_data.py``, ``data/demo.json`` from
``scripts/export_site_preview.py``), changes a server through the bot's control API,
and never imports ``disbot``.

Local run::

    pip install -r dashboard/requirements.txt
    uvicorn dashboard.app:app --reload

Deploy: a second Railway service — see ``dashboard/README.md``.
"""

from __future__ import annotations

import asyncio
import base64
import hmac
import json
import os
import secrets
import sys
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode

from fastapi import FastAPI, Request
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    RedirectResponse,
    Response,
)
from fastapi.templating import Jinja2Templates

BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / "data" / "dashboard.json"
DEMO_FILE = BASE_DIR / "data" / "demo.json"
CSS_FILE = BASE_DIR / "assets" / "app.css"
CHANNELS_JS = BASE_DIR / "assets" / "channels.js"
FILTERS_JS = BASE_DIR / "assets" / "filters.js"
ROLE_MENUS_JS = BASE_DIR / "assets" / "role-menus.js"
HISTORY_JS = BASE_DIR / "assets" / "history.js"

# The dashboard runs both as a package (`dashboard.app`, local) and as a top-level
# module (`app:app`, Railway Root Directory = dashboard) — and the test loads
# app.py by file path. Putting this directory on sys.path lets the sibling helper
# modules import identically in all three contexts.
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import auth  # noqa: E402  - after the sys.path shim above
import control_client  # noqa: E402  - after the sys.path shim above
import github_mirror  # noqa: E402  - after the sys.path shim above
import plain  # noqa: E402  - after the sys.path shim above
import ratelimit  # noqa: E402  - after the sys.path shim above
import submissions_db  # noqa: E402  - after the sys.path shim above
import websession  # noqa: E402  - after the sys.path shim above
import worker_watch  # noqa: E402  - after the sys.path shim above

# Abuse-brakes for the public live surface (R3 hardening). Coarse + per-process;
# the bot still authority-checks every write, so these only blunt bursts.
_LOGIN_LIMITER = ratelimit.SlidingWindowLimiter(max_events=10, window_seconds=300.0)
_EDIT_LIMITER = ratelimit.SlidingWindowLimiter(max_events=40, window_seconds=60.0)
# Moderation actions (approve/reject) reuse the same per-actor edit-budget shape, but on
# a separate limiter so a burst of moderation clicks can't exhaust the per-guild editor
# budget (and vice-versa).
_MODERATION_LIMITER = ratelimit.SlidingWindowLimiter(max_events=40, window_seconds=60.0)

# Bot-owner gate for the dev-site owner-only ring (submission moderation, plan §2.4).
# The dev site MUST NOT import ``disbot`` (decoupling — plan §0 / architecture.md), so
# the owner id is read from the environment here — the SAME ``BOT_OWNER_USER_ID`` env
# var + hardcoded default the bot uses (``disbot/config.py``), kept in sync by env, not
# by import.
_BOT_OWNER_DEFAULT = "340415158583296000"


def _bot_owner_id() -> str | None:
    """The configured bot-owner Discord id (str), or ``None`` if explicitly disabled.

    Read at call time (not import) so a deployment can override it and tests can
    monkeypatch the env. A blank/garbage value disables the owner ring (fails closed —
    :func:`_is_bot_owner` then matches nobody).
    """
    raw = os.environ.get("BOT_OWNER_USER_ID", _BOT_OWNER_DEFAULT).strip()
    return raw or None


def _is_bot_owner(session: dict[str, Any]) -> bool:
    """``True`` only when the signed-in user's id equals the configured bot owner.

    Mirrors the bot's identity model: authority is the authoritative Discord *user id*
    from the verified OAuth session, never a claim in the request body — so it cannot be
    spoofed. Fails closed when logged out or when no owner is configured.
    """
    owner = _bot_owner_id()
    if owner is None:
        return False
    user = session.get("user") or {}
    return str(user.get("id")) == owner


def _client_ip(request: Request) -> str:
    """Best-effort client IP — first ``X-Forwarded-For`` hop (Railway proxy), else peer."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    client = request.client
    return client.host if client else "unknown"


def _ensure_csrf(session: dict[str, Any]) -> str:
    """Return the session's CSRF token, minting one into the session if absent."""
    token = session.get("csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf"] = token
    return token


def _csrf_ok(session: dict[str, Any], submitted: str | None) -> bool:
    """Constant-time check that ``submitted`` matches the session's CSRF token."""
    expected = session.get("csrf")
    if not expected or not submitted:
        return False
    return hmac.compare_digest(str(submitted), str(expected))


_EMPTY: dict[str, Any] = {
    "meta": {"generated_at": "", "counts": {}},
    "catalogue": [],
    "ideas": [],
    "bugs": [],
    "reviews": [],
    "updates": [],
    "bot_changelog": [],
    "env_usage": [],
    "settings": [],
    "access": {"tiers": [], "total_visible": 0, "internal_count": 0},
    "synonyms": [],
}

app = FastAPI(
    title="SuperBot Dashboard",
    docs_url=None,
    redoc_url=None,
    lifespan=worker_watch.lifespan,
)


def session_context(request: Request) -> dict[str, Any]:
    """Login state merged into every template (the nav login button / avatar).

    ``is_bot_owner`` gates the owner-only Moderation nav link — the link is only shown
    to the signed-in bot owner (the route itself re-checks, so this is a UX filter).
    """
    session = websession.read(request)
    return {
        "current_user": session.get("user"),
        "login_enabled": auth.is_configured(),
        "is_bot_owner": _is_bot_owner(session),
        # The public site's address; without one the panel links to nothing there.
        "site_url": os.environ.get("BOTSITE_URL", "").strip().rstrip("/"),
        "css_version": int(CSS_FILE.stat().st_mtime) if CSS_FILE.exists() else 0,
    }


templates = Jinja2Templates(
    directory=str(BASE_DIR / "templates"),
    context_processors=[session_context],
)


async def _form(request: Request) -> dict[str, str]:
    """Parse an ``application/x-www-form-urlencoded`` body (stdlib, no multipart)."""
    raw = (await request.body()).decode("utf-8", "replace")
    parsed = parse_qs(raw, keep_blank_values=True)
    form = {key: values[0] for key, values in parsed.items()}
    if "picked" in parsed:  # several channels or roles are one setting
        form["value"] = ",".join(v for v in parsed["picked"] if v)
    return form


def load_data() -> dict[str, Any]:
    """Load the generated dashboard payload, falling back to an empty shape."""
    try:
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return dict(_EMPTY)


def _command_names(data: dict[str, Any]) -> list[str]:
    """Sorted, de-duplicated set of every command name across all cogs."""
    return sorted({c["name"] for cog in data.get("cogs", []) for c in cog["commands"]})


def _build_taken_map(data: dict[str, Any]) -> dict[str, str]:
    """Map every token already in use -> a human label of what owns it.

    Synonyms first, then aliases, then command names last so the strongest owner
    (a real command) wins a tie. Shared by ``/aliases`` and the per-command alias
    box on ``/commands`` so both apply identical collision logic.
    """
    taken: dict[str, str] = {}
    for syn in data.get("synonyms", []):
        for token in syn["synonyms"]:
            taken[token.lower()] = f"synonym of !{syn['canonical']}"
    for cog in data.get("cogs", []):
        for cmd in cog["commands"]:
            for token in cmd.get("aliases") or []:
                taken[token.lower()] = f"alias of !{cmd['name']}"
    for name in _command_names(data):
        taken[name.lower()] = "a command"
    return taken


def _routable_subsystems(data: dict[str, Any]) -> list[str]:
    """Operator-routable subsystem keys — registered and not internal.

    Mirrors ``views/setup/sections/cog_routing.py``: ``command_routing`` keys on
    the subsystem key and only non-internal subsystems appear in the operator
    routing picker, so this is the set a cog's per-server enable/disable state
    applies to.
    """
    return sorted(
        entry["key"]
        for entry in data.get("catalogue", [])
        if entry.get("visibility_mode", "normal") != "internal"
    )


@app.get("/healthz")
def healthz() -> dict[str, str]:
    """Liveness probe (used by Railway)."""
    return {"status": "ok"}


@app.get("/assets/app.css")
def stylesheet() -> FileResponse:
    """The built stylesheet (``scripts/build_dashboard_css.py``)."""
    return FileResponse(
        CSS_FILE,
        media_type="text/css",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.get("/assets/channels.js")
def channels_script() -> FileResponse:
    """What the Channels page does in the browser."""
    return FileResponse(
        CHANNELS_JS,
        media_type="text/javascript",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    """The control panel's front door: sign in, or look around in the demo."""
    return templates.TemplateResponse(
        request,
        "index.html",
        {"data": load_data(), "page": "home"},
    )


@app.get("/functions", response_class=HTMLResponse)
def functions(request: Request):
    """Bot-function catalogue, grouped by category."""
    data = load_data()
    grouped: dict[str, list[dict]] = {}
    for entry in data["catalogue"]:
        grouped.setdefault(entry.get("category") or "other", []).append(entry)
    return templates.TemplateResponse(
        request,
        "functions.html",
        {"data": data, "page": "functions", "groups": sorted(grouped.items())},
    )


@app.get("/ideas", response_class=HTMLResponse)
def ideas(request: Request):
    """Read-only idea backlog."""
    return templates.TemplateResponse(
        request,
        "ideas.html",
        {"data": load_data(), "page": "ideas"},
    )


@app.get("/bugs", response_class=HTMLResponse)
def bugs(request: Request):
    """Read-only bug board (public report form arrives in Phase 2)."""
    return templates.TemplateResponse(
        request,
        "bugs.html",
        {"data": load_data(), "page": "bugs"},
    )


@app.get("/reviews", response_class=HTMLResponse)
def reviews(request: Request):
    """Owner review inbox (read-only) — open vs. resolved reviews grouped by area.

    Phase 1 of the owner↔agent review channel (Q-0169): a read view over the
    committed ``docs/owner/review-inbox.md`` ledger. ``OPEN`` reviews are the
    actionable list (a bugs-first cousin); the rest are the resolved history. The
    write side (post-from-the-dashboard) is Phase 2 and stays Held.
    """
    data = load_data()
    items = data.get("reviews", [])
    open_reviews = [r for r in items if (r.get("status") or "").upper() == "OPEN"]
    resolved_reviews = [r for r in items if (r.get("status") or "").upper() != "OPEN"]
    by_area: dict[str, list[dict]] = {}
    for review in open_reviews:
        by_area.setdefault(review.get("area") or "general", []).append(review)
    return templates.TemplateResponse(
        request,
        "reviews.html",
        {
            "data": data,
            "page": "reviews",
            "open_by_area": sorted(by_area.items()),
            "open_reviews": open_reviews,
            "resolved_reviews": resolved_reviews,
        },
    )


@app.get("/updates", response_class=HTMLResponse)
def updates(request: Request):
    """Updates feed built from session logs."""
    return templates.TemplateResponse(
        request,
        "updates.html",
        {"data": load_data(), "page": "updates"},
    )


@app.get("/env", response_class=HTMLResponse)
def env(request: Request):
    """Read-only env-var usage map (names + locations only — never values)."""
    return templates.TemplateResponse(
        request,
        "env.html",
        {"data": load_data(), "page": "env"},
    )


@app.get("/settings", response_class=HTMLResponse)
def settings(request: Request):
    """Settings catalogue — every per-guild setting key, grouped by subsystem."""
    return templates.TemplateResponse(
        request,
        "settings.html",
        {"data": load_data(), "page": "settings"},
    )


@app.get("/access", response_class=HTMLResponse)
def access(request: Request):
    """Permissions & access map — visibility tier ladder (mirrors visibility_rules)."""
    return templates.TemplateResponse(
        request,
        "access.html",
        {"data": load_data(), "page": "access"},
    )


@app.get("/games", response_class=HTMLResponse)
def games(request: Request):
    """Player-facing showcase — games, economy, and progression subsystems."""
    data = load_data()
    wanted = ("games", "economy", "progression")
    by_cat: dict[str, list[dict]] = {}
    for entry in data.get("catalogue", []):
        if entry.get("category") in wanted:
            by_cat.setdefault(entry["category"], []).append(entry)
    groups = [(cat, by_cat[cat]) for cat in wanted if cat in by_cat]
    tunables = [
        domain
        for domain in data.get("settings", [])
        if domain["domain"] in ("games", "economy", "xp")
    ]
    return templates.TemplateResponse(
        request,
        "games.html",
        {"data": data, "page": "games", "groups": groups, "tunables": tunables},
    )


@app.get("/aliases", response_class=HTMLResponse)
def aliases(request: Request):
    """Suggest a command alias — pick a command, propose an alias, get a live
    collision check (against every command name, alias, and synonym) plus a
    prefilled GitHub issue and a ready-to-paste ``synonyms.py`` snippet.
    """
    data = load_data()
    return templates.TemplateResponse(
        request,
        "aliases.html",
        {
            "data": data,
            "page": "aliases",
            "commands": _command_names(data),
            "taken": _build_taken_map(data),
        },
    )


@app.get("/status", response_class=HTMLResponse)
def status(request: Request):
    """Live status & health — deployed build, inventory counts, bug & access health."""
    data = load_data()
    bugs = data.get("bugs", [])
    open_bugs = [
        b
        for b in bugs
        if (b.get("status") or "").upper() in {"OPEN", "PARTIALLY FIXED"}
    ]
    health = {
        "bugs_total": len(bugs),
        "bugs_open": len(open_bugs),
        "open_bugs": open_bugs,
    }
    # Count map for the inventory grid -> (label, detail page) per known count key.
    count_links = {
        "functions": ("Subsystems", "/functions"),
        "cogs": ("Cogs", "/commands"),
        "commands": ("Commands", "/commands"),
        "setting_keys": ("Settings", "/settings"),
        "setting_domains": ("Setting domains", "/settings"),
        "synonyms": ("Synonyms", "/aliases"),
        "env_vars": ("Env vars", "/env"),
        "ideas": ("Ideas", "/ideas"),
        "bugs": ("Bugs", "/bugs"),
        "updates": ("Updates", "/updates"),
        "visible_subsystems": ("Visible subsystems", "/access"),
    }
    counts = data.get("meta", {}).get("counts", {})
    cards = [
        {"key": k, "label": label, "href": href, "value": counts.get(k, 0)}
        for k, (label, href) in count_links.items()
    ]
    tiers = [t for t in data.get("access", {}).get("tiers", []) if t.get("subsystems")]
    return templates.TemplateResponse(
        request,
        "status.html",
        {
            "data": data,
            "page": "status",
            "build": data.get("meta", {}).get("build", {}),
            "health": health,
            "cards": cards,
            "tiers": tiers,
        },
    )


@app.get("/commands", response_class=HTMLResponse)
def commands(request: Request):
    """Cog & command management surface — explorer + a per-item Manage panel.

    The read side of the Q-0158 ask: every command and cog gets a Manage button
    opening a panel with its current aliases, its cog's (cog-level) routing
    state, and a per-command alias suggest box. Front-ends the bot's seams
    (``command_routing`` + the synonym layer); the live write side lands with the
    control API (Phase 2). Owner direction Q-0160: routing is cog-level.
    """
    data = load_data()
    cmds = [c for cog in data.get("cogs", []) for c in cog["commands"]]
    stats = {
        "total": len(cmds),
        "top_prefix": sum(
            1 for c in cmds if c["type"] in ("prefix", "both") and not c["parent"]
        ),
        "subcommands": sum(1 for c in cmds if c["parent"]),
        "slash": sum(1 for c in cmds if c["type"] == "slash" and not c["parent"]),
        "button": sum(1 for c in cmds if c["button_backed"]),
        "cogs": sum(1 for cog in data.get("cogs", []) if cog.get("is_cog")),
    }
    sysmap = {c["key"]: c for c in data.get("catalogue", [])}
    return templates.TemplateResponse(
        request,
        "commands.html",
        {
            "data": data,
            "page": "commands",
            "stats": stats,
            "sysmap": sysmap,
            "routable": _routable_subsystems(data),
            "taken": _build_taken_map(data),
            "synonyms_by_canonical": {
                s["canonical"]: s["synonyms"] for s in data.get("synonyms", [])
            },
        },
    )


# ===========================================================================
# Control panel — Discord OAuth login + the per-guild editors
#
# Dormant until the owner configures the Discord OAuth app + the bot control
# API token on Railway. With nothing configured, /admin renders a "set this up"
# page and the nav shows no login button — the read-only site is unchanged.
# Every edit POSTs to the bot's control API, which resolves the live member and
# writes through the EXISTING audited seam — the website never writes the DB.
# ===========================================================================


def _find_admin_guild(
    session: dict[str, Any],
    guild_id: str,
) -> dict[str, Any] | None:
    """The session's admin-guild entry matching ``guild_id``, or ``None``."""
    for guild in session.get("guilds", []):
        if str(guild.get("id")) == str(guild_id):
            return guild
    return None


async def _owner_servers(session: dict[str, Any]) -> list[dict[str, Any]]:
    """Servers somebody may change because they own the bot; the bot decides who."""
    try:
        user_id = int((session.get("user") or {})["id"])
        status, body = await asyncio.wait_for(
            control_client.get("/control/servers", {"user_id": user_id}), 3
        )
    except (KeyError, TypeError, ValueError, asyncio.TimeoutError):
        return []
    known = {str(g.get("id")) for g in session.get("guilds", [])}
    servers = body.get("servers") if status == 200 else None
    return [
        {"id": str(s["id"]), "name": str(s["name"]), "owner": False}
        for s in servers or []
        if str(s["id"]) not in known
    ]


async def _find_guild(session: dict[str, Any], guild_id: str) -> dict[str, Any] | None:
    """The server with this id, if the person signed in may look after it."""
    own = _find_admin_guild(session, guild_id)
    if own is not None:
        return own
    return next(
        (g for g in await _owner_servers(session) if g["id"] == str(guild_id)), None
    )


def _plain_error(status: int, error: str, limit: str = "") -> str:
    """What went wrong, for a member; the bot's own words where those are readable.

    ``limit`` says what this setting takes. The bot only says that a value is refused,
    never why: its own text can name internals.
    """
    if "coerce" in error:
        error = "that value does not fit this setting"
    if limit and error.startswith("that value "):
        return f"Not saved: {error}. {limit}"
    if status >= 500 or not error:
        return "Not saved: the bot could not do this right now. Try again in a minute."
    return f"Not saved: {error}"


async def _control_flash(
    path: str, payload: dict[str, Any], limit: str = ""
) -> dict[str, Any]:
    """Call the control API; return a one-shot flash dict describing the outcome."""
    status, body = await control_client.post(path, payload)
    ok = status == 200 and bool(body.get("ok"))
    if ok and body.get("warning"):
        return {
            "ok": False,
            "saved": True,
            "status": status,
            "message": str(body["warning"]),
        }
    edits = ("/control/settings", "/control/channel", "/control/feature")
    if status >= 500 and path in edits:
        return {
            "ok": False,
            "uncertain": True,
            "status": status,
            "message": "Save not confirmed. Reload and check before retrying.",
        }
    message = "Saved."
    if not ok:
        message = _plain_error(status, str(body.get("error") or ""), limit)
    return {"ok": ok, "status": status, "message": message}


def _blank_current() -> dict[str, Any]:
    """The empty current-state shape (no reads yet / reads unavailable)."""
    return {
        "settings": {},
        "help_overlay": None,
        "help_catalogue": None,
        "routing": {},
        "channels": [],
        "roles": [],
        "reads_ok": False,
    }


async def _fetch_current_state(guild_id: int, user_id: int) -> dict[str, Any]:
    """Fetch the guild's live current config from the bot (Phase E reads).

    Turns the editors from "write blind" into "see-then-change". Each read
    degrades independently: a failure leaves an empty/None slot so that section
    falls back to its blind form rather than erroring the whole page.
    ``reads_ok`` is True only when the (gating) settings read succeeded.
    """
    state = _blank_current()
    ids = {"guild_id": guild_id, "user_id": user_id}

    s_status, s_body = await control_client.get("/control/settings/current", ids)
    if s_status == 200 and s_body.get("ok"):
        state["settings"] = s_body.get("subsystems", {})
        state["channels"] = s_body.get("channels") or []
        state["roles"] = s_body.get("roles") or []
        state["reads_ok"] = True

    h_status, h_body = await control_client.get("/control/help/overlay", ids)
    if h_status == 200 and h_body.get("ok"):
        state["help_overlay"] = h_body

    c_status, c_body = await control_client.get("/control/help/catalogue")
    if c_status == 200 and c_body.get("ok"):
        state["help_catalogue"] = c_body

    r_status, r_body = await control_client.get("/control/routing", ids)
    if r_status == 200 and r_body.get("ok"):
        state["routing"] = r_body
    return state


@app.get("/auth/login")
def auth_login(request: Request):
    """Begin Discord OAuth — redirect to consent, or fall back to /admin if off."""
    if not auth.is_configured():
        return RedirectResponse("/admin", status_code=302)
    if not _LOGIN_LIMITER.allow(_client_ip(request)):
        session = websession.read(request)
        session["flash"] = {
            "ok": False,
            "status": 429,
            "message": "Too many sign-in attempts — wait a minute and try again.",
        }
        resp = RedirectResponse("/admin", status_code=302)
        websession.write(resp, session)
        return resp
    session = websession.read(request)
    state = secrets.token_urlsafe(16)
    session["oauth_state"] = state
    resp = RedirectResponse(auth.authorize_url(state), status_code=302)
    websession.write(resp, session)
    return resp


@app.get("/auth/callback")
async def auth_callback(request: Request):
    """OAuth redirect target — verify state, exchange the code, store identity."""
    session = websession.read(request)
    code = request.query_params.get("code")
    state = request.query_params.get("state")
    expected = session.pop("oauth_state", None)
    if not code or not state or state != expected:
        session["flash"] = {
            "ok": False,
            "status": 400,
            "message": "Sign-in was not finished. Press Sign in to try again.",
        }
        resp = RedirectResponse("/admin", status_code=302)
        websession.write(resp, session)
        return resp
    try:
        token = await auth.exchange_code(code)
        identity = await auth.fetch_identity(token)
    except Exception:  # noqa: BLE001 - any OAuth failure → back to /admin with a flash
        session["flash"] = {
            "ok": False,
            "status": 502,
            "message": "Discord sign-in failed — please try again.",
        }
        resp = RedirectResponse("/admin", status_code=302)
        websession.write(resp, session)
        return resp
    user = identity.get("user", {})
    session["user"] = {
        "id": user.get("id"),
        "username": user.get("username"),
        "global_name": user.get("global_name"),
        "avatar": user.get("avatar"),
    }
    session["guilds"] = auth.admin_guilds(identity.get("guilds", []))
    resp = RedirectResponse("/admin", status_code=302)
    websession.write(resp, session)
    return resp


@app.get("/auth/logout")
def auth_logout(request: Request):
    """Clear the session and return home."""
    resp = RedirectResponse("/", status_code=302)
    websession.clear(resp)
    return resp


@app.get("/me", response_class=HTMLResponse)
async def me_overview(request: Request):
    """Personal overview — the logged-in hinge between the public site and
    per-server management. Greets the user and lists the servers they administer,
    each linking to its read-only overview. Redirects to ``/admin`` (the sign-in
    surface) when logged out. No per-guild bot calls, so it stays fast for a user
    who administers many servers.
    """
    session = websession.read(request)
    user = session.get("user")
    if user is None:
        return RedirectResponse("/admin", status_code=302)
    return templates.TemplateResponse(
        request,
        "me.html",
        {
            "data": load_data(),
            "page": "me",
            "guilds": session.get("guilds", []),
            "helped": await _owner_servers(session),
            "control_configured": control_client.is_configured(),
        },
    )


@app.get("/admin", response_class=HTMLResponse)
async def admin_home(request: Request):
    """The control-panel home — sign-in prompt or the user's admin-guild picker."""
    session = websession.read(request)
    user = session.get("user")
    guilds = session.get("guilds", []) if user else []
    flash = session.pop("flash", None)
    resp = templates.TemplateResponse(
        request,
        "admin.html",
        {
            "data": load_data(),
            "page": "admin",
            "guilds": guilds,
            "helped": await _owner_servers(session) if user else [],
            "control_configured": control_client.is_configured(),
            "flash": flash,
        },
    )
    if flash is not None:
        websession.write(resp, session)  # persist the flash pop
    return resp


# ===========================================================================
# Submission moderation — the owner-only ring (plan §2.3 / §2.4 / §4.1)
#
# The public bot site's /submit form INSERTs `pending` rows into the separate,
# dashboard-owned submissions DB; they are NEVER shown publicly. This page is the
# ONLY place they surface: the owner reviews the pending queue and approves/rejects
# each. On approve the dev site mirrors the row to ONE GitHub issue (github_mirror),
# records the URL, and flips status='approved'; reject just flips status='rejected'.
#
# Owner-gated (restricted to BOT_OWNER_USER_ID — the stricter ring than the
# any-admin per-guild editors), CSRF-protected, and rate-limited — reusing the same
# dashboard machinery as the per-guild editors. Unmoderated user input is rendered
# ESCAPED by the template (plan §4.2); this layer never renders it.
#
# IMPORTANT (route order): `/admin/moderation` is registered BEFORE the dynamic
# `/admin/{guild_id}` route so the literal path wins — otherwise "moderation" would be
# captured as a guild id.
# ===========================================================================


def _moderation_context(request: Request) -> dict[str, Any]:
    """Shared template context for the moderation page (pending rows + flags).

    Degrades honestly: when the submissions store is dormant
    (``SUBMISSIONS_DB_DSN`` unset) it shows a "set this up" state with no query; the
    page never errors. ``mirror_configured`` drives whether **approve** is offered
    (approve needs the GitHub mirror token; reject works regardless).
    """
    return {
        "data": load_data(),
        "page": "moderation",
        "store_configured": submissions_db.is_configured(),
        "mirror_configured": github_mirror.is_configured(),
    }


def _moderation_redirect(
    session: dict[str, Any],
    flash: dict[str, Any],
) -> RedirectResponse:
    """PRG redirect back to the moderation page, carrying a one-shot flash."""
    session["flash"] = flash
    resp = RedirectResponse("/admin/moderation", status_code=303)
    websession.write(resp, session)
    return resp


@app.get("/admin/moderation", response_class=HTMLResponse)
async def admin_moderation(request: Request):
    """Owner-only submission moderation queue — list `pending`, approve / reject.

    Logged-out → bounce to ``/admin`` (the sign-in surface). Logged-in but not the
    bot owner → a 403-style "owner only" page (never the queue). Owner → the pending
    queue, or a dormant "set this up" state when the store has no DSN.
    """
    session = websession.read(request)
    if session.get("user") is None:
        return RedirectResponse("/admin", status_code=302)
    ctx = _moderation_context(request)
    if not _is_bot_owner(session):
        # An admin who is not the owner: honest "this ring is owner-only", not the data.
        return templates.TemplateResponse(
            request,
            "moderation.html",
            {**ctx, "authorized": False, "pending": [], "csrf_token": None},
        )
    pending: list[dict[str, Any]] = []
    load_error = False
    if ctx["store_configured"]:
        try:
            pending = await submissions_db.list_pending()
        except Exception:  # noqa: BLE001 - a DB hiccup shows an error banner, not a 500
            load_error = True
    csrf_token = _ensure_csrf(session)
    flash = session.pop("flash", None)
    resp = templates.TemplateResponse(
        request,
        "moderation.html",
        {
            **ctx,
            "authorized": True,
            "pending": pending,
            "load_error": load_error,
            "csrf_token": csrf_token,
            "flash": flash,
        },
    )
    # Always persist: the CSRF token (minted above) must survive to the POST, and any
    # popped flash is consumed here.
    websession.write(resp, session)
    return resp


async def _moderate(
    request: Request,
    submission_id: int,
    decision: str,
    csrf_token: str | None,
) -> RedirectResponse:
    """Shared moderation POST: owner gate + CSRF + rate-limit → DB (+ mirror on approve).

    ``decision`` is ``submissions_db.STATUS_APPROVED`` or ``STATUS_REJECTED``.

    **Approve** is a guarded sequence: mirror the row to a GitHub issue → record the
    URL → only then flip ``status='approved'``. The row stays ``pending`` if the mirror
    fails, so the owner can retry; ``attach_issue_url`` (URL-IS-NULL guard) +
    ``set_status`` (status='pending' guard) make a double-click idempotent (plan §4.2).
    **Reject** simply flips ``status='rejected'``.
    """
    session = websession.read(request)
    if session.get("user") is None:
        return RedirectResponse("/admin", status_code=303)
    if not _is_bot_owner(session):
        return RedirectResponse("/admin", status_code=303)
    if not _csrf_ok(session, csrf_token):
        return _moderation_redirect(
            session,
            {
                "ok": False,
                "status": 400,
                "message": "Your session expired or the form was stale — reload and try again.",
            },
        )
    actor_key = str((session.get("user") or {}).get("id") or _client_ip(request))
    if not _MODERATION_LIMITER.allow(actor_key):
        return _moderation_redirect(
            session,
            {
                "ok": False,
                "status": 429,
                "message": "Too many moderation actions too quickly — slow down a moment.",
            },
        )
    if not submissions_db.is_configured():
        return _moderation_redirect(
            session,
            {
                "ok": False,
                "status": 503,
                "message": "The submissions store is not configured (SUBMISSIONS_DB_DSN unset).",
            },
        )
    moderator = str((session.get("user") or {}).get("id") or "")

    if decision == submissions_db.STATUS_REJECTED:
        try:
            changed = await submissions_db.set_status(
                submission_id,
                submissions_db.STATUS_REJECTED,
                moderated_by=moderator,
            )
        except Exception:  # noqa: BLE001 - surface a flash, never a 500
            return _moderation_redirect(
                session,
                {
                    "ok": False,
                    "status": 502,
                    "message": "Couldn't reach the submissions store.",
                },
            )
        msg = (
            f"Rejected submission #{submission_id}."
            if changed
            else f"Submission #{submission_id} was already moderated — no change."
        )
        return _moderation_redirect(
            session,
            {"ok": True, "status": 200, "message": msg},
        )

    # --- approve: mirror → attach URL → flip status (guarded, idempotent) ---
    if not github_mirror.is_configured():
        return _moderation_redirect(
            session,
            {
                "ok": False,
                "status": 503,
                "message": "Approve is disabled — set GITHUB_ISSUE_MIRROR_TOKEN to mirror to GitHub.",
            },
        )
    if submission_id in _APPROVING:
        return _moderation_redirect(
            session,
            {
                "ok": True,
                "status": 200,
                "message": f"Submission #{submission_id} is already being approved.",
            },
        )
    _APPROVING.add(submission_id)
    try:
        flash = await _approve(submission_id, moderator)
    finally:
        _APPROVING.discard(submission_id)
    return _moderation_redirect(session, flash)


#: Reports being sent to GitHub right now: a second quick press must not send it again.
#: One dashboard process serves everybody, so its own memory is enough.
_APPROVING: set[int] = set()


async def _approve(submission_id: int, moderator: str) -> dict[str, Any]:
    """Mirror a pending report to GitHub and mark it; returns the message to show."""
    pending = await submissions_db.list_pending()
    row = next((r for r in pending if int(r["id"]) == submission_id), None)
    if row is None:
        # Not pending anymore (already moderated, or never existed) — idempotent no-op.
        return {
            "ok": True,
            "status": 200,
            "message": f"Submission #{submission_id} is no longer pending — no change.",
        }
    try:
        issue_url = await github_mirror.create_issue(row)
    except Exception:  # noqa: BLE001 - leave the row pending so the owner can retry
        return {
            "ok": False,
            "status": 502,
            "message": f"GitHub issue creation failed — #{submission_id} left pending, retry.",
        }
    await submissions_db.attach_issue_url(submission_id, issue_url)
    await submissions_db.set_status(
        submission_id,
        submissions_db.STATUS_APPROVED,
        moderated_by=moderator,
    )
    return {
        "ok": True,
        "status": 200,
        "message": f"Approved #{submission_id} → mirrored to {issue_url}",
    }


@app.post("/admin/moderation/{submission_id}/approve")
async def post_moderation_approve(request: Request, submission_id: int):
    """Approve a pending submission → mirror to a GitHub issue → flip approved."""
    form = await _form(request)
    return await _moderate(
        request,
        submission_id,
        submissions_db.STATUS_APPROVED,
        form.get("csrf_token"),
    )


@app.post("/admin/moderation/{submission_id}/reject")
async def post_moderation_reject(request: Request, submission_id: int):
    """Reject a pending submission → flip status='rejected' (no mirror)."""
    form = await _form(request)
    return await _moderate(
        request,
        submission_id,
        submissions_db.STATUS_REJECTED,
        form.get("csrf_token"),
    )


def _guild_page(
    request: Request,
    *,
    guild: dict[str, Any],
    authority: dict[str, Any] | None,
    current: dict[str, Any],
    template: str = "admin_guild.html",
    **extra: Any,
) -> Response:
    """The server page, the same for a real server and for the demo one."""
    data = load_data()
    groups = plain.setting_groups(current)
    return templates.TemplateResponse(
        request,
        template,
        {
            "data": data,
            "page": "admin",
            "guild": guild,
            "authority": authority,
            "catalogue": data.get("catalogue", []),
            "sections": plain.features(data.get("catalogue", []), current, groups),
            "popular": plain.popular(groups),
            "attention": plain.attention(current),
            "steps": plain.setup_steps(groups),
            "current": current,
            **extra,
        },
    )


@app.get("/demo/setup", response_class=HTMLResponse)
def demo_setup(request: Request):
    """The first setup of the made-up server; the page keeps changes to itself."""
    return demo_server(request, template="setup.html")


@app.get("/demo", response_class=HTMLResponse)
def demo_page(request: Request):
    """A made-up server to look around in, without signing in."""
    return demo_server(request)


def demo_server(request: Request, template: str = "admin_guild.html") -> Response:
    """One page of the made-up server.

    The same page an owner gets, filled from ``data/demo.json`` (what the bot's own
    control API answers for a pretend server). The page keeps changes to itself:
    there is no server behind it and nothing is sent.
    """
    demo = json.loads(DEMO_FILE.read_text(encoding="utf-8"))
    return _guild_page(
        request,
        guild=demo["guild"],
        authority={"guild_found": True, "member_found": True, "is_admin": True},
        current={**_blank_current(), **demo, "reads_ok": True},
        control_configured=True,
        csrf_token="",
        flash=None,
        demo=True,
        page="demo",
        template=template,
    )


#: The headings of the Channels page: a menu of the bot and the features under it.
_CHANNEL_GROUPS = (
    ("Games", frozenset({"games"})),
    ("Coins and shop", frozenset({"economy"})),
    ("Community", frozenset({"community"})),
    ("Fun and tools", frozenset({"utility"})),
)


def _channels_page(
    request: Request,
    *,
    guild: dict[str, Any],
    authority: dict[str, Any] | None,
    places: dict[str, Any] | None,
    **extra: Any,
) -> Response:
    """The Channels page, the same for a real server and for the demo one."""
    groups: list[dict[str, Any]] = []
    if places:
        for f in places["features"]:
            f["name"] = plain.feature_name(f["key"]) or f["name"]
        chosen = [f for f in places["features"] if f["choose"]]
        for title, menus in _CHANNEL_GROUPS:
            rows = [f for f in chosen if f["key"] in menus or f["group"] in menus]
            # The menu itself first, then by name.
            rows.sort(key=lambda f: (f["key"] not in menus, f["name"].lower()))
            groups.append({"title": title, "rows": rows})
        placed = {f["key"] for g in groups for f in g["rows"]}
        rest = [f for f in chosen if f["key"] not in placed]
        groups.insert(2, {"title": "Knowledge and more", "rows": rest})
    return templates.TemplateResponse(
        request,
        "channels.html",
        {
            "data": load_data(),
            "page": "admin",
            "guild": guild,
            "authority": authority,
            "server": places,
            "groups": [g for g in groups if g["rows"]],
            "script_version": int(CHANNELS_JS.stat().st_mtime),
            **extra,
        },
    )


@app.get("/demo/channels", response_class=HTMLResponse)
def demo_channels(request: Request):
    """The Channels page of the made-up server; the page keeps changes to itself."""
    demo = json.loads(DEMO_FILE.read_text(encoding="utf-8"))
    return _channels_page(
        request,
        guild=demo["guild"],
        authority={"guild_found": True, "member_found": True, "is_admin": True},
        places=demo["places"],
        control_configured=True,
        csrf_token="",
        demo=True,
        page="demo",
    )


async def _fetch_places(guild_id: int, user_id: int) -> dict[str, Any] | None:
    """The channels and their choices as the bot has them now, or ``None``."""
    status, body = await control_client.get(
        "/control/routing/places",
        {"guild_id": guild_id, "user_id": user_id},
    )
    return body if status == 200 and body.get("ok") else None


@app.get("/admin/{guild_id}/channels", response_class=HTMLResponse)
async def admin_channels(request: Request, guild_id: str):
    """What works in each channel of one server."""
    session = websession.read(request)
    user = session.get("user")
    guild = await _find_guild(session, guild_id) if user else None
    if user is None or guild is None:
        return RedirectResponse("/admin", status_code=302)
    authority = places = None
    if control_client.is_configured():
        authority = await control_client.get_authority(int(guild_id), int(user["id"]))
        if authority and authority.get("is_admin"):
            places = await _fetch_places(int(guild_id), int(user["id"]))
    resp = _channels_page(
        request,
        guild=guild,
        authority=authority,
        places=places,
        control_configured=control_client.is_configured(),
        csrf_token=_ensure_csrf(session),
    )
    websession.write(resp, session)
    return resp


@app.post("/admin/{guild_id}/channels")
async def post_channel(request: Request, guild_id: str):
    """Choose features, or where the AI answers, for one channel or category.

    Always answers with JSON: this page needs its script. ``before`` puts a change
    back, and ``places`` is how the bot sees the server after it.
    """
    session = websession.read(request)
    user_id = _actor_id(request)
    if user_id is None or await _find_guild(session, guild_id) is None:
        return JSONResponse(
            {"ok": False, "message": "You are signed out. Sign in again."},
            status_code=403,
        )
    form = await _form(request)
    refused = _edit_refused(request, session, form.get("csrf_token"))
    if refused is not None:
        return JSONResponse({"ok": False, "message": refused["message"]})
    scope_type, _, scope_id = form.get("place", "").partition(":")
    payload: dict[str, Any] = {
        "guild_id": int(guild_id),
        "user_id": user_id,
        "scope_type": scope_type,
        "scope_id": scope_id,
    }
    if "ai" in form:
        path = "/control/ai/place"
        payload["mode"] = form["ai"]
    else:
        path = "/control/routing/place"
        try:
            payload["choices"] = json.loads(form.get("choices", ""))
        except ValueError:
            return JSONResponse(
                {"ok": False, "message": "Not saved: reload the page and try again."},
            )
    status, body = await control_client.post(path, payload)
    if status != 200 or not body.get("ok"):
        message = _plain_error(status, str(body.get("error") or ""))
        return JSONResponse({"ok": False, "message": message})
    return JSONResponse(
        {
            "ok": True,
            "message": "Saved. It works right away.",
            "before": body.get("before"),
            "places": await _fetch_places(int(guild_id), user_id),
        },
    )


@app.get("/assets/filters.js")
def filters_script() -> FileResponse:
    """The script of the page with the automatic filters."""
    return FileResponse(
        FILTERS_JS,
        media_type="text/javascript",
        headers={"Cache-Control": "public, max-age=86400"},
    )


def _filters_page(
    request: Request,
    *,
    guild: dict[str, Any],
    authority: dict[str, Any] | None,
    filters: dict[str, Any] | None,
    **extra: Any,
) -> Response:
    """The automatic filters, the same for a real server and for the demo one."""
    return templates.TemplateResponse(
        request,
        "filters.html",
        {
            "data": load_data(),
            "page": "admin",
            "guild": guild,
            "authority": authority,
            "filters": filters,
            "script_version": int(FILTERS_JS.stat().st_mtime),
            **extra,
        },
    )


@app.get("/demo/filters", response_class=HTMLResponse)
def demo_filters(request: Request):
    """The filters of the made-up server; the page keeps changes to itself."""
    demo = json.loads(DEMO_FILE.read_text(encoding="utf-8"))
    return _filters_page(
        request,
        guild=demo["guild"],
        authority={"guild_found": True, "member_found": True, "is_admin": True},
        filters=demo["filters"],
        control_configured=True,
        csrf_token="",
        demo=True,
        page="demo",
    )


async def _fetch_filters(guild_id: int, user_id: int) -> dict[str, Any] | None:
    """The filters and their choices as the bot has them now, or ``None``."""
    status, body = await control_client.get(
        "/control/filters",
        {"guild_id": guild_id, "user_id": user_id},
    )
    return body if status == 200 and body.get("ok") else None


@app.get("/admin/{guild_id}/filters", response_class=HTMLResponse)
async def admin_filters(request: Request, guild_id: str):
    """Which automatic filters work where in one server."""
    session = websession.read(request)
    user = session.get("user")
    guild = await _find_guild(session, guild_id) if user else None
    if user is None or guild is None:
        return RedirectResponse("/admin", status_code=302)
    authority = filters = None
    if control_client.is_configured():
        authority = await control_client.get_authority(int(guild_id), int(user["id"]))
        if authority and authority.get("is_admin"):
            filters = await _fetch_filters(int(guild_id), int(user["id"]))
    resp = _filters_page(
        request,
        guild=guild,
        authority=authority,
        filters=filters,
        control_configured=control_client.is_configured(),
        csrf_token=_ensure_csrf(session),
    )
    websession.write(resp, session)
    return resp


#: What the filters page may change as a plain setting, by feature.
_FILTER_SETTINGS = frozenset({"automod", "cleanup", "image_moderation"})


@app.post("/admin/{guild_id}/filters")
async def post_filters(request: Request, guild_id: str):
    """One change on the filters page: a place, a setting, a word or a list of words.

    Always answers with JSON: this page needs its script. ``before`` puts a choice
    back, and ``filters`` is how the bot sees the server after it.
    """
    session = websession.read(request)
    user_id = _actor_id(request)
    if user_id is None or await _find_guild(session, guild_id) is None:
        return JSONResponse(
            {"ok": False, "message": "You are signed out. Sign in again."},
            status_code=403,
        )
    form = await _form(request)
    refused = _edit_refused(request, session, form.get("csrf_token"))
    if refused is not None:
        return JSONResponse({"ok": False, "message": refused["message"]})
    payload: dict[str, Any] = {"guild_id": int(guild_id), "user_id": user_id}
    help_text = ""
    if "place" in form:
        path = "/control/filters/place"
        scope_type, _, scope_id = form["place"].partition(":")
        payload.update(scope_type=scope_type, scope_id=scope_id)
        try:
            for part in ("choices", "values"):
                if part in form:
                    payload[part] = json.loads(form[part])
        except ValueError:
            return JSONResponse(
                {"ok": False, "message": "Not saved: reload the page and try again."},
            )
    elif "list" in form:
        path = "/control/filters/list"
        payload["list"] = form["list"]
        payload.update({k: form[k] for k in ("add", "remove") if k in form})
        if form.get("delete") == "true":
            payload["delete"] = True
        try:
            payload["values"] = json.loads(form.get("values") or "{}")
        except ValueError:
            return JSONResponse(
                {"ok": False, "message": "Not saved: reload the page and try again."},
            )
    elif form.get("subsystem") in _FILTER_SETTINGS:
        path = "/control/settings"
        payload.update({k: form.get(k, "") for k in ("subsystem", "name", "value")})
        help_text = plain.limit(payload["subsystem"], payload["name"])
    else:
        path = "/control/filters/words"
        if "strict" in form:
            payload["strict"] = form["strict"] == "true"
        elif "remove" in form:
            payload["remove"] = form["remove"]
        else:
            payload["add"] = form.get("add", "")
    status, body = await control_client.post(path, payload)
    ok = status == 200 and bool(body.get("ok"))
    refreshed = await _fetch_filters(int(guild_id), user_id)
    if ok:
        message = str(body.get("warning") or "") or "Saved."
        if refreshed is None:
            message += (
                " The latest filters could not be loaded. Reload before editing again."
            )
    elif status >= 500:
        message = "Save not confirmed. Reload and check before retrying."
    else:
        message = _plain_error(status, str(body.get("error") or ""), help_text)
    return JSONResponse(
        {
            "ok": ok,
            "message": message,
            "before": body.get("before"),
            "before_values": body.get("before_values"),
            "filters": refreshed,
        },
    )


# ---------------------------------------------------------------------------
# Role menus
# ---------------------------------------------------------------------------

#: Making 25 roles in Discord and posting the menu takes longer than a setting.
_ROLE_MENU_SECONDS = 60.0


@app.get("/assets/role-menus.js")
def role_menus_script() -> FileResponse:
    """The script of the page with role menus."""
    return FileResponse(
        ROLE_MENUS_JS,
        media_type="text/javascript",
        headers={"Cache-Control": "public, max-age=86400"},
    )


def _role_menus_page(
    request: Request,
    *,
    guild: dict[str, Any],
    authority: dict[str, Any] | None,
    state: dict[str, Any] | None,
    **extra: Any,
) -> Response:
    """The role menus, the same for a real server and for the demo one."""
    return templates.TemplateResponse(
        request,
        "role_menus.html",
        {
            "data": load_data(),
            "page": "admin",
            "guild": guild,
            "authority": authority,
            "state": state,
            "script_version": int(ROLE_MENUS_JS.stat().st_mtime),
            **extra,
        },
    )


@app.get("/demo/role-menus", response_class=HTMLResponse)
def demo_role_menus(request: Request):
    """The role menus of the made-up server; the page keeps changes to itself."""
    demo = json.loads(DEMO_FILE.read_text(encoding="utf-8"))
    return _role_menus_page(
        request,
        guild=demo["guild"],
        authority={"guild_found": True, "member_found": True, "is_admin": True},
        state=demo["role_menus"],
        control_configured=True,
        csrf_token="",
        demo=True,
        page="demo",
    )


async def _fetch_role_menus(guild_id: int, user_id: int) -> dict[str, Any] | None:
    """The menus of a server and what one is made of, or ``None`` without an answer."""
    status, body = await control_client.get(
        "/control/role-menus",
        {"guild_id": guild_id, "user_id": user_id},
    )
    return body if status == 200 and body.get("ok") else None


@app.get("/admin/{guild_id}/role-menus", response_class=HTMLResponse)
async def admin_role_menus(request: Request, guild_id: str):
    """Menus where the members of one server pick their own roles."""
    session = websession.read(request)
    user = session.get("user")
    guild = await _find_guild(session, guild_id) if user else None
    if user is None or guild is None:
        return RedirectResponse("/admin", status_code=302)
    authority = state = None
    if control_client.is_configured():
        authority = await control_client.get_authority(int(guild_id), int(user["id"]))
        if authority and authority.get("is_admin"):
            state = await _fetch_role_menus(int(guild_id), int(user["id"]))
    resp = _role_menus_page(
        request,
        guild=guild,
        authority=authority,
        state=state,
        control_configured=control_client.is_configured(),
        csrf_token=_ensure_csrf(session),
    )
    websession.write(resp, session)
    return resp


@app.get("/admin/{guild_id}/role-menus/banner")
async def role_menus_banner(
    request: Request,
    guild_id: str,
    card: str = "",
    theme: str = "",
    title: str = "",
    text: str = "",
    hide_banner_title: bool = False,
) -> Response:
    """The picture above a menu, drawn by the bot, for the preview."""
    session = websession.read(request)
    user_id = _actor_id(request)
    if user_id is None or await _find_guild(session, guild_id) is None:
        return Response(status_code=403)
    status, body = await control_client.get(
        "/control/role-menus/banner",
        {
            "guild_id": int(guild_id),
            "user_id": user_id,
            "card": card[:40],
            "theme": theme[:40],
            "title": title[:100],
            "text": text[:80],
            "hide_banner_title": int(hide_banner_title),
        },
    )
    if status != 200 or not body.get("png"):
        return Response(status_code=404)
    return Response(
        base64.b64decode(body["png"]),
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=600"},
    )


@app.post("/admin/{guild_id}/role-menus")
async def post_role_menus(request: Request, guild_id: str):
    """Post, change, post again or delete one role menu.

    Always answers with JSON: this page needs its script. ``staff`` holds the roles
    that need an extra yes, and ``state`` is how the bot sees the server after it.
    """
    session = websession.read(request)
    user_id = _actor_id(request)
    if user_id is None or await _find_guild(session, guild_id) is None:
        return JSONResponse(
            {"ok": False, "message": "You are signed out. Sign in again."},
            status_code=403,
        )
    form = await _form(request)
    refused = _edit_refused(request, session, form.get("csrf_token"))
    if refused is not None:
        return JSONResponse({"ok": False, "message": refused["message"]})
    payload: dict[str, Any] = {"guild_id": int(guild_id), "user_id": user_id}
    payload.update(
        {k: form[k] for k in ("menu", "do", "channel_id", "revision") if form.get(k)}
    )
    try:
        if not form.get("do"):
            payload["draft"] = json.loads(form.get("draft") or "")
            payload["allow"] = json.loads(form.get("allow") or "[]")
            if not form.get("menu") and form.get("seen_menus"):
                payload["seen_menus"] = json.loads(form["seen_menus"])
            if form.get("menu"):
                payload["original"] = json.loads(form.get("original") or "null")
    except ValueError:
        return JSONResponse(
            {"ok": False, "message": "Not saved: reload the page and try again."},
        )
    status, body = await control_client.post(
        "/control/role-menus", payload, seconds=_ROLE_MENU_SECONDS
    )
    ok = status == 200 and bool(body.get("ok"))
    state = await _fetch_role_menus(int(guild_id), user_id)
    if ok:
        message = str(body.get("words") or "Saved.")
        if state is None:
            message += " The latest menus could not be loaded. Reload the page."
    elif status >= 500:
        message = "Not confirmed. Reload and check your menus before trying again."
    else:
        message = _plain_error(status, str(body.get("error") or ""))
    return JSONResponse(
        {
            "ok": ok,
            "message": message,
            "url": body.get("url") or "",
            "menu": body.get("menu") or "",
            "reached": body.get("reached", True),
            "staff": body.get("staff") or [],
            "assigned": body.get("assigned") or {},
            "state": state,
        },
    )


#: The headings of the history page, by the bot's own key.
_HISTORY_TOPICS = {
    "filters": "Filters",
    "features": "Features and channels",
    "settings": "Settings",
    "ai": "AI",
}


def _history_page(
    request: Request,
    *,
    guild: dict[str, Any],
    authority: dict[str, Any] | None,
    history: dict[str, Any] | None,
    **extra: Any,
) -> Response:
    """Who changed what, the same for a real server and for the demo one."""
    return templates.TemplateResponse(
        request,
        "history.html",
        {
            "data": load_data(),
            "page": "admin",
            "guild": guild,
            "authority": authority,
            "history": history,
            "topics": _HISTORY_TOPICS,
            "script_version": int(HISTORY_JS.stat().st_mtime),
            **extra,
        },
    )


@app.get("/assets/history.js")
def history_script() -> FileResponse:
    """The script of the history page: times in the reader's own zone, days as headings."""
    return FileResponse(
        HISTORY_JS,
        media_type="text/javascript",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.get("/demo/history", response_class=HTMLResponse)
def demo_history(request: Request):
    """The history of the made-up server."""
    demo = json.loads(DEMO_FILE.read_text(encoding="utf-8"))
    topic = request.query_params.get("topic", "")
    history = dict(demo["history"])
    if topic in _HISTORY_TOPICS:
        history["entries"] = [e for e in history["entries"] if e["topic"] == topic]
    return _history_page(
        request,
        guild=demo["guild"],
        authority={"guild_found": True, "member_found": True, "is_admin": True},
        history=history,
        control_configured=True,
        csrf_token="",
        demo=True,
        page="demo",
        topic=topic,
        who="",
        ask=None,
        flash=None,
    )


async def _show_history(
    request: Request,
    guild_id: str,
    session: dict[str, Any],
    *,
    ask: dict[str, Any] | None = None,
    query: dict[str, str],
) -> Response:
    user = session.get("user")
    guild = await _find_guild(session, guild_id) if user else None
    if user is None or guild is None:
        return RedirectResponse("/admin", status_code=302)
    wanted = {k: query.get(k, "") for k in ("topic", "who", "older")}
    authority = history = None
    if control_client.is_configured():
        ids = {"guild_id": int(guild_id), "user_id": int(user["id"])}
        authority = await control_client.get_authority(*ids.values())
        if authority and authority.get("is_admin"):
            status, body = await control_client.get(
                "/control/history", {**ids, **{k: v for k, v in wanted.items() if v}}
            )
            history = body if status == 200 and body.get("ok") else None
    resp = _history_page(
        request,
        guild=guild,
        authority=authority,
        history=history,
        control_configured=control_client.is_configured(),
        csrf_token=_ensure_csrf(session),
        ask=ask,
        flash=session.pop("flash", None),
        **wanted,
    )
    websession.write(resp, session)
    return resp


@app.get("/admin/{guild_id}/history", response_class=HTMLResponse)
async def admin_history(request: Request, guild_id: str):
    """Who changed what in one server, with a way back."""
    session = websession.read(request)
    return await _show_history(
        request, guild_id, session, query=dict(request.query_params)
    )


@app.post("/admin/{guild_id}/history")
async def post_history(request: Request, guild_id: str):
    """Put one change back. The bot decides; when it says "changed since", we ask."""
    session = websession.read(request)
    user_id = _actor_id(request)
    if user_id is None or await _find_guild(session, guild_id) is None:
        return RedirectResponse("/admin", status_code=303)
    form = await _form(request)
    query = {k: form.get(k, "") for k in ("topic", "who", "older")}
    flash = _edit_refused(request, session, form.get("csrf_token"))
    if flash is None:
        payload = {
            "guild_id": int(guild_id),
            "user_id": user_id,
            "id": form.get("id", ""),
        }
        if form.get("seen"):
            payload["seen"] = form["seen"]
        status, body = await control_client.post("/control/history/undo", payload)
        if status == 409:
            ask = {
                "id": payload["id"],
                **{k: body.get(k) for k in ("now", "seen", "who", "at")},
            }
            return await _show_history(request, guild_id, session, ask=ask, query=query)
        if status == 200 and body.get("ok"):
            back = "; ".join(
                f"{c['name']}: {c['after']}" if c["name"] else c["after"]
                for c in body.get("changes") or []
            )
            message = f"Put back. {body.get('title', '')}" + (
                f": {back}." if back else "."
            )
            flash = {"ok": True, "status": 200, "message": message}
            if body.get("warning"):
                flash = {"ok": False, "status": 200, "message": str(body["warning"])}
        elif status >= 500:
            flash = {
                "ok": False,
                "status": status,
                "message": "Not confirmed. Look below whether it was put back.",
            }
        else:
            flash = {
                "ok": False,
                "status": status,
                "message": _plain_error(status, str(body.get("error") or "")),
            }
    session["flash"] = flash
    kept = urlencode({k: v for k, v in query.items() if v})
    address = f"/admin/{int(guild_id)}/history" + (f"?{kept}" if kept else "")
    resp = RedirectResponse(address, status_code=303)
    websession.write(resp, session)
    return resp


# The overview is part of the server page now; old links to it still arrive.
@app.get("/admin/{guild_id}/overview", response_class=HTMLResponse)
@app.get("/admin/{guild_id}", response_class=HTMLResponse)
async def admin_guild(request: Request, guild_id: str):
    """The per-guild editor — settings, help appearance, and cog routing."""
    return await _admin_page(request, guild_id, "admin_guild.html")


@app.get("/admin/{guild_id}/setup", response_class=HTMLResponse)
async def admin_setup(request: Request, guild_id: str):
    """The first setup, one step at a time. It saves through the same addresses."""
    return await _admin_page(request, guild_id, "setup.html")


async def _admin_page(request: Request, guild_id: str, template: str) -> Response:
    """One page about one server, with what the bot says about it now."""
    session = websession.read(request)
    user = session.get("user")
    if user is None:
        return RedirectResponse("/admin", status_code=302)
    guild = await _find_guild(session, guild_id)
    if guild is None:
        session["flash"] = {
            "ok": False,
            "status": 404,
            "message": "That server is not in your list. If you became an "
            "administrator just now, sign out and in again.",
        }
        away = RedirectResponse("/admin", status_code=302)
        websession.write(away, session)
        return away
    authority = None
    current: dict[str, Any] = _blank_current()
    if control_client.is_configured():
        authority = await control_client.get_authority(int(guild_id), int(user["id"]))
        # Live current state (see-then-change) — only when the bot says you're an
        # admin here; otherwise the reads would 403 and the editors stay blind.
        if authority and authority.get("is_admin"):
            current = await _fetch_current_state(int(guild_id), int(user["id"]))
    flash = session.pop("flash", None)
    resp = _guild_page(
        request,
        guild=guild,
        authority=authority,
        current=current,
        control_configured=control_client.is_configured(),
        csrf_token=_ensure_csrf(session),
        flash=flash,
        template=template,
    )
    # Always persist: the CSRF token (minted above) must survive to the POST, and
    # any popped flash is consumed here.
    websession.write(resp, session)
    return resp


def _edit_refused(
    request: Request,
    session: dict[str, Any],
    csrf_token: str | None,
) -> dict[str, Any] | None:
    """Why a change may not go to the bot (stale form, too fast), or ``None``."""
    if not _csrf_ok(session, csrf_token):
        return {
            "ok": False,
            "status": 400,
            "message": "Your session expired or the form was stale. Reload the page and try again.",
        }
    actor_key = str((session.get("user") or {}).get("id") or _client_ip(request))
    if not _EDIT_LIMITER.allow(actor_key):
        return {
            "ok": False,
            "status": 429,
            "message": "Too many changes too quickly. Slow down a moment.",
        }
    return None


async def _edit(
    request: Request,
    guild_id: str,
    path: str,
    payload: dict[str, Any],
    csrf_token: str | None,
    part: str,
    *,
    limit: str = "",
    nothing: bool = False,
) -> Response:
    """Shared editor POST: session admin + CSRF + rate limit → control API → answer.

    ``limit`` explains a refused value; ``nothing`` means the form holds no change.
    """
    session = websession.read(request)
    if session.get("user") is None or await _find_guild(session, guild_id) is None:
        return RedirectResponse("/admin", status_code=303)
    flash = _edit_refused(request, session, csrf_token)
    if flash is None and nothing:
        flash = {
            "ok": False,
            "status": 400,
            "message": "Nothing to save: fill in what you want to change.",
        }
    if flash is None:
        flash = await _control_flash(path, payload, limit)
    # The page's own script asks for JSON and shows the answer next to the button, so
    # nobody loses their place. Without script the form comes back with the message.
    if "application/json" in request.headers.get("accept", ""):
        answer = {"ok": flash["ok"], "message": flash["message"]}
        for key in ("saved", "uncertain"):
            if flash.get(key):
                answer[key] = True
        return JSONResponse(answer)
    session["flash"] = flash
    resp = RedirectResponse(f"/admin/{int(guild_id)}#{part}", status_code=303)
    websession.write(resp, session)
    return resp


def _actor_id(request: Request) -> int | None:
    user = websession.read(request).get("user")
    try:
        return int(user["id"]) if user else None
    except (KeyError, TypeError, ValueError):
        return None


@app.post("/admin/{guild_id}/settings")
async def post_setting(request: Request, guild_id: str):
    """Edit one setting → POST /control/settings (the bot capability-gates it).

    A channel that a feature posts in is kept elsewhere in the bot: ``slot`` says so.
    """
    form = await _form(request)
    payload = {
        "guild_id": int(guild_id),
        "user_id": _actor_id(request),
        "subsystem": form.get("subsystem", "").strip(),
        "name": form.get("name", "").strip(),
        "value": form.get("value", "").strip(),
    }
    return await _edit(
        request,
        guild_id,
        "/control/channel" if form.get("slot") else "/control/settings",
        payload,
        form.get("csrf_token"),
        "features",
        limit=plain.limit(payload["subsystem"], payload["name"]),
    )


@app.post("/admin/{guild_id}/help/overlay")
async def post_help_overlay(request: Request, guild_id: str):
    """Hide / rename / re-describe a Help entity → POST /control/help/overlay.

    ``undo`` puts one part back: ``null`` means "as the bot has it".
    """
    form = await _form(request)
    kind, _, key = form.get("entity", "").partition(":")
    payload: dict[str, Any] = {
        "guild_id": int(guild_id),
        "user_id": _actor_id(request),
        "entity_kind": kind.strip(),
        "entity_key": key.strip(),
    }
    # Only forward what the user actually filled in (blank = untouched): a rename
    # must not make a hidden entry visible again.
    change: dict[str, Any] = {}
    if form.get("undo"):
        change = dict.fromkeys(("display_hidden", "display_name", "description"))
    else:
        if form.get("visible") in ("show", "hide"):
            change["display_hidden"] = form["visible"] == "hide"
        for field in ("display_name", "description"):
            if form.get(field, "").strip():
                change[field] = form[field].strip()
    payload.update(change)
    return await _edit(
        request,
        guild_id,
        "/control/help/overlay",
        payload,
        form.get("csrf_token"),
        "help",
        nothing=not change,
    )


@app.post("/admin/{guild_id}/help/reset")
async def post_help_reset(request: Request, guild_id: str):
    """Put every part of the Help menu back → POST /control/help/reset."""
    form = await _form(request)
    return await _edit(
        request,
        guild_id,
        "/control/help/reset",
        {"guild_id": int(guild_id), "user_id": _actor_id(request)},
        form.get("csrf_token"),
        "help",
    )


@app.post("/admin/{guild_id}/help/home")
async def post_help_home(request: Request, guild_id: str):
    """Edit the Help Home message → POST /control/help/home."""
    form = await _form(request)
    payload: dict[str, Any] = {
        "guild_id": int(guild_id),
        "user_id": _actor_id(request),
    }
    # Both fields show what is there now, so an emptied one asks for the usual text.
    fields = [field for field in ("title", "body") if field in form]
    for field in fields:
        payload[field] = form[field].strip() or None
    return await _edit(
        request,
        guild_id,
        "/control/help/home",
        payload,
        form.get("csrf_token"),
        "help",
        nothing=not fields,
    )


@app.post("/admin/{guild_id}/feature")
async def post_feature(request: Request, guild_id: str):
    """The one switch of a feature → POST /control/feature (the bot knows which)."""
    form = await _form(request)
    payload = {
        "guild_id": int(guild_id),
        "user_id": _actor_id(request),
        "feature": form.get("feature", "").strip(),
        "enabled": form.get("enabled") == "enabled",
    }
    return await _edit(
        request,
        guild_id,
        "/control/feature",
        payload,
        form.get("csrf_token"),
        "features",
    )


@app.post("/admin/{guild_id}/routing")
async def post_routing(request: Request, guild_id: str):
    """Enable / disable a cog for the guild → POST /control/routing."""
    form = await _form(request)
    payload = {
        "guild_id": int(guild_id),
        "user_id": _actor_id(request),
        "cog_name": form.get("cog_name", "").strip(),
        "enabled": form.get("enabled") == "enabled",
        "scope_type": "guild",
    }
    return await _edit(
        request,
        guild_id,
        "/control/routing",
        payload,
        form.get("csrf_token"),
        "features",
    )
