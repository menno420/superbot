"""The filters page: the browser's answer is the bot's, and a change goes to the bot."""

from __future__ import annotations

import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from services import message_filters, word_lists  # noqa: E402
from tests.unit.dashboard.test_app import (  # noqa: E402, F401
    _login_cookie,
    _TEST_CSRF,
    app_module,
    client,
    demo,
)

SCRIPT = Path(__file__).resolve().parents[3] / "dashboard" / "assets" / "filters.js"


@pytest.fixture
def bot(monkeypatch, demo):  # noqa: F811
    import control_client

    sent = []

    async def get(path, params=None):
        if path == "/control/servers":  # this person does not own the bot
            return 200, {"ok": True, "servers": []}
        assert path == "/control/filters"
        return 200, {"ok": True, **demo["filters"]}

    async def authority(guild_id, user_id):
        return {"guild_found": True, "member_found": True, "is_admin": True}

    async def post(path, payload):
        sent.append((path, payload))
        return 200, {"ok": True, "before": {"caps": None}}

    monkeypatch.setattr(control_client, "is_configured", lambda: True)
    monkeypatch.setattr(control_client, "get", get)
    monkeypatch.setattr(control_client, "get_authority", authority)
    monkeypatch.setattr(control_client, "post", post)
    return sent


def _post(client, body, **cookies):  # noqa: F811
    return client.post(
        "/admin/111/filters",
        content=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        cookies=cookies or _login_cookie(),
        follow_redirects=False,
    )


def test_demo_and_real_server_have_the_page(client, bot):  # noqa: F811
    assert 'href="/demo/filters"' in client.get("/demo").text
    for page in (
        client.get("/demo/filters"),
        client.get("/admin/111/filters", cookies=_login_cookie()),
    ):
        assert page.status_code == 200
        assert 'data-place="channel:110"' in page.text
        assert "The current settings could not be loaded" not in page.text
    assert client.get("/assets/filters.js").status_code == 200


def test_filters_are_chosen_in_one_place(client):  # noqa: F811
    """The server page has the switch and the way there, not a second set of choices."""
    page = client.get("/demo").text
    for gone in ("invites_enabled", "words_action", "sexual_enabled"):
        assert f'name="name" value="{gone}"' not in page
    assert 'id="automod-exempt_channels"' not in page
    assert 'id="image_moderation-exempt_channels"' not in page
    assert 'id="automod-enabled"' in page


def test_the_page_needs_a_sign_in(client, bot):  # noqa: F811
    assert client.get("/admin/111/filters", follow_redirects=False).status_code == 302
    client.cookies.clear()
    assert _post(client, "add=x", none="x").status_code == 403
    other = client.get(
        "/admin/999/filters", cookies=_login_cookie(), follow_redirects=False
    )
    assert other.status_code == 302
    assert bot == []


@pytest.mark.parametrize(
    ("form", "path", "payload"),
    [
        (
            'place=channel:7&choices={"caps":false}',
            "/control/filters/place",
            {"scope_type": "channel", "scope_id": "7", "choices": {"caps": False}},
        ),
        (
            "subsystem=automod&name=caps_action&value=staff",
            "/control/settings",
            {"subsystem": "automod", "name": "caps_action", "value": "staff"},
        ),
        (
            'place=channel:7&choices={}&values={"spam_count":10,"spam_action":null}',
            "/control/filters/place",
            {
                "scope_type": "channel",
                "scope_id": "7",
                "choices": {},
                "values": {"spam_count": 10, "spam_action": None},
            },
        ),
        ("add=badword", "/control/filters/words", {"add": "badword"}),
        ("remove=badword", "/control/filters/words", {"remove": "badword"}),
        ("strict=", "/control/filters/words", {"strict": False}),
        (
            'list=&add=one%0Atwo&values={"name":"Swearing"}',
            "/control/filters/list",
            {"list": "", "add": "one\ntwo", "values": {"name": "Swearing"}},
        ),
        (
            "list=5&delete=true",
            "/control/filters/list",
            {"list": "5", "delete": True, "values": {}},
        ),
        # Not a setting of this page: it must not become a way to change others.
        ("subsystem=welcome&name=enabled&value=true", "/control/filters/words", {"add": ""}),
    ],
)
def test_every_change_goes_to_its_own_door(client, bot, form, path, payload):  # noqa: F811
    answer = _post(client, f"csrf_token={_TEST_CSRF}&{form}").json()
    assert answer["ok"] and answer["filters"]
    assert bot == [(path, {"guild_id": 111, "user_id": 42, **payload})]


