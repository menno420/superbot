"""An old screen that ends must not take the buttons of the new one with it.

discord.py keeps the buttons it listens to per message, under their names. Go
from a menu to a page and back, and the menu is there twice: the old copy still
runs out after three minutes. discord.py then removes its buttons *by name*, which
are by then the ones of the new copy: every press on it did nothing, without a
word. The same happens to a screen that is stopped right after the next is shown.

There is no public way to say "only your own", so this wraps the one function.
"""

from __future__ import annotations

from typing import Any

from discord.ui.view import ViewStore

_original = ViewStore.remove_view


def _remove_view(store: Any, view: Any) -> None:
    key = getattr(view, "_cache_key", None)
    others = {
        name: item
        for name, item in store._views.get(key, {}).items()
        if item.view is not None and item.view is not view
    }
    shown = store._synced_message_views.get(key)
    _original(store, view)
    if others:
        store._views.setdefault(key, {}).update(others)
    if shown is not None and shown is not view:
        store._synced_message_views[key] = shown


def install() -> None:
    """Put the guard in place. Safe to call twice."""
    ViewStore.remove_view = _remove_view  # type: ignore[method-assign,assignment]


__all__ = ["install"]
