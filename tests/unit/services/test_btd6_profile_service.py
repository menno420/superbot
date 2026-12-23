"""The player lookup: outcomes a member sees, and that the key never leaks."""

from __future__ import annotations

import asyncio
import json
import logging
import traceback

import pytest

from services import btd6_fetch_service as fetch
from services import btd6_profile_service as profiles

KEY = "oak_0123456789abcdefTEST"
_UNKNOWN = {"success": False, "error": "This endpoint requires an OAK id. An invalid oak ID was given"}


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    profiles._last_lookup.clear()
    monkeypatch.setattr(profiles, "_RETRY_PAUSE", 0)


def _answers(monkeypatch, **by_kind):
    calls = []

    async def fake_get(url, *, timeout):
        calls.append(url)
        kind = url.split("/")[-2]
        answer = by_kind[kind]
        if isinstance(answer, list):
            answer = answer.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return (answer if isinstance(answer, str) else json.dumps(answer)), 200

    monkeypatch.setattr(fetch, "_http_get", fake_get)
    return calls


def _ok(**body):
    return {"success": True, "error": None, "body": body}


async def test_reads_both_documents(monkeypatch):
    calls = _answers(monkeypatch, save=_ok(xp=1), users=_ok(rank=2))
    profile = await profiles.load_profile(1, f"  {KEY} ")
    assert (profile.save, profile.public) == ({"xp": 1}, {"rank": 2})
    assert sorted(calls) == [
        f"https://data.ninjakiwi.com/btd6/{kind}/{KEY}" for kind in ("save", "users")
    ]


@pytest.mark.parametrize(
    "raw",
    ["", "hello", "oak_", "OAK_12345", "oak_12/../x", "oak_1234?a=b", "oak_12 34"],
)
async def test_text_that_is_no_key_never_reaches_the_network(monkeypatch, raw):
    calls = _answers(monkeypatch)
    with pytest.raises(profiles.InvalidKeyError):
        await profiles.load_profile(1, raw)
    assert calls == []


async def test_unknown_key(monkeypatch):
    calls = _answers(monkeypatch, save=_UNKNOWN, users=_UNKNOWN)
    with pytest.raises(profiles.InvalidKeyError):
        await profiles.load_profile(1, KEY)
    assert len(calls) == 2  # a definite answer is not retried


async def test_a_failed_download_is_retried(monkeypatch):
    _answers(
        monkeypatch,
        save=[TimeoutError(), "<html>", _ok(xp=1)],
        users=_ok(rank=2),
    )
    assert (await profiles.load_profile(1, KEY)).save == {"xp": 1}


async def test_one_missing_document_still_shows_the_other(monkeypatch):
    down = {"success": False, "error": "Cannot load public profile."}
    _answers(monkeypatch, save=_ok(xp=1), users=down)
    assert (await profiles.load_profile(1, KEY)).public == {}


async def test_ninja_kiwi_down(monkeypatch):
    _answers(monkeypatch, save=TimeoutError(), users=TimeoutError())
    with pytest.raises(profiles.ProfileUnavailableError):
        await profiles.load_profile(1, KEY)


async def test_cooldown_is_per_member(monkeypatch):
    _answers(monkeypatch, save=_ok(xp=1), users=_ok(rank=2))
    await profiles.load_profile(1, KEY)
    with pytest.raises(profiles.LookupCooldownError):
        await profiles.load_profile(1, KEY)
    await profiles.load_profile(2, KEY)


@pytest.mark.parametrize(
    "failure",
    [
        RuntimeError(f"cannot connect to https://x/{KEY}"),
        fetch.BTD6FetchHTTPError("(http)", 500, f"error for {KEY}"),
    ],
)
async def test_the_key_is_in_no_error_and_no_log(monkeypatch, caplog, failure):
    caplog.set_level(logging.DEBUG)
    _answers(monkeypatch, save=failure, users=failure)
    with pytest.raises(fetch.BTD6FetchHTTPError) as direct:
        await fetch.fetch_player_document("save", KEY)
    with pytest.raises(profiles.ProfileUnavailableError) as whole:
        await profiles.load_profile(1, KEY)
    for err in (direct.value, whole.value):
        assert KEY not in "".join(traceback.format_exception(err))
    assert KEY not in caplog.text


async def test_only_the_two_known_documents(monkeypatch):
    _answers(monkeypatch)
    with pytest.raises(fetch.BTD6FetchRefusedError):
        await fetch.fetch_player_document("races", KEY)


# --- the remembered key -------------------------------------------------------


async def test_remember_read_and_forget_go_to_the_members_own_row(monkeypatch):
    rows: dict[int, str] = {}

    async def upsert(user_id, key):
        rows[user_id] = key

    async def get(user_id):
        return rows.get(user_id)

    async def delete(user_id):
        rows.pop(user_id, None)

    monkeypatch.setattr(profiles.btd6_player_keys, "upsert_key", upsert)
    monkeypatch.setattr(profiles.btd6_player_keys, "get_key", get)
    monkeypatch.setattr(profiles.btd6_player_keys, "delete_key", delete)
    await profiles.remember_key(1, f" {KEY} ")
    assert await profiles.remembered_key(1) == KEY
    assert await profiles.remembered_key(2) is None
    await profiles.forget_key(1)
    assert rows == {}
    with pytest.raises(profiles.InvalidKeyError):
        await profiles.remember_key(1, "hello")


@pytest.mark.parametrize(
    "name,call",
    [
        ("get_key", lambda: profiles.remembered_key(1)),
        ("upsert_key", lambda: profiles.remember_key(1, KEY)),
        ("delete_key", lambda: profiles.forget_key(1)),
    ],
)
async def test_a_database_error_does_not_show_the_key(monkeypatch, caplog, name, call):
    async def broken(*_args):
        raise RuntimeError(f"row contains {KEY}")

    monkeypatch.setattr(profiles.btd6_player_keys, name, broken)
    with pytest.raises(profiles.KeyStorageError) as err:
        await call()
    assert KEY not in "".join(traceback.format_exception(err.value))
    assert KEY not in caplog.text
    assert "RuntimeError" in caplog.text


async def test_a_slow_database_does_not_hold_up_the_click(monkeypatch):
    async def stuck(_user_id):
        await asyncio.sleep(60)

    monkeypatch.setattr(profiles.btd6_player_keys, "get_key", stuck)
    monkeypatch.setattr(profiles, "_KEY_READ_TIMEOUT", 0.01)
    with pytest.raises(profiles.KeyStorageError):
        await profiles.remembered_key(1)


def test_the_key_read_leaves_time_to_answer():
    assert profiles._KEY_READ_TIMEOUT <= 2
