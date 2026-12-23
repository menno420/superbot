"""A member's own BTD6 stats, read once with their Open Access Key.

Migration 040 kept ``/btd6/save/:oakID`` out of the source registry until the
key had a privacy design. This is it:

* the key comes from a private form and is stored only when the member asks for
  it, in a table of its own that "forget" really deletes from;
* it is never logged, audited or put in an error (see
  :func:`services.btd6_fetch_service.fetch_player_document`);
* the documents are not written to the facts tables either; the caller keeps
  the parsed numbers in memory while the member looks at them.

Ninja Kiwi answers "unknown key" with HTTP 200 and ``success: false``. After a
big game update the public document can be missing for some days while the save
still works, so either of the two is enough to show something.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from services import btd6_fetch_service
from utils.db import btd6_player_keys

logger = logging.getLogger("bot.services.btd6_profile")

_ATTEMPTS = 3
_RETRY_PAUSE = 1.0
_COOLDOWN_SECONDS = 15.0
_MAX_PARALLEL = 4
# A click must be answered within three seconds, and this read comes first.
_KEY_READ_TIMEOUT = 1.5

_slots = asyncio.Semaphore(_MAX_PARALLEL)
_last_lookup: dict[int, float] = {}


class ProfileError(Exception):
    """Base for the outcomes a member gets told about."""


class InvalidKeyError(ProfileError):
    """The text is not a key, or Ninja Kiwi does not know it (any more)."""


class ProfileUnavailableError(ProfileError):
    """Ninja Kiwi gave no usable answer; trying later may work."""


class KeyStorageError(ProfileError):
    """The database could not read or change the remembered key."""


class LookupCooldownError(ProfileError):
    """The member asked again too soon."""

    def __init__(self, seconds: int) -> None:
        super().__init__(f"wait {seconds}s")
        self.seconds = seconds


@dataclass(frozen=True)
class PlayerProfile:
    """The two raw documents; an unavailable one is an empty dict."""

    save: dict[str, Any] = field(default_factory=dict, repr=False)
    public: dict[str, Any] = field(default_factory=dict, repr=False)


def _claim_lookup(user_id: int) -> None:
    now = time.monotonic()
    for uid, at in list(_last_lookup.items()):
        if now - at >= _COOLDOWN_SECONDS:
            del _last_lookup[uid]
    at = _last_lookup.get(user_id)
    if at is not None:
        raise LookupCooldownError(max(1, round(_COOLDOWN_SECONDS - (now - at))))
    _last_lookup[user_id] = now


async def _document(kind: str, key: str) -> dict[str, Any]:
    for attempt in range(_ATTEMPTS):
        if attempt:
            await asyncio.sleep(_RETRY_PAUSE)
        try:
            payload = json.loads(
                await btd6_fetch_service.fetch_player_document(kind, key),
            )
        except (btd6_fetch_service.BTD6FetchHTTPError, ValueError):
            continue
        if not isinstance(payload, dict):
            continue
        body = payload.get("body")
        if payload.get("success") and isinstance(body, dict) and body:
            return body
        if "invalid" in str(payload.get("error") or "").lower():
            raise InvalidKeyError
        if payload.get("reason") == "Rate limit":
            break
    raise ProfileUnavailableError


async def _settled(kind: str, key: str) -> dict[str, Any] | ProfileError:
    """The document, or the reason there is none (one may fail alone)."""
    try:
        return await _document(kind, key)
    except ProfileError as exc:
        return exc


async def load_profile(user_id: int, raw_key: str) -> PlayerProfile:
    """Read the member's save and public profile with their key."""
    key = raw_key.strip()
    if not btd6_fetch_service.is_player_key(key):
        raise InvalidKeyError
    _claim_lookup(user_id)
    async with _slots:
        save, public = await asyncio.gather(
            _settled("save", key),
            _settled("users", key),
        )
    if isinstance(save, ProfileError) and isinstance(public, ProfileError):
        if isinstance(save, InvalidKeyError) or isinstance(public, InvalidKeyError):
            raise InvalidKeyError
        logger.info("btd6 player lookup: no usable answer from Ninja Kiwi")
        raise ProfileUnavailableError
    return PlayerProfile(
        save={} if isinstance(save, ProfileError) else save,
        public={} if isinstance(public, ProfileError) else public,
    )


def _storage_error(action: str, exc: Exception) -> KeyStorageError:
    # Only the type: a database error's text can quote the key.
    logger.warning("btd6 player key: %s failed (%s)", action, type(exc).__name__)
    return KeyStorageError(action)


async def remembered_key(user_id: int) -> str | None:
    """The key the member asked the bot to remember, if any."""
    failure: KeyStorageError
    try:
        return await asyncio.wait_for(
            btd6_player_keys.get_key(user_id),
            _KEY_READ_TIMEOUT,
        )
    except Exception as exc:  # noqa: BLE001 - reported without its text
        failure = _storage_error("read", exc)
    raise failure


async def remember_key(user_id: int, raw_key: str) -> None:
    """Remember a key. Only call this when the member asked for it."""
    key = raw_key.strip()
    if not btd6_fetch_service.is_player_key(key):
        raise InvalidKeyError
    failure: KeyStorageError
    try:
        await btd6_player_keys.upsert_key(user_id, key)
        return
    except Exception as exc:  # noqa: BLE001 - reported without its text
        failure = _storage_error("save", exc)
    raise failure


async def forget_key(user_id: int) -> None:
    """Delete the member's remembered key."""
    failure: KeyStorageError
    try:
        await btd6_player_keys.delete_key(user_id)
        return
    except Exception as exc:  # noqa: BLE001 - reported without its text
        failure = _storage_error("delete", exc)
    raise failure


__all__ = [
    "InvalidKeyError",
    "KeyStorageError",
    "LookupCooldownError",
    "PlayerProfile",
    "ProfileError",
    "ProfileUnavailableError",
    "forget_key",
    "load_profile",
    "remember_key",
    "remembered_key",
]
