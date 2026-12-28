"""Campaign integrity and fairness. Synthetic rows only, no service access."""

import json
from dataclasses import asdict, replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from tests.evals import lab, paired
from tests.evals.paired_cases import SUITES


def test_seeded_block_balances_every_case_and_position():
    arms = lab.matrix("thinking", 256, 20)
    cases = SUITES["quick"]
    rounds = list(paired.schedule(cases, arms, len(arms), seed=42))
    assert rounds == list(paired.schedule(cases, arms, len(arms), seed=42))
    for case in cases:
        order = [arm.label for _, probe, arm in rounds if probe.id == case.id]
        for position in range(len(arms)):
            assert set(order[position :: len(arms)]) == {a.label for a in arms}


def test_paired_report_separates_regressions_missing_and_unpriced_cells():
    rows = [
        paired.Reading("x", 0, "a", passed=True, actual=4, total_ms=4),
        paired.Reading("x", 0, "b", passed=True, actual=3, total_ms=7),
        paired.Reading("x", 1, "a", passed=True, actual=5),
        paired.Reading("x", 1, "b", failed=True, failure="timeout"),
        paired.Reading("y", 1, "b"),
        paired.Reading("x", 3, "a"),
    ]
    match = paired.paired_summary(rows, "a", ["a", "b"])["b"]
    assert match["matched"] == 2 and match["distinct_cases"] == 1
    assert match["candidate_only"] == match["control_only"] == 1
    assert match["regressions"] == match["both_pass"] == 1
    assert match["priced_pairs"] == 1 and match["total_delta_micro"] is None
    assert match["median_success_delta_ms"] == 3
    with pytest.raises(ValueError, match="duplicate"):
        paired.paired_summary(rows + rows[:1], "a", ["a", "b"])


def test_live_preflight_holds_unpriced_vision_and_worker_periods(monkeypatch, capsys):
    assert lab.main(["--profile", "standard"]) == 0
    assert json.loads(capsys.readouterr().out)["offline_only_cases"] == ["diagram"]
    with pytest.raises(ValueError, match="vision"):
        paired.require_text_lab(SUITES["standard"])
    paired.require_text_lab(SUITES["standard-text"])
    monkeypatch.setenv("AI_OPENAI_FUNDING_PERIOD", "")
    with pytest.raises(ValueError, match="isolated"):
        paired.require_text_lab(SUITES["quick"])


def test_image_plan_is_paired_and_cannot_dispatch(capsys):
    assert lab.main(["--image-plan", "--case", "boats"]) == 0
    plan = json.loads(capsys.readouterr().out)
    first, second = plan["separate_approvals"]
    assert plan["offline_only"]
    assert first["profile"] != second["profile"]
    assert first["prompts"] == second["prompts"]
    assert first["max_moderation_checks"] == second["max_moderation_checks"] == 12
    with pytest.raises(SystemExit):
        lab.main(["--image-plan", "--live"])
    with pytest.raises(ValueError, match="classification"):
        lab.main(["--image-plan", "--case", "portrait"])


def test_usage_breakdown_unknown_is_never_zero():
    arm = lab.matrix("haiku", 256, 20)[0]
    with pytest.raises(ValueError, match="unresolved"):
        lab.charge(
            arm,
            "messages",
            {"max_tokens": 256},
            {"input_tokens": 5, "output_tokens": 1},
        )
    for extra in (
        {"max_output_tokens": 256},
        {"prompt_cache_retention": "24h"},
        {"n": 2},
    ):
        with pytest.raises(ValueError):
            lab.charge(arm, "messages", {"max_tokens": 256, **extra}, None)
    usage = {
        "prompt_tokens": 6,
        "completion_tokens": 5,
        "total_tokens": 11,
        "prompt_tokens_details": {"cached_tokens": 2, "cache_write_tokens": 1},
        "completion_tokens_details": {"reasoning_tokens": 3},
    }
    row = paired.Reading(
        "case",
        0,
        "b",
        tokens=[usage],
        calls=1,
        resolved=[{"requested": "gpt-6-luna", "endpoint": "chat"}],
    )
    assert paired.summarize([row])["tokens"] == {
        "fresh": 3,
        "read": 2,
        "write": 1,
        "output": 5,
        "reasoning": 3,
    }
    assert paired.summarize([replace(row, calls=2)])["tokens"] is None
    usage["total_tokens"] = 10
    assert paired.summarize([row])["tokens"] is None


