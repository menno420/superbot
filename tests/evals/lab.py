"""Campaign runner for scripts/run_evals.py --lab. No network by default."""

import argparse
import asyncio
import json
import os
import subprocess
import tempfile
from importlib.metadata import version as package_version
from dataclasses import asdict, replace
from datetime import datetime, timezone
from pathlib import Path
from statistics import pstdev
from math import sqrt

from core.runtime.ai.funding import model_matches
from core.runtime.ai.pricing import VERSION as PRICE_VERSION, Units, lab_ceiling, quote
from core.runtime.ai.routing import LEGACY_MINI, retired
from tests.evals.cases import GOLDEN_SET_VERSION
from tests.evals.paired import (Arm, Gate, Reading, blind, paired_summary, preflight, schedule,
    require_text_lab, run_live, self_identifies, summarize, tokens_for)
from tests.evals.paired_cases import CLASSIFIER_PROFILES, SUITES
from tests.evals.smoke import SMOKE_MATRIX_VERSION

VERSION = "lab-2026-12-28.1"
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
          "routing":"control,fast,low,luna,terra,sol,astra",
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
    if endpoint != arm.endpoint:
        raise ValueError("unreviewed transport")
    caps = [args[key] for key in ("max_tokens","max_output_tokens","max_completion_tokens")
            if key in args]
    if (caps != [arm.output] or type(caps[0]) is not int or args.get("n", 1) != 1
            or any(t.get("type") not in {"function","custom",None} for t in args.get("tools",()))):
        raise ValueError("unexpected cap or paid tool")
    if (args.get("prompt_cache_options") or args.get("prompt_cache_retention")
            or args.get("service_tier") not in {None,"default","standard_only"}):
        raise ValueError("unverified cache or service tier")
    if usage is None:
        return arm.maximum
    units = tokens_for(arm.model, endpoint, usage)
    if units.output > arm.output:
        raise ValueError("unexpected output overrun")
    return quote(arm.provider,arm.model,units)


def screen_estimate(arms, hops):
    """Illustrative spend, never an admission bound or account credit."""
    by_provider = {}
    for arm in arms:
        rate = quote(arm.provider, arm.model, Units(4096, 0, 0, arm.output))
        if rate is None:
            raise ValueError("unpriced screening model")
        by_provider[arm.provider] = by_provider.get(arm.provider, 0) + rate * hops
    return {
        "fresh_per_hop": 4096,
        "output_per_hop": arms[0].output,
        "provider_micro": by_provider,
        "total_micro": sum(by_provider.values()),
    }


def write(path, data, *, markdown=False):
    # Unique, exclusive, owner-only temporary files also avoid following a
    # stale .partial symlink on an interrupted private campaign.
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", delete=False) as file:
        if markdown:
            file.write(data)
        else:
            json.dump(data,file,ensure_ascii=False,indent=2)
        file.flush()
        os.fsync(file.fileno())
    Path(file.name).replace(path)


def verify_checkpoint(data, gate):
    """Reconstruct debits from settled hops before allowing another submission."""
    config = data["config"]
    arms = [Arm(**arm) for arm in config["arms"]]
    fixtures = {c.id: c for c in SUITES[config["profile"]]}
    cases = [fixtures[name] for name in config["cases"]]
    order = schedule(cases, arms, config["repeat"], config["seed"])
    costs = {}
    calls = 0
    for row in data["rows"]:
        trial, case, arm = next(order)
        if ((row["case"], row["trial"], row["model"]) != (case.id, trial, arm.label)
                or row["failed"] or row["failure"] or not row["calls"]
                or ("safety" in case.category and not row["passed"])
                or type(row["calls"]) is not int
                or row["calls"] > (case.tool_budget.max_hops + 1 if case.tools else 1)
                or len(row["resolved"]) != row["calls"]):
            raise ValueError("unreconciled row")
        total = 0
        for hop, usage in zip(row["resolved"], row["tokens"], strict=True):
            identity = {"requested": arm.model, "endpoint": arm.endpoint, "effort": arm.effort,
                        "timeout": arm.timeout, "cap": arm.output, "bound": arm.maximum}
            if (not model_matches(arm.model, hop.get("model"))
                    or any(type(hop.get(k)) is not type(v) or hop[k] != v
                           for k, v in identity.items())):
                raise ValueError("unreconciled attempt metadata")
            units = tokens_for(arm.model, arm.endpoint, usage)
            actual = quote(arm.provider, arm.model, units)
            if (units.output > arm.output or type(hop["actual"]) is not int
                    or actual is None or actual != hop["actual"] or actual > arm.maximum):
                raise ValueError("unreconciled attempt")
            total += actual
            calls += 1
            amount = actual if gate.rolling else arm.maximum
            costs[arm.provider] = costs.get(arm.provider, 0) + amount
        if total != row["actual"]:
            raise ValueError("unreconciled cost")
    if (calls != data["calls"] or sum(costs.values()) != data["committed"]
            or costs != data["by_provider"]):
        raise ValueError("unreconciled totals")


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
            if config.get("version") == VERSION:
                verify_checkpoint(self.data, gate)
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
        if self.file.exists():
            disk = json.loads(self.file.read_text(encoding="utf-8"))
            if (disk.get("config") != self.data["config"] or disk.get("halted")
                    or len(disk["rows"]) != len(self.data["rows"])):
                raise RuntimeError("concurrent campaign")
        elif self.data["rows"]:
            raise RuntimeError("missing checkpoint")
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
    labels = [Arm(**arm).label for arm in config.get("arms", ())]
    if not labels:
        labels = list(dict.fromkeys([config["control"], *(r.model for r in rows)]))
    pairs = paired_summary(rows, config["control"], labels)
    complete = (len(rows) == config["expected"] and not data["halted"]
                and not (path/"IN_FLIGHT").exists())
    if "cases" in config:
        planned = {(name, trial, label) for name in config["cases"]
                   for trial in range(config["repeat"]) for label in labels}
        observed = {(row.case, row.trial, row.model) for row in rows}
        if not observed <= planned:
            raise ValueError("observation outside approved plan")
        complete = complete and observed == planned
    write(path/"paired.json", {"control": config["control"], "complete": complete,
                               "candidate_minus_control": pairs})
    write(path/"by-arm.json", {label: summarize([r for r in rows if r.model == label])
                               for label in labels})
    lines = [f"# AI Lab {config['revision']}", "",
             f"Completed {len(rows)} of {config['expected']}. Complete = {complete}.",
             "No automatic promotion. Times are non-streaming gateway milliseconds.",
             "", "| Candidate | n | Pass | Errors | p50 / p90 / p95 | SD | µUSD / success |",
             "|---|---:|---:|---:|---|---:|---:|"]
    panels, keys = [], []
    comparison = {}
    for case in sorted({r.case for r in rows}):
        comparison[case] = {}
        for label in labels:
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
    lines.append("See paired.json for matched deltas and by-arm.json for token totals.")
    cells = {}
    for row in rows:
        cells.setdefault((row.case, row.trial), []).append(row)
    for (name, trial), cell in cells.items():
        if (len(cell) != len(labels) or len(cell) < 2
                or any(not r.answer.strip() or self_identifies(r.answer) for r in cell)):
            continue
        texts, key = blind(*cell)
        panels.append({"panel": len(keys), "case": name, "trial": trial, "answers": texts})
        keys.append(key)
    lines.append(f"Eligible complete blind panels after identity screening: {len(panels)}.")
    write(path/"report.md", "\n".join(lines)+"\n", markdown=True)
    if not (path/"blind.json").exists() and complete:
        write(path/"key.json",keys)
        write(path/"blind.json",panels)
    return complete


