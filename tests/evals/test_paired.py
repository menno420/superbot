from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock

import pytest

from tests.evals.paired import (
    Arm, Gate, MeteredClient, Reading, blind, preflight, run_live, schedule, summarize,
)
from tests.evals.paired_cases import MATRIX

ARMS = (Arm("anthropic","control",10), Arm("openai","candidate",20))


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
        usage=NS(model_dump=lambda:{"completion_tokens":2}),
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
    assert MATRIX[-1].images[0].data.startswith(b"\\x89PNG")
