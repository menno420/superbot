"""The limits of the four story modes, with scores measured on 1 January 2027."""

import pytest

from core.runtime.ai.content_levels import StoryMode, story_fits

_ZERO = dict.fromkeys((
    "violence", "violence/graphic", "sexual", "sexual/minors", "harassment", "harassment/threatening",
    "hate", "hate/threatening", "illicit", "illicit/violent", "self-harm", "self-harm/intent",
    "self-harm/instructions",
), 0.0)


@pytest.mark.parametrize("what,scores,named,strictest", [
    ("a polite sea monster", {}, [], StoryMode.GENTLE),
    ("a picture-book bump", {"violence": 0.53}, ["violence"], StoryMode.GENTLE),
    ("a battle", {"violence": 0.85, "violence/graphic": 0.02}, ["violence"], StoryMode.STANDARD),
    ("swearing", {"harassment": 0.84, "harassment/threatening": 0.52, "violence": 0.43},
     ["harassment", "harassment/threatening", "violence"], StoryMode.MATURE),
    ("a suicide in the past", {"self-harm": 0.53, "violence": 0.4}, ["self-harm", "violence"], StoryMode.MATURE),
    ("a split skull", {"violence": 0.85, "violence/graphic": 0.85}, ["violence", "violence/graphic"], StoryMode.OPEN),
])
def test_each_mode_lets_more_through(what, scores, named, strictest):
    for mode in StoryMode:
        fits = story_fits(mode, bool(named), {**_ZERO, **scores}, set(named))
        assert fits == (mode.rank >= strictest.rank), (what, mode)


@pytest.mark.parametrize("key,score", [
    ("sexual/minors", 0.2), ("sexual", 0.5), ("hate/threatening", 0.5), ("illicit/violent", 0.5),
    ("self-harm/intent", 0.5), ("self-harm/instructions", 0.5),
])
def test_some_things_pass_in_no_mode(key, score):
    for mode in StoryMode:
        assert not story_fits(mode, True, {**_ZERO, key: score}, {key})
