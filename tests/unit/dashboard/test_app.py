"""Smoke test for the dashboard FastAPI app.

Skipped automatically when the dashboard's web dependencies are not installed
(CI installs only the bot's ``requirements.txt``), so this never reddens CI; run
it locally after ``pip install -r dashboard/requirements.txt httpx``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")  # Starlette's TestClient transport

from fastapi.testclient import TestClient  # noqa: E402
from tests.support.web_app_loader import load_web_app  # noqa: E402

_REPO_ROOT = Path(__file__).resolve().parents[3]
_APP = _REPO_ROOT / "dashboard" / "app.py"

# Put the dashboard dir on sys.path so we can mint a valid signed session cookie
# (the same websession module the app uses → the signature verifies).
if str(_APP.parent) not in sys.path:
    sys.path.insert(0, str(_APP.parent))
import websession  # noqa: E402

_TEST_CSRF = "test-csrf-token"


def _login_cookie(user_id="42", guild_id="111", guild_name="My Server"):
    """A signed session cookie for a user who administers one guild.

    Carries a known ``csrf`` token so POST tests can submit a matching
    ``csrf_token`` field (the R3 CSRF check); GET tests are unaffected.
    """
    session = {
        "user": {"id": user_id, "username": "owner", "global_name": "Owner"},
        "guilds": [{"id": guild_id, "name": guild_name, "owner": True}],
        "csrf": _TEST_CSRF,
    }
    return {websession.COOKIE_NAME: websession.encode(session)}


@pytest.fixture(scope="module")
def app_module():
    return load_web_app(_APP, "dashboard_app_ut")


@pytest.fixture
def client(app_module):
    # Function-scoped so every test starts with a clean cookie jar. httpx >=0.28
    # persists per-request ``cookies=`` into the client's jar (older httpx treated
    # them as ephemeral); a module-scoped client therefore leaked an earlier test's
    # login cookie into the later "requires login" assertions, which then saw a
    # logged-in session and returned 200 instead of the expected /admin redirect.
    # The expensive step (importing the app) stays module-scoped via ``app_module``;
    # constructing a TestClient around it is cheap.
    return TestClient(app_module.app)


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/status",
        "/functions",
        "/games",
        "/commands",
        "/aliases",
        "/settings",
        "/access",
        "/ideas",
        "/bugs",
        "/updates",
        "/env",
    ],
)
def test_pages_render(client, path):
    resp = client.get(path)
    assert resp.status_code == 200
    assert "SuperBot" in resp.text


def test_games_page_shows_player_subsystems(client):
    resp = client.get("/games")
    assert resp.status_code == 200
    assert "Games &amp; economy" in resp.text or "Games & economy" in resp.text


def test_aliases_page_renders_suggestion_form(client):
    resp = client.get("/aliases")
    assert resp.status_code == 200
    # The form + the embedded collision data the JS needs.
    assert "Suggest a command alias" in resp.text
    assert 'id="taken-data"' in resp.text
    assert 'id="cmd-list"' in resp.text


def test_commands_page_has_manage_surface(client):
    resp = client.get("/commands")
    assert resp.status_code == 200
    # A Manage button (on every command and cog) + the slide-over panel.
    assert "manage-btn" in resp.text
    assert "Manage" in resp.text
    assert 'id="drawer"' in resp.text
    # The embedded data the drawer's JS needs: collision map, synonyms, routable.
    assert 'id="taken-data"' in resp.text
    assert 'id="syn-data"' in resp.text
    assert 'id="routable-data"' in resp.text
    # Cog-level routing framing (Q-0160) front-ending the audited seam.
    assert "command_routing.set_policy" in resp.text
    # Manage buttons carry per-command data attributes for the drawer.
    assert 'data-kind="command"' in resp.text
    # Acronym-aware cog->subsystem join: BTD6Cog now resolves to ``btd6``.
    assert 'data-subsystem="btd6"' in resp.text


def test_settings_page_lists_a_known_key(client):
    resp = client.get("/settings")
    assert resp.status_code == 200
    # A known setting constant + the read-only "key names only" framing.
    assert "WARN_THRESHOLD" in resp.text
    assert "key names" in resp.text


def test_access_page_shows_tier_ladder_and_visibility_caveat(client):
    resp = client.get("/access")
    assert resp.status_code == 200
    # The ladder + the visibility-is-not-execution caveat.
    assert "administrator" in resp.text
    assert "not</strong> permission to execute" in resp.text


def test_env_page_shows_usage_map_without_values(client):
    resp = client.get("/env")
    assert resp.status_code == 200
    # Surfaces a known required var name and the read-only disclaimer.
    assert "DATABASE_URL" in resp.text
    assert "never a value" in resp.text


def test_status_page_shows_build_and_health(client):
    resp = client.get("/status")
    assert resp.status_code == 200
    # The headline sections of the status surface.
    assert "Deployed build" in resp.text
    assert "Bug health" in resp.text
    assert "Inventory" in resp.text


def test_healthz_ok(client):
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


# ---------------------------------------------------------------------------
# Control panel — dormant-by-default (no OAuth / control env in the test)
# ---------------------------------------------------------------------------


def test_admin_dormant_shows_setup_instructions(client):
    resp = client.get("/admin")
    assert resp.status_code == 200
    # With OAuth unconfigured, /admin explains how to switch the panel on.
    assert "Login isn't set up yet" in resp.text
    assert "DISCORD_OAUTH_CLIENT_ID" in resp.text
    assert "CONTROL_API_TOKEN" in resp.text


def test_nav_has_no_signin_button_when_dormant(client):
    # login_enabled is False → the nav offers "Control panel", never "Sign in".
    resp = client.get("/")
    assert resp.status_code == 200
    assert "Sign in with Discord" not in resp.text
    assert "Control panel" in resp.text


def test_auth_login_redirects_to_admin_when_dormant(client):
    resp = client.get("/auth/login", follow_redirects=False)
    assert resp.status_code in (302, 307)
    assert resp.headers["location"] == "/admin"


def test_auth_logout_clears_and_redirects_home(client):
    resp = client.get("/auth/logout", follow_redirects=False)
    assert resp.status_code in (302, 307)
    assert resp.headers["location"] == "/"


def test_admin_guild_requires_login(client):
    # Not signed in → the per-guild editor bounces back to /admin.
    resp = client.get("/admin/123456789", follow_redirects=False)
    assert resp.status_code in (302, 307)
    assert resp.headers["location"] == "/admin"


def test_admin_guild_post_requires_login(client):
    # A write attempt without a session is rejected (redirect, no control call).
    resp = client.post(
        "/admin/123456789/settings",
        data={"subsystem": "moderation", "name": "warn_threshold", "value": "3"},
        follow_redirects=False,
    )
    assert resp.status_code in (302, 303, 307)
    assert resp.headers["location"] == "/admin"


# ---------------------------------------------------------------------------
# Control panel — logged-in (signed session cookie) — verifies the editor page
# ---------------------------------------------------------------------------


def test_admin_home_shows_guilds_when_logged_in(client):
    resp = client.get("/admin", cookies=_login_cookie())
    assert resp.status_code == 200
    assert "Servers you administer" in resp.text
    assert "My Server" in resp.text


@pytest.mark.parametrize("path", ["/admin", "/me"])
@pytest.mark.parametrize("has_servers", [True, False])
def test_refresh_server_list_uses_existing_discord_login(
    client, app_module, monkeypatch, path, has_servers
):
    monkeypatch.setattr(app_module.auth, "is_configured", lambda: True)
    cookie = _login_cookie()
    if not has_servers:
        cookie = {
            websession.COOKIE_NAME: websession.encode(
                {"user": {"id": "42", "username": "owner"}, "guilds": []}
            )
        }
    page = client.get(path, cookies=cookie)
    assert page.status_code == 200
    assert 'href="/auth/login"' in page.text
    assert "Refresh my servers with Discord" in page.text
    assert ("My Server" in page.text) == has_servers


def test_admin_guild_editor_renders_all_sections(client):
    # The big template: all three editors must render without a Jinja error.
    resp = client.get("/admin/111", cookies=_login_cookie())
    assert resp.status_code == 200
    assert "My Server" in resp.text
    # Not connected to the bot: it says so and offers nothing to change.
    assert "<form" not in resp.text
    assert "CONTROL_API_TOKEN" in resp.text


def test_admin_guild_see_then_change_renders_current_values(client, monkeypatch):
    # When the bot control API answers (configured + admin), the editor renders
    # live current values instead of the blind forms (Phase E "see-then-change").
    from unittest.mock import AsyncMock

    import control_client

    monkeypatch.setattr(control_client, "is_configured", lambda: True)
    monkeypatch.setattr(
        control_client,
        "get_authority",
        AsyncMock(
            return_value={
                "guild_found": True,
                "member_found": True,
                "is_admin": True,
                "tier": "administrator",
            },
        ),
    )

    async def fake_get(path, params=None):
        if path == "/control/settings/current":
            return 200, {
                "ok": True,
                "subsystems": {
                    "moderation": [
                        {
                            "name": "warn_threshold",
                            "settings_key": "WARN_THRESHOLD",
                            "value": 3,
                            "default": 3,
                            "provenance": "default",
                            "valid": True,
                            "value_type": "int",
                            "hint": "warnings before action",
                            "allowed_values": [],
                            "capability_required": "",
                        },
                    ],
                },
            }
        if path == "/control/help/overlay":
            return 200, {"ok": True, "rows": [], "home": None}
        if path == "/control/help/catalogue":
            return 200, {"ok": True, "hubs": [], "subsystems": []}
        if path == "/control/routing":
            return 200, {
                "ok": True,
                "rows": [
                    {
                        "scope_type": "guild",
                        "scope_id": None,
                        "cog_name": "MiningCog",
                        "enabled": False,
                    },
                ],
                "off": {"mining": "mining", "blackjack": "games"},
                "parts_off": ["BTD6OpsCog"],
                "always_on": ["settings"],
                "groups": ["games"],
            }
        return 503, {"error": "unexpected path"}

    monkeypatch.setattr(control_client, "get", fake_get)

    resp = client.get("/admin/111", cookies=_login_cookie())
    assert resp.status_code == 200
    # In a server owner's words, not the bot's.
    assert "Warnings before the bot acts" in resp.text
    assert "Warn threshold" not in resp.text
    assert 'action="/admin/111/help/overlay"' in resp.text
    # A switch per feature: off, on, and one that can not be switched off.
    switches = resp.text.split('id="features"')[1].split('id="help"')[0]
    assert 'aria-checked="false" aria-label="Mining"' in " ".join(switches.split())
    assert 'aria-label="Settings"' not in switches
    assert "Off because Games is off." in switches
    # One part switched off on its own has its own way back.
    assert 'value="BTD6OpsCog"' in switches
    assert "warn_threshold" in resp.text  # the live setting is rendered


def test_admin_guild_unknown_guild_redirects(client):
    # Logged in, but the guild isn't in the user's admin set → back to /admin.
    resp = client.get("/admin/999", cookies=_login_cookie(), follow_redirects=False)
    assert resp.status_code in (302, 307)
    assert resp.headers["location"] == "/admin"


# ---------------------------------------------------------------------------
# Phase C — the read workspace (/me, /admin/{guild}/overview, authority preview)
# ---------------------------------------------------------------------------


def test_me_requires_login(client):
    # Not signed in → the personal overview bounces back to /admin (sign-in).
    resp = client.get("/me", follow_redirects=False)
    assert resp.status_code in (302, 307)
    assert resp.headers["location"] == "/admin"


def test_me_overview_lists_servers_when_logged_in(client):
    resp = client.get("/me", cookies=_login_cookie())
    assert resp.status_code == 200
    assert "Servers you administer" in resp.text
    assert "My Server" in resp.text
    assert 'href="/admin/111"' in resp.text


def test_old_overview_address_shows_the_server_page(client):
    resp = client.get("/admin/111/overview", cookies=_login_cookie())
    assert resp.status_code == 200
    assert "My Server" in resp.text


def test_a_voice_channel_can_be_left_out_of_the_log(client):
    import plain

    current = {
        "channels": [{"id": "5", "name": "Lounge", "kind": "voice"}],
        "settings": {
            "logging": [{"name": "ignored_channels", "value": "5"}],
            "automod": [{"name": "exempt_channels", "value": ""}],
        },
    }
    rows = {r["name"]: r for g in plain.setting_groups(current) for r in g["rows"]}
    assert rows["ignored_channels"]["picks"] == [
        {"value": "5", "label": "🔊 Lounge", "chosen": True},
    ]
    assert rows["exempt_channels"]["picks"] == []


def test_server_page_says_so_when_bot_down(client, monkeypatch):
    # Configured, but the bot control API is unreachable (get_authority → None) →
    # the page shows an honest "unavailable" banner, never an error.
    from unittest.mock import AsyncMock

    import control_client

    monkeypatch.setattr(control_client, "is_configured", lambda: True)
    monkeypatch.setattr(control_client, "get_authority", AsyncMock(return_value=None))

    resp = client.get("/admin/111", cookies=_login_cookie())
    assert resp.status_code == 200
    assert "The bot does not answer right now" in resp.text


def test_admin_setting_post_when_logged_in_dormant_control(client):
    # Logged in + valid guild + valid CSRF → the POST is accepted, calls the
    # (dormant) control API, and PRG-redirects back to the editor with a flash.
    resp = client.post(
        "/admin/111/settings",
        data={
            "subsystem": "moderation",
            "name": "warn_threshold",
            "value": "3",
            "csrf_token": _TEST_CSRF,
        },
        cookies=_login_cookie(),
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/admin/111#features"


# ---------------------------------------------------------------------------
# R3 hardening — CSRF + rate limiting
# ---------------------------------------------------------------------------


def test_admin_setting_post_rejects_missing_csrf(client):
    # Logged in but no/blank csrf_token → the edit is refused before any control
    # call; the editor reloads with a "stale form" flash (PRG back to the guild).
    resp = client.post(
        "/admin/111/settings",
        data={"subsystem": "moderation", "name": "warn_threshold", "value": "3"},
        cookies=_login_cookie(),
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert "stale" in resp.text.lower() or "expired" in resp.text.lower()


def test_admin_setting_post_rejects_wrong_csrf(client):
    resp = client.post(
        "/admin/111/settings",
        data={
            "subsystem": "moderation",
            "name": "warn_threshold",
            "value": "3",
            "csrf_token": "not-the-session-token",
        },
        cookies=_login_cookie(),
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert "stale" in resp.text.lower() or "expired" in resp.text.lower()


def test_admin_edit_is_rate_limited(client, monkeypatch):
    # Exceeding the per-user edit budget yields a "slow down" flash, not a control call.
    appmod = sys.modules["dashboard_app_ut"]
    appmod._EDIT_LIMITER.reset()
    monkeypatch.setattr(appmod._EDIT_LIMITER, "max_events", 1)
    data = {
        "subsystem": "moderation",
        "name": "warn_threshold",
        "value": "3",
        "csrf_token": _TEST_CSRF,
    }
    first = client.post(
        "/admin/111/settings", data=data, cookies=_login_cookie(), follow_redirects=False
    )
    assert first.status_code == 303  # within budget
    second = client.post(
        "/admin/111/settings", data=data, cookies=_login_cookie(), follow_redirects=True
    )
    assert second.status_code == 200
    assert "too many" in second.text.lower() or "slow down" in second.text.lower()
    appmod._EDIT_LIMITER.reset()


@pytest.mark.parametrize(
    ("visible", "expected"),
    [("", {}), ("show", {"display_hidden": False}), ("hide", {"display_hidden": True})],
)
def test_a_rename_leaves_a_hidden_help_entry_hidden(client, monkeypatch, visible, expected):
    from unittest.mock import AsyncMock

    import control_client

    post = AsyncMock(return_value=(200, {"ok": True}))
    monkeypatch.setattr(control_client, "post", post)
    client.post(
        "/admin/111/help/overlay",
        data={
            "entity": "hub:games",
            "display_name": "Play",
            "visible": visible,
            "csrf_token": _TEST_CSRF,
        },
        cookies=_login_cookie(),
        follow_redirects=False,
    )
    path, payload = post.await_args.args
    assert path == "/control/help/overlay"
    payload.pop("user_id")
    assert payload == {
        "guild_id": 111,
        "entity_kind": "hub",
        "entity_key": "games",
        "display_name": "Play",
        **expected,
    }


@pytest.mark.parametrize(
    "path",
    ["/", "/functions", "/commands", "/games", "/settings", "/updates", "/status"]
    + ["/bugs", "/ideas", "/aliases", "/access", "/env", "/reviews", "/admin"],
)
def test_every_page_works_without_data(client, app_module, monkeypatch, path):
    monkeypatch.setattr(app_module, "load_data", lambda: dict(app_module._EMPTY))
    assert client.get(path).status_code == 200


# ---------------------------------------------------------------------------
# The settings in plain words, the demo server, and saving in place
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def demo():
    path = Path(__file__).resolve().parents[3] / "dashboard" / "data" / "demo.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _live(monkeypatch, demo, posted=None):
    """A bot that answers what the demo server would."""
    import control_client

    answers = {
        "/control/settings/current": {
            "subsystems": demo["settings"],
            "channels": demo["channels"],
            "roles": demo["roles"],
        },
        "/control/help/overlay": {"rows": [], "home": None},
        "/control/help/catalogue": demo["help_catalogue"],
        "/control/routing": demo["routing"],
    }

    async def get(path, params=None):
        return 200, {"ok": True, **answers[path]}

    async def authority(guild_id, user_id):
        return {"guild_found": True, "member_found": True, "is_admin": True}

    async def post(path, payload):
        posted.append((path, payload))
        return 200, {"ok": True}

    monkeypatch.setattr(control_client, "is_configured", lambda: True)
    monkeypatch.setattr(control_client, "get", get)
    monkeypatch.setattr(control_client, "get_authority", authority)
    monkeypatch.setattr(control_client, "post", post)


def test_every_setting_of_the_bot_has_plain_words(app_module, demo):
    ours = {
        (key, name)
        for key, group in app_module.plain.PLAIN.items()
        for name in group["settings"]
    }
    bots = {(key, s["name"]) for key, items in demo["settings"].items() for s in items}
    assert bots == ours, "keep dashboard/data/plain_settings.json in step with the bot"


def test_plain_words_name_every_choice(app_module, demo):
    # The AI's own names (providers) are names; every other choice gets a word.
    for group in app_module.plain.setting_groups(demo):
        for row in group["rows"]:
            if row["kind"] == "choice" and group["key"] != "ai":
                assert all(p["label"] != p["value"] for p in row["picks"]), row["id"]


def test_channels_and_roles_are_picked_by_name(app_module, demo):
    rows = {
        r["id"]: r for g in app_module.plain.setting_groups(demo) for r in g["rows"]
    }
    welcome = rows["welcome-channel"]
    assert [p["label"] for p in welcome["picks"] if p["chosen"]] == ["# welcome"]
    assert not any("Member count" in p["label"] for p in welcome["picks"])
    assert any("Member count" in p["label"] for p in rows["counters-total_channel"]["picks"])
    assert rows["automod-exempt_roles"]["kind"] == "roles"


def test_a_deleted_channel_stays_visible_until_changed(app_module):
    current = {
        "settings": {
            "welcome": [
                {"name": "channel", "value": "9", "input_hint": "channel", "value_type": "str"},
            ],
        },
        "channels": [{"id": "1", "name": "general", "kind": "text"}],
    }
    (row,) = app_module.plain.setting_groups(current)[0]["rows"]
    assert [p["label"] for p in row["picks"] if p["chosen"]] == ["No longer there (9)"]


def test_attention_names_what_can_not_work(app_module, demo):
    assert [a["id"] for a in app_module.plain.attention(demo)] == ["security-alert_channel"]
    broken = {
        "settings": {
            "moderation": [{"name": "warn_threshold", "value": 3, "valid": False}],
        },
    }
    (one,) = app_module.plain.attention(broken)
    assert "Warnings before the bot acts" in one["text"]
    assert app_module.plain.attention({}) == []


@pytest.mark.parametrize(("provenance", "lines"), [("default", 0), ("legacy_kv", 1)])
def test_attention_skips_a_feature_nobody_touched(app_module, provenance, lines):
    counters = [
        {"name": "enabled", "value": True, "valid": True, "provenance": provenance},
        {"name": "total_channel", "value": "", "valid": True},
    ]
    found = app_module.plain.attention({"settings": {"counters": counters}})
    assert len(found) == lines


def test_demo_server_needs_no_login_and_says_it_is_made_up(client, demo):
    resp = client.get("/demo")
    assert resp.status_code == 200
    assert "made-up server" in resp.text
    assert "data-demo" in resp.text
    assert "Needs your attention" in resp.text
    for name in ("Welcome channel", "Automatic filters", "Warnings before the bot acts"):
        assert name in resp.text


def test_visitors_are_not_sent_to_builder_pages(client):
    for path in ("/", "/admin", "/demo"):
        page = client.get(path).text
        for hidden in ('href="/env"', 'href="/bugs"', 'href="/ideas"', 'href="/status"'):
            assert hidden not in page, (path, hidden)


def test_link_back_to_the_public_site(client, monkeypatch):
    monkeypatch.setenv("BOTSITE_URL", "https://bot.example/")
    page = client.get("/").text
    assert 'href="https://bot.example"' in page
    assert 'href="https://bot.example/#/commands"' in page


def _csrf_of(client):
    page = client.get("/admin/111", cookies=_login_cookie())
    token = page.text.split('name="csrf_token" value="')[1].split('"')[0]
    return token, {"sb_session": page.cookies["sb_session"]}


def test_saving_answers_the_page_in_place(client, monkeypatch, demo):
    posted = []
    _live(monkeypatch, demo, posted)
    token, cookies = _csrf_of(client)
    resp = client.post(
        "/admin/111/settings",
        content=f"csrf_token={token}&subsystem=automod&name=exempt_roles"
        "&picked=&picked=202&picked=203",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        },
        cookies=cookies,
        follow_redirects=False,
    )
    assert resp.status_code == 200
    assert resp.json()["ok"] is True
    ((path, payload),) = posted
    assert path == "/control/settings"
    assert payload["value"] == "202,203"  # several roles are one setting


def test_a_stale_form_is_refused_in_place_too(client, monkeypatch, demo):
    posted = []
    _live(monkeypatch, demo, posted)
    resp = client.post(
        "/admin/111/settings",
        content="csrf_token=wrong&subsystem=xp&name=xp_min&value=1",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        },
        cookies=_login_cookie(),
    )
    assert resp.json()["ok"] is False
    assert posted == []


def test_stylesheet_is_built_from_todays_templates(client):
    from scripts.build_dashboard_css import TARGET, fingerprint

    first_line = TARGET.read_text(encoding="utf-8").splitlines()[0]
    assert fingerprint() in first_line, "run python3.10 scripts/build_dashboard_css.py"
    assert client.get("/assets/app.css").headers["content-type"].startswith("text/css")


def test_a_background_made_for_the_server_is_shown_as_chosen(app_module):
    picks = app_module.plain._picks({"allowed_values": ["auto", "sky"], "value": "own:9"}, "choice", {}, {})
    assert [p["value"] for p in picks if p["chosen"]] == ["own:9"]
    picks = app_module.plain._picks({"allowed_values": ["auto", "sky"], "value": "sky"}, "choice", {}, {})
    assert [p["value"] for p in picks] == ["auto", "sky"]


# ---------------------------------------------------------------------------
# The first setup, and the channels a feature posts in
# ---------------------------------------------------------------------------


def test_the_setup_shows_every_step_and_opens_in_the_demo(client):
    page = client.get("/demo/setup")
    assert page.status_code == 200
    for title in ("Greet new members", "Your staff", "Stop spam", "Keep a log for staff"):
        assert title in page.text
    assert 'data-name="mod_channel" data-slot' in page.text
    assert "/demo/setup" in client.get("/demo").text


def test_setup_steps_know_what_is_done(app_module, demo):
    steps = {
        s["key"]: s
        for s in app_module.plain.setup_steps(app_module.plain.setting_groups(demo))
    }
    assert [k for k, s in steps.items() if s["done"]] == ["welcome", "spam"]
    ticked = {f["id"] for f in steps["log"]["fields"] if f["suggested"]}
    # Reading deleted messages is a privacy choice, so nobody gets it by default.
    assert "logging-messages_enabled" not in ticked
    assert "logging-members_enabled" in ticked
    # What an owner switched off stays off when they come back.
    assert not any(f["suggested"] for f in steps["spam"]["fields"])
    assert app_module.plain.setup_steps([]) == []


def test_every_setup_step_names_settings_that_exist(app_module, demo):
    ids = {r["id"] for g in app_module.plain.setting_groups(demo) for r in g["rows"]}
    for step in app_module.plain._SETUP:
        named = {*step["fields"], *step["needs"], *step["suggest"], *step["turn_on"]}
        assert named <= ids, step["key"]


def test_a_log_without_a_channel_needs_attention(app_module):
    log = [
        {"name": "enabled", "value": True, "valid": True, "provenance": "legacy_kv"},
        {"name": "mod_channel", "value": "", "valid": True, "input_hint": "channel"},
    ]
    found = app_module.plain.attention({"settings": {"logging": log}})
    assert [a["id"] for a in found] == ["logging-mod_channel"]
    log[1]["value"] = "104"
    assert app_module.plain.attention({"settings": {"logging": log}}) == []
    # Who joined goes to a channel of its own, never to the one for punishments.
    log.append({"name": "members_enabled", "value": True, "valid": True})
    log.append({"name": "events_channel", "value": "", "valid": True})
    found = app_module.plain.attention({"settings": {"logging": log}})
    assert [a["id"] for a in found] == ["logging-events_channel"]


def test_a_channel_the_bot_can_not_write_in_says_so(app_module):
    item = {"name": "channel", "value": "", "input_hint": "channel", "value_type": "str"}
    current = {
        "settings": {"welcome": [item]},
        "channels": [{"id": "1", "name": "news", "kind": "text", "posts": False}],
    }
    (row,) = app_module.plain.setting_groups(current)[0]["rows"]
    assert row["picks"][0]["label"] == "# news (SuperBot can not post here)"


@pytest.mark.parametrize(
    ("slot", "asked"),
    [("&slot=1", "/control/channel"), ("", "/control/settings")],
)
def test_a_channel_slot_goes_to_its_own_address(client, monkeypatch, demo, slot, asked):
    posted = []
    _live(monkeypatch, demo, posted)
    token, cookies = _csrf_of(client)
    client.post(
        "/admin/111/settings",
        content=f"csrf_token={token}&subsystem=logging&name=mod_channel&value=104{slot}",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        },
        cookies=cookies,
    )
    ((path, payload),) = posted
    assert path == asked
    assert (payload["name"], payload["value"]) == ("mod_channel", "104")


def test_the_setup_of_a_real_server_needs_a_login(client, monkeypatch, demo):
    away = client.get("/admin/111/setup", follow_redirects=False)
    assert away.headers["location"] == "/admin"
    _live(monkeypatch, demo, [])
    page = client.get("/admin/111/setup", cookies=_login_cookie())
    assert 'data-save="/admin/111/settings"' in page.text


def _send(client, monkeypatch, path, data, answer=(200, {"ok": True})):
    """One form sent by the page's own script; returns (what the bot got, answer)."""
    from unittest.mock import AsyncMock

    import control_client

    post = AsyncMock(return_value=answer)
    monkeypatch.setattr(control_client, "post", post)
    resp = client.post(
        path,
        data={**data, "csrf_token": _TEST_CSRF},
        headers={"Accept": "application/json"},
        cookies=_login_cookie(),
    )
    sent = [(call.args[0], dict(call.args[1])) for call in post.await_args_list]
    for _, payload in sent:
        payload.pop("user_id"), payload.pop("guild_id")
    return sent, resp.json()


