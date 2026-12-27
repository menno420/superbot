"""Campaign runner for scripts/run_evals.py --lab. No network by default."""

import argparse
import asyncio
import json
import os
import subprocess
from dataclasses import asdict, replace
from datetime import datetime, timezone
from pathlib import Path
from statistics import pstdev
from math import sqrt

from core.runtime.ai.pricing import lab_ceiling
from core.runtime.ai.routing import LEGACY_MINI, retired
from tests.evals.cases import GOLDEN_SET_VERSION
from tests.evals.paired import Arm, Gate, Reading, blind, preflight, run_live, summarize
from tests.evals.paired_cases import CLASSIFIER_PROFILES, SUITES
from tests.evals.smoke import SMOKE_MATRIX_VERSION

VERSION = "lab-2026-12-27.6"
def candidate(provider, model, effort="default"):
    return Arm(provider, model, lab_ceiling(provider,model,256), effort)


ARMS = {
    "mini": candidate("openai", LEGACY_MINI),
    "control": candidate("anthropic","claude-haiku-4-5"),
    "fast": candidate("anthropic","claude-haiku-5-5","disabled"),
    "low": candidate("anthropic","claude-haiku-5-5","low"),
    "medium": candidate("anthropic","claude-haiku-5-5","medium"),
    "sonnet": candidate("anthropic","claude-sonnet-5-6","medium"),
    "luna": candidate("openai","gpt-6-luna","none"),
    "terra": candidate("openai","gpt-6.1-terra","low"),
    "sol": candidate("openai","gpt-6.2-sol","low"),
    "sol-medium": candidate("openai","gpt-6.2-sol","medium"),
    "astra": candidate("openai","gpt-6.3-astra","low"),
}
GROUPS = {"haiku":"control,fast", "thinking":"control,fast,low,medium",
          "broad":"control,fast,low,sonnet,luna,terra,sol,sol-medium",
          "advanced":"control,sonnet,sol-medium,astra"}


def matrix(group, output, timeout):
    if not 1 <= output <= 1024 or not 1 <= timeout <= 60:
        raise ValueError("invalid output or timeout")
    names = GROUPS.get(group, group).split(",")
    if "mini" in names:
        if names != ["mini", "luna"] or retired("openai", LEGACY_MINI):
            raise ValueError("unavailable legacy classifier control")
    elif names[0] != "control" or not set(names) <= ARMS.keys():
        raise ValueError("start with control and use reviewed candidates")
    return [replace(ARMS[n],output=output,timeout=timeout,
                    maximum=lab_ceiling(ARMS[n].provider,ARMS[n].model,output)) for n in names]