def test_a_stale_or_broken_choice_never_reaches_the_bot(client, bot):  # noqa: F811
    for body in (
        'csrf_token=wrong&place=channel:7&choices={"caps":false}',
        f"csrf_token={_TEST_CSRF}&place=channel:7&choices=nonsense",
        f"csrf_token={_TEST_CSRF}&list=5&values=nonsense",
    ):
        assert _post(client, body).json()["ok"] is False
    assert bot == []


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")
def test_the_page_decides_what_the_bot_decides(demo):  # noqa: F811
    pick = random.Random(2026)
    # The demo server has a word list of its own, which goes by the same rules.
    spoilers = word_lists.WordList(1, "Spoilers", ("ending",), False, "remove", "")
    filters = (*message_filters.FILTERS, message_filters.of_list(spoilers))
    assert [f.key for f in filters] == [f["key"] for f in demo["filters"]["filters"]]
    keys = [f.key for f in filters]
    cases = []
    for _ in range(300):
        cases.append(
            {
                "main": pick.random() < 0.8,
                "on": {k: pick.random() < 0.5 for k in keys},
                "skipped": {
                    f: ["1"] if pick.random() < 0.3 else []
                    for f in ("automod", "image_moderation")
                },
                "choices": {
                    at: {k: pick.random() < 0.5 for k in pick.sample(keys, pick.randint(0, 4))}
                    for at in ("channel:1", "category:2")
                },
            }
        )
    script = (
        f"const {{decide}} = require({json.dumps(str(SCRIPT))});"
        "const {filters, cases} = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        "console.log(JSON.stringify(cases.map((c) => filters.map((f) => {"
        "const all = filters.map((x) => ({...x, on: c.on[x.key]}));"
        "const s = decide({...c, filters: all}, c.choices, ['channel:1', 'category:2'], {...f, on: c.on[f.key]});"
        "return [s.on, s.source, s.chosen]; }))));"
    )
    done = subprocess.run(  # noqa: S603
        [shutil.which("node"), "-e", script],
        input=json.dumps({"filters": demo["filters"]["filters"], "cases": cases}),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    for case, page in zip(cases, json.loads(done.stdout), strict=True):
        rules = {
            ("channel", 1): {f"filter:{k}": v for k, v in case["choices"]["channel:1"].items()},
            ("category", 2): {f"filter:{k}": v for k, v in case["choices"]["category:2"].items()},
        }
        own = {
            f.key: message_filters.decide(
                f.key,
                server_on=case["on"][f.key],
                rules=rules,
                channel_id=1,
                category_id=2,
                skipped={int(i) for i in case["skipped"].get(f.feature, ())},
            )
            for f in filters
        }
        for f, (on, source, chosen) in zip(filters, page, strict=True):
            bot_says = own[f.key]
            assert chosen == bot_says.on, (f.key, case)
            if f.within:
                bot_says = message_filters.follow(own[f.within], bot_says)
            if f.feature == "automod" and not case["main"]:
                assert (on, source) == (False, "main")
            else:
                assert (on, source) == (bot_says.on, bot_says.source), (f.key, case)


def test_a_search_in_the_panel_finds_the_filters(client):  # noqa: F811
    """ "Blocked word" found five other features, and not the page where the words are."""
    page = client.get("/demo").text
    find = page.split('data-key="automod" data-find="')[1].split('"')[0]
    for words in ("blocked words", "stop spam", "stop invite links"):
        assert words in find
    assert "UX Lab" not in page and "deterministic</option>" not in page


def test_the_setup_shows_the_choice_it_talks_about(client):  # noqa: F811
    page = client.get("/demo/setup").text
    said, chosen = "does what you choose below", "What happens after too many warnings"
    assert 0 < page.index(said) < page.index(chosen)


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")
def test_the_page_finds_the_nearest_value_the_bot_finds():
    from services import filter_places

    pick = random.Random(27)
    names = ["spam_count", "caps_action", "caps_percent"]
    cases = [
        {
            at: {n: pick.randint(2, 50) for n in pick.sample(names, pick.randint(0, 3))}
            for at in ("channel:1", "category:2")
        }
        for _ in range(100)
    ]
    script = (
        f"const {{nearest}} = require({json.dumps(str(SCRIPT))});"
        "const {names, cases} = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        "console.log(JSON.stringify(cases.map((v) => names.map((n) => {"
        "const s = nearest(v, ['channel:1', 'category:2'], n); return s && [s.value, s.from]; }))));"
    )
    done = subprocess.run(  # noqa: S603
        [shutil.which("node"), "-e", script],
        input=json.dumps({"names": names, "cases": cases}),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    for case, page in zip(cases, json.loads(done.stdout), strict=True):
        values = {("channel", 1): case["channel:1"], ("category", 2): case["category:2"]}
        for name, seen in zip(names, page, strict=True):
            says = filter_places.nearest(values, name, channel_id=1, category_id=2)
            assert (tuple(seen) if seen else None) == says


def test_live_undo_uses_history_and_failed_readback_does_not_claim_activation(client, bot, monkeypatch):  # noqa: F811
    import control_client

    page = client.get("/admin/111/filters", cookies=_login_cookie())
    assert 'href="/admin/111/history?topic=filters"' in page.text

    async def unavailable(*args, **kwargs):
        return 503, {}

    monkeypatch.setattr(control_client, "get", unavailable)
    reply = _post(client, f'csrf_token={_TEST_CSRF}&place=channel:7&values={{"caps_percent":80}}').json()
    assert reply["ok"] and reply["filters"] is None
    assert "Reload" in reply["message"] and "right away" not in reply["message"]


def test_the_demo_offers_ready_made_lists_without_the_slurs(demo):  # noqa: F811
    offered = [one["key"] for one in demo["filters"]["ready"]]
    assert "scams" in offered and "slurs" not in offered
