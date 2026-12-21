"""Every literal ``discord.SelectOption(value=...)`` must be non-empty.

Discord rejects a select option whose value is an empty string (HTTP 400),
so the whole interaction fails. The 2026-12-20 fresh-server test hit it on
the Creatures panel's Dex button ("An error occurred. Please try again.",
twice); the role-menu card picker carried the same latent bug.
"""

from __future__ import annotations

import ast
from pathlib import Path

_DISBOT = Path(__file__).resolve().parents[3] / "disbot"


def _empty_value_options() -> list[str]:
    hits: list[str] = []
    for path in _DISBOT.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = (
                func.attr
                if isinstance(func, ast.Attribute)
                else getattr(func, "id", "")
            )
            if name != "SelectOption":
                continue
            for kw in node.keywords:
                if (
                    kw.arg == "value"
                    and isinstance(kw.value, ast.Constant)
                    and kw.value.value == ""
                ):
                    hits.append(f"{path.relative_to(_DISBOT)}:{node.lineno}")
    return hits


def test_no_select_option_has_an_empty_literal_value():
    assert _empty_value_options() == []


def test_role_card_picker_none_option_clears_the_card():
    import asyncio
    from unittest.mock import AsyncMock, MagicMock

    from views.roles.role_menu_builder import _NO_CARD, _CardPickView

    builder = MagicMock()
    builder.card_template = "banner"
    builder._rerender = AsyncMock()
    builder._author = MagicMock()
    view = _CardPickView(builder)
    option_values = [o.value for o in view._select.options]
    assert _NO_CARD in option_values and "" not in option_values
    view._select._values = [_NO_CARD]
    interaction = MagicMock()
    interaction.response.edit_message = AsyncMock()
    asyncio.run(view._on_pick(interaction))
    assert builder.card_template is None