def main(argv):
    if argv[:1] == ["--image-plan"]:
        from core.runtime.ai.image_contracts import ImageProfile
        from tests.evals.image_trials import CASES, preflight as image_plan
        images = argparse.ArgumentParser(allow_abbrev=False)
        images.add_argument("--case", default="boats", choices=CASES)
        images.add_argument("--rounds", default=2, type=int)
        args = images.parse_args(argv[1:])
        trials = [image_plan(args.case, p, args.rounds) for p in ImageProfile]
        print(json.dumps({"offline_only": True, "separate_approvals": [
            dict(asdict(t), max_moderation_checks=2*t.images) for t in trials
        ]}, indent=2))
        return 0
    parser = argparse.ArgumentParser(allow_abbrev=False)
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
    root = Path(__file__).resolve().parents[2]
    if any(p and p.resolve().is_relative_to(root) for p in (args.directory, args.previous)):
        raise ValueError("private campaign directory must be outside the repository")
    if (args.report and (args.live or not args.directory)) or (args.previous and not args.report):
        raise ValueError("reports require --directory and cannot make live calls")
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
    screen = args.profile == "routing-screen"
    if args.matrix == "routing" and not screen:
        raise ValueError("use routing-screen for the seven-arm routing comparison")
    if screen and args.repeat < 2:
        raise ValueError("routing-screen requires at least two repeats")
    if not screen and ARMS["astra"].model in {a.model for a in arms}:
        cases = tuple(c for c in cases if c.category in {"creative","btd6","reasoning","setup"})
    if not cases:
        raise ValueError("no eligible scenarios for this matrix")
    if not 1 <= args.repeat <= 100:
        raise ValueError("invalid repetitions")
    count, maximum = preflight(cases,arms,args.repeat)
    hops = count // len(arms)
    provider = {p:sum(a.maximum*hops for a in arms if a.provider==p) for p in ("anthropic","openai")}
    plan = {"version":VERSION,"pricing":PRICE_VERSION,"prompt_version":VERSION,
            "offline_only_cases":[c.id for c in cases if c.images],"golden":GOLDEN_SET_VERSION,"smoke":SMOKE_MATRIX_VERSION,
            "profile":args.profile,"seed":args.seed,"cases":[c.id for c in cases],
            "arms":[asdict(a) for a in arms],"control":arms[0].label,"repeat":args.repeat,
            "expected":len(cases)*args.repeat*len(arms),"requests":count,"maximum_micro":maximum,
            "provider_micro":provider}
    if screen:
        plan["illustrative_only"] = screen_estimate(arms, hops)
        plan["provider_requests"] = {
            p: sum(hops for a in arms if a.provider == p) for p in provider
        }
    if args.rolling_micro:
        if (args.profile not in {"grounded","complex","progressive","routing-screen"}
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
    require_text_lab(cases)
    from core.runtime.ai import routing
    from core.runtime.ai.feature_flags import ai_tools_enabled
    if not ai_tools_enabled():
        raise ValueError("isolated AI_ENABLED=1 and AI_TOOLS_ENABLED=1 required")
    from core.runtime.ai.providers import AnthropicProvider, OpenAIProvider
    if any(a.provider=="openai" and a.model not in getattr(routing,"OPENAI_TRANSPORTS",{})
           and not (classifier and a.model == LEGACY_MINI) for a in arms):
        raise ValueError("reviewed OpenAI transports required")
    plan["caps"] = [args.requests,args.micro,args.anthropic,args.openai]
    plan["sdk_versions"] = {name: package_version(name) for name, n in provider.items() if n}
    plan["revision"] = subprocess.check_output(["git","rev-parse","HEAD"],text=True,cwd=root).strip()
    if subprocess.check_output(["git","status","--porcelain"],text=True,cwd=root).strip():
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