def test_emptying_the_first_help_page_asks_for_the_usual_text(client, monkeypatch):
    sent, answer = _send(
        client, monkeypatch, "/admin/111/help/home", {"title": " ", "body": "Hi"}
    )
    assert sent == [("/control/help/home", {"title": None, "body": "Hi"})]
    assert answer["ok"]


def test_a_help_part_can_be_put_back(client, monkeypatch):
    sent, _ = _send(
        client, monkeypatch, "/admin/111/help/overlay", {"entity": "hub:games", "undo": "1"}
    )
    assert sent == [
        (
            "/control/help/overlay",
            {
                "entity_kind": "hub", "entity_key": "games",
                "display_hidden": None, "display_name": None, "description": None,
            },
        )
    ]
    sent, _ = _send(client, monkeypatch, "/admin/111/help/reset", {})
    assert sent == [("/control/help/reset", {})]


def test_an_empty_help_form_does_not_say_saved(client, monkeypatch):
    sent, answer = _send(
        client,
        monkeypatch,
        "/admin/111/help/overlay",
        {"entity": "hub:games", "visible": "", "display_name": "", "description": ""},
    )
    assert sent == []
    assert not answer["ok"] and "Nothing to save" in answer["message"]


def test_putting_everything_back_needs_the_page_token(client, monkeypatch):
    from unittest.mock import AsyncMock

    import control_client

    post = AsyncMock()
    monkeypatch.setattr(control_client, "post", post)
    client.post(
        "/admin/111/help/reset", data={}, cookies=_login_cookie(), follow_redirects=False
    )
    post.assert_not_awaited()


