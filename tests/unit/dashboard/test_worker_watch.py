"""Availability stays independent of the worker and of the dashboard web UI."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from dashboard import worker_watch as watch


def test_outage_and_recovery_require_consecutive_probes():
    w = watch.Watch()
    for ok in (False, False, True, False, False):
        assert not w.observe(ok)
    assert "missed" in w.observe(False)
    assert w.observe(False)  # delivery failed: retry next tick
    w.alerted = True
    for ok in (False, True, False, True):
        assert not w.observe(ok)
    assert "ready again" in w.observe(True)


@pytest.mark.parametrize(
    "code,payload,ready",
    [
        (200, {"status": "ready", "accepting_commands": True}, True),
        (200, {"status": "ready", "accepting_commands": False}, False),
        (503, {"status": "ready", "accepting_commands": True}, False),
        (200, [], False),
    ],
)
async def test_exact_ready_contract(code, payload, ready):
    client = AsyncMock()
    client.get.return_value = httpx.Response(code, json=payload)
    assert await watch.ready(client) is ready
    client.get.assert_awaited_once_with("http://worker.railway.internal:8080/ready")


async def test_probe_timeout():
    client = AsyncMock()
    client.get.side_effect = httpx.ReadTimeout("test")
    assert not await watch.ready(client)


async def test_disabled_or_invalid_hook_never_probes(monkeypatch, caplog):
    run = AsyncMock()
    monkeypatch.setattr(watch, "run", run)
    for url in (
        "",
        "https://unrelated.example/api/webhooks/123456789012345678/private-test",
    ):
        monkeypatch.setenv("WORKER_ALERT_WEBHOOK", url)
        async with watch.lifespan(None):
            pass
    run.assert_not_called()
    assert "private-test" not in caplog.text


def test_discord_only_delivery(monkeypatch):
    make = MagicMock()
    make.return_value.getresponse.return_value = SimpleNamespace(status=200)
    monkeypatch.setattr(watch.http.client, "HTTPSConnection", make)
    assert watch.notify("/api/webhooks/1/test", "down")
    assert make.call_args.args == ("discord.com",)
    assert '"parse": []' in make.return_value.request.call_args.args[2]
    make.return_value.close.assert_called_once()
