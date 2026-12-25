"""Remove possible Ninja Kiwi player keys before content is copied."""

import re

_PLAYER_KEY = re.compile(r"oak_[a-z0-9_-]+", re.IGNORECASE)
REDACTED_KEY = "[private key removed]"


def redact_player_keys(text: str) -> str:
    return _PLAYER_KEY.sub(REDACTED_KEY, text)