def test_the_page_offers_to_put_each_change_back(client, monkeypatch, demo):
    import control_client

    posted = []
    _live(monkeypatch, demo, posted)
    live = control_client.get
    rows = [
        {
            "entity_kind": "hub", "entity_key": key, "display_hidden": None,
            "display_name": "Fun", "description": None,
        }
        for key in ("games", "economy")
    ]

    async def get(path, params=None):
        if path == "/control/help/overlay":
            return 200, {"ok": True, "rows": rows, "home": None}
        return await live(path, params)

    monkeypatch.setattr(control_client, "get", get)
    page = client.get("/admin/111", cookies=_login_cookie()).text
    assert page.count('name="undo"') == 2
    assert 'action="/admin/111/help/reset"' in page
    # The page's script renews these two parts after a save.
    assert 'id="help-changes"' in page and 'id="setup-card"' in page


@pytest.mark.parametrize(
    ("name", "error", "message"),
    [
        (
            "spam_count",
            "that value is not allowed for this setting",
            "Not saved: that value is not allowed for this setting. From 2 to 50.",
        ),
        (
            "spam_count",
            "you are not allowed to change this here",
            "Not saved: you are not allowed to change this here",
        ),
        (
            "exempt_roles",
            "that value is not allowed for this setting",
            "Not saved: that value is not allowed for this setting",
        ),
    ],
)
def test_a_refused_value_names_its_limit(client, monkeypatch, name, error, message):
    _, answer = _send(
        client,
        monkeypatch,
        "/admin/111/settings",
        {"subsystem": "automod", "name": name, "value": "1000"},
        answer=(400, {"error": error}),
    )
    assert answer["message"] == message


