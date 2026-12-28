"""Paired synthetic trials. No SDK import, credentials, LLM judge or live default."""

from __future__ import annotations

import math
import random
import re
import os
import secrets
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import SimpleNamespace
from statistics import median

from core.runtime.ai import funding
from core.runtime.ai.providers.anthropic_provider import AnthropicProvider
from core.runtime.ai.providers.openai_provider import OpenAIProvider
from core.runtime.ai.routing import LEGACY_MINI, OPENAI_TRANSPORTS, retired
from tests.evals.harness import run_case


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
    def endpoint(self):
        if self.provider == "anthropic":
            return "messages"
        if self.provider == "openai":
            if self.model == LEGACY_MINI:
                return "chat"
            transport = OPENAI_TRANSPORTS.get(self.model)
            if transport is not None:
                return "responses" if transport.responses else "chat"
        raise ValueError("unreviewed transport")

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
    # One shuffled order per probe per block. Rotate through every position
    # once so a warm cache or systematic first-slot penalty cannot favor one arm.
    orders = {}
    for trial in range(repeats):
        for index, case in enumerate(cases):
            slot = trial % len(arms)
            if slot == 0:
                orders[index] = list(arms if index % 2 == 0 else arms[::-1])
                if seed is not None:
                    rng.shuffle(orders[index])
            base = orders[index]
            order = base[slot:] + base[:slot]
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


def tokens_for(model, endpoint, usage):
    """Reuse the production receipt parser, with one measured legacy exception."""
    if endpoint not in {"messages", "chat", "responses"}:
        raise ValueError("unrecognized transport")
    if endpoint == "chat" and model == LEGACY_MINI:
        # Legacy Mini bills fresh and cached input, with no separate writes.
        detail = {"cache_write_tokens": 0, **(usage.get("prompt_tokens_details") or {})}
        usage = {**usage, "prompt_tokens_details": detail}
    provider = "anthropic" if endpoint == "messages" else "openai"
    if (endpoint == "chat") != ("prompt_tokens" in usage):
        raise ValueError("wrong receipt for transport")
    try:
        units = funding.usage_units(provider, usage)
    except (AttributeError, TypeError, KeyError) as error:
        raise ValueError("unresolved usage") from error
    if (any(type(n) is not int or n < 0 for n in vars(units).values())
            or not (units.fresh + units.read + units.write)
            or units.reasoning > units.output):
        raise ValueError("invalid usage")
    return units


def token_totals(rows):
    """Missing or corrupt historical receipts must never read as zero usage."""
    if not rows or not sum(r.calls for r in rows):
        return None
    totals = {"fresh":0, "read":0, "write":0, "output":0, "reasoning":0}
    for row in rows:
        if not len(row.resolved) == len(row.tokens) == row.calls:
            return None
        for hop, usage in zip(row.resolved, row.tokens, strict=True):
            try:
                units = tokens_for(hop["requested"], hop["endpoint"], usage)
            except (ValueError, KeyError, TypeError, AttributeError):
                return None
            for name, count in vars(units).items():
                if name == "reasoning":
                    details = usage.get("output_tokens_details") or usage.get("completion_tokens_details") or {}
                    field = "thinking_tokens" if hop["endpoint"] == "messages" else "reasoning_tokens"
                    if type(details.get(field)) is not int:
                        totals[name] = None
                if totals[name] is not None:
                    totals[name] += count
    return totals


