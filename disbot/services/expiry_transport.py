"""Fence retries inside discord.py and aiohttp during a timer removal."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar

import aiohttp


class ExpiryStoppedError(RuntimeError):
    """Leave the existing expiry marker for private staff review."""


_check: ContextVar[Callable[[], None] | None] = ContextVar("expiry_check", default=None)


async def _before_headers(
    _session: aiohttp.ClientSession,
    _context: object,
    params: aiohttp.TraceRequestHeadersSentParams,
) -> None:
    check = _check.get()
    if check is not None and params.method == "DELETE":
        check()


def expiry_trace() -> aiohttp.TraceConfig:
    """Attach once to the bot HTTP client, leaving normal requests unchanged."""
    trace = aiohttp.TraceConfig()
    # aiohttp calls this before serializing each header block, including on
    # a reconnect within one request. A request-start hook misses that retry.
    trace.on_request_headers_sent.append(_before_headers)
    return trace


@contextmanager
def single_expiry_send(current: Callable[[], bool]) -> Iterator[None]:
    """Permit one wire attempt while the member turn and marker are held."""
    sent = False

    def check() -> None:
        nonlocal sent
        if sent or not current():
            raise ExpiryStoppedError
        sent = True

    token = _check.set(check)
    try:
        yield
    finally:
        _check.reset(token)