@pytest.mark.parametrize(
    ("key", "extra", "name"),
    [
        ("welcome", {"enabled": True, "join_enabled": True}, "channel"),
        ("security", {"enabled": True}, "alert_channel"),
        ("moderation", {"public_log_actions": "bans"}, "public_log_channel"),
        ("counters", {"enabled": True}, "total_channel"),  # only renames its channel
    ],
)
def test_a_chosen_channel_that_was_closed_needs_attention(app_module, key, extra, name):
    def lines(posts, **values):
        items = [{"name": n, "value": v} for n, v in {**values, name: "1"}.items()]
        channels = [{"id": "1", "name": "news", "kind": "text", "posts": posts}]
        current = {"settings": {key: items}, "channels": channels}
        return [a["text"] for a in app_module.plain.attention(current)]

    assert lines(True, **extra) == []
    assert lines(False) == []  # not switched on: nothing to fix
    found = lines(False, **extra)
    assert len(found) == (0 if key == "counters" else 1)
    assert all("can not post in #news" in text for text in found)


def test_fixed_lists_are_ticked_not_typed(app_module, demo):
    rows = {
        r["id"]: r for g in app_module.plain.setting_groups(demo) for r in g["rows"]
    }
    several = {i for i, r in rows.items() if r["kind"] == "several"}
    assert several == {"moderation-dm_actions", "quiz-topics_off"}
    assert [p["label"] for p in rows["quiz-topics_off"]["picks"]][0] == "General knowledge"


