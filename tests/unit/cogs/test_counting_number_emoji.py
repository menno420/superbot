"""Number-depicting emoji and Unicode symbols in counting messages.

Owner report 2026-12-20: ``🕑0️⃣`` should count as 20. Symbols become bare
digits before tokenising, so they compose with neighbours like typed digits.
"""

from __future__ import annotations

import pytest

from utils.written_maths.parsing import parse_message


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("🕑0️⃣", 20),  # the owner's example: clock face + keycap
        ("2️⃣0️⃣", 20),  # fully-qualified keycaps
        ("2\u20e30\u20e3", 20),  # bare keycaps (no VS16)
        ("🔟", 10),
        ("🕛", 12),
        ("🕝", 2),  # half-hour faces read as their hour
        ("💯", 100),
        ("🥇", 1),
        ("🥉", 3),
        ("①⑨", 19),  # circled digits
        ("⑳", 20),
        ("⒇", 20),  # parenthesised
        ("２０", 20),  # full-width
        ("Ⅻ", 12),  # Roman-numeral character
        ("5²", 25),  # superscript = power
        ("🕑0️⃣ + 1", 21),  # emoji inside an expression
        # Codex P2s on #2480: parenthesised / Roman glyphs compose as digits,
        # and superscripts keep power precedence inside expressions.
        ("⑴⑵", 12),
        ("⒇0️⃣", 200),
        ("Ⅹ", 10),
        ("5² + 1", 26),
        ("2 * 3²", 18),
        ("<:twenty:123456>", 20),  # Discord custom emote by name
        ("<a:number_5:1>", 5),
        ("<:num_2:1><:num_0:2>", 20),
        # Discord's emoji picker adds a space after each emoji — the 2️⃣0️⃣ that
        # was rejected in production on 2026-12-20.
        ("2️⃣ 0️⃣", 20),
        ("🕑 0️⃣", 20),
        ("1️⃣ 0️⃣ 0️⃣", 100),
        ("2️⃣ 0️⃣ + 1", 21),
        ("<:num_2:1> <:num_0:2>", 20),
        ("2\u200d\ufe0f\u20e30\ufe0f\u20e3", 20),  # stray zero-width joiner
    ],
)
def test_number_symbols_parse(text, expected):
    assert parse_message(text) == expected


@pytest.mark.parametrize("text", ["🍕", "<:pepe:123>", "🕑🍕", "½"])
def test_non_number_emoji_still_rejected(text):
    assert parse_message(text) is None


def test_plain_inputs_unchanged():
    assert parse_message("2 0") == 2  # typed digits keep the old rule
    assert parse_message("42+1") == 43
    assert parse_message("21 +21") == 42
    assert parse_message("twenty one") == 21
