"""Real discord.py and aiohttp transport, isolated to a loopback test server."""

import asyncio

import discord
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from services.expiry_transport import (
    ExpiryStoppedError,
    expiry_trace,
    single_expiry_send,
)


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["reset", "server", "stale"])
async def test_expiry_never_replays_a_delete_after_regrant(monkeypatch, failure):
    seen = []

    async def remove(request):
        role = request.match_info["role"]
        seen.append(role)
        if role == "3" and len(seen) == 1:
            # The first removal succeeded and staff restored access before
            # the client saw the reply. A second DELETE would undo it.
            if failure == "reset":
                request.transport.close()
            return web.Response(status=500)
        return web.Response(status=204)

    async def login(request):
        return web.json_response({"id": "1"})

    app = web.Application()
    app.router.add_get("/users/@me", login)
    app.router.add_delete("/guilds/1/members/2/roles/{role}", remove)
    async with TestServer(app) as server:
        monkeypatch.setattr(
            discord.http.Route, "BASE", str(server.make_url("/")).rstrip("/")
        )
        client = discord.Client(
            intents=discord.Intents.none(), http_trace=expiry_trace()
        )
        async with client:
            await client.http.static_login("loopback")
            with (
                pytest.raises(ExpiryStoppedError),
                single_expiry_send(lambda: failure != "stale"),
            ):
                await client.http.remove_role(1, 2, 3)
            assert seen == ([] if failure == "stale" else ["3"])
            # Both normal requests and independent member turns still work.
            await client.http.remove_role(1, 2, 4)

            async def expire(role):
                with single_expiry_send(lambda: True):
                    await client.http.remove_role(1, 2, role)

            await asyncio.gather(expire(5), expire(6))
            assert sorted(seen[-3:]) == ["4", "5", "6"]