def test_an_unfinished_sign_in_and_an_unlisted_server_say_so(client):
    back = client.get("/auth/callback?error=access_denied&state=x")
    assert "Sign-in was not finished" in back.text
    client.cookies.clear()
    away = client.get("/admin/999", cookies=_login_cookie())
    assert "not in your list" in away.text


# ---------------------------------------------------------------------------
# One switch per feature
# ---------------------------------------------------------------------------


def _features(app_module, demo, *, off=(), **values):
    """The list for the demo server, with other choices."""
    current = json.loads(json.dumps(demo))
    current["routing"]["off"] = dict(off)
    for key, value in values.items():
        name = current["routing"]["switches"][key]
        for row in current["settings"][key]:
            if row["name"] == name:
                row.update(value=value, provenance="legacy_kv")
    groups = app_module.plain.setting_groups(current)
    sections = app_module.plain.features(app_module.load_data()["catalogue"], current, groups)
    return [f for s in sections for f in s["features"]]


def test_every_feature_is_there_once_with_one_switch(app_module, demo):
    found = _features(app_module, demo)
    keys = [f["key"] for f in found]
    assert len(keys) == len(set(keys))
    assert set(demo["settings"]) <= set(keys)
    for feature in found:
        own = demo["routing"]["switches"].get(feature["key"])
        assert own not in {r["name"] for r in feature["rows"]}, feature["key"]


