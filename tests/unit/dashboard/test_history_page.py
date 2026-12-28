"""The history page: what it shows, and that the bot decides about every undo."""

from __future__ import annotations

import re

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from tests.unit.dashboard.test_app import (  # noqa: E402, F401
    _login_cookie,
    _TEST_CSRF,
    app_module,
    client,
    demo,
)


@pytest.fixture
def bot(monkeypatch, demo):  # noqa: F811
    import control_client

    seen = {"get": [], "post": [], "answer": (200, {"ok": True, "title": "Automatic filters in #memes", "changes": [{"name": "Caps", "before": "Allow", "after": "Filter"}]})}

    async def get(path, params=None):
        if path == "/control/servers":
            return 200, {"ok": True, "servers": []}
        assert path == "/control/history"
        seen["get"].append(params)
        return 200, {"ok": True, **demo["history"]}

    async def authority(guild_id, user_id):
        return {"guild_found": True, "member_found": True, "is_admin": True}

    async def post(path, payload):
        seen["post"].append((path, payload))
        return seen["answer"]

    monkeypatch.setattr(control_client, "is_configured", lambda: True)
    monkeypatch.setattr(control_client, "get", get)
    monkeypatch.setattr(control_client, "get_authority", authority)
    monkeypatch.setattr(control_client, "post", post)
    return seen


def _undo(client, body, **cookies):  # noqa: F811
    return client.post(
        "/admin/111/history",
        content=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        cookies=cookies or _login_cookie(),
        follow_redirects=False,
    )


def test_the_demo_and_a_real_server_have_the_page(client, bot):  # noqa: F811
    assert 'href="/demo/history"' in client.get("/demo").text
    for home, page in (
        ("/demo", client.get("/demo/history")),
        ("/admin/111", client.get("/admin/111/history", cookies=_login_cookie())),
    ):
        assert page.status_code == 200
        assert "Automatic filters in #partners" in page.text
        assert "Same as server → Allow" in page.text
        # A name of the page's frame once broke these addresses.
        found = re.findall(r'<a href="([^"]*/history[^"]*)"', page.text)
        assert f"{home}/history" in found and f"{home}/history?topic=ai" in found
    assert client.get("/assets/history.js").status_code == 200


def test_what_somebody_looks_for_goes_to_the_bot(client, bot):  # noqa: F811
    page = client.get("/admin/111/history?topic=filters&who=102&older=9&x=1", cookies=_login_cookie())
    assert bot["get"] == [{"guild_id": 111, "user_id": 42, "topic": "filters", "who": "102", "older": "9"}]
    assert 'value="102" selected' in page.text
    assert "/admin/111/history?topic=ai&amp;who=102" in page.text.replace("&who", "&amp;who")


def test_an_undo_goes_to_the_bot_and_comes_back_to_the_same_list(client, bot):  # noqa: F811
    answer = _undo(client, f"csrf_token={_TEST_CSRF}&id=6&topic=filters&who=")
    assert bot["post"] == [("/control/history/undo", {"guild_id": 111, "user_id": 42, "id": "6"})]
    assert answer.status_code == 303
    assert answer.headers["location"] == "/admin/111/history?topic=filters"
    page = client.get("/admin/111/history", cookies=dict(answer.cookies))
    assert "Put back. Automatic filters in #memes: Caps: Filter." in page.text


def test_a_change_since_is_asked_about_and_the_answer_says_what_was_seen(client, bot):  # noqa: F811
    seen = '{"filter:caps": "<b>"}'
    bot["answer"] = (409, {"error": "x", "now": "Only tell staff", "seen": seen, "who": "Robin", "at": "2026-12-27T17:50:00+00:00"})
    page = _undo(client, f"csrf_token={_TEST_CSRF}&id=6").text
    assert "Changed again since." in page and "“Only tell staff”, by Robin" in page
    assert "<b>" not in page  # it is the bot's text, still never markup
    assert page.count('name="seen"') == 1 and "Yes, put it back" in page
    bot["answer"] = (200, {"ok": True, "title": "x", "changes": []})
    _undo(client, f"csrf_token={_TEST_CSRF}&id=6&seen=%7B%22a%22%3A+1%7D")
    assert bot["post"][-1][1]["seen"] == '{"a": 1}'


@pytest.mark.parametrize(
    ("answer", "words"),
    [
        ((400, {"error": "that channel is no longer there"}), "that channel is no longer there"),
        ((403, {"error": "you may not change this"}), "you may not change this"),
        ((502, {}), "Not confirmed. Look below"),
        ((200, {"ok": True, "title": "x", "warning": "Check the AI."}), "Check the AI."),
    ],
)
def test_the_page_says_when_it_did_not_work(client, bot, answer, words):  # noqa: F811
    bot["answer"] = answer
    done = _undo(client, f"csrf_token={_TEST_CSRF}&id=6")
    assert words in client.get("/admin/111/history", cookies=dict(done.cookies)).text


def test_nobody_without_a_sign_in_or_with_an_old_form_changes_anything(client, bot):  # noqa: F811
    _undo(client, "csrf_token=wrong&id=6")
    client.cookies.clear()
    assert _undo(client, f"csrf_token={_TEST_CSRF}&id=6", none="x").status_code == 303
    assert client.get("/admin/111/history", follow_redirects=False).status_code == 302
    assert bot["post"] == []


def test_conflict_when_entry_moved_to_older_page(client, bot):  # noqa: F811
    bot["answer"] = (409, {"now": "Private text", "seen": "old"})
    page = _undo(client, f"csrf_token={_TEST_CSRF}&id=999999").text
    assert "Nothing was overwritten" in page and "Show older" in page
    assert 'name="seen"' not in page and "Private text" not in page
