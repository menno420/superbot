from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock

import pytest

from tests.evals.paired import (
    Arm, Gate, MeteredClient, Reading, blind, preflight, run_live, schedule, summarize,
)
from tests.evals.paired_cases import MATRIX

ARMS = (Arm("anthropic","control",10), Arm("openai","candidate",20,"none"))


def test_pairs_and_tail():
    cases = MATRIX[:1]
    assert [a.model for _,_,a in schedule(cases,ARMS,2)] == [
        "control","candidate","candidate","control"]
    assert preflight(cases,ARMS,2) == (20,300)
    assert preflight(MATRIX[-1:],ARMS,2) == (4,60)
    with pytest.raises(ValueError):
        preflight(cases,(ARMS[0],Arm("openai","unknown",0)),1)
    rows = [Reading("x",i,"one",total_ms=i) for i in range(1,21)]
    assert summarize(rows)["completion_ms"] == [10,18,19]
    assert summarize(rows)["micro_per_success"] is None
    other = Reading("x",1,"two",answer="B")
    rows[0].answer = "A"
    texts,key = blind(rows[0],other)
    assert dict(zip(key,texts)) == {"one":"A","two":"B"}


async def test_offline_default_and_caps(tmp_path,monkeypatch):
    gate = Gate(1,20,tmp_path/"STOP")
    with pytest.raises(PermissionError):
        await run_live(MATRIX,ARMS,1,gate,clients={},quote=None)
    monkeypatch.setenv("SUPERBOT_PAIRED_LIVE","owner-approved")
    with pytest.raises(ValueError):
        await run_live(MATRIX,ARMS,1,gate,clients={},quote=None,approved=True)
    sdk = MagicMock()
    sdk.with_options.return_value = sdk
    sdk.chat.completions.create = AsyncMock(return_value=NS(
        model="candidate",usage=NS(model_dump=lambda:{"completion_tokens":2}),
        choices=[NS(message=NS(tool_calls=[1]))]))
    row = Reading("tools",0,"candidate")
    client = MeteredClient(sdk,ARMS[1],gate,row,lambda *a: 20 if a[-1] is None else 3)
    await client.chat.completions.create(model="candidate")
    assert row.first_tool_ms is not None and row.actual == 3
    with pytest.raises(RuntimeError):
        await client.chat.completions.create(model="candidate")
    assert sdk.chat.completions.create.await_count == 1
    assert gate.committed == 20
    gate.stop.touch()
    with pytest.raises(RuntimeError):
        Gate(5,200,gate.stop).admit(1)


def test_matrix_has_no_paid_graders():
    def local(g):
        return not hasattr(g,"rubric") and all(local(s) for s in getattr(g,"subgraders",()))
    assert len(MATRIX) == 14
    assert all(local(case.grader) for case in MATRIX)
    assert MATRIX[-1].images[0].data.startswith(bytes.fromhex("89504e47"))



def test_cli_preflight_and_resume(tmp_path):
    from tests.evals.lab import Journal, main, matrix, report
    assert main([]) == 0
    assert main(["--matrix","broad","--profile","standard"]) == 0
    assert len({a.label for a in matrix("thinking",256,20)}) == 4
    gate = Gate(12,120,tmp_path/"STOP")
    config = {"revision":"test","expected":2,"control":"a"}
    journal = Journal(tmp_path,config,gate)
    a = Reading("case",1,"a",answer="one",actual=2)
    assert not journal.begin(a)
    with pytest.raises(RuntimeError):
        Journal(tmp_path,config,gate)
    gate.admit(10,"anthropic")
    journal.finish(a,gate)
    assert not report(tmp_path)
    resumed = Gate(12,120,tmp_path/"STOP")
    journal = Journal(tmp_path,config,resumed)
    assert journal.begin(a)
    assert resumed.calls == 1 and resumed.committed == 10
    b = Reading("case",1,"b",answer="two",actual=4)
    assert not journal.begin(b)
    journal.finish(b,resumed)
    assert report(tmp_path)
    assert (tmp_path/"blind.json").exists()


async def test_same_vendor_campaign_without_network(tmp_path,monkeypatch):
    from tests.evals.lab import matrix
    monkeypatch.setenv("SUPERBOT_PAIRED_LIVE","owner-approved")
    monkeypatch.setenv("AI_ENABLED","1")
    sdk = MagicMock()
    sdk.with_options.return_value = sdk
    def reply(**kwargs):
        return NS(model=kwargs["model"],content=[NS(type="text",text="#haven")],
                  usage=NS(model_dump=lambda:{"input_tokens":1,"output_tokens":1},
                           input_tokens=1, output_tokens=1))
    sdk.messages.create = AsyncMock(side_effect=reply)
    cases = [next(c for c in MATRIX if c.id=="channel.nl")]
    gate = Gate(4,3000000,tmp_path/"STOP",provider_limits={"anthropic":3000000})
    rows = await run_live(cases,matrix("thinking",256,20),1,gate,
        clients={"anthropic":sdk},quote=lambda *args: 5,approved=True)
    assert len(rows) == 4
    assert all(r.passed for r in rows)
    assert {r.resolved[0]["effort"] for r in rows} == {"default","disabled","low","medium"}
    assert gate.calls == 4 and gate.committed == 20



def test_holdout_and_budget_identity(tmp_path):
    from tests.evals.lab import matrix
    from tests.evals.paired_cases import SUITES, offline
    assert all(offline(c.grader) for c in SUITES["comprehensive"])
    assert not {c.id for c in SUITES["holdout"]} & {c.id for c in SUITES["comprehensive"]}
    assert preflight(SUITES["quick"],matrix("haiku",256,20),1) == (16,7072000)
    gate = Gate(100,100,tmp_path/"STOP",provider_limits={"anthropic":1})
    with pytest.raises(RuntimeError):
        gate.admit(2,"anthropic")
    assert gate.calls == 0



async def test_real_btd6_replay_isolated(monkeypatch):
    from core.runtime.ai.gateway import AIGateway
    from tests.evals.btd6_live_path import run_live as replay

    class Fixture:
        name = "anthropic"
        async def execute(self, request, *, model, dispatch=None):
            return "Glue does not stick."

    monkeypatch.setenv("AI_ENABLED","1")
    monkeypatch.setenv("AI_FALLBACK_PROVIDER","")
    monkeypatch.setattr("core.runtime.ai.gateway._DEFAULT_GATEWAY",
                        AIGateway(providers=dict.fromkeys(("openai","anthropic","deterministic"),Fixture())))
    result = await replay("does glue gunner slow a DDT down?")
    assert not result.degraded



def test_comparison_and_coverage():
    from tests.evals.lab import compare, forecast, workloads
    rows = [Reading("channel.nl",i,"a",passed=i==1,actual=2*i,total_ms=i) for i in (1,2)]
    groups = workloads(rows,MATRIX)
    low,high = groups["guidance"]["a"]["pass_interval_95"]
    assert low < 0.5 < high
    assert forecast(groups,"a",{"guidance":100}) == 300
    assert forecast(groups,"a",{"unmeasured":100}) is None
    previous = {"config":{"seed":2},"rows":[vars(rows[0])]}
    current = {"config":{"seed":2},"rows":[vars(r) for r in rows]}
    assert compare(current,previous)["matched"] == 1
    current["config"]["seed"] = 3
    with pytest.raises(ValueError):
        compare(current,previous)