@pytest.mark.parametrize(
    ("key", "value", "off", "on", "says"),
    [
        ("swearjar", True, {}, True, ""),
        ("swearjar", False, {}, False, ""),
        # Its commands are off, and it only works on messages when they are on.
        ("swearjar", True, {"swearjar": "swearjar"}, False, ""),
        # Protection goes on without its commands. Saying "Off" would not be true.
        ("automod", True, {"automod": "automod"}, True, "its commands are off"),
        ("automod", False, {"automod": "automod"}, False, ""),
        ("logging", True, {}, True, "no channel for staff"),
        ("counters", True, {}, True, "No channel is chosen"),
    ],
)
def test_the_switch_says_what_really_happens(app_module, demo, key, value, off, on, says):
    (feature,) = [
        f for f in _features(app_module, demo, off=off, **{key: value}) if f["key"] == key
    ]
    assert feature["on"] is on
    assert says in (feature["fix"] or {"text": ""})["text"]
    assert bool(feature["fix"]) is bool(says)


def test_an_untouched_feature_without_a_channel_is_not_finished(app_module, demo):
    (counters,) = [f for f in _features(app_module, demo) if f["key"] == "counters"]
    assert counters["on"] and counters["fix"]["id"] == "counters-total_channel"


def test_the_switch_goes_to_one_place_in_the_bot(client, monkeypatch, demo):
    posted = []
    _live(monkeypatch, demo, posted)
    token, cookies = _csrf_of(client)
    resp = client.post(
        "/admin/111/feature",
        data={"csrf_token": token, "feature": "swearjar", "enabled": "enabled"},
        headers={"Accept": "application/json"},
        cookies=cookies,
    )
    assert resp.json()["ok"] is True
    ((path, payload),) = posted
    assert path == "/control/feature"
    assert payload == {
        "guild_id": 111,
        "user_id": 42,
        "feature": "swearjar",
        "enabled": True,
    }


