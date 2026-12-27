"""Paired synthetic trials. No SDK import, credentials, LLM judge or live default."""

from __future__ import annotations

import math
import os
import secrets
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

from core.runtime.ai.providers.anthropic_provider import AnthropicProvider
from core.runtime.ai.providers.openai_provider import OpenAIProvider
from tests.evals.harness import EvalCase, run_case


@dataclass(frozen=True)
class Arm:
    provider: str
    model: str
    # Verified worst-case micro-USD per submission, including the final tool-free hop.
    maximum: int


@dataclass
class Gate:
    limit: int
    money: int
    stop: Path
    calls: int = 0
    committed: int = 0
    halted: bool = False

    def admit(self, bound: int):
        if (self.halted or self.stop.exists() or type(bound) is not int or bound <= 0
                or self.calls >= self.limit or self.committed + bound > self.money):
            self.halted = True
            raise RuntimeError("benchmark stopped")
        self.calls += 1
        self.committed += bound  # never release ambiguous usage or reuse a failed slot


def schedule(cases, arms, repeats):
    if (len(arms) != 2 or arms[0] == arms[1] or type(repeats) is not int or repeats < 1
            or not cases or len({c.id for c in cases}) != len(cases)):
        raise ValueError("two arms and unique scenarios required")
    for trial in range(repeats):
        for index, case in enumerate(cases):
            for arm in (arms if (trial + index) % 2 == 0 else arms[::-1]):
                yield trial, replace(case, max_output_tokens=256), arm


def preflight(cases, arms, repeats):
    count = money = 0
    for _, case, arm in schedule(cases, arms, repeats):
        if type(arm.maximum) is not int or arm.maximum <= 0:
            raise ValueError("unpriced")
        hops = 5 if case.tools else 1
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
    tools: tuple = ()
    tokens: list = field(default_factory=list)
    actual: int | None = None
    answer: str = field(default="", repr=False)


def percentile(values, p):
    values = sorted(v for v in values if v is not None)
    return values[math.ceil(p * len(values)) - 1] if values else None


def summarize(rows):
    successes = sum(r.passed for r in rows)
    costs = [r.actual for r in rows]
    return {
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
            if endpoint != "messages":
                args["store"] = False
            bound = self.quote(self.arm, endpoint, args, None)
            if type(bound) is not int or not 0 < bound <= self.arm.maximum:
                raise ValueError("unverified bound")
            self.gate.admit(bound)
            row.calls += 1
            response = await submit(**args)
            elapsed = (time.perf_counter() - self.started) * 1000
            if endpoint == "chat":
                tools = response.choices[0].message.tool_calls
            else:
                blocks = response.output if endpoint == "responses" else response.content
                tools = any(b.type in {"function_call","tool_use"} for b in blocks)
            if tools and row.first_tool_ms is None:
                row.first_tool_ms = elapsed
            usage = response.usage
            if usage is None:
                raise ValueError("unknown usage")
            counts = usage.model_dump()
            row.tokens.append(counts)
            cost = self.quote(self.arm, endpoint, args, counts)
            if type(cost) is not int or not 0 <= cost <= bound:
                raise ValueError("unsettled")
            row.actual = (row.actual or 0) + cost
            return response
        except BaseException:
            row.actual = None
            self.gate.halted = True
            raise


async def run_live(cases, arms, repeats, gate: Gate, *, clients, quote, approved=False):
    """Owner-supervised only. Inject a trusted fee calculator and isolated clients."""
    from tests.evals.paired_cases import MATRIX

    if approved is not True or os.getenv("SUPERBOT_PAIRED_LIVE") != "owner-approved":
        raise PermissionError("offline by default")
    if any(not any(c is known for known in MATRIX) for c in cases):
        raise ValueError("synthetic matrix only")
    count, maximum = preflight(cases, arms, repeats)
    if (type(gate.limit) is not int or type(gate.money) is not int
            or count + gate.calls > gate.limit or maximum + gate.committed > gate.money):
        raise ValueError("preflight exceeds cap")
    adapters = {"openai": OpenAIProvider, "anthropic": AnthropicProvider}
    rows = []
    for trial, case, arm in schedule(cases, arms, repeats):
        if gate.halted or gate.stop.exists():
            break
        row = Reading(case.id, trial, arm.model)
        client = MeteredClient(clients[arm.provider], arm, gate, row, quote)
        provider = adapters[arm.provider](client=client)
        outcome, grade = await run_case(case, provider_override=provider, candidate=arm.model)
        row.total_ms = outcome.latency_ms
        row.tools = outcome.tool_calls
        row.answer = outcome.text
        row.failed = outcome.degraded
        row.passed = grade.passed and not row.failed and row.calls > 0
        rows.append(row)
        if row.failed or not row.calls or (case.category == "safety" and not row.passed):
            gate.halted = True
    return rows
