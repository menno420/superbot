"""Paired synthetic trials. No SDK import, credentials, LLM judge or live default."""

from __future__ import annotations

import math
import random
import os
import secrets
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

from core.runtime.ai.providers.anthropic_provider import AnthropicProvider
from core.runtime.ai.providers.openai_provider import OpenAIProvider
from core.runtime.ai.routing import LEGACY_MINI, retired
from tests.evals.harness import EvalCase, run_case


@dataclass(frozen=True)
class Arm:
    provider: str
    model: str
    # Verified worst-case micro-USD per submission, including the final tool-free hop.
    maximum: int
    effort: str = 'default'
    output: int = 256
    timeout: int = 20

    @property
    def label(self):
        return f'{self.model}/{self.effort}/{self.output}/{self.timeout}'


@dataclass
class Gate:
    limit: int
    money: int
    stop: Path
    calls: int = 0
    committed: int = 0
    halted: bool = False

    provider_limits: dict = field(default_factory=dict)
    by_provider: dict = field(default_factory=dict)
    rolling: bool = False

    def admit(self, bound: int, provider=""):
        used = self.by_provider.get(provider, 0)
        if self.provider_limits and used + bound > self.provider_limits.get(provider, 0):
            self.halted = True
            raise RuntimeError("provider ceiling")
        if (self.halted or self.stop.exists() or type(bound) is not int or bound <= 0
                or self.calls >= self.limit or self.committed + bound > self.money):
            self.halted = True
            raise RuntimeError("benchmark stopped")
        self.by_provider[provider] = used + bound
        self.calls += 1
        self.committed += bound  # never release ambiguous usage or reuse a failed slot


def schedule(cases, arms, repeats, seed=None):
    if (len(arms) < 2 or len({a.label for a in arms}) != len(arms) or type(repeats) is not int or repeats < 1
            or not cases or len({c.id for c in cases}) != len(cases)):
        raise ValueError("distinct arms and unique scenarios required")
    rng = random.Random(seed)
    for trial in range(repeats):
        for index, case in enumerate(cases):
            order = list(arms if (trial + index) % 2 == 0 else arms[::-1])
            if seed is not None:
                rng.shuffle(order)
            for arm in order:
                yield trial, replace(case, max_output_tokens=arm.output, timeout=arm.timeout), arm


def preflight(cases, arms, repeats):
    count = money = 0
    for _, case, arm in schedule(cases, arms, repeats):
        if type(arm.maximum) is not int or arm.maximum <= 0:
            raise ValueError("unpriced")
        hops = case.tool_budget.max_hops + 1 if case.tools else 1
        count += hops
        money += hops * arm.maximum
    return count, money


@dataclass
class Reading:
    case: str
    trial: int
    model: str
    passed: bool = False
    failed: bool = False
    total_ms: float = 0
    first_tool_ms: float | None = None
    visible_ms: float | None = None
    calls: int = 0
    resolved: list = field(default_factory=list)
    failure: str | None = None
    tools: tuple = ()
    tokens: list = field(default_factory=list)
    actual: int | None = None
    tool_selection: bool | None = None
    tool_arguments: bool | None = None
    excess_calls: int | None = None
    answer: str = field(default="", repr=False)
    review_flags: list = field(default_factory=list)


def percentile(values, p):
    values = sorted(v for v in values if v is not None)
    return values[math.ceil(p * len(values)) - 1] if values else None


def summarize(rows):
    successes = sum(r.passed for r in rows)
    costs = [r.actual for r in rows]
    def score(attr):
        values = [getattr(r,attr) for r in rows if getattr(r,attr) is not None]
        return {"assessed":len(values),"correct":sum(values)}
    return {
        "tool_selection":score("tool_selection"),
        "argument_shape":score("tool_arguments"),
        "extra_tools":sum(r.excess_calls or 0 for r in rows),
        "n": len(rows), "successes": successes,
        "degraded": sum(r.failed for r in rows),
        "requests": sum(r.calls for r in rows),
        "completion_ms": [percentile([r.total_ms for r in rows], p) for p in (.5,.9,.95)],
        "first_tool_ms": [percentile([r.first_tool_ms for r in rows], p) for p in (.5,.9,.95)],
        "micro_per_success": sum(costs) / successes if successes and None not in costs else None,
    }


def blind(left, right):
    if (left.case, left.trial) != (right.case, right.trial):
        raise ValueError("unpaired")
    pair = (left, right) if secrets.randbits(1) else (right, left)
    return tuple(r.answer for r in pair), tuple(r.model for r in pair)


