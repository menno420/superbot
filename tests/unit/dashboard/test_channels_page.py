"""The Channels page: what works in each channel, in the browser and at the bot."""

from __future__ import annotations

import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from services import command_routing  # noqa: E402
from tests.unit.dashboard.test_app import (  # noqa: E402, F401
    _login_cookie,
    _TEST_CSRF,
    app_module,
    client,
    demo,
)
from utils.subsystem_registry import SUBSYSTEMS  # noqa: E402

SCRIPT = Path(__file__).resolve().parents[3] / "dashboard" / "assets" / "channels.js"


@pytest.fixture
def bot(monkeypatch, demo):  # noqa: F811
    """A bot that answers what the demo server would; keeps what was sent."""
    import control_client

    sent = []

    async def get(path, params=None):
        if path == "/control/servers":  # this person does not own the bot
            return 200, {"ok": True, "servers": []}
        assert path == "/control/routing/places"
        return 200, {"ok": True, **demo["places"]}

    async def authority(guild_id, user_id):
        return {"guild_found": True, "member_found": True, "is_admin": True}

    async def post(path, payload):
        sent.append((path, payload))
        return 200, {"ok": True, "before": {"farm": None}}

    monkeypatch.setattr(control_client, "is_configured", lambda: True)
    monkeypatch.setattr(control_client, "get", get)
    monkeypatch.setattr(control_client, "get_authority", authority)
    monkeypatch.setattr(control_client, "post", post)
    return sent


def _post(client, body, **cookies):  # noqa: F811
    return client.post(
        "/admin/111/channels",
        content=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        cookies=cookies or _login_cookie(),
        follow_redirects=False,
    )


def test_demo_and_real_server_have_the_page(client, bot):  # noqa: F811
    assert 'href="/demo/channels"' in client.get("/demo").text
    for page in (
        client.get("/demo/channels"),
        client.get("/admin/111/channels", cookies=_login_cookie()),
    ):
        assert page.status_code == 200
        assert 'data-place="channel:106"' in page.text
        assert 'data-type="mine"' in page.text
        assert "The current settings could not be loaded" not in page.text
    assert client.get("/assets/channels.js").status_code == 200


def test_protection_has_no_switch(client):  # noqa: F811
    page = client.get("/demo/channels").text
    offered = page.split('id="extras"')[0]
    for key in command_routing.PROTECTION | command_routing.ALWAYS_ON:
        assert f'data-feature="{key}"' not in offered
    assert 'data-feature="mining"' in offered


def test_the_page_needs_a_sign_in(client, bot):  # noqa: F811
    page = client.get("/admin/111/channels", follow_redirects=False)
    assert page.status_code == 302
    client.cookies.clear()
    assert _post(client, "place=channel:1&choices={}", none="x").status_code == 403
    other = client.get(
        "/admin/999/channels", cookies=_login_cookie(), follow_redirects=False
    )
    assert other.status_code == 302
    assert bot == []


def test_a_choice_goes_to_the_bot_with_the_way_back(client, bot):  # noqa: F811
    body = f"csrf_token={_TEST_CSRF}&place=channel:106&choices=" + '{"farm":false}'
    answer = _post(client, body).json()
    assert answer["ok"] and answer["before"] == {"farm": None} and answer["places"]
    ((path, payload),) = bot
    assert path == "/control/routing/place"
    assert payload == {
        "guild_id": 111,
        "user_id": 42,
        "scope_type": "channel",
        "scope_id": "106",
        "choices": {"farm": False},
    }
    _post(client, f"csrf_token={_TEST_CSRF}&place=category:300&ai=disabled")
    path, payload = bot[1]
    assert path == "/control/ai/place"
    assert (payload["scope_type"], payload["mode"]) == ("category", "disabled")


def test_a_stale_or_broken_choice_never_reaches_the_bot(client, bot):  # noqa: F811
    for body in (
        'csrf_token=wrong&place=channel:106&choices={"farm":false}',
        f"csrf_token={_TEST_CSRF}&place=channel:106&choices=nonsense",
    ):
        assert _post(client, body).json()["ok"] is False
    assert bot == []


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")
def test_the_page_decides_what_the_bot_decides(demo):  # noqa: F811
    """``whatWorks`` in the browser and ``switched_off`` in the bot, on random choices."""
    pick = random.Random(2026)
    # Features that are split over several cogs.
    parts = {"BTD6OpsCog": "btd6", "ParagonCog": "btd6", "CreatureBattleCog": "creature"}
    keys = sorted(SUBSYSTEMS) + sorted(parts)
    cases = []
    for _ in range(150):
        choices = {
            at: {k: pick.random() < 0.5 for k in pick.sample(keys, pick.randint(0, 9))}
            for at in ("channel:1", "category:2", "guild")
        }
        cases.append(choices)
    script = (
        f"const {{whatWorks}} = require({json.dumps(str(SCRIPT))});"
        "const {data, cases, keys} = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        "const path = ['channel:1', 'category:2', 'guild'];"
        "console.log(JSON.stringify(cases.map((c) => keys.map((k) => {"
        "const s = whatWorks(data, c, path, k);"
        "return s.on ? null : [s.by, s.at.split(':')[0]]; }))));"
    )
    done = subprocess.run(  # noqa: S603
        [shutil.which("node"), "-e", script],
        input=json.dumps({"data": demo["places"] | {"parts": parts}, "cases": cases, "keys": keys}),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    for choices, page in zip(cases, json.loads(done.stdout), strict=True):
        rules = {
            ("channel", 1): choices["channel:1"],
            ("category", 2): choices["category:2"],
            ("guild", None): choices["guild"],
        }
        for key, said in zip(keys, page, strict=True):
            off = command_routing.switched_off(
                rules,
                parts.get(key, key),
                channel_id=1,
                category_id=2,
                cog=key if key in parts else None,
            )
            assert said == ([off.feature, off.scope] if off else None), (key, choices)
