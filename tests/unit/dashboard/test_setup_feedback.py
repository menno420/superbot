"""The setup page must explain dependent actions before accepting changes."""

from __future__ import annotations

from tests.unit.dashboard.test_app import _send, app_module, client  # noqa: F401


def test_setup_explains_activation_and_independent_writes(client):  # noqa: F811
    page = client.get("/demo/setup")
    assert page.status_code == 200
    text = page.text
    warning = text.index("Saving turns on Welcome and join greetings")
    assert warning < text.index('id="welcome-channel"')
    assert "direct messages and newcomer roles may resume" in text
    assert "Attach Files" in text
    assert "Each step works as soon as you save it" not in text


def test_save_warning_is_not_a_clean_success_or_a_retry(client, monkeypatch):
    form = {"subsystem": "ai", "name": "enabled", "value": "true"}
    message = "Saved. Check AI settings."
    sent, answer = _send(client, monkeypatch, "/admin/111/settings", form,
                         (200, {"ok": True, "warning": message}))
    assert sent == [("/control/settings", form)]
    assert answer == {"ok": False, "saved": True, "message": message}
    _, unknown = _send(client, monkeypatch, "/admin/111/settings", form, (503, {}))
    assert not unknown["ok"] and unknown["uncertain"]
    assert "Reload" in unknown["message"]


def test_feature_editor_carries_saved_warning(client, monkeypatch):
    form = {"feature": "ai", "enabled": "enabled"}
    message = "Saved. Reload and verify AI settings."
    sent, answer = _send(client, monkeypatch, "/admin/111/feature", form,
                         (200, {"ok": True, "warning": message}))
    assert sent == [("/control/feature", {"feature": "ai", "enabled": True})]
    assert answer == {"ok": False, "saved": True, "message": message}