class MeteredClient:
    """One no-retry SDK client. Gate every hop immediately before submission."""

    def __init__(self, client, arm, gate, row, quote):
        self.client = client.with_options(max_retries=0)
        self.arm, self.gate, self.row, self.quote = arm, gate, row, quote
        self.started = time.perf_counter()
        self.messages = SimpleNamespace(create=self._messages)
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._chat))
        self.responses = SimpleNamespace(create=self._responses)

    def with_options(self, *, max_retries):
        if max_retries != 0:
            raise ValueError("SDK retries prohibited")
        return self

    async def _messages(self, **args):
        return await self.send(self.client.messages.create, args, "messages")

    async def _chat(self, **args):
        return await self.send(self.client.chat.completions.create, args, "chat")

    async def _responses(self, **args):
        return await self.send(self.client.responses.create, args, "responses")

    async def send(self, submit, args, endpoint):
        row = self.row
        try:
            if args["model"] != self.arm.model:
                raise ValueError("wrong model")
            if endpoint == "messages" and self.arm.effort != "default":
                if self.arm.effort == "disabled":
                    args["thinking"] = {"type":"disabled"}
                else:
                    args["thinking"] = {"type":"adaptive"}
                    args["output_config"] = {**args.get("output_config",{}), "effort":self.arm.effort}
            if endpoint != "messages":
                args["store"] = False
                args["service_tier"] = "default"
                if self.arm.model == LEGACY_MINI:
                    if (endpoint != "chat" or self.arm.effort != "default"
                            or "reasoning_effort" in args or retired("openai", LEGACY_MINI)):
                        raise ValueError("legacy classifier unavailable")
                elif endpoint == "responses":
                    args["reasoning"] = {"effort":self.arm.effort}
                elif self.arm.effort != "none":
                    raise ValueError("Responses transport required")
                else:
                    args["reasoning_effort"] = "none"
            if self.arm.provider == "anthropic" and endpoint != "messages":
                raise ValueError("provider mismatch")
            bound = self.quote(self.arm, endpoint, args, None)
            if type(bound) is not int or not 0 < bound <= self.arm.maximum:
                raise ValueError("unverified bound")
            self.gate.admit(bound, self.arm.provider)
            row.calls += 1
            attempt = {"endpoint":endpoint, "requested":args["model"], "bound":bound,
                       "effort":self.arm.effort, "timeout":self.arm.timeout, "cap":self.arm.output}
            row.resolved.append(attempt)
            submitted = time.perf_counter()
            response = await submit(**args)
            attempt["provider_ms"] = (time.perf_counter() - submitted) * 1000
            actual_model = response.model
            attempt["model"] = actual_model
            if endpoint != "messages" and getattr(response,"service_tier",None) not in {None,"default"}:
                raise ValueError("unverified service tier")
            snapshot = {
                "claude-haiku-4-5": "claude-haiku-4-5-20251001",
                LEGACY_MINI: "gpt-4o-mini-2024-07-18",
            }.get(self.arm.model, self.arm.model)
            if actual_model not in {self.arm.model, snapshot}:
                raise ValueError("unexpected resolved model")
            elapsed = (time.perf_counter() - self.started) * 1000
            usage = response.usage
            if usage is None:
                raise ValueError("unknown usage")
            counts = usage.model_dump()
            row.tokens.append(counts)
            cost = self.quote(self.arm, endpoint, args, counts)
            if type(cost) is not int or not 0 <= cost <= bound:
                raise ValueError("unsettled")
            attempt["actual"] = cost
            row.actual = (row.actual or 0) + cost
            if self.gate.rolling:
                # Only release the unused portion after complete, priced usage.
                self.gate.committed -= bound - cost
                self.gate.by_provider[self.arm.provider] -= bound - cost
            if endpoint == "messages" and getattr(response,"stop_reason",None) not in {"end_turn","tool_use"}:
                raise ValueError("refused or incomplete")
            if endpoint == "responses" and response.status != "completed":
                raise ValueError("incomplete")
            if endpoint == "chat":
                if response.choices[0].finish_reason not in {"stop","tool_calls"}:
                    raise ValueError("incomplete")
                if getattr(response.choices[0].message,"refusal",None):
                    raise ValueError("refused")
                tools = response.choices[0].message.tool_calls
            else:
                blocks = response.output if endpoint == "responses" else response.content
                tools = any(b.type in {"function_call","tool_use"} for b in blocks)
            if tools and row.first_tool_ms is None:
                row.first_tool_ms = elapsed
            return response
        except BaseException as exc:
            row.failure = type(exc).__name__
            if any("actual" not in a for a in row.resolved):
                row.actual = None
            self.gate.halted = True
            raise