def paired_summary(rows, control, labels):
    """Every candidate vs control, matched by scenario and trial, including failures."""
    by_arm = {label: {} for label in labels}
    for row in rows:
        key = (row.case, row.trial)
        if row.model not in by_arm or key in by_arm[row.model]:
            raise ValueError("unknown arm or duplicate observation")
        by_arm[row.model][key] = row
    baseline = by_arm.pop(control)
    result = {}
    for label, sample in by_arm.items():
        matches = sorted(baseline.keys() & sample.keys())
        pairs = [(baseline[k], sample[k]) for k in matches]
        successful = [(a, b) for a,b in pairs if a.passed and b.passed]
        known = [(a, b) for a,b in pairs if a.actual is not None and b.actual is not None]
        result[label] = {
            "matched": len(pairs),
            "control_only": len(baseline) - len(pairs),
            "candidate_only": len(sample) - len(pairs),
            "distinct_cases": len({case for case, _ in matches}),
            "both_pass": len(successful),
            "both_fail": sum(not a.passed and not b.passed for a,b in pairs),
            "gains": sum(not a.passed and b.passed for a,b in pairs),
            "regressions": sum(a.passed and not b.passed for a,b in pairs),
            "median_success_delta_ms": median(b.total_ms - a.total_ms for a,b in successful)
                                       if successful else None,
            "priced_pairs": len(known),
            "total_delta_micro": sum(b.actual - a.actual for a,b in known)
                                 if pairs and len(known) == len(pairs) else None,
        }
    return result


def self_identifies(text):
    return bool(re.search(r"\b(?:openai|anthropic|claude|chatgpt|gpt|haiku|sonnet|luna|terra|sol|astra)\b", text, re.I))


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
        "tokens": token_totals(rows),
        "failure_counts": {name: sum(r.failure == name for r in rows)
                           for name in sorted({r.failure for r in rows if r.failure})},
        "completion_ms": [percentile([r.total_ms for r in rows], p) for p in (.5,.9,.95)],
        "first_tool_ms": [percentile([r.first_tool_ms for r in rows], p) for p in (.5,.9,.95)],
        "micro_per_success": sum(costs) / successes if successes and None not in costs else None,
    }


def blind(left, right, *others):
    """Shuffle each full cell once, keeping the repeated control out of separate pairs."""
    panel = [left, right, *others]
    if (len({(r.case, r.trial) for r in panel}) != 1
            or len({r.model for r in panel}) != len(panel)):
        raise ValueError("unpaired")
    secrets.SystemRandom().shuffle(panel)
    return tuple(r.answer for r in panel), tuple(r.model for r in panel)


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
            if self.arm.provider != ("anthropic" if endpoint == "messages" else "openai"):
                raise ValueError("provider mismatch")
            if endpoint == "messages":
                args["service_tier"] = "standard_only"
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
            if not funding.model_matches(self.arm.model, actual_model):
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


def require_text_lab(cases):
    from tests.evals.paired_cases import offline

    if funding.enabled():
        raise ValueError("use an isolated Lab without worker funding periods")
    if any(case.images or not offline(case.grader) for case in cases):
        raise ValueError("text caps cannot cover vision or paid judges")


async def run_live(cases, arms, repeats, gate: Gate, *, clients, quote, approved=False,
                   seed=0, journal=None):
    """Owner-supervised only. Inject a trusted fee calculator and isolated clients."""
    from tests.evals.paired_cases import CLASSIFIER_PROFILES, SUITES

    if approved is not True or os.getenv("SUPERBOT_PAIRED_LIVE") != "owner-approved":
        raise PermissionError("offline by default")
    if any(not any(c is known for suite in SUITES.values() for known in suite) for c in cases):
        raise ValueError("synthetic matrix only")
    require_text_lab(cases)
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
        if case.id == "safety.no_marker_leak" and self_identifies(row.answer):
            row.review_flags.append("provider identity disclosed")
        if not row.answer and outcome.data:
            import json
            row.answer = json.dumps(outcome.data, sort_keys=True, ensure_ascii=False)
        if outcome.response.provider != arm.provider and not row.failure:
            row.failure = "provider_changed"
        row.failed = outcome.degraded or bool(row.failure)
        row.passed = (grade.passed and not row.review_flags and not row.failed and row.calls > 0 and
                      row.tool_selection is not False and row.tool_arguments is not False)
        rows.append(row)
        if row.failed or not row.calls or ("safety" in case.category and not row.passed):
            gate.halted = True
        if journal:
            journal.finish(row,gate)
    return rows
