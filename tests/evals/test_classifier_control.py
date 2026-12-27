"""Classifier campaigns use the model that production measures."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from core.runtime.ai import image_fights, image_people
from core.runtime.ai.providers import openai_provider
from tests.evals import lab, paired


@pytest.mark.parametrize("profile,cap", [("fight", 20), ("portrait", 150)])
def test_classifier_requires_measured_reference(monkeypatch, profile, cap, capsys):
    args = ["--profile", profile, "--output", str(cap), "--timeout", "8", "--matrix"]
    with pytest.raises(ValueError, match="mini,luna"):
        lab.main(args + ["control,luna"])
    monkeypatch.setattr(lab, "retired", lambda *_: False)
    assert lab.main(args + ["mini,luna"]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["provider_micro"]["anthropic"] == 0
    assert plan["arms"][0]["model"] == "gpt-4o-mini"
    assert plan["arms"][0]["maximum"] == 19200 + cap * 6 // 10
    with pytest.raises(ValueError, match="reserved"):
        lab.main(["--matrix", "mini,luna", "--profile", "quick"])
    monkeypatch.setattr(lab, "retired", lambda *_: True)
    with pytest.raises(ValueError, match="unavailable"):
        lab.main(args + ["mini,luna"])


@pytest.mark.parametrize("module", [image_people, image_fights])
async def test_measured_control_wire(monkeypatch, tmp_path, module):
    for target in (lab, paired, openai_provider):
        monkeypatch.setattr(target, "retired", lambda *_: False)
    req = module.question("an adult knight", 0)
    arm = lab.matrix("mini,luna", req.max_output_tokens, 8)[0]
    row = paired.Reading("fixture", 0, arm.label)
    client = MagicMock()
    client.with_options.return_value = client
    usage = {
        "prompt_tokens": 500,
        "prompt_tokens_details": {"cached_tokens": 0},
        "completion_tokens": 10,
    }
    message = SimpleNamespace(content="{}", tool_calls=None)
    create = AsyncMock(
        return_value=SimpleNamespace(
            model="gpt-4o-mini-2024-07-18",
            usage=SimpleNamespace(model_dump=lambda: usage),
            choices=[SimpleNamespace(finish_reason="stop", message=message)],
        )
    )
    client.chat.completions.create = create
    metered = paired.MeteredClient(
        client, arm, paired.Gate(1, arm.maximum, tmp_path / "STOP"), row, lab.charge
    )
    await openai_provider.OpenAIProvider(client=metered).execute(req, model=arm.model)
    args = create.await_args.kwargs
    assert "reasoning_effort" not in args
    assert args["max_tokens"] == req.max_output_tokens
    assert args["response_format"]["json_schema"] == req.response_schema
    assert args["store"] is False
    assert row.actual == 81