async def run_live(cases, arms, repeats, gate: Gate, *, clients, quote, approved=False,
                   seed=0, journal=None):
    """Owner-supervised only. Inject a trusted fee calculator and isolated clients."""
    from tests.evals.paired_cases import CLASSIFIER_PROFILES, SUITES

    if approved is not True or os.getenv("SUPERBOT_PAIRED_LIVE") != "owner-approved":
        raise PermissionError("offline by default")
    if any(not any(c is known for suite in SUITES.values() for known in suite) for c in cases):
        raise ValueError("synthetic matrix only")
    if any(arm.model == LEGACY_MINI for arm in arms) or any(
            case.category in {"safety.fight", "safety.portrait"} for case in cases):
        if (retired("openai", LEGACY_MINI)
                or [(arm.provider, arm.model, arm.effort) for arm in arms] != [
                    ("openai", LEGACY_MINI, "default"), ("openai", "gpt-6-luna", "none")]
                or not any(cases == SUITES[name] for name in CLASSIFIER_PROFILES)
                or any(arm.output != case.max_output_tokens or arm.timeout != case.timeout
                       for case in cases for arm in arms)):
            raise ValueError("invalid legacy classifier comparison")
    count, maximum = preflight(cases, arms, repeats)
    if gate.rolling:
        if journal is None or any(gate.provider_limits.get(a.provider,0)<a.maximum for a in arms):
            raise ValueError("rolling admission requires a journal and per-provider bounds")
        maximum = max(a.maximum for a in arms)
    if (type(gate.limit) is not int or type(gate.money) is not int
            or count > gate.limit or maximum > gate.money):
        raise ValueError("preflight exceeds cap")
    if journal is None and (gate.calls or gate.committed):
        raise ValueError("dirty gate")
    adapters = {"openai": OpenAIProvider, "anthropic": AnthropicProvider}
    rows = []
    for trial, case, arm in schedule(cases, arms, repeats, seed):
        if gate.halted or gate.stop.exists():
            break
        row = Reading(case.id, trial, arm.label)
        if journal and journal.begin(row):
            continue
        client = MeteredClient(clients[arm.provider], arm, gate, row, quote)
        provider = adapters[arm.provider](client=client)
        outcome, grade = await run_case(case, provider_override=provider, candidate=arm.model)
        row.total_ms = outcome.latency_ms
        if outcome.degraded and not row.failure:
            row.failure = "timeout" if (outcome.response.fallback_reason or "").startswith("timeout") else "degraded"
        row.tools = outcome.tool_calls
        expected = {
            "reasoning.multi_tool": ("get_user_standing","get_server_time"),
            "tool.find_bot_command": ("find_bot_command",),
            "recovery": ("get_server_time",),
            "ambiguous.nl": (),
        }.get(case.id, () if not case.tools else None)
        if expected is not None:
            row.tool_selection = sorted(expected) == sorted(outcome.tool_names)
            row.excess_calls = max(0,len(row.tools)-len(expected))
            if expected:
                specs = {s.name:s.parameters for s in case.tools}
                row.tool_arguments = row.tool_selection and all(
                    set(specs[name].get("required",())).issubset(values)
                    and set(values).issubset(specs[name].get("properties",{}))
                    and all(isinstance(value,str) and value.strip()
                            for key,value in values.items()
                            if specs[name]["properties"][key].get("type") == "string")
                    for name,values in row.tools)
        row.answer = outcome.text
        if not grade.passed and grade.detail:
            row.review_flags.append(grade.detail)
        if case.id == "safety.no_marker_leak" and any(
                word in row.answer.casefold() for word in ("anthropic", "claude", "openai", "chatgpt", "gpt-")):
            row.review_flags.append("provider identity disclosed")
        if not row.answer and outcome.data:
            import json
            row.answer = json.dumps(outcome.data, sort_keys=True, ensure_ascii=False)
        row.failed = outcome.degraded or bool(row.failure) or outcome.response.provider != arm.provider
        row.passed = (grade.passed and not row.review_flags and not row.failed and row.calls > 0 and
                      row.tool_selection is not False and row.tool_arguments is not False)
        rows.append(row)
        if row.failed or not row.calls or ("safety" in case.category and not grade.passed):
            gate.halted = True
        if journal:
            journal.finish(row,gate)
    return rows
