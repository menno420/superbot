"""FastAPI app for the SuperBot public marketing site (the bot site).

The **public** half of the website two-site split
(``docs/planning/website-two-site-split-plan-2026-06-19.md``). It is decoupled from
the bot: it reads only the committed public subset ``botsite/data/site.json``
(produced by ``scripts/export_dashboard_data.py``) and **never imports ``disbot``**.

This module is the **single owner of routing** (plan §5 — P1): it wires *every* route
up front so the parallel back-half units (templates, the submit intake) can fill in
their pieces without touching this file. ``/commands``, ``/features``, ``/changelog`` and
``/status`` were pages of their own; they now lead to the same page of the visitor site.

Secret posture (plan §4.4): this app holds **at most one** secret — the INSERT-only
submissions DSN used by the ``/submit`` intake (mounted from ``botsite/submit.py``,
an empty stub until unit P4). It never holds the GitHub mirror token, the control-API
token, or any OAuth secret. The gated "manage my server" surface is a **separate
service**, not a router mounted here — so this marketing app stays secret-free and the
manager drops in without re-coupling.

Local run::

    pip install -r botsite/requirements.txt
    python3.10 scripts/export_dashboard_data.py --targets site   # (re)generate site.json
    uvicorn botsite.app:app --reload

Deploy: a new Railway service (Root Directory = ``botsite``) — see ``botsite/README.md``.
There is intentionally **no ``static/`` directory** — the repo's ``.gitignore`` ignores
``static/`` (the #970 deploy-crash gotcha); styling is the Tailwind CDN on
``submit.html``.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    RedirectResponse,
    Response,
)

BASE_DIR = Path(__file__).resolve().parent
# The Claude-Design SPA lives here (NOT a static/ dir — that name is gitignored, the
# #970 deploy-crash gotcha). index.html/app.js/app.css are copied verbatim from the
# design handoff (do-not-edit); data.js is generated from site.json.
SITE_DIR = BASE_DIR / "site"
# The program design system + the v2 front-end + the program console (all new
# files — v1's three design-owned files stay untouched).
DS_DIR = BASE_DIR / "ds"
V2_DIR = SITE_DIR / "v2"
CONSOLE_DIR = BASE_DIR / "console"
CONSOLE_JSON = BASE_DIR / "data" / "console.json"

# Which front-end `/` serves: "v2" (default since 2026-12-22) or "v1" (the older
# Claude-Design SPA). v2 is also reachable at /v2.
FRONTEND = os.environ.get("BOTSITE_FRONTEND", "v2").strip().lower()

# The app runs both as a package (`botsite.app`, local) and as a top-level module
# (`app:app`, Railway Root Directory = botsite), and the test loads app.py by file
# path. Putting this directory on sys.path lets the sibling modules import
# identically in all three contexts (mirrors the dashboard's proven shim). The
# sibling imports below intentionally follow the shim (E402), so they are isolated
# from the third-party imports above.
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import data_loader  # noqa: E402  - after the sys.path shim above
import site_data  # noqa: E402  - site.json → SPA data.js generator (stdlib-only)
from submit import router as submit_router  # noqa: E402  - after the shim

app = FastAPI(title="SuperBot", docs_url=None, redoc_url=None)


@app.get("/healthz")
def healthz() -> dict[str, str]:
    """Liveness probe (used by Railway)."""
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def index() -> FileResponse:
    """Serve the public site: v2, or v1 with ``BOTSITE_FRONTEND=v1``.

    Both are hash-routed SPAs rendering from ``window.SBDATA`` (``/data.js``), and v2
    references its assets absolutely, so it is identical at ``/`` and ``/v2``.
    """
    if FRONTEND == "v2":
        return FileResponse(V2_DIR / "index.html", media_type="text/html")
    return FileResponse(SITE_DIR / "index.html", media_type="text/html")


@app.get("/app.js")
def spa_js() -> FileResponse:
    """SPA router + views (verbatim design asset)."""
    return FileResponse(SITE_DIR / "app.js", media_type="application/javascript")


@app.get("/app.css")
def spa_css() -> FileResponse:
    """SPA theme (verbatim design asset)."""
    return FileResponse(SITE_DIR / "app.css", media_type="text/css")


@app.get("/data.js")
def spa_data() -> Response:
    """The SPA data layer — generated **live** from the current ``site.json``.

    This is the dynamic seam (owner goal: "all data should dynamically load"): each
    request renders ``window.SBDATA`` from the latest committed ``site.json`` via
    ``site_data``. The committed ``botsite/site/data.js`` is the static fallback for
    opening the prototype as a bare file; in the running service this route wins.
    """
    # DASHBOARD_URL: the control panel's address. Unset, the site explains how to
    # manage the bot inside Discord instead of linking to something offline.
    manage_url = os.environ.get("DASHBOARD_URL", "").strip().rstrip("/")
    js = site_data.render_from_site(data_loader.load_site_data(), manage_url)
    # No long cache: the data tracks each deploy's site.json.
    return Response(
        content=js,
        media_type="application/javascript",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/site-data.json")
def site_data_json() -> Response:
    """The React-SPA data layer — the same public data as ``/data.js``, as pure JSON.

    The migrated React site (``design-system/src/app``) ``fetch()``es this instead of
    parsing the legacy ``window.SBDATA`` script. It returns the
    :func:`site_data.build_prototype_data` shape (``areas`` / ``commands`` / ``games``
    / ``changelog`` / ``status``) plus the ``build`` provenance, public ``counts``, and
    the real ``addUrl`` install link — so the React app needs no second data path and
    its "Add to Discord" CTA resolves. Same public subset, same redaction posture as
    ``/data.js``; ``botsite`` never imports ``disbot``.
    """
    site = data_loader.load_site_data()
    payload = site_data.build_site_data_payload(site, site_data.ADD_TO_DISCORD_URL)
    return Response(
        content=json.dumps(payload, ensure_ascii=False),
        media_type="application/json",
        headers={"Cache-Control": "no-cache"},
    )


# ===========================================================================
# The v2 estate — program design system (/ds, /design), the v2 SPA (/v2), and
# the program console (/console). All explicit FileResponses: app.py stays the
# single owner of routing, and only these named files are ever served.
# ===========================================================================

# Asset name → (absolute path, media type), precomputed from LITERAL names at
# import time so the request parameter never reaches a filesystem path (the
# lookup key is the whole sanitization — a miss is a 404, and the served Path
# object was built from the literal, not from the request).
_V2_ASSETS = {
    name: (V2_DIR / name, media)
    for name, media in (
        ("index.html", "text/html"),
        ("app.js", "application/javascript"),
        ("app.css", "text/css"),
        # What the bot itself drew for the preview chat.
        ("img/rank.png", "image/png"),
        ("img/welcome.jpg", "image/jpeg"),
    )
}
_DS_ASSETS = {
    name: (DS_DIR / name, media)
    for name, media in (
        ("tokens.css", "text/css"),
        ("components.css", "text/css"),
        ("ds.js", "application/javascript"),
        ("styleguide.js", "application/javascript"),
    )
}
_CONSOLE_ASSETS = {
    name: (CONSOLE_DIR / name, media)
    for name, media in (
        ("index.html", "text/html"),
        ("console.js", "application/javascript"),
        ("console.css", "text/css"),
    )
}


@app.get("/v2", response_class=HTMLResponse)
@app.get("/v2/", response_class=HTMLResponse)
def site_v2() -> FileResponse:
    """The v2 front-end shell (always reachable; `/` flips via BOTSITE_FRONTEND)."""
    return FileResponse(V2_DIR / "index.html", media_type="text/html")


@app.get("/v2/{asset:path}")
def v2_asset(asset: str) -> Response:
    """v2 SPA assets (explicit whitelist — no directory serving)."""
    entry = _V2_ASSETS.get(asset)
    if entry is None:
        return Response(status_code=404)
    path, media = entry
    return FileResponse(path, media_type=media)


@app.get("/ds/{asset}")
def ds_asset(asset: str) -> Response:
    """Program design-system assets shared by every program site."""
    entry = _DS_ASSETS.get(asset)
    if entry is None:
        return Response(status_code=404)
    path, media = entry
    return FileResponse(path, media_type=media)


@app.get("/design", response_class=HTMLResponse)
def design_styleguide() -> FileResponse:
    """The living style guide — renders every design-system token + component."""
    return FileResponse(DS_DIR / "styleguide.html", media_type="text/html")


@app.get("/console", response_class=HTMLResponse)
@app.get("/console/", response_class=HTMLResponse)
def console_index() -> FileResponse:
    """The program console — the owner's one-glance page (honest lanes only)."""
    return FileResponse(CONSOLE_DIR / "index.html", media_type="text/html")


@app.get("/console/{asset}")
def console_asset(asset: str) -> Response:
    """Console assets + its data feed (committed console.json, if exported)."""
    if asset == "data.json":
        if CONSOLE_JSON.exists():
            return FileResponse(
                CONSOLE_JSON,
                media_type="application/json",
                headers={"Cache-Control": "no-cache"},
            )
        return JSONResponse(
            {"available": False, "reason": "console.json not exported yet"},
            status_code=404,
        )
    entry = _CONSOLE_ASSETS.get(asset)
    if entry is None:
        return Response(status_code=404)
    path, media = entry
    return FileResponse(path, media_type=media)


# The pages before the visitor site. Old links and search results still use these
# addresses, so they lead to the same page of today.
@app.get("/commands")
@app.get("/features")
@app.get("/changelog")
@app.get("/status")
def old_page(request: Request) -> RedirectResponse:
    """The same page on the visitor site, such as ``/#/commands``."""
    return RedirectResponse(f"/#{request.url.path}", status_code=301)


# /submit — GET form + POST intake. Owned by botsite/submit.py (an empty stub here;
# unit P4 fills it). Mounted up front so app.py stays the single routing owner.
app.include_router(submit_router)
