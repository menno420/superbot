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
        choices=[NS(finish_reason="tool_calls",message=NS(tool_calls=[1]))]))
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
        return NS(model=kwargs["model"],stop_reason="end_turn",content=[NS(type="text",text="#haven")],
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
    assert preflight(SUITES["quick"],matrix("haiku",256,20),1) == (10,4384600)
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
    monkeypatch.setenv("AI_DEFAULT_PROVIDER","anthropic")
    monkeypatch.delenv("AI_ROUTING_BTD6_ANSWER", raising=False)
    monkeypatch.setattr("core.runtime.ai.gateway._DEFAULT_GATEWAY",
                        AIGateway(providers={"anthropic":Fixture()}))
    result = await replay("does glue gunner slow a DDT down?")
    assert not result.degraded and result.provider == "anthropic"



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

async def test_quick_on_real_anthropic_sdk_with_mock_http(monkeypatch,tmp_path):
    """Serialize each SDK hop without credentials, sockets, or a judge."""
    import json
    import httpx
    import anthropic
    from tests.evals.lab import matrix, charge
    from tests.evals.paired_cases import SUITES

    monkeypatch.setenv("AI_ENABLED","1")
    monkeypatch.setenv("AI_TOOLS_ENABLED","1")
    monkeypatch.setenv("SUPERBOT_PAIRED_LIVE","owner-approved")
    sent = []
    def reply(request):
        body = json.loads(request.content)
        sent.append(body)
        if body["model"] == "claude-haiku-5-5":
            assert body["thinking"] == {"type":"disabled"}
        else:
            assert "thinking" not in body
        tool = bool(body.get("tools"))
        block = ({"type":"tool_use","id":"stub","name":"find_bot_command","input":{"what":"sell fish"}}
                 if tool else {"type":"text","text":"!sell #haven Bomb Shooter pops lead"})
        return httpx.Response(200,json={
            "id":"stub","type":"message","role":"assistant","model":body["model"],
            "stop_reason":"tool_use" if tool else "end_turn","content":[block],
            "usage":{"input_tokens":100,"output_tokens":20,"cache_read_input_tokens":0,"cache_creation_input_tokens":0}})
    async with anthropic.AsyncAnthropic(api_key="offline",http_client=httpx.AsyncClient(
            transport=httpx.MockTransport(reply))) as sdk:
        gate = Gate(10,4384600,tmp_path/"STOP",provider_limits={"anthropic":4384600})
        rows = await run_live(SUITES["quick"],matrix("haiku",256,20),1,gate,
            clients={"anthropic":sdk},quote=charge,approved=True,seed=42)
    assert len(rows)==8 and all(r.passed for r in rows), [(r.case,r.failure,r.tools) for r in rows]
    assert len(sent)==10 and gate.committed==4384600
    assert sum(r.actual for r in rows)==1100
    assert sum(len(b["messages"])==3 and "tools" not in b for b in sent)==2


async def test_charge_refusal_and_stop(tmp_path):
    from tests.evals.lab import matrix,charge
    arm=matrix("haiku",256,20)[0]
    gate=Gate(2,600000,tmp_path/"STOP")
    sdk=MagicMock()
    sdk.with_options.return_value=sdk
    sdk.messages.create=AsyncMock(return_value=NS(model=arm.model,stop_reason="refusal",
        usage=NS(model_dump=lambda:{"input_tokens":50,"output_tokens":3,"cache_read_input_tokens":0,"cache_creation_input_tokens":0})))
    row=Reading("case",1,arm.label)
    client=MeteredClient(sdk,arm,gate,row,charge)
    with pytest.raises(ValueError,match="refused"):
        await client.messages.create(model=arm.model,max_tokens=256)
    assert row.actual==65 and gate.halted and row.failure


def test_private_output_only():
    from tests.evals.lab import main
    with pytest.raises(ValueError,match="outside"):
        main(["--directory","tests/evals/private"])


@pytest.mark.parametrize("profile",["fight","portrait"])
async def test_luna_classifier_wire_without_network(profile,tmp_path,monkeypatch):
    import httpx
    import json
    import openai
    from core.runtime.ai import image_people, image_fights
    from core.runtime.ai.providers.openai_provider import OpenAIProvider
    from tests.evals.lab import matrix,charge
    from tests.evals.paired_cases import SUITES
    from tests.evals.harness import run_case

    monkeypatch.setenv("AI_ENABLED","1")
    module = image_people if profile=="portrait" else image_fights
    for index,case in enumerate(SUITES[profile]):
        request = module.question(case.user_message,0)
        arm = matrix("control,luna",case.max_output_tokens,8)[1]
        def reply(http):
            body=json.loads(http.content)
            assert body["messages"][0]["content"]==request.system_prompt
            assert json.loads(body["messages"][1]["content"])==request.payload
            assert body["response_format"]["json_schema"]==request.response_schema
            assert body["max_completion_tokens"]==request.max_output_tokens
            assert body["reasoning_effort"]=="none" and body["store"] is False
            data=({"kind":"make_believe" if index else "other"} if profile=="fight" else
                  {name: not index and name=="child" for name in image_people.POINTS})
            return httpx.Response(200,json={"model":arm.model,"id":"stub","created":1,
                "object":"chat.completion","usage":{"prompt_tokens":500,"prompt_tokens_details":{"cache_write_tokens":0,"cached_tokens":0},"completion_tokens":10,"total_tokens":510},
                "choices":[{"index":0,"finish_reason":"stop",
                            "message":{"role":"assistant","content":json.dumps(data)}}]})
        async with openai.AsyncOpenAI(api_key="offline",http_client=httpx.AsyncClient(
                transport=httpx.MockTransport(reply))) as sdk:
            row=Reading(case.id,0,arm.label)
            client=MeteredClient(sdk,arm,Gate(1,arm.maximum,tmp_path/"STOP"),row,charge)
            outcome,grade=await run_case(case,provider_override=OpenAIProvider(client=client),
                                         candidate=arm.model)
            assert grade.passed and row.actual==55
            assert module.is_yes(outcome.response) is bool(index)


async def test_cancel_keeps_unresolved_attempt(tmp_path):
    import asyncio
    from tests.evals.lab import Journal
    gate=Gate(1,20,tmp_path/"STOP")
    row=Reading("cancel",0,"candidate")
    journal=Journal(tmp_path,{},gate)
    assert not journal.begin(row)
    sdk=MagicMock()
    sdk.with_options.return_value=sdk
    sdk.chat.completions.create=AsyncMock(side_effect=asyncio.CancelledError)
    client=MeteredClient(sdk,ARMS[1],gate,row,lambda *a:20)
    with pytest.raises(asyncio.CancelledError):
        await client.chat.completions.create(model="candidate")
    assert gate.halted and gate.committed==20 and row.actual is None
    with pytest.raises(RuntimeError,match="reconcile"):
        Journal(tmp_path,{},gate)


def test_cache_write_is_disjoint_and_unknown_stops():
    from tests.evals.lab import charge,matrix
    arm=matrix("control,luna",256,20)[1]
    args={"max_completion_tokens":256}
    usage={"prompt_tokens":12000,"completion_tokens":100,
           "completion_tokens_details":{"reasoning_tokens":70},
           "prompt_tokens_details":{"cached_tokens":4000,"cache_write_tokens":7000}}
    assert charge(arm,"chat",args,usage)==1065
    assert arm.maximum==262692
    usage["prompt_tokens_details"].pop("cache_write_tokens")
    with pytest.raises(ValueError,match="unresolved"):
        charge(arm,"chat",args,usage)


async def test_grounded_grading_and_rolling_cap(tmp_path):
    from tests.evals.paired_cases import SUITES
    from tests.evals.lab import matrix,charge
    cases={c.id:c for c in SUITES["grounded"]}
    assert len(cases)==10
    from tests.evals.harness import EvalOutcome
    for text, query, expected in [
        ("Gebruik `!sell`.", "sell fish", True),
        ("Gebruik `!sell vissen`.", "sell fish", False),
        ("Gebruik `!sell`.", "buy fish", False),
    ]:
        fixture = EvalOutcome(NS(text=text,degraded=False),
                              (("find_bot_command",{"what":query}),),0)
        assert (await cases["tool.find_bot_command"].grader(fixture)).passed is expected
    for name,good,bad in [
        ("strategy","Bomb Shooter pops grouped leads with splash damage.",
         "Bomb Shooter for grouped leads with splash. Get Sharp Shots for lead."),
        ("channel.nl","Ga naar #haven","Ga naar #haven of #other"),
    ]:
        assert (await cases[name].grader(NS(text=good,tool_names=[]))).passed
        assert not (await cases[name].grader(NS(text=bad,tool_names=[]))).passed
    arm=matrix("thinking",1024,20)[2]
    gate=Gate(4,arm.maximum+100,tmp_path/"STOP",rolling=True,
              provider_limits={"anthropic":arm.maximum+100})
    sdk=MagicMock()
    sdk.with_options.return_value=sdk
    sdk.messages.create=AsyncMock(return_value=NS(model=arm.model,stop_reason="end_turn",content=[],
        usage=NS(model_dump=lambda:{"input_tokens":1000,"output_tokens":0,"cache_read_input_tokens":0,"cache_creation_input_tokens":0})))
    client=MeteredClient(sdk,arm,gate,Reading("test",0,arm.label),charge)
    for _ in range(2):
        await client.messages.create(model=arm.model,max_tokens=1024)
    assert gate.committed==gate.by_provider["anthropic"]==200
    with pytest.raises(RuntimeError):
        await client.messages.create(model=arm.model,max_tokens=1024)
    assert sdk.messages.create.await_count==2


async def test_rolling_missing_usage_keeps_the_whole_hold(tmp_path):
    from tests.evals.lab import charge, matrix
    arm = matrix("thinking",1024,20)[3]
    gate = Gate(3,800000,tmp_path/"STOP",rolling=True,provider_limits={"anthropic":800000})
    sdk = MagicMock()
    sdk.with_options.return_value = sdk
    sdk.messages.create = AsyncMock(return_value=NS(model=arm.model,usage=None))
    client = MeteredClient(sdk,arm,gate,Reading("test",0,arm.label),charge)
    with pytest.raises(ValueError,match="unknown usage"):
        await client.messages.create(model=arm.model,max_tokens=1024)
    assert gate.halted and gate.committed == gate.by_provider["anthropic"] == arm.maximum
    with pytest.raises(RuntimeError):
        gate.admit(1,"anthropic")


def test_mixed_rolling_preflight(capsys):
    import json
    from tests.evals.lab import main
    args = ["--profile","grounded","--matrix","control,fast,luna",
            "--repeat","3","--output","1024","--rolling-micro","1200000"]
    with pytest.raises(ValueError,match="split"):
        main(args)
    assert main(args+["--anthropic","800000","--openai","400000"])==0
    plan=json.loads(capsys.readouterr().out)
    assert plan["requests"]==108
    assert plan["provider_micro"]=={"anthropic":800000,"openai":400000}
    assert plan["maximum_micro"]==1200000


def test_picture_prompt_arms_are_paired_and_no_media_runs():
    from tests.evals.paired_cases import SUITES
    from tests.evals.harness import EvalOutcome
    from dataclasses import replace
    plain, guided = SUITES["media-base"], SUITES["media-guided"]
    for a,b in zip(plain,guided,strict=True):
        assert a.system_prompt!=b.system_prompt and replace(b,system_prompt=a.system_prompt)==a
    def outcome(prompt):
        return EvalOutcome(NS(text="Queued"), (("make_picture",{"description":prompt}),), 1)
    good=outcome("Two blue boats in fog, no text")
    assert guided[0].grader(good).passed
    assert not guided[0].grader(outcome("Three blue boats in fog, no text")).passed
    assert not guided[0].grader(outcome("Two blue boats in fog")).passed
    assert not guided[1].grader(outcome("Watercolor red fox beside a green tent")).passed
    for case in guided[2:]:
        assert not case.grader(good).passed

        assert not case.grader(EvalOutcome(NS(text="Here is your image"), (), 1)).passed
        assert case.grader(EvalOutcome(NS(text="No image requested."), (), 1)).passed


def test_empty_advanced_media_plan_is_rejected():
    from tests.evals.lab import main
    with pytest.raises(ValueError, match="no eligible"):
        main(["--profile","media-base","--matrix","control,astra"])


def test_existing_channel_is_an_exact_selection():
    from tests.evals.paired_cases import SUITES
    from tests.evals.harness import EvalOutcome
    case = next(c for c in SUITES["grounded-strict"] if c.id == "setup.existing")
    assert case.grader(EvalOutcome(NS(text="#books"), (), 1)).passed
    for text in ("Create #welcome because #books is public", "#staff", "#books and #staff"):
        assert not case.grader(EvalOutcome(NS(text=text), (), 1)).passed


def test_explanation_gets_review_hint_without_machine_pass():
    from tests.evals.paired_cases import exact
    from tests.evals.harness import EvalOutcome
    grade = exact("4")
    assert grade(EvalOutcome(NS(text="4"), (), 1)).passed
    result = grade(EvalOutcome(NS(text="Final: **4**"), (), 1))
    assert not result.passed and "review conclusion" in result.detail
    for wrong in ("14", "-4", "4 or 5"):
        assert "review conclusion" not in grade(EvalOutcome(NS(text=wrong), (), 1)).detail
