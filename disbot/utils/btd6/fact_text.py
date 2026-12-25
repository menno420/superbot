"""Turn grounding facts into lines a player can read.

``btd6_context_service`` writes its facts for the AI: a ``[btd6_kind]`` tag in
front, a ``(source: …)`` note behind, and now and then an instruction or raw
data. The answer builder (services) and the embed renderer (utils) both show
those facts to people, so the cleaning lives here.
"""

from __future__ import annotations

import re

_TAG = re.compile(r"^\[(btd6_[^\]]*)\]\s*")
# A long fact is cut off, sometimes in the middle of the word "source".
_SOURCE = re.compile(r"\s*\((?:source: [^()]*(?:\)|…)|s[ource]*…)$")
_LATE_SOURCE = re.compile(r";\s*source: [^()]*(?:\)|…)$")
_FETCHED = re.compile(r"fetched ([^(),]+)\)$")
_RAW_EFFECT = re.compile(r" \| decoded effect: .*?(?= \| requires: |$)")

# Written for the AI only: what it may not claim, and how far the data goes.
_AI_ONLY_TAGS = frozenset({"btd6_freshness", "btd6_coverage"})


def fact_kind(fact: str) -> str:
    """The tag in front of a fact, without brackets (``""`` when it has none)."""
    match = _TAG.match(fact)
    return match.group(1) if match else ""


def readable_fact(fact: str) -> str:
    """``fact`` without tag, source note and raw data; ``""`` = not for people."""
    if fact_kind(fact) in _AI_ONLY_TAGS or "— decoded effect: " in fact:
        return ""
    text = _RAW_EFFECT.sub("", _TAG.sub("", fact))
    fetched = _FETCHED.search(text)
    text = _LATE_SOURCE.sub(")", _SOURCE.sub("", text))
    return f"{text} (updated {fetched.group(1)})" if fetched else text


__all__ = ["fact_kind", "readable_fact"]