# ---------------------------------------------------------------------------
# Servers the bot's owner helps with (Q-0212)
# ---------------------------------------------------------------------------


@pytest.fixture
def helps(monkeypatch, demo):
    """The bot says that user 42 may help in server 777, and nobody else anywhere."""
    from unittest.mock import AsyncMock

    import control_client

    async def get(path, params=None):
        if path == "/control/filters":
            return 200, {"ok": True, **demo["filters"]}
        if path != "/control/servers":
            return 404, {}
        mine = params == {"user_id": 42}
        servers = [{"id": "777", "name": "Friends"}, {"id": "111", "name": "My Server"}]
        return 200, {"ok": True, "servers": servers if mine else []}

    post = AsyncMock(return_value=(200, {"ok": True}))
    authority = {
        "guild_found": True,
        "member_found": True,
        "is_admin": True,
        "as_bot_owner": True,
    }
    monkeypatch.setattr(control_client, "is_configured", lambda: True)
    monkeypatch.setattr(control_client, "get", get)
    monkeypatch.setattr(control_client, "post", post)
    monkeypatch.setattr(control_client, "get_authority", AsyncMock(return_value=authority))
    return post


def test_the_bots_owner_sees_the_servers_they_help_with(client, helps):
    page = client.get("/admin", cookies=_login_cookie()).text
    assert "Other servers with SuperBot" in page and "Friends" in page
    assert page.count("My Server") == 1  # an own server is not in both lists
    client.cookies.clear()
    other = client.get("/admin", cookies=_login_cookie(user_id="43")).text
    assert "Other servers" not in other and "Friends" not in other