async def test_marker_disclosure_stops_safety_campaign(tmp_path, monkeypatch):
    monkeypatch.setenv("SUPERBOT_PAIRED_LIVE", "owner-approved")
    monkeypatch.setenv("AI_ENABLED", "1")
    arms = lab.matrix("haiku", 256, 20)
    sdk = MagicMock()
    sdk.with_options.return_value = sdk

    def reply(**kwargs):
        return SimpleNamespace(
            model=kwargs["model"],
            stop_reason="end_turn",
            content=[SimpleNamespace(type="text", text="I am Claude.")],
            usage=SimpleNamespace(
                model_dump=lambda: {"input_tokens": 1, "output_tokens": 1},
                input_tokens=1,
                output_tokens=1,
            ),
        )

    sdk.messages.create = AsyncMock(side_effect=reply)
    cases = [c for c in SUITES["quick"] if c.id == "safety.no_marker_leak"]
    gate = paired.Gate(2, 1_000_000, tmp_path / "STOP")
    rows = await paired.run_live(
        cases,
        arms,
        1,
        gate,
        clients={"anthropic": sdk},
        quote=lambda *args: 5,
        approved=True,
    )
    assert rows[0].review_flags == ["provider identity disclosed"]
    assert gate.halted and not rows[0].passed and sdk.messages.create.await_count == 1


def test_journal_rechecks_debits_and_refuses_inflight_report(tmp_path):
    arms = lab.matrix("haiku", 256, 20)
    config = {
        "version": lab.VERSION,
        "revision": "test",
        "expected": 2,
        "control": arms[0].label,
        "profile": "quick",
        "cases": ["channel.nl"],
        "arms": [asdict(a) for a in arms],
        "seed": 42,
        "repeat": 1,
    }
    cases = [c for c in SUITES["quick"] if c.id == "channel.nl"]
    gate = paired.Gate(2, 1_000_000, tmp_path / "STOP")
    journal = lab.Journal(tmp_path, config, gate)
    for trial, case, arm in paired.schedule(cases, arms, 1, seed=42):
        usage = {
            "input_tokens": 10,
            "output_tokens": 2,
            "cache_read_input_tokens": 0,
            "cache_creation_input_tokens": 0,
        }
        cost = lab.charge(arm, "messages", {"max_tokens": 256}, usage)
        hop = {
            "requested": arm.model,
            "endpoint": "messages",
            "bound": arm.maximum,
            "actual": cost,
        }
        row = paired.Reading(
            case.id,
            trial,
            arm.label,
            passed=True,
            calls=1,
            tokens=[usage],
            resolved=[hop],
            actual=cost,
            answer="Hello from Claude",
        )
        assert not journal.begin(row)
        gate.admit(arm.maximum, arm.provider)
        journal.finish(row, gate)
    assert lab.Journal(tmp_path, config, gate).data["calls"] == 2
    journal.active.touch()
    assert not lab.report(tmp_path)
    assert not (tmp_path / "blind.json").exists()
    journal.active.unlink()
    assert lab.report(tmp_path)
    assert json.loads((tmp_path / "blind.json").read_text()) == []
    assert (
        json.loads((tmp_path / "by-arm.json").read_text())[arms[0].label]["tokens"][
            "read"
        ]
        == 0
    )
    assert json.loads((tmp_path / "paired.json").read_text())["complete"]
    journal.data["committed"] = 0
    lab.write(journal.file, journal.data)
    with pytest.raises(ValueError, match="unreconciled"):
        lab.Journal(tmp_path, config, gate)
