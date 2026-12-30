"""Tests for the private control API (``disbot/control_api.py``).

Covers the three safety-critical properties of the live-editor foundation:
dormant-by-default, shared-secret auth, and the identity→authority bridge
resolving the live member's tier. Pure-function + handler tests with stubbed
bot/guild/member (mirrors ``test_healthserver.py``).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import web

import control_api

TOKEN = "s3cret-control-token"

# Sentinel: a request whose .json() raises (no/invalid body).
_NO_BODY = object()


# ---------------------------------------------------------------------------
# Stubs
# ---------------------------------------------------------------------------


def _perms(*, administrator=False, manage_guild=False, moderate_members=False):
    p = MagicMock()
    p.administrator = administrator
    p.manage_guild = manage_guild
    p.moderate_members = moderate_members
    return p


def _member(user_id, **perm_kwargs):
    m = MagicMock()
    m.id = user_id
    m.guild_permissions = _perms(**perm_kwargs)
    return m


def _guild(guild_id, owner_id, *, name="Guild", members=None):
    members = members or {}
    g = MagicMock()
    g.id = guild_id
    g.owner_id = owner_id
    g.name = name
    g.get_member = lambda uid: members.get(uid)
    g.by_category = list
    g.roles = []
    return g


def _bot(*, guilds=None):
    guilds = guilds or {}
    b = MagicMock()
    b.get_guild = lambda gid: guilds.get(gid)
    return b


def _request(*, headers=None, query=None, bot=None, body=_NO_BODY):
    req = MagicMock()
    req.headers = headers or {}
    req.query = query or {}
    req.app = {"bot": bot}

    async def _json():
        if body is _NO_BODY:
            raise ValueError("no JSON body")
        return body

    req.json = _json
    return req


def _auth(extra=None):
    """Authorization header carrying the test token (+ optional extra headers)."""
    headers = {"Authorization": f"Bearer {TOKEN}"}
    if extra:
        headers.update(extra)
    return headers


def _bot_with_member(*, guild_id=111, user_id=222, owner_id=999, administrator=True):
    """A bot whose single guild contains one resolvable member."""
    member = _member(user_id, administrator=administrator)
    guild = _guild(guild_id, owner_id=owner_id, members={user_id: member})
    return _bot(guilds={guild_id: guild}), guild, member


@pytest.fixture(autouse=True)
def _reset_control_write_limiter():
    """Isolate the in-process write rate limiter across tests (R3 hardening)."""
    control_api._reset_rate_limiter_for_tests()
    yield
    control_api._reset_rate_limiter_for_tests()


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------


def test_is_authorized_requires_matching_bearer():
    assert control_api.is_authorized(f"Bearer {TOKEN}", TOKEN) is True
    assert control_api.is_authorized("Bearer wrong", TOKEN) is False
    assert control_api.is_authorized(TOKEN, TOKEN) is False  # missing "Bearer "
    assert control_api.is_authorized(None, TOKEN) is False
    assert control_api.is_authorized("", TOKEN) is False


def test_is_authorized_never_true_when_dormant():
    # No configured token => never authorised, regardless of what is presented.
    assert control_api.is_authorized("Bearer anything", None) is False
    assert control_api.is_authorized("Bearer anything", "") is False


def test_control_token_reads_env(monkeypatch):
    monkeypatch.delenv("CONTROL_API_TOKEN", raising=False)
    assert control_api.control_token() is None
    monkeypatch.setenv("CONTROL_API_TOKEN", "  abc  ")
    assert control_api.control_token() == "abc"  # stripped


# ---------------------------------------------------------------------------
# Dormant-by-default registration
# ---------------------------------------------------------------------------


def _registered_paths(app: web.Application) -> set[str]:
    return {route.resource.canonical for route in app.router.routes()}


def test_routes_dormant_without_token(monkeypatch):
    monkeypatch.delenv("CONTROL_API_TOKEN", raising=False)
    app = web.Application()
    assert control_api.register_control_routes(app, _bot()) is False
    assert "/control/ping" not in _registered_paths(app)


def test_routes_registered_with_token(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    app = web.Application()
    assert control_api.register_control_routes(app, _bot()) is True
    paths = _registered_paths(app)
    assert "/control/ping" in paths
    assert "/control/authority" in paths
    # Phase E read endpoints register alongside the writes (still token-gated).
    assert "/control/settings/current" in paths
    assert "/control/help/catalogue" in paths
    # Manifest spine PR3 — the typed command/panel manifests (token-only).
    assert "/control/manifest" in paths
    # Mutation endpoints register alongside the reads (still token-gated).
    assert "/control/settings" in paths
    assert "/control/help/overlay" in paths
    assert "/control/help/home" in paths
    assert "/control/help/reset" in paths
    assert "/control/routing" in paths
    assert "/control/feature" in paths


# ---------------------------------------------------------------------------
# Authority bridge
# ---------------------------------------------------------------------------


def test_resolve_authority_guild_not_found():
    result = control_api.resolve_authority(_bot(), 111, 222)
    assert result["guild_found"] is False
    assert result["member_found"] is False
    assert result["tier"] is None


def test_resolve_authority_member_not_found():
    guild = _guild(111, owner_id=999, members={})
    result = control_api.resolve_authority(_bot(guilds={111: guild}), 111, 222)
    assert result["guild_found"] is True
    assert result["member_found"] is False
    assert result["guild_name"] == "Guild"
    assert result["tier"] is None


def test_resolve_authority_admin_member():
    member = _member(222, administrator=True)
    guild = _guild(111, owner_id=999, members={222: member})
    result = control_api.resolve_authority(_bot(guilds={111: guild}), 111, 222)
    assert result["member_found"] is True
    assert result["tier"] == "administrator"
    assert result["is_admin"] is True
    assert result["is_owner"] is False


def test_resolve_authority_owner_and_plain_member():
    owner = _member(999)
    plain = _member(222)
    guild = _guild(111, owner_id=999, members={999: owner, 222: plain})
    bot = _bot(guilds={111: guild})

    owner_res = control_api.resolve_authority(bot, 111, 999)
    assert owner_res["tier"] == "owner"
    assert owner_res["is_owner"] is True

    plain_res = control_api.resolve_authority(bot, 111, 222)
    assert plain_res["tier"] == "user"
    assert plain_res["is_admin"] is False


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ping_requires_auth(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    resp = await control_api._ping_handler(_request(headers={}))
    assert resp.status == 401

    resp = await control_api._ping_handler(
        _request(headers={"Authorization": f"Bearer {TOKEN}"}),
    )
    assert resp.status == 200
    assert json.loads(resp.text)["status"] == "ok"


@pytest.mark.asyncio
async def test_manifest_handler_requires_auth(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    resp = await control_api._manifest_handler(_request(headers={}))
    assert resp.status == 401


@pytest.mark.asyncio
async def test_manifest_handler_serves_command_and_panel_manifests(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    from core.runtime import command_manifest, panel_manifest

    # Stub the cached manifests so the handler serves them without a live bot.
    fake_cmd = MagicMock()
    fake_cmd.to_dict.return_value = {"version": 1, "commands": [], "findings": []}
    fake_panel = MagicMock()
    fake_panel.to_dict.return_value = {"version": 1, "panels": []}
    monkeypatch.setattr(command_manifest, "get_cached_manifest", lambda: fake_cmd)
    monkeypatch.setattr(panel_manifest, "get_cached_manifest", lambda: fake_panel)

    resp = await control_api._manifest_handler(_request(headers=_auth(), bot=_bot()))
    assert resp.status == 200
    body = json.loads(resp.text)
    assert body["ok"] is True
    assert body["commands"]["version"] == 1
    assert body["panels"]["version"] == 1
    assert body["commands"]["findings"] == []


@pytest.mark.asyncio
async def test_manifest_handler_builds_on_demand_when_uncached(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    from core.runtime import command_manifest, panel_manifest

    built_cmd = MagicMock()
    built_cmd.to_dict.return_value = {"version": 1, "commands": [], "findings": []}
    built_panel = MagicMock()
    built_panel.to_dict.return_value = {"version": 1, "panels": []}
    monkeypatch.setattr(command_manifest, "get_cached_manifest", lambda: None)
    monkeypatch.setattr(panel_manifest, "get_cached_manifest", lambda: None)
    monkeypatch.setattr(
        command_manifest,
        "build_and_cache_from_bot",
        lambda bot: built_cmd,
    )
    monkeypatch.setattr(panel_manifest, "build_and_cache", lambda: built_panel)

    resp = await control_api._manifest_handler(_request(headers=_auth(), bot=_bot()))
    assert resp.status == 200
    assert json.loads(resp.text)["commands"]["version"] == 1


@pytest.mark.asyncio
async def test_authority_handler_happy_path(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    member = _member(222, administrator=True)
    guild = _guild(111, owner_id=999, members={222: member})
    bot = _bot(guilds={111: guild})

    resp = await control_api._authority_handler(
        _request(
            headers={"Authorization": f"Bearer {TOKEN}"},
            query={"guild_id": "111", "user_id": "222"},
            bot=bot,
        ),
    )
    assert resp.status == 200
    body = json.loads(resp.text)
    assert body["tier"] == "administrator"
    assert body["is_admin"] is True


@pytest.mark.asyncio
async def test_authority_handler_rejects_bad_auth_and_bad_params(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)

    # Bad auth → 401 (before any param parsing).
    resp = await control_api._authority_handler(
        _request(headers={"Authorization": "Bearer nope"}, query={"guild_id": "1"}),
    )
    assert resp.status == 401

    # Good auth, missing user_id → 400.
    resp = await control_api._authority_handler(
        _request(
            headers={"Authorization": f"Bearer {TOKEN}"},
            query={"guild_id": "111"},
            bot=_bot(),
        ),
    )
    assert resp.status == 400


# ---------------------------------------------------------------------------
# Mutation: shared write-context (auth / parse / resolution)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_mutation_requires_auth(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    bot, _g, _m = _bot_with_member()
    # No Authorization header → 401, before any body parsing.
    resp = await control_api._settings_set_handler(
        _request(body={"guild_id": 111, "user_id": 222}, bot=bot),
    )
    assert resp.status == 401


@pytest.mark.asyncio
async def test_mutation_rejects_non_json_body(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    bot, _g, _m = _bot_with_member()
    resp = await control_api._settings_set_handler(
        _request(headers=_auth(), bot=bot),  # _NO_BODY → .json() raises
    )
    assert resp.status == 400


@pytest.mark.asyncio
async def test_mutation_requires_guild_and_user_ids(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    bot, _g, _m = _bot_with_member()
    resp = await control_api._settings_set_handler(
        _request(headers=_auth(), body={"subsystem": "x", "name": "y"}, bot=bot),
    )
    assert resp.status == 400


@pytest.mark.asyncio
async def test_mutation_guild_not_found_is_404(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    resp = await control_api._settings_set_handler(
        _request(
            headers=_auth(),
            body={
                "guild_id": 111,
                "user_id": 222,
                "subsystem": "x",
                "name": "y",
                "value": 1,
            },
            bot=_bot(),  # bot is in no guilds
        ),
    )
    assert resp.status == 404


@pytest.mark.asyncio
async def test_mutation_member_not_found_is_403(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    guild = _guild(111, owner_id=999, members={})  # user 222 is not a member
    bot = _bot(guilds={111: guild})
    resp = await control_api._settings_set_handler(
        _request(
            headers=_auth(),
            body={
                "guild_id": 111,
                "user_id": 222,
                "subsystem": "x",
                "name": "y",
                "value": 1,
            },
            bot=bot,
        ),
    )
    assert resp.status == 403


# ---------------------------------------------------------------------------
# Mutation: settings → SettingsMutationPipeline.set_value
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_write_rate_limit_returns_429(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    # Tighten the per-(guild, user) write budget to 1 for the test.
    monkeypatch.setattr(control_api._write_limiter, "max_events", 1)
    bot, _g, _m = _bot_with_member(administrator=True)
    body = {
        "guild_id": 111,
        "user_id": 222,
        "subsystem": "moderation",
        "name": "warn_threshold",
        "value": 1,
    }
    # Stub the seam so the first (allowed) write succeeds without a DB.
    result = SimpleNamespace(
        mutation_id="m1",
        subsystem="moderation",
        name="warn_threshold",
        settings_key="WARN_THRESHOLD",
        old_value=1,
        new_value=1,
    )
    pipeline = MagicMock()
    pipeline.set_value = AsyncMock(return_value=result)
    monkeypatch.setattr(
        "services.settings_mutation.SettingsMutationPipeline",
        lambda: pipeline,
    )
    first = await control_api._settings_set_handler(
        _request(headers=_auth(), body=body, bot=bot),
    )
    assert first.status == 200
    second = await control_api._settings_set_handler(
        _request(headers=_auth(), body=body, bot=bot),
    )
    assert second.status == 429
    assert "rate limit" in json.loads(second.text)["error"]


@pytest.mark.asyncio
@pytest.mark.parametrize("projection, emitted", [(True, True), (False, True), (True, False)])
async def test_settings_set_happy_path(monkeypatch, projection, emitted):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    bot, guild, member = _bot_with_member()
    result = SimpleNamespace(
        mutation_id="m1",
        subsystem="moderation",
        name="warn_threshold",
        settings_key="WARN_THRESHOLD",
        old_value=3,
        new_value=5,
        projection_committed=projection,
        event_emitted=emitted,
    )
    set_value = AsyncMock(return_value=result)
    pipeline = MagicMock()
    pipeline.set_value = set_value
    monkeypatch.setattr(
        "services.settings_mutation.SettingsMutationPipeline",
        lambda: pipeline,
    )

    resp = await control_api._settings_set_handler(
        _request(
            headers=_auth(),
            body={
                "guild_id": 111,
                "user_id": 222,
                "subsystem": "moderation",
                "name": "warn_threshold",
                "value": 5,
            },
            bot=bot,
        ),
    )
    assert resp.status == 200
    payload = json.loads(resp.text)
    assert payload["ok"] is True
    assert payload["new_value"] == 5
    assert payload["projection_committed"] is projection
    assert payload["event_emitted"] is emitted
    assert bool(payload["warning"]) == (not projection or not emitted)
    assert payload["mutation_id"] == "m1"
    # The live guild + resolved member are passed to the seam (not raw ids).
    set_value.assert_awaited_once_with(guild, "moderation", "warn_threshold", 5, member)


@pytest.mark.asyncio
async def test_settings_missing_value_is_400(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    bot, _g, _m = _bot_with_member()
    resp = await control_api._settings_set_handler(
        _request(
            headers=_auth(),
            body={"guild_id": 111, "user_id": 222, "subsystem": "m", "name": "n"},
            bot=bot,
        ),
    )
    assert resp.status == 400


@pytest.mark.asyncio
async def test_settings_maps_unauthorized_to_403(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    from services.settings_mutation import UnauthorizedSettingsMutationError

    bot, _g, _m = _bot_with_member(administrator=False)
    pipeline = MagicMock()
    pipeline.set_value = AsyncMock(
        side_effect=UnauthorizedSettingsMutationError("missing capability"),
    )
    monkeypatch.setattr(
        "services.settings_mutation.SettingsMutationPipeline",
        lambda: pipeline,
    )
    resp = await control_api._settings_set_handler(
        _request(
            headers=_auth(),
            body={
                "guild_id": 111,
                "user_id": 222,
                "subsystem": "m",
                "name": "n",
                "value": 1,
            },
            bot=bot,
        ),
    )
    assert resp.status == 403
    assert json.loads(resp.text)["kind"] == "UnauthorizedSettingsMutationError"
    # The exception's own words can name internals: they go to the log only.
    assert "missing capability" not in resp.text


@pytest.mark.asyncio
async def test_settings_maps_validation_to_400(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    from services.settings_mutation import SettingsValidationError

    bot, _g, _m = _bot_with_member()
    pipeline = MagicMock()
    pipeline.set_value = AsyncMock(side_effect=SettingsValidationError("out of range"))
    monkeypatch.setattr(
        "services.settings_mutation.SettingsMutationPipeline",
        lambda: pipeline,
    )
    resp = await control_api._settings_set_handler(
        _request(
            headers=_auth(),
            body={
                "guild_id": 111,
                "user_id": 222,
                "subsystem": "m",
                "name": "n",
                "value": 999,
            },
            bot=bot,
        ),
    )
    assert resp.status == 400


# ---------------------------------------------------------------------------
# Mutation: help overlay / home / reset → help_overlay_mutation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_help_overlay_forwards_only_present_fields(monkeypatch):
    """Omitted override fields must NOT be passed (so the seam leaves them UNSET)."""
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    bot, _g, member = _bot_with_member()
    result = SimpleNamespace(
        mutation_id="h1",
        entity_kind="hub",
        entity_key="games",
        new={"display_hidden": True, "display_name": None, "description": None},
    )
    fake = AsyncMock(return_value=result)
    monkeypatch.setattr("services.help_overlay_mutation.set_overlay_fields", fake)

    resp = await control_api._help_overlay_handler(
        _request(
            headers=_auth(),
            body={
                "guild_id": 111,
                "user_id": 222,
                "entity_kind": "hub",
                "entity_key": "games",
                "display_hidden": True,  # only this one sent
            },
            bot=bot,
        ),
    )
    assert resp.status == 200
    _args, kwargs = fake.await_args
    assert kwargs["actor"] is member
    assert kwargs["display_hidden"] is True
    # display_name / description omitted → not forwarded → seam keeps them UNSET.
    assert "display_name" not in kwargs
    assert "description" not in kwargs


@pytest.mark.asyncio
async def test_help_overlay_requires_entity(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    bot, _g, _m = _bot_with_member()
    resp = await control_api._help_overlay_handler(
        _request(
            headers=_auth(),
            body={"guild_id": 111, "user_id": 222, "display_hidden": True},
            bot=bot,
        ),
    )
    assert resp.status == 400


@pytest.mark.asyncio
async def test_help_overlay_maps_unauthorized_to_403(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    from services.help_overlay_mutation import UnauthorizedHelpOverlayMutationError

    bot, _g, _m = _bot_with_member(administrator=False)
    monkeypatch.setattr(
        "services.help_overlay_mutation.set_overlay_fields",
        AsyncMock(side_effect=UnauthorizedHelpOverlayMutationError("not admin")),
    )
    resp = await control_api._help_overlay_handler(
        _request(
            headers=_auth(),
            body={
                "guild_id": 111,
                "user_id": 222,
                "entity_kind": "hub",
                "entity_key": "games",
                "display_hidden": True,
            },
            bot=bot,
        ),
    )
    assert resp.status == 403


@pytest.mark.asyncio
async def test_help_home_and_reset_happy_paths(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    bot, _g, _m = _bot_with_member()

    home_result = SimpleNamespace(mutation_id="hm1", new={"title": "Welcome"})
    monkeypatch.setattr(
        "services.help_overlay_mutation.set_home_message",
        AsyncMock(return_value=home_result),
    )
    resp = await control_api._help_home_handler(
        _request(
            headers=_auth(),
            body={"guild_id": 111, "user_id": 222, "title": "Welcome"},
            bot=bot,
        ),
    )
    assert resp.status == 200
    assert json.loads(resp.text)["new"] == {"title": "Welcome"}

    reset_result = SimpleNamespace(mutation_id="r1", prev={"rows_removed": 4})
    monkeypatch.setattr(
        "services.help_overlay_mutation.reset_guild_overlay",
        AsyncMock(return_value=reset_result),
    )
    resp = await control_api._help_reset_handler(
        _request(
            headers=_auth(),
            body={"guild_id": 111, "user_id": 222},
            bot=bot,
        ),
    )
    assert resp.status == 200
    assert json.loads(resp.text)["prev"] == {"rows_removed": 4}


# ---------------------------------------------------------------------------
# Mutation: cog routing → command_routing.set_policy (admin-gated here)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_routing_requires_administrator(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    bot, _g, _m = _bot_with_member(administrator=False)
    resp = await control_api._routing_set_handler(
        _request(
            headers=_auth(),
            body={
                "guild_id": 111,
                "user_id": 222,
                "cog_name": "MiningCog",
                "enabled": False,
            },
            bot=bot,
        ),
    )
    assert resp.status == 403


@pytest.mark.asyncio
async def test_routing_happy_path_guild_scope(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    bot, _g, member = _bot_with_member(administrator=True)
    result = SimpleNamespace(
        mutation_id="rt1",
        cog_name="MiningCog",
        scope_type="guild",
        scope_id=None,
        old_enabled=True,
        new_enabled=False,
    )
    fake = AsyncMock(return_value=result)
    monkeypatch.setattr("services.command_routing.set_policy", fake)

    resp = await control_api._routing_set_handler(
        _request(
            headers=_auth(),
            body={
                "guild_id": 111,
                "user_id": 222,
                "cog_name": "MiningCog",
                "enabled": False,
            },
            bot=bot,
        ),
    )
    assert resp.status == 200
    assert json.loads(resp.text)["new_enabled"] is False
    _args, kwargs = fake.await_args
    assert kwargs["scope_type"] == "guild"
    assert kwargs["scope_id"] is None  # guild scope forces scope_id None
    assert kwargs["actor_id"] == member.id


@pytest.mark.asyncio
async def test_routing_refuses_to_turn_off_the_way_back(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    bot, _g, _m = _bot_with_member(administrator=True)
    fake = AsyncMock()
    monkeypatch.setattr("services.command_routing.set_policy", fake)
    body = {"guild_id": 111, "user_id": 222, "cog_name": "SettingsCog", "enabled": False}
    resp = await control_api._routing_set_handler(
        _request(headers=_auth(), body=body, bot=bot),
    )
    assert resp.status == 400
    fake.assert_not_awaited()


@pytest.mark.asyncio
async def test_routing_rejects_bad_scope(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    bot, _g, _m = _bot_with_member(administrator=True)

    # Unknown scope_type → 400.
    resp = await control_api._routing_set_handler(
        _request(
            headers=_auth(),
            body={
                "guild_id": 111,
                "user_id": 222,
                "cog_name": "MiningCog",
                "enabled": True,
                "scope_type": "server",
            },
            bot=bot,
        ),
    )
    assert resp.status == 400

    # channel scope without scope_id → 400.
    resp = await control_api._routing_set_handler(
        _request(
            headers=_auth(),
            body={
                "guild_id": 111,
                "user_id": 222,
                "cog_name": "MiningCog",
                "enabled": True,
                "scope_type": "channel",
            },
            bot=bot,
        ),
    )
    assert resp.status == 400


# ---------------------------------------------------------------------------
# Phase E reads: shared read-context (auth / params / resolution)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_read_requires_auth(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    bot, _g, _m = _bot_with_member()
    resp = await control_api._settings_current_handler(
        _request(query={"guild_id": "111", "user_id": "222"}, bot=bot),  # no auth
    )
    assert resp.status == 401


@pytest.mark.asyncio
async def test_read_requires_int_params(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    bot, _g, _m = _bot_with_member()
    resp = await control_api._settings_current_handler(
        _request(headers=_auth(), query={"guild_id": "111"}, bot=bot),  # no user_id
    )
    assert resp.status == 400


@pytest.mark.asyncio
async def test_read_guild_not_found_is_404(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    resp = await control_api._settings_current_handler(
        _request(
            headers=_auth(),
            query={"guild_id": "111", "user_id": "222"},
            bot=_bot(),  # in no guilds
        ),
    )
    assert resp.status == 404


@pytest.mark.asyncio
async def test_read_member_not_found_is_403(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    guild = _guild(111, owner_id=999, members={})  # user 222 not a member
    bot = _bot(guilds={111: guild})
    resp = await control_api._settings_current_handler(
        _request(headers=_auth(), query={"guild_id": "111", "user_id": "222"}, bot=bot),
    )
    assert resp.status == 403


# ---------------------------------------------------------------------------
# Phase E reads: settings/current
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_settings_current_happy_path(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    bot, _g, _m = _bot_with_member(administrator=True)
    grouped = {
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
    }
    monkeypatch.setattr(
        control_api,
        "_resolve_guild_settings",
        AsyncMock(return_value=grouped),
    )
    from services import channel_slots

    slot = {"name": "mod_channel", "slot": True, "value": "9"}
    monkeypatch.setattr(
        channel_slots, "current", AsyncMock(return_value={"logging": [slot]})
    )
    resp = await control_api._settings_current_handler(
        _request(headers=_auth(), query={"guild_id": "111", "user_id": "222"}, bot=bot),
    )
    assert resp.status == 200
    body = json.loads(resp.text)
    assert body["ok"] is True
    assert body["guild_id"] == 111
    assert body["subsystems"]["moderation"][0]["value"] == 3
    assert body["subsystems"]["logging"] == [slot]


@pytest.mark.asyncio
async def test_settings_current_requires_admin(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    bot, _g, _m = _bot_with_member(administrator=False)
    # Resolver must never be consulted when the admin gate rejects.
    resolver = AsyncMock(return_value={})
    monkeypatch.setattr(control_api, "_resolve_guild_settings", resolver)
    resp = await control_api._settings_current_handler(
        _request(headers=_auth(), query={"guild_id": "111", "user_id": "222"}, bot=bot),
    )
    assert resp.status == 403
    resolver.assert_not_awaited()


# ---------------------------------------------------------------------------
# Phase E reads: help/overlay
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_help_overlay_get_happy_path(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    bot, _g, _m = _bot_with_member(administrator=True)
    overlay = SimpleNamespace(
        rows=[
            SimpleNamespace(
                entity_kind="hub",
                entity_key="games",
                display_hidden=True,
                display_name=None,
                description=None,
            ),
        ],
        home=SimpleNamespace(title="Welcome", body="Hi", color=123),
    )
    monkeypatch.setattr(
        "services.help_overlay.get_guild_help_overlay",
        AsyncMock(return_value=overlay),
    )
    resp = await control_api._help_overlay_get_handler(
        _request(headers=_auth(), query={"guild_id": "111", "user_id": "222"}, bot=bot),
    )
    assert resp.status == 200
    body = json.loads(resp.text)
    assert body["rows"][0]["entity_key"] == "games"
    assert body["rows"][0]["display_hidden"] is True
    assert body["home"] == {"title": "Welcome", "body": "Hi", "color": 123}


@pytest.mark.asyncio
async def test_help_overlay_get_empty_home_is_null(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    bot, _g, _m = _bot_with_member(administrator=True)
    overlay = SimpleNamespace(rows=[], home=None)
    monkeypatch.setattr(
        "services.help_overlay.get_guild_help_overlay",
        AsyncMock(return_value=overlay),
    )
    resp = await control_api._help_overlay_get_handler(
        _request(headers=_auth(), query={"guild_id": "111", "user_id": "222"}, bot=bot),
    )
    assert resp.status == 200
    body = json.loads(resp.text)
    assert body["rows"] == []
    assert body["home"] is None


@pytest.mark.asyncio
async def test_help_overlay_get_requires_admin(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    bot, _g, _m = _bot_with_member(administrator=False)
    resp = await control_api._help_overlay_get_handler(
        _request(headers=_auth(), query={"guild_id": "111", "user_id": "222"}, bot=bot),
    )
    assert resp.status == 403


# ---------------------------------------------------------------------------
# Phase E reads: help/catalogue (token-only — global defaults)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_help_catalogue_token_only(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    catalogue = SimpleNamespace(
        hubs=[
            SimpleNamespace(
                key="games",
                entry=SimpleNamespace(
                    display_name="Games",
                    purpose="Play games",
                    minimum_tier="user",
                ),
                host_subsystem="games",
            ),
        ],
        subsystems=[
            SimpleNamespace(
                key="moderation",
                display_name="Moderation",
                description="Keep order",
                emoji="🛡️",
                visibility_tier="moderator",
                parent_hub="moderation",
                top_level=False,
            ),
        ],
    )
    monkeypatch.setattr(
        "services.help_catalogue.build_help_catalogue",
        lambda: catalogue,
    )
    # No guild/user needed — token alone authorizes the global defaults.
    resp = await control_api._help_catalogue_handler(_request(headers=_auth()))
    assert resp.status == 200
    body = json.loads(resp.text)
    assert body["hubs"][0]["display_name"] == "Games"
    assert body["subsystems"][0]["key"] == "moderation"


@pytest.mark.asyncio
async def test_help_catalogue_requires_token(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    resp = await control_api._help_catalogue_handler(_request(headers={}))
    assert resp.status == 401


# ---------------------------------------------------------------------------
# Phase E reads: routing
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_routing_get_happy_path(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    bot, _g, _m = _bot_with_member(administrator=True)
    updated = datetime(2026, 6, 17, 12, 0, tzinfo=timezone.utc)
    rows = [
        {
            "scope_type": "guild",
            "scope_id": None,
            "cog_name": "MiningCog",
            "enabled": False,
            "actor_id": 5,
            "updated_at": updated,
        },
    ]
    monkeypatch.setattr(
        "utils.db.command_routing.list_for_guild",
        AsyncMock(return_value=rows),
    )
    from services import command_routing

    command_routing._rules.invalidate(111)
    resp = await control_api._routing_get_handler(
        _request(headers=_auth(), query={"guild_id": "111", "user_id": "222"}, bot=bot),
    )
    assert resp.status == 200
    body = json.loads(resp.text)
    row = body["rows"][0]
    assert row["cog_name"] == "MiningCog"
    assert row["enabled"] is False
    # datetime is serialised to an ISO string (JSON-safe).
    assert row["updated_at"] == updated.isoformat()
    assert body["off"]["mining"] == "mining"
    assert "settings" in body["always_on"]
    assert "games" in body["groups"]


@pytest.mark.asyncio
async def test_routing_get_requires_admin(monkeypatch):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    bot, _g, _m = _bot_with_member(administrator=False)
    resp = await control_api._routing_get_handler(
        _request(headers=_auth(), query={"guild_id": "111", "user_id": "222"}, bot=bot),
    )
    assert resp.status == 403


def test_guild_choices_are_what_an_administrator_can_pick():
    from types import SimpleNamespace as Obj

    def role(role_id, name, *, default=False, managed=False):
        return Obj(id=role_id, name=name, managed=managed, is_default=lambda: default)

    big = 1403818430758654132  # a browser would round this as a number
    guild = Obj(
        by_category=lambda: [
            (None, [Obj(id=big, name="general", type="text")]),
            ("cat", [Obj(id=2, name="Lounge", type="voice"), Obj(id=3, name="help", type="forum")]),
        ],
        roles=[
            role(1, "@everyone", default=True),
            role(5, "Member"),
            role(6, "SuperBot", managed=True),
            role(7, "Admin"),
        ],
    )
    assert not any(c["posts"] for c in control_api._guild_choices(guild)["channels"])
    guild.me = Obj(id=99)
    channels = guild.by_category()
    guild.by_category = lambda: channels
    for _, group in channels:
        for channel in group:
            channel.permissions_for = lambda _: Obj(view_channel=True, send_messages=True)
    choices = control_api._guild_choices(guild)
    assert choices["channels"] == [
        {"id": str(big), "name": "general", "kind": "text", "posts": True},
        {"id": "2", "name": "Lounge", "kind": "voice", "posts": True},
    ]
    assert [r["name"] for r in choices["roles"]] == ["Admin", "Member"]


# ---------------------------------------------------------------------------
# The Channels page: one place, several features
# ---------------------------------------------------------------------------


async def _choose(monkeypatch, *, administrator=True, rules=None, handler=None, **body):
    from services import command_routing

    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    control_api._reset_rate_limiter_for_tests()
    bot, guild, member = _bot_with_member(administrator=administrator)
    kinds = {7: "text", 8: "category"}
    guild.get_channel = lambda i: SimpleNamespace(id=i, type=kinds[i]) if i in kinds else None
    result = SimpleNamespace(mutation_id="p1", before={"farm": None})
    write = AsyncMock(return_value=result)
    monkeypatch.setattr(command_routing, "set_place", write)
    monkeypatch.setattr(
        command_routing, "rules_or_empty", AsyncMock(return_value=rules or {})
    )
    sent = {"guild_id": 111, "user_id": 222, "scope_type": "channel", "scope_id": "7", **body}
    resp = await (handler or control_api._routing_place_handler)(
        _request(headers=_auth(), body=sent, bot=bot),
    )
    return resp, write, member


@pytest.mark.asyncio
async def test_place_choices_reach_the_audited_seam(monkeypatch):
    resp, write, member = await _choose(monkeypatch, choices={"farm": False, "quiz": None})
    assert resp.status == 200
    assert json.loads(resp.text)["before"] == {"farm": None}
    assert write.await_args.kwargs == {
        "guild_id": 111,
        "scope_type": "channel",
        "scope_id": 7,
        "choices": {"farm": False, "quiz": None},
        "actor_id": member.id,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "body"),
    [
        (403, {"administrator": False, "choices": {"farm": False}}),
        (400, {"choices": {"automod": False}}),
        (400, {"choices": {"farm": False, "moderation": False}}),
        (400, {"choices": {"help": False}}),
        (400, {"choices": {"welcome": False}}),
        (400, {"choices": {"nonsense": True}}),
        (400, {"choices": {"farm": "off"}}),
        (400, {"choices": {}}),
        (400, {"choices": {"farm": False}, "scope_id": "99"}),
        (400, {"choices": {"farm": False}, "scope_id": "x"}),
        (400, {"choices": {"farm": False}, "scope_type": "category"}),
        (400, {"choices": {"farm": False}, "scope_type": "guild"}),
    ],
)
async def test_place_refuses(monkeypatch, status, body):
    resp, write, _member = await _choose(monkeypatch, **body)
    assert resp.status == status
    write.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(("chosen", "status"), [(False, 200), (True, 400)])
async def test_only_an_off_for_protection_can_be_taken_away(monkeypatch, chosen, status):
    """Moderation on in a staff channel is what keeps it working there."""
    rules = {("channel", 7): {"moderation": chosen}}
    resp, _write, _member = await _choose(
        monkeypatch, rules=rules, choices={"moderation": None}
    )
    assert resp.status == status


@pytest.mark.asyncio
@pytest.mark.parametrize(("scope", "status"), [("channel", 400), ("category", 400), ("guild", 200)])
async def test_protection_can_not_go_off_for_one_place(monkeypatch, scope, status):
    monkeypatch.setattr(
        "services.command_routing.set_policy",
        AsyncMock(return_value=MagicMock(mutation_id="x", cog_name="c", scope_type=scope,
                                         scope_id=None, old_enabled=None, new_enabled=False)),
    )
    resp, _write, _member = await _choose(
        monkeypatch,
        handler=control_api._routing_set_handler,
        cog_name="ModerationCog",
        enabled=False,
        scope_type=scope,
        scope_id=7,
    )
    assert resp.status == status


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("scope", "place", "seam"),
    [("channel", "7", "set_channel_policy"), ("category", "8", "set_category_policy")],
)
async def test_ai_place_changes_only_the_mode(monkeypatch, scope, place, seam):
    save = AsyncMock(return_value=SimpleNamespace(mutation_id="a1"))
    monkeypatch.setattr(f"services.ai_policy_mutation.{seam}", save)
    resp, _write, member = await _choose(
        monkeypatch,
        handler=control_api._ai_place_handler,
        scope_type=scope,
        scope_id=place,
        mode="disabled",
    )
    assert resp.status == 200
    save.assert_awaited_once_with(111, int(place), mode="disabled", actor=member)
    resp, _write, _member = await _choose(
        monkeypatch, handler=control_api._ai_place_handler, administrator=False, mode="disabled"
    )
    assert resp.status == 403


def test_places_say_where_nothing_can_work():
    from core.runtime.command_access import AccessMode

    def channel(channel_id, *, writes=True, kind="text"):
        may = SimpleNamespace(
            view_channel=True, send_messages=writes, send_messages_in_threads=writes
        )
        return SimpleNamespace(
            id=channel_id, name="c", type=kind, permissions_for=lambda _me: may
        )

    guild = SimpleNamespace(
        me=None,
        by_category=lambda: [
            (None, [channel(1), channel(2, writes=False), channel(3), channel(4, kind="forum")]),
            (SimpleNamespace(id=9, name="empty"), []),
        ],
    )
    access = SimpleNamespace(
        mode=AccessMode.SELECTED_CHANNELS.value, allowed_channels=frozenset({1, 4})
    )
    top, empty = control_api._guild_places(guild, access)
    assert [c["quiet"] for c in top["channels"]] == [None, "permissions", "commands", None]
    assert (empty["id"], empty["channels"]) == ("9", [])


# ---------------------------------------------------------------------------
# The channel a feature posts in
# ---------------------------------------------------------------------------


async def _choose_channel(monkeypatch, choose, **body):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    monkeypatch.setattr("services.channel_slots.choose", choose)
    bot, _g, _m = _bot_with_member(administrator=False)
    asked = {"guild_id": 111, "user_id": 222, "subsystem": "logging", "name": "mod_channel"}
    resp = await control_api._channel_set_handler(
        _request(headers=_auth(), body={**asked, **body}, bot=bot),
    )
    return resp.status, json.loads(resp.text)


@pytest.mark.asyncio
@pytest.mark.parametrize(("value", "chosen"), [("9", 9), ("", None)])
async def test_channel_set_passes_the_choice_on(monkeypatch, value, chosen):
    choose = AsyncMock()
    status, body = await _choose_channel(monkeypatch, choose, value=value)
    assert (status, body) == (200, {"ok": True})
    assert choose.await_args.args[1:4] == ("logging", "mod_channel", chosen)


@pytest.mark.asyncio
async def test_channel_set_refuses_in_plain_words(monkeypatch):
    from services.binding_mutation import UnauthorizedBindingMutationError
    from services.channel_slots import ChannelSlotError

    status, body = await _choose_channel(monkeypatch, AsyncMock(), value="abc")
    assert status == 400
    refused = AsyncMock(side_effect=ChannelSlotError("choose another"))
    status, body = await _choose_channel(monkeypatch, refused, value="9")
    assert (status, body["error"]) == (400, "choose another")
    refused = AsyncMock(side_effect=UnauthorizedBindingMutationError("actor 222 lacks x"))
    status, body = await _choose_channel(monkeypatch, refused, value="9")
    assert status == 403
    assert "222" not in body["error"]


# ---------------------------------------------------------------------------
# The one switch of a feature
# ---------------------------------------------------------------------------


async def _switch(monkeypatch, body, *, administrator=True, does=None):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    bot, guild, member = _bot_with_member(administrator=administrator)
    seam = AsyncMock(side_effect=does, return_value="")
    monkeypatch.setattr("services.feature_switch.switch", seam)
    resp = await control_api._feature_switch_handler(
        _request(headers=_auth(), body={"guild_id": 111, "user_id": 222, **body}, bot=bot),
    )
    return resp, seam, (guild, member)


@pytest.mark.asyncio
async def test_a_feature_is_switched_for_an_administrator(monkeypatch):
    body = {"feature": "swearjar", "enabled": True}
    resp, seam, who = await _switch(monkeypatch, body)
    assert resp.status == 200
    seam.assert_awaited_once_with(*who, "swearjar", True)
    resp, seam, _who = await _switch(monkeypatch, body, administrator=False)
    assert resp.status == 403
    seam.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body",
    [
        {"feature": "nonsense", "enabled": True},
        {"feature": "swearjar", "enabled": "yes"},
        {"feature": "settings", "enabled": False},  # the way back stays open
    ],
)
async def test_a_switch_that_makes_no_sense_is_refused(monkeypatch, body):
    resp, seam, _who = await _switch(monkeypatch, body)
    assert resp.status == 400
    seam.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_ai_has_a_switch_and_a_missing_feature_is_named(monkeypatch):
    from services.feature_switch import NeedsAnotherFeatureError

    resp, _seam, _who = await _switch(monkeypatch, {"feature": "ai", "enabled": False})
    assert resp.status == 200
    resp, _seam, _who = await _switch(
        monkeypatch,
        {"feature": "mining", "enabled": True},
        does=NeedsAnotherFeatureError("economy"),
    )
    assert resp.status == 400
    assert "it needs Economy" in json.loads(resp.text)["error"]


@pytest.mark.asyncio
async def test_feature_warning_is_not_an_effective_state_claim(monkeypatch):
    resp, seam, _ = await _switch(
        monkeypatch, {"feature": "ai", "enabled": True},
        does=lambda *_: "Saved. Check AI settings.",
    )
    body = json.loads(resp.text)
    assert resp.status == 200 and body["ok"]
    assert body["warning"] == "Saved. Check AI settings."
    assert "enabled" not in body
    seam.assert_awaited_once()


# ---------------------------------------------------------------------------
# The filters page
# ---------------------------------------------------------------------------


async def _choose_filter(monkeypatch, **body):
    from services import message_filters

    save = AsyncMock(return_value=({"caps": None}, ""))
    monkeypatch.setattr(message_filters, "choose", save)
    resp, _, member = await _choose(
        monkeypatch, handler=control_api._filters_place_handler, **body
    )
    return resp, save, member


@pytest.mark.asyncio
async def test_a_filter_choice_reaches_the_one_owner(monkeypatch):
    resp, save, member = await _choose_filter(monkeypatch, choices={"caps": False})
    assert json.loads(resp.text) == {
        "ok": True,
        "before": {"caps": None},
        "before_values": {},
        "warning": "",
    }
    assert save.await_args.args[1] is member
    assert save.await_args.kwargs == {
        "scope_type": "channel",
        "scope_id": 7,
        "choices": {"caps": False},
    }


@pytest.mark.asyncio
async def test_own_values_of_a_place_reach_the_one_owner(monkeypatch):
    from services import filter_places, message_filters

    write = AsyncMock(return_value={"spam_count": None})
    monkeypatch.setattr(message_filters, "set_values", write)
    resp, save, _ = await _choose_filter(
        monkeypatch, choices={}, values={"spam_count": 10}
    )
    assert json.loads(resp.text)["before_values"] == {"spam_count": None}
    assert write.await_args.kwargs["values"] == {"spam_count": 10}
    save.assert_not_awaited()

    write.side_effect = filter_places.FilterValueError("it has to be a number from 2 to 50")
    resp, save, _ = await _choose_filter(
        monkeypatch, choices={"caps": False}, values={"spam_count": 900}
    )
    assert resp.status == 400 and "from 2 to 50" in json.loads(resp.text)["error"]
    save.assert_not_awaited()  # nothing is saved by halves


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "body"),
    [
        (403, {"administrator": False, "choices": {"caps": False}}),
        (403, {"administrator": False, "choices": {}, "values": {"spam_count": 5}}),
        (400, {"choices": {"xp": False}}),
        (400, {"choices": {"caps": "no"}}),
        (400, {"choices": {}}),
        (400, {"scope_id": "99", "choices": {"caps": False}}),
        (400, {"scope_type": "category", "choices": {"caps": False}}),
    ],
)
async def test_a_wrong_filter_choice_is_refused(monkeypatch, status, body):
    resp, save, _ = await _choose_filter(monkeypatch, **body)
    assert resp.status == status
    save.assert_not_awaited()


@pytest.mark.asyncio
async def test_channel_choices_can_not_reach_a_filter_by_the_other_door(monkeypatch):
    resp, write, _ = await _choose(monkeypatch, choices={"filter:caps": False})
    assert resp.status == 400
    write.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "body", "called"),
    [
        (200, {"add": " BadWord "}, ("add_prohibited_word", "badword")),
        (200, {"remove": "badword"}, ("remove_prohibited_word", "badword")),
        (200, {"strict": True}, ("set_wordfilter_strict", True)),
        (400, {"add": "*"}, None),
        (400, {"add": "  "}, None),
        (400, {"strict": "yes"}, None),
        (403, {"administrator": False, "add": "badword"}, None),
    ],
)
async def test_the_word_list_from_the_website(monkeypatch, status, body, called):
    from services import prohibited_words_service as words

    calls = []
    for name in ("add_prohibited_word", "remove_prohibited_word", "set_wordfilter_strict"):
        real = getattr(words, name)

        async def save(_guild, value, *, actor_id, name=name, real=real):
            if value == "*":
                return await real(_guild, value, actor_id=actor_id)
            calls.append((name, value))
            return True

        monkeypatch.setattr(words, name, save)
    resp, _, _ = await _choose(
        monkeypatch, handler=control_api._filters_words_handler, **body
    )
    assert resp.status == status
    assert calls == ([called] if called else [])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "body", "called"),
    [
        (200, {"values": {"name": "A"}, "add": "one\ntwo"}, ("create", {"name": "A", "words": ["one", "two"]})),
        (200, {"list": "5", "add": "x, y"}, ("change", {"add": ["x", " y"], "remove": []})),
        (200, {"list": "5", "delete": True}, ("delete", {})),
        (400, {"list": "5; drop", "delete": True}, None),
        (400, {"list": "5", "values": "no"}, None),
        (403, {"administrator": False, "list": "5", "delete": True}, None),
    ],
)
async def test_a_list_of_words_from_the_website(monkeypatch, status, body, called):
    from services import word_lists

    calls = []
    for name in ("create", "change", "delete"):

        async def save(_guild, given, *_values, name=name, **more):
            more.pop("actor_id")
            calls.append((name, given if name == "create" else more))
            return 5

        monkeypatch.setattr(word_lists, name, save)
    resp, _, _ = await _choose(
        monkeypatch, handler=control_api._filters_list_handler, **body
    )
    assert resp.status == status
    assert calls == ([called] if called else [])


@pytest.mark.asyncio
async def test_a_refused_list_says_why(monkeypatch):
    from services import word_lists

    monkeypatch.setattr(
        word_lists, "create", AsyncMock(side_effect=word_lists.WordListError("give the list a name"))
    )
    resp, _, _ = await _choose(
        monkeypatch, handler=control_api._filters_list_handler, values={}
    )
    assert resp.status == 400 and json.loads(resp.text)["error"] == "give the list a name"


# ---------------------------------------------------------------------------
# The bot's owner in a server that others run (Q-0212, Q-0227)
# ---------------------------------------------------------------------------

BOT_OWNER = 555_000_111


@pytest.fixture
def owner(monkeypatch):
    import config

    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    monkeypatch.setattr(config, "BOT_OWNER_USER_ID", BOT_OWNER)
    monkeypatch.setattr(config, "EXTRA_OWNER_USER_IDS", frozenset())
    told = AsyncMock(return_value=True)
    monkeypatch.setattr("services.server_logging.tell_staff_of_bot_owner", told)
    monkeypatch.setattr("services.feature_switch.switch", AsyncMock(return_value=""))
    return told


def _servers():
    """One the owner helps in, one they administer, one they are not in."""
    helped = _guild(1, 9, name="Helped", members={BOT_OWNER: _member(BOT_OWNER), 7: _member(7)})
    own = _guild(
        2, BOT_OWNER, name="Own", members={BOT_OWNER: _member(BOT_OWNER, administrator=True)}
    )
    guilds = {1: helped, 2: own, 3: _guild(3, 9, name="Unknown")}
    bot = _bot(guilds=guilds)
    bot.guilds = list(guilds.values())
    return bot


async def _list(user_id, headers=None):
    resp = await control_api._servers_handler(
        _request(
            headers=_auth() if headers is None else headers,
            query={"user_id": str(user_id)},
            bot=_servers(),
        )
    )
    return resp.status, json.loads(resp.text)


async def test_only_the_bots_owner_gets_the_servers_of_others(owner):
    status, body = await _list(BOT_OWNER)
    assert (status, body["servers"]) == (200, [{"id": "1", "name": "Helped"}])
    assert (await _list(7))[1]["servers"] == []
    assert (await _list(BOT_OWNER, headers={}))[0] == 401


def test_the_owner_may_change_a_server_and_a_member_may_not(owner):
    bot = _servers()
    mine = control_api.resolve_authority(bot, 1, BOT_OWNER)
    assert (mine["is_admin"], mine["as_bot_owner"], mine["is_owner"]) == (True, True, False)
    other = control_api.resolve_authority(bot, 1, 7)
    assert (other["is_admin"], other["as_bot_owner"]) == (False, False)
    assert control_api.resolve_authority(bot, 2, BOT_OWNER)["as_bot_owner"] is False
    assert not control_api.resolve_authority(bot, 3, BOT_OWNER)["member_found"]


async def _switch_in(guild_id, user_id):
    handler = control_api._told("/control/feature", control_api._feature_switch_handler)
    body = {"guild_id": guild_id, "user_id": user_id, "feature": "swearjar", "enabled": True}
    app = {}
    request = _request(headers=_auth(), body=body, bot=_servers())
    request.__setitem__.side_effect = app.__setitem__
    request.get.side_effect = app.get
    return (await handler(request)).status


async def test_what_the_owner_changes_elsewhere_is_never_silent(owner):
    assert await _switch_in(1, BOT_OWNER) == 200
    (guild, member, what), _ = owner.await_args
    assert (guild.id, member.id, what) == (1, BOT_OWNER, "Swear jar, now on")
    owner.reset_mock()
    assert await _switch_in(2, BOT_OWNER) == 200  # an own server: like any administrator
    assert await _switch_in(1, 7) == 403
    assert await _switch_in(3, BOT_OWNER) == 403  # not a member there
    owner.assert_not_awaited()


async def test_a_log_that_fails_does_not_undo_the_change(owner):
    owner.side_effect = RuntimeError("no log")
    assert await _switch_in(1, BOT_OWNER) == 200


@pytest.mark.parametrize(
    ("path", "body", "said"),
    [
        ("/control/settings", {"subsystem": "automod", "name": "spam_count", "value": "6"}, "Automatic filters: spam count, now 6"),
        ("/control/channel", {"subsystem": "welcome", "name": "channel", "value": "42"}, "Welcome: channel, now <#42>"),
        ("/control/channel", {"subsystem": "welcome", "name": "channel", "value": ""}, "Welcome: channel, now nothing"),
        ("/control/filters/place", {"scope_type": "channel", "scope_id": "42"}, "which filters work in <#42>"),
        ("/control/filters/words", {"add": "x"}, "the list of blocked words"),
        ("/control/help/home", {}, "the Help menu"),
    ],
)
def test_the_log_says_it_in_plain_words(path, body, said):
    assert control_api._what_changed(path, body) == said


# ---------------------------------------------------------------------------
# The history page
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_undo_asks_the_owner_of_the_choice_and_says_what_changed_since(monkeypatch):
    from services import change_history

    undo = AsyncMock(return_value=(change_history.Said("Fishing", (("", "Off", "On"),)), ""))
    monkeypatch.setattr(change_history, "undo", undo)
    handler = control_api._history_undo_handler
    resp, _, member = await _choose(monkeypatch, handler=handler, id="5")
    assert json.loads(resp.text)["changes"] == [{"name": "", "before": "Off", "after": "On"}]
    assert undo.await_args.args[1:] == (member, 5) and undo.await_args.kwargs["seen"] is None
    assert undo.await_args.kwargs["authorize"]()

    undo.side_effect = change_history.ChangedSinceError("On", "true", None)
    resp, _, _ = await _choose(monkeypatch, handler=handler, id="5")
    assert resp.status == 409
    body = json.loads(resp.text)
    assert (body["now"], body["seen"], body["who"]) == ("On", "true", "")

    undo.side_effect = change_history.UndoError("it is like that already")
    resp, _, _ = await _choose(monkeypatch, handler=handler, id="5")
    assert resp.status == 400 and "already" in resp.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "body"),
    [(403, {"administrator": False, "id": "5"}), (400, {"id": "x"}), (400, {"id": "9" * 30})],
)
async def test_a_wrong_undo_is_refused(monkeypatch, status, body):
    from services import change_history

    undo = AsyncMock()
    monkeypatch.setattr(change_history, "undo", undo)
    resp, _, _ = await _choose(monkeypatch, handler=control_api._history_undo_handler, **body)
    assert resp.status == status
    undo.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_change_through_the_website_is_remembered_as_that():
    from services import change_history

    seen = []

    async def handler(_request):
        seen.append(change_history.source.get())
        return control_api._json_response({"error": "x"}, status=400)

    await control_api._told("/control/settings", handler)({})
    assert seen == ["website"] and change_history.source.get() == "discord"


# ---------------------------------------------------------------------------
# Role menus
# ---------------------------------------------------------------------------

_MENU_DRAFT = {
    "title": "Colours",
    "description": "",
    "style": "dropdown",
    "rule": "one",
    "theme": "default",
    "roles": [{"id": "", "name": "Red", "color": "#ff0000"}],
}


@pytest.fixture
def role_menus(monkeypatch):
    """Menu 7 of guild 1 and menu 8 of another one; what is posted is remembered."""
    from services import reaction_role_service as service
    from views.roles import role_menu_publish as publishing

    menus = {
        7: {"menu_id": 7, "guild_id": 1, "title": "Mine"},
        8: {"menu_id": 8, "guild_id": 2, "title": "Of others"},
    }
    fakes = SimpleNamespace(
        publish=AsyncMock(
            return_value=publishing.Published(
                "posted", "**Done**", url="https://x", menu_id=9
            )
        ),
        post_again=AsyncMock(return_value=publishing.Published("posted", menu_id=7)),
        delete_menu=AsyncMock(),
    )
    for name, fake in vars(fakes).items():
        monkeypatch.setattr(publishing, name, fake)
    monkeypatch.setattr(service, "get_menu", AsyncMock(side_effect=menus.get))
    monkeypatch.setattr(
        service,
        "get_menu_options",
        AsyncMock(return_value=[service.RoleOption(55, None, "Old")]),
    )
    return fakes


async def _role_menu_post(monkeypatch, *, admin=True, **body):
    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    control_api._reset_rate_limiter_for_tests()
    member = _member(42, administrator=admin)
    guild = _guild(1, 999, members={42: member})
    guild.get_channel = lambda _cid: None
    guild.get_channel_or_thread = lambda _cid: None
    response = await control_api._role_menus_save_handler(
        _write_request(guild, {"guild_id": 1, "user_id": 42, **body})
    )
    return response.status, json.loads(response.text)


def _write_request(guild, body):
    request = _request(
        headers={"Authorization": f"Bearer {TOKEN}"},
        bot=_bot(guilds={guild.id: guild}),
        body=body,
    )
    request.__setitem__ = MagicMock()
    return request


async def test_a_role_menu_is_posted_with_the_checks_of_discord(
    monkeypatch, role_menus
):
    status, said = await _role_menu_post(
        monkeypatch, draft=_MENU_DRAFT, allow=[], channel_id="3",
        seen_menus=["7"],
    )
    assert status == 200 and said["words"] == "Done" and said["menu"] == "9"
    (_bot_, _guild_, _actor, draft), options = role_menus.publish.call_args
    assert [r.name for r in draft.roles] == ["Red"] and draft.mode == "unique"
    assert options["allowed"] == set() and options["saved"] == set()
    assert options["menu_id"] is None
    assert options["seen_menus"] == ["7"]


async def test_changing_a_role_menu_keeps_what_was_chosen_before(
    monkeypatch, role_menus
):
    await _role_menu_post(
        monkeypatch, draft=_MENU_DRAFT, menu="7", original=_MENU_DRAFT, revision="seen"
    )
    options = role_menus.publish.call_args.kwargs
    assert options["menu_id"] == 7
    assert options["expected_revision"] == "seen"
    assert options["saved"] == {55} and options["allowed"] == set()


@pytest.mark.parametrize("menu", ["8", "99", "x", "-7"])
@pytest.mark.parametrize("do", ["delete", "again", None])
async def test_the_menu_of_another_server_stays_out_of_reach(
    monkeypatch, role_menus, menu, do
):
    status, _said = await _role_menu_post(
        monkeypatch, menu=menu, do=do, draft=_MENU_DRAFT
    )
    assert status == 400
    for fake in vars(role_menus).values():
        fake.assert_not_called()


async def test_role_menus_are_for_administrators(monkeypatch, role_menus):
    status, _said = await _role_menu_post(monkeypatch, admin=False, draft=_MENU_DRAFT)
    assert status == 403
    role_menus.publish.assert_not_called()


async def test_a_staff_role_asks_before_anything_is_posted(monkeypatch, role_menus):
    from utils.role_menu_draft import DraftRole
    from views.roles.role_menu_publish import Published

    role_menus.publish.return_value = Published("staff", asks=(DraftRole("Mod", 12),))
    status, said = await _role_menu_post(monkeypatch, draft=_MENU_DRAFT)
    assert status == 400 and said["staff"] == ["12"]


@pytest.mark.parametrize("action", ["delete", "again"])
async def test_role_menu_action_requires_current_preview(monkeypatch, role_menus, action):
    from services.reaction_role_service import RoleOption
    from views.roles.role_menu_publish import menu_revision

    revision = menu_revision(
        {"menu_id": 7, "guild_id": 1, "title": "Mine"}, [RoleOption(55, None, "Old")]
    )
    for fields in ({}, {"revision": "stale"}):
        status, said = await _role_menu_post(monkeypatch, menu="7", do=action, **fields)
        assert status == 400 and "preview" in said["error"]
    role_menus.delete_menu.assert_not_awaited()
    role_menus.post_again.assert_not_awaited()
    status, _ = await _role_menu_post(monkeypatch, menu="7", do=action, revision=revision)
    assert status == 200
    if action == "delete":
        role_menus.delete_menu.assert_awaited_once()
    else:
        role_menus.post_again.assert_awaited_once()
    assert (await _role_menu_post(monkeypatch, do=action))[0] == 400


@pytest.mark.parametrize(
    ("change", "words"),
    [
        ({"title": "x" * 101}, "too long"),
        ({"rule": "26"}, "reload"),
        ({"rule": "0"}, "reload"),
        ({"style": "<b>"}, "reload"),
        ({"theme": "nope"}, "reload"),
        ({"roles": None}, "reload"),
        ({"roles": [{"name": " "}]}, "a name"),
        ({"roles": [{"name": "A", "color": "red"}]}, "colour"),
        ({"roles": [{"name": "A", "emoji": "abc"}]}, "not an emoji"),
        ({"roles": [{"name": f"R{n}"} for n in range(26)]}, "at most"),
    ],
)
async def test_a_wrong_role_menu_is_refused_in_plain_words(
    monkeypatch, role_menus, change, words
):
    status, said = await _role_menu_post(monkeypatch, draft={**_MENU_DRAFT, **change})
    assert status == 400 and words in said["error"]
    role_menus.publish.assert_not_called()


@pytest.mark.parametrize(
    ("enabled", "wait", "failed", "expected"),
    [
        (True, 30, False, 30),
        (False, 0, False, 0),
        (True, 43, False, 43),
        (None, None, False, 15),
        (True, None, False, None),
        (None, None, True, None),
        (True, -1, False, None),
    ],
)
async def test_dashboard_wait_uses_only_server_policy(monkeypatch, enabled, wait, failed, expected):
    from core.runtime import subsystem_schema
    from services import ai_config_projection_service as projection
    from services import settings_resolution
    from utils import subsystem_registry

    name = "ai_cooldown_seconds"
    schema = SimpleNamespace(settings=[SimpleNamespace(name=name, value_type=int)])
    monkeypatch.setattr(subsystem_registry, "SUBSYSTEMS", {"ai": object()})
    monkeypatch.setattr(subsystem_schema, "get_schema", lambda key: schema)
    scalar = SimpleNamespace(name=name, value=15, default=15, valid=True, provenance="default")
    monkeypatch.setattr(settings_resolution, "resolve_batch", AsyncMock(return_value=[scalar]))
    policy = projection.PolicySnapshot(
        guild_id=31, enabled=enabled, cooldown_seconds=wait, read_failed=failed,
        channel_override_count=2, category_override_count=1,
    )
    read = AsyncMock(return_value=SimpleNamespace(policy=policy))
    monkeypatch.setattr(projection, "build_home_snapshot", read)
    item, = (await control_api._resolve_guild_settings(31))["ai"]
    read.assert_awaited_once_with(31)
    assert item["value"] == expected
    assert item["default"] == 15
    assert item["valid"] is (expected is not None)
    assert bool(item.get("unavailable")) is (expected is None)
    assert scalar.value == 15


async def test_dashboard_wait_failed_read_never_offers_scalar(monkeypatch):
    from services import ai_config_projection_service as projection

    monkeypatch.setattr(projection, "build_home_snapshot", AsyncMock(side_effect=ConnectionError()))
    item = {"value": 15, "valid": True}
    await control_api._server_chat_wait(31, item)
    assert item["unavailable"] and item["value"] is None


async def test_role_retry_uses_the_publishers_id_not_a_new_name_match(monkeypatch, role_menus):
    from utils.role_menu_draft import with_id
    from views.roles.role_menu_publish import Published

    async def partial(bot, guild, actor, draft, **kwargs):
        draft.roles[0] = with_id(draft.roles[0], 91)
        return Published("refused", "Discord refused the post")

    role_menus.publish.side_effect = partial
    status, said = await _role_menu_post(monkeypatch, draft=_MENU_DRAFT, channel_id="3")
    assert status == 400
    assert said["assigned"] == {"Red": "91"}


async def test_uncertain_role_menu_uses_dashboard_recovery_notice(monkeypatch, role_menus):
    from views.roles.role_menu_publish import Published

    role_menus.publish.return_value = Published("uncertain", "Check menus.", menu_id=9)
    status, said = await _role_menu_post(
        monkeypatch, draft=_MENU_DRAFT, channel_id="3", seen_menus=["7"]
    )
    assert status == 502 and said["error"] == "Check menus."


@pytest.mark.parametrize("old", [["12"], [12], [{"id": "12"}], [{"id": []}]])
async def test_old_staff_approvals_require_reload_without_prompt_loop(
    monkeypatch, role_menus, old
):
    draft = dict(_MENU_DRAFT, roles=[{"name": "Mod", "id": "12"}])
    status, said = await _role_menu_post(monkeypatch, draft=draft, allow=old)
    assert status == 400 and "reload" in said["error"].lower()
    assert not said.get("staff")
    role_menus.publish.assert_not_called()


@pytest.mark.parametrize("editing", [True, False])
async def test_only_the_reviewed_staff_role_snapshot_reaches_the_publisher(
    monkeypatch, role_menus, editing
):
    from services import reaction_role_service as service
    from views.roles import role_menu_publish as publishing

    monkeypatch.setenv("CONTROL_API_TOKEN", TOKEN)
    member = _member(42, administrator=True)
    guild = _guild(1, 999, members={42: member})
    guild.get_channel = guild.get_channel_or_thread = lambda _cid: None
    bits = (1 << 54) | (1 << 28)
    role = SimpleNamespace(
        id=9007199254740993, name="Team", members=[], managed=False,
        is_default=lambda: False,
        permissions=SimpleNamespace(value=bits, manage_roles=True),
    )
    guild.roles = [role]
    guild.features = []
    guild.get_role = lambda rid: role if rid == role.id else None
    monkeypatch.setattr(publishing, "refused", lambda *_: None)
    monkeypatch.setattr(service, "list_menus", AsyncMock(return_value=[]))
    state = await control_api._role_menus_state(guild, member)
    (shown,) = state["roles"]
    approval = {k: shown[k] for k in ("id", "name", "permissions", "power")}
    assert approval == {
        "id": str(role.id), "name": "Team", "permissions": str(bits), "power": "can manage roles",
    }
    draft = dict(_MENU_DRAFT, roles=[{"id": str(role.id), "name": role.name}])
    fields = {"menu": "7", "original": draft} if editing else {"channel_id": "3"}
    body = dict(guild_id=1, user_id=42, draft=draft, allow=[approval], **fields)

    async def send():
        control_api._reset_rate_limiter_for_tests()
        return await control_api._role_menus_save_handler(_write_request(guild, body))

    assert (await send()).status == 200
    assert role_menus.publish.call_args.kwargs["allowed"] == {
        publishing.StaffApproval(role.id, "Team", bits, "can manage roles")
    }
    role_menus.publish.reset_mock()
    role.name = "Renamed"
    assert (await send()).status == 400
    role.name = "Team"
    role.permissions.value = bits + 1  # Same strongest warning, different permissions.
    assert (await send()).status == 400
    role.permissions.value = bits
    body["allow"] = [approval, approval]
    assert (await send()).status == 400
    body["allow"] = [approval]
    role.id += 1  # A replacement with the same name is a different role.
    assert (await send()).status == 400
    role_menus.publish.assert_not_called()
