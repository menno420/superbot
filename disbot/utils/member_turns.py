"""One thing at a time for each member of a server.

An action that reads first and writes later ("how many eggs are there? pay them")
goes wrong when the same member presses twice at the same moment: both presses read
the same eggs. ``@one_at_a_time`` makes the second press wait for the first, so it
reads what the first one left behind. Other members never wait for each other.

This works inside one process, and there is only ever one: ``utils/db/runtime_lock``
refuses a second bot. A database lock would hold a connection while the action asks
for more of them, and with ten presses at once the pool would be empty for good.
"""

from __future__ import annotations

import asyncio
import functools
import inspect
from collections.abc import Awaitable, Callable
from typing import ParamSpec, TypeVar
from weakref import WeakValueDictionary

P = ParamSpec("P")
R = TypeVar("R")


class _Turn:
    """The lock of one member, and the task that has it."""

    __slots__ = ("__weakref__", "lock", "task")

    def __init__(self) -> None:
        self.lock = asyncio.Lock()
        self.task: asyncio.Task[object] | None = None


# A retained traceback can outlive a worker loop. A contended asyncio lock
# belongs to that loop, even after release. Keep the existing weak lifetime.
_turns: WeakValueDictionary[tuple[asyncio.AbstractEventLoop, int, int], _Turn] = (
    WeakValueDictionary()
)


def one_at_a_time(action: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
    """Let *action* run once at a time for each ``(guild_id, user_id)``.

    One such action may call another: the task that has the turn keeps it.
    """
    signature = inspect.signature(action)
    if not {"guild_id", "user_id"} <= signature.parameters.keys():
        msg = f"{action.__name__} needs a guild_id and a user_id"
        raise TypeError(msg)

    @functools.wraps(action)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        given = signature.bind(*args, **kwargs).arguments
        key = (
            asyncio.get_running_loop(),
            int(given["guild_id"]),
            int(given["user_id"]),
        )
        turn = _turns.get(key)
        if turn is None:
            turn = _turns[key] = _Turn()
        me = asyncio.current_task()
        if turn.task is me:
            return await action(*args, **kwargs)
        async with turn.lock:
            turn.task = me
            try:
                return await action(*args, **kwargs)
            finally:
                turn.task = None

    wrapper.one_at_a_time = True  # type: ignore[attr-defined]
    return wrapper


__all__ = ["one_at_a_time"]