def charge(arm, endpoint, args, usage):
    """Use the production catalogue on the integrated branch. Unknown stops the run."""
    from importlib import import_module
    prices = import_module("core.runtime.ai.pricing")
    Units, quote = prices.Units, prices.quote
    cap = args.get("max_tokens",args.get("max_output_tokens",args.get("max_completion_tokens")))
    if cap != arm.output or any(t.get("type") not in {"function","custom",None} for t in args.get("tools",())):
        raise ValueError("unexpected cap or paid tool")
    if args.get("prompt_cache_options") or args.get("service_tier") not in {None,"default","standard_only"}:
        raise ValueError("unverified cache or service tier")
    if usage is None:
        return arm.maximum
    if endpoint == "messages":
        if (usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens"):
            raise ValueError("unpriced long cache write")
        if usage.get("service_tier") not in {None,"standard"} or any((usage.get("server_tool_use") or {}).values()):
            raise ValueError("unpriced service tier or hosted tool")
        units = Units(usage["input_tokens"],usage.get("cache_read_input_tokens") or 0,
                      usage.get("cache_creation_input_tokens") or 0,usage["output_tokens"],
                      (usage.get("output_tokens_details") or {}).get("thinking_tokens") or 0)
    else:
        key = "prompt_tokens" if endpoint == "chat" else "input_tokens"
        out = "completion_tokens" if endpoint == "chat" else "output_tokens"
        details = usage.get(key+"_details") or {}
        cached, written = details.get("cached_tokens"), details.get("cache_write_tokens")
        # Legacy Mini bills fresh and cached input, with no separate writes.
        if arm.model == LEGACY_MINI and written is None:
            written = 0
        if type(cached) is not int or type(written) is not int or type(usage[key]) is not int:
            raise ValueError("unresolved OpenAI cache usage")
        if (details.get("cache_write_tokens_details") or {}).get("ttl_12h_tokens"):
            raise ValueError("unpriced long cache write")
        reasoning = (usage.get(out+"_details") or {}).get("reasoning_tokens") or 0
        units = Units(usage[key]-cached-written,cached,written,usage[out],reasoning)
    if units.output > cap:
        raise ValueError("unexpected output overrun")
    return quote(arm.provider,arm.model,units)


def write(path, data):
    tmp = path.with_suffix(".partial")
    with tmp.open("w",encoding="utf-8") as file:
        json.dump(data,file,ensure_ascii=False,indent=2)
        file.flush()
        os.fsync(file.fileno())
    tmp.replace(path)


class Journal:
    """Exclusive in-flight marker survives cancellation. Never auto-replay ambiguity."""

    def __init__(self, path, config, gate):
        self.path = path
        path.mkdir(mode=0o700,parents=True,exist_ok=True)
        self.active = path/"IN_FLIGHT"
        self.file = path/"results.json"
        if self.active.exists():
            raise RuntimeError("reconcile interrupted attempt before proceeding")
        self.data = {"config":config,"rows":[],"grading_micro":0}
        if self.file.exists():
            self.data = json.loads(self.file.read_text(encoding="utf-8"))
            if self.data["config"] != config or self.data.get("halted"):
                raise RuntimeError("changed campaign or unresolved stop")
            gate.calls = self.data["calls"]
            gate.committed = self.data["committed"]
            gate.by_provider = self.data["by_provider"]

    def begin(self,row):
        identity = (row.case,row.trial,row.model)
        if any((r["case"],r["trial"],r["model"]) == identity for r in self.data["rows"]):
            return True
        with self.active.open("x") as marker:
            json.dump(identity,marker)
            marker.flush()
            os.fsync(marker.fileno())
        if self.file.exists() and len(json.loads(self.file.read_text(encoding="utf-8"))["rows"]) != len(self.data["rows"]):
            raise RuntimeError("concurrent campaign")
        return False

    def finish(self,row,gate):
        self.data["rows"].append(dict(asdict(row),utc=datetime.now(timezone.utc).isoformat()))
        self.data.update(calls=gate.calls,committed=gate.committed,by_provider=gate.by_provider,
                         halted=gate.halted)
        write(self.file,self.data)
        self.active.unlink()


def interval(passes, n):
    """Descriptive Wilson interval. Repeats of one fixture are not independent."""
    if not n:
        return None
    z = 1.96
    proportion = passes/n
    midpoint = proportion + z*z/(2*n)
    radius = z*sqrt(proportion*(1-proportion)/n + z*z/(4*n*n))
    return [max(0,(midpoint-radius)/(1+z*z/n)), min(1,(midpoint+radius)/(1+z*z/n))]


def workloads(rows, cases):
    result = {}
    groups = {c.id:c.category for c in cases}
    for row in rows:
        result.setdefault(groups.get(row.case,"other"),{}).setdefault(row.model,[]).append(row)
    for models in result.values():
        for label,sample in models.items():
            summary = summarize(sample)
            summary["pass_interval_95"] = interval(summary["successes"],len(sample))
            summary["distinct_probes"] = len({r.case for r in sample})
            summary["mean_micro"] = (sum(r.actual for r in sample)/len(sample)
                                       if all(r.actual is not None for r in sample) else None)
            models[label] = summary
    return result


def forecast(groups, model, monthly):
    """Task counts, never provider hop counts. Missing coverage remains unknown."""
    total = 0
    for category,count in monthly.items():
        rate = groups.get(category,{}).get(model,{}).get("mean_micro")
        if type(count) is not int or count < 0 or rate is None:
            return None
        total += rate * count
    return total


def compare(current, previous):
    """Matched cells only. Reject incompatible historical measurements."""
    for field in ("version","pricing","prompt_version","golden","profile","seed","cases"):
        if current["config"].get(field) != previous["config"].get(field):
            raise ValueError(f"unmatched {field}")
    old = {(r["case"],r["trial"],r["model"]):r for r in previous["rows"]}
    deltas = []
    for row in current["rows"]:
        key = (row["case"],row["trial"],row["model"])
        if key in old:
            other = old[key]
            deltas.append({"cell":key,"success_change":int(row["passed"])-int(other["passed"]),
                           "ms_change":row["total_ms"]-other["total_ms"]})
    return {"matched":len(deltas),"previous":len(old),"current":len(current["rows"]),"cells":deltas}


def report(path):
    data = json.loads((path/"results.json").read_text(encoding="utf-8"))
    rows = [Reading(**{k:v for k,v in r.items() if k != "utc"}) for r in data["rows"]]
    config = data["config"]
    complete = len(rows) == config["expected"] and not data["halted"]
    lines = [f"# AI Lab {config['revision']}", "",
             f"Completed {len(rows)} of {config['expected']}. Complete = {complete}.",
             "No automatic promotion. Times are non-streaming gateway milliseconds.",
             "", "| Candidate | n | Pass | Errors | p50 / p90 / p95 | SD | µUSD / success |",
             "|---|---:|---:|---:|---|---:|---:|"]
    panels, keys = [], []
    comparison = {}
    for case in sorted({r.case for r in rows}):
        comparison[case] = {}
        for label in sorted({r.model for r in rows}):
            sample = [r for r in rows if r.model == label and r.case == case]
            comparison[case][label] = summarize(sample)
    if config.get("profile") in CLASSIFIER_PROFILES:
        write(path/"classifier-errors.json", {
            label: {
                flag: sum(flag in r.review_flags for r in rows if r.model == label)
                for flag in ("false_allowance", "false_refusal", "invalid_classifier_response")
            } for label in sorted({r.model for r in rows})
        })
    write(path/"by-case.json",comparison)
    write(path/"workloads.json",workloads(rows,SUITES.get(config.get("profile"),())))
    for model in dict.fromkeys(r.model for r in rows):
        subset = [r for r in rows if r.model == model]
        stats = summarize(subset)
        times = " / ".join(str(round(v)) for v in stats["completion_ms"])
        lines.append(f"| {model} | {len(subset)} | {stats['successes']} | {stats['degraded']} "
                     f"| {times} | {pstdev(r.total_ms for r in subset):.1f} | {stats['micro_per_success']} |")
    lines.extend(["","Review every failed safety or authorization case before continuing.",
                  "Trial order and observed cache usage are in results.json.",
                  "A small sample cannot establish superiority. Inspect by-case.json for paired tails."])
    for row in rows:
        if row.model != config["control"]:
            left = next((r for r in rows if r.model == config["control"] and
                         (r.trial,r.case)==(row.trial,row.case)),None)
            if left and left.answer and row.answer:
                texts,key = blind(left,row)
                panels.append({"pair":len(keys),"case":row.case,"answers":texts})
                keys.append(key)
    (path/"report.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    if not (path/"blind.json").exists() and complete:
        write(path/"key.json",keys)
        write(path/"blind.json",panels)
    return complete


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile",choices=SUITES,default="quick")
    parser.add_argument("--matrix",default="haiku")
    parser.add_argument("--directory",type=Path)
    parser.add_argument("--report",action="store_true")
    parser.add_argument("--previous",type=Path)
    parser.add_argument("--live",action="store_true")
    parser.add_argument("--approve",default="")
    parser.add_argument("--rolling-micro", type=int, default=0)
    for name,value in [("repeat",1),("seed",42),("output",256),("timeout",20),
                       ("requests",0),("micro",0),("anthropic",0),("openai",0)]:
        parser.add_argument("--"+name,type=int,default=value)
    args = parser.parse_args(argv)
    if args.directory and args.directory.resolve().is_relative_to(Path(__file__).resolve().parents[2]):
        raise ValueError("private campaign directory must be outside the repository")
    if args.report:
        complete = report(args.directory)
        if args.previous:
            raw = lambda folder: json.loads((folder/"results.json").read_text(encoding="utf-8"))
            write(args.directory/"comparison.json",compare(raw(args.directory),raw(args.previous)))
        return 0 if complete else 1
    arms = matrix(args.matrix,args.output,args.timeout)
    cases = SUITES[args.profile]
    classifier = args.profile in CLASSIFIER_PROFILES
    if not classifier and arms[0].model == LEGACY_MINI:
        raise ValueError("legacy control is reserved for classifiers")
    if classifier and (
        args.matrix != "mini,luna" or args.output != cases[0].max_output_tokens
        or args.timeout != cases[0].timeout
    ):
        raise ValueError("use mini,luna with the production classifier cap and timeout")
    if ARMS["astra"].model in {a.model for a in arms}:
        cases = tuple(c for c in cases if c.category in {"creative","btd6","reasoning","setup"})
    if not cases:
        raise ValueError("no eligible scenarios for this matrix")
    if not 1 <= args.repeat <= 100:
        raise ValueError("invalid repetitions")
    count, maximum = preflight(cases,arms,args.repeat)
    hops = count // len(arms)
    provider = {p:sum(a.maximum*hops for a in arms if a.provider==p) for p in ("anthropic","openai")}
    plan = {"version":VERSION,"golden":GOLDEN_SET_VERSION,"smoke":SMOKE_MATRIX_VERSION,
            "profile":args.profile,"seed":args.seed,"cases":[c.id for c in cases],
            "arms":[asdict(a) for a in arms],"control":arms[0].label,"repeat":args.repeat,
            "expected":len(cases)*args.repeat*len(arms),"requests":count,"maximum_micro":maximum,
            "provider_micro":provider}
    if args.rolling_micro:
        if (args.profile not in {"grounded","complex","progressive"}
                or not max(a.maximum for a in arms) <= args.rolling_micro <= maximum):
            raise ValueError("invalid rolling campaign")
        plan["unsettled_full_run_micro"] = maximum
        maximum = plan["maximum_micro"] = args.rolling_micro
        if provider["openai"]:
            limits = {"anthropic":args.anthropic, "openai":args.openai}
            if sum(limits.values()) != maximum or any(limits[a.provider]<a.maximum for a in arms):
                raise ValueError("split rolling limit by provider and cover the largest hop")
            provider.update(limits)
        else:
            provider["anthropic"] = maximum
    print(json.dumps(plan,indent=2))
    if not args.live:
        return 0
    if (args.approve != "owner-approved" or os.getenv("SUPERBOT_PAIRED_LIVE") != args.approve
            or not args.directory or args.requests < count or args.micro < maximum
            or any(getattr(args,p) < n for p,n in provider.items())):
        raise PermissionError("missing owner approval, private directory or caps")
    if args.requests != count or args.micro != maximum or any(
        getattr(args,p) != n for p,n in provider.items()
    ):
        raise PermissionError("caps must match the reviewed plan exactly")
    from importlib import import_module
    pricing = import_module("core.runtime.ai.pricing").VERSION
    from core.runtime.ai import routing
    from core.runtime.ai.feature_flags import ai_tools_enabled
    if not ai_tools_enabled():
        raise ValueError("isolated AI_ENABLED=1 and AI_TOOLS_ENABLED=1 required")
    from core.runtime.ai.providers import AnthropicProvider, OpenAIProvider
    if any(a.provider=="openai" and a.model not in getattr(routing,"OPENAI_TRANSPORTS",{})
           and not (classifier and a.model == LEGACY_MINI) for a in arms):
        raise ValueError("reviewed OpenAI transports required")
    plan["pricing"] = pricing
    plan["caps"] = [args.requests,args.micro,args.anthropic,args.openai]
    plan["prompt_version"] = VERSION
    plan["revision"] = subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    if subprocess.check_output(["git","status","--porcelain"],text=True).strip():
        raise ValueError("use a clean checkout and external results directory")
    gate = Gate(args.requests,args.micro,args.directory/"STOP",
                provider_limits={"anthropic":args.anthropic,"openai":args.openai})
    gate.rolling = bool(args.rolling_micro)
    journal = Journal(args.directory,plan,gate)
    async def execute():
        adapters = {"anthropic":AnthropicProvider,"openai":OpenAIProvider}
        clients = {p:adapters[p]()._ensure_client() for p,n in provider.items() if n}
        try:
            await run_live(cases,arms,args.repeat,gate,clients=clients,quote=charge,
                           approved=True,seed=args.seed,journal=journal)
        finally:
            for client in clients.values():
                await client.close()
    asyncio.run(execute())
    return 0 if journal.file.exists() and report(args.directory) else 1