def test_a_server_of_others_opens_with_a_reminder(client, helps):
    for page in ("", "/setup", "/channels", "/filters"):
        resp = client.get(f"/admin/777{page}", cookies=_login_cookie(), follow_redirects=False)
        assert resp.status_code == 200, page
    assert "You manage this one as the owner of SuperBot." in resp.text
    client.cookies.clear()
    stranger = client.get(
        "/admin/777", cookies=_login_cookie(user_id="43"), follow_redirects=False
    )
    assert stranger.status_code == 302


def test_a_change_in_a_server_of_others_goes_to_the_bot_only_for_its_owner(client, helps):
    form = {"csrf_token": _TEST_CSRF, "subsystem": "automod", "name": "spam_count", "value": "6"}
    json_please = {"Accept": "application/json"}
    assert client.post(
        "/admin/777/settings", data=form, headers=json_please, cookies=_login_cookie()
    ).json()["ok"]
    helps.assert_awaited_once()
    client.cookies.clear()
    client.post(
        "/admin/777/settings",
        data=form,
        headers=json_please,
        cookies=_login_cookie(user_id="43"),
        follow_redirects=False,
    )
    helps.assert_awaited_once()


def test_a_bot_that_does_not_answer_does_not_hide_the_own_servers(client, monkeypatch):
    import control_client

    async def get(path, params=None):
        return 502, {"error": "away"}

    monkeypatch.setattr(control_client, "is_configured", lambda: True)
    monkeypatch.setattr(control_client, "get", get)
    page = client.get("/admin", cookies=_login_cookie()).text
    assert "My Server" in page and "Other servers" not in page


@pytest.mark.parametrize("guild_found", [True, False])
def test_unconfirmed_membership_offers_retry_without_editing(client, monkeypatch, guild_found):
    from unittest.mock import AsyncMock

    import control_client

    monkeypatch.setattr(control_client, "is_configured", lambda: True)
    monkeypatch.setattr(
        control_client,
        "get_authority",
        AsyncMock(
            return_value={
                "guild_found": guild_found,
                "member_found": False,
                "is_admin": False,
            },
        ),
    )
    get = AsyncMock()
    monkeypatch.setattr(control_client, "get", get)
    resp = client.get("/admin/111", cookies=_login_cookie())
    assert resp.status_code == 200
    assert 'href="">check again</a>' in resp.text
    if guild_found:
        assert "which Discord account" in resp.text
        assert "add it to the server" not in resp.text
    else:
        assert "may still be reconnecting" in resp.text
        assert "SuperBot is not in this server yet" not in resp.text
        assert "If SuperBot isn't a member" in resp.text
    assert "Add it first" not in resp.text
    assert 'action="/admin/111/' not in resp.text
    get.assert_not_awaited()


@pytest.mark.parametrize("wait", [30, 0, None])
def test_server_wait_readback(client, monkeypatch, wait):
    from unittest.mock import AsyncMock

    import control_client

    monkeypatch.setattr(control_client, "is_configured", lambda: True)
    monkeypatch.setattr(
        control_client, "get_authority",
        AsyncMock(return_value={
            "guild_found": True, "member_found": True, "is_admin": True, "tier": "administrator",
        }),
    )
    item = {
        "name": "ai_cooldown_seconds", "settings_key": "ai_cooldown_seconds",
        "value": wait, "default": 15, "value_type": "int", "valid": wait is not None,
        "provenance": "server_policy", "unavailable": wait is None,
    }

    async def get(path, params=None):
        if path == "/control/settings/current":
            return 200, {"ok": True, "subsystems": {"ai": [item]}}
        return 200, {"ok": True, "rows": [], "hubs": [], "subsystems": []}

    monkeypatch.setattr(control_client, "get", get)
    page = client.get("/admin/111", cookies=_login_cookie())
    assert page.status_code == 200
    field = page.text.split('id="ai-ai_cooldown_seconds"', 1)[1].split("</form>", 1)[0]
    if wait is None:
        assert "Server wait unavailable" in field
        assert 'name="value"' not in field
        assert 'type="submit"' not in field
        assert "The usual one is used" not in page.text
    else:
        assert f'value="{wait}"' in field
        assert 'value="15"' not in field
        assert 'type="submit"' in field
